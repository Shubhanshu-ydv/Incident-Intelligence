import uuid
import traceback
from app.api.server import *
from psycopg.rows import dict_row


def identity(db, user):
    db.execute("select set_config('request.jwt.claim.sub',%s,true)", (str(user),))
    return db, one(db, "select * from ii_profiles where id=%s", user)


def run_checks(db):
    ids = [uuid.uuid4() for _ in range(3)]
    for uid, role_name in zip(ids, ["Admin", "Analyst", "User"]):
        db.execute(
            "insert into auth.users(id,email) values(%s,%s)",
            (uid, str(uid) + "@example.invalid"),
        )
        db.execute("update ii_profiles set role=%s where id=%s", (role_name, uid))
    db.execute("set local role ii_api")
    user = identity(db, ids[2])
    assert not db.execute("update ii_profiles set role='Admin' returning id").fetchone()
    stats = metrics(user)
    assert stats["total"] >= 2430
    for view, n in [("Vendor", 32), ("Interim", 42), ("Unconfirmed", 150)]:
        filtered = inventory(user, q="", page=0, paginated=True, view=view)
        assert filtered["total"] == n and all(
            not r["verified"] for r in filtered["items"]
        )
    assert not details(user, "HIST-3419")["resolution"]
    assert (
        details(user, "HIST-3419")["history_context"]["disposition"] == "not_reproduced"
    )
    try:
        verify(identity(db, ids[0]), "HIST-3419")
    except HTTPException as e:
        assert e.status_code == 404
    else:
        raise AssertionError("Unverified snapshot was promoted")
    user = identity(db, ids[2])
    critical = inventory(
        user,
        q="",
        page=0,
        view="Active",
        priority="Critical",
        sort="severity",
        paginated=True,
    )
    assert critical["total"] == stats["active_critical"]
    assert all(
        row["severity"] == "Critical" and row["status"] != "Resolved"
        for row in critical["items"]
    )
    assert not db.execute("select groq_window from usage_log").fetchone()
    quota = groq_quota(identity(db, ids[0]))
    assert len(quota["models"]) == 2 and quota["cap"] > 0
    user = identity(db, ids[2])
    ticket = report(
        user,
        Report(
            title="Scholarship renewal upload pending",
            description="A sample renewal document remains pending.",
            category="Finance and Aid",
            location="B1",
            department="Scholarships",
            room="204",
            severity="High",
            affected_system="Scholarship portal",
        ),
    )
    i = ticket["incident_id"]
    comment(user, i, Comment(body="Investigating"))
    message = chat(user, Question(question="Show LIVE-001"))
    assert history(user, message["session_id"])
    rate(user, message["id"], True)
    analyst = identity(db, ids[1])
    assert not history(analyst, message["session_id"])
    assert not db.execute(
        "update incidents set status='Investigating' where incident_id=%s returning incident_id",
        (i,),
    ).fetchone()
    a = identity(db, ids[0])
    change(a, i, Change(assigned=ids[1]))
    analyst = identity(db, ids[1])
    change(analyst, i, Change(status="Resolved"))
    print(
        db.execute(
            "select status,assigned=current_setting('request.jwt.claim.sub')::uuid as mine,ii_role() from incidents where incident_id=%s",
            (i,),
        ).fetchone()
    )
    resolve(
        analyst,
        i,
        Resolution(
            root_cause="Demo",
            resolution_steps="test",
            prevention_steps="test",
            diagnostic_steps="test",
            successful=True,
            outcome="OK",
        ),
    )
    assert not details(identity(db, ids[2]), i)["resolution"]
    a = identity(db, ids[0])
    verify(a, i)
    assert details(a, i)["resolution"]["verified"]
    remove(a, i)
    assert not db.execute("select source from jobs where source=%s", (i,)).fetchone()
    print(
        "PASS: roles, metrics, lifecycle, verification, memory isolation, job deletion"
    )


if __name__ == "__main__":
    try:
        with psycopg.connect(**check(), row_factory=dict_row) as db:
            try:
                run_checks(db)
            finally:
                db.rollback()
    except Exception as e:
        if isinstance(e, psycopg.errors.InsufficientPrivilege):
            print(e.diag.message_primary)
        print(
            type(e).__name__,
            getattr(e, "sqlstate", None),
            [(x.name, x.lineno) for x in traceback.extract_tb(e.__traceback__)],
        )
        raise SystemExit(1)
