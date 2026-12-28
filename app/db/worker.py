import json
import logging
import time
import psycopg
from psycopg.rows import dict_row
from app.db.config import check
from app.retrieval.model import embed, MODEL


def drain(stop=None):
    with psycopg.connect(**check(), row_factory=dict_row, autocommit=True) as db:
        while stop is None or not stop.is_set():
            batch = db.execute(
                """update jobs set due=now()+interval '3 minutes',attempts=attempts+1
             where source in (select source from jobs
               where due<=now() and (embedding is null or model is distinct from %s)
               order by due,source limit 32 for update skip locked)
             returning source,content,version""",
                (MODEL,),
            ).fetchall()
            if not batch:
                return
            vectors = embed([b["content"] for b in batch])
            payload = [
                dict(source=b["source"], version=str(b["version"]), v=v)
                for b, v in zip(batch, vectors)
            ]
            db.execute(
                """update jobs j set model=%s,embedding=x.v::extensions.vector
             from jsonb_to_recordset(%s::jsonb) x(source text,version uuid,v text)
             where j.source=x.source and j.version=x.version""",
                (MODEL, json.dumps(payload)),
            )


def run(stop):
    while not stop.is_set():
        try:
            drain(stop)
        except Exception as e:
            logging.warning("Embedding retry: %s", type(e).__name__)
        stop.wait(30)


if __name__ == "__main__":
    try:
        drain()
    except Exception as e:
        print(type(e).__name__, getattr(e, "sqlstate", None))
        raise SystemExit(1)
