import os
import time
import threading
import logging
import math
from contextlib import asynccontextmanager
from collections import OrderedDict, deque
from typing import Literal, Annotated
from uuid import UUID
from data.campus import UNIVERSITY, SERVICES
from fastapi import Request, FastAPI, Depends, HTTPException, Header, Query
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field, ConfigDict
import httpx
import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from app.db.config import check
from app.assistant.assistant_service import run_turn
from psycopg.types.json import Jsonb
from app.llm.providers import redact, cool, groq_usage
from app.db.worker import run
from app.db.database_health import readiness
from app.retrieval.model import MODEL
from app.assistant import intelligence

logging.getLogger("psycopg.pool").disabled = True
pool = ConnectionPool(
    kwargs={**check(), "row_factory": dict_row},
    min_size=0,
    max_size=5,
    open=False,
    timeout=12,
    check=ConnectionPool.check_connection,
)
client = httpx.Client(timeout=8)


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    pool.open()
    threading.Thread(target=run, args=(stop,), daemon=True).start()
    yield
    stop.set()
    pool.close()
    client.close()


app = FastAPI(title="IncidentAtlas · CU campus simulation", lifespan=lifespan)


@app.middleware("http")
async def guard(request, call_next):
    try:
        response = await call_next(request)
    except Exception as e:
        logging.warning("Request failed: %s", type(e).__name__)
        response = JSONResponse({"detail": "Service unavailable"}, 503)
    response.headers["Cache-Control"] = "no-store"
    return response


class BodyLimit:
    """Bound chunked bodies before JSON parsing, including requests without a size."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"0")
        if not length.isdigit() or len(length) > 18:
            return await JSONResponse(
                {"detail": "Invalid body length"},
                400,
                headers={"Cache-Control": "no-store"},
            )(scope, receive, send)
        body = bytearray()
        if int(length) <= MAX_BODY:
            while True:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return
                data = event.get("body", b"")
                if len(body) + len(data) > MAX_BODY:
                    break
                body.extend(data)
                if not event.get("more_body"):
                    sent = False

                    async def replay():
                        nonlocal sent
                        if sent:
                            return await receive()
                        sent = True
                        return {
                            "type": "http.request",
                            "body": bytes(body),
                            "more_body": False,
                        }

                    return await self.app(scope, replay, send)
        return await JSONResponse(
            {"detail": "Payload too large"}, 413, headers={"Cache-Control": "no-store"}
        )(scope, receive, send)


MAX_BODY = 48000
app.add_middleware(BodyLimit)

# Register last so the guard’s early error responses also receive CORS headers.
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv(
        "WEB_ORIGIN", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(","),
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=["Retry-After"],
)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Check the supplied fields"}, 422)


@app.exception_handler(psycopg.IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "Invalid reference or duplicate record"}, 409)


@app.get("/health")
def health():
    return {"status": "running"}


@app.get("/ready")
def ready():
    try:
        with pool.connection(timeout=4) as db:
            db.execute("set local role ii_api")
            db.execute("set local statement_timeout='4s'")
            state = readiness(db)
        return JSONResponse(
            state, status_code=200 if state["status"] == "ready" else 503
        )
    except Exception:
        return JSONResponse({"status": "database unavailable"}, status_code=503)


@app.get("/config")
def config():
    key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
    if not key.startswith("sb_publishable_"):
        raise HTTPException(503)
    return dict(url=os.environ["SUPABASE_URL"].rstrip("/"), key=key)


rates = OrderedDict()
lock = threading.Lock()


def limit(uid, n):
    with lock:
        now = time.monotonic()
        # Oldest last-use first. Prune dormant identities without a full scan.
        while rates and next(iter(rates.values()))[-1] <= now - 60:
            rates.popitem(last=False)
        hits = rates.setdefault(uid, deque())
        while hits and hits[0] <= now - 60:
            hits.popleft()
        if len(hits) >= n:
            retry = max(1, math.ceil(hits[0] + 60 - now))
            raise HTTPException(
                429, f"Retry in {retry} seconds", headers={"Retry-After": str(retry)}
            )
        hits.append(now)
        rates.move_to_end(uid)


# Keep room in the five-connection pool for the dashboard during slow model calls.
chat_slots = threading.BoundedSemaphore(3)


def auth(request: Request, authorization: str = Header("")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Sign in")
    cfg = config()
    response = client.get(
        cfg["url"] + "/auth/v1/user",
        headers={"apikey": cfg["key"], "Authorization": authorization},
    )
    if response.status_code in (401, 403):
        raise HTTPException(401, "Session expired")
    if response.status_code != 200:
        raise HTTPException(
            503, "Sign-in service unavailable", headers={"Retry-After": "5"}
        )
    uid = UUID(response.json()["id"])
    limit(uid, 100)
    chat_request = request.url.path.rstrip("/") == "/chat"
    if chat_request and not chat_slots.acquire(blocking=False):
        raise HTTPException(
            429,
            "The assistant is busy. Retry in a few seconds.",
            headers={"Retry-After": "3"},
        )
    try:
        with pool.connection() as db:
            db.execute("set local role ii_api")
            db.execute("set local statement_timeout='8s'")
            db.execute("set local time zone 'Asia/Kolkata'")
            db.execute(
                "select set_config('request.jwt.claim.sub',%s,true)", (str(uid),)
            )
            me = one(db, "select * from ii_profiles where id=%s", uid)
            yield db, me
    finally:
        if chat_request:
            chat_slots.release()


# Exit the database transaction before FastAPI can send a successful response.
Ctx = Annotated[tuple, Depends(auth, scope="function")]


def one(db, sql, *params):
    row = db.execute(sql, params).fetchone()
    if not row:
        raise HTTPException(404, "Record unavailable")
    return row


def admin(ctx):
    db, me = ctx
    if me["role"] != "Admin":
        raise HTTPException(403, "Administrator required")
    return db


def audit(db, action, target):
    db.execute("insert into audit(action,target) values(%s,%s)", (action, str(target)))


def event(db, id, kind, body):
    db.execute(
        "insert into timeline(incident_id,kind,body) values(%s,%s,%s)", (id, kind, body)
    )
    audit(db, kind, id)


Text = Annotated[str, Field(min_length=1, max_length=3000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Report(Input):
    title: Annotated[str, Field(min_length=1, max_length=250)]
    description: Text
    severity: Literal["Critical", "High", "Medium", "Low"]
    category: Text
    location: Text
    affected_system: Text
    department: Text
    room: Text


class Change(Input):
    title: Annotated[str, Field(min_length=1, max_length=250)] | None = None
    description: Text | None = None
    assigned: UUID | None = None
    status: Literal["Open", "Investigating", "Resolved"] | None = None


class Comment(Input):
    body: Text


class Resolution(Input):
    root_cause: Text
    diagnostic_steps: Text
    resolution_steps: Text
    failed_attempts: str = Field(default="", max_length=2000)
    prevention_steps: Text
    outcome: Text
    successful: Literal[True]


class Sop(Input):
    title: Text
    category: Text
    applicability: Text
    diagnostic_steps: Text
    recommended_actions: Text
    verification: Text
    escalation: Text


class Question(Input):
    question: Text
    session_id: UUID | None = None
    active: str | None = Field(
        default=None, pattern=r"^(INC|LIVE|HIST)-[A-Z0-9]{1,16}$"
    )


@app.get("/me")
def profile(ctx: Ctx):
    db, me = ctx
    return dict(
        **me,
        university=UNIVERSITY,
        services=SERVICES,
        spaces=db.execute(
            "select location,department,room,source from campus_spaces where source is not null order by location,department,room"
        ).fetchall(),
        categories=[
            r["category"]
            for r in db.execute("select category from categories order by category")
        ],
    )


@app.get("/metrics")
def metrics(ctx: Ctx):
    db, _ = ctx
    data = one(
        db,
        """select count(*) total,count(*) filter(where status!='Resolved') active,count(resolved_at) resolved,
    count(*) filter(where severity='Critical') critical,
    count(*) filter(where severity='Critical' and status!='Resolved') active_critical,round(avg(extract(epoch from resolved_at-reported_at)/60),1) mttr from incidents""",
    )
    for key, col in [
        ("Severity", "severity"),
        ("Category", "category"),
        ("Block", "location"),
        ("Service", "affected_system"),
        ("Department", "department"),
        ("Reported", "to_char(reported_at,'YYYY-MM')"),
        ("Resolved", "to_char(resolved_at,'YYYY-MM')"),
    ]:
        data[key] = db.execute(
            f"select {col} label,count(*) n from incidents where {col} is not null group by 1 order by 1"
        ).fetchall()
    return data


@app.get("/incidents")
def inventory(
    ctx: Ctx,
    block: str = "",
    department: str = "",
    q: str = Query("", max_length=120),
    page: int = Query(0, ge=0, le=2147483647),
    paginated: bool = False,
    priority: Literal["", "Critical", "High", "Medium", "Low"] = "",
    sort: Literal["recent", "severity", "oldest"] = "recent",
    view: Literal[
        "All",
        "Active",
        "Resolved",
        "Verified",
        "Pending",
        "Unconfirmed",
        "Interim",
        "Vendor",
    ] = "All",
):
    sql = {
        "All": "true",
        "Active": "status!='Resolved'",
        "Resolved": "status='Resolved'",
        "Verified": "r.verified",
        "Unconfirmed": "h.disposition in ('not_reproduced','unknown_cause','self_recovered')",
        "Interim": "h.disposition='workaround_only'",
        "Vendor": "h.disposition='vendor_pending'",
        "Pending": "not r.verified and i.history_edition is null",
    }[view]
    order = {
        "recent": "reported_at desc",
        "oldest": "reported_at asc",
        "severity": "case severity when 'Critical' then 1 when 'High' then 2 when 'Medium' then 3 else 4 end, reported_at desc",
    }[sort]
    page_size = 25
    source = f"""from incidents i left join resolutions r using(incident_id) left join ii_history_context h using(incident_id)
        where {sql} and (%s='' or severity=%s) and (%s='' or location=%s) and (%s='' or department=%s)
        and concat_ws(' ',i.incident_id,title,category,severity,status,location,department,room,affected_system,root_cause,h.summary) ilike %s"""
    params = (priority, priority, block, block, department, department, "%" + q + "%")
    # Preserve the original list with one lookahead row for older clients.
    count = ", count(*) over() as match_count" if paginated else ""
    size = page_size if paginated else page_size + 1
    rows = (
        ctx[0]
        .execute(
            f"""select i.*,r.verified,r.root_cause,h.summary as outcome_summary,h.disposition{count} {source}
            order by {order},i.incident_id limit %s offset %s""",
            (*params, size, page_size * page),
        )
        .fetchall()
    )
    if not paginated:
        return rows
    total = rows[0]["match_count"] if rows else 0
    if not rows and page:
        total = ctx[0].execute(f"select count(*) as n {source}", params).fetchone()["n"]
    for row in rows:
        del row["match_count"]
    return dict(items=rows, total=total, page_size=page_size, page=page)


@app.post("/incidents")
def report(ctx: Ctx, item: Report):
    for service in SERVICES:
        if item.affected_system.casefold() == service["name"].casefold():
            if item.category != service["category"] or not any(
                (item.location, item.department, item.room)
                == (x["location"], x["department"], x["room"])
                for x in service["sites"]
            ):
                raise HTTPException(
                    422,
                    "Select the listed service point or describe a new campus service.",
                )
            item.affected_system = service["name"]
    row = one(
        ctx[0],
        "insert into incidents(title,description,severity,category,location,affected_system,department,room) values(%s,%s,%s,%s,%s,%s,%s,%s) returning *",
        *item.model_dump().values(),
    )
    event(ctx[0], row["incident_id"], "status", "Open")
    return row


@app.get("/incidents/{id}")
def details(ctx: Ctx, id: str):
    db, _ = ctx
    return dict(
        **one(db, "select * from incidents where incident_id=%s", id),
        history_context=db.execute(
            "select * from ii_history_context where incident_id=%s", (id,)
        ).fetchone(),
        related=db.execute(
            """select c.incident_id,i.affected_system from ii_history_context c join incidents i using(incident_id)
            where c.episode=(select episode from ii_history_context where incident_id=%s) and c.incident_id<>%s order by 1""",
            (id, id),
        ).fetchall(),
        timeline=db.execute(
            "select * from timeline where incident_id=%s order by created_at", (id,)
        ).fetchall(),
        resolution=db.execute(
            "select * from resolutions where incident_id=%s", (id,)
        ).fetchone(),
    )


@app.delete("/incidents/{id}")
def remove(ctx: Ctx, id: str):
    db = admin(ctx)
    if db.execute(
        "select 1 from incidents where incident_id=%s and history_edition is not null",
        (id,),
    ).fetchone():
        raise HTTPException(409, "Archived reference records are protected")
    one(db, "delete from incidents where incident_id=%s returning incident_id", id)
    audit(db, "delete", id)


@app.patch("/incidents/{id}")
def change(ctx: Ctx, id: str, item: Change):
    db, me = ctx
    if item.description or item.title:
        if me["role"] == "User":
            raise HTTPException(403)
        one(
            db,
            "update incidents set description=coalesce(%s,description),title=coalesce(%s,title) where incident_id=%s and not is_synthetic and status<>'Resolved' returning incident_id",
            item.description,
            item.title,
            id,
        )
        event(db, id, "comment", "Report updated")
    if item.assigned:
        admin(ctx)
        one(
            db,
            "select id from ii_profiles where id=%s and role in ('Analyst','Admin')",
            item.assigned,
        )
        one(
            db,
            "update incidents set assigned=%s where incident_id=%s and history_edition is null returning incident_id",
            item.assigned,
            id,
        )
        event(db, id, "assignment", str(item.assigned))
    if item.status:
        if me["role"] == "User":
            raise HTTPException(403)
        one(
            db,
            """update incidents set status=%s,resolved_at=case when %s='Resolved' then coalesce(resolved_at,now()) end
        where incident_id=%s and history_edition is null and not exists(select from resolutions where incident_id=%s) returning incident_id""",
            item.status,
            item.status,
            id,
            id,
        )
        event(db, id, "status", item.status)


@app.post("/incidents/{id}/comments")
def comment(ctx: Ctx, id: str, item: Comment):
    one(ctx[0], "select incident_id from incidents where incident_id=%s", id)
    event(ctx[0], id, "comment", item.body)


def clean_steps(value):
    return [line.strip() for line in value.splitlines() if line.strip()]


@app.post("/incidents/{id}/resolution")
def resolve(ctx: Ctx, id: str, item: Resolution):
    db, me = ctx
    if me["role"] == "User":
        raise HTTPException(403)
    one(
        db,
        """insert into resolutions(incident_id,root_cause,diagnostic_steps,resolution_steps,failed_attempts,prevention_steps,outcome,resolution_time_minutes,is_synthetic)
    select incident_id,%s,%s,%s,%s,%s,%s,round(extract(epoch from resolved_at-reported_at)/60),is_synthetic from incidents
    where incident_id=%s and history_edition is null and status='Resolved' and (assigned=current_setting('request.jwt.claim.sub')::uuid or ii_role()='Admin') returning resolution_id""",
        item.root_cause,
        clean_steps(item.diagnostic_steps),
        clean_steps(item.resolution_steps),
        clean_steps(item.failed_attempts),
        clean_steps(item.prevention_steps),
        item.outcome,
        id,
    )
    event(db, id, "resolution", "Submitted for verification")


@app.post("/incidents/{id}/verify")
def verify(ctx: Ctx, id: str):
    db = admin(ctx)
    one(
        db,
        "update resolutions set verified=true,verification_basis='Admin review' where incident_id=%s and not verified and exists(select 1 from incidents i where i.incident_id=resolutions.incident_id and i.status='Resolved' and i.history_edition is null) and not exists(select 1 from ii_history_context h where h.incident_id=resolutions.incident_id) returning incident_id",
        id,
    )
    event(db, id, "resolution", "Verified")


@app.get("/sops")
def procedures(ctx: Ctx):
    rows = ctx[0].execute("select * from sops order by title").fetchall()
    if ctx[1]["role"] == "Admin":
        revisions = (
            ctx[0]
            .execute("select sop_id,record from ii_revisions order by archived_at desc")
            .fetchall()
        )
        for r in rows:
            r["revisions"] = [
                v["record"] for v in revisions if v["sop_id"] == r["sop_id"]
            ]
    return rows


@app.post("/sops")
def add(ctx: Ctx, item: Sop):
    db = admin(ctx)
    row = one(
        db,
        "insert into sops(title,category,applicability,diagnostic_steps,recommended_actions,verification,escalation) values(%s,%s,%s,%s,%s,%s,%s) returning sop_id",
        item.title,
        item.category,
        item.applicability,
        item.diagnostic_steps.splitlines(),
        item.recommended_actions.splitlines(),
        item.verification,
        item.escalation,
    )
    audit(db, "publish", row["sop_id"])


@app.delete("/sops/{id}")
def retire(ctx: Ctx, id: str):
    db = admin(ctx)
    archive(db, id)
    one(db, "delete from sops where sop_id=%s returning sop_id", id)
    audit(db, "retire", id)


@app.get("/users")
def users(ctx: Ctx):
    return admin(ctx).execute("select * from ii_profiles order by email").fetchall()


@app.patch("/users/{id}")
def role(ctx: Ctx, id: UUID, role: Literal["Admin", "User", "Analyst"]):
    db = admin(ctx)
    one(
        db,
        "update ii_profiles set role=%s where id=%s and id<>%s returning id",
        role,
        id,
        ctx[1]["id"],
    )
    audit(db, "role " + role, id)


@app.get("/system/groq")
def groq_quota(ctx: Ctx):
    return groq_usage(admin(ctx))


@app.get("/system")
def system(ctx: Ctx):
    db = admin(ctx)
    return dict(
        groq=groq_usage(db),
        index=one(
            db,
            "select count(*) total,count(embedding) filter(where model=%s) ready from jobs",
            MODEL,
        ),
        usage=db.execute(
            "select provider,status,count(*) calls,sum(tokens) tokens from usage_log where created_at>=current_date group by 1,2"
        ).fetchall(),
        audit=db.execute(
            "select * from audit order by created_at desc limit 100"
        ).fetchall(),
        cooldowns={
            k: int(v - time.time()) for k, v in cool.copy().items() if v > time.time()
        },
        enabled=os.getenv("ENABLE_FREE_LLM", "false"),
    )


@app.get("/sessions")
def sessions(ctx: Ctx):
    return (
        ctx[0]
        .execute(
            "select s.*,s.corpus<>(select edition from ii_history_release) as archived from sessions s order by created_at desc limit 50"
        )
        .fetchall()
    )


@app.get("/sessions/{id}")
def history(ctx: Ctx, id: UUID):
    return intelligence.visible_notes(
        ctx[0],
        ctx[0]
        .execute(
            "select * from messages where session_id=%s order by created_at desc limit 40",
            (id,),
        )
        .fetchall()[::-1],
    )


@app.post("/chat")
def chat(ctx: Ctx, item: Question):
    db, me = ctx
    limit(("chat", me["id"]), 8)
    session = (
        one(
            db,
            "select * from sessions where id=%s and corpus=(select edition from ii_history_release) for update",
            item.session_id,
        )
        if item.session_id
        else one(
            db,
            "insert into sessions(title) values(%s) returning *",
            redact(item.question)[:70],
        )
    )
    memory = (
        [
            row["presentation"]
            for row in db.execute(
                "select presentation from messages where session_id=%s order by created_at desc limit 12",
                (session["id"],),
            ).fetchall()
        ]
        if item.session_id
        else []
    )
    p, meta, result, sources, provider = run_turn(
        db, item.question, item.active or session["active"], memory
    )
    db.execute("update sessions set active=%s where id=%s", (p.active, session["id"]))
    message = one(
        db,
        "insert into messages(session_id,question,answer,sources,route,provider,presentation) values(%s,%s,%s,%s,%s,%s,%s) returning *",
        session["id"],
        redact(item.question),
        result,
        sources,
        p.route,
        provider,
        Jsonb(meta),
    )
    return intelligence.visible_notes(db, [message])[0]


@app.post("/feedback/{id}")
def rate(ctx: Ctx, id: UUID, helpful: bool):
    one(ctx[0], "select id from messages where id=%s", id)
    ctx[0].execute(
        "insert into feedback(message_id,helpful) values(%s,%s) on conflict(owner,message_id) do update set helpful=excluded.helpful",
        (id, helpful),
    )


class Knowledge(Input):
    symptom: Text
    finding: Text
    action: Text
    outcome: Literal["resolved", "partial", "failed", "unknown"]


class Publication(Input):
    published: bool


class SignalReview(Input):
    decision: Literal["confirmed", "dismissed"]
    note: Text


class Revision(Sop):
    version: Text


def staff(ctx):
    if ctx[1]["role"] not in ("Admin", "Analyst"):
        raise HTTPException(403, "Staff required")
    return ctx[0]


def archive(db, id):
    one(
        db,
        """insert into ii_revisions(sop_id,revision,record)
        select sop_id,version,to_jsonb(s) from sops s where sop_id=%s returning sop_id""",
        id,
    )


@app.patch("/sops/{id}")
def revise(ctx: Ctx, id: str, item: Revision):
    db = admin(ctx)
    old = one(db, "select * from sops where sop_id=%s for update", id)
    if old["version"] != item.version:
        raise HTTPException(
            409, "Version changed. Refresh and review the latest procedure."
        )
    if (
        old["category"] != item.category
        or old["title"].partition(" · ")[0] != item.title.partition(" · ")[0]
    ):
        raise HTTPException(
            422, "Keep the same category and service prefix when revising a procedure"
        )
    archive(db, id)
    import uuid

    version = "rev-" + uuid.uuid4().hex[:12]
    db.execute(
        """update sops set title=%s,applicability=%s,diagnostic_steps=%s,recommended_actions=%s,
        verification=%s,escalation=%s,version=%s,is_synthetic=false where sop_id=%s""",
        (
            item.title,
            item.applicability,
            item.diagnostic_steps.splitlines(),
            item.recommended_actions.splitlines(),
            item.verification,
            item.escalation,
            version,
            id,
        ),
    )
    audit(db, "revise", id)
    return {"version": version}


@app.get("/casebook")
def browse_cases(ctx: Ctx):
    from data.casebook import EDITION

    return [
        r["record"]
        for r in ctx[0]
        .execute(
            "select record from ii_case_events where edition=%s order by service,event_id",
            (EDITION,),
        )
        .fetchall()
    ]


@app.get("/knowledge")
def knowledge(ctx: Ctx):
    return (
        ctx[0]
        .execute("select * from ii_knowledge order by published,service,key")
        .fetchall()
    )


@app.post("/incidents/{id}/knowledge")
def submit_case(ctx: Ctx, id: str, item: Knowledge):
    db = staff(ctx)
    key = intelligence.draft(db, id, item)
    audit(db, "draft", key)
    return {"key": key}


@app.patch("/knowledge/{key}")
def publish_case(ctx: Ctx, key: str, item: Publication):
    db = admin(ctx)
    one(
        db,
        """update ii_knowledge k set published=%s where key=%s and not synthetic and
       (not %s or exists(select 1 from ii_sources s join resolutions r on r.incident_id=s.source
       join incidents i on i.incident_id=s.source
       where s.key=k.key and r.verified and i.status='Resolved' and not i.is_synthetic
       and i.affected_system=k.service)) returning key""",
        item.published,
        key,
        item.published,
    )
    audit(db, "publish" if item.published else "withdraw", key)


@app.get("/signals")
def staff_signals(ctx: Ctx):
    return intelligence.signals(staff(ctx))


@app.post("/signals/{fingerprint}")
def review_signal(ctx: Ctx, fingerprint: str, item: SignalReview):
    db = staff(ctx)
    if not any(
        r["fingerprint"] == fingerprint for r in intelligence.signals(db)["items"]
    ):
        raise HTTPException(409, "The active group changed. Refresh and review again.")
    db.execute(
        "insert into ii_signals(fingerprint,decision,note) values(%s,%s,%s)",
        (fingerprint, item.decision, item.note),
    )
    audit(db, item.decision, fingerprint)
