import unittest
import json
import re
from collections import Counter
from data.campus import records, SPACES, OUT
from app.assistant.rag import plan


class CampusTests(unittest.TestCase):
    def test_coverage(self):
        rows = records()
        self.assertEqual(
            rows, json.loads((OUT / "incidents.json").read_text(encoding="utf8"))
        )
        self.assertEqual(len({r["incident_id"] for r in rows}), 1030)
        key = lambda x: (x["location"], x["department"], x["room"])
        self.assertEqual(set(map(key, rows)), set(map(key, SPACES)))
        self.assertTrue(
            all(s["source"].startswith("https://www.cuchd.in/") for s in SPACES)
        )
        self.assertIsNone(
            re.search(
                "Bengaluru|Mumbai|Chandigarh NOC|Delhi|Pune|Northfield", str(rows), re.I
            )
        )
        self.assertEqual(
            Counter(x["status"] for x in rows), {"Resolved": 1000, "Open": 30}
        )

    def test_questions(self):
        self.assertEqual(
            plan("How many incidents at B1 room 204?").filters,
            {"location": "B1", "room": "204"},
        )
        self.assertEqual(
            plan("How many open incidents in DD1?").filters["location"], "DD1"
        )
        self.assertEqual(
            plan("How many active incidents in Admissions?").filters["department"],
            "admissions",
        )
        self.assertEqual(plan("Count incidents by block").filters["group"], "block")
        self.assertEqual(plan("How many incidents in ZZZ Block D8?").route, "CLARIFY")
        self.assertEqual(plan("Which block has the most incidents?").intent, "group")

    def test_university_corpus(self):
        from scripts.generate_campus import build, questions
        from datetime import datetime
        from app.db.config import read

        history, live, fixes, sops, families = build()
        self.assertEqual(history + live, records())
        self.assertEqual(fixes, read("data/campus_data/incident_resolutions"))
        self.assertEqual(sops, read("data/campus_data/standard_operating_procedures"))
        self.assertEqual(len(set(x["description"] for x in records())), 1030)
        by_id = {r["incident_id"]: r for r in fixes}
        self.assertEqual(set(by_id), {x["incident_id"] for x in history})
        self.assertEqual(len({r["root_cause"] for r in fixes}), 60)
        self.assertEqual(sum(bool(x["failed_attempts"]) for x in fixes), 732)
        self.assertEqual(len(sops), 30)
        for i in history:
            r = by_id[i["incident_id"]]
            self.assertTrue(r["verified"] and r["is_synthetic"])
            self.assertTrue(
                r["resolution_steps"]
                and r["diagnostic_steps"]
                and r["prevention_steps"]
            )
            self.assertEqual(
                (
                    datetime.fromisoformat(i["resolved_at"])
                    - datetime.fromisoformat(i["reported_at"])
                ).total_seconds(),
                60 * r["resolution_time_minutes"],
            )
            self.assertTrue(
                any(
                    s["title"].startswith(i["affected_system"] + " · ")
                    and s["category"] == i["category"]
                    and any(r["root_cause"] in a for a in s["recommended_actions"])
                    for s in sops
                )
            )
        for x in live:
            self.assertFalse(x["resolved_at"] or x["incident_id"] in by_id)
        q, e = questions(history, live, fixes, sops, families)
        self.assertEqual(q, read("evaluation/questions"))
        self.assertEqual(e, read("evaluation/expected_answers"))
        self.assertTrue(
            all(
                not x["acceptable_historical_ids"]
                for x in e
                if x.get("case_type") == "unseen"
            )
        )
        self.assertEqual(len(q), 69)

    def test_service_filters_and_followups(self):
        for q, k, value in [
            ("How many CUIMS login issues?", "affected_system", "CUIMS sign-in"),
            ("How many library incidents?", "location", "Central Library"),
            ("How many incidents in Sukhna Hostel?", "location", "Sukhna Hostel"),
            ("How many biometric failures?", "affected_system", "Biometric attendance"),
            ("How many 3D printing issues?", "affected_system", "3D printing lab"),
            ("Which hostel has the most wifi incidents?", "group", "hostel"),
        ]:
            self.assertEqual(plan(q).filters[k], value)
        self.assertEqual(
            plan("What diagnostic steps should we try?", "LIVE-001").active, "LIVE-001"
        )
        self.assertEqual(
            plan(
                "Find past cases where electives are missing in the timetable and identify possible causes."
            ).semantic,
            "electives are missing in the timetable",
        )

    def test_service_directory(self):
        from data.campus import SERVICES

        for item in SERVICES:
            self.assertTrue(item["sites"])
            self.assertTrue(all(s in SPACES for s in item["sites"]))
        by_name = {x["name"]: x for x in SERVICES}
        self.assertEqual(len(by_name), 30)
        for r in records():
            if r["affected_system"] not in by_name:
                self.assertEqual(r["status"], "Open")
                continue
            spec = by_name[r["affected_system"]]
            self.assertEqual(r["category"], spec["category"])
            self.assertTrue(
                any(
                    all(s[k] == r[k] for k in ("location", "room", "department"))
                    for s in spec["sites"]
                )
            )
