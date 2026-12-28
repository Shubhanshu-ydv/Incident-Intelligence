"""Independent checks before a recommendation can enter the transcript."""

import re
from collections import Counter
from decimal import Decimal
from psycopg.types.json import Jsonb


def current_sources(p, refs):
    wanted = set(refs) | set(p.matched)
    if p.active:
        wanted.add(p.active)
    return {k: v for k, v in p._versions.items() if k in wanted}


def audit_sample(db, p, meta, result):
    """Independently verify the authorized timing population and evidence IDs."""

    text, refs, provider = result
    ids = p.matched
    versions = current_sources(p, refs)
    rows = db.execute(
        """with expected as (
            select key as id,value as version from jsonb_each_text(%s::jsonb)
        ), confirmed as (
            select i.incident_id as id from expected x join incidents i on x.id=i.incident_id
            left join resolutions r on i.incident_id=r.incident_id and r.verified and i.status='Resolved'
            where case when position('/' in x.version)>0 then i.xmin::text||'/'||r.xmin::text
                       else i.xmin::text end = x.version
            union all
            select sop_id from expected x join sops s on s.sop_id=x.id and s.xmin::text=x.version
        )
        select i.incident_id,coalesce(h.episode,i.incident_id) event,r.root_cause,
        round(avg(r.resolution_time_minutes) over(),2) minutes from incidents i join resolutions r using(incident_id)
        left join ii_history_context h using(incident_id) where i.incident_id=any(%s) and i.status='Resolved' and r.verified
        and (select count(*) from expected)=(select count(*) from confirmed)""",
        (Jsonb(versions), ids),
    ).fetchall()
    recorded = {r["incident_id"] for r in rows}
    cited = set(re.findall(r"\b(?:LIVE|HIST|INC|SOP)-[A-Z0-9]+\b", text))
    valid = (
        bool(ids)
        and recorded == set(ids)
        and recorded <= set(refs)
        and (
            not p._versions
            or (set(refs) | ({p.active} if p.active else set())) <= set(versions)
        )
        and len(recorded) == len(ids)
        and cited <= set(refs) | {p.active}
    )
    if p.focus != "evidence":
        valid = valid and len({r["event"] for r in rows}) == len(ids)
    means = re.findall(
        r"Average resolution time across (\d+) (?:similar )?verified cases? · (\d+(?:\.\d+)?) minutes",
        text,
    )
    if means:
        valid = (
            valid
            and bool(rows)
            and all(
                int(n) == len(ids) and Decimal(x) == rows[0]["minutes"]
                for n, x in means
            )
        )
    if not valid:
        for key in (
            "matches",
            "selection",
            "table",
            "bars",
            "composed",
            "bounded",
            "support",
            "note_keys",
        ):
            meta.pop(key, None)
        meta["verification_failed"] = True
        p.matched = []
        meta["steps"].append("Evidence changed or did not reconcile")
        return (
            "I could not verify this selection. Please repeat the investigation.",
            [],
            None,
        )
    if versions:
        meta["steps"].append("Rechecked the authorized versions of all cited records")
    distribution = Counter(r["root_cause"] for r in rows)
    support = max(distribution.values())
    confidence = (
        "conflicting"
        if len(distribution) > 1
        else "limited"
        if support < 3
        else "consistent"
    )
    meta["support"] = dict(events=len(rows), agree=support, assessment=confidence)
    meta["steps"].append(
        f"Verified {len(rows)} distinct events · {support} support the most frequent cause · {confidence} evidence"
    )
    return result
