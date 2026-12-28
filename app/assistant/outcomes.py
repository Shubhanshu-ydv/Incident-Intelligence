"""Bounded queries on authorized outcome metadata. No model-written SQL."""

import re
from app.assistant.query_plan import Plan
from app.db.incident_queries import conditions
from app.assistant.offline_intent import plan
from app.assistant.conversation import State

KINDS = {
    "vendor_pending": r"(?:vendor|supplier).{0,14}(?:pending|delay|waiting|await)|(?:waiting|pending|awaiting).{0,14}(?:vendor|supplier)",
    "workaround_only": r"(?:only|temporary|interim|sirf).{0,15}workaround|workaround.{0,12}only",
    "recurred": r"recurr(?:ed|ences?)|failed again|reopened after|dobara (?:fail|problem)",
    "not_reproduced": r"not (?:be )?reproduc|unable to reproduc|couldn.t reproduc",
    "unknown_cause": r"unknown (?:root )?cause|cause (?:was )?(?:unknown|unclear)|without (?:a )?known cause",
    "self_recovered": r"(?:automatic|self)[ -]?recover|automatically|on (?:its|their) own|without intervention|khud (?:hi )?(?:theek|thik)",
}


def route(q, active, history):
    ids = re.findall(r"\b(?:hist|live|inc)-[a-z0-9]+\b", q)
    if len(ids) > 1:
        return
    key = ids[0].upper() if ids else active
    if not ids and re.search(
        r"\b(?:how many|count|list|number of|which reports|which cases|show all)\b", q
    ):
        key = None
    prev = history[0].get("outcome_query") if history else None
    direct = (
        key
        and key.startswith("HIST-")
        and not re.search(
            r"\b(?:similar|compare|like|other cases|historical incidents|should|could|might|possible|recommend|would)\b",
            q,
        )
        and re.search(
            r"\b(?:what worked|what fixed|root cause|what caused|how was|how did|why was|verified resolution|was there a fix|actual cause|was it fixed|what was the fix)\b",
            q,
        )
    )
    if (
        key
        and key.startswith("HIST-")
        and (
            direct
            or re.search(
                r"\boutcome|same outage|linked (?:tickets|incidents|reports)|related outage|interim|workaround|what happened|was (?:it|this|hist-\d+) (?:really )?(?:fixed|verified|resolved)|verified fix",
                q,
            )
        )
    ):
        return Plan(
            route="SQL",
            intent="lookup",
            active=key,
            focus="history_outcome",
            semantic=q,
        ), dict(planner="Local", intent="lookup")
    if ids:
        return
    follow = prev and re.search(
        r"\b(these|those|them|of that group|what about|and in|show the list|breakdown)\b",
        q,
    )
    kinds = [k for k, pattern in KINDS.items() if re.search(pattern, q)]
    if re.search(
        r"without (?:a )?verified (?:repair|fix)|unverified (?:closures|recoveries)", q
    ):
        kinds = ["not_reproduced", "unknown_cause", "self_recovered"]
    if not (
        follow
        or kinds
        and re.search(
            r"how many|kitne|count|show|list|breakdown|number of|which (?:incidents|reports|tickets)",
            q,
        )
    ):
        return
    if re.search(
        r"average|percentage|median|compare|except|excluding|not waiting|not pending", q
    ):
        return Plan(
            clarification="I can count or list historical outcomes. Which outcome and campus block should I use?"
        ), dict(planner="Local")
    scope = plan(q, None, extract=True)
    if scope.route == "CLARIFY" or re.search(
        r"\b(?:last week|yesterday|last year|this year|last \d+ days)\b", q
    ):
        return Plan(
            clarification="Specify a listed service, block or exact date range for the historical outcome count."
        ), dict(planner="Local")
    if not re.search(r"\b(?:resolved|open|investigating|active|unresolved)\b", q):
        scope.filters.pop("status", None)
    filters = dict(prev["filters"]) if follow else {}
    filters.update(
        {k: v for k, v in scope.filters.items() if k not in ("group", "incident_id")}
    )
    blocks = re.findall(r"\b(?:[a-e]{1,2}\d{1,2}|\d[a-z])\b", q)
    if len(set(blocks)) > 1 or (blocks and not filters.get("location")):
        return Plan(clarification="Which single campus block should I use?"), dict(
            planner="Local"
        )
    if not kinds:
        kinds = prev["kinds"]
    listing = bool(re.search(r"\b(show|list|which|dikhao)\b", q))
    by = bool(re.search(r"by (?:block|location)|breakdown|which blocks|where", q))
    spec = dict(kinds=kinds, filters=filters, listing=listing, by=by)
    return Plan(
        route="SQL",
        intent="lookup" if listing else "count",
        filters=filters,
        focus="history_outcome",
        semantic=q,
    ), dict(planner="Local", intent="outcome", outcome_query=spec)


def answer(db, p, m):
    m["steps"].append("Checked recorded outcomes separately from verified repairs")
    if p.active:
        row = db.execute(
            """select h.*,i.status,i.affected_system,i.is_synthetic,r.root_cause,r.resolution_steps,
                  r.prevention_steps,r.diagnostic_steps,r.failed_attempts,r.resolution_time_minutes
                from incidents i left join ii_history_context h using(incident_id)
                left join resolutions r on r.incident_id=i.incident_id and r.verified and i.status='Resolved'
                where i.incident_id=%s""",
            (p.active,),
        ).fetchone()
        if not row:
            return "No accessible outcome is available for this record.", [], None
        refs = [p.active]
        text = f"{p.active} · {row['status']}"
        if row["summary"]:
            text += " · " + row["summary"]
        if row["disposition"] in ("confirmed", None) and row["root_cause"]:
            parts = m.get("record_parts", [])
            fields = {
                "checks": ("Recorded checks", row["diagnostic_steps"]),
                "prevention": ("Recorded prevention", row["prevention_steps"]),
                "failures": ("Failed attempts", row["failed_attempts"]),
            }
            for key, (name, values) in fields.items():
                if key in parts:
                    text += (
                        "\n"
                        + name
                        + " · "
                        + (" • ".join(values or []) or "None documented")
                    )
            if "duration" in parts:
                text += f"\nRecorded resolution time · {row['resolution_time_minutes']} minutes"

            if re.search(r"\b(?:cause|caused|why|outcome)\b", p.semantic):
                text += "\nRecorded cause · " + row["root_cause"]
            if row["resolution_steps"] and re.search(
                r"\b(?:fix|fixed|worked|resolution|how)\b", p.semantic
            ):
                text += "\nVerified action · " + " • ".join(row["resolution_steps"])
        else:
            text += "\nNo verified fix is recorded."
            if m.get("record_parts"):
                text += " The requested resolution details cannot be inferred from similar cases."
        if row["interim"]:
            text += "\nTemporary arrangement · " + row["interim"]
        if row["episode"] and re.search(r"outage|linked|related", p.semantic):
            links = db.execute(
                "select incident_id,affected_system from ii_history_context join incidents using(incident_id) where episode=%s and incident_id<>%s order by 1",
                (row["episode"], p.active),
            ).fetchall()
            text += "\n" + (
                "Same outage · "
                + ", ".join(
                    x["incident_id"] + " (" + x["affected_system"] + ")" for x in links
                )
                if links
                else "No other linked reports."
            )
            refs.extend(x["incident_id"] for x in links)
        m["state"] = State(ticket=p.active).model_dump()
        return text, refs, None
    spec = m["outcome_query"]
    where, args = conditions(p.filters, p.population)
    rows = db.execute(
        f"""select i.incident_id,i.location,i.affected_system,h.disposition from incidents i join ii_history_context h using(incident_id) where h.disposition=any(%s) and {where} order by i.reported_at desc,i.incident_id""",
        [spec["kinds"], *args],
    ).fetchall()
    refs = [r["incident_id"] for r in rows]
    m["state"] = State(rows=refs, filters=p.filters, population=True).model_dump()
    text = f"{len(rows)} historical reports · " + ", ".join(
        k.replace("_", " ") for k in spec["kinds"]
    )
    if spec["by"]:
        from collections import Counter

        text += "\n" + "\n".join(
            f"{k} · {n}" for k, n in Counter(x["location"] for x in rows).most_common()
        )
    elif spec["listing"]:
        text += ("\nMost recent 10" if len(rows) > 10 else "") + "".join(
            f"\n{x['incident_id']} · {x['location']} · {x['affected_system']}"
            for x in rows[:10]
        )
    return text, refs[:10] if spec["listing"] else [], None
