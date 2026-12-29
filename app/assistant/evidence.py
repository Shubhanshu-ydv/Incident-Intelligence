"""Answer from authorized records. Re-read prior evidence under current RLS."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from app.db.incident_queries import conditions
from app.retrieval.retrieval import compatible_sample, retrieve
from app.assistant.briefing import safe_payload, select_claims, CLAIM_PROMPT
from app.llm.providers import ask
from app.assistant.findings import focused
from app.assistant.grounding import audit_sample as audit_sample


def attributes(db, p, meta):
    row = db.execute(
        """select i.incident_id,i.title,i.location,i.department,i.room,i.status,i.severity,i.affected_system,
    i.reported_at,i.assigned is not null as assigned,pr.email
    from incidents i left join ii_profiles pr on pr.id=i.assigned where i.incident_id=%s""",
        (p.active,),
    ).fetchone()
    if not row:
        return "That ticket is unavailable.", [], None
    room = ("Room " if row["room"].isdigit() else "") + row["room"]
    values = {
        "title": row["title"],
        "department": row["department"],
        "room": row["room"],
        "location": f"{row['location']}, {room}, {row['department']}",
        "severity": row["severity"],
        "status": row["status"],
        "service": row["affected_system"],
        "assigned": row["email"]
        or ("Assigned · name unavailable" if row["assigned"] else "Unassigned"),
        "reported": row["reported_at"].strftime("%d %b %Y, %H:%M %Z"),
    }
    return (
        p.active
        + " · "
        + " · ".join(k.title() + " — " + values[k] for k in p.operations),
        [p.active],
        None,
    )


def verified(db, filters, ids=None):
    where, args = conditions(filters)
    order = "i.reported_at desc,i.incident_id"
    if ids is not None:
        where += " and i.incident_id=any(%s)"
        order = "array_position(%s::text[],i.incident_id)"
        args.extend([ids, ids])
    return db.execute(
        f"""select i.incident_id,i.title,i.location,i.room,i.department,i.affected_system,i.symptoms,i.is_synthetic,i.category,i.history_edition,
        r.root_cause,r.resolution_steps,r.failed_attempts,r.prevention_steps,r.diagnostic_steps,r.resolution_time_minutes
        from incidents i join resolutions r using(incident_id)
        where i.status='Resolved' and r.verified and {where} order by {order}""",
        args,
    ).fetchall()


def evidence_table(meta, cases):
    meta["table"] = {
        "headers": ["Incident", "Service", "Location", "Time", "Findings"],
        "rows": [
            [
                c["incident_id"],
                c["affected_system"],
                c["location"] + " · " + c["room"],
                (
                    str(c["resolution_time_minutes"]) + " min"
                    if c["resolution_time_minutes"] is not None
                    else c.get("status", "")
                ),
                c["root_cause"] or c["title"],
            ]
            for c in cases
        ],
    }


def remember(meta, rows):
    ids = [c["incident_id"] for c in rows]
    meta.update(selection=ids, matches=ids)
    return ids


def summarize(rows, ops):
    # Group identical findings without dropping which records support them.
    lines = []
    for part, key, label in [
        ("causes", "root_cause", "Recorded causes"),
        ("fixes", "resolution_steps", "Verified fixes"),
        ("failures", "failed_attempts", "Failed attempts"),
        ("prevention", "prevention_steps", "Prevention"),
    ]:
        if part not in ops:
            continue
        groups = defaultdict(list)
        for row in rows:
            value = row[key]
            text = value if isinstance(value, str) else " · ".join(value or [])
            groups[text or "Not documented"].append(row["incident_id"])
        lines.append(
            label
            + "\n"
            + "\n".join(
                f"{text} ({len(ids)} of {len(rows)}, e.g. {ids[0]})"
                for text, ids in groups.items()
            )
        )
    if {"duration", "average"}.intersection(ops):
        avg = (
            Decimal(sum(c["resolution_time_minutes"] for c in rows)) / len(rows)
        ).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        lines.append(
            f"Average resolution time across {len(rows)} verified cases · {avg} minutes."
        )
    return lines


def applicable_procedure(db, rows):
    scopes = {
        (c["affected_system"], c.get("category"), c.get("is_synthetic")) for c in rows
    }
    if len(scopes) != 1:
        return None
    return db.execute(
        """select * from sops where split_part(title,' · ',1)=%s and category=%s and is_synthetic=%s
        and btrim(applicability)<>'' order by created_at desc,sop_id limit 1""",
        next(iter(scopes)),
    ).fetchone()


def requested_procedure(db, rows, reply):
    if not {"checks", "procedure"}.intersection(reply.parts):
        return None
    return applicable_procedure(db, rows)


def previous(db, p, meta):
    rows = verified(db, {}, p.matched)
    if not rows and p.active and p.matched == [p.active]:
        return (
            f"{p.active} has no verified resolution on record. Would you like to check similar resolved cases?",
            [],
            None,
        )
    if not rows or [r["incident_id"] for r in rows] != p.matched:
        return (
            "Some previous results are unavailable or lack verified resolutions. Please repeat the search.",
            [],
            None,
        )
    if p.active and p.active not in p.matched:
        ticket = db.execute(
            "select affected_system,category,is_synthetic from incidents where incident_id=%s",
            (p.active,),
        ).fetchone()
        if not compatible_sample(p, ticket, rows):
            return (
                "The previous evidence is no longer applicable. Please investigate again.",
                [],
                None,
            )
    meta["steps"].append(
        f"Rechecked {len(rows)} previous cases and their verified resolutions"
    )
    if p.focus in ("fastest", "longest"):
        choose = min if p.focus == "fastest" else max
        minutes = choose(r["resolution_time_minutes"] for r in rows)
        tied = [r for r in rows if r["resolution_time_minutes"] == minutes]
        refs = [r["incident_id"] for r in tied]
        if len(refs) == 1:
            p.active = refs[0]
        else:
            p.active = None
        meta["selection"] = refs
        return (
            f"{', '.join(refs)} · {minutes} minutes ({p.focus} of {len(rows)}).",
            refs,
            None,
        )
    ids = remember(meta, rows)
    if p.reply:
        single = len(rows) == 1 and p.active == ids[0]
        current = (
            {"incident_id": p.active} if p.active and p.active not in ids else None
        )
        result = focused(
            rows,
            p.reply,
            current,
            sop=requested_procedure(db, rows, p.reply),
            label=p.active if single or current else f"{len(rows)} verified cases",
            single=single,
        )
        if (
            meta.get("cause_group_used")
            and "failures" in p.reply.parts
            and any(r["failed_attempts"] for r in rows)
        ):
            causes = {r["root_cause"] for r in rows if r["root_cause"]}
            if len(causes) == 1:
                result = (
                    result[0]
                    + "\nRecorded cause in this group · "
                    + next(iter(causes)).rstrip(".")
                    + ". The records do not establish a separate reason for every failed attempt.",
                    result[1],
                    result[2],
                )
        if (
            current
            and "causes" in p.reply.parts
            and meta.get("planning_mode") in ("primary", "backup")
        ):
            ticket = db.execute(
                "select symptoms,affected_system,is_synthetic from incidents where incident_id=%s",
                (p.active,),
            ).fetchone()
            symptoms = (ticket or {}).get("symptoms") or []
            if (
                len(symptoms) > 1
                and symptoms[-1]
                and symptoms[-1].strip().lower()
                not in ("unknown", "pending", "unconfirmed", "n/a")
            ):
                clue = symptoms[-1]
                matched = sum(
                    ticket["affected_system"] == r["affected_system"]
                    and ticket["is_synthetic"] == r["is_synthetic"]
                    and (r["symptoms"] or [None])[-1] == clue
                    for r in rows
                )
                if matched and clue not in result[0]:
                    return (
                        result[0]
                        + f"\nMatching observation · “{clue}” ({matched} of {len(rows)} cases).",
                        result[1],
                        result[2],
                    )
        return result
    if len(rows) > 10:
        evidence_table(meta, rows)
    text = "\n\n".join(summarize(rows, p.operations))
    if p.active and p.active not in ids:
        text = (
            f"{p.active} · Findings from similar cases. The current cause is unconfirmed.\n\n"
            + text
        )
    return text, ids, None


def assessment(db, rows, sop=None):
    primary = rows[0]
    if any(r["affected_system"] != primary["affected_system"] for r in rows):
        return None, None
    other = next((r for r in rows if r["root_cause"] != primary["root_cause"]), None)
    payload = safe_payload(
        None, primary, other, sop, "historical patterns and verified resolutions"
    )
    if not payload:
        return None, None
    brief, provider = ask(
        db, CLAIM_PROMPT, payload, validate=lambda v: select_claims(v, payload)
    )
    if not brief:
        return None, None
    return (
        "AI assessment\nHistorically, the following check applies to this service. "
        + brief["check"],
        provider,
    )


def service_history(db, p, meta):
    rows = verified(db, p.filters)
    if not rows:
        return (
            "No verified resolutions match this service and scope. Can you share the affected ticket or symptoms?",
            [],
            None,
        )
    ids = remember(meta, rows)
    meta["steps"].append(
        f"Checked {len(ids)} verified resolutions within the requested scope"
    )
    groups = defaultdict(list)
    for c in rows:
        groups[c["affected_system"]].append(c)
    refs = []
    lines = []
    provider = None
    for name, subset in groups.items():
        sop = applicable_procedure(db, subset)
        lines.append(
            f"{name} · {len(subset)} verified cases"
            + (" in " + p.filters["location"] if "location" in p.filters else "")
        )
        if p.reply and p.reply.style != "full":
            result, sources, _ = focused(subset, p.reply, sop=sop, label=lines.pop())
            lines.append(result)
            refs.extend(sources)
            continue
        if len(groups) == 1:
            ai, provider = assessment(db, subset, sop)
            if ai:
                lines.append(ai)
        lines.append("Confirm which pattern applies before making changes.")
        patterns = defaultdict(list)
        for row in subset:
            patterns[(row["root_cause"], tuple(row["resolution_steps"]))].append(row)
        for (cause, steps), cases in patterns.items():
            example = cases[0]
            refs.append(example["incident_id"])
            checks = (
                example["diagnostic_steps"] or (sop or {}).get("diagnostic_steps") or []
            )
            lines.append(
                f"{cause} ({len(cases)} cases · {refs[-1]})\nCheck — "
                + (
                    checks[0]
                    if checks
                    else "Confirm the symptoms with the service owner."
                )
                + "\nVerified fix — "
                + (" · ".join(steps) or "Not documented")
            )
        lines.extend(
            summarize(
                subset, [op for op in p.operations if op not in ("causes", "fixes")]
            )
        )
        if sop:
            lines.append(f"Verification · {sop['sop_id']}\n{sop['verification']}")
            refs.append(sop["sop_id"])
        else:
            lines.append("No matching procedure was found.")
    return "\n\n".join(lines), refs, provider


def search(db, p, meta):
    rows, _, current = retrieve(db, p)
    meta["steps"].append("Combined full-text and pgvector symptom rankings")
    floor = 0.48 if current else 0.37
    rows = [
        r
        for r in rows
        if r["score"] >= floor
        and r["incident_id"] != p.active
        and (not current or r["affected_system"] == current["affected_system"])
    ]
    if not rows:
        return (
            "Insufficient matching evidence. Specify the affected service or add symptoms.",
            [],
            None,
        )
    ids = remember(meta, rows)
    evidence_table(meta, rows)
    total = len(rows)
    label = "All" if p.focus == "all" else "Showing"
    verified_only = bool(p.reply) or p.filters.get("status") == "Resolved"
    service = (
        rows[0]["affected_system"]
        if len({r["affected_system"] for r in rows}) == 1
        else "campus"
    )
    lines = [
        f"{label} {total} "
        + ("verified resolved " if verified_only else "")
        + service
        + " matches"
        + (" for " + p.active if current else "")
        + "."
    ]
    meta["steps"].append(
        f"Kept {total} matches above the similarity threshold ({floor})"
    )
    provider = None
    if not verified_only:
        meta["followups"] = False
    if verified_only:
        meta["steps"].append("Required resolved status and verified evidence")
        if p.reply:
            return focused(
                rows,
                p.reply,
                sop=requested_procedure(db, rows, p.reply),
                label=lines[0],
            )
        if "fixes" in p.operations:
            ai, provider = assessment(db, rows)
            if ai:
                lines.append(ai)
        lines.extend(summarize(rows, p.operations))
    return "\n\n".join(lines), ids, provider


def complete(db, p, meta, text):
    """Verify the required evidence sections. One bounded SQL repair, no model loop."""
    if p.reply:
        meta["steps"].append("Requested findings · " + ", ".join(p.reply.parts))
        return text
    sections = {
        "causes": ("Possible cause", "Recorded causes", "Verified fix —"),
        "fixes": ("Previously worked", "Verified fixes", "Verified fix —"),
        "failures": ("Failed attempts",),
        "prevention": ("Prevention",),
        "duration": ("Average resolution time",),
        "average": ("Average resolution time",),
    }
    requested = set(p.operations) & sections.keys()
    if p.focus in ("outcomes", "prevention", "failures", "duration", "causes"):
        requested &= {p.focus}
    if not requested:
        return text
    missing = {part for part in requested if not any(h in text for h in sections[part])}
    if missing:
        ids = meta["matches"]
        rows = verified(db, {}, ids)
        if len(rows) != len(ids):
            return (
                text
                + "\n\nMissing verified evidence for "
                + ", ".join(sorted(missing))
                + "."
            )
        text += "\n\n" + "\n\n".join(summarize(rows, missing))
        meta["steps"].append("Filled missing sections from verified records")
    meta["steps"].append("Checked requested sections · " + ", ".join(sorted(requested)))
    return text
