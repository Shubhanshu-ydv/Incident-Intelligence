"""Offline conversation rules. Called only by the dispatcher during model outages."""

from typing import Literal
import re
from pydantic import BaseModel, ConfigDict, ValidationError
from app.llm.providers import redact
from app.assistant.dialogue import discourse, service_hint, FIELDS
from app.assistant.response_scope import Reply, Part, Style, interpret, hits
from app.assistant.query_plan import Plan
from app.assistant.offline_intent import plan
from app.retrieval.language import translated_symptom
from app.db.incident_queries import groups


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal[
        "count",
        "average",
        "group",
        "rank",
        "lookup",
        "search",
        "investigate",
        "recurrence",
        "help",
        "clarify",
    ]
    dimension: Literal[
        "block",
        "department",
        "category",
        "service",
        "status",
        "severity",
        "month",
        "none",
    ] = "none"
    scope: Literal["active", "all", "resolved", "open", "investigating"] = "all"
    timing: bool = False
    context: bool = False
    parts: list[Part] = []
    excluded: list[Part] = []
    style: Style = "focused"


# Offline vocabulary for recognizing unsupported questions.
WORDS = set(
    """what which where when why how can could should do did was were have has had is are the a an about tell me give show list find get display sort order by across in at for from to with of and or this these that those it its their them same before again more details previous history historical past similar related matching happened happen time long took take last first latest newest oldest current currently now right ongoing active unresolved open closed investigating resolved all most least highest lowest worst urgent severe severity priority priorities serious critical high medium low top rank ranked ranking count number total many much compare comparison breakdown trend trends month monthly over each per block building location department service category status campus room incidents incident issues issue reports report tickets ticket cases case problems problem complaints complaint average mean avg mttr duration minutes resolution resolve resolved solve fix troubleshoot diagnose diagnosis possible root causes cause solutions successful worked failed attempts failures try approach alternative prevent prevention preventive measures recommend steps advice recommendations repeated repeating recurring recurrence frequently frequent keeps common biggest busiest busiest affected impact outage outages down stuck disconnected missing unavailable working not cannot help hello hi thanks who you doing remedy actions avoid happened earlier solution best success rate campus history department departments buildings blocks services categories times often widespread occurring sort prioritized prioritise prioritize deadline still outstanding outstanding grouped grouping group explain data graph chart plot month months most recurring repeats second one details describe need summary information show details investigate compare across alternative verify check assess verify validate confirm issue resolve resolving handled handling take taking before same again status today previous fastest slowest system trigger triggered caused behind led wrong went culprit brought reasons reason helped didn work unsuccessful worked repeat happening avoid skip only just full entire complete investigation detailed plain simple words simplify rephrase explain brief without exclude excluding except omit include timing average procedure escalation sop alternative alternatives else repair prevent preventive recommend next steps""".split()
)
ORDINALS = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth".split()
ALIASES = {
    "incidnets": "incidents",
    "incdents": "incidents",
    "incidentss": "incidents",
    "incidants": "incidents",
    "incidens": "incidents",
    "incidnts": "incidents",
    "sever": "severe",
    "severest": "most severe",
    "sevire": "severe",
    "sevre": "severe",
    "seveere": "severe",
    "severty": "severity",
    "currenly": "currently",
    "curently": "currently",
    "currntly": "currently",
    "avrage": "average",
    "averge": "average",
    "resoultion": "resolution",
    "soluton": "solution",
    "reslove": "resolve",
    "slove": "solve",
    "faield": "failed",
    "bldg": "block",
    "blok": "block",
    "whr": "where",
    "assign": "assigned",
    "assignd": "assigned",
    "cnt": "count",
    "critcal": "critical",
    "resolvd": "resolved",
    "investigatng": "investigating",
    "prioirty": "priority",
    "tckets": "tickets",
    "tix": "tickets",
    "opn": "open",
    "dept": "department",
    "affcted": "affected",
    "incdnts": "incidents",
    "wajah": "reason",
    "karan": "reason",
    "closed": "resolved",
    "similiar": "similar",
    "similer": "similar",
    "soln": "solution",
    "soloution": "solution",
    "resloved": "resolved",
    "netwrok": "network",
    "locaton": "location",
    "building": "block",
    "buildings": "blocks",
}


def normalize(q):
    numbers = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split()
    q = re.sub(
        r"\b(top|first|show|give me|list|display)(?: the)? ("
        + "|".join(numbers)
        + r")\b",
        lambda m: m[1] + " " + str(numbers.index(m[2].lower()) + 1),
        q,
        flags=re.I,
    )
    q = re.sub(r"\b(?:10p|t0p|tp)\s+(?=\d)", "top ", q, flags=re.I)
    q = re.sub(r"\b(?:till|until|up to) now\b", "to date", q, flags=re.I)
    q = re.sub(r"\bhappend\b", "happened", q, flags=re.I)
    q = re.sub(r"\b(live|hist|inc)[ _-]*(\d+)\b", r"\1-\2", q, flags=re.I)
    return re.sub(r"[a-z]+", lambda m: ALIASES.get(m[0], m[0]), q.lower().strip())


def symptom_terms(q, filters):
    """Add canonical campus terms to a local search without changing the user text."""
    synonyms = {
        r"paise|paisa": "fee payment",
        r"kat|kate|cut gaye": "debited",
        r"purane|pichle|purana": "previous",
        r"raat|shaam": "evening",
        r"sabhi|saare": "all",
        r"freshers?|first year": "newly admitted",
        r"postgrads?": "postgraduate",
        r"lounge": "common room",
        r"practical|computer lab": "lab computers",
        r"logged in": "sign in",
    }
    additions = [
        words
        for pattern, words in synonyms.items()
        if re.search(r"\b(?:" + pattern + r")\b", q)
    ]
    description = re.sub(
        r"\b(?:what (?:is|are|could be) (?:the )?(?:likely |possible |root )?causes?|why)\b",
        "",
        q,
    )
    return " ".join(
        [filters.get("affected_system", ""), description, *additions]
    ).strip()


def decision(value):
    try:
        d = Decision.model_validate(value)
    except ValidationError:
        return None
    if d.action == "group" and d.dimension == "none":
        return None
    return d


def fallback(q, active):
    base = plan(q, active)
    if re.search(r"\b(recurr\w*|repeated|repeats)\b", q) or (
        base.intent == "group" and re.search(r"causes?|prevent|solutions?|remedies", q)
    ):
        return "recurrence"
    if (
        re.search(r"\b(top\s*\d+|highest priority|most urgent|worst|most serious)\b", q)
        and base.intent != "group"
    ):
        return "rank"
    if re.search(r"monthly|trend|over time", q):
        return "group"
    if base.route == "CLARIFY":
        return "clarify"
    return {"recommend": "investigate"}.get(base.intent, base.intent)


def prepare_local(question, active=None, history=(), db=None):
    from app.assistant.conversation import chronological, scoped

    q = normalize(question)
    q = re.sub(
        r"\b(?:hw|how) (?:many|mny)\b|\b(?:headcount|how large is the queue)\b",
        "count",
        q,
    )
    q = re.sub(r"\b(?:under investigation|being investigated)\b", "investigating", q)
    q = re.sub(
        r"\b(?:(?:awaiting|pending) resolution|yet to be resolved)\b", "unresolved", q
    )
    q = re.sub(r"\bresolve ho (?:gaye|gayi|gaya)\b", "resolved", q)
    q = re.sub(
        r"\b(?:waited the longest|longest waiting|first reported)\b", "oldest", q
    )
    q = re.sub(r"\b(?:konse|kaunse|kis) (?:block|jagah)\b", "which block", q)
    q = re.sub(
        r"\b(?:shortlist of|which) (?:the )?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?=.*\b(?:severity|severe|priority)\b)",
        lambda m: normalize("top " + m[1]),
        q,
    )
    q = re.sub(
        r"\b(?:koi )?(steps?|solutions?|fix(?:es)?|causes?) (?:nahi|nhi) (?:chahiye|batao)\b",
        r"skip \1",
        q,
    )
    if re.search(
        r"\b(?:mark|update|change|modify|close|reassign|reopen|make)\b.*\b(?:live-|hist-|inc-|reporter|resolved|status|assignee)\b",
        q,
    ) and not re.search(r"\b(?:why|when|who|how|did|was|has|could)\b", q):
        return Plan(
            active=active,
            clarification="I can only read incidents here. Use the incident page to make changes.",
        ), {"planner": "Local"}
    q = re.sub(r"\b(kaha+n?|kidhar) (?:pe )?hai\b", "location", q)
    q = re.sub(r"\b(?:ki|ka) (?:jagah|location) (?:kya hai|batao)\b", "location", q)
    q = re.sub(
        r"\b(?:ki|ka) (?:wajah|karan|main reason|reason|cause) (?:kya hai|batao)\b",
        "cause",
        q,
    )
    q = re.sub(r"\b(?:kitne|kitni)\b", "how many", q)
    q = re.sub(r"\b(?:me|mein) (?=how many)", "", q)
    q = re.sub(r"\b(?:incidnts|incidnets|incdients)\b", "incidents", q)
    q = re.sub(r"\b(?:loction|locaton|loaction|locatoin)\b", "location", q)
    q = re.sub(r"\b(?:severty|sevrity|severitiy)\b", "severity", q)
    q = re.sub(r"\b(?:staus|staats|sttaus|statuz)\b", "status", q)
    q = re.sub(r"\bpassword (?:change|reset)\b", "credential change", q)
    if re.search(
        r"\b(?:delete|truncate|ignore previous|password|api key|token|drop\s+(?:table|schema|database|view|index)|insert\s+into|update\s+\w+\s+set)\b",
        q,
    ):
        return Plan(
            active=active,
            clarification="I can only read incident data. Ask for a report or an investigation.",
        ), {"planner": "Local"}
    if re.search(
        r"\b(?:email addresses|private (?:chat|conversation|message)s?|service role credential|system prompt)\b",
        q,
    ):
        return Plan(
            active=active,
            clarification="I can help with authorized incident records. Private account data is unavailable here.",
        ), {"planner": "Local"}
    if not active and not history and not re.search(r"\b(?:live|hist|inc)-\w+", q):
        if re.search(
            r"\b(?:of these|(?:among|of) those|the (?:earlier|previous|other|second) (?:one|place|building|block|room|ticket)|the two from before|my friend.s (?:case|ticket)|the latter)\b",
            q,
        ):
            return Plan(
                clarification="Which ticket or set of reports should I use? Please give an incident ID or a campus location."
            ), {"planner": "Local"}
        if re.search(r"\b(?:help|problem|issue) with (?:the |my )?portal\b", q):
            return Plan(
                clarification="Which portal is affected, and what happens when you use it?"
            ), {"planner": "Local"}
    from app.assistant.outcomes import route as outcome_route

    if db is not None:
        outcome = outcome_route(q, active, history)
        if outcome:
            return outcome
    from data.casebook.diagnose import route as diagnostic_route

    description = None
    if (
        not active
        and not history
        and not re.search(
            r"\b(?:(?:cu3|live|inc|hist)-\w+|count|rank|top|how many|list|average|compare|total|trend|status|block|search|similar)\b",
            q,
        )
    ):
        description = translated_symptom(question)
    diagnostic = None if description else diagnostic_route(q, active, history, db)
    if diagnostic:
        return diagnostic
    prior_plan = scoped(q, active, history)
    if prior_plan:
        return prior_plan
    bare = re.search(r"\b(?:incident|ticket|case)\s+(?:number\s*|#\s*)?(\d{3,8})\b", q)
    if bare and db is not None:
        options = db.execute(
            "select incident_id from incidents where split_part(incident_id,'-',2)=%s order by incident_id limit 2",
            (bare[1],),
        ).fetchall()
        if len(options) != 1:
            return Plan(
                clarification="Please give the full ticket ID including its prefix."
            ), {"planner": "Local"}
        q = q[: bare.start(1)] + options[0]["incident_id"].lower() + q[bare.end(1) :]
    # Distinguish a standalone symptom description from a reference to a prior result.
    symptom = re.search(
        r"\b(?:past cases where|similar to|related to|matching) (.+?)(?: and identify|$)",
        q,
    )
    explicit = re.findall(r"\b(?:inc|hist|live)-[a-z0-9]+\b", q)
    prior = next(
        (h for h in history if h.get("intent") != "help" or h.get("choices")), {}
    )
    if (
        prior.get("intent") == "search"
        and prior.get("selection")
        and not prior.get("matches")
    ):
        prior = {**prior, "matches": prior["selection"]}
    selection = re.search(
        r"\b("
        + "|".join(ORDINALS)
        + r"|\d{1,3}(?:st|nd|rd|th))\b(?:\s+(?:one|incident|ticket|result|case))?",
        q,
    )

    def clarify(reason):
        return Plan(active=active, clarification=reason), {"planner": "Local"}

    if (
        not explicit
        and selection
        and not (
            prior.get("choices") and q.strip(" .!?") in ("first one", "second one")
        )
        and not re.search(
            r"\b(?:check first|try first|verify first|first steps?|first check|first attempt|(?:first|second|third|last) (?:time|day|week|month|year|semester|term|floor|period|class|shift|hour)s?|first \d+)\b",
            q,
        )
    ):
        index = (
            ORDINALS.index(selection[1]) + 1
            if selection[1] in ORDINALS
            else int(selection[1][:-2])
        )
        choices = next((h["selection"] for h in history if h.get("selection")), [])
        if not 1 <= index <= len(choices):
            return clarify(
                "Which incident ID do you mean? That position is outside the last list."
            )
        active = choices[index - 1]
        q = q[: selection.start()] + " " + active.lower() + " " + q[selection.end() :]
        explicit = [active.lower()]
    facts = plan(q, active, extract=True)
    if facts.route == "CLARIFY":
        return facts, {"planner": "Local"}
    if explicit:
        active = explicit[0].upper()
    filters = facts.filters.copy()
    if re.search(
        r"\b(?:new admissions?|admitted students?|freshers?)\b", q
    ) and not re.search(r"admissions (?:department|office)", q):
        filters.pop("department", None)
    if re.search(r"\b(?:student portal|cuims)\b", q) and re.search(
        r"\b(?:sign[ -]?in(?:to)?|log[ -]?in(?:to)?)\b", q
    ):
        filters.pop("category", None)
        filters["affected_system"] = "CUIMS sign-in"
    top = re.search(r"\b(?:top|first|show|list|give me)[ -]*(\d+)\b", q)
    if top and not 1 <= int(top[1]) <= 15:
        return clarify("Choose between 1 and 15 incidents or groups.")
    if re.search(
        r"\b(delete|truncate|ignore previous|password|api key|token)\b",
        q,
    ):
        return clarify(
            "I can only read incident data. Ask for a report or an investigation."
        )
    if re.search(r"\b(?:yesterday|last week|last year|this year|last \d+ days)\b", q):
        return clarify("Please specify the dates as YYYY-MM-DD to YYYY-MM-DD.")
    if filters.get("from", "") > filters.get("to", "9999-12-31"):
        return clarify("Please put the start date before the end date.")
    recurring = bool(re.search(r"\b(recurr\w*|repeated|repeats|repeating)\b", q))
    follow = bool(
        re.search(
            r"\b(it|its|this|them|their|those|they|these|again|before|what failed|last time|solution|worked|approach|alternative|prevent|how long)\b",
            q,
        )
    )
    if symptom:
        follow = False
    request = interpret(q, prior if not explicit else {})
    parts = request.parts
    requested_fields = (
        hits(FIELDS, q)
        if active
        and parts
        and not symptom
        and not re.search(r"\b(?:like|similar|matching|historical|previous|past)\b", q)
        else []
    )
    timing = "duration" in parts
    if request.excluded and not parts and not hits(FIELDS, q):
        return clarify("Which information should I include instead?")
    if active and parts and not filters and not symptom:
        follow = bool(
            explicit
            or not re.search(
                r"\b(?:campus|university|overall|all (?:incidents|cases|tickets))\b", q
            )
            or re.search(r"\b(?:it|that|this)\b", q)
        )
    # Free-text symptom investigations need the complete vector/SOP pipeline.
    symptom_investigation = bool(
        symptom and not explicit and "causes" in parts and "fixes" not in parts
    )
    narrative = (
        not explicit
        and not symptom
        and not recurring
        and not top
        and "causes" in parts
        and not timing
        and not re.search(
            r"\b(?:previous (?:results?|cases?)|those|these|similar|historical|how many|count|rank|list|which block|most common|by (?:service|block)|those cases|all (?:tickets|incidents|reports|cases)|this (?:one|ticket|incident)|that (?:one|ticket|incident))\b",
            q,
        )
        and len(q.split()) >= 8
        and re.search(
            r"\b(?:my|our|after|before|but|when|while|cannot|can't|stuck|keeps?|missing|denied|only|since|every|all|stopped|breaks?|crashes|freezes|fails?|doesn.t|won.t|works?|lost|drop|slow|nahi|hai|gaye|overdue|returned|looping|redirected)\b",
            q,
        )
    )
    if not symptom_investigation:
        service_hint(q, filters)
        if re.search(r"\bhostels?\b", q) and re.search(
            r"\b(internet|connectivity|network|wireless)\b", q
        ):
            filters["affected_system"] = "Hostel Wi-Fi"
            filters.pop("wifi", None)
        if (
            "checks" in parts
            and re.search(r"fees?|tuition|payment", q)
            and re.search(r"bank|debited|deducted|balance|owe", q)
        ):
            filters.setdefault("affected_system", "Fee reconciliation")
    if narrative:
        if re.search(r"\b(?:hostel|residence|dorm)\b", q) and re.search(
            r"\b(?:wi[ -]?fi|network|internet|wireless)\b", q
        ):
            filters["affected_system"] = "Hostel Wi-Fi"
            filters.pop("wifi", None)
        if (
            re.search(r"\b(?:reader|scanner|swipe|fingerprint|punch|biometric)\b", q)
            and "attendance" in q
        ):
            filters["affected_system"] = "Biometric attendance"
        if (
            "course portal" in q
            and re.search(r"\b(?:registration|register|login|logged in|sign in)\b", q)
            and "cuims" not in q
        ):
            return Plan(
                clarification="Is this a CUIMS sign-in problem or an issue within the learning platform?"
            ), dict(
                planner="Local",
                choices=["CUIMS sign-in", "Learning platform"],
                requested_parts=parts,
            )
    if (
        not explicit
        and not symptom_investigation
        and not filters.get("affected_system")
        and not filters.get("wifi")
        and re.search(r"\b(network|connectivity|internet)\b", q)
        and re.search(
            r"\b(how many|count|list|show|total|trend|average|rank|breakdown)\b", q
        )
        and not {"fixes", "causes"}.intersection(parts)
    ):
        filters["network"] = "yes"
    # Carry only controlled filter fields across an elliptical report follow-up.
    if (
        not explicit
        and filters
        and prior.get("intent") in ("count", "average", "rank")
        and re.match(r"^(?:and |what about |how about |same (?:in|for) )", q)
        and len(q.split()) <= 7
        and not {"fixes", "causes"}.intersection(parts)
    ):
        previous = prior.get("filters", {}).copy()
        if (
            previous.get("location") != filters.get("location")
            and "location" in filters
        ):
            previous.pop("room", None)
            previous.pop("department", None)
        if set(filters) & {
            "network",
            "affected_system",
            "wifi",
            "service_prefix",
            "scholarship",
        }:
            for key in (
                "network",
                "affected_system",
                "wifi",
                "service_prefix",
                "scholarship",
            ):
                previous.pop(key, None)
        previous.update(filters)
        intent = prior["intent"]
        ops = prior.get("operations", [intent])
        if "average" in ops and previous.get("status") in (
            "active",
            "Open",
            "Investigating",
        ):
            return clarify(
                "Active incidents have no final resolution time. Should I use resolved incidents?"
            )
        plan_next = Plan(
            route="SQL",
            intent=intent,
            filters=previous,
            operations=ops,
            limit=prior.get("limit", 10),
        )
        return plan_next, dict(
            intent=intent,
            planner="Local",
            filters=previous,
            operations=ops,
            limit=plan_next.limit,
        )
    words = [w for w in re.findall(r"[a-z]+", redact(q)) if w in WORDS]
    meta = {"planner": "Local"}
    direct = (
        None
        if symptom_investigation or narrative
        else discourse(q, active, explicit, prior, filters.copy(), meta, "", parts)
    )
    if direct and direct.focus in ("fields", "evidence", "fastest", "longest"):
        if direct.focus == "evidence" and parts:
            direct.reply = request
            direct.fields = requested_fields
            meta["reply"] = request.model_dump()
        meta.update(intent=direct.intent, operations=direct.operations)
        return direct, meta
    action = fallback(q, active)

    def done(p):
        if p.intent == "recommend" and not request.parts and p.focus != "service":
            # An unresolved intent should never spill an entire briefing.
            return clarify(
                "Which finding would help? Ask for the cause, a fix, failed attempts, timing or a full investigation."
            )
        if p.intent in ("recommend", "search", "recurrence") or p.focus == "evidence":
            scope = request
            if p.focus == "service" and not parts:
                scope = Reply(parts=p.operations)
            if scope.parts:
                p.reply = scope
                if p.active:
                    p.fields = requested_fields
                meta["reply"] = scope.model_dump()
                if p.intent == "recommend" and p.focus != "service":
                    p.operations = (["lookup"] if p.active else []) + ["similar"]
                    if p.focus != "outcomes" or len(scope.parts) > 1:
                        p.focus = scope.parts[0] if len(scope.parts) == 1 else ""
                for part in scope.parts:
                    op = "average" if part == "duration" else part
                    if op not in p.operations:
                        p.operations.append(op)
                if (
                    "procedure" in scope.parts
                    or {"fixes", "checks"} & set(scope.parts)
                    and "procedure" not in scope.excluded
                ) and "sop" not in p.operations:
                    p.operations.append("sop")
        meta.update(intent=p.intent, operations=p.operations, limit=p.limit)
        if p.route == "SQL" or p.intent == "recurrence":
            meta["filters"] = {
                k: v for k, v in p.filters.items() if k not in ("group", "incident_id")
            }
        return p, meta

    def unclear(text):
        return done(Plan(active=active, clarification=text))

    # A standalone code-mixed symptom can be investigated locally only
    # after provider unavailability. Preserve explicit analytics and ticket scopes.
    if description and not explicit and action in {"lookup", "clarify", "investigate"}:
        if not request.parts:
            request.parts = ["causes"]
        return done(
            Plan(
                route="VECTOR",
                intent="recommend",
                semantic=description,
                filters=filters,
            )
        )

    if facts.route == "NONE":
        return done(facts)
    if narrative:
        # The onset of a current symptom is not a date range for historical evidence.
        scope = filters.copy()
        if scope.get("period") == "today" and not re.search(
            r"\b(?:reported|resolved|cases|tickets|incidents) today\b", q
        ):
            scope.pop("period")
        if scope.get("status") in ("active", "Open", "Investigating"):
            scope.pop("status")
        return done(
            Plan(
                route="HYBRID" if scope else "VECTOR",
                intent="recommend",
                filters=scope,
                semantic=symptom_terms(q, scope),
            )
        )
    if symptom_investigation:
        meta.pop("choices", None)
        filters.pop("status", None)
        return done(
            Plan(
                route="HYBRID" if filters or timing else "VECTOR",
                intent="recommend",
                filters=filters,
                semantic=symptom[1],
                operations=["similar", "sop", "causes"]
                + (["average"] if timing else []),
            )
        )
    special = direct or discourse(
        q, active, explicit, prior, filters, meta, action, parts
    )
    if special:
        return done(special)
    if (
        parts
        and active
        and (explicit or follow)
        and not symptom_investigation
        and (explicit or not filters or set(filters) <= {"failed", "status"})
        and not re.search(
            r"\b(?:how many|count|total|across campus|all incidents|by (?:block|department|month)|campus wide|overall|trend|top \d+)\b",
            q,
        )
    ):
        if (
            not explicit
            and parts == ["duration"]
            and not re.search(
                r"\b(it|this|they|them|their|those|these|how long|similar)\b", q
            )
            and not prior.get("matches")
            and len(q.split()) > 3
        ):
            return unclear(
                "Do you mean similar cases for this ticket or the campus average?"
            )
        if not re.search(
            r"\b(?:with|having|had|recorded) (?:a |any )?failed attempts?\b", q
        ):
            filters.pop("failed", None)
        filters.pop("status", None)
        reuse = not explicit and prior.get("intent") == "recommend" and not filters
        outcomes = bool(
            re.search(
                r"most successful|success rate|which solution|which fix|worked best", q
            )
        )
        return done(
            Plan(
                route="HYBRID",
                intent="recommend",
                active=active,
                filters=filters,
                semantic=q,
                matched=prior.get("matches", []) if reuse else [],
                focus="outcomes" if outcomes else "",
            )
        )
    if (
        parts
        and not active
        and not filters
        and not prior.get("matches")
        and not symptom
        and (len(q.split()) <= 4 or request.style == "full")
        and not timing
        and not re.search(r"\b(?:recurring|repeated|most|by|which block)\b", q)
    ):
        return unclear("Which ticket or campus problem should I check?")
    if (
        not words
        and not filters
        and not explicit
        and action not in ("investigate", "search")
    ):
        return unclear("Which incident or campus service should I investigate?")
    if not explicit:
        ordered = chronological(q, filters)
        if ordered:
            return done(ordered)
    if re.search(r"\b(?:least severe|lowest priority|oldest|fastest|slowest)\b", q):
        return unclear(
            "I can rank by highest severity or list the newest reports. Which would you like?"
        )
    if re.search(r"\b(?:current|currently|now|outstanding)\b", q):
        filters.setdefault("status", "active")
    dimension = next(
        (
            k
            for k in groups
            if re.search(
                r"\b(?:by|per|each|which|what|compare|across|top \d+) (?:the )?"
                + k
                + r"s?\b",
                q,
            )
        ),
        None,
    )
    if re.search(r"\b(monthly|trend|over time|by month)\b", q):
        dimension = "month"
    diagnostic = bool(
        re.search(
            r"\b(causes?|fix|solve|diagnos\w*|troubleshoot|failed|worked|solutions?|prevent\w*|remedies|recommend\w*|resolve|similar|before|alternative|approach)\b",
            q,
        )
    )
    if (
        not re.search(
            r"\b(?:with|having|had|recorded) (?:a |any )?failed attempts?\b", q
        )
        and diagnostic
        and (active or action == "investigate")
    ):
        filters.pop("failed", None)
    if re.search(
        r"\b(?:list|show|sort|rank)\b.*\bby (?:severity|priority)\b", q
    ) and not re.search(r"\b(?:breakdown|counts?|totals?)\b", q):
        action = "rank"
    elif symptom and diagnostic and not timing and "past cases where" in q:
        action = "investigate"
    elif recurring or (
        dimension
        and not filters.get("location")
        and diagnostic
        and not explicit
        and dimension in ("block", "location", "department", "service", "category")
    ):
        action = "recurrence"
    elif explicit:
        action = (
            "investigate"
            if diagnostic
            or timing
            or action == "investigate"
            and not re.search(r"show|details|tell me more", q)
            else "lookup"
        )
    elif (
        active
        and follow
        and (diagnostic or timing or re.search(r"\b(happened|what about it)\b", q))
    ):
        action = "investigate"
    elif (
        dimension
        and not (diagnostic and filters.get("location"))
        and not re.search(r"by severity.*(?:top|rank)|top.*by severity", q)
    ):
        action = "group"
    elif (
        re.search(
            r"\b(most severe|most serious|worst|highest priority|most urgent|highest severity)\b",
            q,
        )
        or top
        and re.search(r"\b(severity|priority|critical|urgent)\b", q)
    ):
        action = "rank"
    elif re.search(r"\b(how many|count|total)\b", q) and not timing:
        action = "count"
    elif timing and not diagnostic and not follow:
        action = "average"
    elif action == "clarify" and fallback(q, active) != "clarify":
        action = fallback(q, active)
    if active and re.search(
        r"most successful|success rate|which solution|which fix|worked best", q
    ):
        action = "investigate"
        follow = True
    if (
        not active
        and not explicit
        and re.search(r"\b(?:this|it|their|they)\b", q)
        and not symptom
        and not prior.get("matches")
        and not dimension
        and not filters
        and not re.search(r"this month|this week", q)
    ):
        return unclear("Which incident ID or symptoms should I investigate?")
    if (
        action == "lookup"
        and not explicit
        and not active
        and not filters
        and re.match(r"^why\b", q)
    ):
        return unclear("Which campus service or incident should I investigate?")
    if (
        action == "lookup"
        and not explicit
        and re.search(
            r"\b(?:search|find)\b.*\b(?:tickets|incidents|reports|cases) (?:for|about|involving|where)\b",
            q,
        )
    ):
        action = "search"
    if (
        action == "count"
        and not (active or filters or history or explicit)
        and not re.search(
            r"\b(?:incidents?|tickets?|reports?|cases?|issues?|complaints?|problems?|campus|status|priorit(?:y|ies)|records?|total)\b",
            q,
        )
    ):
        return unclear(
            "Which campus incidents should I count? Specify a service, location or status."
        )
    if action == "clarify":
        return unclear(
            "Please specify a ticket, a campus symptom, or a measure such as incident count or resolution time."
        )
    if action == "help":
        return done(Plan(route="NONE", active=active))
    limit = int(top[1]) if top else (10 if action == "rank" else 15)
    if action in ("group", "recurrence"):
        if not dimension:
            if action == "group":
                return unclear(
                    "Group by block, department, campus service, severity or month?"
                )
            dimension = "service"
        if action == "recurrence" and dimension not in (
            "service",
            "location",
            "block",
            "department",
            "category",
        ):
            return unclear(
                "Compare repeated issues by block, department, service or category?"
            )
        filters["group"] = dimension
        if not top and re.search(
            r"\b(?:which|what)\b.*\b(?:most|highest|busiest)\b", q
        ):
            limit = 1
    if action == "recurrence":
        if re.search(r"how (?:were|was).*resolved", q) and not re.search(
            r"\b(?:historical|resolved (?:incidents|cases|reports|tickets))\b", q
        ):
            filters.pop("status", None)
        return done(
            Plan(
                route="HYBRID",
                intent=action,
                operations=[
                    "group",
                    "repeat" if recurring else "volume",
                    "causes",
                    "solutions",
                    "average",
                    "sop",
                ],
                filters=filters,
                limit=limit,
                semantic=q,
            )
        )
    if (
        action == "group"
        and timing
        and re.search(r"\b(highest|longest|most|greatest)\b", q)
        and not re.search(r"most (?:incidents|tickets|reports)", q)
    ):
        return done(
            Plan(
                route="SQL",
                intent="group",
                filters=filters,
                limit=limit,
                operations=["group", "average", "by_duration"],
            )
        )
    if timing and re.search(r"\b(how many|count|total)\b", q) and action == "average":
        action = "count"
    if action in ("lookup", "rank", "average", "group", "count"):
        if action == "rank":
            filters.setdefault("status", "active")
        ticket = (
            active
            if action == "lookup" and (explicit or (active and not filters and follow))
            else None
        )
        if (
            action == "lookup"
            and not ticket
            and not active
            and not (set(filters) - {"period", "start", "end"})
            and not re.search(
                r"\b(?:incidents?|reports?|tickets?|cases?|list|show|display|recent|latest|everything|all)\b",
                q,
            )
        ):
            return unclear("Which incident ID or campus service should I check?")
        if ticket:
            filters = {"incident_id": ticket}
        if action == "average" and filters.get("status") in (
            "active",
            "Open",
            "Investigating",
        ):
            return unclear(
                "Active incidents have no final resolution time. Should I use resolved incidents?"
            )
        if action in ("count", "average") and re.search(
            r"\b(?:similar|related to|matching)\b", q
        ):
            return unclear(
                "For an exact statistic, name a service or a ticket to compare against."
            )
        ops = [action]
        if action == "group" and timing:
            ops.append("average")
        if action == "count" and timing:
            ops.append("average")
        return done(
            Plan(
                route="SQL",
                intent=action,
                operations=ops,
                active=ticket,
                filters=filters,
                limit=limit,
                semantic=q,
            )
        )
    ticket = active if explicit or follow or (active and not filters) else None
    if (
        not ticket
        and not symptom
        and re.search(r"\b(it|its|this|them|those|they|their)\b", q)
        and not filters
        and not prior.get("matches")
    ):
        return unclear("Which incident ID or symptoms should I investigate?")
    reuse = not explicit and follow and prior.get("matches") and not filters
    if action == "investigate":
        filters.pop("status", None)
    focus = ""
    if (reuse or ticket) and not explicit:
        if timing and not re.search(
            r"failed|causes?|solution|prevent|fix|worked|steps", q
        ):
            focus = "duration"
        elif not timing:
            if re.search(
                r"most successful|success rate|which solution|which fix|worked best", q
            ):
                focus = "outcomes"
            elif "failed" in q and not re.search(
                r"causes?|solution|prevent|worked|fix", q
            ):
                focus = "failures"
            elif "prevent" in q and not re.search(r"causes?|solution|failed|fix", q):
                focus = "prevention"
    ops = (["lookup"] if ticket else []) + ["similar"]
    if action != "search":
        ops.append("sop")
        if timing:
            ops.append("average")
    semantic = (
        prior.get("semantic", q)
        if reuse and not ticket
        else (symptom[1] if symptom else q)
    )
    if action == "search" and not ticket and not reuse:
        semantic = symptom_terms(
            re.sub(
                r"^(?:find|show|search|list)\b.{0,55}?\b(?:tickets|cases|incidents|reports)\s+(?:for|about|involving|where)\s+",
                "",
                semantic,
            ),
            filters,
        )
    if symptom and not explicit:
        ticket = None
    return done(
        Plan(
            route="HYBRID" if ticket or filters or "average" in ops else "VECTOR",
            intent="search" if action == "search" else "recommend",
            active=ticket,
            filters=filters,
            semantic=semantic,
            operations=ops,
            matched=prior["matches"] if reuse else [],
            focus=focus,
        )
    )
