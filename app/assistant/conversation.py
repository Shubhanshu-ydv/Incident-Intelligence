"""Scope a follow-up to a set of rows or an unconfirmed hypothesis. Never store SQL."""

import re
from collections import Counter
from pydantic import BaseModel
from data.campus import SPACES
from app.assistant.query_plan import Plan
from app.assistant.offline_intent import plan
from app.db.incident_queries import conditions


class State(BaseModel):
    filters: dict[str, str] = {}
    rows: list[str] | None = None
    ticket: str | None = None
    evidence: list[str] = []
    # The original sample is distinct from reports selected by the leading cause.
    diagnostic_sample: list[str] = []
    population: bool = False


def previous(history):
    for message in history[:12]:
        if "state" in message:
            return State.model_validate(message["state"])
        if message.get("case_ctx") or message.get("intent") not in (
            None,
            "clarify",
            "help",
        ):
            break
    return State()


def remember(p, m):
    if p.focus == "history_outcome":
        return
    if p.route in ("NONE", "CLARIFY"):
        return
    report = (
        p.route == "SQL"
        and p.intent in ("count", "average", "rank", "lookup", "group")
        and not p.active
        and not p.focus in ("evidence", "longest", "fastest")
    )
    s = State(ticket=p.active)
    if report:
        s.population = True
        s.filters = {k: v for k, v in p.filters.items() if k != "group"}
        if p.intent == "average":
            s.filters["status"] = "Resolved"
        s.rows = (
            m.get("selection", []) if p.intent in ("lookup", "rank") else p.population
        )
    elif p.active and (
        m.get("matches") or p.focus in ("support", "challenge", "cause_count")
    ):
        s.evidence = m.get("matches") or p.matched
        if m.get("diagnostic_sample"):
            s.diagnostic_sample = m["diagnostic_sample"]
    m["state"] = s.model_dump()


def chronological(q, filters, population=None):
    """Bind date ordering only for a list request, including its previous row scope."""
    ordering = re.search(r"\b(oldest|earliest|latest|newest|most recent)\b", q)
    if not ordering or re.search(
        r"\b(count|how many|average|cause|fix|resolution|similar|most severe|priority)\b",
        q,
    ):
        return None
    if population is None and not re.search(
        r"\b(incidents?|reports?|tickets?|cases?|issues?)\b", q
    ):
        return None
    size = re.search(
        r"\b(\d+)\s+(?:oldest|earliest|latest|newest|most recent)\b|\b(?:oldest|earliest|latest|newest|most recent)\s+(\d+)\b",
        q,
    )
    limit = (
        int(size[1] or size[2])
        if size
        else (
            1
            if re.search(
                r"\b(?:which|the|what) (?:case|report|ticket|incident|issue)\b", q
            )
            else 15
            if re.search(r"\b(incidents|reports|tickets|cases|issues)\b", q)
            else 1
        )
    )
    if not 1 <= limit <= 50:
        return Plan(clarification="Choose between 1 and 50 reports.")
    return Plan(
        route="SQL",
        intent="lookup",
        operations=["lookup"],
        filters=filters,
        population=population,
        limit=limit,
        order="oldest" if ordering[0] in ("oldest", "earliest") else "newest",
    )


def scoped(q, active, history):
    state = previous(history)

    def emit(p):
        meta = dict(
            intent=p.intent,
            operations=p.operations,
            filters=p.filters,
            planner="Local",
            limit=p.limit,
        )
        if p.reply:
            meta["reply"] = p.reply.model_dump()
        return p, meta

    def ask(msg):
        return Plan(active=active, clarification=msg), dict(
            planner="Local", state=state.model_dump()
        )

    def match(rx):
        return re.search(r"\b(?:" + rx + r")\b", q)

    ids = set(re.findall(r"\b(?:inc|live|hist)-[a-z0-9]+\b", q))
    if len(ids) > 1:
        return None
    ticket = next(iter(ids)).upper() if ids else active
    if ticket and state.ticket == ticket and state.evidence:
        mode = None
        if match("how many|count|number") and match(
            "same cause|that cause|this cause|same reason|that reason|same root cause"
        ):
            mode = "cause_count"
        elif match(r"rule .*out|disprove|contradict\w*|evidence against|falsif\w*"):
            mode = "challenge"
        elif match(
            r"evidence|how do you know|what makes you think|supporting facts|what supports|basis for"
        ):
            mode = "support"
        if mode:
            return emit(
                Plan(
                    route="SQL",
                    intent="lookup",
                    active=ticket,
                    matched=state.diagnostic_sample or state.evidence,
                    focus=mode,
                    operations=[mode],
                    semantic=q,
                )
            )
    if ids:
        return None
    if state.population and "instead of" in q:
        # Treat the old value as a reference, not a second filter to compare.
        q = re.sub(
            r"\binstead of (?:block )?(?:[a-e]{1,2}\d{1,2}|\d[a-z]|high|medium|low|critical|open|investigating|resolved)\b",
            "",
            q,
        )
    locations = list(
        dict.fromkeys(re.findall(r"\b(?:[a-e]{1,2}\d{1,2}|\d[a-z])\b", q.upper(), re.I))
    )
    compare = len(locations) > 1 and match(
        "compare|versus|vs|average|how many|count|mean|between|difference"
    )
    if compare:
        if len(locations) > 8 or set(locations) - {x["location"] for x in SPACES}:
            return ask("Which listed campus blocks should I compare?")
        base = re.sub(r"\b(?:block\s+)?(?:[a-e]{1,2}\d{1,2}|\d[a-z])\b", "", q)
    else:
        base = q
    subset = match(
        r"these|those|them|they|their|of the above|that list|that (?:group|set)|same (?:set|block|number|count|total)|still open|same (?:ones|tickets)|out of those"
    )
    continuation = (
        state.population
        and (subset or re.match(r"^(?:and |what about |how about |same )", q))
        and not match("overall|campus wide|all incidents")
    )
    percentage = match("percent|percentage|proportion|fraction|share") and match(
        "failed|unsuccessful"
    )
    if not (continuation or compare or percentage):
        return None
    parent_count = continuation and history[0].get("intent") == "count"
    if (
        continuation
        and not subset
        and not compare
        and not percentage
        and not parent_count
    ):
        return None
    if match("second|third|first|most severe|highest priority|top"):
        return None
    facts = plan(base, None, extract=True)
    if facts.route == "CLARIFY":
        return ask(facts.clarification)
    if (
        parent_count
        and not subset
        and not compare
        and not percentage
        and not facts.filters
    ):
        return None
    f = state.filters.copy() if continuation else {}
    if compare or facts.filters.get("location"):
        for k in ("location", "room", "department", "locations"):
            f.pop(k, None)
    f.update(facts.filters)
    selected = state.rows if continuation else None
    if selected == []:
        return ask(
            "There are no tickets in the previous selection. Please choose another group."
        )
    if continuation and not compare:
        ordered = chronological(q, f, selected)
        if ordered:
            return emit(ordered)
    if compare:
        f["locations"] = ",".join(locations)
    dim = (
        "block"
        if compare
        else next(
            (
                k
                for k in (
                    "block",
                    "location",
                    "department",
                    "service",
                    "severity",
                    "category",
                    "status",
                )
                if match(r"(?:which|what|per|by|across|each) " + k + "s?")
            ),
            None,
        )
    )
    if match("where") and not dim:
        dim = "location"
    avg = match("average|mean|mttr|how long|avg")
    if percentage:
        f.pop("failed", None)
        if dim:
            return ask(
                "Please choose a single population for the failed-attempt percentage."
            )
        intent = "count"
        ops = ["failure_rate"]
    elif dim:
        intent = "group"
        f["group"] = dim
        ops = ["group"] + (["average"] if avg else [])
    elif avg:
        intent = "average"
        ops = ["average"]
    elif match("how many|count|total|number") or (
        parent_count and facts.filters and not match("show|list|which|give")
    ):
        intent = "count"
        ops = ["count"]
    elif match("which|list|show|give") and subset:
        intent = "lookup"
        ops = ["lookup"]
    else:
        return None
    if avg and f.get("status") in ("Open", "Investigating", "active"):
        return ask(
            "Those incidents are still active. Should I use resolved incidents for timing?"
        )
    return emit(
        Plan(
            route="SQL",
            intent=intent,
            filters=f,
            population=selected,
            operations=ops,
            limit=max(15, len(selected or [])),
        )
    )


def failure_rate(db, p):
    where, args = conditions(p.filters, p.population)
    row = db.execute(
        f"""select count(*) n,count(*) filter(where cardinality(r.failed_attempts)>0) failed
    from incidents i join resolutions r using(incident_id) where r.verified and i.status='Resolved' and {where}""",
        args,
    ).fetchone()
    if not row["n"]:
        return "No verified resolved cases in this selection.", [], None
    return (
        f"{row['failed'] / row['n']:.1%} of verified resolved incidents recorded a failed attempt ({row['failed']} of {row['n']}).",
        [],
        None,
    )


def hypothesis(db, p, m):
    from app.assistant.evidence import verified
    from app.retrieval.retrieval import compatible_sample

    rows = verified(db, {}, p.matched)
    current = db.execute(
        "select symptoms,affected_system,is_synthetic,category from incidents where incident_id=%s",
        (p.active,),
    ).fetchone()
    if (
        not current
        or not rows
        or [r["incident_id"] for r in rows] != p.matched
        or not compatible_sample(p, current, rows)
    ):
        return (
            "The previous evidence is unavailable or has changed. Please investigate again.",
            [],
            None,
        )
    counts = Counter(r["root_cause"] for r in rows)
    cause, n = counts.most_common(1)[0]
    if n <= len(rows) / 2:
        return (
            "There is no single leading cause. Which hypothesis should I check?",
            p.matched,
            None,
        )
    examples = [r for r in rows if r["root_cause"] == cause]
    refs = [r["incident_id"] for r in examples]
    service = current["affected_system"]
    m["steps"].append(
        "Rechecked the previous sample and selected its leading recorded cause"
    )
    if p.focus == "cause_count":
        scope = (
            p
            if m.get("planning_mode") in ("primary", "backup")
            else plan(p.semantic, None, extract=True)
        )
        if (
            scope.route == "CLARIFY"
            or scope.filters.get("affected_system", service) != service
        ):
            return (
                "Please specify a matching service and location for that cause.",
                [],
                None,
            )
        where, args = conditions({**scope.filters, "affected_system": service})
        ids = [
            r["incident_id"]
            for r in db.execute(
                f"""select i.incident_id from incidents i join resolutions r using(incident_id)
          where i.status='Resolved' and r.verified and r.root_cause=%s and i.is_synthetic=%s and {where} order by i.incident_id""",
                [cause, rows[0]["is_synthetic"], *args],
            ).fetchall()
        ]
        if m.get("planning_mode") in ("primary", "backup"):
            # Keep this group separate from the original diagnostic sample.
            m["cause_group"] = ids
        return (
            f"{len(ids)} verified resolved {service} incidents recorded this cause — {cause.rstrip('.')}.",
            ids[:10],
            None,
        )
    if p.focus == "challenge":
        alt = db.execute(
            """select i.incident_id,i.symptoms,r.root_cause from incidents i join resolutions r using(incident_id)
          where i.status='Resolved' and r.verified and i.affected_system=%s and r.root_cause<>%s and i.is_synthetic=%s order by (i.symptoms[1]=%s) desc nulls last,i.reported_at desc,i.incident_id limit 1""",
            (
                service,
                cause,
                rows[0]["is_synthetic"],
                (current.get("symptoms") or [""])[0],
            ),
        ).fetchone()
        check = (
            examples[0]["diagnostic_steps"]
            or ["Confirm the evidence with the service owner"]
        )[0]
        text = f"Check the proposed cause first. {check.rstrip('.')}."
        if alt:
            text += f" A competing pattern in {alt['incident_id']} was “{(alt['symptoms'] or ['No symptom recorded'])[-1]}”. If this fits, check whether {alt['root_cause'].rstrip('.').lower()}. An alternative alone cannot rule out the original cause."
            refs.append(alt["incident_id"])
        return text, refs, None
    clues = [
        s
        for s in current["symptoms"] or []
        if any(s in r["symptoms"] for r in examples)
    ]
    observation = (
        f"The ticket reports “{clues[-1]}”. "
        if clues
        else "The match is based on similarity. No exact distinguishing symptom was found. "
    )
    return (
        observation
        + f"{n} of {len(rows)} similar cases recorded this cause — {cause.rstrip('.')}. That does not confirm the current diagnosis.",
        p.matched,
        None,
    )
