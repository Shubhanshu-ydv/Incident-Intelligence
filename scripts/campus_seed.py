"""Load and validate the generated campus fixtures for a new installation."""

from psycopg import sql
import json
from data.campus import BASE, OUT, prepare, enforce

TABLES = {
    "categories": ("incident_categories", "category"),
    "incidents": ("incidents", "incident_id"),
    "resolutions": ("incident_resolutions", "resolution_id"),
    "sops": ("standard_operating_procedures", "sop_id"),
}


def load(folder, name):
    return json.loads((folder / (name + ".json")).read_text(encoding="utf8"))


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def compare(c, table, rows):
    if not rows:
        return
    columns = [k for k in rows[0] if k != "embedding_text"]
    names = sql.SQL(",").join(map(sql.Identifier, columns))
    statement = sql.SQL("""select count(*) from (
       select {cols} from jsonb_populate_recordset(null::{tab},%s::jsonb)
       except all select {cols} from {tab}) mismatch""").format(
        cols=names, tab=sql.Identifier(table)
    )
    require(
        c.execute(statement, (json.dumps(rows),)).fetchone()[0] == 0,
        "Unexpected changes in " + table,
    )


def seed(c):
    data = {t: load(OUT, name) for t, (name, _) in TABLES.items()}
    prepare(c)
    c.execute(
        (BASE.parent / "migrations" / "004_university.sql").read_text(
            encoding="utf-8-sig"
        )
    )
    for table, (_, key) in TABLES.items():
        rows = data[table]
        cols = list(rows[0])
        trusted = {
            x[0]
            for x in c.execute(
                "select column_name from information_schema.columns where table_schema='public' and table_name=%s",
                (table,),
            )
        }
        require(set(cols) <= trusted, "Unknown columns")
        names = sql.SQL(",").join(map(sql.Identifier, cols))
        statement = sql.SQL(
            """insert into {tab} ({cols}) select {cols} from jsonb_populate_recordset(null::{tab},%s::jsonb)
         on conflict ({key}) do nothing"""
        ).format(
            tab=sql.Identifier(table),
            cols=names,
            key=sql.Identifier(key),
        )
        print(table, c.execute(statement, (json.dumps(rows),)).rowcount, flush=True)
    enforce(c)
    print("University seed validated")
