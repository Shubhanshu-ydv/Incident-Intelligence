"""Release-specific, read-only retrieval checks. No remote LLM or user content."""

from collections import Counter
import argparse
import json
import time
import statistics
from pathlib import Path
from psycopg.rows import dict_row
from app.db.config import psycopg, check
from app.assistant.semantic import Instruction, compile_plan
from app.assistant.reports import execute

NEGATIVE = [
    "My lunar rover lost telemetry while orbiting Mars",
    "How do I repair the broken espresso handle on my home coffee machine",
    "My scuba tank pressure regulator leaks in sea water",
    "I need a replacement windshield for my personal automobile",
    "The campus swimming pool has a cracked underwater flood light",
    "The library roof is leaking rain water into the reading area",
    "An elevator stops between floors at the hostel",
    "The hostel laundry dryer stopped spinning this morning",
    "Someone lost a red backpack in a campus lecture hall",
    "What is the current price of platinum",
]


def evaluate(db):
    assert (
        db.execute("select edition from ii_history_release").fetchone()["edition"]
        == "CU-5.0"
    )
    tickets = db.execute(
        "select incident_id,affected_system,symptoms from incidents where incident_id like 'LIVE-%' and is_synthetic order by 1"
    ).fetchall()
    assert len(tickets) == 30
    rows = db.execute(
        """select i.incident_id, i.affected_system, i.symptoms,h.episode,r.root_cause,r.resolution_time_minutes from incidents i join resolutions r using(incident_id) join ii_history_context h using(incident_id)
      where r.verified and i.status='Resolved' and i.is_synthetic"""
    ).fetchall()
    by_id = {r["incident_id"]: r for r in rows}
    results = []
    for item in [*tickets, *NEGATIVE]:
        ticket = isinstance(item, dict)
        key = item["incident_id"] if ticket else item
        inst = Instruction(
            action="investigate",
            target="ticket" if ticket else "none",
            query="" if ticket else key,
            mode="direct",
            parts=["causes"],
        )
        p, m = compile_plan(inst, None, [key] if ticket else [], [])
        m.update(planner="fixture", planning_mode="primary")
        start = time.monotonic()
        answer, refs, _ = execute(db, p, m)
        elapsed = round(1000 * (time.monotonic() - start))
        selected = [by_id[k] for k in refs if k in by_id]
        if not ticket or key >= "LIVE-028":
            kind = "unsupported"
            ok = not refs and ("insufficient" in answer.lower() or p.route == "CLARIFY")
        elif key >= "LIVE-025":
            kind = "ambiguous"
            ok = p.route == "CLARIFY" or "insufficient" in answer.lower()
        else:
            kind = "known"
            ok = bool(
                selected
                and item["symptoms"][-1] in selected[0]["symptoms"]
                and len({r["episode"] for r in selected}) == len(selected) == len(refs)
                and all(
                    r["affected_system"] == item["affected_system"]
                    and r["root_cause"].rstrip(".") in answer
                    for r in selected
                )
                and "confirmation" in answer
            )
        results.append(
            dict(
                query=key,
                kind=kind,
                passed=bool(ok),
                ms=elapsed,
                sources=refs,
                answer=answer,
            )
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        results = evaluate(db)
    print(Counter((r["kind"], r["passed"]) for r in results))
    print("Median ms", statistics.median(r["ms"] for r in results))
    print("Failed", [r["query"] for r in results if not r["passed"]])
    path = Path("evaluation") / (
        "grounding_baseline.json" if args.baseline else "grounding.json"
    )
    path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8")
    if not all(r["passed"] for r in results):
        raise SystemExit(1)
