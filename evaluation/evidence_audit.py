"""Audit returned historical sources after production filtering on fixed investigation plans."""

from collections import Counter
import json
import os

import psycopg
from psycopg.rows import dict_row

from app.assistant.semantic import Instruction, compile_plan
from app.assistant.reports import execute
from app.db.config import check
from evaluation.benchmark import ROOT, questions
from evaluation.encoders import documents


def main():
    os.environ["ENABLE_FREE_LLM"] = "false"
    services = {r["id"]: r["service"] for r in documents()}
    summary = {}
    results = []
    reasons = Counter()
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        for i, q in enumerate(questions()):
            plan, meta = compile_plan(
                Instruction(
                    action="investigate",
                    mode="direct",
                    query=q["question"],
                    parts=["causes"],
                ),
                None,
                [],
                [],
            )
            _, refs, _ = execute(db, plan, meta)
            evidence = [x for x in refs if x in services]
            if not evidence:
                verdict = "abstained"
                reasons[plan.rejection_stage or "answer_validation"] += 1
            elif all(services[x] == q["service"] for x in evidence):
                verdict = "service_match"
            else:
                verdict = "different_service"
            results.append(
                dict(row=i + 1, group=q["group"], verdict=verdict, sources=evidence)
            )
    for group in ["all", "english", "hinglish", "typo"]:
        selected = [r for r in results if group == "all" or r["group"] == group]
        summary[group] = dict(Counter(r["verdict"] for r in selected))
    summary["all"]["abstention_stages"] = dict(reasons)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results/evidence.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf8", newline="\n"
    )
    (ROOT / "evidence_details.json").write_text(
        json.dumps(results, indent=2), encoding="utf8"
    )
    print(summary)


if __name__ == "__main__":
    main()
