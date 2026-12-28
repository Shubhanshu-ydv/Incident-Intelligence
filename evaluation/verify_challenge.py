"""Additional CU-5.0 free-text positives and unrelated campus reports."""

import json
from pathlib import Path
from psycopg.rows import dict_row
from app.db.config import psycopg, check
from app.assistant.reports import execute
from app.assistant.semantic import compile_plan, Instruction

queries = [
    (
        "Every time I download my hall ticket the PDF has blank pages although the preview is fine",
        "Admit cards",
    ),
    (
        "The book I returned yesterday is still showing up in my borrowed items",
        "Library circulation",
    ),
    ("The bus pass reader in the hostel gate won't open the turnstile", None),
    ("The registrar's office lost my original passport", None),
    (
        "After paying my fees the student ledger still says I owe everything",
        "Fee reconciliation",
    ),
    ("A broken window in a hostel bedroom lets rain in overnight", None),
    ("The CCTV unit above the library desk lost its recording", None),
    (
        "I handed in coursework online but the site never gave me an upload confirmation",
        "Learning platform",
    ),
    (
        "The dining hall scanner will not accept my meal card even though the other one does",
        "Mess entitlement",
    ),
    ("There is no chalk or whiteboard marker in our classroom", None),
    ("A laptop charger was stolen from my hostel study room", None),
    (
        "The biometric reader took my fingerprint but my afternoon classes still show absent",
        "Biometric attendance",
    ),
]
if __name__ == "__main__":
    results = []
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction read only")
        db.execute("set local role ii_api")
        for q, wanted in queries:
            p, m = compile_plan(
                Instruction(
                    action="investigate", mode="direct", query=q, parts=["causes"]
                ),
                None,
                [],
                [],
            )
            a, refs, _ = execute(db, p, m)
            ok = (
                (not refs and "Insufficient" in a)
                if wanted is None
                else bool(refs and a.startswith(wanted))
            )
            results.append(
                dict(
                    query=q,
                    expected=wanted or "abstain",
                    answer=a,
                    refs=refs,
                    passed=ok,
                )
            )
            if not ok:
                print(q, a[:110])
    print("Additional challenge", sum(r["passed"] for r in results), "/", len(results))
    Path("evaluation/grounding_challenge.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8"
    )
    if not all(r["passed"] for r in results):
        raise SystemExit(1)
