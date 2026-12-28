"""Orchestrate a single authenticated turn inside the caller's transaction."""

from time import perf_counter

from app.assistant import intelligence
from app.assistant.planner import prepare
from app.llm.providers import model_budget
from app.assistant.reports import execute


def run_turn(db, question, active, history):
    start = perf_counter()
    with model_budget(seconds=42) as writing:
        plan, meta = prepare(question, active, history, db)
        planned = perf_counter()
        # A missing and a forbidden ticket must have the same outward result.
        if (
            plan.active
            and not db.execute(
                "select 1 from incidents where incident_id=%s", (plan.active,)
            ).fetchone()
        ):
            plan.active = None
            plan.route = "CLARIFY"
            plan.focus = ""
            plan.matched = []
            plan.clarification = "I couldn't access that incident. Check the ID or choose an incident you can open."
            for field in (
                "matches",
                "choices",
                "case_ctx",
                "selection",
                "outcome_query",
            ):
                meta.pop(field, None)
        result, sources, provider = execute(db, plan, meta)
        if writing:
            meta["generation_attempts"] = writing
        if (
            plan.active
            and plan.reply
            and plan.reply.style == "full"
            and sources
            and not meta.get("verification_failed")
        ):
            meta["note_keys"] = intelligence.library(db, plan)
            if meta["note_keys"]:
                meta["steps"].append(
                    "Separate case notes excluded from all incident statistics"
                )
    meta["elapsed_ms"] = dict(
        planning=round(1000 * (planned - start)),
        execution=round(1000 * (perf_counter() - planned)),
    )
    return plan, meta, result, sources, provider
