"""Prove the online/offline boundary using deterministic provider responses."""

import json
import os
import unittest
from unittest.mock import Mock, patch
import httpx
from app.llm import providers
from app.assistant.planner import prepare
from app.assistant.reports import execute
from app.assistant.semantic import context, Instruction, compile_plan
from tests.test_scope import fixtures, sample_db


def output(value):
    response = Mock(status_code=200, headers={})
    response.json.return_value = {
        "choices": [
            {"message": {"content": json.dumps(value)}, "finish_reason": "stop"}
        ]
    }
    return response


def down(status=429):
    return Mock(status_code=status, headers={})


class Boundary(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                os.environ,
                ENABLE_FREE_LLM="true",
                LLM_FAILOVER_ENABLED="true",
                GROQ_API_KEY="sample",
                GEMINI_API_KEY="sample",
                OPENROUTER_API_KEY="sample",
                II_OLLAMA_MODEL="",
            )
        )
        self.enterContext(patch.dict(providers.cool, {}, clear=True))
        self.enterContext(patch.dict(providers.limits, {}, clear=True))
        self.post = self.enterContext(patch("app.llm.providers.post"))
        self.local = self.enterContext(
            patch(
                "app.assistant.planner.prepare_local",
                side_effect=AssertionError("Unexpected local intent decision"),
            )
        )
        self.db = Mock()

    def test_shortcuts_cannot_override_provider(self):
        for q in [
            "Where is LIVE-007?",
            "what caused LIVE-008?",
            "why is hostel wifi down?",
            "How many cases are waiting for a vendor?",
            "List those",
            "hello",
            "top 10 severe cases",
        ]:
            self.post.return_value = output(
                dict(action="clarify", mode="direct", clarify="scope")
            )
            p, m = prepare(q, db=self.db)
            self.assertEqual((m["planner"], p.route), ("GROQ", "CLARIFY"))
        self.assertEqual(self.post.call_count, 7)

    def test_explicit_ticket_context_limits_provider_payload(self):
        self.post.return_value = output(
            dict(
                action="lookup",
                mode="direct",
                target="ticket",
                fields=["title", "department"],
            )
        )
        p, m = prepare("Who logged LIVE-015 and what was the complaint?", db=self.db)
        messages = self.post.call_args.kwargs["json"]["messages"]
        data = json.loads(messages[1]["content"])
        self.assertNotIn("diagnostic_options", data)
        self.assertNotIn("LIVE-015", str(messages))
        self.assertEqual(data["explicit_ticket_type"], "LIVE")
        self.assertLess(len(messages[0]["content"]), 3500)
        self.assertEqual(p.operations, ["title", "department"])

    def test_invalid_attribute_is_repaired_only_by_provider(self):
        self.post.side_effect = [
            output(dict(action="lookup", mode="direct", fields=["unrecognized"])),
            down(503),
            down(503),
            output(dict(action="lookup", mode="direct", fields=["severity"])),
        ]
        p, m = prepare("Check LIVE-015", db=self.db)
        self.assertEqual(m["planner"], "GROQ")
        self.assertEqual(p.operations, ["severity"])
        self.assertNotIn("unrecognized", str(self.post.call_args.kwargs["json"]))
        self.local.assert_not_called()

    def test_provider_can_select_only_supported_report_order(self):
        self.post.return_value = output(
            dict(
                action="lookup",
                mode="direct",
                order="oldest",
                limit=1,
                filters={"status": "active"},
            )
        )
        p, m = prepare("Earliest unresolved report?", db=self.db)
        self.assertEqual((p.route, p.intent, p.limit), ("SQL", "lookup", 1))
        self.assertEqual(p.order, "oldest")
        with self.assertRaises(ValueError):
            Instruction(action="lookup", mode="direct", order="reported_at desc")
        with self.assertRaises(ValueError):
            compile_plan(
                Instruction(action="rank", mode="direct", order="oldest"), None, [], []
            )

    def test_provider_owns_action_and_fields(self):
        self.post.return_value = output(
            dict(action="lookup", mode="direct", target="ticket", fields=["service"])
        )
        p, m = prepare("where is LIVE-007?", db=self.db)
        self.assertEqual(p.operations, ["service"])
        self.assertEqual(p.active, "LIVE-007")

    def test_no_reinterpretation_after_generation_outage(self):
        self.post.side_effect = [
            output(
                dict(
                    action="investigate",
                    mode="synthesis",
                    target="ticket",
                    parts=["causes"],
                )
            ),
            down(),
            down(),
            down(),
        ]
        db = sample_db()
        p, m = prepare("what caused LIVE-008?", db=db)
        with patch("app.assistant.rag.retrieve", return_value=fixtures()):
            text, refs, gen = execute(db, p, m)
        self.assertIsNone(gen)
        self.assertEqual(self.post.call_count, 4)
        self.assertEqual(m["planner"], "GROQ")
        self.assertIn("stale term", text)
        self.assertNotIn("Previously worked", text)

    def test_previous_cause_shows_matching_observation(self):
        rows, _, ticket = fixtures()
        ids = [r["incident_id"] for r in rows]
        self.post.return_value = output(
            dict(
                action="evidence",
                mode="direct",
                target="matches",
                parts=["causes"],
                style="plain",
            )
        )
        self.db.execute.return_value.fetchone.return_value = ticket
        p, m = prepare(
            "What evidence supports that?", "LIVE-008", [dict(matches=ids)], self.db
        )
        with patch("app.assistant.evidence.verified", return_value=rows):
            text, refs, _ = execute(self.db, p, m)
            self.assertIn("previous semester", text)
            self.assertEqual(refs, ids)
            self.db.execute.return_value.fetchone.return_value = dict(
                ticket, symptoms=["unrelated", "No receipt"]
            )
            text, _, _ = execute(self.db, p, m)
            self.assertNotIn("Matching observation", text)

    def test_direct_does_not_call_writer(self):
        self.post.return_value = output(
            dict(action="investigate", mode="direct", target="ticket", parts=["causes"])
        )
        db = sample_db()
        p, m = prepare("why LIVE-008?", db=db)
        with patch("app.assistant.rag.retrieve", return_value=fixtures()):
            execute(db, p, m)
        self.assertEqual(self.post.call_count, 1)

    def test_invalid_and_down(self):
        self.post.side_effect = [
            output({"action": "count", "mode": "direct", "sql": "select 1"}),
            down(503),
            down(429),
        ]
        p, m = prepare("how many?", db=self.db)
        self.assertEqual((p.route, m["planning_mode"]), ("CLARIFY", "unvalidated"))

    def test_provider_refusal(self):
        self.post.return_value = down(403)
        p, m = prepare("top 10", db=self.db)
        self.assertEqual(m["planning_mode"], "unvalidated")
        self.assertEqual(self.post.call_count, 1)

    def test_backup(self):
        self.post.side_effect = [
            down(),
            output(
                dict(
                    action="rank", mode="direct", limit=7, filters={"status": "active"}
                )
            ),
        ]
        p, m = prepare("priority queue", db=self.db)
        self.assertEqual(
            (p.limit, m["planning_mode"], m["planner"]), (7, "backup", "GEMINI")
        )

    def test_reserve_model_before_rules_and_independent_cooldowns(self):
        answer = output(dict(action="count", mode="direct"))
        self.post.side_effect = [down(429), down(503), down(429), answer]
        _, m = prepare("How many?", db=self.db)
        self.assertEqual((m["planner"], m["planning_mode"]), ("GROQ", "backup"))
        self.assertEqual(m["planning_attempts"][-1]["model"], providers.PRIMARY)
        self.assertEqual(self.post.call_args.kwargs["json"]["model"], providers.PRIMARY)
        providers.cool.clear()
        self.post.side_effect = [down(429), down(429), down(429), answer]
        self.assertIsNone(providers.ask(self.db, "write", [])[0])
        _, m = prepare("How many?", db=self.db)
        self.assertEqual(m["planning_mode"], "primary")
        self.assertEqual(self.post.call_args.kwargs["json"]["model"], providers.ROUTER)

    def test_all_down_and_recovery(self):
        self.local.side_effect = None
        self.local.return_value = ("fallback", {})
        self.post.side_effect = [
            down(429),
            httpx.ReadTimeout("timeout"),
            down(503),
            down(429),
            output(dict(action="count", mode="direct")),
        ]
        p, m = prepare("how many?", db=self.db)
        self.assertEqual(m["planning_mode"], "offline")
        p, m = prepare("How many incidents?", db=self.db)
        self.assertEqual(m["planner"], "GEMINI")
        self.local.assert_called_once()

    def test_disabled_no_provider(self):
        self.local.side_effect = None
        self.local.return_value = ("fallback", {})
        with patch.dict(os.environ, ENABLE_FREE_LLM="false"):
            self.assertEqual(
                prepare("hello", db=self.db)[1]["planning_mode"], "offline"
            )
        self.post.assert_not_called()

    def test_local_model_before_rules(self):
        with patch.dict(os.environ, II_OLLAMA_MODEL="qwen-test"):
            self.post.side_effect = [
                down(),
                down(),
                down(),
                down(),
                output(dict(action="count", mode="direct")),
            ]
            _, m = prepare("how many?", db=self.db)
            self.assertEqual(m["planner"], "OLLAMA")
            self.assertTrue(
                self.post.call_args.args[0].startswith("http://127.0.0.1:11434/")
            )

    def test_privacy_and_context(self):
        data, ids = context(
            "Why do historical incidents keep recurring for LIVE-008? person@example.invalid 9876543210",
            None,
            [
                {
                    "selection": ["INC-EF12345"],
                    "answer": "secret details",
                    "state": {"population": True, "rows": ["INC-EF12345"]},
                }
            ],
        )
        self.assertEqual(ids, ["LIVE-008"])
        self.assertIn("keep recurring", data["question"])
        for s in [
            "LIVE-008",
            "INC-EF12345",
            "person@example.invalid",
            "9876543210",
            "secret details",
        ]:
            self.assertNotIn(s, str(data))

    def test_implicit_ticket_binding_requires_matching_thread(self):
        d = Instruction(
            action="lookup", mode="direct", target="ticket", fields=["status"]
        )
        history = [{"state": {"ticket": "LIVE-005"}}]
        p, _ = compile_plan(d, "LIVE-005", [], history)
        self.assertEqual(p.active, "LIVE-005")
        for current in (None, "LIVE-006"):
            with self.assertRaises(ValueError):
                compile_plan(d, current, [], history)

    def test_misplaced_duration_is_only_accepted_for_average(self):
        self.post.return_value = output(
            dict(
                action="average",
                mode="direct",
                fields=["duration"],
                filters={"verified": True},
            )
        )
        p, m = prepare("Mean verified recovery time", db=self.db)
        self.assertEqual((p.intent, p.filters), ("average", {"verified": "yes"}))
        self.assertEqual(self.post.call_count, 1)
        self.post.return_value = output(
            dict(action="lookup", mode="direct", fields=["duration"])
        )
        self.assertEqual(prepare("Which issue?", db=self.db)[0].route, "CLARIFY")

    def test_missing_population_needs_a_fresh_provider_decision(self):
        self.post.side_effect = [
            output(
                dict(
                    action="lookup",
                    mode="direct",
                    target="population",
                    order="oldest",
                    limit=1,
                )
            ),
            down(503),
            down(503),
            output(dict(action="clarify", mode="direct", clarify="ticket")),
        ]
        p, m = prepare("First on that list?", db=self.db)
        self.assertEqual(p.route, "CLARIFY")
        self.assertEqual(m["planner"], "GROQ")
        self.assertIn(
            "no prior population",
            self.post.call_args.kwargs["json"]["messages"][0]["content"],
        )
        self.local.assert_not_called()

    def test_population_binding(self):
        memory = [
            {
                "state": {
                    "population": True,
                    "filters": {"status": "active"},
                    "rows": ["LIVE-008"],
                }
            }
        ]
        plan, _ = compile_plan(
            Instruction(
                action="lookup",
                mode="direct",
                target="population",
                filters={"location": "B3"},
            ),
            None,
            [],
            memory,
        )
        self.assertEqual(plan.population, ["LIVE-008"])
        self.assertEqual(plan.filters, {"location": "B3", "status": "active"})

    def test_unknown_filters_fail_closed(self):
        self.post.return_value = output(
            dict(
                action="count",
                mode="direct",
                filters={"location": "Nonexistent Campus"},
            )
        )
        p, m = prepare("count", db=self.db)
        self.assertEqual(p.route, "CLARIFY")
        self.assertEqual(self.post.call_count, 3)

    def test_incomplete_investigation_requires_model_repair(self):
        self.post.side_effect = [
            output(
                dict(action="investigate", mode="synthesis", query="Internet issue")
            ),
            down(503),
            down(503),
            output(
                dict(
                    action="clarify", mode="direct", filters={"service": "Hostel Wi-Fi"}
                )
            ),
        ]
        p, m = prepare("I cannot get online in my room", db=self.db)
        self.assertEqual(p.route, "CLARIFY")
        self.assertEqual(m["planner"], "GROQ")
        self.assertEqual(len(m["choices"]), 4)
        self.assertEqual(self.post.call_count, 4)

    def test_case_code_is_bound_server_side(self):
        self.post.return_value = output(
            dict(action="case_record", mode="direct", parts=["causes", "fixes"])
        )
        p, m = prepare("What caused CU3-006 and what worked?", db=self.db)
        self.assertEqual(m["case_ctx"]["example"], "CU3-006")
        self.assertEqual(m["case_ctx"]["topics"], ["cause", "fix"])
        self.assertNotIn("CU3-006", str(self.post.call_args.kwargs["json"]))
        self.assertEqual(p.focus, "casebook")

    def test_no_coercion_after_invalid_model_repair(self):
        self.post.return_value = output(dict(action="investigate", mode="synthesis"))
        p, m = prepare("How many are active?", db=self.db)
        self.assertEqual(m["planning_mode"], "unvalidated")
        self.assertEqual(p.route, "CLARIFY")

    def test_compound_tool_contract(self):
        self.post.return_value = output(
            dict(
                action="investigate",
                target="ticket",
                mode="synthesis",
                fields=["location"],
                parts=["causes", "fixes", "failures", "duration", "procedure"],
            )
        )
        p, m = prepare(
            "Where is LIVE-005? What caused it? What worked or failed and how long did it take?",
            db=self.db,
        )
        self.assertEqual(p.fields, ["location"])
        self.assertEqual(p.route, "HYBRID")
        self.assertIn("average", p.operations)
        self.assertIn("sop", p.operations)
        self.assertEqual(
            p.reply.parts, ["causes", "fixes", "failures", "duration", "procedure"]
        )

    def test_explicit_choices_are_validated_on_every_menu(self):
        from app.assistant.semantic import TRIAGE

        for service, t in TRIAGE.items():
            choices = [t[f"option_{i}"] for i in range(1, 5)]
            last = dict(
                proposed="clarify",
                choices=choices,
                filters=dict(affected_system=service),
            )
            for n, text in enumerate(choices, 1):
                code = t[f"case_{n}"]
                self.post.return_value = output(
                    dict(
                        action="diagnose",
                        branch=code,
                        mode="direct",
                        parts=["causes", "checks"],
                    )
                )
                for question in [text, f"option {n}"]:
                    plan, m = prepare(question, None, [last], self.db)
                    self.assertEqual(m["case_ctx"]["branch"], code)
                    self.assertEqual(plan.focus, "casebook")
                    self.assertIn(
                        '"selected_branch": "' + code + '"',
                        self.post.call_args.kwargs["json"]["messages"][1]["content"],
                    )

    def test_model_must_replan_an_unsupported_diagnostic_branch(self):
        from evaluation.verify_followups import menu, observation

        self.post.side_effect = [
            output(
                dict(action="diagnose", mode="direct", branch="U4", parts=["causes"])
            ),
            output(
                dict(
                    action="diagnose",
                    mode="direct",
                    selected_branch="U1",
                    parts=["causes"],
                )
            ),
        ]
        p, m = prepare(observation, None, [menu], self.db)
        self.assertEqual(m["planner"], "GEMINI")
        self.assertEqual(m["case_ctx"]["branch"], "U1")
        self.assertEqual(m["planning_attempts"][0]["result"], "invalid")
        self.assertEqual(p.semantic, observation)

    def test_repeat_question_rejected_and_replanned(self):
        from evaluation.verify_followups import menu, observation, service

        repeat = output(
            dict(action="clarify", mode="direct", filters=dict(service=service))
        )
        self.post.side_effect = [
            repeat,
            output(
                dict(action="diagnose", mode="direct", branch="U1", parts=["causes"])
            ),
        ]
        p, m = prepare(observation, None, [menu], self.db)
        self.assertEqual(m["planner"], "GEMINI")
        self.assertEqual(m["case_ctx"]["branch"], "U1")
        self.assertEqual(m["planning_attempts"][0]["result"], "invalid")

    def test_bad_choice_or_repeat_cannot_loop_or_enter_offline_rules(self):
        from evaluation.verify_followups import menu

        self.post.return_value = output(
            dict(action="diagnose", mode="direct", branch="U1")
        )
        p, m = prepare(menu["choices"][3], None, [menu], self.db)
        self.assertEqual(m["planning_mode"], "unvalidated")
        self.assertNotIn("What did the desk see", p.clarification)
        self.assertNotIn("case_ctx", m)

    def test_summary_recovery_and_topic_reset(self):
        from evaluation.verify_followups import menu, summary, investigation, ids

        for target in ["matches", "investigation"]:
            instr = Instruction(
                action="evidence", mode="direct", target=target, parts=["failures"]
            )
            p, m = compile_plan(instr, None, [], [menu, summary, investigation])
            self.assertEqual(p.matched, ids)
            self.assertEqual(p.active, "LIVE-019")
            with self.assertRaises(ValueError):
                compile_plan(
                    instr,
                    None,
                    [],
                    [dict(proposed="rank", state=dict(population=True)), investigation],
                )

    def test_cause_group_distinct_from_initial_sample(self):
        from evaluation.verify_followups import investigation, ids

        h = [dict(state=investigation["state"], cause_group=["HIST-3847", "HIST-4232"])]
        p, m = compile_plan(
            Instruction(
                action="evidence", mode="direct", target="matches", parts=["failures"]
            ),
            "LIVE-019",
            [],
            h,
        )
        self.assertEqual(p.matched, h[0]["cause_group"])
        p, m = compile_plan(
            Instruction(action="support", mode="direct", target="active"),
            "LIVE-019",
            [],
            h,
        )
        self.assertEqual(p.matched, ids)

    def test_published_clues_only(self):
        from app.assistant.briefing import public_examples

        ticket = public_examples()[0]["LIVE-019"]
        self.db.execute.return_value.fetchone.return_value = ticket
        data, _ = context("What failed?", "LIVE-019", [], self.db)
        self.assertIn("morning tokens", str(data))
        self.assertNotIn("LIVE-019", str(data))
        self.db.execute.return_value.fetchone.return_value = dict(
            ticket, symptoms=["private edit"]
        )
        data, _ = context("What failed?", "LIVE-019", [], self.db)
        self.assertNotIn("private edit", str(data))
        self.assertNotIn("current_ticket", data)
