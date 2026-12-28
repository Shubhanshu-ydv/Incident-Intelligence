import os
import unittest
from unittest.mock import Mock, patch

from app.assistant.planner import prepare
from app.assistant.query_plan import Plan
from app.retrieval.language import translated_symptom
from app.retrieval.retrieval import compatible_observations

PROBES = [
    (
        "bank se fees kat gyi par portal pe abhi bhi due dikha rha hai",
        "Fee reconciliation",
    ),
    (
        "kal library me book wapas kar di thi fir bhi mere naam pe chadh rhi hai",
        "Library circulation",
    ),
    (
        "admit card ka preview sahi hai lekin download karu toh pdf khali aa rhi h",
        "Admit cards",
    ),
]


class LanguageTests(unittest.TestCase):
    def test_plain_or_ambiguous_text_does_not_invent_a_symptom(self):
        for q in (
            "library me kya hai",
            "The fee is pending",
            "fees nahi kati",
            "book wapas nahi kiya account me hai",
            "LIVE-019 kidhar hai?",
        ):
            self.assertIsNone(translated_symptom(q))
        for q, _ in PROBES:
            with self.subTest(q=q):
                self.assertIsNotNone(translated_symptom(q))
                self.assertEqual(prepare(q)[0].route, "VECTOR")

    def test_good_preview_conflicts_with_preexisting_preview_problem(self):
        bad = {"symptoms": ["One paper has no assigned venue on preview"]}
        self.assertFalse(
            compatible_observations("preview works but saved PDF blank", bad)
        )
        self.assertTrue(compatible_observations("download blank", bad))

    @patch.dict(os.environ, ENABLE_FREE_LLM="true")
    @patch("app.assistant.planner.prepare_local")
    @patch("app.assistant.semantic.prepare_online")
    def test_normalization_cannot_override_a_model_plan(self, online, offline):
        planned = Plan(route="CLARIFY")
        online.return_value = planned, {"planning_mode": "primary"}
        self.assertIs(prepare(PROBES[0][0], db=Mock())[0], planned)
        offline.assert_not_called()

    @unittest.skipUnless(os.getenv("CAMPUS_TEST_DB"), "requires synthetic database")
    @patch.dict(os.environ, ENABLE_FREE_LLM="false")
    def test_real_conversation_and_service_evidence(self):
        from app.db.config import check, psycopg
        from app.assistant.reports import execute
        from psycopg.rows import dict_row

        with psycopg.connect(**check(), row_factory=dict_row) as db:
            db.execute("set transaction read only")
            db.execute("set local role ii_api")
            for query, service in PROBES:
                with self.subTest(query=query):
                    plan, meta = prepare(query, db=db)
                    answer, refs, _ = execute(db, plan, meta)
                    self.assertTrue(answer.startswith(service), answer)
                    self.assertTrue(any(ref.startswith("HIST-") for ref in refs))
                    if service == "Admit cards":
                        self.assertNotIn("room allocation was omitted", answer)
