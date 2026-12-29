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


ADDITIONAL_PROBES = [
    ("lecture me present tha lekin attendance absent dikha rhi", "Lecture attendance"),
    ("transcript request ka record nahi mil rha", "Transcript requests"),
    ("exam registration submit krne par save nhi ho rha", "Exam portal"),
    ("seminar ke slides projector screen pe dikh nahi rhe", "Auditorium projection"),
    ("hostel allotment confirm hai par bed number nahi mila", "Hostel allocation"),
    ("CUIMS portal pe announcement nahi dikh rhi", "CUIMS notices"),
    ("exam ke marks change hue par result update nahi hua", "Exam results"),
    ("lab ka 3d print abhi tak start nahi hua", "3D printing lab"),
    ("support desk me request ka queue number nahi mila", "Student help desk"),
    ("fee waiver approved hai par invoice abhi bhi full hai", "Fee concessions"),
]


class LanguageTests(unittest.TestCase):
    def test_mixed_language_requires_a_specific_observed_failure(self):
        for query, _ in ADDITIONAL_PROBES:
            with self.subTest(query=query):
                self.assertIsNotNone(translated_symptom(query))
        for query in (
            "exam form hai",
            "CUIMS notice ab dikh raha hai",
            "3d print start ho gaya",
            "exam form submit ho gaya",
            "hostel room number mil gaya",
            "projector ke paas laptop nahi hai",
            "hostel ki light nahi chal rahi",
            "exam nahi hai form submit karna hai",
        ):
            with self.subTest(query=query):
                self.assertIsNone(translated_symptom(query))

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

    def test_domain_typos_and_aliases_preserve_ids_and_negation(self):
        from app.retrieval.language import repair_spelling

        self.assertEqual(
            repair_spelling("hostle wifii keeps droping near B1"),
            "hostel wifi keeps dropping near B1",
        )
        self.assertEqual(
            repair_spelling("lab ethrnet not conneted INC-ABC12345"),
            "lab ethernet not connected INC-ABC12345",
        )
        self.assertEqual(
            repair_spelling("hostle wifii INC-RETURND"), "hostel wifi INC-RETURND"
        )

    def test_spelling_repair_requires_multiple_signals(self):
        from app.retrieval.language import repair_spelling

        self.assertEqual(repair_spelling("libary B1 LIVE-002"), "libary B1 LIVE-002")
        self.assertEqual(
            repair_spelling("libary retrned B1 LIVE-002"),
            "library returned B1 LIVE-002",
        )

    def test_only_one_service_can_constrain_retrieval(self):
        from app.retrieval.language import explicit_service

        self.assertEqual(explicit_service("fee waiver receipt"), "Fee concessions")
        self.assertIsNone(
            explicit_service("exchange application and exam registration")
        )
        self.assertIsNone(explicit_service("the website is down"))

    def test_rejection_distinguishes_weak_vectors_from_cross_encoder_disagreement(self):
        from app.retrieval.retrieval import filter_relevant

        for score, logit, stage in (
            (0.18, None, "similarity"),
            (0.75, -9.5, "pair_support"),
        ):
            plan = Plan()
            self.assertFalse(
                filter_relevant(
                    plan, [dict(score=score, relevance=logit)], "portal unavailable"
                )
            )
            self.assertEqual(plan.rejection_stage, stage)

    def test_vague_status_is_not_a_request_for_the_whole_inbox(self):
        self.assertEqual(prepare("Help with my status")[0].route, "CLARIFY")
        self.assertEqual(prepare("Show all incidents")[0].route, "SQL")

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
            for query, service in PROBES + ADDITIONAL_PROBES:
                with self.subTest(query=query):
                    plan, meta = prepare(query, db=db)
                    answer, refs, _ = execute(db, plan, meta)
                    self.assertTrue(answer.startswith(service), answer)
                    self.assertTrue(any(ref.startswith("HIST-") for ref in refs))
                    if service == "Admit cards":
                        self.assertNotIn("room allocation was omitted", answer)
