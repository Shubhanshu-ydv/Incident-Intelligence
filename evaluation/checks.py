"""Measure clarification, refusal and follow-up behavior without model calls or writes."""

import csv
import json
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.assistant.planner import prepare
from app.assistant.reports import execute
from app.assistant.semantic import compile_plan, Instruction
from app.db.config import check

ROOT = Path(__file__).parent


def scenarios():
    with (ROOT / "followups.psv").open(encoding="utf8") as f:
        yield from csv.DictReader(f, delimiter="|")


def evaluate(db):
    for item in scenarios():
        history, active = [], None
        for question, expected in (
            ("question", "expected"),
            ("followup", "expected_next"),
        ):
            p, m = prepare(item[question], active, history, db)
            answer, refs, _ = execute(db, p, m)
            valid = bool(
                p.active
                and p.active in item["question"].upper().replace("LIVE ", "LIVE-")
                and item[expected].lower() in answer.lower()
                and p.route == "SQL"
            )
            yield dict(
                group=question,
                question=item[question],
                passed=valid,
                route=p.route,
                answer=answer[:120],
            )
            history.insert(0, m)
            active = p.active
    for group in ("uncertain", "unsupported"):
        for question in (ROOT / f"{group}.txt").read_text(encoding="utf8").splitlines():
            if group == "unsupported":
                # Deliberately force retrieval so a planner refusal cannot mask bad matches.
                p, m = compile_plan(
                    Instruction(
                        action="investigate",
                        mode="direct",
                        query=question,
                        parts=["causes"],
                    ),
                    None,
                    [],
                    [],
                )
            else:
                p, m = prepare(question, None, [], db)
            answer, refs, _ = execute(db, p, m)
            accepted = not refs and (
                p.route == "CLARIFY" or "insufficient" in answer.lower()
            )
            yield dict(
                group=group,
                question=question,
                passed=accepted,
                route=p.route,
                answer=answer[:120],
            )


def main():
    os.environ["ENABLE_FREE_LLM"] = "false"
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        results = list(evaluate(db))
    (ROOT / "checks.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    for group in ("question", "followup", "uncertain", "unsupported"):
        subset = [r for r in results if r["group"] == group]
        print(group, sum(r["passed"] for r in subset), "/", len(subset))
        for r in subset:
            if not r["passed"]:
                print(r["question"], r["route"], r["answer"][:75])


if __name__ == "__main__":
    main()
