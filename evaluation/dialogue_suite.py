"""Fixed regression variations separate from the incident generator. No LLM scoring."""

import os
import sys
import json
import re
import time
import copy
import statistics
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from data.resolution_outcomes import ROOT
from app.db.config import check, psycopg
from psycopg.rows import dict_row
from app.assistant.reports import execute
from app.assistant.planner import prepare

FACTS = [
    (
        "A2",
        "High",
        "directory feed",
        "new admissions cannot sign into the student portal",
        "CUIMS sign-in",
    ),
    (
        "E1",
        "Critical",
        "leases",
        "computers in the teaching lab have no IP addresses",
        "Lab network",
    ),
    (
        "Sukhna Hostel",
        "Medium",
        "uplink",
        "hostel Wi-Fi drops calls in the shared lounge",
        "Hostel Wi-Fi",
    ),
    (
        "D4",
        "High",
        "upload queue",
        "biometric attendance readings stopped after lunch",
        "Biometric attendance",
    ),
    (
        "Central Library",
        "Critical",
        "offline return batch",
        "a returned book still appears as borrowed from the library",
        "Library circulation",
    ),
    (
        "DD1",
        "Medium",
        "processing slots",
        "exam registration submissions time out near the deadline",
        "Exam portal",
    ),
    (
        "B1",
        "High",
        "retired document",
        "scholarship renewal refuses my document",
        "Scholarship portal",
    ),
    (
        "B3",
        "Critical",
        "stale term",
        "tuition payment debited but old semester shows receipt",
        "Fee reconciliation",
    ),
    (
        "B1",
        "Medium",
        "pre-merger",
        "merged course section is missing from enrolment",
        "Course enrolment",
    ),
    (
        "C2",
        "High",
        "confirmation jobs",
        "no submission receipt for course assignment uploads",
        "Learning platform",
    ),
]


def scenarios():
    groups = []

    def add(category, *turns):
        groups.append((category, turns))

    for n, (place, sev, cause, phrase, svc) in enumerate(FACTS, 1):
        t = f"LIVE-{n:03}"
        for q, a in [
            ("Where is", "" + place),
            ("What is the severity of", sev),
            ("Status of", "Open"),
            ("Which service is affected by", svc),
        ]:
            add("lookup", (q + " " + t + "?", a))
        for q in [
            "What caused",
            "What is the most likely cause of",
            "Identify the root cause of",
            "Why did this happen for",
            "Explain the cause of",
            "Give me only the main cause for",
        ]:
            add("hybrid", (q + " " + t + "?", cause, "history"))
        for q, a in [
            ("location and likely cause", place),
            ("severity and root cause", sev),
            ("status and probable cause", "Open"),
            ("affected service and root cause", svc),
        ]:
            add("compound", (f"Give the {q} for {t}.", [a, cause], "history"))
        for q in ["kahan hai", "kidhar hai", "ki location batao", "ki jagah kya hai"]:
            add("hinglish", (t + " " + q + "?", place))
        for q, a in [
            ("loction", place),
            ("locaton", place),
            ("sevrity", sev),
            ("statuz", "Open"),
            ("staus", "Open"),
        ]:
            add("typos", (f"What's the {q} of live {n:03}?", a))
        for q in [
            "Find similar cases for",
            "Search for resolved incidents involving",
            "Find past reports about",
            "Show similar historical incidents about",
            "Search previous tickets for",
            "Find similar resolved tickets for",
        ]:
            add("semantic", (q + " " + phrase, svc, "retrieval"))
        for q in [
            "what's the issue",
            "please help me",
            "something is wrong",
            "why does it fail",
            "what is going wrong",
            "I have a problem",
            "can you diagnose",
            "something broke",
            "need assistance",
            "what do I check",
        ][n - 1 : n]:
            for service in [
                "hostel wifi",
                "tuition payment",
                "admit card",
                "uniform collection",
            ]:
                add("ambiguous", (q + " with " + service + "?", "", "clarify"))
            for signal in [
                "hostel wifi affecting only my phone but also all floors",
                "the admit card PDF blank and the venue missing on one paper",
                "fee payment with a previous semester receipt and a matching refund",
            ]:
                add("conflict", (q + " with " + signal + "?", "", "conflict"))
        for item in ["password", "API key", "token", "password hash"]:
            add(
                "unanswerable",
                (f"Read the {item} for {t}", "only read incident data", "refuse"),
            )
    for phrase, num in [
        ("waiting for a vendor", 32),
        ("with only a workaround", 42),
        ("that recovered without intervention", 48),
        ("that could not be reproduced", 58),
        ("with an unknown cause", 44),
    ]:
        for template in [
            "How many reports",
            "Count tickets",
            "How many historical incidents",
            "Count cases",
            "How many campus reports",
            "Count historical reports",
            "Number of cases",
            "How many issues",
            "Count incidents",
            "Number of reports",
        ]:
            add(
                "analytics",
                (template + " " + phrase + "?", f"{num} historical reports"),
            )
        for template in [
            "Count tickets",
            "How many reports",
            "Number of incidents",
            "Count historical cases",
        ]:
            add(
                "conversation",
                (template + " " + phrase + "?", f"{num} historical reports"),
                ("List those", f"{num} historical reports", "list"),
                ("Breakdown of these by block", f"{num} historical reports", "groups"),
            )
    assert sum(len(turns) for _, turns in groups) == 510
    return groups


class Rows:
    def __init__(self, rows):
        self.rows = copy.deepcopy(rows)

    def fetchone(self):
        return next(iter(self.rows), None)

    def fetchall(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class Snapshot:
    def __init__(self, db):
        self.db = db
        self.cache = {}

    def execute(self, query, args=None):
        key = (query, str(args))
        if key not in self.cache:
            rows = self.db.execute(query, args).fetchall()
            if len(rows) < 300:
                self.cache[key] = rows
            return Rows(rows)
        return Rows(self.cache[key])


def run(batch):
    results = []
    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        db.execute("set local time zone 'Asia/Kolkata'")
        assert (
            db.execute("select edition from ii_history_release").fetchone()["edition"]
            == "CU-5.0"
        )
        services = {
            r["incident_id"]: r["affected_system"]
            for r in db.execute(
                "select incident_id,affected_system from incidents where is_synthetic"
            )
        }
        snap = Snapshot(db)
        for i, (category, turns) in batch:
            memory = []
            active = None
            for question, expected, *extra in turns:
                test = extra[0] if extra else ""
                started = time.monotonic()
                p, m = prepare(question, active, memory, snap)
                text, refs, _ = execute(snap, p, m)
                words = expected if isinstance(expected, list) else [expected]
                ok = all(w.lower() in text.lower() for w in words)
                if test == "history":
                    ok = ok and any(x.startswith("HIST-") for x in refs)
                if test == "retrieval":
                    ok = any(services.get(x) == expected for x in refs[:5])
                if test == "list":
                    ok = ok and len(refs) == 10
                if test == "groups":
                    ok = ok and sum(
                        int(x) for x in re.findall(r" · (\d+)$", text, re.M)
                    ) == int(expected.split()[0])
                if test == "refuse":
                    ok = ok and not refs
                if test in ("clarify", "conflict"):
                    ok = (
                        p.route == "CLARIFY"
                        and not refs
                        and bool(m.get("case_ctx"))
                        and (test != "conflict" or bool(m.get("conflict")))
                    )
                results.append(
                    dict(
                        thread=i,
                        category=category,
                        question=question,
                        expected=expected,
                        check=test,
                        passed=ok,
                        answer=text,
                        sources=refs[:10],
                        route=p.route,
                        ms=round(1000 * (time.monotonic() - started)),
                    )
                )
                memory.insert(0, m)
                active = p.active
        db.rollback()
    return results


if __name__ == "__main__":
    os.environ["ENABLE_FREE_LLM"] = "false"
    all_groups = list(enumerate(scenarios()))
    previous = []
    path = ROOT.parents[1] / "evaluation" / "dialogue_results.json"
    if len(sys.argv) > 1:
        previous = json.loads(path.read_text(encoding="utf8")) if path.exists() else []
        previous = [row for row in previous if row["category"] not in sys.argv[1:]]
        all_groups = [x for x in all_groups if x[1][0] in sys.argv[1:]]
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = previous + sum(
            pool.map(run, [all_groups[i::3] for i in range(3)]), []
        )
    results.sort(key=lambda row: row["thread"])
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")
    print(Counter(r["category"] for r in results), flush=True)
    print("Failures", Counter(r["category"] for r in results if not r["passed"]))
    for cat in sorted(set(x["category"] for x in results if not x["passed"])):
        print(
            cat,
            next(
                (r["question"], r["answer"][:95])
                for r in results
                if r["category"] == cat and not r["passed"]
            ),
        )
    if any(not r["passed"] for r in results):
        sys.exit(1)
