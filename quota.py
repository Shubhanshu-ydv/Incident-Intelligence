"""Groq quota snapshots. Only numeric counters and timestamps leave the provider layer."""

import re
import time
from collections.abc import Mapping

PRIMARY = "openai/gpt-oss-120b"
ROUTER = "openai/gpt-oss-20b"
UNITS = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400}


def seconds(value):
    if not isinstance(value, str) or not 0 < len(value) <= 64:
        return None
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        value += "s"
    parts = re.findall(r"([0-9]+(?:\.[0-9]+)?)(ms|s|m|h|d)", value)
    if "".join(n + unit for n, unit in parts) != value:
        return None
    total = sum(float(n) * UNITS[unit] for n, unit in parts)
    return total if total <= 7 * 86400 else None


def snapshot(model, headers, status):
    now = time.time()
    row = {"model": model, "observed": now, "status": status}
    if not isinstance(headers, Mapping):
        return row
    for kind in ("tokens", "requests"):
        limit = headers.get("x-ratelimit-limit-" + kind)
        left = headers.get("x-ratelimit-remaining-" + kind)
        if not all(
            isinstance(x, str) and re.fullmatch("[0-9]{1,12}", x) for x in (limit, left)
        ):
            continue
        if not 0 <= int(left) <= int(limit) or not int(limit):
            continue
        delay = seconds(headers.get("x-ratelimit-reset-" + kind))
        row[kind] = dict(
            limit=int(limit),
            left=int(left),
            reset=now + delay if delay is not None else None,
        )
    if status == 429:
        wait = seconds(headers.get("retry-after"))
        if wait is not None:
            row["retry"] = now + wait
    return row


def latest(db):
    rows = db.execute("""
        select distinct on (groq_window->>'model') groq_window
        from usage_log where provider='GROQ' and groq_window is not null
        order by groq_window->>'model', (groq_window->>'observed')::double precision desc
    """).fetchall()
    by_model = {r["groq_window"]["model"]: r["groq_window"] for r in rows}
    return [by_model.get(model, {"model": model}) for model in (ROUTER, PRIMARY)]
