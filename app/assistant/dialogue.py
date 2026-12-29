"""Resolve references and requested evidence before general reporting rules."""

import re
from app.assistant.query_plan import Plan
from app.assistant.response_scope import hits
from data.campus import SERVICES

FIELDS = {
    "location": r"where|location|located|room|which block|department",
    "severity": r"severity|priority|how serious|how severe|how urgent",
    "status": r"status|still open|has (?:it|this|that|[\w-]+) been (?:resolved|closed)|is (?:it|this|that|[\w-]+) (?:resolved|open)",
    "assigned": r"assignee|assigned|handling|responsible|working on|owns|owner|responsibility for|(?:does|do) .+ own",
    "title": r"title|what was reported|what(?: is|.s) the (?:issue|complaint|problem) (?:that |on |in )",
    "reported": r"when|reported at|report date|timestamp",
    "service": r"which service|affected system|affected service|what service",
}


def service_hint(q, filters):
    # Ground aliases in the campus directory, never in model-supplied SQL.
    if "affected_system" in filters:
        return
    if re.search(
        r"\bfees?[- ]related\b|\bfees? (?:issues?|problems?|tickets?|incidents?)\b", q
    ):
        filters["service_prefix"] = "Fee "
        return
    patterns = {
        "Lab network": r"ethernet|wired|(?:computers?|practical).*ip address|(?:lab(?:oratory)?|desktop|pc)s?.*(?:network|connect|internet|offline|address)|(?:network|internet|offline).*(?:lab(?:oratory)?|desktop|pc)s?",
        "Scholarship portal": r"scholarship.*(?:renew|form|upload|application|certificate|portal)",
        "CUIMS sign-in": r"(?:log ?in|sign ?in|access).*cuims|cuims.*(?:log ?in|sign ?in)",
        "Fee reconciliation": r"(?:paise|paisa).*(?:receipt|semester|fees?)|(?:deducted|debited|paid).*(?:balance|fee|tuition)|(?:payment|fees?|tuition).*(?:deducted|debited|balance)",
        "Biometric attendance": r"attendance (?:machine|scanner|device)",
        "Exam portal": r"exam.*(?:submission|submit|registration|application)",
        "Library circulation": r"library.*(?:returns?|overdue|borrow)|returned.*book|borrowed books?|book.*overdue",
        "Lecture attendance": r"(?:lecture|class).*attendance|attendance.*(?:marked|lecture)",
        "Hostel allocation": r"hostel.*(?:allotment|assigned|allocation)",
        "Student Wi-Fi": r"wireless|campus wifi",
        "Learning platform": r"lms|course portal",
        "Education loans": r"(?:student|study|education) loans?",
        "Wellbeing appointments": r"counselling|counseling",
        "Programming practical": r"compiler|toolchain|programming lab",
        "Exchange applications": r"exchange.*(?:form|application)",
        "Mess entitlement": r"meal card|dining hall",
        "Admit cards": r"exam hall (?:pass|ticket)",
        "Uniform collection": r"uniform.*(?:pickup|receipt)",
        "Digital library": r"online journals?|research journals?",
        "Student help desk": r"support kiosk|helpdesk",
        "Incubator mentoring": r"incubator.*mentor",
        "CUIMS notices": r"cuims.*(?:announcements|notices)",
        "SEM lab": r"microscopy|microscope",
        "3D printing lab": r"fabrication lab|3d printer",
    }
    names = [
        s["name"]
        for s in SERVICES
        if s["name"] in patterns
        and re.search(r"\b(?:" + patterns[s["name"]] + r")\b", q)
    ]
    if len(names) == 1 and not filters.get("wifi"):
        filters["affected_system"] = names[0]
        for k in ("scholarship", "service_prefix"):
            filters.pop(k, None)


def discourse(q, active, explicit, prior, f, meta, action, parts):
    """A constrained plan for references, field requests and compound searches."""
    match = lambda pattern: re.search(r"\b(?:" + pattern + r")\b", q)
    reference = bool(
        explicit
        or (
            active
            and match(
                r"it|this|that|its|same|the incident|the ticket|there|the latter|(?:the |this )?last one"
            )
        )
    )
    similar = bool(
        match(r"similar|like|comparable|related to|matching|resembling|same as")
    )
    search = bool(
        match(
            r"(?:find|show|list|give|tell|search|get|retrieve).*(?:historical|past|previous|similar|like|matching|related|resolved (?:cases|incidents|tickets) (?:where|about|involving))|(?:historical|past) (?:incidents|cases|tickets) where"
        )
    )
    if (
        match(
            r"how many|total|count|breakdown|rank|most severe|top \d+|by (?:block|department|service|severity|month)|recurring|repeated|most incidents|most tickets|most reports|trend"
        )
        and not similar
    ):
        return
    if (
        not explicit
        and f
        and not parts
        and match(r"all|every")
        and match(r"issues?|incidents?|problems?|tickets?|cases?|reports?")
        and not match(
            "like|similar|matching|where|symptoms|involving|oldest|earliest|newest|latest"
        )
    ):
        if match("historical|past|previous"):
            f["status"] = "Resolved"
        return Plan(
            route="SQL", intent="lookup", filters=f, focus="all", operations=["lookup"]
        )
    if prior.get("choices") and not explicit:
        selected = next(
            (x for x in prior["choices"] if q.strip(" .?!") == x.lower()), None
        )
        if not selected and len(q.split()) <= 5:
            if match("wired|lab|ethernet|desktop|first one"):
                selected = "Lab network"
            elif match("wi[ -]?fi|wireless|second one"):
                selected = "Student Wi-Fi"
            elif match("both|either"):
                selected = "Investigate both"
            if selected not in prior["choices"]:
                selected = None
        if selected:
            f.pop("wifi", None)
            f.update(prior.get("filters", {}))
            if selected == "Investigate both":
                f["network"] = "yes"
            else:
                f["affected_system"] = selected
            parts = prior.get("requested_parts") or ["fixes", "causes"]
            action = "investigate"
    if (
        match(r"network|internet|connectivity")
        and not explicit
        and not f.get("affected_system")
        and not f.get("wifi")
        and (
            parts
            or action == "investigate"
            or not search
            and not match("list|show|compare|average")
        )
        and not f.get("network")
    ):
        meta["choices"] = ["Lab network", "Student Wi-Fi", "Investigate both"]
        meta["filters"] = f.copy()
        meta["requested_parts"] = parts
        return Plan(
            clarification="Is the problem with wired lab computers or student Wi-Fi"
            + (" in " + f["location"] if f.get("location") else "")
            + "?",
            operations=["clarify_service"],
        )
    if (
        not explicit
        and set(f) == {"location"}
        and re.fullmatch(
            r"(?:how (?:can|do|should) (?:we|i) |how to )?(?:resolve|fix|solve|troubleshoot) (?:(?:the|an?|this) )?(?:incident|issue|problem|failure) (?:in|at) (?:block )?[a-z0-9 ]+[?.! ]*",
            q,
        )
    ):
        return Plan(
            clarification="Which service or symptom in "
            + f["location"]
            + " should I investigate?"
        )
    if (
        active
        and (explicit or not f)
        and active.startswith("HIST-")
        and parts
        and not similar
        and not search
    ):
        return Plan(
            route="SQL",
            intent="lookup",
            active=active,
            matched=[active],
            focus="evidence",
            operations=parts,
        )
    if not explicit and not f and prior.get("matches") and not similar and not search:
        ids = prior["matches"]
        if "duration" in parts:
            parts = ["average" if x == "duration" else x for x in parts]
            if (
                "fixes" in parts
                and match("how long")
                and not match("fix|solution|steps")
            ):
                parts.remove("fixes")
        if match(r"longest|slowest|fastest|shortest|quickest") and not match(
            "campus|all incidents|overall"
        ):
            return Plan(
                route="SQL",
                intent="lookup",
                active=active,
                matched=ids,
                focus="fastest" if match("fastest|shortest|quickest") else "longest",
                operations=["compare_times"],
            )
        if (
            (parts or match(r"resolution|steps|remedy"))
            and not (
                active and match("solution worked best|success rate|approach failed")
            )
            and (
                match(r"them|these|those|their|they|those cases|same|previous results")
                or len(q.split()) <= 6
            )
            and not match(r"all incidents|campus|across|university|overall")
            and not (
                active
                and (
                    prior.get("intent") == "recommend"
                    or match(
                        r"full investigation|complete investigation|full report|everything"
                    )
                )
                and not match(
                    r"them|these|those|their|they|previous results|same cases"
                )
            )
            and not (active and match("it|this|its"))
        ):
            return Plan(
                route="SQL",
                intent="lookup",
                active=active,
                matched=ids,
                focus="evidence",
                operations=parts or ["fixes"],
            )
    if (
        active
        and (reference or (not f and len(q.split()) <= 5))
        and not similar
        and not search
    ):
        fields = hits(FIELDS, q)
        if fields and not parts:
            return Plan(
                route="SQL",
                intent="lookup",
                active=active,
                filters={"incident_id": active},
                focus="fields",
                operations=fields,
            )
        if not parts and (explicit or match(r"details|describe|what happened")):
            return Plan(
                route="SQL",
                intent="lookup",
                active=active,
                filters={"incident_id": active},
                operations=["lookup"],
            )
    if (
        active
        and explicit
        and parts
        and not search
        and not similar
        and not match("how many|count|average|duration")
        and match(
            r"recorded (?:fix|solution|cause)|confirmed (?:cause|fix)|how was .* (?:resolved|fixed)"
        )
    ):
        return Plan(
            route="SQL",
            intent="lookup",
            active=active,
            matched=[active],
            focus="evidence",
            operations=parts,
        )
    if (
        not explicit
        and (f.get("affected_system") or f.get("network") or f.get("wifi"))
        and not search
        and not similar
        and (
            set(parts) - {"duration"}
            or action == "investigate"
            and not prior.get("matches")
            and not match("count|list|show|average")
        )
        and not match(r"which (?:block|department|service)|by location")
    ):
        f.pop("failed", None)
        if f.get("status") in ("Open", "active", "Investigating"):
            f.pop("status")
        return Plan(
            route="SQL",
            intent="recommend",
            focus="service",
            filters=f,
            semantic=q,
            operations=parts or ["causes", "fixes"],
        )
    if (
        search
        and not similar
        and not parts
        and not match(
            r"where|involving|about|related|matching|similar|like|symptoms|could|cannot|failed|unable|(?:tickets|cases|incidents|reports) for .+?"
        )
        and not explicit
    ):
        return Plan(
            route="SQL",
            intent="lookup",
            filters={**f, "status": "Resolved"},
            operations=["lookup"],
            limit=15,
        )
    if (
        not active
        and not f
        and not prior.get("matches")
        and match(
            "solution|solutions|fix|where is it|what failed|what worked|their location"
        )
        and len(q.split()) <= 3
    ):
        return Plan(clarification="Which ticket or campus problem should I check?")
    if (
        explicit
        and parts
        and not match(
            r"(?:list|find|show|retrieve|search for|give me all) (?:the |all |me |some |\d+ )*(?:similar|historical|past|resolved|previous|related) (?:cases|tickets|incidents|records)"
        )
    ):
        return
    if (search or (similar and active)) and not (
        explicit and parts and not search and not match(r"all|list|find|show me")
    ):
        ticket = active if explicit or similar and reference else None
        if ticket is None and similar and not search:
            return
        if "failures" in parts:
            f.pop("failed", None)
        if match(r"past|historical|previous|resolved|closed") or parts:
            f["status"] = "Resolved"
        semantic = (
            re.split(
                r"\s+and (?:how|what|why|their|explain|include|give|show|provide)\b", q
            )[0].rstrip(" .?")
            + "."
        )
        limit = re.search(r"\b(?:first|find|show|list|top)\s+(\d+)\b", q)
        return Plan(
            route="HYBRID" if f or ticket else "VECTOR",
            intent="search",
            active=ticket,
            filters=f,
            semantic=semantic,
            operations=["similar", *parts],
            focus="all" if match("all|every") else "",
            limit=min(50, int(limit[1])) if limit else 5,
        )
