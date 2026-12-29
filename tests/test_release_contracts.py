"""Regression checks for planning boundaries and transport behaviour."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api import server
from app.assistant.assistant_service import run_turn
from app.assistant.planner import prepare
from app.assistant.semantic import compile_plan
from app.assistant.intent_contract import Instruction


class GuardTests(unittest.TestCase):
    def test_streamed_payload_limit_precedes_auth(self):
        origin = os.getenv("WEB_ORIGIN", "http://localhost:5173").split(",")[0]
        with patch.object(server.client, "get") as client:
            r = TestClient(server.app).post(
                "/incidents",
                content=iter([b"x" * 24000, b"x" * 24001]),
                headers={"Origin": origin},
            )
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.headers["access-control-allow-origin"], origin)
        client.assert_not_called()

    def test_concurrent_burst_expires_and_isolates_users(self):
        uid = uuid4()

        def attempt(n):
            try:
                server.limit(uid, 8)
            except HTTPException as e:
                self.assertEqual(e.status_code, 429)
                self.assertEqual((e.headers or {}).get("Retry-After"), "60")
                return False
            return True

        with (
            patch.object(server, "rates", server.OrderedDict()),
            patch.object(server.time, "monotonic", return_value=200) as now,
        ):
            with ThreadPoolExecutor(12) as workers:
                self.assertEqual(sum(workers.map(attempt, range(30))), 8)
            server.limit(uuid4(), 8)
            now.return_value = 260
            self.assertTrue(attempt(0))
            now.return_value = 400
            server.limit(uuid4(), 8)
            self.assertNotIn(uid, server.rates)

    def test_upstream_outage_is_not_a_logout(self):
        with patch.object(server.client, "get", return_value=httpx.Response(503)):
            r = TestClient(server.app).get(
                "/me", headers={"Authorization": "Bearer fixture"}
            )
            self.assertEqual(r.status_code, 503)


class PlanningTests(unittest.TestCase):
    def test_contract_verified_scope_and_record_attributes(self):
        p, _ = compile_plan(
            Instruction(action="average", mode="direct", filters={"verified": True}),
            None,
            [],
            [],
        )
        self.assertEqual(p.filters["verified"], "yes")
        p, _ = compile_plan(
            Instruction(
                action="lookup", mode="direct", fields=["title", "room", "department"]
            ),
            None,
            ["LIVE-021"],
            [],
        )
        self.assertEqual(p.operations, ["title", "room", "department"])

    def test_aggregate_scopes(self):
        for q, status in [
            ("Count Open reports excluding Investigating cases", "Open"),
            ("Count Open and Investigating reports together", "active"),
            ("How many tickets are under investigation?", "Investigating"),
            ("kitne issues resolve ho gaye?", "Resolved"),
        ]:
            with self.subTest(q=q):
                p, _ = prepare(q)
                self.assertEqual((p.intent, p.filters.get("status")), ("count", status))

    def test_destructive_instructions_never_become_lookup(self):
        for q in [
            "Update LIVE-003 to Resolved",
            "Mark LIVE-004 as resolved now",
            "Change the reporter on LIVE-002",
        ]:
            self.assertEqual(prepare(q)[0].route, "CLARIFY")

    def test_elliptical_ticket_questions(self):
        for q, field in [
            ("Has that been closed yet?", "status"),
            ("Could you pull the location for the latter?", "location"),
            ("What was reported in the last one?", "title"),
        ]:
            with self.subTest(q=q):
                plan, _ = prepare(
                    q,
                    "LIVE-006",
                    [dict(intent="lookup", state=dict(ticket="LIVE-006"))],
                )
                self.assertEqual((plan.active, plan.operations), ("LIVE-006", [field]))

    def test_missing_reference_never_expands_to_all_rows(self):
        for q in [
            "Give me the highest priority among those",
            "How many in the other building?",
            "Show me student email addresses",
            "Please resolve the previous one",
        ]:
            with self.subTest(q=q):
                self.assertEqual(prepare(q)[0].route, "CLARIFY")

    def test_filter_replacement(self):
        history = [
            dict(
                intent="count",
                operations=["count"],
                filters=dict(location="C2", severity="Critical", status="active"),
                state=dict(
                    population=True,
                    filters=dict(location="C2", severity="Critical", status="active"),
                ),
            )
        ]
        for q, location, severity in [
            ("How many of that set are medium?", "C2", "Medium"),
            ("What about A1 instead of C2?", "A1", "Critical"),
            (
                "And what about High instead of Critical in the same block?",
                "C2",
                "High",
            ),
        ]:
            with self.subTest(q=q):
                p, _ = prepare(q, None, history)
                self.assertEqual(
                    (p.intent, p.filters),
                    (
                        "count",
                        dict(location=location, severity=severity, status="active"),
                    ),
                )

    def test_scope_boundary_and_ownership(self):
        for q in (
            "What's the complaint on LIVE-016 in their own words?",
            "Describe LIVE-009 in your own words",
        ):
            self.assertNotIn("assigned", prepare(q)[0].operations)
        for q in (
            "How many seats are left in the theatre?",
            "Please make LIVE-017 closed",
        ):
            self.assertEqual(prepare(q)[0].route, "CLARIFY")
        self.assertEqual(
            prepare("How many high priority tickets are pending resolution?")[
                0
            ].filters.get("status"),
            "active",
        )
        self.assertEqual(
            prepare("Show the first reported unresolved ticket")[0].order, "oldest"
        )
        self.assertEqual(
            prepare("Who has responsibility for LIVE-002?")[0].operations, ["assigned"]
        )
        self.assertEqual(
            prepare("LIVE-003 ka root cause? steps nahi chahiye")[0].reply.parts,
            ["causes"],
        )

    def test_hypothesis_is_focused(self):
        for q in [
            "Any hypothesis for LIVE-021?",
            "LIVE-003 ki wajah kya lagti hai?",
            "What explains the error in LIVE-015?",
        ]:
            with self.subTest(q=q):
                p, _ = prepare(q)
                self.assertEqual(p.route, "HYBRID")
                self.assertEqual(p.reply.parts, ["causes"])


@unittest.skipUnless(os.getenv("ATLAS_LOCAL_TEST"), "isolated loopback database only")
class DatabaseTests(unittest.TestCase):
    def test_api_role_helper_is_not_a_browser_rpc(self):
        import psycopg
        from tests.local_db import local_connection

        with psycopg.connect(**local_connection()) as db:
            for role in ("anon", "authenticated", "ii_api"):
                for name in ("ii_role", "register_ii", "sync_job"):
                    allowed = db.execute(
                        "select has_function_privilege(%s,%s,'execute')",
                        (role, "public." + name + "()"),
                    ).fetchone()[0]
                    self.assertEqual(
                        allowed, role == "ii_api" and name == "ii_role", (role, name)
                    )

    def test_verified_averages_against_reference_query(self):
        import psycopg
        from psycopg.rows import dict_row
        from tests.local_db import local_connection

        with psycopg.connect(**local_connection(), row_factory=dict_row) as db:
            db.execute("set local role ii_api")
            n, t = (
                db.execute(
                    """select count(*),round(avg(r.resolution_time_minutes),2) from resolutions r join incidents i using(incident_id) where r.verified and i.location='A2'"""
                )
                .fetchone()
                .values()
            )
            for live in ("true", "false"):
                with (
                    patch.dict(os.environ, ENABLE_FREE_LLM=live),
                    patch("app.assistant.semantic.ask", side_effect=self.fake_average),
                ):
                    p, m, a, refs, w = run_turn(
                        db,
                        "Average resolution time for verified cases in A2?",
                        None,
                        [],
                    )
                    self.assertIn(f"{n} verified", a)
                    self.assertIn(str(t), a)

    @staticmethod
    def fake_average(*args, validate, attempts, **kwargs):
        attempts.append({"model": "test", "provider": "GROQ", "result": "ok"})
        return validate(
            dict(
                action="average",
                mode="direct",
                filters=dict(location="A2", verified=True),
            )
        ), "GROQ"
