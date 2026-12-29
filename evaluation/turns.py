"""Replay fixed synthetic conversation turns against the isolated database."""

import argparse
import json
import os
from pathlib import Path
import random
from time import sleep, perf_counter
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from tests.local_db import local_connection

ROOT = Path(__file__).parent


def cases(suite="turns"):
    group = ""
    rows = []
    n = 0
    for line in (ROOT / f"{suite}.psv").read_text(encoding="utf8").splitlines():
        if line.startswith("["):
            group = line[1:-1]
            n = 0
            continue
        check, question = line.split("|")
        n += 1
        thread = (n - 1) // 3 if group == "dialogue" else n - 1
        rows.append(
            dict(
                id=len(rows) + 1,
                group=group,
                thread=f"{group}-{thread + 1}",
                check=check,
                question=question,
            )
        )
    return rows


def replay(live=False, suite="turns"):
    # Force the disposable loopback target even if a production URL is configured.
    from app.db import config

    config.check = local_connection
    os.environ["ENABLE_FREE_LLM"] = "true" if live else "false"
    if live and not any(
        os.getenv(k + "_API_KEY") for k in ("GROQ", "GEMINI", "OPENROUTER")
    ):
        raise SystemExit("A configured free provider is required for --live")
    from app.assistant.assistant_service import run_turn
    from app.llm import providers

    threads = {}
    for item in cases(suite):
        threads.setdefault(item["thread"], []).append(item)
    groups = list(threads.values())
    random.Random(42).shuffle(groups)
    prefix = "release-" if suite == "release" else ""
    path = ROOT / (prefix + ("live.json" if live else "offline.json"))
    with (
        psycopg.connect(
            **local_connection(), autocommit=True, row_factory=dict_row
        ) as db,
        path.open("w", encoding="utf8") as out,
    ):
        if db.execute(
            "select count(*) as n from incidents where not is_synthetic"
        ).fetchone()["n"]:
            raise SystemExit("Only use a clean, synthetic database")
        actor = str(uuid4())
        n = 0
        for group in groups:
            active, history = None, []
            for case in group:
                with db.transaction(force_rollback=True):
                    db.execute(
                        "insert into auth.users(id,email) values (%s,%s)",
                        (actor, actor + "@example.invalid"),
                    )
                    db.execute("set local time zone 'Asia/Kolkata'")
                    db.execute(
                        "select set_config('request.jwt.claim.sub',%s,true)", (actor,)
                    )
                    db.execute("set local role ii_api")
                    start = perf_counter()
                    p, m, answer, refs, writer = run_turn(
                        db, case["question"], active, history
                    )
                    ms = round(1000 * (perf_counter() - start))
                    db.execute("reset role")
                    calls = db.execute(
                        "select provider,status,tokens from usage_log where actor=%s",
                        (actor,),
                    ).fetchall()
                    record = dict(
                        **case,
                        mode=m["planning_mode"],
                        planner=m["planner"],
                        attempts=m["planning_attempts"],
                        generation=m.get("generation_attempts", []),
                        active=p.active,
                        route=p.route,
                        intent=m.get("intent"),
                        answer=answer,
                        refs=refs,
                        writer=writer,
                        table=m.get("table"),
                        ms=ms,
                        calls=calls,
                    )
                    print(json.dumps(record, ensure_ascii=False), file=out, flush=True)
                    active = p.active
                    history.insert(0, m)
                n += 1
                print(n, case["id"], m["planning_mode"], ms, flush=True)
                if (
                    live
                    and any(a["result"] != "quota" for a in m["planning_attempts"])
                    and sum(providers.limits.values())
                    < sum(c[3] for c in providers.config)
                ):
                    interval = 16 if suite == "release" else 4
                    sleep(max(0, interval - ms / 1000))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Send synthetic queries to configured providers",
    )
    parser.add_argument("--suite", choices=["turns", "release"], default="turns")
    args = parser.parse_args()
    replay(args.live, args.suite)
