"""Versioned synthetic campus case evidence, separate from report statistics."""

import csv
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from data.campus import SPACES
from scripts.generate_campus import load, IST
from app.retrieval.model import MODEL, embed

ROOT = Path(__file__).resolve().parent
EDITION = "CU-3.0"


def rows(name):
    with (ROOT / (name + ".psv")).open(encoding="utf8", newline="") as stream:
        data = list(csv.DictReader(stream, delimiter="|"))
    if any(None in r or None in r.values() for r in data):
        raise ValueError(name)
    return data


TRIAGE = {r["service"]: r for r in rows("triage")}
BASE = {r["key"]: r for r in rows("base")}
EXTRA = rows("extension")
DIRECTORY = {s.service: s for s in load()}
SERVICES = {k: r["service"] for k, r in BASE.items()}
SERVICES.update({f"X{i:02}": r["service"] for i, r in enumerate(EXTRA, 1)})


def build():
    events = []

    def append(branch, r, site, impact):
        service = SERVICES[branch]
        scenario = DIRECTORY[service]
        if site not in scenario.sites:
            raise ValueError(service)
        place = SPACES[site]
        n = len(events)
        start = datetime(2026, 1, 8, 9, 0, tzinfo=IST) + timedelta(
            days=n * 3, minutes=(n * 47) % 410
        )
        if branch == "H2":
            start = start.replace(hour=20)
        if branch == "U1":
            start = start.replace(hour=14)
        minutes = int(r["minutes"])
        end = start + timedelta(minutes=minutes)
        event = dict(
            id=f"CU3-{n + 1:03}",
            branch=branch,
            service=service,
            location=place["location"],
            room=place["room"],
            department=place["department"],
            category=scenario.category,
            reported_at=start.isoformat(),
            resolved_at=end.isoformat(),
            minutes=minutes,
            impact=impact,
            severity={"single": "Medium", "group": "High", "deadline": "Critical"}[
                impact
            ],
            is_synthetic=True,
        )
        for k in (
            "report",
            "observation",
            "check",
            "finding",
            "attempt",
            "attempt_result",
            "action",
            "verification",
            "prevention",
        ):
            event[k] = r[k].strip()
        if (
            minutes <= 0
            or not all(v for k, v in event.items() if k != "attempt")
            or event["attempt_result"] not in {"partial", "failed", "none_recorded"}
            or bool(event["attempt"]) != (event["attempt_result"] != "none_recorded")
        ):
            raise ValueError(event["id"])
        if event["finding"].rstrip(".").lower() in document(event).lower():
            raise ValueError("Answer in report")
        events.append(event)

    for key, r in BASE.items():
        append(
            key,
            r,
            int(r["site"]),
            "group" if key in ("F2", "A2", "H1", "H2", "H4", "U1", "U4") else "single",
        )
    for n, r in enumerate(rows("events")):
        k = r["cause"]
        sites = DIRECTORY[SERVICES[k]].sites
        append(k, {**BASE[k], **r}, sites[n % len(sites)], r["impact"])
    for n, r in enumerate(EXTRA, 1):
        s = DIRECTORY[r["service"]]
        append(
            f"X{n:02}",
            dict(r, attempt="", attempt_result="none_recorded"),
            s.sites[0],
            "single",
        )
    if (
        len(events) != 106
        or len({x["report"] for x in events}) != 106
        or set(SERVICES.values()) != set(DIRECTORY)
    ):
        raise ValueError("Coverage")
    return events


def document(event):
    return event["report"] + " " + event["observation"]


def install(db):
    data = build()
    digest = hashlib.sha256(
        json.dumps([MODEL, data, TRIAGE], sort_keys=True).encode()
    ).hexdigest()
    db.execute(
        (ROOT.parents[1] / "migrations" / "008_casebook.sql").read_text(encoding="utf8")
    )
    db.execute("select pg_advisory_xact_lock(8032261)")
    existing = db.execute(
        "select digest from ii_case_editions where edition=%s", (EDITION,)
    ).fetchone()
    if existing and existing[0] != digest:
        raise ValueError("Edition changed. Allocate a new version.")
    if not existing:
        vecs = [
            v
            for i in range(0, len(data), 16)
            for v in embed([document(e) for e in data[i : i + 16]])
        ]
        db.execute(
            "insert into ii_case_editions(edition,digest,count) values(%s,%s,%s)",
            (EDITION, digest, len(data)),
        )
        with db.cursor() as cur:
            cur.executemany(
                "insert into ii_case_events values(%s,%s,%s,%s,%s::jsonb,%s,%s,%s::extensions.vector)",
                [
                    (
                        EDITION,
                        e["id"],
                        e["service"],
                        e["branch"],
                        json.dumps(e),
                        document(e),
                        MODEL,
                        json.dumps(v),
                    )
                    for e, v in zip(data, vecs, strict=True)
                ],
            )
    saved = db.execute(
        "select record,document,model from ii_case_events where edition=%s order by event_id",
        (EDITION,),
    ).fetchall()
    if [(e, document(e), MODEL) for e in data] != saved:
        raise ValueError("Edition mismatch")
    print("Verified", EDITION, len(saved), "events", digest[:12])


def switch(db, enabled):
    if enabled:
        install(db)
    if (
        db.execute(
            "update ii_case_editions set enabled=%s where edition=%s",
            (enabled, EDITION),
        ).rowcount
        != 1
    ):
        raise ValueError("Edition unavailable")
    print(EDITION, "enabled" if enabled else "disabled")
