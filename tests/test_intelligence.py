"""Use a rollback-only transaction for RLS and workflow integration checks."""

import unittest
import os
import uuid
from unittest.mock import patch
from datetime import datetime, timedelta
from app.assistant import intelligence as intel
from app.api import server as api
from tests.test_live import identity
from app.assistant.briefing import (
    select_claims,
    validate_brief,
    safe_payload,
    public_examples,
)


class EvidenceTests(unittest.TestCase):
    def test_narrative(self):
        from app.assistant.planner import prepare

        p, _ = prepare(
            "In my first semester the reader flashes green but attendance goes missing today. Why?"
        )
        self.assertEqual(p.intent, "recommend")
        self.assertNotIn("period", p.filters)
        self.assertEqual(p.filters["affected_system"], "Biometric attendance")
        p, _ = prepare("How many incidents were reported today?")
        self.assertEqual(p.filters["period"], "today")

    def test_ambiguous_portal(self):
        from app.assistant.planner import prepare

        first, m = prepare(
            "My course portal keeps refusing login after registration. Why?"
        )
        self.assertEqual(first.route, "CLARIFY")
        for choice in m["choices"]:
            p, _ = prepare(choice, history=[m])
            self.assertEqual(p.filters["affected_system"], choice)
            self.assertIn("causes", p.operations)

    def test_reject_contradiction(self):
        t, r, s = public_examples()
        payload = safe_payload(
            t["LIVE-001"],
            {**t["HIST-0365"], **r["HIST-0365"]},
            None,
            s["SOP-CU01"],
            "full",
        )
        wrong = dict(
            uncertain=False,
            assessment="The directory contained all new students and no enrolments were missing.",
            check="Compare the enrolment roster against the portal directory.",
            action="If missing, have identity support reconcile the directory batch.",
            verify="Check exam registration with a test student.",
            alternative="",
            prevention="Run a sign-in rehearsal before registration.",
        )
        self.assertIsNone(validate_brief(wrong, payload))
        self.assertIsNone(select_claims(wrong, payload))
        self.assertIsNone(
            select_claims(dict(uncertain=True, observation=7, check=0), payload)
        )
        result = select_claims(dict(uncertain=True, observation=1, check=0), payload)
        self.assertIn(payload["primary"]["resolution_steps"][0], result["action"])
        self.assertEqual(payload["procedure"]["diagnostic_steps"][0], result["check"])

    def test_signals(self):
        now = datetime.now()
        data = [
            dict(
                status="Open",
                reported_at=now - timedelta(minutes=i),
                title="Login keeps looping in browser",
                incident_id=str(i),
                room="1",
                location="B1",
                affected_system="CUIMS sign-in",
            )
            for i in range(4)
        ]
        data[-1].update(location="E1", affected_system="Exam portal")
        self.assertEqual(
            {s["kind"] for s in intel.detect(data)},
            {"Possible duplicate", "Service spike", "Shared dependency"},
        )
        for i, d in enumerate(data):
            d["reported_at"] = now - timedelta(hours=i)
        self.assertFalse(intel.detect(data))
        for d in data:
            d.update(status="Resolved", reported_at=now)
        self.assertFalse(intel.detect(data))

    def test_privacy(self):
        for text in ("INC-1234", "me@example.com", "roll no 124", "mobile 9876543210"):
            self.assertFalse(intel.shareable(text))


@unittest.skipUnless(os.getenv("CAMPUS_TEST_DB"), "requires synthetic campus")
class WorkflowTests(unittest.TestCase):
    def test_workflow(self):
        with api.psycopg.connect(**api.check(), row_factory=api.dict_row) as db:
            try:
                ids = [uuid.uuid4() for i in range(3)]
                for uid, role in zip(ids, ["Admin", "Analyst", "User"]):
                    db.execute(
                        "insert into auth.users(id,email) values(%s,%s)",
                        (uid, str(uid) + "@example.invalid"),
                    )
                    db.execute(
                        "update ii_profiles set role=%s where id=%s", (role, uid)
                    )
                db.execute("set local role ii_api")
                user = identity(db, ids[2])
                with self.assertRaises(api.HTTPException):
                    api.staff_signals(user)
                args = api.Report(
                    title="Scholarship renewal pending",
                    description="An upload is pending",
                    category="Finance and Aid",
                    severity="High",
                    location="B1",
                    department="Scholarships",
                    room="204",
                    affected_system="Scholarship portal",
                )
                tickets = [api.report(user, args)["incident_id"] for _ in range(3)]
                ticket = tickets[0]
                from app.assistant.rag import Plan, retrieve
                from app.assistant.response_scope import Reply

                plan = Plan(
                    active=ticket,
                    intent="recommend",
                    route="HYBRID",
                    reply=Reply(style="full"),
                )
                with patch.dict(os.environ, II_SYNTHETIC_GUIDANCE="false"):
                    self.assertFalse(retrieve(db, plan)[0])
                with patch.dict(os.environ, II_SYNTHETIC_GUIDANCE="true"):
                    rows, _, current = retrieve(db, plan)
                    self.assertFalse(current["is_synthetic"])
                    self.assertTrue(rows)
                    self.assertTrue(
                        all(
                            row["is_synthetic"]
                            and row["affected_system"] == "Scholarship portal"
                            for row in rows
                        )
                    )
                self.assertFalse(intel.library(db, plan))
                analyst = identity(db, ids[1])
                cluster = next(
                    s
                    for s in api.staff_signals(analyst)["items"]
                    if s["kind"] == "Service spike" and ticket in s["ids"]
                )
                api.review_signal(
                    analyst,
                    cluster["fingerprint"],
                    api.SignalReview(
                        decision="confirmed", note="Timed reports reviewed"
                    ),
                )
                self.assertTrue(
                    any(
                        s.get("decision") == "confirmed"
                        for s in api.staff_signals(analyst)["items"]
                    )
                )
                self.assertEqual(api.details(analyst, ticket)["status"], "Open")
                admin = identity(db, ids[0])
                api.change(admin, ticket, api.Change(assigned=ids[1]))
                analyst = identity(db, ids[1])
                api.change(analyst, ticket, api.Change(status="Resolved"))
                api.resolve(
                    analyst,
                    ticket,
                    api.Resolution(
                        root_cause="Paused",
                        resolution_steps="Reconcile",
                        prevention_steps="Monitor",
                        diagnostic_steps="Inspect",
                        successful=True,
                        outcome="OK",
                    ),
                )
                api.verify(identity(db, ids[0]), ticket)
                draft = api.Knowledge(
                    symptom="Renewal awaiting receipt",
                    finding="Upload queue paused",
                    action="Check counts and reconcile missing uploads",
                    outcome="resolved",
                )
                key = api.submit_case(identity(db, ids[1]), ticket, draft)["key"]
                with self.assertRaises(api.HTTPException) as duplicate:
                    api.submit_case(identity(db, ids[1]), ticket, draft)
                self.assertEqual(duplicate.exception.status_code, 409)
                user = identity(db, ids[2])
                self.assertFalse(any(k["key"] == key for k in api.knowledge(user)))
                with self.assertRaises(api.HTTPException):
                    api.publish_case(user, key, api.Publication(published=True))
                api.publish_case(
                    identity(db, ids[0]), key, api.Publication(published=True)
                )
                public = next(
                    k for k in api.knowledge(identity(db, ids[2])) if k["key"] == key
                )
                self.assertNotIn(ticket, str(public))
                self.assertFalse(
                    db.execute(
                        "select * from ii_sources where key=%s", (key,)
                    ).fetchone()
                )
                self.assertIn(key, intel.library(db, plan))
                message = {"presentation": {"note_keys": [key]}}
                self.assertEqual(
                    intel.visible_notes(db, [message])[0]["presentation"]["library"][0][
                        "key"
                    ],
                    key,
                )
                admin = identity(db, ids[0])
                api.publish_case(admin, key, api.Publication(published=False))
                self.assertFalse(
                    intel.visible_notes(db, [message])[0]["presentation"]["library"]
                )
                sop = api.procedures(admin)[0]
                revision = api.Revision(
                    **{
                        k: "\n".join(sop[k]) if isinstance(sop[k], list) else sop[k]
                        for k in api.Revision.model_fields
                    }
                )
                revision.verification = "Test check"
                api.revise(admin, sop["sop_id"], revision)
                with self.assertRaises(api.HTTPException):
                    api.revise(admin, sop["sop_id"], revision)
                self.assertEqual(
                    api.procedures(admin)[0]["revisions"][0]["version"], sop["version"]
                )
                self.assertNotIn("revisions", api.procedures(identity(db, ids[2]))[0])
            finally:
                db.rollback()
