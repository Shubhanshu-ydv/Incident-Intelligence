"""Reproducible outcome and intervention histories for the CU-5 snapshot."""

import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from collections import Counter, defaultdict
from data import incident_history

ROOT = Path(__file__).resolve().parent
OUTCOMES = {
    "vendor_pending": (
        32,
        "Waiting for vendor",
        "The service owner supplied a masked reproduction and requested a vendor update. No repair has been demonstrated.",
    ),
    "workaround_only": (
        42,
        "Workaround only",
        "The interim arrangement remains in use. The original request still fails.",
    ),
    "recurred": (
        26,
        "Reopened after recurrence",
        "The failure returned on the next check. The provisional repair is no longer reliable.",
    ),
    "unresolved": (
        20,
        "Unresolved",
        "Two checks produced different results. Escalated for joint review without assigning a cause.",
    ),
    "not_reproduced": (
        58,
        "Could not reproduce",
        "The reported failure could not be reproduced in a controlled test. Monitoring ended without a confirmed fix.",
    ),
    "unknown_cause": (
        44,
        "Cause unknown",
        "The service recovered during investigation. Logs were incomplete and no single cause could be established.",
    ),
    "self_recovered": (
        48,
        "Recovered without intervention",
        "Two subsequent checks passed before any change was made. No intervention can be credited.",
    ),
}
PENDING = set(list(OUTCOMES)[:4])


def build():
    data = incident_history.build()
    incident_history.validate(data)
    with (ROOT / "paths.psv").open(encoding="utf8") as f:
        paths = {r["service"]: r for r in csv.DictReader(f, delimiter="|")}
    assert set(paths) == set(incident_history.DIRECTORY)
    rng = random.Random(505)
    groups = defaultdict(list)
    for e in data["timeline"]:
        groups[e["incident_id"]].append(e)
    catalog = incident_history.catalog()
    with (incident_history.ROOT / "components.psv").open(encoding="utf8") as f:
        scope = {
            p[3]: (mode, row[mode])
            for row in csv.DictReader(f, delimiter="|")
            for mode, p in zip(
                incident_history.MODES, catalog[row["service"]][2:10], strict=True
            )
        }
    choices = {}
    available = [
        i for i in range(2400) if not data["context"][i]["episode"].startswith("OUT-")
    ]
    # Keep a minimum of two confirmed histories per mechanism.
    left = Counter(r["root_cause"] for r in data["resolutions"])
    for outcome, (number, *_) in OUTCOMES.items():
        pool = [
            i
            for i in available
            if outcome != "recurred" or data["context"][i]["reopened"]
        ]
        rng.shuffle(pool)
        for i in pool:
            cause = data["resolutions"][i]["root_cause"]
            if left[cause] <= 2:
                continue
            choices[i] = outcome
            left[cause] -= 1
            available.remove(i)
            number -= 1
            if not number:
                break
        assert not number
    timeline = []
    resolutions = []
    for i, (ticket, r, h) in enumerate(
        zip(data["incidents"], data["resolutions"], data["context"], strict=True)
    ):
        old = ticket["incident_id"]
        key = f"HIST-{3401 + i}"
        path = paths[ticket["affected_system"]]
        events = groups[old]
        for row in [ticket, h, r, *events]:
            row["incident_id"] = key
        r["resolution_id"] = f"RES5-{3401 + i}"
        if h["episode"] == old:
            h["episode"] = key
        else:
            h["episode"] = "V5-" + h["episode"]
        kind = choices.get(i, "confirmed")
        h.update(disposition=kind, summary="Verified recovery", interim=None)
        end = datetime.fromisoformat(ticket["resolved_at"])

        def event(offset, category, text):
            return dict(
                incident_id=key,
                kind=category,
                body=text,
                created_at=(end + timedelta(minutes=offset)).isoformat(),
            )

        if h["partial"] or kind == "workaround_only":
            h["interim"] = path["temporary"]
            for e in events:
                if e["body"].startswith("Partial workaround"):
                    e["body"] = "Temporary arrangement · " + h["interim"]
        if kind == "confirmed":
            action, verify = r["resolution_steps"]
            # Component-specific scope prevents the same action applying indiscriminately across services.
            target = r["root_cause"].rstrip(".")
            route = (
                rng.choice(["single", "paired", "audit"])
                if not h["episode"].startswith("V5-")
                else "paired"
            )
            check = path["verify"]
            if route == "audit":
                check = (
                    "Reconcile the affected and unaffected samples before closing. "
                    + check
                )
            if route == "single":
                check = (
                    "Repeat the original request with an authorised test profile. "
                    + check
                )
            if target in scope:
                mode, component = scope[target]
                constraint = {
                    "missing": "Match the approved {x} to the source roster before restoring it",
                    "duplicate": "Identify the original {x} by its submission reference before merging anything",
                    "expired": "Verify the extension date for the {x} with the issuing office",
                    "clock": "Check the {x} against the published IST schedule and preserve the original timestamp",
                    "stale": "Compare revision numbers for the {x} and invalidate only the obsolete view",
                    "queue": "Isolate pending {x} requests by job ID and skip completed jobs",
                    "format": "Validate the {x} with a permitted sample containing punctuation before release",
                    "capacity": "Check the {x} allocation register for completed reservations before adjusting availability",
                }[mode].format(x=component)
                action = constraint + ". " + action
            r.update(
                resolution_steps=[action, verify, check],
                verification_basis="CU-5 simulated service check",
                outcome=verify + ". " + check,
            )
            events[-2]["body"] = action
            events.insert(-1, event(-1, "comment", check))
        else:
            _, label, reason = OUTCOMES[kind]
            h.update(summary=label + " · " + reason)
            events = events[:-3]
            if kind in ("not_reproduced", "self_recovered", "unknown_cause"):
                events = [
                    e
                    for e in events
                    if not e["body"].startswith(
                        (
                            "Resolved provisionally",
                            "Reopened",
                            "Unsuccessful",
                            "Temporary arrangement",
                        )
                    )
                ]
                h.update(
                    misdiagnosis=False, reopened=False, partial=False, interim=None
                )
                r.update(
                    failed_attempts=[],
                    root_cause="Unconfirmed",
                    diagnostic_steps=[r["diagnostic_steps"][0]],
                    resolution_steps=[],
                    prevention_steps=[],
                    outcome=reason,
                    verified=False,
                    verification_basis=None,
                )
                events.append(event(-2, "comment", reason))
                events.append(
                    event(
                        0,
                        "status",
                        "Resolved administratively · "
                        + label
                        + " · No verified repair",
                    )
                )
            else:
                if kind == "workaround_only" and not h["partial"]:
                    events.append(
                        event(-2, "comment", "Temporary arrangement · " + h["interim"])
                    )
                    h["partial"] = True
                ticket.update(status="Investigating", resolved_at=None)
                events.append(event(0, "status", h["summary"]))
        timeline.extend(events)
        if kind not in PENDING:
            resolutions.append(r)
    data.update(resolutions=resolutions, timeline=timeline)
    return data


def validate(data):
    source = incident_history.build()
    by = defaultdict(list)
    for e in data["timeline"]:
        by[e["incident_id"]].append(e)
    res = {r["incident_id"]: r for r in data["resolutions"]}
    counts = Counter(h["disposition"] for h in data["context"])
    assert counts == {"confirmed": 2130, **{k: v[0] for k, v in OUTCOMES.items()}}
    assert len(res) == len(data["resolutions"]) == 2280
    assert len(by) == len(set(t["incident_id"] for t in data["incidents"])) == 2400
    for t, h, prior in zip(
        data["incidents"], data["context"], source["incidents"], strict=True
    ):
        k = t["incident_id"]
        r = res.get(k)
        kind = h["disposition"]
        assert k == h["incident_id"] and all(
            t[f] == prior[f]
            for f in (
                "description",
                "title",
                "symptoms",
                "location",
                "room",
                "department",
                "affected_system",
            )
        )
        times = [datetime.fromisoformat(e["created_at"]) for e in by[k]]
        assert times == sorted(times) and times[0].isoformat() == t["reported_at"]
        assert (
            bool(r)
            == bool(t["resolved_at"])
            == (t["status"] == "Resolved")
            == (kind not in PENDING)
        )
        if r:
            assert (
                times[-1].isoformat() == t["resolved_at"]
                and (times[-1] - times[0]).total_seconds()
                == r["resolution_time_minutes"] * 60
            )
            assert r["verified"] == bool(r["resolution_steps"]) == (kind == "confirmed")
    assert (
        len(set(tuple(r["resolution_steps"]) for r in res.values() if r["verified"]))
        > 500
    )
    return counts


def export():
    data = build()
    print(validate(data))
    for name, rows in data.items():
        (ROOT / (name + ".json")).write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8"
        )
        with (ROOT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            for r in rows:
                w.writerow(
                    {
                        k: (
                            json.dumps(v, ensure_ascii=False)
                            if isinstance(v, list)
                            else v
                        )
                        for k, v in r.items()
                    }
                )
    print(
        len(data["timeline"]),
        len(
            {tuple(r["resolution_steps"]) for r in data["resolutions"] if r["verified"]}
        ),
    )
