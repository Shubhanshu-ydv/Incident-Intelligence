"""Answer assembly. Historical imports are preserved for existing clients."""

from app.assistant.briefing import present
from app.llm.providers import ask
from app.assistant.query_plan import Plan as Plan
from app.assistant.offline_intent import plan as plan
from app.db.incident_queries import (
    conditions as conditions,
    groups as groups,
    structured,
)
from app.retrieval.retrieval import retrieve, distinct_events as distinct_events


def answer(db, p):
    if p.route == "NONE":
        return (
            "I can compare blocks, find hostel Wi-Fi tickets, check exam portal incidents and investigate a report using verified campus examples.",
            [],
            None,
        )
    if p.route == "CLARIFY":
        return p.clarification, [], None
    if p.route == "SQL":
        rows = structured(db, p)
        if p.intent == "rank" and rows:
            scope = p.filters["status"].lower()
            lines = [
                f"Showing {len(rows)} {scope} incident{'s' if len(rows) != 1 else ''} by severity, newest first within each level."
            ]
            for n, row in enumerate(rows, 1):
                lines.append(
                    f"{n}. {row['incident_id']} · {row['severity']} · {row['status']} · {row['location']} · {row['affected_system']}\n{row['title']}"
                )
            return "\n\n".join(lines), [row["incident_id"] for row in rows], None
        return (
            (
                "\n".join(" · ".join(str(x) for x in r.values()) for r in rows)
                or "No matching incidents."
            )
            + (" minutes" if p.intent == "average" else ""),
            [r["incident_id"] for r in rows if "incident_id" in r],
            None,
        )
    cases, sops, current = retrieve(db, p)
    if p.route == "CLARIFY":
        return p.clarification, [], None
    cases = [c for c in cases if c["score"] >= (0.48 if current else 0.37)]
    if p.matched and {c["incident_id"] for c in cases} != set(p.matched):
        return (
            "The previous evidence changed. Please run the investigation again.",
            [],
            None,
        )
    if not cases:
        return (
            "Insufficient matching evidence. No verified case matched closely enough. "
            + (
                "Check the selected service and describe the exact symptom and any error message in the report."
                if current
                else "Which service is affected, and what symptom or error did you see?"
            ),
            [],
            None,
        )
    if p.intent == "search":
        return (
            "\n".join(c["incident_id"] + " · " + c["title"] for c in cases),
            [c["incident_id"] for c in cases],
            None,
        )
    p.matched = [c["incident_id"] for c in cases]
    # Only the in-flight request sees PostgreSQL row versions.
    for row in [*cases, current, *sops, cases[0].get("comparison")]:
        if row and row.get("row_version"):
            p._versions[row.get("incident_id") or row["sop_id"]] = row["row_version"]
    mean_line = None
    if "average" in p.operations:
        # Exact SQL over the same authorized, verified records returned below.
        ids = [c["incident_id"] for c in cases]
        stats = db.execute(
            """
            select count(*) as n, round(avg(r.resolution_time_minutes), 2) as minutes
            from resolutions r join incidents i using (incident_id)
            where i.incident_id=any(%s) and i.status='Resolved' and r.verified
        """,
            (ids,),
        ).fetchone()
        if stats["n"] != len(ids) or stats["minutes"] is None:
            return (
                "The matching cases changed during retrieval. Please repeat the question.",
                [],
                None,
            )
        unit = "case" if len(ids) == 1 else "cases"
        mean_line = f"Average resolution time across {len(ids)} similar verified {unit} · {stats['minutes']} minutes."
    if p.focus == "duration" and mean_line and not p.reply:
        return (
            mean_line
            + "\n"
            + " · ".join(
                f"{c['incident_id']} ({c['resolution_time_minutes']} min)"
                for c in cases
            ),
            p.matched,
            None,
        )
    if p.focus == "outcomes":
        from collections import defaultdict

        outcomes = defaultdict(list)
        for c in cases:
            outcomes[c["resolution_steps"][0]].append(c["incident_id"])
        details = [
            f"{len(ids)} of {len(cases)} — {fix} ({', '.join(ids)})"
            for fix, ids in sorted(outcomes.items(), key=lambda kv: -len(kv[1]))
        ]
        return (
            "Verified fixes in these matches, by frequency. These records do not establish a success rate across all attempts.\n\n"
            + "\n".join(details),
            p.matched,
            None,
        )
    return present(
        cases,
        current,
        sops,
        mean_line,
        p.semantic,
        ask,
        db,
        focus_only=p.focus,
        reply=p.reply,
    )
