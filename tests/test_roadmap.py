"""Replay all paired review probes against a read-only campus snapshot."""

import os
import unittest
import time
import json
from pathlib import Path

results = []


class Measure:
    def __init__(self, db):
        self.db = db
        self.calls = []

    def execute(self, sql, args=None):
        if "insert into usage_log" in sql:
            self.calls.append(dict(provider=args[0], status=args[1], tokens=args[2]))
        return self.db.execute(sql, args)


from unittest.mock import patch
from psycopg.rows import dict_row
from app.db.config import check, psycopg
from app.assistant.planner import prepare
from app.assistant.reports import execute


@unittest.skipUnless(
    __name__ == "__main__" or os.getenv("CAMPUS_TEST_DB"), "requires synthetic snapshot"
)
class Conversation(unittest.TestCase):
    def setUp(self):
        self.db = psycopg.connect(**check(), row_factory=dict_row)
        self.addCleanup(self.db.close)
        if not os.getenv("CAMPUS_TEST_PROVIDERS"):
            self.db.execute("set transaction read only")
        self.addCleanup(self.db.rollback)
        self.db.execute("set local role ii_api")
        self.db = Measure(self.db)
        self.db.execute("set local time zone 'Asia/Kolkata'")
        if self.db.execute(
            "select 1 from incidents where not is_synthetic limit 1"
        ).fetchone():
            raise ValueError(
                "Requires a synthetic-only snapshot before saving transcripts"
            )
        self.memory = []
        self.ticket = None
        switch = patch.dict(
            os.environ,
            ENABLE_FREE_LLM="true" if os.getenv("CAMPUS_TEST_PROVIDERS") else "false",
        )
        switch.start()
        self.addCleanup(switch.stop)

    def send(self, q):
        start = time.perf_counter()
        self.db.calls = []
        p, m = prepare(q, self.ticket, self.memory, self.db)
        text, refs, _ = execute(self.db, p, m)
        self.ticket = p.active
        self.memory.insert(0, m)
        self.refs = refs
        self.meta = m
        results.append(
            dict(
                thread=self._testMethodName,
                question=q,
                answer=text,
                route=p.route,
                planner=m.get("planner"),
                sources=refs,
                table=m.get("table"),
                steps=m.get("steps"),
                ms=round((time.perf_counter() - start) * 1000),
                calls=self.db.calls,
            )
        )
        print(q, m.get("planner"), p.route, text[:115], flush=True)
        return text

    def test_population(self):
        self.assertIn(
            "21 matching", self.send("How many active incidents are critical?")
        )
        self.assertIn("10 matching", self.send("How many are still open?"))
        self.send("Which blocks are they in?")
        counts = dict(self.meta["table"]["rows"])
        self.assertEqual(sum(int(v) for v in counts.values()), 10)
        self.assertEqual(counts["Central Library"], "3")

    def test_reason(self):
        self.assertIn("stale term", self.send("What caused LIVE-008?"))
        self.assertIn("previous semester", self.send("What evidence supports that?"))
        self.assertIn(
            "13 verified",
            self.send("How many fee reconciliation incidents had that same cause?"),
        )
        self.assertIn("settlement", self.send("What would rule it out?").lower())

    def test_subset(self):
        self.send("Show the five most urgent open incidents")
        self.assertEqual(len(self.refs), 5)
        self.send("Which of these are in B3?")
        self.assertEqual(self.refs, ["LIVE-008"])

    def test_check_first(self):
        self.assertIn(
            "settlement",
            self.send(
                "A student's fees were taken out of their bank, but they still owe the same amount. What should we check first?"
            ).lower(),
        )

    def test_status(self):
        self.assertIn("Open", self.send("Is LIVE-008 resolved yet?"))

    def test_ties(self):
        self.send("Which building has the most unresolved tickets?")
        self.assertEqual(dict(self.meta["table"]["rows"]), {"B3": "19"})

    def test_compare(self):
        self.send("Compare average resolution time in B1 and E1.")
        self.assertEqual(
            {r[0]: r[-1] for r in self.meta["table"]["rows"]},
            {"B1": "216.30", "E1": "178.84"},
        )

    def test_rate(self):
        self.assertIn(
            "54.7%",
            self.send("What percentage of resolved cases have a failed attempt?"),
        )

    def test_fix(self):
        self.assertIn("retained batch", self.send("Give me just the fix for LIVE-005"))

    def test_confidence(self):
        self.assertIn(
            "insufficient",
            self.send("How confident are we about the cause of LIVE-025?").lower(),
        )

    def test_hostel(self):
        self.assertIn(
            "residence",
            self.send(
                "My hostel internet works in the morning but calls drop at night. What are the likely causes?"
            ).lower(),
        )


if __name__ == "__main__":
    os.environ["CAMPUS_TEST_DB"] = "1"
    run = unittest.main(exit=False)
    if not run.result.wasSuccessful():
        raise SystemExit(1)
    mode = "providers" if os.getenv("CAMPUS_TEST_PROVIDERS") else "local"
    if len(results) == 17:
        Path(f"evaluation/cu5_dialogue_{mode}.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8"
        )
