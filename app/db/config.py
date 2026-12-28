import os
import json
from urllib.parse import urlsplit
from pathlib import Path
import psycopg
from dotenv import load_dotenv

root = Path(__file__).resolve().parents[2]
load_dotenv(root / ".env")


def read(name):
    return json.loads((root / (name + ".json")).read_text(encoding="utf8"))


def check():
    db = os.environ["DATABASE_URL"]
    u = urlsplit(db)
    ref = urlsplit(os.environ["SUPABASE_URL"]).hostname.split(".")[0]
    if not (
        u.hostname == "db." + ref + ".supabase.co"
        or (
            u.hostname.endswith(".pooler.supabase.com")
            and u.username == "postgres." + ref
        )
    ):
        raise ValueError("target")
    from urllib.parse import unquote

    return dict(
        host=u.hostname,
        dbname="postgres",
        user=u.username,
        password=unquote(u.password),
        port=u.port,
        sslmode="require",
        connect_timeout=10,
        prepare_threshold=None,
    )
