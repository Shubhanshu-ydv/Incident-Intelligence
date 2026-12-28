"""Replays under an isolated User identity. All writes, including chat history, roll back."""

import os
import sys
import uuid
import unittest
from unittest.mock import patch
from app.assistant.planner import prepare

LAB = "Find historical incidents where laboratory computers could not connect to the network"
CONVERSATIONS = [
    ["what is live-006?", "what is the location of that incident ?"],
    [
        "what is the location of the incident live-007?",
        "tell me all the resolved incident like live-007 ?",
    ],
    [LAB + ".", "solution?", LAB + " and how they were resolved ?"],
    [
        "How should we resolve the network failure in Block E1 based on previous university incidents?"
    ],
    [
        "How should we resolve the Transcript requests in Block b1 based on previous university incidents?"
    ],
]


def investigation(ticket, timing=False):
    end = ", and average resolution time?" if timing else " ?"
    return (
        f"How can we resolve {ticket} based on similar historical incidents? What were the possible root causes, successful solutions, failed attempts"
        + end
    )


TOP = "currently top 10 most severe incidents ?"
EARLIER = [
    [investigation("LIVE-005", True), investigation("LIVE-001", True)],
    ["How many open hostel Wi-Fi incidents?"],
    [
        investigation("LIVE-004"),
        investigation("LIVE-019"),
        "currently 10p 10 most severe incidents ?",
        TOP,
        "hat are the top 10 most severe incidents?",
    ],
    [TOP, investigation("LIVE-008"), "tell me all the fee related issues till now ?"],
    ["How can we resolve it?", "main cause of that incident ?"],
    [
        "what is the main cause of incident 005",
        "what is the main cause of live 005",
        "what is the main cause of LIVE-005 ?",
        "what happend in LIVE-005 /",
        "solution ?",
    ],
]


def check_earlier(n, results):
    for r in results:
        q = r["question"]
        if q.startswith("How can") and "failed attempts" in q:
            assert r["route"] == "HYBRID" and all(
                section in r["answer"]
                for section in (
                    "Previously worked",
                    "Failed attempts",
                    "Possible cause",
                    "SOP-CU",
                )
            ), q
            if "average" in q:
                assert "Average resolution time" in r["answer"]
        if "most severe" in q:
            assert len(r["sources"]) == 10 and all(
                row[2] == "Critical" and row[3] != "Resolved"
                for row in r["presentation"]["table"]["rows"]
            )
    if n == 1:
        assert results[0]["answer"].startswith("1 matching incident.")
    if n == 3:
        rows = results[-1]["presentation"]["table"]["rows"]
        assert len(rows) == 67 and {r[5] for r in rows} == {
            "Fee reconciliation",
            "Fee concessions",
        }
    if n == 4:
        assert (
            "LIVE-003" in results[0]["answer"]
            and "Previously worked" in results[0]["answer"]
            and "Possible cause" not in results[0]["answer"]
            and "Possible cause" in results[1]["answer"]
            and "Previously worked" not in results[1]["answer"]
        )
    if n == 5:
        for r in results[:3]:
            assert "LIVE-005" in r["answer"] and "Possible cause" in r["answer"]
        assert "Library" in results[3]["answer"]
        assert (
            "Previously worked" in results[4]["answer"]
            or "Verified fixes" in results[4]["answer"]
        )


class DialogueTests(unittest.TestCase):
    def test_root_cause_scope(self):
        from app.assistant.briefing import present
        from unittest.mock import Mock

        question = "tell me the main cause of the live 008?"
        plan, _ = prepare(question)
        self.assertEqual(plan.focus, "causes")
        self.assertEqual(plan.operations, ["lookup", "similar", "causes"])
        cases = [
            {
                "incident_id": f"HIST-{n}",
                "root_cause": "Stale term mapping",
                "affected_system": "Fee reconciliation",
            }
            for n in range(5)
        ]
        model = Mock()
        text, refs, provider = present(
            cases,
            {"incident_id": "LIVE-008"},
            [],
            None,
            question,
            model,
            None,
            focus_only=plan.focus,
        )
        self.assertIn("5 of 5", text)
        self.assertIn("still needs confirmation", text)
        self.assertNotIn("Recommended steps", text)
        self.assertNotIn("Failed attempts", text)
        self.assertEqual(len(refs), 5)
        self.assertIsNone(provider)
        model.assert_not_called()

    def test_offline_conversations(self):
        with patch.dict(os.environ, ENABLE_FREE_LLM="false"):
            for n, turns in enumerate(CONVERSATIONS):
                active = None
                memory = []
                for k, q in enumerate(turns):
                    p, m = prepare(q, active, memory, db=object())
                    with self.subTest(q=q):
                        self.assertEqual(
                            p.focus,
                            [
                                ["", "fields"],
                                ["fields", "all"],
                                ["", "evidence", ""],
                                [""],
                                ["service"],
                            ][n][k],
                        )
                        if n == 3:
                            self.assertIn("Lab network", m["choices"])
                        if n == 2 and k == 2:
                            self.assertIn("fixes", p.operations)
                    if p.intent == "search":
                        m["selection"] = ["HIST-0001"]
                    memory.insert(0, m)
                    active = p.active

    def test_aliases(self):
        for q, name in [
            ("How to fix internet in the lab?", "Lab network"),
            ("Troubleshoot my scholarship application", "Scholarship portal"),
            ("How can I fix my attendance machine?", "Biometric attendance"),
            ("How can we fix the exam form?", "Exam portal"),
            ("How to resolve payment deducted twice", "Fee reconciliation"),
            ("How to fix login to CUIMS", "CUIMS sign-in"),
        ]:
            with self.subTest(q=q):
                self.assertEqual(prepare(q)[0].filters.get("affected_system"), name)

    def test_followups(self):
        prior = [{"intent": "search", "selection": ["HIST-0043", "HIST-0220"]}]
        for q in [
            "Solution?",
            "soluton?",
            "How were they fixed?",
            "Average time?",
            "Which took the longest?",
            "What failed?",
            "How do we prevent those?",
        ]:
            with self.subTest(q=q):
                self.assertEqual(
                    prepare(q, history=prior)[0].matched, prior[0]["selection"]
                )
        self.assertEqual(prepare("Show LIVE-001", history=prior)[0].active, "LIVE-001")
        self.assertEqual(prepare("Solution?")[0].route, "CLARIFY")
        self.assertEqual(
            prepare("What is the location of LIVE 005?")[0].active, "LIVE-005"
        )
        self.assertEqual(
            prepare("What is the priority of this ticket?", "LIVE-003")[0].operations,
            ["severity"],
        )
        self.assertEqual(
            prepare("Count all open incidents in B1", history=prior)[0].intent, "count"
        )

    def test_report_followups(self):
        p, m = prepare("How many open network incidents in B1?")
        self.assertEqual(p.filters.get("network"), "yes")
        follow, meta = prepare("What about E1?", history=[m])
        self.assertEqual(follow.intent, "count")
        self.assertEqual(
            follow.filters, {"status": "Open", "network": "yes", "location": "E1"}
        )
        clean, _ = prepare("Show monthly incident trends", history=[meta])
        self.assertNotIn("network", clean.filters)
        self.assertNotIn("location", clean.filters)
        self.assertEqual(
            prepare("How should we resolve an incident in B1?")[0].route, "CLARIFY"
        )

    def test_disambiguation(self):
        _, meta = prepare("Network issue in E1")
        for word, target in [
            ("wired", "Lab network"),
            ("wifi", "Student Wi-Fi"),
            ("wireless", "Student Wi-Fi"),
        ]:
            p, _ = prepare(word, history=[meta])
            self.assertEqual(p.filters, {"affected_system": target, "location": "E1"})
        p, _ = prepare("both", history=[meta])
        self.assertEqual(p.filters, {"network": "yes", "location": "E1"})

    def test_incomplete_answer(self):
        from app.assistant.evidence import complete
        from app.assistant.rag import Plan

        with patch(
            "app.assistant.evidence.verified",
            return_value=[
                {"incident_id": "HIST-1", "resolution_steps": ["Check receipt"]}
            ],
        ) as lookup:
            m = {"matches": ["HIST-1"], "steps": []}
            result = complete(None, Plan(operations=["fixes"]), m, "Partial evidence")
            self.assertIn("Check receipt", result)
            lookup.assert_called_once()

    def test_previous_visibility(self):
        from app.assistant.evidence import previous
        from app.assistant.rag import Plan

        with patch("app.assistant.evidence.verified", return_value=[]):
            text, refs, _ = previous(None, Plan(matched=["HIST-1"]), {})
            self.assertFalse(refs)
            self.assertIn("unavailable", text)

    def test_malformed_provider(self):
        from app.llm.providers import ask, cool
        from unittest.mock import Mock

        cool.clear()
        bad = Mock(status_code=400, headers={})
        bad.json.return_value = {"error": {"code": "json_validate_failed"}}
        ok = Mock(status_code=200)
        ok.json.return_value = {
            "choices": [
                {"finish_reason": "stop", "message": {"content": '{"action":"search"}'}}
            ]
        }
        with (
            patch.dict(
                os.environ,
                ENABLE_FREE_LLM="true",
                LLM_FAILOVER_ENABLED="true",
                GROQ_API_KEY="test",
                GEMINI_API_KEY="test",
            ),
            patch("app.llm.providers.post", side_effect=[bad, ok]),
        ):
            self.assertEqual(ask(Mock(), "test", {}, routing=True)[1], "GEMINI")


def replay(live):
    from app.api.server import chat, Question, check, psycopg
    from tests.test_live import identity, dict_row

    if not live:
        os.environ["ENABLE_FREE_LLM"] = "false"
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        try:
            db.execute("set local time zone 'Asia/Kolkata'")
            suites = CONVERSATIONS + EARLIER
            ids = [uuid.uuid4() for _ in suites]
            for uid in ids:
                db.execute(
                    "insert into auth.users(id,email) values(%s,%s)",
                    (uid, str(uid) + "@example.invalid"),
                )
            db.execute("set local role ii_api")
            for n, turns in enumerate(suites):
                ctx = identity(db, ids[n])
                sid = None

                def send(q):
                    nonlocal sid
                    r = chat(
                        ctx,
                        Question(
                            question=q,
                            session_id=sid,
                            active="LIVE-003" if n == 9 and not sid else None,
                        ),
                    )
                    sid = r["session_id"]
                    print(
                        q,
                        r["route"],
                        r["presentation"].get("planner"),
                        r["provider"],
                        len(r["sources"]),
                        r["answer"][:130],
                        flush=True,
                    )
                    return r

                results = [send(q) for q in turns]
                if n >= len(CONVERSATIONS):
                    check_earlier(n - len(CONVERSATIONS), results)
                    continue
                last = results[-1]
                text = last["answer"]
                if n == 0:
                    assert (
                        "exam form" in results[0]["answer"]
                        and "DD1" in text
                        and "214" in text
                        and len(text) < 100
                    )
                if n == 1:
                    assert (
                        "B1" in results[0]["answer"] and "204" in results[0]["answer"]
                    )
                    assert last["route"] == "HYBRID" and len(last["sources"]) > 5
                    assert (
                        len(last["sources"])
                        == db.execute(
                            "select count(*) n from incidents i join resolutions r using(incident_id) where i.incident_id=any(%s) and i.status='Resolved' and r.verified and i.affected_system='Scholarship portal'",
                            (last["sources"],),
                        ).fetchone()["n"]
                    )
                if n == 2:
                    assert (
                        results[0]["sources"]
                        == results[1]["sources"]
                        == last["sources"]
                    )
                    assert (
                        set(last["sources"])
                        == {
                            "HIST-0220",
                            "HIST-0699",
                            "HIST-0364",
                            "HIST-0043",
                            "HIST-0801",
                        }
                        and "restore" in results[1]["answer"]
                        and "restore" in text
                    )
                    if not live:
                        avg = send("Average time?")
                        exact = db.execute(
                            "select round(avg(resolution_time_minutes),2) a from resolutions where incident_id=any(%s)",
                            (last["sources"],),
                        ).fetchone()["a"]
                        assert str(exact) in avg["answer"]
                        fastest = send("Which took the longest?")
                        assert "HIST-0699" in fastest["answer"]
                        assert "E1" in send("Where did that happen?")["answer"]
                if n == 3:
                    assert (
                        "E1" in text
                        and "Programming" not in text
                        and last["route"] == "CLARIFY"
                    )
                    choice = send("Lab network")
                    assert (
                        "E1" in choice["answer"]
                        and "uplink" in choice["answer"]
                        and "SOP-CU02" in choice["sources"]
                    )
                if n == 4:
                    assert all(
                        word in text
                        for word in ["B1", "legacy", "handoff", "registrar", "SOP-CU29"]
                    )
            if not live:
                ctx = identity(db, ids[0])
                sid = None
                for code in ["LIVE-001", "LIVE-005", "LIVE-002"]:
                    answer = send(
                        f"How can we resolve {code} based on similar historical incidents? What were the possible root causes, successful solutions, failed attempts, and average resolution time?"
                    )
                    assert all(
                        part in answer["answer"]
                        for part in [
                            code,
                            "Possible cause",
                            "Previously worked",
                            "Failed attempts",
                            "Average resolution time",
                            "SOP-CU",
                        ]
                    )
                    assert code not in answer["sources"]
                ranked = send("currently top 10 most severe incidents ?")
                assert len(ranked["sources"]) == 10
                assert (
                    send("Tell me more about the second one")["sources"]
                    == ranked["sources"][1:2]
                )
                assert "bars" in send("Show monthly incident trends")["presentation"]
            print("PASS eleven conversations, 27 original questions and follow-ups")
        finally:
            db.rollback()


if __name__ == "__main__":
    replay("--providers" in sys.argv)
