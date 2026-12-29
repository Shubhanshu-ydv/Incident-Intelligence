"""Rule-based fallback used only without an available planner."""

import re
from datetime import date
from data.campus import SPACES, CATEGORIES, SERVICES
from app.assistant.query_plan import Plan
from app.db.incident_queries import groups


def plan(q, active=None, *, extract=False):
    s = q.lower().strip()
    ids = set(re.findall(r"\b(?:INC|LIVE|HIST)-[A-Z0-9]+\b", q.upper()))
    p = Plan(active=next(iter(ids)) if len(ids) == 1 else active)
    if len(ids) > 1:
        return Plan(clarification="Choose one incident at a time.")
    if re.fullmatch(r"(hi|hello|thanks|help|what can this assistant do)[!? .]*", s):
        return Plan(route="NONE", active=active)
    f = p.filters
    for key, options in [
        ("severity", "Low Medium High Critical"),
        ("status", "Open Investigating Resolved"),
    ]:
        for v in options.split():
            if re.search(r"\b" + v.lower() + r"\b", s):
                f[key] = v
    blocks = set()
    for code in re.findall(r"\b(?:[a-e]{1,2}[- ]?\d{1,2}|\d[a-z])\b", s):
        if code == "3d":
            continue
        key = code.replace("-", "").replace(" ", "").upper()
        blocks.add("C3 Annexe" if key == "C3" else key)
    for place in {x["location"] for x in SPACES}:
        if len(place) > 3 and re.search(r"\b" + re.escape(place.lower()) + r"\b", s):
            blocks.add(place)
    if len(blocks) > 1 or blocks - {x["location"] for x in SPACES}:
        return Plan(
            clarification="Choose one documented campus block, or ask for counts by block."
        )
    if blocks:
        f["location"] = next(iter(blocks))
    room = re.search(r"\broom\s*(?:no\.?\s*)?(\d{3})\b", s)
    if room:
        f["room"] = room[1]
    for d in {x["department"] for x in SPACES}:
        if re.search(r"\b" + re.escape(d.lower()) + r"\b", s):
            f["department"] = d.lower()
    # Distinguish a service mentioned in a filter from words inside a symptom description.
    exact = re.search(
        r"\b(how many|count|list|show|total|compare|average|mttr|group|trend|most|top)\b",
        s,
    )
    if (exact or extract) and "past cases where" not in s:
        for category in CATEGORIES:
            if re.search(
                r"\b" + re.escape(category.lower()) + r"\b", s
            ) and category.lower() != f.get("department"):
                f["category"] = category
        for service in SERVICES:
            if service["name"].lower() in s:
                f["affected_system"] = service["name"]
        aliases = {
            r"\bcuims (?:login|sign in|logins)\b": "CUIMS sign-in",
            r"\b(?:biometric|fingerprint)\b": "Biometric attendance",
            r"\b(?:hall tickets?|admit cards?)\b": "Admit cards",
            r"\b(?:fee payment|tuition payment|fee payments|payment reconciliation)\b": "Fee reconciliation",
            r"\b(?:fee discount|fee concession|tuition discount)\b": "Fee concessions",
            r"\b(?:hostel mess|meal plan|mess card)\b": "Mess entitlement",
            r"\b(?:timetable|elective enrolment)\b": "Course enrolment",
            r"\b(?:transcripts?|transcript order)\b": "Transcript requests",
            r"\b(?:assignments?|coursework)\b": "Learning platform",
            r"\b(?:projector|projection)\b": "Auditorium projection",
            r"\b(?:3d print|3d printing)\b": "3D printing lab",
            r"\b(?:exam registration|exam form)\b": "Exam portal",
            r"\b(?:exam results?|grade release)\b": "Exam results",
            r"\b(?:student support tickets?|walk-in requests?)\b": "Student help desk",
            r"\b(?:journal access|e-journals?)\b": "Digital library",
            r"\b(?:library books?|book returns?)\b": "Library circulation",
        }
        if "affected_system" not in f:
            matches = {name for expr, name in aliases.items() if re.search(expr, s)}
            if len(matches) > 1:
                return Plan(clarification="Which campus service should I count first?")
            if matches:
                f["affected_system"] = matches.pop()
        if (
            re.search(r"\b(?:library|libraries)\b", s)
            and "location" not in f
            and "affected_system" not in f
            and "wifi" not in s
            and "wi-fi" not in s
        ):
            f["location"] = "Central Library"
        if re.search(r"\bcuims\b", s) and "affected_system" not in f:
            f["service_prefix"] = "CUIMS"
        if re.search(r"\bhostels?\b", s) and not blocks:
            f["residence"] = "yes"
        if re.search(r"\bwi[ -]?fi\b", s) and "affected_system" not in f:
            f["wifi"] = "yes"
        if re.search(r"\bexams?\b", s) and "affected_system" not in f:
            f["category"] = "Examinations"
        if "biometric" in s:
            f["affected_system"] = "Biometric attendance"
        if (
            "scholarship" in s
            and "scholarships" not in s
            and "affected_system" not in f
        ):
            f["scholarship"] = "yes"
    if re.search(r"\bverified\b", s) and re.search(
        r"\b(?:count|how many|average|mean|mttr|total)\b", s
    ):
        f["verified"] = "yes"
    if re.search(
        r"\bopen (?:and|or|plus) investigating\b|\binvestigating (?:and|or|plus) open\b",
        s,
    ):
        f["status"] = "active"
    elif re.search(r"\bopen\b.*\b(?:excluding|except|without) investigating\b", s):
        f["status"] = "Open"
    if "historical" in s:
        f["status"] = "Resolved"
    if re.search(r"\b(ongoing|active|unresolved)\b", s):
        f["status"] = "active"
    if re.search(r"(previous|last) (calendar )?month", s):
        f["period"] = "last"
    if "this month" in s:
        f["period"] = "this"
    if "today" in s and (
        f.get("status") != "active"
        or re.search(
            r"\b(?:reported|logged|raised|filed|created|opened|since|from) (?:earlier )?today\b",
            s,
        )
    ):
        f["period"] = "today"
    for key, v in zip(["from", "to"], re.findall(r"\b\d{4}-\d\d-\d\d\b", s)):
        try:
            f[key] = date.fromisoformat(v).isoformat()
        except ValueError:
            return Plan(clarification="Use a valid date in YYYY-MM-DD format.")
    if "failed attempt" in s:
        f["failed"] = "yes"
    if not p.active and "department" in s and "department" not in f:
        match = re.search(r"\b(?:in|for) ([a-z ]{1,50}) department\b", s)
        if match:
            f["department"] = match[1].strip()
        elif (
            "by department" not in s
            and "compare department" not in s
            and "which department" not in s
            and "what department" not in s
            and "per department" not in s
            and "each department" not in s
        ):
            return Plan(clarification="Name a department or group by department.")
    if re.search(r"\b(yesterday|last week|last year|this year|last \d+ days)\b", s):
        return Plan(clarification="Specify the date range as YYYY-MM-DD to YYYY-MM-DD.")
    if extract:
        if (
            re.search(r"\b(?:in|at|for|block) (?:block )?[a-z]{1,3}\d+\b", s)
            and not blocks
        ):
            return Plan(clarification="Which documented campus location do you mean?")
        p.route = "SQL"
        return p
    aggregate = re.search(
        r"how many|\bcount\b|average|\bavg\b|mean |mttr|most |trend|group|breakdown|total|compare",
        s,
    )
    search = re.search(
        r"(?:related to|similar to|about|where|matching) (.+?)(?: in (?=(?:block )?(?:[a-e]{1,2}[- ]?\d{1,2}\b|3a\b|central library|nek chand|sukhna|tagore|zakir))| during (?:the |last |this )| and identify|$)",
        s,
    )
    if search and not ids and active and not re.search(r"\b(it|this|that)\b", s):
        p.active = None
    if search and "where " in s and "past cases" in s:
        f = {k: v for k, v in f.items() if k in ("location", "room")}
        p.filters = f
        aggregate = None
    if (
        aggregate
        and f.get("group") is None
        and re.search(r"\b(in|at) (?:block )?[a-z]{1,2}\d+\b", s)
        and not blocks
    ):
        return Plan(clarification="Which campus location do you mean?")
    # An average can be one part of an investigation. Resolve the ticket and
    # find the evidence set before computing any statistics about that set.
    asks_mean = bool(re.search(r"\b(average|avg|mean|mttr)\b", s))
    related = re.search(
        r"\b(similar|comparable|related|matching|these|those|such|their|for it|for this)\b",
        s,
    )
    investigation = re.search(
        r"\b(resolve|solve|fix|troubleshoot|diagnos\w*|root causes?|solutions?|remedies|what failed|what worked|how (?:can|should|do) we)\b",
        s,
    )
    mean_followup = p.active and re.match(
        r"^(?:and |what about |how about )(?:the )?(?:average|mean|mttr|avg)\b", s
    )
    if asks_mean and (
        ids
        or related
        or mean_followup
        or (investigation and re.search(r"\b(it|this|that|its)\b", s))
    ):
        if not p.active:
            return Plan(
                clarification="Which incident ID should I use to find similar resolved cases and average their resolution times?"
            )
        # A request to describe failures is not a constraint on the sample.
        if not re.search(
            r"\b(?:with|having|that (?:had|recorded)) (?:a |any )?failed attempts?\b", s
        ):
            f.pop("failed", None)
        p.filters = {
            k: v
            for k, v in f.items()
            if k
            in (
                "location",
                "department",
                "room",
                "period",
                "from",
                "to",
                "severity",
                "failed",
            )
        }
        p.route = "HYBRID"
        p.intent = "recommend"
        p.semantic = q
        p.operations = ["lookup", "similar", "sop", "average"]
        return p
    top = re.search(r"\btop[\s-]+(\d+)\b", s)
    severity_order = re.search(
        r"\b(?:most (?:severe|critical|serious)|highest[ -]severity|by severity|severest)\b",
        s,
    )
    if (
        not ids
        and not asks_mean
        and not search
        and re.search(r"\b(?:incidents?|tickets?|issues?|reports?)\b", s)
        and (severity_order or (top and "severity" in f))
        and (
            top
            or re.search(
                r"\b(?:most severe|most serious|highest[ -]severity|severest)\b", s
            )
        )
        and not re.search(r"\b(?:how many|count|which block|which department)\b", s)
    ):
        limit = int(top[1]) if top else 10
        if not 1 <= limit <= 15:
            return Plan(clarification="Choose between 1 and 15 incidents to rank.")
        f.setdefault("status", "active")
        return Plan(
            route="SQL", intent="rank", filters=f, limit=limit, operations=["rank"]
        )
    if aggregate:
        if search and not (
            f.get("affected_system") or f.get("wifi") or f.get("service_prefix")
        ):
            return Plan(
                clarification="For an exact count, specify structured filters without a similarity condition."
            )
        p.route = "SQL"
        p.intent = "average" if asks_mean else "count"
        for k in groups:
            if (
                "by " + k in s
                or "which " + k in s
                or ("trend" in s and k == "month")
                or "compare " + k in s
            ):
                f["group"] = k
                p.intent = "group"
        p.operations = [p.intent]
        return p
    recommend = re.search(
        r"solve\b|resolution|cause|failed|before|prevent|alternative|how long|fix|diagnos|similar|troubleshoot|past cases|recommend|happen|approach",
        s,
    )
    if (
        not exact
        and not search
        and not ids
        and re.search(
            r"\b(broken|stuck|down|missing|blank|unavailable|cannot|unable|won.t|offline|rejects|not working|keeps|not showing|debited|disconnects|failing)\b",
            s,
        )
    ):
        recommend = True
    if (
        not recommend
        and not search
        and (ids or f or re.search("list|show|status|details", s))
    ):
        p.route = "SQL"
        p.intent = "lookup"
        if ids or (active and not f):
            f["incident_id"] = p.active
        p.operations = ["lookup"]
        return p
    if not p.active and re.search(r"\b(it|this|that|last time)\b", s) and not search:
        return p
    if not recommend and not search and not active:
        return p
    if (
        not ids
        and not search
        and p.active
        and not re.search(
            r"\b(it|this|that|before|earlier|last|alternative|previous|prevent|again|above|approach|failed|long|next|more|same)\b",
            s,
        )
        and (blocks or any(item["name"].lower() in s for item in SERVICES))
    ):
        p.active = None
    p.route = "HYBRID" if f or p.active else "VECTOR"
    p.semantic = search[1] if search else q
    p.intent = (
        "search"
        if search
        and (not recommend or "current incidents" in s or "ongoing incidents" in s)
        else "recommend"
    )
    p.operations = (["lookup"] if p.active else []) + ["similar", "sop"]
    return p
