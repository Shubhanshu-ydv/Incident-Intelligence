"""Exercise the built frontend, API and pgvector database together on loopback."""

import json
import os
from pathlib import Path
import socket
import subprocess
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
import uvicorn

from tests.local_db import local_connection


def journey():
    os.environ.update(
        ENABLE_FREE_LLM="false",
        SUPABASE_URL="https://fixture.supabase.co",
        SUPABASE_PUBLISHABLE_KEY="sb_publishable_fixture",
        WEB_ORIGIN="http://127.0.0.1:58452",
        II_SYNTHETIC_GUIDANCE="true",
    )
    from app.api import server

    # A previously imported application must not point at an external database.
    if server.check() != local_connection():
        raise RuntimeError("Run as a standalone module on the isolated database")
    roles = ("User", "Admin", "Analyst")
    users = {
        role: dict(
            id=str(uuid4()),
            email=role.lower() + "@example.invalid",
            session=str(uuid4()),
        )
        for role in roles
    }

    def verify(url, *, headers):
        assert url == "https://fixture.supabase.co/auth/v1/user"
        user = next(
            (
                u
                for u in users.values()
                if headers["Authorization"] == "Bearer " + u["session"]
            ),
            None,
        )
        return (
            httpx.Response(200, json={"id": user["id"]})
            if user
            else httpx.Response(401)
        )

    with psycopg.connect(**local_connection()) as db:
        if db.execute(
            "select exists(select from auth.users) or exists(select from incidents where not is_synthetic)"
        ).fetchone()[0]:
            raise RuntimeError("The browser suite requires a clean disposable database")
        for role, user in users.items():
            db.execute(
                "insert into auth.users(id,email) values (%s,%s)",
                (user["id"], user["email"]),
            )
            db.execute("update ii_profiles set role=%s where id=%s", (role, user["id"]))
        title, description = db.execute(
            "select title,description from incidents where incident_id='LIVE-008'"
        ).fetchone()

    try:
        with (
            socket.socket() as sock,
            patch.object(server.client, "get", side_effect=verify),
        ):
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            api = uvicorn.Server(uvicorn.Config(server.app, log_level="error"))
            thread = threading.Thread(
                target=api.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            try:
                for _ in range(120):
                    if api.started:
                        break
                    if not thread.is_alive():
                        raise RuntimeError("API stopped during startup")
                    time.sleep(0.1)
                if not api.started:
                    raise TimeoutError("API did not start")
                subprocess.run(
                    ["node", "journey.mjs"],
                    cwd=Path(__file__).parents[1] / "web",
                    input=json.dumps(
                        dict(users=users, title=title, desc=description, port=port)
                    ),
                    text=True,
                    check=True,
                    timeout=200,
                )
            finally:
                api.should_exit = True
                thread.join(15)
    finally:
        with psycopg.connect(**local_connection()) as db:
            ids = [u["id"] for u in users.values()]
            for table, key in (
                ("sessions", "owner"),
                ("incidents", "reporter"),
                ("audit", "actor"),
                ("usage_log", "actor"),
                ("auth.users", "id"),
            ):
                db.execute(f"delete from {table} where {key}=any(%s::uuid[])", (ids,))
            assert db.execute("select count(*) from auth.users").fetchone()[0] == 0


if __name__ == "__main__":
    with patch("app.db.config.check", local_connection):
        journey()
