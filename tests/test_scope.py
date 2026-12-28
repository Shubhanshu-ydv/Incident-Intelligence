"""Regression checks for relevance, evidence and conversation boundaries."""

import unittest
from unittest.mock import patch, Mock
from app.assistant.planner import prepare, decision
from app.assistant.findings import focused
from app.assistant.response_scope import Reply
from app.assistant.reports import execute

QUESTIONS = {
    "causes": [
        "What caused LIVE-008?",
        "Why did LIVE 008 happen?",
        "What triggered live008?",
        "tell me the main cause of the live 008?",
        "What was behind LIVE-008?",
        "What led to LIVE-008?",
        "Reason for LIVE-008, no fixes",
    ],
    "failures": [
        "What failed in LIVE-008?",
        "Which steps failed in LIVE-008?",
        "What didn't work for LIVE-008?",
        "What should we avoid for LIVE-008?",
    ],
    "duration": [
        "Only the average resolution time for cases similar to LIVE-008?",
        "How long did LIVE-008 take to resolve?",
        "How much time did it take to fix LIVE-008?",
    ],
    "fixes": [
        "Just the fix for LIVE-008 please.",
        "What worked for LIVE-008?",
        "How should we resolve LIVE-008 without going into causes?",
    ],
    "prevention": [
        "What can we do to prevent LIVE-008?",
        "How can we keep LIVE-008 from happening again?",
    ],
    "checks": [
        "What diagnostic steps should we try for LIVE-008?",
        "What should we check first for LIVE-008?",
    ],
    "comparison": ["Any other explanations for LIVE-008?"],
    "procedure": ["Who should I contact for LIVE-008?"],
}


def fixtures():
    from app.assistant.briefing import public_examples

    tickets, resolutions, procedures = public_examples()
    ids = ["HIST-0783", "HIST-0926", "HIST-0616", "HIST-0060", "HIST-0472"]
    return (
        [
            dict(
                tickets[k],
                **{a: b for a, b in resolutions[k].items() if a != "incident_id"},
                score=0.9,
            )
            for k in ids
        ],
        [dict(procedures["SOP-CU08"], score=0.9)],
        tickets["LIVE-008"],
    )


def sample_db():
    from decimal import Decimal

    db = Mock()
    db.execute.return_value.fetchall.return_value = [
        dict(r, event=r["incident_id"], minutes=Decimal("124.00"))
        for r in fixtures()[0]
    ]
    return db


class ResponseTests(unittest.TestCase):
    def test_offline_paraphrases(self):
        for key, questions in QUESTIONS.items():
            for q in questions:
                with self.subTest(q=q):
                    p, meta = prepare(q)
                    self.assertEqual(p.active, "LIVE-008")
                    self.assertEqual(p.intent, "recommend")
                    self.assertEqual(p.reply.parts, [key])
                    with (
                        patch("app.assistant.rag.retrieve", return_value=fixtures()),
                        patch("app.assistant.briefing.safe_payload") as synth,
                    ):
                        db = sample_db()
                        db.execute.return_value.fetchone.return_value = dict(
                            n=5, minutes="124.00"
                        )
                        text, refs, _ = execute(db, p, meta)
                        synth.assert_not_called()
                        self.assertEqual(len(text.split("\n\n")), 2)
                        self.assertLess(len(text.split()), 60)
                        self.assertNotIn("LIVE-008", refs)
                        self.assertNotIn("AI assessment", text)
                        if key != "duration":
                            self.assertNotIn("minutes", text)
                        if key != "fixes":
                            self.assertNotIn("Previously worked", text)
                        if key != "causes":
                            self.assertNotIn("stale term mapping", text)

    def test_conversation(self):
        active = None
        history = []
        with patch("app.assistant.rag.retrieve", side_effect=lambda *args: fixtures()):
            for q, phrase in [
                ("What caused LIVE-008?", "5 of 5"),
                ("Explain in simple words", "wrong semester"),
                ("Solution?", "term correction"),
                ("What should we avoid?", "4 of 5"),
                ("Why?", "still needs confirmation"),
            ]:
                p, m = prepare(q, active, history)
                text, refs, _ = execute(sample_db(), p, m)
                self.assertIn(phrase, text)
                self.assertEqual(p.active, "LIVE-008")
                self.assertEqual(len(m["matches"]), 5)
                if history:
                    self.assertEqual(history[0]["matches"], m["matches"])
                history.insert(0, m)
                active = p.active
        p, m = prepare("Full investigation", active, history)
        self.assertEqual(p.reply.style, "full")
        self.assertIn("average", p.operations)
        p, m = prepare("What triggered LIVE-005?", active, history)
        self.assertEqual(p.active, "LIVE-005")
        self.assertFalse(p.matched)
        self.assertEqual(prepare("Why?")[0].route, "CLARIFY")

    def test_exclusions_and_mixed_questions(self):
        p, _ = prepare("Where did LIVE-008 happen and why?")
        self.assertEqual(p.fields, ["location"])
        self.assertEqual(p.reply.parts, ["causes"])
        p, _ = prepare(
            "Give me the cause and prevention for LIVE-008, skip fixes and timing"
        )
        self.assertEqual(p.reply.parts, ["causes", "prevention"])
        self.assertCountEqual(p.reply.excluded, ["fixes", "duration"])
        p, _ = prepare(
            "Full investigation for LIVE-008 without failed attempts or prevention"
        )
        self.assertNotIn("failures", p.reply.parts)
        self.assertNotIn("prevention", p.reply.parts)
        self.assertNotEqual(p.reply.style, "full")
        p, _ = prepare(
            "Find past cases where fees were deducted without a ledger entry and identify possible causes."
        )
        self.assertEqual(p.reply.parts, ["causes"])
        self.assertNotIn("failed", p.filters)

    def test_ties_and_missing_evidence(self):
        cases, _, current = fixtures()
        cases[1]["root_cause"] = "Another explanation"
        text, _, _ = focused(cases[:2], Reply(parts=["causes"]), current)
        self.assertIn("tied", text)
        cases[0]["failed_attempts"] = []
        text, _, _ = focused(cases[:1], Reply(parts=["failures"]), current)
        self.assertIn("No failed attempts were documented", text)

    def test_topic_changes(self):
        p, _ = prepare("What is the campus average resolution time?", "LIVE-008")
        self.assertEqual((p.intent, p.active), ("average", None))
        p, _ = prepare("Just a full report", "LIVE-008")
        self.assertEqual(p.reply.style, "full")
        p, _ = prepare("What was the root cause of HIST-0783?")
        self.assertEqual((p.route, p.matched), ("SQL", ["HIST-0783"]))
        p, _ = prepare("What is the location of LIVE-008?")
        self.assertEqual(p.operations, ["location"])
        p, _ = prepare("What caused LIVE-008 and LIVE-005?")
        self.assertEqual(p.route, "CLARIFY")

    def test_model_can_supply_implicit_scope(self):
        self.assertIsNone(decision(dict(action="investigate", parts=["database"])))
        from app.assistant.semantic import Instruction, compile_plan, context

        payload, ids = context(
            "How should I assess LIVE-008? student@example.com", None, []
        )
        p, _ = compile_plan(
            Instruction(
                action="investigate",
                target="ticket",
                mode="synthesis",
                parts=["checks"],
            ),
            None,
            ids,
            [],
        )
        self.assertEqual(p.reply.parts, ["checks"])
        self.assertNotIn("student@example.com", str(payload))
        self.assertNotIn("LIVE-008", str(payload))
