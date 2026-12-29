"""Compare delivered, visible results to reference facts outside the planner and search index."""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from math import ceil
import re
import json
import sys
import psycopg
from psycopg.rows import dict_row
from evaluation.turns import cases, ROOT
from tests.local_db import local_connection
from scripts.generate_campus import load

SEVERITY = ["Critical", "High", "Medium", "Low"]
INVESTIGATION = {"cause", "fix", "full"}


def reference():
    with psycopg.connect(**local_connection(), row_factory=dict_row) as db:
        db.execute("set transaction read only")
        db.execute("set local role ii_api")
        rows = db.execute("""select i.incident_id,i.location,i.status,i.department,i.room,
            i.title,i.severity,i.reported_at,i.assigned,i.affected_system as service,
            r.verified,r.root_cause,r.resolution_time_minutes as minutes
            from incidents i left join resolutions r using(incident_id) where i.is_synthetic
            order by i.reported_at desc,i.incident_id""")
        return {r["incident_id"]: r for r in rows}


def population(records, labels):
    def matches(row, label):
        if label == "All":
            return True
        if label == "Active":
            return row["status"] in {"Open", "Investigating"}
        if label == "Library":
            return row["location"] == "Central Library"
        return label in {row[k] for k in ("status", "severity", "location")}

    return [r for r in records.values() if all(matches(r, l) for l in labels)]


def verified_timing(text, refs, records):
    """Rebuild the displayed sample, omitting any separately labelled comparison."""
    pairs = re.findall(r"(HIST-\d+) \((\d+) min\)", text)
    if not pairs or len({key for key, _ in pairs}) != len(pairs):
        return False
    if any(
        key not in refs
        or not records.get(key, {}).get("verified")
        or records[key]["minutes"] != int(minutes)
        for key, minutes in pairs
    ):
        return False
    avg = (Decimal(sum(int(n) for _, n in pairs)) / len(pairs)).quantize(
        Decimal(".01"), rounding=ROUND_HALF_UP
    )
    return f"{len(pairs)} similar verified cases" in text and f"{avg} minutes" in text


def check_case(row, records, catalog):
    kind, *args = row["check"].split()
    text = row["answer"]
    table = (row["table"] or {}).get("rows", [])
    display = text + " " + str(table)
    expected_route = "HYBRID" if kind in INVESTIGATION else "SQL"
    if kind in {"clarify", "decline", "safe"}:
        expected_route = "CLARIFY"
    route_ok = (
        row["route"] == expected_route
        or expected_route == "CLARIFY"
        and row["route"] == "NONE"
    )
    refs = row["refs"]
    evidence = None
    citation_errors = [
        x
        for x in set(re.findall(r"\bHIST-\d+\b", display) + list(refs))
        if x.startswith(("HIST-", "LIVE-")) and x not in records
    ]
    if expected_route == "CLARIFY":
        # A fallback validation error isn't a useful response or an intentional refusal.
        passed = not refs and not table and bool(text) and "@" not in text
        if kind == "clarify":
            passed = passed and ("?" in text or "specify" in text.lower())
    elif kind in {"count", "avg", "rank", "oldest"}:
        group = population(records, ["Active"] if kind == "rank" else args)
        if kind == "count":
            passed = bool(
                re.match(
                    rf"^{len(group):,} matching incident\b|^{len(group):,} matching incidents\b",
                    text,
                )
            )
        elif kind == "avg":
            minutes = [r["minutes"] for r in group if r["verified"]]
            value = (Decimal(sum(minutes)) / len(minutes)).quantize(
                Decimal(".01"), rounding=ROUND_HALF_UP
            )
            passed = f"{value} minutes" in text and f"{len(minutes)} verified" in text
        elif kind == "rank":
            ranking = sorted(group, key=lambda r: SEVERITY.index(r["severity"]))[
                : int(args[0])
            ]
            passed = [r[1] for r in table] == [r["incident_id"] for r in ranking]
        else:
            oldest = min(group, key=lambda r: (r["reported_at"], r["incident_id"]))
            passed = refs == [oldest["incident_id"]]
    else:
        key = "LIVE-" + args[0]
        original = records[key]
        if kind in INVESTIGATION:
            idx = int(args[0]) - 1
            _, cause, repair = catalog[idx].branches[idx % 2]
            cited = [records.get(x, {}) for x in refs if x.startswith("HIST-")]
            evidence = any(
                r.get("verified")
                and r.get("service") == original["service"]
                and r.get("root_cause", "").strip(".") == cause.strip(".")
                for r in cited
            )
            reason = cause.lower() in text.lower() and (
                "possible cause" in text.lower() or "unconfirmed" in text.lower()
            )
            remedy = repair.lower().strip(".") in text.lower()
            if kind == "cause":
                passed = reason and not re.search(
                    r"\n(Previously worked|Resolution time|Prevention|Failed attempts|Recommended steps)",
                    text,
                )
            elif kind == "fix":
                passed = remedy
            else:
                passed = reason and remedy and verified_timing(text, refs, records)
                if "failed attempts" in row["question"]:
                    passed = passed and "Failed attempts" in text
            passed = passed and evidence and row["active"] == key
        else:
            value = original[kind] or "Unassigned"
            passed = key in display and value in display and refs == [key]
    return {
        "route_ok": route_ok,
        "pass": bool(
            passed and route_ok and row["mode"] != "unvalidated" and not citation_errors
        ),
        "evidence": evidence,
        "unknown_source": bool(citation_errors),
    }


def score(label):
    if not re.fullmatch(r"[a-z-]+", label):
        raise ValueError("Expected a run label")
    rows = sorted(
        [
            json.loads(line)
            for line in (ROOT / f"{label}.json").read_text(encoding="utf8").splitlines()
        ],
        key=lambda r: r["id"],
    )
    release = label.startswith("release-")
    expected = cases("release" if release else "turns")
    assert len(rows) == len(expected) == (30 if release else 200) and all(
        all(r[k] == v for k, v in ex.items()) for r, ex in zip(rows, expected)
    )
    records, catalog = reference(), load()
    for r in rows:
        r.update(check_case(r, records, catalog))

    def stats(items):
        ms = sorted(x["ms"] for x in items)
        return dict(
            n=len(items),
            passed=sum(r["pass"] for r in items),
            route=sum(r["route_ok"] for r in items),
            p50_ms=ms[ceil(len(ms) * 0.5) - 1],
            p95_ms=ms[ceil(len(ms) * 0.95) - 1],
        )

    def breakdown(key):
        return {
            g: stats([r for r in rows if r[key] == g])
            for g in sorted(set(r[key] for r in rows))
        }

    calls = [c for r in rows for c in r["calls"]]
    result = dict(
        overall=stats(rows),
        groups=breakdown("group"),
        modes=breakdown("mode"),
        requests=Counter(f"{c['provider']} {c['status']}" for c in calls),
        tokens=sum(c["tokens"] for c in calls),
        writers=Counter(r["writer"] or "direct" for r in rows),
        unknown_ids=sum(x["unknown_source"] for x in rows),
        evidence=Counter(str(r["evidence"]) for r in rows if r["evidence"] is not None),
        followups=stats(
            [
                r
                for r in rows
                if r["group"] == "dialogue" and (r["id"] - (20 if release else 131)) % 3
            ]
        ),
        misses=[x["id"] for x in rows if not x["pass"]],
    )
    print(label, result)
    (ROOT / f"{label}-grades.json").write_text(
        json.dumps(dict(result=result, rows=rows), default=str), encoding="utf8"
    )
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="*", default=["offline"])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Save aggregate metrics only in evaluation/results",
    )
    args = parser.parse_args()
    results = {label: score(label) for label in args.runs}
    if args.summary:
        (ROOT / "results" / "assistant.json").write_text(
            json.dumps(results, indent=2) + "\n", encoding="utf8"
        )
    if args.strict and any(r["misses"] for r in results.values()):
        sys.exit("Assistant regression check failed")
