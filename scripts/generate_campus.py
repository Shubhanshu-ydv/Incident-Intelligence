"""Build the reproducible, fictional campus training corpus. No Auth or network access."""

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from data.campus import BASE, OUT, SPACES
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict, Counter
from pathlib import Path

EVAL = BASE.parent / "evaluation"
IST = timezone(timedelta(hours=5, minutes=30))
ANCHOR = datetime(2026, 12, 23, 8, 0, tzinfo=IST)
# Independent student wording. Do not use these strings to build indexed historical evidence.
probes = """Trying to sign into CUIMS to enrol for exams sends me to the login screen repeatedly
None of the wired PCs in our practical lab can load the class website
Online classes buffer on the hostel wireless every evening
My biometric scan was accepted but I am absent on the attendance register
I handed back a textbook and the library still lists it on my account
I chose my exam papers but the exam form hangs on submit
Renewing my scholarship gets stuck when I attach my certificate
The bank deducted my tuition fee but my university balance is unchanged
The elective I enrolled in is missing from my weekly class schedule
I uploaded coursework but I have no assignment confirmation
The library journal site wants me to pay when I study from home
The lecturer can see slides on the podium but the big auditorium screen is dark
A programme announcement is missing from the CUIMS notice feed
My exam hall ticket PDF has no text when I download it
My hostel acceptance went through but there is no room number
My meal plan is valid but the hostel dining counter rejects my card
The bank needs my student loan letter but the admissions preview is blank
My exchange application does not include the approved transfer credits
My confirmed uniform pickup code is being rejected
The counselling calendar offers identical appointment slots twice
Our model is waiting indefinitely in the 3D printer queue
A confirmed SEM session is missing from the microscope schedule
Our startup reserved a mentor meeting but nobody got an invitation
The student care kiosk accepts a request without giving a waiting number
A substitute teacher cannot save attendance for a swapped class
Exam results are online except for one subject with no grade
Students cannot compile their starter code in the computing lab
An approved scholarship has not reduced my tuition bill
My transcript order still asks for paperwork after verification
The campus wireless network takes me back to authentication whenever I browse""".splitlines()
# Novel issues have no matching procedure, cause or confirmed fix.
novel = [
    (
        8,
        "Campus Services",
        "Campus transport",
        "Bus route map shows an impossible stop",
        "The shuttle map puts the boarding point beyond the end of the route",
        "Two route numbers share the same map marker",
    ),
    (
        20,
        "Library Services",
        "Study space occupancy",
        "Reading room occupancy display disagrees with manual count",
        "Empty seats are shown as occupied on the floor display",
        "The count remains constant all morning",
    ),
    (
        19,
        "Research Services",
        "Demo day captions",
        "Live captions translate startup pitches into the wrong language",
        "Spoken English appears as unrelated subtitles",
        "The language selector shows English throughout",
    ),
]


def load():
    with (BASE / "university_scenarios.psv").open(encoding="utf8") as stream:
        rows = [SimpleNamespace(**d) for d in csv.DictReader(stream, delimiter="|")]
    assert len(rows) == len(probes) == 30
    for i, s in enumerate(rows):
        s.sites = list(map(int, s.locations.split()))
        s.branches = [tuple(b.split("~")) for b in (s.branch_a, s.branch_b)]
        s.sop = f"SOP-CU{i + 1:02}"
    return rows


def procedure(s):
    return dict(
        sop_id=s.sop,
        category=s.category,
        title=s.service + " · " + s.headline,
        applicability=s.symptom + ". " + ". ".join(b[0] for b in s.branches) + ".",
        diagnostic_steps=[
            s.diagnose,
            "Establish scope and preserve timestamps without collecting student credentials or personal records.",
        ],
        recommended_actions=[
            f"If confirmed by the service owner — {cause}. {action}."
            for clue, cause, action in s.branches
        ],
        verification=s.verify,
        escalation=f"{s.owner} — escalate if the evidence conflicts, records disagree or a student deadline is at risk. Preserve the original request time.",
        version="CU-demo-2.1",
        is_synthetic=True,
    )


def build():
    rng = random.Random(20261223)
    cases = load()
    history, live, fixes = [], [], []
    families = defaultdict(list)
    failed = set(rng.sample(range(1000), 732))
    sequence = list(range(30)) * 33 + rng.sample(range(30), 10)
    rng.shuffle(sequence)

    def ticket(
        key, site, category, service, title, symptoms, reported, minutes, severity
    ):
        place = SPACES[site]
        affected = {
            "Low": "One request affected",
            "Medium": "Several requests delayed",
            "High": "A group cannot complete this task",
            "Critical": "A time-sensitive campus service is unavailable",
        }[severity]
        report = rng.choice(
            [
                "Reported to the campus help desk",
                "Raised through student support",
                "Logged during a service review",
                "Reported by the duty coordinator",
            ]
        )
        return dict(
            incident_id=key,
            title=title,
            description=f"{report} at {place['location']} · {place['department']} · {place['room']}. "
            + ". ".join(symptoms)
            + ".",
            category=category,
            severity=severity,
            status="Resolved" if minutes else "Open",
            location=place["location"],
            department=place["department"],
            room=place["room"],
            affected_system=service,
            symptoms=symptoms,
            impact=affected + " · " + service,
            reported_at=reported.isoformat(),
            resolved_at=(
                (reported + timedelta(minutes=minutes)).isoformat() if minutes else None
            ),
            is_synthetic=True,
        )

    for n, index in enumerate(sequence):
        s = cases[index]
        serial = len(families[index])
        branch = serial % 2
        clue, cause, fix = s.branches[branch]
        site = s.sites[(serial // 2 + index) % len(s.sites)]
        place = SPACES[site]
        reported = (ANCHOR - timedelta(days=rng.randint(5, 365))).replace(
            hour=rng.randrange(18, 22) if index == 2 else rng.randrange(8, 18),
            minute=rng.randrange(60),
        )
        minutes = (
            rng.randint(18, 98)
            + branch * 22
            + (35 if index in (6, 7, 16, 27, 28) else 0)
        )
        severity = rng.choices(["Low", "Medium", "High", "Critical"], [12, 44, 35, 9])[
            0
        ]
        key = f"HIST-{n + 1:04}"
        families[index].append(key)
        title = s.service + " · " + [s.headline, clue, s.symptom][(serial // 2) % 3]
        symptoms = [s.symptom, clue]
        record = ticket(
            key,
            site,
            s.category,
            s.service,
            title,
            symptoms,
            reported,
            minutes,
            severity,
        )
        record["description"] += f" First observed on {reported:%d %b %Y at %H:%M} IST."
        history.append(record)
        fixes.append(
            dict(
                resolution_id=f"RES-{n + 1:04}",
                incident_id=key,
                root_cause=cause,
                diagnostic_steps=[
                    s.diagnose,
                    f"Confirmed at {place['location']} — {clue.lower()}.",
                    f"{s.owner} checked the affected period against the last working record.",
                ],
                resolution_steps=[fix, s.verify],
                failed_attempts=[s.failed] if n in failed else [],
                prevention_steps=[s.prevent],
                resolution_time_minutes=minutes,
                outcome=f"{s.verify}. {s.owner} recorded the simulated check at {record['resolved_at'][11:16]} IST.",
                verified=True,
                verification_basis="Synthetic campus exercise · simulated verification only",
                is_synthetic=True,
            )
        )
    for i in range(30):
        key = f"LIVE-{i + 1:03}"
        if i < 27:
            s = cases[i]
            site = s.sites[i % len(s.sites)]
            category, service = s.category, s.service
            title = probes[i]
            symptoms = [
                title,
                (
                    s.branches[i % 2][0]
                    if i < 24
                    else "Scope and comparison checks still pending"
                ),
            ]
        else:
            site, category, service, title, *symptoms = novel[i - 27]
        live.append(
            ticket(
                key,
                site,
                category,
                service,
                title,
                symptoms,
                ANCHOR - timedelta(minutes=90 * i + 15),
                None,
                ["High", "Critical", "Medium"][i % 3],
            )
        )
    return history, live, fixes, [procedure(s) for s in cases], families


def questions(history, live, fixes, sops, families):
    qs, labels = [], []

    def add(qid, q, route, active=None, **expected):
        qs.append(
            dict(
                question_id=qid,
                question=q,
                active_incident_id=active,
                is_synthetic=True,
            )
        )
        labels.append(dict(question_id=qid, expected_route=route, **expected))

    for i, r in enumerate(live):
        q = [
            "How can we resolve it based on campus history?",
            "Has this happened before?",
            "What diagnostic steps should we try?",
        ][i % 3]
        add(
            f"RESOLVE-{i + 1:03}",
            q,
            "HYBRID",
            r["incident_id"],
            case_type="matched" if i < 24 else "ambiguous" if i < 27 else "unseen",
            acceptable_historical_ids=families[i] if i < 27 else [],
            acceptable_sop_ids=[sops[i]["sop_id"]] if i < 27 else [],
        )
    searches = """students are redirected to the CUIMS welcome screen instead of registering for exams
course websites were unreachable on wired lab computers
residents reported evening hostel Wi-Fi drops during online classes
a biometric reader beeped but the lecture attendance register stayed empty
returned books still appeared as outstanding library loans
the examination application froze after selecting papers
scholarship applicants could not attach proof for renewal
college fees were deducted without a corresponding ledger entry
a selected elective never appeared in the timetable
a submitted assignment was still marked draft
remote library users were asked to purchase journal access
auditorium projection failed while slides were visible to the presenter
faculty notices did not reach a CUIMS programme group
a downloaded hall ticket had blank pages
students accepted hostel places but did not see their bed allotment
meal access was refused despite an active hostel dining plan
the education loan letter preview was blank
exchange students could not select recognised partner modules
uniform collection appointments had invalid pickup tokens
counselling sessions appeared twice on the calendar
a fabrication lab print job never left the 3D printing queue
a microscopy reservation disappeared from the SEM calendar
incubator mentors did not receive calendar invitations
the walk-in support kiosk failed to issue queue numbers
a substitute instructor could not submit lecture attendance
an approved exam paper grade was missing from the published results
the programming lab compiler could not build a starter project
an approved concession did not reduce the student fee bill
transcript requests still showed pending documents after approval
the academic Wi-Fi login page kept reopening after authentication""".splitlines()
    assert len(searches) == len(sops)
    for i, probe in enumerate(searches):
        add(
            f"VECTOR-{i + 1:03}",
            "Find past cases where " + probe + " and identify possible causes.",
            "VECTOR",
            acceptable_historical_ids=families[i],
            acceptable_sop_ids=[sops[i]["sop_id"]],
        )
    totals = Counter(r["location"] for r in history)
    mttr = (
        Decimal(sum(r["resolution_time_minutes"] for r in fixes)) / len(fixes)
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    tests = [
        ("How many historical campus incidents were resolved?", len(history)),
        (
            "How many critical incidents are still open?",
            sum(r["severity"] == "Critical" for r in live),
        ),
        (
            "How many historical incidents in B1 room 204?",
            sum(r["location"] == "B1" and r["room"] == "204" for r in history),
        ),
        (
            "How many historical incidents at Central Library?",
            totals["Central Library"],
        ),
        ("What is the average historical resolution time in minutes?", float(mttr)),
        (
            "Which block has the most historical incidents?",
            sorted(totals, key=lambda k: (-totals[k], k))[0],
        ),
        (
            "How many historical resolutions record a failed attempt?",
            len([r for r in fixes if r["failed_attempts"]]),
        ),
    ]
    for i, (q, value) in enumerate(tests):
        add(f"SQL-{i + 1:03}", q, "SQL", expected_answer=value)
    add("CLARIFY-001", "How can we solve it?", "CLARIFY")
    add("NONE-001", "What can this assistant do?", "NONE")
    return qs, labels


def export():
    history, live, fixes, sops, families = build()
    qs, labels = questions(history, live, fixes, sops, families)
    for folder, name, rows in [
        (OUT, "locations", SPACES),
        (OUT, "incidents", history + live),
        (OUT, "incident_resolutions", fixes),
        (OUT, "standard_operating_procedures", sops),
        (
            OUT,
            "incident_categories",
            [
                dict(category=k, is_synthetic=True)
                for k in sorted({s["category"] for s in sops})
            ],
        ),
        (EVAL, "questions", qs),
        (EVAL, "expected_answers", labels),
    ]:
        folder.mkdir(exist_ok=True)
        (folder / (name + ".json")).write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
        )
        if folder == OUT:
            with (folder / (name + ".csv")).open(
                "w", newline="", encoding="utf-8-sig"
            ) as f:
                writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                writer.writeheader()
                for row in rows:
                    writer.writerow(
                        {
                            k: (
                                json.dumps(v, ensure_ascii=False)
                                if isinstance(v, list)
                                else v
                            )
                            for k, v in row.items()
                        }
                    )


if __name__ == "__main__":
    export()
