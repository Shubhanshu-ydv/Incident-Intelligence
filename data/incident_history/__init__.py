"""CU-4 synthetic historical event generator. Run from the application root."""

import csv
import json
import random
import hashlib
from datetime import datetime, timedelta
from collections import Counter, defaultdict
from pathlib import Path
from data.casebook import build as examples, DIRECTORY, SPACES, IST

ROOT = Path(__file__).resolve().parent
# Report, alternate wording, distinguishing clue, cause, diagnostic check,
# corrective action, alternate action, verification, failed attempt, prevention.
MODES = {
    "missing": (
        "The {x} is missing",
        "Cannot find the {x} on my account",
        "The approval is visible in the source register only",
        "The import omitted the approved {x}",
        "Compare source and destination identifiers",
        "Reconcile and import the approved missing entry",
        "Restore the individual mapping after owner review",
        "The approved entry appears once in both views",
        "A screen refresh did not restore the entry",
        "Compare import totals after each roster update",
    ),
    "duplicate": (
        "I see the {x} twice",
        "There are two copies of the same {x}",
        "Both entries have the same submission time",
        "A retried submission created a duplicate {x}",
        "Compare submission references before treating these as separate events",
        "Reconcile the repeated entry and preserve the original",
        "Restore the authoritative record and replay only unmatched updates",
        "One valid entry remains after another sync",
        "Signing out left both entries visible",
        "Reject repeat submissions with an existing reference",
    ),
    "expired": (
        "The {x} has stopped working",
        "The {x} says it is no longer valid",
        "It was issued before the latest approval extension",
        "The {x} retained its original expiry after an extension",
        "Check current eligibility and compare expiry records",
        "Reissue the entitlement for the approved period",
        "Refresh validity from the approved extension record",
        "A test within the approved period succeeds and the obsolete grant stays inactive",
        "Reopening the old confirmation repeated the error",
        "Check validity after extension approvals",
    ),
    "clock": (
        "The {x} is an hour off",
        "The page shows the wrong {x}",
        "The exported time differs from the official schedule by a fixed offset",
        "The {x} was converted using the wrong time zone",
        "Compare local and stored timestamps against the approved schedule",
        "Correct the time zone setting and regenerate the schedule",
        "Republish the approved schedule with an explicit local offset",
        "The portal and the approved IST schedule agree",
        "Changing the laptop clock left the exported time wrong",
        "Test time conversion before the next release",
    ),
    "stale": (
        "The {x} has not updated",
        "I still get the old {x}",
        "A fresh export is current while the main view is behind",
        "The cached {x} survived a source revision",
        "Compare the published revision with the approved update",
        "Refresh the affected view from the approved revision",
        "Rebuild the published snapshot after a consistency check",
        "Two independent sessions show the latest approved revision",
        "A different browser displayed the same outdated copy",
        "Check revision numbers after publication",
    ),
    "queue": (
        "The {x} is stuck",
        "Still waiting for the {x} to finish",
        "New requests accumulate after a maintenance window",
        "The {x} queue did not resume after maintenance",
        "Check the oldest pending job and worker status",
        "Resume the approved processing queue and check for duplicates",
        "Move pending work to the approved standby worker after reconciliation",
        "The backlog clears and a new test completes once",
        "Submitting a test request only added another pending item",
        "Check queue progress after maintenance",
    ),
    "format": (
        "The {x} is rejected",
        "I cannot save the {x}",
        "Values with punctuation fail while a plain test value works",
        "The validator rejected permitted characters in the {x}",
        "Compare a masked test value with the approved input specification",
        "Restore the approved validation rule and retest",
        "Apply the approved lossless input conversion at import",
        "A permitted sample round-trips without losing characters",
        "Trying another browser produced the same validation message",
        "Test permitted punctuation and multilingual values",
    ),
    "capacity": (
        "No {x} capacity is available",
        "The {x} limit was reached",
        "The usage summary includes completed reservations",
        "Released allocations were still counted against the {x} limit",
        "Compare active reservations with the capacity counter",
        "Reconcile completed allocations and refresh the counter",
        "Rebuild usage from the confirmed active allocation list",
        "A test allocation succeeds within the approved limit",
        "Waiting for the next refresh did not release capacity",
        "Reconcile active usage against completed work daily",
    ),
}
OUTAGES = [
    (
        ["CUIMS sign-in", "Digital library", "Learning platform"],
        "Campus sign-in fails across services",
        "Already signed-in users remain connected",
        "The shared identity gateway could not reach the active directory replica",
        "Identity staff restored the approved directory connection",
        "New test sessions reach each affected service",
    ),
    (
        ["Exam portal", "Admit cards", "Exam results"],
        "The latest exam changes are missing",
        "The same paper is absent on several exam screens",
        "The shared exam catalogue publisher stopped before releasing the revision",
        "Exam staff reconciled the catalogue and published the complete revision",
        "The approved paper is present in registration, seating and results",
    ),
    (
        ["Scholarship portal", "Fee concessions", "Fee reconciliation"],
        "Approved credits are missing across finance screens",
        "The latest award cycle is absent everywhere",
        "The shared award export stalled before its finance handoff",
        "Finance staff reconciled award totals and completed the pending export",
        "The approved amount appears once across each affected service",
    ),
    (
        ["Hostel allocation", "Mess entitlement", "Hostel Wi-Fi"],
        "New residents cannot use campus services",
        "Returning residents are unaffected across the same buildings",
        "The shared residence roster did not publish the new intake",
        "Residence staff validated and published the missing intake roster",
        "A test resident appears in all three eligibility views",
    ),
]


def catalog():
    with (ROOT / "components.psv").open(encoding="utf8") as f:
        matrix = list(csv.DictReader(f, delimiter="|"))
    assert {r["service"] for r in matrix} == set(DIRECTORY)
    catalog = defaultdict(list)
    for row in matrix:
        name = row["service"]
        s = DIRECTORY[name]
        for clue, cause, fix in s.branches:
            catalog[name].append(
                (
                    s.headline,
                    s.symptom,
                    clue,
                    cause,
                    s.diagnose,
                    fix,
                    fix,
                    s.verify,
                    s.failed,
                    s.prevent,
                )
            )
        for key, pattern in MODES.items():
            catalog[name].append(tuple(v.format(x=row[key]) for v in pattern))
    for r in examples():
        items = catalog[r["service"]]
        cause = r["finding"].rstrip(".")
        if cause not in [item[3] for item in items]:
            items.append(
                (
                    r["report"],
                    r["report"],
                    r["observation"],
                    cause,
                    r["check"],
                    r["action"],
                    r["action"],
                    r["verification"],
                    r["attempt"],
                    r["prevention"],
                )
            )
    return catalog


def build():
    rng = random.Random(41027)
    data = catalog()
    work = []
    for name, patterns in data.items():
        for i, p in enumerate(patterns):
            work.extend([(name, p, None, None)] * (9 if i < 2 else 4))
    pool = list(work)
    while len(work) < 2310:
        name, p, _, _ = rng.choice(pool)
        if rng.random() < (
            0.8
            if name
            in (
                "Exam portal",
                "Hostel Wi-Fi",
                "CUIMS sign-in",
                "Fee reconciliation",
                "Lab network",
                "Learning platform",
            )
            else 0.32
        ):
            work.append((name, p, None, None))
    for k in range(30):
        services, problem, clue, cause, fix, verify = OUTAGES[k % 4]
        when = datetime(2026, 1, 8, 11, tzinfo=IST) + timedelta(
            days=k * 11, hours=k % 6
        )
        for n, name in enumerate(services):
            work.append(
                (
                    name,
                    (
                        problem,
                        problem,
                        clue,
                        cause,
                        "Compare affected cohorts and shared service health",
                        fix,
                        fix,
                        verify,
                        "A local refresh did not restore the shared data",
                        "Check dependent services after each shared release",
                    ),
                    f"OUT-{k + 1:03}",
                    when + timedelta(minutes=3 * n),
                )
            )
    rng.shuffle(work)
    incidents = []
    resolutions = []
    events = []
    meta = []
    for n, (name, p, episode, at) in enumerate(work, 1001):
        s = DIRECTORY[name]
        key = f"HIST-{n:04}"
        place = SPACES[rng.choice(s.sites)]
        a, b, clue, cause, check, fix, alt, verify, failed, prevent = (
            x.rstrip(".") for x in p
        )
        exam = s.category == "Examinations"
        peaks = (
            [4, 5, 11, 12]
            if exam
            else (
                [1, 7, 8]
                if s.category
                in ("Finance and Aid", "Residential Services", "Admissions")
                else [2, 3, 8, 9, 10]
            )
        )
        month = rng.choice(peaks if rng.random() < 0.61 else range(1, 13))
        hour = rng.randrange(18, 23) if name == "Hostel Wi-Fi" else rng.randrange(8, 18)
        start = at or datetime(
            2026,
            month,
            rng.randint(1, 17 if month == 12 else 28),
            hour,
            rng.randrange(60),
            tzinfo=IST,
        )
        broad = bool(episode) or rng.random() < 0.23
        deadline = rng.random() < (0.41 if exam or month in peaks else 0.09)
        severity = (
            ("Critical" if deadline else "High")
            if broad
            else ("High" if deadline else rng.choice(["Medium", "Medium", "Low"]))
        )
        impact = (
            "Multiple service points"
            if episode
            else "Several users"
            if broad
            else "One user"
        ) + (" · deadline at risk" if deadline else " · routine service")
        role = rng.choices(["Student", "Faculty", "Technician"], [64, 14, 22])[0]
        text = rng.choice([a, b])
        lang = "en"
        if role == "Student":
            if rng.random() < 0.26:
                lang = "en-hi"
                intro = rng.choice(
                    [
                        "Kal se yeh problem aa rahi hai",
                        "Sir, please check kar dijiye",
                        "Mujhe portal par yeh dikha raha hai",
                        "Abhi bhi issue aa raha hai",
                        "Help chahiye",
                    ]
                )
            else:
                intro = rng.choice(
                    [
                        "I need help",
                        "I tried again this morning",
                        "Can someone check this",
                        "I noticed this on my last visit",
                        "Here is what I see",
                    ]
                )
        elif role == "Faculty":
            intro = rng.choice(
                [
                    "Reported during class",
                    "A student in my group reports",
                    "Flagged during a tutorial",
                    "The class representative reports",
                ]
            )
        else:
            intro = rng.choice(
                [
                    "Desk check",
                    "Reproduced by support",
                    "Shift handover",
                    "Service desk observation",
                ]
            )
        incomplete = rng.random() < 0.18
        detail = (
            rng.choice(
                [
                    "Scope not established at intake",
                    "No comparison test yet",
                    "Awaiting another example",
                ]
            )
            if incomplete
            else clue
        )
        title = rng.choice(
            [
                text,
                name + " · " + text,
                intro + " — " + text,
                text + " (" + place["location"] + ")",
            ]
        )
        description = (
            f"{intro}. {text}. {detail}. "
            + (
                "Several people reported the issue."
                if broad
                else "One report received."
            )
            + (" A deadline is approaching." if deadline else "")
        )
        retry = rng.random() < 0.13
        mistaken = rng.random() < 0.22
        fail = []
        if mistaken:
            fail.append(
                rng.choice(
                    [
                        "A device fault was suspected but a second device reproduced the problem",
                        "An account issue was suspected but the test profile showed the same symptom",
                        "A local browser issue was suspected but a clean session still failed",
                    ]
                )
            )
        if failed and rng.random() < 0.44:
            fail.append(failed)
        partial = rng.random() < 0.2
        chosen = rng.choice([fix, alt])
        mins = (
            rng.randint(15, 83)
            + len(fail) * rng.randint(7, 30)
            + (rng.randint(60, 320) if broad else 0)
            + (rng.randint(240, 1530) if retry else 0)
            + (rng.randint(10, 60) if partial else 0)
        )
        if episode:
            # All reports of one shared outage close after a common restoration.
            retry = False
            mins = 120 + int(episode[-3:]) * 3 - (start.minute % 60)
        end = start + timedelta(minutes=mins)

        def log(offset, kind, body):
            events.append(
                dict(
                    incident_id=key,
                    kind=kind,
                    body=body,
                    created_at=(start + timedelta(minutes=offset)).isoformat(),
                )
            )

        log(0, "status", "Open · " + role + " · " + impact)
        log(3, "assignment", "Routed to " + s.owner)
        log(5, "status", "Investigating")
        for i, f in enumerate(fail):
            log(7 + i * 5, "comment", "Unsuccessful · " + f)
        if partial:
            log(
                14,
                "comment",
                "Partial workaround · the desk recorded the request manually. Normal service remained unavailable.",
            )
        if retry:
            log(35, "status", "Resolved provisionally after a successful spot check")
            log(124, "status", "Reopened · the symptom returned on a second check")
        log(mins - 5, "comment", f"Diagnostic finding · {clue}. {cause}.")
        log(mins - 3, "resolution", chosen)
        log(mins, "status", "Resolved · " + verify)
        incidents.append(
            dict(
                incident_id=key,
                title=title,
                description=description,
                category=s.category,
                severity=severity,
                status="Resolved",
                location=place["location"],
                department=place["department"],
                room=place["room"],
                affected_system=name,
                symptoms=[text, detail],
                impact=impact,
                reported_at=start.isoformat(),
                resolved_at=end.isoformat(),
                is_synthetic=True,
            )
        )
        resolutions.append(
            dict(
                resolution_id=f"RES4-{n:04}",
                incident_id=key,
                root_cause=cause,
                diagnostic_steps=[check, clue],
                resolution_steps=[chosen, verify],
                failed_attempts=fail,
                prevention_steps=[prevent],
                resolution_time_minutes=mins,
                outcome=verify,
                verified=True,
                verification_basis="CU-4 simulated closure check",
                is_synthetic=True,
            )
        )
        meta.append(
            dict(
                incident_id=key,
                episode=episode or key,
                role=role,
                language=lang,
                incomplete=incomplete,
                reopened=retry,
                partial=partial,
                misdiagnosis=mistaken,
            )
        )
    return dict(
        incidents=incidents, resolutions=resolutions, timeline=events, context=meta
    )


def validate(data):
    from datetime import datetime

    by = defaultdict(list)
    for event in data["timeline"]:
        by[event["incident_id"]].append(datetime.fromisoformat(event["created_at"]))
    assert len(by) == len(data["incidents"]) == 2400
    assert len({r["root_cause"] for r in data["resolutions"]}) >= 300
    for i, r, c in zip(
        data["incidents"], data["resolutions"], data["context"], strict=True
    ):
        assert i["incident_id"] == r["incident_id"] == c["incident_id"]
        times = by[i["incident_id"]]
        assert (
            times == sorted(times)
            and times[0].isoformat() == i["reported_at"]
            and times[-1].isoformat() == i["resolved_at"]
        )
        assert (times[-1] - times[0]).total_seconds() == 60 * r[
            "resolution_time_minutes"
        ]
        assert r["root_cause"] not in i["description"] and len(i["title"]) <= 250
        assert any(
            all(i[k] == SPACES[j][k] for k in ("location", "department", "room"))
            for j in DIRECTORY[i["affected_system"]].sites
        )
    assert all(
        n == 3
        for key, n in Counter(r["episode"] for r in data["context"]).items()
        if key.startswith("OUT-")
    )


def export():
    data = build()
    validate(data)
    for name, items in data.items():
        (ROOT / (name + ".json")).write_text(
            json.dumps(items, indent=2, ensure_ascii=False), encoding="utf8"
        )
        with (ROOT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(items[0]))
            writer.writeheader()
            for r in items:
                writer.writerow(
                    {
                        k: (
                            json.dumps(v, ensure_ascii=False)
                            if isinstance(v, list)
                            else v
                        )
                        for k, v in r.items()
                    }
                )
    return data
