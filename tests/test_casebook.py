"""Isolation, routing, eligibility and versioning tests for the synthetic case supplement."""

import unittest
import os
import csv
import json
import uuid
from unittest.mock import patch
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
from datetime import datetime
from data.casebook import EDITION, BASE, TRIAGE, EXTRA, build, document
from data.casebook.diagnose import route
from app.assistant.planner import normalize, prepare
from app.assistant.reports import execute
from app.db.config import psycopg, check
from psycopg.rows import dict_row
from tests.test_live import identity


class Enabled:
    def execute(self, sql, args):
        assert sql.startswith("select 1 from ii_case_editions")
        return SimpleNamespace(fetchone=lambda: True)


def classify(question, prior=None, active=None):
    return route(normalize(question), active, [prior] if prior else [], Enabled())


class CasebookTests(unittest.TestCase):
    def test_coverage(self):
        events = build()
        self.assertEqual(len(events), 106)
        self.assertEqual(len({e["id"] for e in events}), 106)
        self.assertEqual(len({e["service"] for e in events}), 30)
        self.assertEqual(len({document(e) for e in events}), 106)
        counts = Counter(e["branch"] for e in events)
        for k in BASE:
            self.assertEqual(counts[k], 5)
        for e in events:
            self.assertEqual(
                (
                    datetime.fromisoformat(e["resolved_at"])
                    - datetime.fromisoformat(e["reported_at"])
                ).total_seconds(),
                60 * e["minutes"],
            )
            self.assertNotIn(e["action"], document(e))
            self.assertTrue(e["is_synthetic"])

    def test_options(self):
        for svc, t in TRIAGE.items():
            prev = {"case_ctx": dict(edition=EDITION, service=svc, topic="cause")}
            for i in range(1, 5):
                with self.subTest(service=svc, choice=i):
                    p, m = classify(t[f"option_{i}"], prev)
                    self.assertEqual(m["case_ctx"]["branch"], t[f"case_{i}"])
            with self.subTest(conflict=svc):
                result = classify(t["conflict"], prev)
                self.assertTrue(result and result[0].route == "CLARIFY")

    def test_extension(self):
        for i, r in enumerate(EXTRA, 1):
            with self.subTest(service=r["service"]):
                p, m = classify(
                    r["service"] + ". " + r["report"] + " " + r["observation"] + " Why?"
                )
                self.assertEqual(m["case_ctx"]["branch"], f"X{i:02}")

    def test_boundaries(self):
        for q in [
            "How many hostel WiFi incidents?",
            "Show LIVE-008 fee payment",
            "List all fee reconciliation incidents",
            "What percentage of fee payments failed?",
            "Average time for uniform collection",
            "What caused INC-235ABC?",
            "How many admit cards were reported yesterday?",
        ]:
            self.assertIsNone(classify(q), q)
        self.assertIsNone(classify("My hostel WiFi is slow, why?", active="INC-235ABC"))
        self.assertIsNone(route("fee payment missing", None, [], None))
        self.assertEqual(prepare("Which incidents yesterday?")[0].route, "CLARIFY")
        self.assertIsNone(classify("Why is my fee discount wrong?"))

    def test_known_service(self):
        # Same service information as the earlier 32-query offline comparison.
        scores = []
        for source in ["pilot-probes", "stress"]:
            with Path("tests/fixtures/" + source + ".psv").open(
                encoding="utf8"
            ) as f:
                for row in csv.DictReader(f, delimiter="|"):
                    prior = {
                        "case_ctx": dict(
                            service=row["service"], edition=EDITION, topic="cause"
                        )
                    }
                    result = classify(row["question"], prior)
                    got = result[1]["case_ctx"]["branch"] if result else None
                    scores.append((row["expected"], got))
        print(
            "Known-service routes", len(scores), [(a, b) for a, b in scores if a != b]
        )
        self.assertGreaterEqual(sum(a == b for a, b in scores if a[1] in "12"), 12)
        self.assertGreaterEqual(sum(a == b for a, b in scores), 28)


@unittest.skipUnless(os.getenv("CAMPUS_TEST_DB"), "integration database")
class Integration(unittest.TestCase):
    @patch.dict(os.environ, ENABLE_FREE_LLM="false")
    def test_switch(self):
        with psycopg.connect(**check(), row_factory=dict_row) as db:
            try:
                uid = uuid.uuid4()
                db.execute(
                    "insert into auth.users(id,email) values(%s,%s)",
                    (uid, str(uid) + "@example.invalid"),
                )
                for status in [True, False, True]:
                    db.execute(
                        "update ii_case_editions set enabled=%s where edition=%s",
                        (status, EDITION),
                    )
                    db.execute("set local role ii_api")
                    identity(db, uid)
                    self.assertEqual(
                        db.execute("select count(*) n from ii_case_events").fetchone()[
                            "n"
                        ],
                        106 if status else 0,
                    )
                    self.assertFalse(
                        db.execute(
                            "select has_table_privilege(current_user,'ii_case_events','update') ok"
                        ).fetchone()["ok"]
                    )
                    result = route("my fees are in the previous term", None, [], db)
                    self.assertEqual(bool(result), status)
                    if result:
                        p, m = result
                        answer, refs, provider = execute(db, p, m)
                        self.assertIn("stale term mapping", answer)
                        self.assertIsNone(provider)
                        self.assertFalse(refs)
                        self.assertEqual(m["case_example"]["branch"], "F1")
                        p, m = prepare("What caused CU3-006 and what worked?", db=db)
                        response, _, _ = execute(db, p, m)
                        event = m["case_example"]
                        self.assertEqual(event["id"], "CU3-006")
                        self.assertIn(event["finding"], response)
                        self.assertIn(event["action"], response)
                        p, m = prepare("What failed?", history=[m], db=db)
                        self.assertIn("Failed attempt", execute(db, p, m)[0])
                        self.assertEqual(m["case_example"]["id"], "CU3-006")
                    db.execute("reset role")
            finally:
                db.rollback()
