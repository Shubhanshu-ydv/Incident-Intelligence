import os
import unittest
import json
from unittest.mock import patch, Mock
from fastapi.testclient import TestClient
from app.api.server import app, limit, HTTPException, Report
from app.assistant.rag import plan, conditions, answer
from app.llm import providers
from app.retrieval.model import embed
from app.db.config import read


class Tests(unittest.TestCase):
    def test_auth_and_cors(self):
        c = TestClient(app)
        for p in (
            "/me",
            "/incidents",
            "/metrics",
            "/users",
            "/sessions",
            "/system",
            "/system/groq",
        ):
            r = c.get(p, headers={"Origin": "https://example.org"})
            self.assertEqual(r.status_code, 401)
            self.assertNotIn("access-control-allow-origin", r.headers)
        self.assertEqual(set(c.get("/config").json()), {"url", "key"})
        self.assertEqual(c.get("/health").status_code, 200)

    def test_no_mass_assignment(self):
        with self.assertRaises(ValueError):
            Report(
                title="a",
                description="b",
                severity="High",
                category="Network",
                location="B1",
                affected_system="x",
                assigned="admin",
            )

    def test_limit(self):
        limit("test", 1)
        with self.assertRaises(HTTPException):
            limit("test", 1)

    def test_severity_ranking(self):
        p = plan("currently top 10 most severe incidents ?", "LIVE-001")
        self.assertEqual(
            (p.route, p.intent, p.filters, p.limit),
            ("SQL", "rank", {"status": "active"}, 10),
        )
        db = Mock()
        db.execute.return_value.fetchall.return_value = [
            dict(
                incident_id="LIVE-002",
                severity="Critical",
                status="Open",
                location="E1",
                affected_system="Lab network",
                title="Network issue",
            )
        ]
        text, refs, provider = answer(db, p)
        self.assertIn("1. LIVE-002", text)
        self.assertEqual(refs, ["LIVE-002"])
        self.assertIsNone(provider)
        self.assertEqual(db.execute.call_args.args[1], [10])
        p = plan("Top 3 resolved incidents by severity in B1")
        self.assertEqual(
            (p.limit, p.filters), (3, {"status": "Resolved", "location": "B1"})
        )
        self.assertEqual(plan("Which block has the most incidents?").intent, "group")
        self.assertEqual(plan("How many active critical incidents?").intent, "count")

    def test_plan(self):
        for q in [
            "What approach failed last time?",
            "Is there an alternative?",
            "How long did it take to resolve?",
            "Has this happened before?",
            "How can we prevent this in the future?",
        ]:
            self.assertEqual(plan(q, "LIVE-001").route, "HYBRID")
        self.assertEqual(plan("How can we solve it?").route, "CLARIFY")
        self.assertEqual(plan("Show LIVE-001 and LIVE-002").route, "CLARIFY")
        p = plan(
            "Find critical incidents related to overheating in B1 during the previous month."
        )
        self.assertEqual(p.route, "HYBRID")
        self.assertEqual(
            p.filters, dict(severity="Critical", location="B1", period="last")
        )
        self.assertEqual(p.semantic, "overheating")
        self.assertEqual(plan("how many critical tickets").route, "SQL")
        self.assertNotIn("DROP", conditions({"location": "'; DROP"})[0])

    def test_combined_case_and_average(self):
        prompt = "How can we resolve LIVE-001 based on similar historical incidents? What were the possible root causes, successful solutions, failed attempts, and average resolution time?"
        for code in ["LIVE-001", "LIVE-005"]:
            p = plan(prompt.replace("LIVE-001", code), "LIVE-003")
            self.assertEqual((p.route, p.active), ("HYBRID", code))
            self.assertEqual(p.operations, ["lookup", "similar", "sop", "average"])
            self.assertNotIn("failed", p.filters)
            self.assertNotIn("status", p.filters)
        self.assertEqual(
            plan("What was their average resolution time?", "LIVE-005").route, "HYBRID"
        )
        self.assertEqual(
            plan("Average resolution time for similar incidents?").route, "CLARIFY"
        )
        for q in [
            "Average historical resolution time?",
            "What is the average time to resolve incidents?",
            "Average resolution time for cases with failed attempts?",
        ]:
            self.assertEqual(plan(q, "LIVE-005").route, "SQL")

    def test_matched_mean_with_unverified_demo_copy(self):
        cases = [
            dict(
                incident_id="HIST-" + str(n),
                score=score,
                affected_system="Library circulation",
                root_cause="Stale view",
                symptoms=["Stale return"],
                diagnostic_steps=["Check receipt"],
                resolution_steps=["Refresh"],
                failed_attempts=failed,
                prevention_steps=["Reconcile returns"],
                resolution_time_minutes=minutes,
            )
            for n, score, minutes, failed in [
                (1, 0.9, 10, []),
                (2, 0.8, 23, ["Rescan"]),
                (3, 0.1, 999, []),
            ]
        ]
        current = dict(
            incident_id="LIVE-005",
            status="Open",
            title="Missing return",
            symptoms=["Stale return"],
            is_synthetic=True,
        )
        db = Mock()
        db.execute.return_value.fetchone.return_value = {"n": 2, "minutes": "16.50"}
        p = plan("Average resolution time for incidents similar to LIVE-005?")
        with (
            patch("app.assistant.rag.retrieve", return_value=(cases, [], current)),
            patch("app.assistant.rag.ask") as llm,
        ):
            result, refs, provider = answer(db, p)
        llm.assert_not_called()
        self.assertIsNone(provider)
        self.assertEqual(refs, ["HIST-1", "HIST-2"])
        self.assertEqual(db.execute.call_args.args[1], (refs,))
        for term in (
            "16.50 minutes",
            "Rescan",
            "Refresh",
            "Evidence summary",
            "Stale view",
        ):
            self.assertIn(term, result)

    def test_abstain(self):
        with patch("app.assistant.rag.retrieve", return_value=([], [], None)):
            self.assertFalse(
                answer(None, plan("Find past cases where traffic drops"))[1]
            )

    def test_case_response(self):
        case = dict(
            incident_id="HIST-001",
            score=0.9,
            affected_system="Learning platform",
            root_cause="Overload",
            symptoms=["slow"],
            resolution_time_minutes=5,
            diagnostic_steps=["measure"],
            resolution_steps=["balance"],
            prevention_steps=["monitor"],
            failed_attempts=["restart"],
        )
        current = dict(
            incident_id="INC-001",
            status="Open",
            title="slow",
            is_synthetic=False,
            symptoms=["pending"],
        )
        with patch("app.assistant.rag.retrieve", return_value=([case], [], current)):
            output, refs, _ = answer(None, plan("What failed last time?", "INC-001"))
            self.assertIn("restart", output)
            self.assertIn("incomplete", output)
            self.assertEqual(refs, ["HIST-001"])

    def test_vectors(self):
        a, b, c = embed(
            ["Network traffic congestion", "High network traffic", "Cooling fan failed"]
        )
        self.assertEqual(len(a), 384)
        self.assertGreater(
            sum(i * j for i, j in zip(a, b)), sum(i * j for i, j in zip(a, c))
        )

    def test_split(self):
        self.assertEqual(len(read("evaluation/questions")), 69)
        self.assertFalse(
            {
                x["incident_id"]
                for x in read("data/campus_data/incidents")
                if x["status"] != "Resolved"
            }
            & {x["incident_id"] for x in read("data/campus_data/incident_resolutions")}
        )

    def test_redaction(self):
        self.assertNotIn("abc123", providers.redact("password: abc123"))
        self.assertNotIn("@", providers.redact("john@example.org"))

    @patch.dict(
        os.environ,
        ENABLE_FREE_LLM="true",
        GROQ_API_KEY="test",
        GEMINI_API_KEY="test",
        OPENROUTER_API_KEY="test",
        LLM_FAILOVER_ENABLED="true",
    )
    @patch("app.llm.providers.time.sleep")
    @patch("app.llm.providers.post")
    def test_failover(self, post, sleep):
        providers.cool.clear()
        ok = Mock(status_code=200)
        ok.json.return_value = {
            "choices": [{"finish_reason": "stop", "message": {"content": '{"best":0}'}}]
        }
        post.side_effect = [
            Mock(status_code=429, headers={}),
            Mock(status_code=503),
            Mock(status_code=503),
            ok,
        ]
        self.assertEqual(providers.ask(Mock(), "test", [])[1], "OPENROUTER")
        self.assertEqual(post.call_args.kwargs["json"]["model"], "openrouter/free")
        self.assertEqual(
            post.call_args.kwargs["json"]["provider"]["max_price"]["prompt"], 0
        )
        self.assertIn("GROQ", providers.cool)
        providers.cool.clear()
        post.side_effect = [Mock(status_code=403)]
        self.assertIsNone(providers.ask(Mock(), "test", [])[0])

    def test_bundle(self):
        from pathlib import Path

        for f in Path("web/dist/assets").glob("*.js"):
            contents = f.read_text(encoding="utf8")
            for k in (
                "SUPABASE_SECRET_KEY",
                "GROQ_API_KEY",
                "DATABASE_URL",
                "OPENROUTER_API_KEY",
                "GEMINI_API_KEY",
            ):
                if os.getenv(k):
                    self.assertFalse(
                        os.getenv(k) in contents, "Sensitive bundle content"
                    )


if __name__ == "__main__":
    unittest.main()
