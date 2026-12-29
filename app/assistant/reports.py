"""Read-only execution under the authenticated user's existing database role."""

import json
from app.assistant.rag import answer
from app.db.incident_queries import conditions
from app.db.incident_queries import groups
from app.db.incident_queries import structured
from app.retrieval.model import embed, MODEL
from app.assistant import evidence


def table(meta, headers, rows):
    meta["table"] = {
        "headers": headers,
        "rows": [[str(v) if v is not None else "—" for v in row] for row in rows],
    }


def status_count(db, p):
    """Keep the requested status in conversation state. Show its sibling for context."""
    status = p.filters["status"]
    where, args = conditions({**p.filters, "status": "active"}, p.population)
    counts = db.execute(
        f"""select count(*) filter (where status='Open') as opened,
                count(*) filter (where status='Investigating') as investigating
                from incidents i where {where}""",
        args,
    ).fetchone()
    opened, investigating = counts["opened"], counts["investigating"]
    active = opened + investigating
    total = {"Open": opened, "Investigating": investigating, "active": active}[status]
    scope = "unresolved" if status == "active" else status
    text = f"{total:,} matching incident{'s' if total != 1 else ''}."
    severity = p.filters.get("severity", "").lower()
    label = f" {severity}" if severity else ""
    return (
        (
            f"{text} I counted {scope}{label} tickets. "
            f"Across both statuses, there are {opened:,} Open and {investigating:,} Investigating "
            f"({active:,} unresolved in total)."
        ),
        [],
        None,
    )


def sql_report(db, p, meta):
    where, args = conditions(p.filters, p.population)
    dimension = p.filters.get("group")
    if (
        p.intent == "count"
        and not dimension
        and "average" not in p.operations
        and p.filters.get("status") in {"Open", "Investigating", "active"}
    ):
        return status_count(db, p)
    if p.intent in ("count", "average", "group"):
        label = groups[dimension] if dimension else "'Total'::text"
        order = "label" if dimension == "month" else "n desc,label"
        by_duration = "by_duration" in p.operations
        if by_duration:
            order = "minutes desc nulls last,label"
        if p.intent == "average" or by_duration:
            where += " and status='Resolved'"
        rows = db.execute(
            f"""select {label} as label,count(*) n,
            count(resolved_at) resolved,
            round(avg(extract(epoch from (resolved_at-reported_at))/60),2) minutes
            from incidents i where {where} group by 1 order by {order}""",
            args,
        ).fetchall()
        total = sum(r["n"] for r in rows)
        if not rows:
            return (
                (
                    "0 matching incidents."
                    if p.intent == "count"
                    else "No matching records. No estimate is available."
                ),
                [],
                None,
            )
        if dimension:
            timed = "average" in p.operations
            visible = rows[-p.limit :] if dimension == "month" else rows[: p.limit]
            if p.limit == 1 and dimension != "month":
                column = "minutes" if by_duration else "n"
                visible = [r for r in rows if r[column] == rows[0][column]]
            table(
                meta,
                [dimension.title(), "Incidents"]
                + (["Resolved", "Mean (min)"] if timed else []),
                [
                    [r["label"], r["n"]]
                    + ([r["resolved"], r["minutes"]] if timed else [])
                    for r in visible
                ],
            )
            if len(visible) > 1 and not by_duration:
                meta["bars"] = [
                    {"label": r["label"] or "Unspecified", "n": r["n"]} for r in visible
                ]
            leader = max(rows, key=lambda r: r["n"])
            tied = [str(r["label"]) for r in rows if r["n"] == leader["n"]]
            text = f"{total:,} matching incidents across {len(rows)} groups. Highest count — {', '.join(tied)} ({leader['n']:,})."
            if by_duration:
                leaders = ", ".join(
                    str(r["label"]) for r in rows if r["minutes"] == rows[0]["minutes"]
                )
                text = f"Highest average resolution time — {leaders} ({rows[0]['minutes']} minutes)."
            if len(visible) < len(rows):
                text += f" Showing {len(visible)} groups."
            if timed:
                if "locations" in p.filters:
                    text = (
                        "Average resolution time by block · "
                        + " · ".join(
                            (
                                f"{r['label']} — {r['minutes']} min"
                                if r["minutes"] is not None
                                else f"{r['label']} — no resolved cases"
                            )
                            for r in visible
                        )
                        + "."
                    )
                text += " Mean time uses resolved incidents only."
            return text, [], None
        row = rows[0]
        text = f"{total:,} matching incident{'s' if total != 1 else ''}."
        if p.intent == "count" and p.filters.get("status") == "Resolved":
            text += " Counted Resolved only."
        population = "verified" if p.filters.get("verified") else "resolved"
        if "average" in p.operations:
            text += (
                f" Average resolution time across {row['resolved']} {population} cases — {row['minutes']} minutes."
                if row["resolved"]
                else " No resolved cases are available for timing."
            )
        return text, [], None
    rows = structured(db, p)
    if p.focus != "all":
        rows = rows[: p.limit]
    if not rows:
        return "No matching incidents.", [], None
    refs = [r["incident_id"] for r in rows]
    if "incident_id" not in p.filters:
        meta["selection"] = refs
    if p.intent == "rank":
        scope = p.filters["status"].lower()
        text = f"Showing {len(rows)} {scope} incidents by severity, newest first within each level."
    else:
        text = f"Showing {len(rows)} matching incident{'s' if len(rows) != 1 else ''}, {p.order or 'newest'} first."
    table(
        meta,
        ["#", "Incident", "Severity", "Status", "Location", "Service", "Issue"]
        + (["Reported"] if p.order else []),
        [
            [
                n,
                r["incident_id"],
                r["severity"],
                r["status"],
                r["location"],
                r["affected_system"],
                r["title"],
            ]
            + ([r["reported_at"].strftime("%d %b %Y, %H:%M %Z")] if p.order else [])
            for n, r in enumerate(rows, 1)
        ],
    )
    if len(rows) == 1 and p.intent == "lookup":
        r = rows[0]
        room = ("Room " if r["room"].isdigit() else "") + r["room"]
        text = f"{refs[0]} · {r['location']} · {r['department']} · {room}\n{r['description']}"
        if p.order:
            text = (
                f"{p.order.title()} matching report · {r['status']} · {r['reported_at']:%d %b %Y, %H:%M %Z}\n"
                + text
            )
        p.active = refs[0]
    return text, refs, None


def repeat_report(db, p, meta):
    dimension = p.filters["group"]
    key = groups[dimension]
    where, args = conditions(p.filters)
    repeat = "repeat" in p.operations
    metric = "sum(n-1)" if repeat else "sum(n)"
    threshold = "having count(*)>1" if repeat else ""
    # Only recurrence questions exclude the first report per service.
    rows = db.execute(
        f"""with frequencies as (
        select {key} label,i.affected_system service,count(*) n
        from incidents i where {where} group by 1,2 {threshold})
        select label,{metric}::int repeats,
        (array_agg(service order by n desc,service))[1] service,max(n) n
        from frequencies group by label order by repeats desc,label limit %s""",
        [*args, p.limit],
    ).fetchall()
    if not rows:
        return (
            (
                "No repeated reports for the same service in this selection."
                if repeat
                else "No matching incidents."
            ),
            [],
            None,
        )
    table(
        meta,
        [
            dimension.title(),
            "Repeat reports" if repeat else "Incidents",
            "Most reported service",
            "Reports for service",
        ],
        [[r["label"], r["repeats"], r["service"], r["n"]] for r in rows],
    )
    lead = rows[0]
    text = (
        f"{lead['label']} leads with {lead['repeats']} repeat reports. "
        "A repeat is another report for the same service in the same group after the first. Repeats may have different causes. Ties are ordered alphabetically.\n\n"
        f"Looking at {lead['service']} in {lead['label']} ({lead['n']} reports)."
    )
    if not repeat:
        text = f"{lead['label']} leads with {lead['repeats']} reports. Its most reported service is {lead['service']} ({lead['n']} reports)."
    cases = db.execute(
        f"""select r.root_cause,count(*) n,round(avg(r.resolution_time_minutes),2) minutes,
        (array_agg(i.incident_id order by i.reported_at desc,i.incident_id))[1] ref,
        (array_agg(r.resolution_steps[1] order by i.reported_at desc,i.incident_id))[1] fix,
        (array_agg(r.failed_attempts[1] order by i.reported_at desc,i.incident_id))[1] failure,
          (array_agg(r.prevention_steps[1] order by i.reported_at desc,i.incident_id))[1] prevention
        from incidents i join resolutions r using(incident_id)
        where {where} and {key}=%s and i.affected_system=%s and i.status='Resolved' and r.verified
        group by r.root_cause order by n desc,r.root_cause limit 3""",
        [*args, lead["label"], lead["service"]],
    ).fetchall()
    if not cases:
        return (
            text
            + "\n\nNo verified resolutions in that selection. The cause is unconfirmed.",
            [],
            None,
        )
    refs = []
    topics = p.reply.parts if p.reply else ("causes", "fixes", "duration", "prevention")
    text += "\n\n" + (
        "Leading verified causes" if "causes" in topics else "Verified findings"
    )
    for r in cases:
        refs.append(r["ref"])
        findings = []
        if "causes" in topics:
            findings.append(f"{r['root_cause']} ({r['n']} cases).")
        if "duration" in topics:
            findings.append(f"Mean resolution time — {r['minutes']} minutes.")
        if "fixes" in topics:
            findings.append(f"Recorded fix — {r['fix']}.")
        if "prevention" in topics:
            findings.append(f"Prevention — {r['prevention'] or 'No measure recorded'}.")
        if "failures" in topics:
            findings.append(
                "Example failed attempt — "
                + (r["failure"] or "None recorded in this example")
                + "."
            )
        text += "\n\n" + "\n".join(findings) + f" ({r['ref']})"
    if p.reply and "procedure" in p.reply.excluded:
        return text, refs, None
    meta["steps"].append(
        "Ranked services by SQL counts and searched procedures by vector similarity"
    )
    vec = json.dumps(embed([lead["service"] + " " + cases[0]["root_cause"]])[0])
    sop = db.execute(
        """select s.sop_id,s.title,s.verification from sops s join jobs j on s.sop_id=j.source
        where split_part(s.title,' · ',1)=%s and j.model=%s and j.embedding is not null
        order by j.embedding OPERATOR(extensions.<=>) %s::extensions.vector limit 1""",
        (lead["service"], MODEL, vec),
    ).fetchone()
    if sop:
        refs.append(sop["sop_id"])
        if not p.reply or "procedure" in topics:
            text += f"\n\nVerification — {sop['verification']} ({sop['sop_id']})."
        elif "fixes" in topics:
            text += f"\n\nReference · {sop['sop_id']}"
    return text, refs, None


def execute(db, p, meta):
    from app.assistant.conversation import remember

    from app.llm.providers import generation_scope

    with generation_scope(
        meta.get("response_mode") != "direct", meta.get("response_mode") == "synthesis"
    ):
        result = _execute(db, p, meta)
    if result[2] and p.reply and p.reply.style != "full" and p.intent == "recommend":
        meta["composed"] = True
    if meta.get("planning_mode") == "offline":
        meta["steps"].insert(
            0,
            "No configured AI provider was available. Used local intent rules and evidence.",
        )
    if meta.get("planning_mode") == "unvalidated":
        meta["steps"].insert(
            0, "No valid AI plan. No fallback classification or data query ran."
        )
    if meta.get("planning_mode") in ("primary", "backup"):
        meta["steps"].insert(
            0,
            f"{meta['planner']} chose {meta['proposed']} · {meta.get('response_mode', 'direct')}",
        )
        if meta.get("response_mode") == "synthesis" and not result[2]:
            meta["steps"].append(
                "Showing verified evidence without additional AI text. The original AI plan was preserved."
            )
    if p.rejection_stage:
        meta["steps"].append(
            {
                "scope": "No indexed case matched the selected service and filters",
                "observations": "The examples conflicted with the reported observation",
                "similarity": "No candidate met the minimum symptom similarity",
                "pair_support": "The candidates lacked sufficient supporting evidence for these symptoms",
            }[p.rejection_stage]
        )
    if p.reranked:
        meta["steps"].append(
            "Reordered eligible symptoms using the local cross-encoder"
        )
    if (
        p.intent == "recommend"
        and p.matched
        and result[1]
        and p.focus not in ("service", "casebook")
    ):
        result = evidence.audit_sample(db, p, meta, result)
    if p._synthetic_guidance and result[1]:
        meta["synthetic_guidance"] = True
        meta["steps"].append(
            "Used verified synthetic examples for this service and category"
        )
        result = (
            f"Synthetic examples · {p._synthetic_guidance} · The cause of this report is unconfirmed.\n\n"
            + result[0],
            result[1],
            result[2],
        )
    remember(p, meta)
    return result


def _execute(db, p, meta):
    steps = meta["steps"] = []
    if p.focus == "history_outcome":
        from app.assistant import outcomes

        return outcomes.answer(db, p, meta)
    if p.focus == "casebook":
        from data.casebook.diagnose import respond

        return respond(db, p, meta)
    if meta.get("case_ctx") and p.route == "CLARIFY":
        steps.append(
            "Observations disagree. Confirm the affected scope before selecting a cause."
            if meta.get("conflict")
            else "More detail is needed to distinguish the possible causes."
        )
    if meta.get("proposed") and not meta.get("planning_mode"):
        steps.append(
            "Model proposed "
            + meta["proposed"]
            + ". Validated plan · "
            + ("clarify" if p.route == "CLARIFY" else p.intent)
        )
    if p.route == "CLARIFY" or p.route == "NONE":
        return answer(db, p)
    if p.filters:
        meta["filters"] = {
            k: v for k, v in p.filters.items() if k not in ("group", "incident_id")
        }
    if p.route == "SQL":
        steps.append("Queried authorized database records")
    if p.population is not None:
        steps.append(f"Filtered within {len(p.population)} previously selected records")
    if p.focus in ("support", "challenge", "cause_count"):
        from app.assistant.conversation import hypothesis

        return hypothesis(db, p, meta)
    if "failure_rate" in p.operations:
        from app.assistant.conversation import failure_rate

        return failure_rate(db, p)
    if p.focus == "fields":
        result = evidence.attributes(db, p, meta)
    elif p.focus in ("evidence", "longest", "fastest"):
        result = evidence.previous(db, p, meta)
    elif p.focus == "service":
        result = evidence.service_history(db, p, meta)
    elif p.route == "SQL":
        result = sql_report(db, p, meta)
    elif p.intent == "recurrence":
        result = repeat_report(db, p, meta)
        if not any("vector similarity" in s for s in steps):
            p.route = "SQL"
            steps.append("Queried service frequencies using SQL")
    elif p.intent == "search":
        result = evidence.search(db, p, meta)
    else:
        result = answer(db, p)
        steps.append(
            "Fused PostgreSQL full-text and vector results, then checked service and procedure relevance"
        )
        if p.matched and result[1]:
            meta["matches"] = meta["selection"] = p.matched
            steps.append(f"Checked {len(p.matched)} similar verified cases")
            if not p.active:
                from app.llm.providers import redact

                meta["semantic"] = redact(p.semantic)
    text, refs, provider = result
    if refs and p.fields:
        details, ticket_refs, _ = evidence.attributes(
            db, p.model_copy(update={"operations": p.fields}), meta
        )
        if ticket_refs:
            text = details + "\n\n" + text.removeprefix(p.active + "\n\n")
            refs = list(dict.fromkeys(ticket_refs + refs))
            steps.append("Checked ticket fields · " + ", ".join(p.fields))
    if refs:
        if any(x.startswith("SOP-") for x in refs):
            steps.append(
                "Included a matching campus procedure"
                + (" · " + p.procedure_version if p.procedure_version else "")
            )
        if provider:
            meta["bounded"] = True
            steps.append(
                "Checked selections against supplied evidence from the database · "
                + provider
            )
        if meta.get("matches"):
            text = evidence.complete(db, p, meta, text)
        if meta.get("matches") and (
            "average" in p.operations or "duration" in p.operations
        ):
            steps.append("Calculated timing from the selected cases")
    return text, refs, provider
