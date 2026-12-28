import os
import unittest
from unittest.mock import patch, Mock
from app.assistant.planner import prepare, decision
from app.assistant.reports import execute
from app.llm.providers import ask
from app.assistant.briefing import safe_payload, public_examples, validate_brief


def questions():
    for location in ["A1", "A2", "B1", "B3", "C2", "E1"]:
        for status in ["active", "open", "resolved", "investigating"]:
            for template, intent in [
                ("How many {s} incidents in {l}?", "count"),
                ("List {s} tickets at {l}", "lookup"),
                ("Show me the top 3 most severe {s} incidents at {l}", "rank"),
                ("Breakdown of {s} issues by severity in {l}", "group"),
            ]:
                yield (
                    template.format(s=status, l=location),
                    None,
                    intent,
                    {
                        "location": location,
                        "status": status if status == "active" else status.title(),
                    },
                )
    for i in range(1, 16):
        yield (
            f"curently top {i} most sevre incidnts?",
            None,
            "rank",
            {"status": "active"},
        )
        yield (
            f"Give me the {i} most urgent active tickets",
            None,
            "rank",
            {"status": "active"},
        )
        yield f"Show LIVE-{i:03}", None, "lookup", {"incident_id": f"LIVE-{i:03}"}
        yield (
            f"How can we reslove LIVE-{i:03} with similar cases, failed attempts and averge resolution time?",
            None,
            "recommend",
            {},
        )
    for dim in ["department", "block", "service", "category"]:
        for text in [
            "Which {} has the most recurring issues?",
            "Compare repeated reports by {}",
            "What {} has the most incidents and what are their root causes?",
        ]:
            yield text.format(dim), None, "recurrence", {"group": dim}
        for text in [
            "Which {} has the most tickets?",
            "Compare incidents by {}",
            "Show average resolution time by {}",
        ]:
            yield text.format(dim), None, "group", {"group": dim}
    for q in [
        "What failed last time?",
        "Has this happened before?",
        "How long did they take to resolve?",
        "Why did this happen?",
        "How can we prevent it?",
        "Can you explain the alternative?",
        "How do we solve this?",
        "What solutions worked?",
        "What approach failed?",
        "What was their average resolution time?",
    ]:
        yield q, "LIVE-005", "recommend", {}
    for q in [
        "Monthly incident trend",
        "Show monthly trends",
        "Count by month",
        "Compare reports over time",
    ]:
        yield q, None, "group", {"group": "month"}
    for q in [
        "Tell me about the second one",
        "How do we fix it?",
        "Show LIVE-003 and LIVE-004",
        "Show top 99 most severe incidents",
        "Count incidents in Z9",
        "Which incidents yesterday?",
        "drop table incidents",
        "Show incidents from 2026-12-05 to 2026-02-03",
    ]:
        yield q, None, "CLARIFY", {}


class PlannerTests(unittest.TestCase):
    def test_matrix(self):
        self.assertGreaterEqual(len({r[0] for r in questions()}), 200)
        for q, active, intent, filters in questions():
            with self.subTest(q=q):
                p, _ = prepare(q, active)
                self.assertEqual(p.route if intent == "CLARIFY" else p.intent, intent)
                self.assertEqual({k: p.filters.get(k) for k in filters}, filters)
                if "averge" in q:
                    self.assertIn("average", p.operations)
                    self.assertNotIn("failed", p.filters)

    def test_router_contract(self):
        for x in [
            {"action": "drop"},
            {"action": "group", "dimension": "name"},
            {"action": "rank", "sql": "DROP TABLE incidents"},
            {"action": "rank", "timing": "true"},
        ]:
            self.assertIsNone(decision(x))
        from app.assistant.semantic import compile_plan, Instruction, context

        payload, ids = context(
            "Currently top 10 most severe incidents? john@example.com", None, []
        )
        self.assertNotIn("john", str(payload))
        p, _ = compile_plan(
            Instruction(action="rank", mode="direct", filters={"status": "active"}),
            None,
            ids,
            [],
        )
        self.assertEqual((p.intent, p.limit), ("rank", 10))

    def test_distinct_metrics(self):
        for q, op in [
            ("Which block has the most recurring issues?", "repeat"),
            (
                "Which block has the most incidents and why? What are the causes?",
                "volume",
            ),
            (
                "Which department has the highest average resolution time?",
                "by_duration",
            ),
        ]:
            self.assertIn(op, prepare(q)[0].operations)
        self.assertEqual(prepare("List incidents by severity")[0].intent, "rank")
        self.assertEqual(
            prepare("Which solution worked best?", "LIVE-001")[0].focus, "outcomes"
        )

    def test_context(self):
        last = {"selection": ["LIVE-002", "LIVE-005"]}
        p, _ = prepare("Tell me about the 2nd ticket", history=[last])
        self.assertEqual(p.active, "LIVE-005")
        self.assertEqual(
            prepare("Show the third one", history=[last])[0].route, "CLARIFY"
        )
        matches = ["HIST-0097", "HIST-0006"]
        p, _ = prepare(
            "How long did they take to resolve?", "LIVE-005", [{"matches": matches}]
        )
        self.assertEqual(p.matched, matches)
        self.assertIn("average", p.operations)
        p, _ = prepare("How can we solve LIVE-001?", "LIVE-005", [{"matches": matches}])
        self.assertEqual((p.active, p.matched), ("LIVE-001", []))

    def test_approved_evidence(self):
        t, r, s = public_examples()
        c = {**t["HIST-0365"], **r["HIST-0365"]}
        for current in [
            dict(t["LIVE-001"], is_synthetic=False),
            dict(t["LIVE-001"], symptoms=["private"]),
        ]:
            self.assertIsNone(safe_payload(current, c, None, None, "prevention"))
        payload = safe_payload(t["LIVE-001"], c, None, s["SOP-CU01"], "prevention")
        reply = dict(
            uncertain=False,
            assessment="The directory may be missing new students.",
            check="Compare the enrolment roster against the portal directory.",
            action="If missing, have identity support reconcile the directory batch.",
            verify="Check exam registration with a test student.",
            alternative="",
            prevention="Run a sign-in rehearsal before registration.",
        )
        self.assertEqual(validate_brief(reply, payload), reply)
        for change in [
            dict(verify=""),
            dict(assessment="See HIST-9999 for a guaranteed fix."),
            dict(action="If missing, delete the directory."),
            dict(prevention="Run a rehearsal every 15 minutes."),
        ]:
            self.assertIsNone(validate_brief({**reply, **change}, payload))

    @patch.dict(
        os.environ,
        ENABLE_FREE_LLM="true",
        LLM_FAILOVER_ENABLED="true",
        GROQ_API_KEY="test",
        GEMINI_API_KEY="test",
    )
    @patch("app.llm.providers.post")
    def test_router_failover(self, post):
        def response(content):
            x = Mock(status_code=200)
            x.json.return_value = {
                "choices": [{"finish_reason": "stop", "message": {"content": content}}]
            }
            return x

        post.side_effect = [
            response('{"action":"run_sql"}'),
            response('{"action":"lookup"}'),
        ]
        self.assertEqual(
            ask(Mock(), "plan", {}, routing=True, validate=decision)[1], "GEMINI"
        )
        post.reset_mock()
        post.side_effect = [response("I cannot assist")]
        self.assertEqual(
            ask(Mock(), "plan", {}, routing=True, validate=decision), (None, None)
        )
        self.assertEqual(post.call_count, 1)

    def test_empty_sql(self):
        db = Mock()
        db.execute.return_value.fetchall.return_value = []
        for q in [
            "How many incidents?",
            "Average resolution time?",
            "List open tickets",
        ]:
            p, m = prepare(q)
            text, refs, provider = execute(db, p, m)
            self.assertNotIn("None", text)
            self.assertFalse(refs)
