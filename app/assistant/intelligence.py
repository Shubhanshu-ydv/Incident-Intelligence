"""Staff review, versioned procedures, and public evidence stripped of private record links."""

import hashlib
import re
from collections import defaultdict
from datetime import timedelta
from difflib import SequenceMatcher
from fastapi import HTTPException
from data.campus import SERVICES

# Explicit hypotheses, not a claim about the university's actual network topology.
DEPENDENCIES = {
    "Campus authentication": {
        "Student Wi-Fi",
        "CUIMS sign-in",
        "Digital library",
        "Exam portal",
        "Learning platform",
    },
    "Academic roster": {
        "Course enrolment",
        "Exam results",
        "Lecture attendance",
        "Biometric attendance",
        "Admit cards",
        "Exam portal",
    },
    "Student finance": {
        "Fee reconciliation",
        "Fee concessions",
        "Education loans",
        "Scholarship portal",
    },
    "Residence records": {"Mess entitlement", "Hostel allocation", "Hostel Wi-Fi"},
}


def detect(rows):
    """Active records only, sorted newest first. Emit at most one recent cluster per key."""
    records = sorted(
        [r for r in rows if r["status"] != "Resolved"],
        key=lambda x: x["reported_at"],
        reverse=True,
    )
    result = []

    def add(kind, label, items, advice):
        ids = sorted(r["incident_id"] for r in items)
        material = [
            kind,
            label,
            *[
                f"{r['incident_id']}|{r['title']}|{r['location']}|{r['affected_system']}"
                for r in sorted(items, key=lambda x: x["incident_id"])
            ],
        ]
        fingerprint = hashlib.sha256("\n".join(material).encode()).hexdigest()
        result.append(
            dict(
                fingerprint=fingerprint,
                kind=kind,
                label=label,
                ids=ids,
                locations=sorted({r["location"] for r in items}),
                recommendation=advice,
                latest=items[0]["reported_at"],
                earliest=items[-1]["reported_at"],
            )
        )

    def window(items, minutes):
        for i, row in enumerate(items):
            start = row["reported_at"] - timedelta(minutes=minutes)
            yield [r for r in items[i:] if r["reported_at"] >= start]

    services = defaultdict(list)
    for r in records:
        services[r["affected_system"]].append(r)
    for svc, items in services.items():
        for group in window(items, 30):
            first = group[0]

            def clean(r):
                return " ".join(re.findall(r"\w+", r["title"].casefold()))

            title = clean(first)
            duplicates = [
                r
                for r in group
                if r["location"] == first["location"]
                and r["room"] == first["room"]
                and len(title) >= 12
                and SequenceMatcher(None, title, clean(r)).ratio() >= 0.85
            ]
            if len(duplicates) >= 2:
                add(
                    "Possible duplicate",
                    svc,
                    duplicates,
                    "Compare reporter details and start times before linking these tickets. Keep each report open until verified.",
                )
                break
        for group in window(items, 15):
            if len(group) >= 3:
                add(
                    "Service spike",
                    svc,
                    group,
                    "Check service health and compare affected groups. Verify whether there is a common outage before escalating.",
                )
                break
    for dependency, names in DEPENDENCIES.items():
        related = [r for r in records if r["affected_system"] in names]
        for group in window(related, 20):
            if (
                len(group) >= 3
                and (
                    len({r["location"] for r in group}) >= 2
                    or len({r["affected_system"] for r in group}) >= 3
                )
                and len({r["affected_system"] for r in group}) >= 2
            ):
                add(
                    "Shared dependency",
                    dependency,
                    group,
                    "Check the shared service and recent changes. Correlation in time does not establish a common cause.",
                )
                break
    return result


def signals(db):
    records = db.execute(
        """select incident_id,title,location,room,status,affected_system,reported_at from incidents
      where status<>'Resolved' and not is_synthetic and reported_at between now()-interval '60 minutes' and now()
      order by reported_at desc,incident_id limit 251"""
    ).fetchall()
    groups = detect(records[:250])
    decisions = db.execute(
        "select fingerprint,decision,note from ii_signals where fingerprint=any(%s)",
        ([g["fingerprint"] for g in groups],),
    ).fetchall()
    mapped = {d["fingerprint"]: d for d in decisions}
    return dict(
        checked=min(len(records), 250),
        truncated=len(records) > 250,
        items=[{**g, **mapped.get(g["fingerprint"], {})} for g in groups],
    )


def shareable(text):
    # Manual staff review is still necessary for indirect identifiers.
    return not re.search(
        r"@|https?://|\b(?:inc|live|hist)-\w+|(?:\d[ -]?){6,}|\b(?:student id|roll no|phone|password|token|address|email)\b",
        text,
        re.I,
    )


def draft(db, id, item):
    row = db.execute(
        """select i.affected_system from incidents i join resolutions r using(incident_id)
        where i.incident_id=%s and i.status='Resolved' and not i.is_synthetic and r.verified""",
        (id,),
    ).fetchone()
    if not row:
        raise HTTPException(409, "A verified non-synthetic resolution is required")
    if row["affected_system"] not in {s["name"] for s in SERVICES} or not shareable(
        " ".join([item.symptom, item.finding, item.action])
    ):
        raise HTTPException(
            422, "Use a listed service and remove identifiers before sharing"
        )
    if db.execute(
        """select 1 from ii_knowledge where service=%s
        and lower(trim(symptom))=lower(trim(%s)) and lower(trim(finding))=lower(trim(%s))
        and lower(trim(action))=lower(trim(%s)) and outcome=%s limit 1""",
        (row["affected_system"], item.symptom, item.finding, item.action, item.outcome),
    ).fetchone():
        raise HTTPException(409, "This service note already exists")
    key = db.execute(
        """insert into ii_knowledge(service,symptom,finding,action,outcome)
        values(%s,%s,%s,%s,%s) returning key""",
        (row["affected_system"], item.symptom, item.finding, item.action, item.outcome),
    ).fetchone()["key"]
    db.execute(
        "insert into ii_sources(key,source,author) values(%s,%s,current_setting('request.jwt.claim.sub')::uuid)",
        (key, id),
    )
    return key


def library(db, p):
    """Return ranked public note keys. Recheck visibility on every chat read."""
    if not p.reply or p.reply.style != "full" or not p.active:
        return []
    rows = db.execute(
        """select k.key from incidents i
        join ii_knowledge k on k.service=i.affected_system and k.synthetic=i.is_synthetic
        where i.incident_id=%s and k.published
        order by ts_rank_cd(to_tsvector('english',k.symptom),
          websearch_to_tsquery('english',regexp_replace(i.title||' '||array_to_string(i.symptoms,' '),'[^[:alnum:]]+',' OR ','g'))) desc nulls last,k.key limit 3""",
        (p.active,),
    ).fetchall()
    return [r["key"] for r in rows]


def visible_notes(db, messages):
    keys = {
        key
        for m in messages
        for key in (m.get("presentation") or {}).get("note_keys", [])
    }
    notes = {}
    if keys:
        notes = {
            r["key"]: r
            for r in db.execute(
                """select key,service,synthetic,published,symptom,outcome,finding,action
            from ii_knowledge where published and key=any(%s)""",
                (list(keys),),
            ).fetchall()
        }
    for message in messages:
        meta = message.get("presentation")
        if meta:
            meta.pop("library", None)
            if "note_keys" in meta:
                meta["library"] = [notes[k] for k in meta["note_keys"] if k in notes]
    return messages
