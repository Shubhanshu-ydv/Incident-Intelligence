"""Observation-led retrieval for synthetic examples. No generated SQL or model claims."""

import re
import json
from . import EDITION, TRIAGE, SERVICES, EXTRA, MODEL, embed
from app.assistant.query_plan import Plan

DOMAIN = {
    "F": r"fees?|tuition|payment|(?:bill|invoice|bank|accounts).{0,45}(?:semester|transfer|paid|credit)|(?:debit|credit).{0,45}dues|paid.{0,28}(?:balance|registr|dues|portal)|college dues|paise|paisa|ledger",
    "A": r"admit|hall (?:slip|ticket)|exam(?:ination)? (?:slip|ticket)|exam.{0,30}(?:seat|download|preview|venue)",
    "H": r"(?:hostel|residence|dorm\w*).{0,70}(?:wireless|wi[ -]?fi|net|connect|stream|lecture|call|bandwidth|login|internet)|(?:wireless|wi[ -]?fi|internet|network|bandwidth|lecture|connect\w*).{0,65}(?:hostel|residence|dorm\w*)",
    "U": r"uniform|kit collection",
}
# Observation cues name evidence, not an incident number or a test question.
CUES = {
    "F1": r"(?:old\w*|pur[a-z]*|pich[a-z]*|previous|past|last|prior|earlier|different|wrong|archived).{0,24}(?:term|semester|invoice|bill|session|year)|(?:voucher|credit|receipt|slip).{0,25}last year",
    "F2": r"(?:settle\w*|clear\w*|bank.{0,20}file|posting run).{0,80}(?:confirm|batch|ledger|missing|no |not |nobody|none|absent|skip)|(?:confirm|final|success|cleared).{0,25}settle\w*|(?:batch|ledger|missing).{0,40}(?:settled|settlement|cleared list)",
    "F3": r"zero|fully paid|no (?:balance|dues)|nothing (?:due|left)|paid up|balance.{0,8}0\b|dues clear|hold.{0,18}(?:course|registr)",
    "F4": r"revers\w*|refund\w*|wapas|returned.{0,18}(?:amount|money|payment)|matching credit|(?:money|amount|payment|paisa).{0,18}(?:back|return\w*)|debit.{0,24}credit",
    "A1": r"(?:one|single|ek|just|only|specific|final).{0,25}(?:papers?|exams?|subjects?|venue|room|centre|seat)|(?:no |missing |absent |empty )(?:assigned )?(?:room|hall|venue|seat|centre)|(?:room|venue|centre|seat).{0,30}(?:missing|absent|nahi|nowhere|no room)",
    "A2": r"(?:preview|before saving|online|export|pdf|sav\w*|download\w*|file).{0,80}(?:white|empty|blank|no text|nothing|kuch nahi|unreadable)|(?:blank|empty|white|no text).{0,60}(?:export|preview|pdf|download|file|saved)|(?:all|every).{0,18}(?:white|blank|empty)",
    "A3": r"(?:e-?mail|mail|notification|inbox|link|message|notice).{0,55}(?:old|obsolete|purana|first|venue|room|different|earlier|previous|updated)|(?:old|wrong|different|previous|disagree).{0,60}(?:e-?mail|mail|inbox|message|notification|link)",
    "A4": r"printer|print queue|printout.{0,20}(?:crop|cut|clip)|(?:crop|cut off|clipp\w*).{0,32}print|prints (?:properly|fine)",
    "H1": r"lounge|common (?:room|area)|shared (?:room|space|area)|tv room|one room|sirf.{0,16}room|recreation room",
    "H2": r"several floors|multiple floors|(?:different|every|most|all|many|sab\w*|three|two|several).{0,12}(?:floors?|levels?|wings?|storeys?)|peak|evening.{0,20}(?:demand|load)|across.{0,25}floors|after dinner",
    "H3": r"handset|(?:one|only|single|my|sirf).{0,15}(?:phone|device|mobile|tablet)|(?:credential|password|sign.in|login).{0,12}(?:change|reset)|laptop.{0,40}(?:mobile|phone)|phone.{0,45}laptop",
    "H4": r"off campus|at home|from home|ghar|independent (?:connection|network)|another network|other (?:sites|videos|streams).{0,12}(?:load|work)|only.{0,22}(?:lecture|player|video site|stream)",
    "U1": r"morning|noon|midday|afternoon|after lunch|later (?:appointments|slots|bookings)|subah|second shift|two or later",
    "U2": r"reschedul\w*|(?:chang\w*|mov\w*|revis\w*|cancel\w*|badl\w*|earlier|old|original|previous|purani|purana|yesterday).{0,32}(?:date|slot|appointment|time|booking|pickup|collect\w*|pass)|(?:slot|date|booking|appointment).{0,28}(?:changed|badl\w*|moved|old|previous|yesterday|original|cancelled|purani)|still.{0,18}yesterday",
    "U3": r"stock|size|shelf|out of shirts|no shirts|no trousers|doesn.t fit",
    "U4": r"scanner|reader|(?:single|one|next|second|another|other|dusre).{0,12}(?:desk|counter|station|window)|window [ab]",
}
EXTRA_TERMS = [
    r"private window|incognito|one browser",
    r"numeric address(?:es)?|by ip|dns|domain names?",
    r"wrong time|wrong clock|hour early|clock drift",
    r"duplicate loan|twice|two loans",
    r"time clash|same (?:published )?(?:time|slot)|overlap",
    r"file size|large (?:scans?|pdfs?|files?)|too large",
    r"waitlist|wait list|at capacity",
    r"saved draft|still.{0,10}draft|draft only",
    r"archive|older (?:issue|article|volume)",
    r"sound|audio|speaker",
    r"expir\w*|vanish\w* early",
    r"same bed|duplicate bed",
    r"breakfast",
    r"wrong amount|outdated fee|old fee",
    r"conversion|half.{0,14}credit",
    r"reminders?",
    r"build volume|printable area|too large",
    r"wrong instrument|retired instrument",
    r"time ?zone|hour earlier",
    r"two (?:queue )?numbers|duplicate request",
    r"holiday",
    r"wrong total|total.{0,13}(?:low|wrong|incorrect)|sum",
    r"disk full|storage|quota|save.{0,12}changes",
    r"wrong discount|smaller|too low|incorrect amount",
    r"old name|surname|name change",
    r"(?:device|connection) limit|registration slots|too many devices",
]
ALIASES = [
    "cuims",
    "wired|lab network|lab pc",
    "biometric|swipe|reader",
    "library|book",
    "exam",
    "scholarship",
    "course|elective",
    "coursework|assignment|learning platform",
    "journal|article|library",
    "projector|auditorium",
    "notice",
    "hostel|housing",
    "meal|mess",
    "loan",
    "exchange",
    "counselling|appointment",
    "3d|print job",
    "microscope|sem lab",
    "mentor",
    "queue|kiosk",
    "attendance",
    "marks|exam|result",
    "compiler|programming|lab",
    "discount|concession",
    "transcript",
    "wi[ -]?fi|wireless",
]
assert len(EXTRA_TERMS) == len(EXTRA) == len(ALIASES)


def hit(rx, q):
    return re.search(r"\b(?:" + rx + r")\b", q, re.I)


def branches(service):
    return [k for k, v in SERVICES.items() if v == service]


def cues(group, q):
    candidates = {k for k, rx in CUES.items() if k[0] == group and hit(rx, q)}
    if group == "F":
        if hit(r"settled|settlement|cleared|bank file", q) and hit(
            r"no entry|missing|isn.t|wasn.t|aren.t|never posted|nothing posted", q
        ):
            candidates.add("F2")
        if hit(r"no reversal|not reversed|no refund", q):
            candidates.discard("F4")
        if hit(r"no (?:final )?settlement|not settled|never settled", q):
            candidates.discard("F2")
        if "F4" in candidates and hit(
            r"(?:current|valid|posted).{0,18}(?:receipt|credit)", q
        ):
            candidates.add("F2")
    if group == "A":
        if (
            "A1" in candidates
            and hit(
                r"preview.{0,18}(?:valid|correct|fine|sahi)|(?:can see|shows?|has|visible).{0,12}(?:seat|room|venue)|seats?.{0,14}(?:valid|correct)",
                q,
            )
            and not hit(
                r"missing|absent|no (?:assigned )?(?:room|seat|venue|centre)", q
            )
        ):
            candidates.discard("A1")
        if (
            "A2" in candidates
            and "A1" not in candidates
            and not hit(
                r"preview|online|before sav\w*|two devices|different devices|both devices|every|each|all papers",
                q,
            )
        ):
            candidates.remove("A2")
    if (
        group == "H"
        and "H1" in candidates
        and hit(r"every device|all devices|everyone|all.{0,15}laptops", q)
    ):
        candidates.discard("H3")
    if (
        group == "U"
        and "U2" in candidates
        and "U4" in candidates
        and not hit(
            r"all|everyone|multiple|several|many|different passes|all passes", q
        )
    ):
        candidates.discard("U4")
    return candidates


def intent(q):
    if hit(
        "what worked|what fixed|fix|solution|resolve|how to solve|how do we solve", q
    ):
        return "fix"
    if hit(
        "check|checks|checked|verify|verification|how to confirm|diagnose|diagnostic", q
    ):
        return "check"
    if hit("what failed|failed attempts?|didn.t work|already tried|what was tried", q):
        return "attempt"
    if hit("prevent|prevention", q):
        return "prevention"
    if hit("how long|duration|time taken", q):
        return "time"
    return "cause"


def topics(q, fallback):
    from app.assistant.response_scope import interpret

    scope = interpret(q, {})
    keys = {
        "causes": "cause",
        "fixes": "fix",
        "checks": "check",
        "failures": "attempt",
        "prevention": "prevention",
        "duration": "time",
    }
    parts = [keys[key] for key in scope.parts if key in keys]
    if not parts:
        return [fallback]
    if len(parts) == 1 and parts == ["cause"] and fallback == "check":
        return ["check"]
    return parts


def route(q, active, history, db):
    codes = set(re.findall(r"\bcu3-\d+\b", q))
    if db is not None and codes:
        if len(codes) != 1 or hit(r"(?:inc|hist|live)-\w+", q):
            return Plan(clarification="Choose one case or ticket at a time."), {
                "planner": "Local"
            }
        code = next(iter(codes)).upper()
        row = db.execute(
            "select branch,service from ii_case_events where edition=%s and event_id=%s",
            (EDITION, code),
        ).fetchone()
        if not row:
            return Plan(
                clarification="That case is unavailable. Check the ID in Procedures."
            ), {"planner": "Local"}
        parts = topics(q, intent(q))
        state = dict(
            edition=EDITION,
            service=row["service"],
            branch=row["branch"],
            topic=parts[0],
            topics=parts,
            example=code,
        )
        return Plan(route="SQL", intent="lookup", focus="casebook", semantic=q), dict(
            intent="lookup", planner="Local", case_ctx=state
        )

    if (
        db is None
        or active
        or hit(
            r"(?:live|hist|inc)-\w+|(?:ticket|incident) (?:number )?\d+|how many|rank|top|list (?:all|the|my|open|closed|resolved|critical)|count|compare|average|total incidents|which block|by block|status of|show me|trend|historical|past cases|similar|previous (?:tickets|cases|incidents)|most common|most frequent|all (?:incidents|issues|cases)|block [a-z]\d|[a-e]\d|sop|incident reports?|incidents|(?<!hall )(?<!exam )tickets|full investigation",
            q,
        )
    ):
        return None
    prior = (history[0].get("case_ctx") or {}) if history else {}
    if prior.get("edition") != EDITION:
        prior = {}
    topic = intent(q)
    forced = None
    prev = prior.get("service")
    if prev in TRIAGE:
        t = TRIAGE[prev]
        if not prior.get("branch"):
            ordinal = re.fullmatch(
                r"(?:option |number |choice )?([1-4])(?:st|nd|rd|th)?[.?! ]*", q.strip()
            )
            if ordinal:
                q = t[f"option_{ordinal[1]}"].lower()
        forced = next(
            (
                t[f"case_{i}"]
                for i in range(1, 5)
                if q.strip(" .?!") == t[f"option_{i}"].lower()
            ),
            None,
        )
    if not forced and hit(
        r"\b(?:how many|what share|what proportion|how much time on average|frequency|give me all|list all|statistics|analytics|median|rank|group by)\b",
        q,
    ):
        return None
    if not forced and hit(
        r"^(?:show|find|list|give me all|count|rank|compare|search)|priority|highest|severity|status of|past (?:month|week|year)|reports? in|where (?:did|is)|how long on average|incident id",
        q,
    ):
        return None
    extra = [
        f"X{i:02}"
        for i, (a, b) in enumerate(zip(ALIASES, EXTRA_TERMS), 1)
        if hit(a, q) and hit(b, q)
    ]
    groups = [g for g, rx in DOMAIN.items() if re.search(r"\b(?:" + rx + r")", q)]
    if len(groups) > 1 or len(extra) > 1:
        return None
    if not forced and hit(
        r"what (?:is|are) (?:the )?(?:location|severity|status)|^(?:get|show|list|find) (?:all |the )?|(?:what|which) percentage|(?:last|this) month|how often|reports by|where is|tickets? (?:in|at)|total number",
        q,
    ):
        return None
    if (
        hit(r"scholarship|concession|discount|loan|mess card|hostel allocation", q)
        and not extra
    ):
        return None
    branch = None
    conflict = False
    if forced:
        service = prev
        branch = forced
        topic = prior.get("topic", "cause")
    elif extra:
        branch = extra[0]
        service = SERVICES[branch]
    elif groups or prev:
        service = SERVICES[groups[0] + "1"] if groups else prev
        group = branches(service)[0][0]
        matches = cues(group, q) if group != "X" else set()
        if not groups and not matches:
            if not (
                hit(
                    r"what worked|what failed|what was the fix|how (?:do|can|should) (?:we|i)|verify|check|cause|why|prevent\w*|how long|what (?:did|should)|solution|fix|evidence|first|second|third|fourth",
                    q,
                )
                and len(q.split()) <= 10
            ):
                return None
            if prev in TRIAGE and re.fullmatch(
                r"(?:the )?(first|second|third|fourth)(?: one)?[.?! ]*", q
            ):
                matches = {
                    group
                    + str(
                        next(
                            i
                            for i, w in enumerate(
                                ("first", "second", "third", "fourth"), 1
                            )
                            if w in q
                        )
                    )
                }
                topic = prior.get("topic", "cause")
            else:
                branch = prior.get("branch")
        if not groups and matches and topic == "cause":
            topic = prior.get("topic", "cause")
        if len(matches) == 1:
            branch = next(iter(matches))
        conflict = len(matches) > 1
        if hit(
            r"pata nahi|malum nahi|not sure|unknown|don.t know|not confirmed|unconfirmed|cannot tell|no idea|unclear|maybe|might be (?:a |an |due)|cannot confirm",
            q,
        ):
            branch = None
        if not branch and service not in TRIAGE:
            return None
    else:
        return None
    if not db.execute(
        "select 1 from ii_case_editions where edition=%s and enabled", (EDITION,)
    ).fetchone():
        return None
    parts = topics(q, topic)
    if (
        prev == service
        and not prior.get("branch")
        and (forced or (not groups and parts == [topic]))
    ):
        parts = prior.get("topics") or [topic]
    ctx = dict(
        edition=EDITION, service=service, topic=parts[0], topics=parts, branch=branch
    )
    meta = dict(
        intent="recommend",
        planner="Local",
        case_ctx=ctx,
        operations=["casebook", *parts],
        filters={"affected_system": service},
    )
    if not branch:
        t = TRIAGE[service]
        choices = [t[f"option_{i}"] for i in range(1, 5)]
        msg = t["if_conflicting"] + " " if conflict else ""
        msg += (
            "Residence network · " if service == "Hostel Wi-Fi" else service + " · "
        ) + t["ask_first"]
        if topic == "check" and group == "F":
            msg = (
                "Check the masked receipt against the final settlement register first. "
                + msg
            )
        meta.update(choices=choices, conflict=conflict)
        return Plan(clarification=msg), meta
    if prev == service and prior.get("branch") == branch and not groups:
        ctx["example"] = prior.get("example")
    return (
        Plan(
            route="HYBRID",
            intent="recommend",
            semantic=q,
            focus="casebook",
            operations=meta["operations"],
        ),
        meta,
    )


def respond(db, p, m):
    ctx = m["case_ctx"]
    q = p.semantic
    pinned = ctx.get("example")
    if pinned and not ctx.get("branch"):
        row = db.execute(
            "select branch,service from ii_case_events where edition=%s and event_id=%s",
            (EDITION, pinned),
        ).fetchone()
        if not row:
            return "This case is unavailable. Check its ID.", [], None
        ctx.update(branch=row["branch"], service=row["service"])
    if pinned:
        result = db.execute(
            "select record from ii_case_events where edition=%s and branch=%s and event_id=%s",
            (EDITION, ctx["branch"], pinned),
        ).fetchone()
    else:
        terms = (
            " | ".join(dict.fromkeys(re.findall("[a-z0-9]{3,}", q)[:48])) or "unknown"
        )
        result = db.execute(
            """select record from ii_case_events where edition=%s and service=%s and branch=%s and model=%s
           order by (embedding OPERATOR(extensions.<=>) %s::extensions.vector)
             - 0.25 * ts_rank_cd(to_tsvector('english',document),to_tsquery('english',%s)) asc,event_id limit 1""",
            (
                EDITION,
                ctx["service"],
                ctx["branch"],
                MODEL,
                json.dumps(embed([q])[0]),
                terms,
            ),
        ).fetchone()
    if not result:
        return "This case edition is unavailable. Please ask again.", [], None
    r = result["record"]
    ctx["example"] = r["id"]
    m["case_example"] = r
    m["steps"].extend(
        [
            "Checked reported observations for competing explanations.",
            (
                "Rechecked the cited case."
                if pinned
                else "Ranked examples from the selected diagnostic branch by text and vector similarity."
            ),
            "Used a synthetic exercise from "
            + EDITION
            + ". Excluded it from incident statistics.",
        ]
    )
    sections = {
        "cause": "Possible cause — " + r["finding"] + " Confirm before acting.",
        "check": r["check"],
        "fix": "What worked in the example — "
        + r["action"]
        + " Verify the same conditions first.",
        "prevention": r["prevention"],
        "time": f"This example took {r['minutes']} minutes. This is not a recovery estimate.",
        "attempt": {
            "failed": "Failed attempt",
            "partial": "Partial result",
            "none_recorded": "No earlier attempt was recorded",
        }[r["attempt_result"]]
        + (" — " + r["attempt"] if r["attempt"] else "."),
    }
    text = "\n\n".join(sections[key] for key in ctx["topics"])
    m["choices"] = [
        v
        for k, v in [
            ("check", "What should I check?"),
            ("fix", "What worked?"),
            ("attempt", "What failed?"),
            ("cause", "Why?"),
        ]
        if k not in ctx["topics"]
    ][:3]
    return text + f"\n\nSynthetic example · {r['id']} · {r['service']}", [], None
