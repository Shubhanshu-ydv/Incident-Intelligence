"""Run the real schema and tests against a disposable loopback pgvector instance only."""

import os
import sys
import unittest
from unittest.mock import patch

import psycopg


def local_connection():
    return dict(
        host="127.0.0.1",
        port=int(os.environ["PGPORT"]),
        user="postgres",
        password=os.environ["PGPASSWORD"],
        dbname="incidentatlas_test",
        connect_timeout=5,
        prepare_threshold=None,
    )


def install():
    from scripts.setup_db import main
    from app.db.worker import drain

    # Emulate only the small part of Supabase Auth used by SQL policies.
    # Deliberately fail on an existing installation. Never drop existing objects.
    with psycopg.connect(**local_connection()) as db:
        db.execute("""
            create role anon nologin;
            create role authenticated nologin;
            create schema extensions;
            create schema auth;
            create table auth.users(id uuid primary key, email text);
            create function auth.uid() returns uuid language sql stable as $$
                select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid
            $$;
        """)
    main("apply")
    drain()


def run(command):
    if command == "install":
        install()
    elif command == "test":
        suite = unittest.defaultTestLoader.discover("tests")
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if not result.wasSuccessful() or result.skipped:
            raise SystemExit("Local database suite failed or skipped checks")
        from tests.test_live import run_checks
        from psycopg.rows import dict_row

        with psycopg.connect(**local_connection(), row_factory=dict_row) as db:
            try:
                run_checks(db)
            finally:
                db.rollback()
    else:
        raise SystemExit("Usage: python -m tests.local_db install|test")


if __name__ == "__main__":
    os.environ.update(
        ATLAS_LOCAL_TEST="1",
        CAMPUS_TEST_DB="1",
        ENABLE_FREE_LLM="false",
        SUPABASE_URL="https://testfixture.supabase.co",
        SUPABASE_PUBLISHABLE_KEY="sb_publishable_fixture",
        WEB_ORIGIN="http://localhost:5173",
        CAMPUS_TEST_PROVIDERS="",
        II_RERANK="true",
    )
    # Bind before importing any application modules that capture check().
    with patch("app.db.config.check", local_connection):
        run(sys.argv[1] if len(sys.argv) == 2 else "")
