"""Atomic stage, preview, switch and rollback. No deletes or ID reuse."""

import sys
import json
import hashlib
from pathlib import Path
from data.incident_history import build, validate, ROOT
from app.retrieval.model import MODEL, embed
from app.db.config import check, psycopg, read
from scripts.campus_seed import compare


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def stamp(data):
    return hashlib.sha256(
        json.dumps([MODEL, data], sort_keys=True).encode()
    ).hexdigest()


def vectors(rows):
    path = Path(".model/v4.json")
    if path.exists():
        model, cache = json.loads(path.read_text(encoding="utf8"))
    else:
        model, cache = MODEL, {}
    for i in range(0, len(rows), 32):
        part = rows[i : i + 32]
        docs = [". ".join([r["title"], *r["symptoms"], r["description"]]) for r in part]
        if model != MODEL or any(
            cache.get(r["incident_id"], [None])[0] != d for r, d in zip(part, docs)
        ):
            for r, d, v in zip(part, docs, embed(docs), strict=True):
                cache[r["incident_id"]] = [d, v]
    return cache


def stage():
    data = build()
    validate(data)
    cache = vectors(data["incidents"])
    with psycopg.connect(**check()) as db:
        db.execute("set local lock_timeout='8s'")
        db.execute("select pg_advisory_xact_lock(4012026)")
        db.execute(
            (ROOT.parents[1] / "migrations" / "009_history.sql").read_text(
                encoding="utf-8-sig"
            )
        )
        prior = db.execute(
            "select digest from ii_history_release for update"
        ).fetchone()[0]
        if prior:
            require(prior == stamp(data), "Use a new edition ID")
            return
        old = [
            i for i in read("data/campus_data/incidents") if i["status"] == "Resolved"
        ]
        compare(db, "incidents", old)
        compare(db, "resolutions", read("data/campus_data/incident_resolutions"))
        ids = [r["incident_id"] for r in old]
        require(
            not db.execute(
                "select 1 from timeline where incident_id=any(%s) limit 1", (ids,)
            ).fetchone(),
            "Existing timeline requires review",
        )
        require(
            db.execute(
                "update incidents set history_edition='CU-2.1' where incident_id=any(%s) and is_synthetic and reporter is null and assigned is null",
                (ids,),
            ).rowcount
            == 1000,
            "Changed historical records",
        )
        for r in data["incidents"]:
            r["history_edition"] = "CU-4.0"
        for name, table in [
            ("incidents", "incidents"),
            ("resolutions", "resolutions"),
            ("context", "ii_history_context"),
            ("timeline", "timeline"),
        ]:
            rows = data[name]
            columns = ",".join(rows[0])
            db.execute(
                f"insert into {table} ({columns}) select {columns} from jsonb_populate_recordset(null::{table},%s::jsonb)",
                (json.dumps(rows),),
            )
            print("Staged", table, len(rows), flush=True)
        db.execute(
            "create temporary table vector_stage(k text,doc text,v extensions.vector(384)) on commit drop"
        )
        with db.cursor().copy("copy vector_stage from stdin") as writer:
            for r in data["incidents"]:
                k = r["incident_id"]
                doc, vec = cache[k]
                writer.write_row((k, doc, json.dumps(vec, separators=(",", ":"))))
                del r["history_edition"]
        count = db.execute(
            "update jobs j set embedding=s.v,model=%s from vector_stage s where j.source=s.k and j.content=s.doc",
            (MODEL,),
        ).rowcount
        require(count == 2400, "Index text mismatch")
        db.execute("update ii_history_release set digest=%s", (stamp(data),))
        print("Indexed", count, flush=True)


def switch(db, edition):
    db.execute("set local lock_timeout='8s'")
    db.execute("select pg_advisory_xact_lock(4012026)")
    d = build()
    require(
        db.execute("select digest from ii_history_release for update").fetchone()[0]
        == stamp(d),
        "Release checksum",
    )
    compare(db, "incidents", d["incidents"])
    compare(db, "resolutions", d["resolutions"])
    compare(db, "ii_history_context", d["context"])
    compare(db, "timeline", d["timeline"])
    count = db.execute(
        """select count(*) from incidents i join jobs j on j.source=i.incident_id where history_edition='CU-4.0'
        and j.model=%s and embedding is not null and j.content=concat_ws('. ',title,array_to_string(symptoms,'. '),description)""",
        (MODEL,),
    ).fetchone()[0]
    require(count == 2400, "Missing index entries")
    db.execute("update ii_history_release set edition=%s", (edition,))
    db.execute(
        "alter table sessions alter column corpus set default 'CU-4.0'"
        if edition == "CU-4.0"
        else "alter table sessions alter column corpus set default 'CU-2.1'"
    )
    db.execute("set local role ii_api")
    n = db.execute(
        "select count(*) from incidents where is_synthetic and status='Resolved'"
    ).fetchone()[0]
    require(n == (2400 if edition == "CU-4.0" else 1000), "Visibility mismatch")
    db.execute("reset role")
    print(edition, n, "visible histories")


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "stage":
        stage()
    elif action in ("enable", "rollback", "rehearse"):
        with psycopg.connect(**check()) as db:
            switch(db, "CU-2.1" if action == "rollback" else "CU-4.0")
            if action == "rehearse":
                switch(db, "CU-2.1")
                db.rollback()
    else:
        raise SystemExit("Choose stage, rehearse, enable or rollback")
