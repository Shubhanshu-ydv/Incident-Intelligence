"""Exercise HTTP transactions, RLS and the assistant on the isolated test database."""

from contextlib import contextmanager, closing
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.api import server
from tests.local_db import local_connection

ORIGIN = os.getenv("WEB_ORIGIN", "http://localhost:5173").split(",")[0]


class ErrorResponses(unittest.TestCase):
    def test_payload_too_large_is_visible_to_allowed_origin_only(self):
        http = TestClient(server.app)
        for origin in (ORIGIN, "https://untrusted.invalid"):
            response = http.post(
                "/incidents", content=b" " * 48001, headers={"Origin": origin}
            )
            self.assertEqual(response.status_code, 413)
            self.assertEqual(
                response.headers.get("access-control-allow-origin"),
                ORIGIN if origin == ORIGIN else None,
            )

    def test_unavailable_auth_is_readable_without_leaking_internal_errors(self):
        with patch.object(
            server.client, "get", side_effect=httpx.ConnectError("internal host")
        ):
            response = TestClient(server.app).get(
                "/me", headers={"Origin": ORIGIN, "Authorization": "Bearer test"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers.get("access-control-allow-origin"), ORIGIN)
        self.assertNotIn("internal host", response.text)


@unittest.skipUnless(os.getenv("ATLAS_LOCAL_TEST"), "isolated loopback database only")
class TicketFlow(unittest.TestCase):
    def setUp(self):
        self.users = [uuid4(), uuid4()]
        self.user = self.users[0]
        with psycopg.connect(**local_connection(), row_factory=dict_row) as db:
            for uid in self.users:
                db.execute(
                    "insert into auth.users (id,email) values (%s,%s)",
                    (uid, f"{uid}@example.invalid"),
                )
            self.report = db.execute("""select title,description,severity,category,location,affected_system,department,room
                from incidents where incident_id='LIVE-008'""").fetchone()
        self.addCleanup(self.cleanup_rows)
        self.enterContext(
            patch.object(
                server.client,
                "get",
                side_effect=lambda *a, **kw: httpx.Response(
                    200, json={"id": str(self.user)}
                ),
            )
        )
        self.enterContext(patch.object(server.pool, "connection", self.connection))
        self.enterContext(
            patch.dict(
                os.environ, ENABLE_FREE_LLM="false", II_SYNTHETIC_GUIDANCE="true"
            )
        )
        self.http = TestClient(
            server.app,
            headers={"Origin": ORIGIN, "Authorization": "Bearer test"},
            raise_server_exceptions=False,
        )

    @contextmanager
    def connection(self):
        # A driver can leave a connection open when its implicit commit raises.
        with (
            closing(psycopg.connect(**local_connection(), row_factory=dict_row)) as db,
            db.transaction(),
        ):
            if getattr(self, "deferred_failure", False):
                # This constraint is checked by PostgreSQL at COMMIT, after the
                # route has produced its row and written the timeline.
                db.execute(
                    "create temp table commit_check (n int unique deferrable initially deferred)"
                )
                db.execute("insert into commit_check values(1),(1)")
            yield db
            if getattr(self, "commit_fails", False):
                raise psycopg.OperationalError("lost connection during commit")

    def cleanup_rows(self):
        with psycopg.connect(**local_connection()) as db:
            for table, key in (
                ("sessions", "owner"),
                ("incidents", "reporter"),
                ("audit", "actor"),
                ("usage_log", "actor"),
                ("auth.users", "id"),
            ):
                db.execute(f"delete from {table} where {key}=any(%s)", (self.users,))

    def create(self):
        response = self.http.post("/incidents", json=self.report)
        self.assertEqual(response.status_code, 200, response.text)
        ticket = response.json()
        self.assertFalse(ticket["is_synthetic"])
        return ticket["incident_id"]

    def ask(self, question, **scope):
        response = self.http.post("/chat", json=dict(question=question, **scope))
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_chat_saturation_leaves_dashboard_available_and_recovers(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, Event

        ready, release = Barrier(4, timeout=10), Event()
        original = server.run_turn

        def delayed(*args):
            ready.wait()
            if not release.wait(15):
                raise TimeoutError("Delayed turn was not released")
            return original(*args)

        question = "What's the status of LIVE-006?"
        with (
            patch.object(server, "run_turn", side_effect=delayed),
            ThreadPoolExecutor(3) as workers,
        ):
            chats = [workers.submit(self.ask, question) for _ in range(3)]
            try:
                ready.wait()
                busy = self.http.post("/chat", json={"question": question})
                self.assertEqual(busy.status_code, 429)
                self.assertEqual(busy.headers["retry-after"], "3")
                self.assertEqual(self.http.get("/metrics").status_code, 200)
            finally:
                release.set()
            for chat in chats:
                self.assertIn("Open", chat.result()["answer"])
        self.assertIn("Open", self.ask(question)["answer"])

    def test_postgres_rejects_deferred_constraint_before_success(self):
        self.deferred_failure = True
        response = self.http.post("/incidents", json=self.report)
        self.assertEqual(response.status_code, 409, response.text)
        self.assertNotIn("incident_id", response.json())
        with psycopg.connect(**local_connection()) as db:
            for table, column in (
                ("incidents", "reporter"),
                ("timeline", "actor"),
                ("audit", "actor"),
            ):
                self.assertFalse(
                    db.execute(
                        f"select 1 from {table} where {column}=%s", (self.user,)
                    ).fetchone()
                )

    def test_failed_commit_never_acknowledges_a_ticket(self):
        self.commit_fails = True
        response = self.http.post("/incidents", json=self.report)
        with psycopg.connect(**local_connection()) as db:
            self.assertEqual(
                db.execute(
                    "select count(*) from incidents where reporter=%s", (self.user,)
                ).fetchone()[0],
                0,
            )
        self.assertEqual(response.status_code, 503, response.text)
        self.assertNotIn("incident_id", response.json())
        self.assertEqual(response.headers.get("access-control-allow-origin"), ORIGIN)

    def test_new_private_ticket_gets_labelled_guidance_and_followups(self):
        key = self.create()
        self.assertEqual(
            self.http.get("/incidents/" + key).json()["title"], self.report["title"]
        )
        result = self.ask(f"Give me a full investigation for {key}", active=key)
        self.assertEqual(result["route"], "HYBRID", result["answer"])
        history = [ref for ref in result["sources"] if ref.startswith("HIST-")]
        self.assertTrue(history, result["answer"])
        self.assertIn("SOP-CU08", result["sources"])
        self.assertIn("synthetic", result["answer"].lower())
        self.assertIn("unconfirmed", result["answer"].lower())
        self.assertIsNone(result["provider"])
        session = result["session_id"]
        follow = self.ask("What was their average resolution time?", session_id=session)
        self.assertIn("synthetic", follow["answer"].lower())
        self.assertIn("minutes", follow["answer"])
        self.assertEqual(set(follow["sources"]), set(result["presentation"]["matches"]))
        self.user = self.users[1]
        self.assertEqual(self.http.get("/incidents/" + key).status_code, 404)
        self.assertEqual(
            self.http.post(
                "/incidents/" + key + "/comments", json={"body": "Another student"}
            ).status_code,
            404,
        )
        self.assertEqual(self.http.get("/sessions/" + session).json(), [])
        self.assertFalse(self.ask(f"What caused {key}?")["sources"])

    def test_verified_private_evidence_is_never_mixed_with_examples_or_shared(self):
        from app.db.worker import drain

        previous = self.create()
        with psycopg.connect(**local_connection()) as db:
            db.execute(
                "update incidents set status='Resolved', resolved_at=now() where incident_id=%s",
                (previous,),
            )
            db.execute(
                """insert into resolutions(incident_id,root_cause,diagnostic_steps,resolution_steps,
                prevention_steps,resolution_time_minutes,outcome,verified,verification_basis)
                values (%s,'Duplicate term mapping','{Compare}','{Reconcile}','{Review}',1,'Reconciled',true,'Admin review')""",
                (previous,),
            )
        with patch("app.db.worker.check", local_connection):
            drain()
        key = self.create()
        actual = self.ask("How can we resolve it?", active=key)
        self.assertEqual(actual["sources"], [previous], actual["answer"])
        self.assertNotIn("synthetic", actual["answer"].lower())
        self.user = self.users[1]
        other = self.create()
        result = self.ask("How can we resolve it?", active=other)
        self.assertNotIn(previous, result["sources"])
        self.assertIn("synthetic", result["answer"].lower())

    def test_shortest_case_stays_in_the_labelled_sample(self):
        self.report.update(
            title="Tuition payment debited",
            description="I paid my fees. My bank shows a debit and the portal still shows a balance due.",
        )
        ticket = self.create()
        report = self.ask("How can we resolve it?", active=ticket)
        fastest = self.ask(
            "Which of those was the fastest?", session_id=report["session_id"]
        )
        self.assertIn("synthetic", fastest["answer"].lower())
        self.assertTrue(fastest["sources"])
        self.assertLessEqual(
            set(fastest["sources"]), set(report["presentation"]["matches"])
        )

    def test_unrelated_report_never_borrows_a_cause_from_the_selected_service(self):
        self.report.update(
            title="Lost headphones",
            description="My headphones fell out of my pocket in the corridor.",
        )
        ticket = self.create()
        result = self.ask("How can we resolve it?", active=ticket)
        self.assertFalse(result["sources"])
        self.assertIn("insufficient", result["answer"].lower())
        self.assertIn("symptom", result["answer"].lower())

    def test_assistant_shortcut_and_recheck_of_guidance_access(self):
        ticket = self.create()
        result = self.ask("How can we resolve it?", active=ticket)
        self.assertTrue(result["sources"], result["answer"])
        self.assertIn("synthetic", result["answer"].lower())
        self.assertIn("fee", result["answer"].lower())
        session = result["session_id"]
        follow = self.ask("What evidence supports that?", session_id=session)
        self.assertTrue(follow["sources"], follow["answer"])
        self.assertIn("synthetic", follow["answer"].lower())
        with patch.dict(os.environ, II_SYNTHETIC_GUIDANCE="false"):
            blocked = self.ask("What evidence supports that?", session_id=session)
        self.assertFalse(blocked["sources"])

    def test_disabled_guidance_keeps_private_and_seeded_data_separate(self):
        key = self.create()
        with patch.dict(os.environ, II_SYNTHETIC_GUIDANCE="false"):
            result = self.ask(f"What caused {key}?", active=key)
        self.assertFalse(result["sources"])
        self.assertIn("insufficient", result["answer"].lower())

    def test_open_and_active_are_explicit_and_scoped(self):
        self.create()
        message = self.ask("How many critical tickets are open right now?")
        self.assertIn("11 Open", message["answer"])
        self.assertIn("11 Investigating", message["answer"])
        self.assertIn("22 unresolved", message["answer"])
        self.assertEqual(message["presentation"]["state"]["filters"]["status"], "Open")
        self.user = self.users[1]
        other = self.ask("How many unresolved critical incidents are there?")
        self.assertIn("21 unresolved", other["answer"])
        self.assertIn("10 Open", other["answer"])

    def test_ordered_lookups_keep_scope_and_limits(self):
        group = self.ask("List the three oldest unresolved incidents in B1")
        self.assertEqual(len(group["sources"]), 3, group["answer"])
        later = self.ask(
            "Which of these is the newest?", session_id=group["session_id"]
        )
        self.assertEqual(later["sources"], group["sources"][-1:])
        latest = self.ask("What is the most recent open ticket?")
        self.assertEqual(len(latest["sources"]), 1)
        self.assertIn("Open", latest["answer"])

    def test_oldest_unresolved_report_is_selected_by_report_date(self):
        result = self.ask("Show me the oldest unresolved ticket")
        with psycopg.connect(**local_connection()) as db:
            db.execute("set local role ii_api")
            expected = db.execute(
                "select incident_id from incidents where status in ('Open','Investigating') order by reported_at,incident_id limit 1"
            ).fetchone()[0]
        self.assertEqual(result["sources"], [expected], result["answer"])
        self.assertIn("oldest", result["answer"].lower())
