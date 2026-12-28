"""Guard against scope expansion, stale citations and unsupported diagnoses."""

import os
import unittest
from decimal import Decimal
from unittest.mock import patch, Mock

from psycopg.rows import dict_row

from app.assistant.assistant_service import run_turn
from app.assistant.conversation import remember
from app.db.database_health import audit
from app.assistant.grounding import audit_sample
from app.assistant.planner import prepare
from app.llm.providers import model_budget
from app.assistant.query_plan import Plan
from app.assistant.reports import execute
from app.retrieval.retrieval import relevant, symptom_text
from app.assistant.semantic import Instruction, ScopeReview, compile_plan
from app.db.config import psycopg, check
from evaluation.verify_followups import investigation, ids


class Boundaries(unittest.TestCase):
    def test_no_single_weak_signal(self):
        for score, logit in [
            (0.39, 2),
            (0.45, -7),
            (0.50, None),
            (0.60, -9),
            (None, 9),
        ]:
            self.assertFalse(relevant(dict(score=score, relevance=logit)))
        self.assertTrue(relevant(dict(score=0.45, relevance=3)))
        self.assertTrue(relevant(dict(score=0.70)))

    def test_search_framing(self):
        signal = "I cannot register for exams"
        self.assertEqual(
            symptom_text("Show similar historical incidents about " + signal), signal
        )
        self.assertEqual(symptom_text(signal), signal)

    def test_aggregate_cannot_reset_investigation_implicitly(self):
        query = Instruction(action="outcome", mode="direct", outcomes=["confirmed"])
        with self.assertRaises(ScopeReview):
            compile_plan(query, "LIVE-019", [], [investigation])
        query.independent_scope = True
        self.assertEqual(
            compile_plan(query, "LIVE-019", [], [investigation])[0].focus,
            "history_outcome",
        )

    def test_conflicting_time_filters_rejected(self):
        q = Instruction(
            action="count",
            mode="direct",
            filters=dict(period="last", start="2026-10-01"),
        )
        with self.assertRaises(ValueError):
            compile_plan(q, None, [], [])

    def test_evidence_scope_cannot_be_discarded(self):
        q = Instruction(action="count", target="matches", mode="direct")
        with self.assertRaises(ValueError):
            compile_plan(q, None, [], [dict(matches=ids)])

    def test_diagnosis_after_cause_group_still_uses_original_evidence(self):
        history = [
            dict(state=investigation["state"], cause_group=["HIST-3847", "HIST-4232"])
        ]
        q = Instruction(
            action="evidence", mode="direct", parts=["failures"], target="matches"
        )
        p, m = compile_plan(q, "LIVE-019", [], history)
        m["matches"] = p.matched
        remember(p, m)
        self.assertEqual(m["state"]["evidence"], history[0]["cause_group"])
        q = Instruction(action="support", mode="direct", target="active")
        original, _ = compile_plan(q, "LIVE-019", [], [m, *history])
        self.assertEqual(original.matched, ids)

    def test_menu_alias_must_match_an_offered_branch(self):
        from app.assistant.intent_contract import validated_instruction

        options = {"U1": "All later appointments missing"}
        choice = dict(action="diagnose", mode="direct", selected_branch="U1")
        self.assertEqual(validated_instruction(choice, options).branch, "U1")
        for bad in [
            dict(choice, branch="U2"),
            dict(choice, selected_branch="F1"),
            dict(choice, action="clarify"),
            dict(choice, sql="bad"),
        ]:
            with self.assertRaises(ValueError):
                validated_instruction(bad, options)
        with self.assertRaises(ValueError):
            validated_instruction(choice, {})

    def test_observation_does_not_support_scanner_diagnosis(self):
        from data.casebook.support import supports_candidate
        from evaluation.verify_followups import observation

        self.assertTrue(supports_candidate(observation, "U1"))
        self.assertFalse(supports_candidate(observation, "U4"))
        self.assertTrue(
            supports_candidate(
                "Passes work on the second reader, but this scanner fails for several people.",
                "U4",
            )
        )

    def test_expired_turn_budget_does_not_enable_local_planner(self):
        with (
            patch.dict(os.environ, ENABLE_FREE_LLM="true", GROQ_API_KEY="mock"),
            model_budget(0),
            patch("app.llm.providers.post") as post,
            patch("app.assistant.planner.prepare_local") as local,
        ):
            p, m = prepare("list tickets", db=Mock())
            self.assertEqual(p.route, "CLARIFY")
            self.assertEqual(m["planning_mode"], "unvalidated")
            post.assert_not_called()
            local.assert_not_called()

    def test_invalid_citations_removed_from_followups(self):
        db = Mock()
        key = "HIST-3410"
        db.execute.return_value.fetchall.return_value = [
            dict(incident_id=key, event="e", root_cause="cause", minutes=Decimal(30))
        ]
        for text in [
            "See SOP-FAKE",
            "See INC-123",
            "Average resolution time across 8 verified cases · 30 minutes.",
        ]:
            meta = dict(steps=[], matches=[key], selection=[key], table=dict(rows=[]))
            plan = Plan(matched=[key])
            _, refs, provider = audit_sample(db, plan, meta, (text, [key], "GROQ"))
            self.assertFalse(refs)
            self.assertFalse(plan.matched)
            self.assertIsNone(provider)
            self.assertFalse({"selection", "matches", "table"}.intersection(meta))

    def test_missing_ticket_does_not_invent_details(self):
        db = Mock()
        db.execute.return_value.fetchone.return_value = None
        with patch.dict(os.environ, ENABLE_FREE_LLM="false"):
            plan, meta, text, sources, _ = run_turn(db, "Where is LIVE-999?", None, [])
        self.assertEqual(plan.route, "CLARIFY")
        self.assertIsNone(plan.active)
        self.assertFalse(sources)
        self.assertIn("access", text)


@unittest.skipUnless(
    os.environ.get("CAMPUS_TEST_DB"), "requires the current CU-5.0 database"
)
class DatabaseGrounding(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = psycopg.connect(**check(), row_factory=dict_row)
        cls.addClassCleanup(cls.db.close)
        cls.db.execute("set transaction read only")
        cls.db.execute("set local role ii_api")

    def issue(self, **spec):
        p, m = compile_plan(
            Instruction(mode="direct", target="ticket", **spec), None, ["LIVE-019"], []
        )
        return p, m, execute(self.db, p, m)

    def test_database_checks(self):
        result = audit(self.db)
        self.assertTrue(result["passed"])
        self.assertEqual(result["verified"], 2130)
        self.assertEqual(result["events"], 2070)

    def test_recorded_facts_never_filled_from_similarity(self):
        for ticket in ["HIST-3419", "LIVE-019", "HIST-5750"]:
            p, m = compile_plan(
                Instruction(
                    action="outcome",
                    mode="direct",
                    display="record",
                    target="ticket",
                    parts=["causes", "duration", "fixes", "failures"],
                ),
                None,
                [ticket],
                [],
            )
            text, refs, _ = execute(self.db, p, m)
            self.assertEqual(refs, [ticket])
            if ticket == "HIST-5750":
                self.assertIn("Recorded resolution time", text)
                self.assertIn("Verified action", text)
                self.assertIn("Failed attempts", text)
            else:
                self.assertIn("No verified fix", text)
                self.assertNotIn("Recorded resolution time", text)

    def test_historical_scope_applied_even_without_timing(self):
        p, _, (_, refs, _) = self.issue(
            action="investigate", parts=["causes"], filters=dict(start="2100-01-01")
        )
        self.assertFalse(refs)
        self.assertFalse(p.matched)

    def test_stale_procedure_blocks_answer(self):
        p, m, result = self.issue(action="investigate", style="full")
        self.assertIn("SOP-CU19", result[1])
        self.assertTrue(p._versions)
        p._versions["SOP-CU19"] = "outdated"
        _, refs, _ = audit_sample(self.db, p, m, result)
        self.assertFalse(refs)
        self.assertTrue(m["verification_failed"])

    def test_outcome_followup_within_prior_selection(self):
        subset = [
            r["incident_id"]
            for r in self.db.execute(
                "select incident_id from ii_history_context where disposition='vendor_pending' order by 1 limit 3"
            )
        ]
        p, m = compile_plan(
            Instruction(
                action="outcome",
                mode="direct",
                target="population",
                display="list",
                outcomes=["vendor_pending"],
            ),
            None,
            [],
            [dict(state=dict(population=True, rows=subset))],
        )
        text, refs, _ = execute(self.db, p, m)
        self.assertIn("3 historical reports", text)
        self.assertEqual(set(refs), set(subset))

    def test_lookup_limit(self):
        p, m = compile_plan(
            Instruction(action="lookup", mode="direct", limit=23), None, [], []
        )
        _, refs, _ = execute(self.db, p, m)
        self.assertEqual(len(refs), 23)
