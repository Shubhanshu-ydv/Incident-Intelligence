"""Opt-in provider replay from a synthetic investigation and an interrupted thread."""

import json
from pathlib import Path
from evaluation.verify_semantic import replay
from app.assistant.semantic import TRIAGE

ids = ["HIST-5750", "HIST-3847", "HIST-4232", "HIST-4500", "HIST-5753"]
investigation = dict(
    proposed="investigate",
    matches=ids,
    state=dict(ticket="LIVE-019", evidence=ids),
    reply=dict(parts=["causes", "fixes", "failures", "checks"]),
)
summary = dict(
    proposed="outcome",
    outcome_query=dict(kinds=["confirmed"]),
    state=dict(population=True),
)
service = "Uniform collection"
menu = dict(
    proposed="clarify",
    filters=dict(affected_system=service),
    choices=[TRIAGE[service][f"option_{i}"] for i in range(1, 5)],
)
failed = "Which attempts failed and why?"
count = "How many historical incidents had the same root cause?"
observation = "The desk recognises only morning tokens and rejects my confirmed uniform pickup code."

if __name__ == "__main__":
    rows = replay([[count, failed]], initial=[investigation])
    rows += replay([[failed]], initial=[summary, investigation])
    rows += replay(
        [[observation], [menu["choices"][3]], [count]],
        initial=[menu] * 4 + [dict(proposed="clarify"), summary, investigation],
    )
    checks = [
        lambda r: "10 verified resolved" in r["answer"],
        lambda r: "scanner brightness" in r["answer"] and "7 of 10" in r["answer"],
        lambda r: "scanner brightness" in r["answer"],
        lambda r: "afternoon" in r["answer"].lower(),
        lambda r: "scanner" in r["answer"].lower(),
        lambda r: "10 verified resolved" in r["answer"],
    ]
    for row, check in zip(rows, checks, strict=True):
        row["passed"] = bool(
            row["planner"] not in (None, "Local")
            and row["route"] != "CLARIFY"
            and check(row)
        )
    Path("evaluation/followups_live.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf8"
    )
    print("Passed", sum(row["passed"] for row in rows), "/", len(rows))
    if not all(r["passed"] for r in rows):
        raise SystemExit(1)
