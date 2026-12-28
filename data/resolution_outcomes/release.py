"""Preserve CU-4 and copy only vectors with identical indexed text and model."""

import json
import sys
from data.incident_history.release import stamp, require, compare, MODEL, psycopg, check
from data.resolution_outcomes import build, validate, ROOT

TABLES = {
    "incidents": "incidents",
    "resolutions": "resolutions",
    "context": "ii_history_context",
    "timeline": "timeline",
}


def lock(db):
    db.execute("set local lock_timeout='8s'")
    db.execute("select pg_advisory_xact_lock(4012026)")


def stage():
    data = build()
    validate(data)
    digest = stamp(data)
    for name, rows in data.items():
        require(
            json.loads((ROOT / (name + ".json")).read_text(encoding="utf8")) == rows,
            "Export mismatch",
        )
    with psycopg.connect(**check()) as db:
        lock(db)
        db.execute(
            (ROOT.parents[1] / "migrations" / "010_outcomes.sql").read_text(
                encoding="utf-8-sig"
            )
        )
        edition, prior = db.execute(
            "select edition,digest5 from ii_history_release for update"
        ).fetchone()
        if prior:
            require(prior == digest, "Changed snapshot requires a new edition")
            return
        require(edition == "CU-4.0", "Expected CU-4.0")
        for r in data["incidents"]:
            r["history_edition"] = "CU-5.0"
        for name, table in TABLES.items():
            rows = data[name]
            fields = ",".join(rows[0])
            db.execute(
                f"insert into {table} ({fields}) select {fields} from jsonb_populate_recordset(null::{table},%s::jsonb)",
                (json.dumps(rows),),
            )
            print(table, len(rows), flush=True)
        n = db.execute(
            """update jobs j set embedding=prior.embedding,model=prior.model
           from incidents i join jobs prior on prior.source='HIST-'||(case when i.incident_id ~ '^HIST-[0-9]{4}$' then substring(i.incident_id from 6)::int-2400 end)::text
           where i.history_edition='CU-5.0' and i.incident_id=j.source and prior.content=j.content
           and prior.model=%s and prior.embedding is not null""",
            (MODEL,),
        ).rowcount
        require(n == 2400, "CU-4 input changed or not indexed")
        db.execute("update ii_history_release set digest5=%s", (digest,))
        print("Vector matches", n)


def switch(db, edition):
    lock(db)
    require(edition in ("CU-5.0", "CU-4.0"), "Unknown release")
    if edition == "CU-5.0":
        data = build()
        validate(data)
        require(
            db.execute("select digest5 from ii_history_release for update").fetchone()[
                0
            ]
            == stamp(data),
            "Checksum mismatch",
        )
        for name, table in TABLES.items():
            compare(db, table, data[name])
    db.execute("update ii_history_release set edition=%s", (edition,))
    db.execute(
        "alter table sessions alter column corpus set default 'CU-5.0'"
        if edition == "CU-5.0"
        else "alter table sessions alter column corpus set default 'CU-4.0'"
    )
    require(
        db.execute(
            "select count(*) from resolutions join incidents using(incident_id) where history_edition=%s",
            (edition,),
        ).fetchone()[0]
        == (2280 if edition == "CU-5.0" else 2400),
        "Missing closures",
    )
    db.execute("set local role ii_api")
    row = db.execute(
        """select count(*),count(r.incident_id),count(*) filter(where r.verified),count(j.embedding)
        from incidents i left join resolutions r using(incident_id) left join jobs j on j.source=i.incident_id and j.model=%s
        where history_edition is not null""",
        (MODEL,),
    ).fetchone()
    require(
        row
        == (
            (2400, 2130, 2130, 2400)
            if edition == "CU-5.0"
            else (2400, 2400, 2400, 2400)
        ),
        str(row),
    )
    db.execute("reset role")
    print(edition, row, flush=True)


def main(action):
    if action == "stage":
        return stage()
    require(action in ("enable", "rollback", "rehearse"), "Unknown action")
    with psycopg.connect(**check()) as db:
        switch(db, "CU-4.0" if action == "rollback" else "CU-5.0")
        if action == "rehearse":
            switch(db, "CU-4.0")
            db.rollback()


if __name__ == "__main__":
    main(sys.argv[1])
