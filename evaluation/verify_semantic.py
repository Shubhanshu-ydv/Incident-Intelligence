"""Opt-in provider smoke check using synthetic questions, with database writes rolled back."""

import json
from app.db.config import psycopg, check
from psycopg.rows import dict_row
from app.assistant.planner import prepare
from app.assistant.reports import execute


def replay(threads, *, initial=None):
    results = []
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        try:
            import uuid

            uid = str(uuid.uuid4())
            db.execute(
                "insert into auth.users(id,email) values(%s,%s)",
                (uid, uid + "@example.invalid"),
            )
            db.execute("set local role ii_api")
            db.execute("set local statement_timeout=8000")
            db.execute("select set_config('request.jwt.claim.sub',%s,true)", (uid,))
            for questions in threads:
                memory = list(initial or [])
                active = (
                    (memory[0].get("state") or {}).get("ticket") if memory else None
                )
                for question in questions:
                    p, m = prepare(question, active, memory, db)
                    text, refs, provider = execute(db, p, m)
                    entry = dict(
                        question=question,
                        route=p.route,
                        planner=m.get("planner"),
                        mode=m.get("response_mode"),
                        action=m.get("proposed"),
                        attempts=m.get("planning_attempts"),
                        provider=provider,
                        answer=text,
                        sources=refs[:8],
                        steps=m["steps"],
                    )
                    print(
                        question,
                        p.route,
                        entry["planner"],
                        entry["action"],
                        entry["mode"],
                        provider,
                        text[:105],
                        entry["attempts"],
                        flush=True,
                    )
                    results.append(entry)
                    active = p.active
                    memory.insert(0, m)
        finally:
            db.rollback()
    return results


if __name__ == "__main__":
    from pathlib import Path

    results = replay(
        [
            ["currently top 10 most severe incidents ?", "Which of these are in B3?"],
            ["Where is LIVE-007?"],
            ["tell me the main cause of the live 008?", "What evidence supports that?"],
            ["How many historical cases are waiting for a vendor?", "List those."],
            ["Hostel me wifi nahi chal raha", "option 2"],
        ]
    )
    checks = [
        lambda r: r["action"] == "rank" and "Showing 10 active" in r["answer"],
        lambda r: "LIVE-008" in r["sources"] and "B3" in r["answer"],
        lambda r: "204" in r["answer"] and "B1" in r["answer"],
        lambda r: (
            "stale term mapping" in r["answer"] and "Prevention" not in r["answer"]
        ),
        lambda r: "previous semester" in r["answer"].lower() and bool(r["sources"]),
        lambda r: "32 historical reports" in r["answer"],
        lambda r: "32 historical reports" in r["answer"] and bool(r["sources"]),
        lambda r: r["route"] == "CLARIFY" and "affected" in r["answer"],
        lambda r: "Evening demand" in r["answer"],
    ]
    for row, expect in zip(results, checks, strict=True):
        row["passed"] = bool(row["planner"] not in (None, "Local") and expect(row))
    print("Live acceptance", sum(r["passed"] for r in results), "/", len(results))
    Path("evaluation/semantic_live.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8"
    )
    if not all(r["passed"] for r in results):
        raise SystemExit(1)
