"""Aggregate release checks under the same row visibility used by the API."""

import json

from psycopg.rows import dict_row
from app.retrieval.model import MODEL

# Each edition is immutable. These are release invariants, never answer data.
EXPECTED_HISTORY = {"CU-2.1": 1000, "CU-4.0": 2400, "CU-5.0": 2400}


def readiness(db):
    row = db.execute(
        """
    with release as (select edition from ii_history_release),
    documents as (
        select incident_id as source, 'incidents' as kind, history_edition is not null as historical
        from incidents where is_synthetic and (history_edition is null or history_edition=(select edition from release))
        union all
        select sop_id,'sops',false from sops where is_synthetic
    )
    select (select edition from release) edition, count(*) filter(where historical) total,
      count(*) documents,
      count(*) filter(where j.embedding is null or j.model is distinct from %s
        or j.kind is distinct from d.kind) missing
    from documents d left join jobs j using(source)
    """,
        (MODEL,),
    ).fetchone()
    row["status"] = (
        "incomplete"
        if row["total"] != EXPECTED_HISTORY.get(row["edition"])
        else "indexing"
        if row["missing"]
        else "ready"
    )
    return row


def audit(db):
    """Run only as ii_api. Reports counts, never raw questions or user details."""
    if db.execute("select current_user as name").fetchone()["name"] != "ii_api":
        raise ValueError("Use the restricted API role for corpus checks")
    state = readiness(db)
    counts = db.execute("""
      select count(*) history, count(*) filter(where i.status='Resolved') resolved,
        count(*) filter(where r.verified) verified,
        count(distinct h.episode) filter(where r.verified) events,
        count(*) filter(where i.history_edition<>(select edition from ii_history_release)) leaked_history,
        count(*) filter(where i.history_edition='CU-5.0' and (
           h.disposition is null or h.episode is null or
           (h.disposition='confirmed') is distinct from coalesce(r.verified,false))) inconsistent_outcomes,
        count(*) filter(where r.verified and (i.status<>'Resolved'
           or i.is_synthetic is distinct from r.is_synthetic
           or r.resolution_time_minutes is distinct from round(extract(epoch from (i.resolved_at-i.reported_at))/60)::int
           or btrim(r.root_cause)='' or coalesce(btrim(r.resolution_steps[1]),'')=''
           or coalesce(btrim(r.verification_basis),'')='')) invalid_resolutions
      from incidents i left join ii_history_context h using(incident_id)
      left join resolutions r using(incident_id)
      where i.history_edition is not null""").fetchone()
    stale = db.execute("""
      with documents as (
        select incident_id as source,concat_ws('. ',title,array_to_string(symptoms,'. '),description) content
        from incidents where is_synthetic
        union all select sop_id,concat_ws('. ',title,applicability) from sops where is_synthetic
      )
      select count(*) stale from documents d left join jobs j using(source)
      where d.content is distinct from j.content or extensions.vector_norm(j.embedding) <= 0
    """).fetchone()
    ok = (
        state["status"] == "ready"
        and counts["history"] == state["total"]
        and not any(
            [
                counts["leaked_history"],
                counts["inconsistent_outcomes"],
                counts["invalid_resolutions"],
                stale["stale"],
            ]
        )
    )
    return dict(**state, **counts, **stale, passed=ok)


if __name__ == "__main__":
    from app.db.config import psycopg, check

    with psycopg.connect(**check(), row_factory=dict_row) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        db.execute("set local statement_timeout='12s'")
        report = audit(db)
        print(json.dumps(report, indent=2))
        if not report["passed"]:
            raise SystemExit(1)
