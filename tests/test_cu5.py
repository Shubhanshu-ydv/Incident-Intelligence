"""Dataset invariants, negative controls and non-template dialogue checks."""

import os
import unittest
from unittest.mock import Mock, patch
from decimal import Decimal
from psycopg.rows import dict_row
from app.db.config import psycopg, check
from data.resolution_outcomes import build, validate
from app.assistant.planner import prepare
from app.assistant.reports import execute
from app.assistant.rag import Plan, distinct_events
from app.assistant.evidence import audit_sample


class Checks(unittest.TestCase):
    def test_data(self):
        counts = validate(build())
        self.assertEqual(counts["confirmed"], 2130)

    def test_one_vote(self):
        sample = [
            dict(episode="A", incident_id="1"),
            dict(episode="B", incident_id="2"),
            dict(episode="A", incident_id="3"),
        ]
        self.assertEqual(distinct_events(sample), sample[:2])

    def test_forged_claims(self):
        db = Mock()
        db.execute.return_value.fetchall.return_value = [
            dict(
                incident_id="HIST-5000",
                event="A",
                root_cause="x",
                minutes=Decimal("3.00"),
            )
        ]
        for answer in (
            "Claim HIST-4200",
            "Average resolution time across 1 similar verified case · 4.00 minutes.",
        ):
            p = Plan(matched=["HIST-5000"])
            self.assertEqual(
                audit_sample(db, p, dict(steps=[]), (answer, p.matched, None))[1], []
            )

    @patch.dict(os.environ, ENABLE_FREE_LLM="false")
    def test_ordinal(self):
        db = Mock()
        p, m = prepare("Hostel wifi isn't working", db=db)
        self.assertEqual(p.route, "CLARIFY")
        self.assertEqual(
            prepare("option 2", history=[m], db=db)[1]["case_ctx"]["branch"], "H2"
        )


@unittest.skipUnless(os.getenv("CAMPUS_TEST_DB"), "requires CU-5 database")
class Replay(unittest.TestCase):
    def setUp(self):
        self.db = psycopg.connect(**check(), row_factory=dict_row)
        self.addCleanup(self.db.close)
        self.db.execute("set transaction read only")
        self.db.execute("set local role ii_api")
        self.memory = []
        self.active = None

    def ask(self, q):
        with patch.dict(os.environ, ENABLE_FREE_LLM="false"):
            p, m = prepare(q, self.active, self.memory, self.db)
            text, self.refs, _ = execute(self.db, p, m)
            self.memory.insert(0, m)
            self.active = p.active
            return text

    def test_workaround(self):
        self.assertIn("Workaround only", self.ask("What fixed HIST-3417?"))
        self.assertIn("No verified fix", self.ask("Was it really fixed?"))
        self.assertIn(
            "42 historical reports", self.ask("How many cases had only a workaround?")
        )

    def test_outage(self):
        self.assertIn(
            "HIST-4853",
            self.ask("Which reports belong to the same outage as HIST-3407?"),
        )
        self.assertEqual(len(self.refs), 3)

    def test_recovery(self):
        self.assertIn("Cause unknown", self.ask("What caused HIST-3434?"))
        self.assertIn("No verified fix", self.ask("And what fixed HIST-3421?"))

    def test_evidence(self):
        self.assertIn("stale term", self.ask("Why did LIVE-008 happen?"))
        self.assertEqual(self.memory[0]["support"]["events"], 3)
        self.assertNotIn("HIST-3417", self.refs)

    def test_scope(self):
        n = self.db.execute(
            "select count(*) n from incidents join ii_history_context using(incident_id) where location='B3' and disposition='vendor_pending'"
        ).fetchone()["n"]
        self.assertIn(
            f"{n} historical reports",
            self.ask("How many cases are waiting for a vendor in B3?"),
        )
        self.assertIn(f"{n} historical reports", self.ask("List those"))
