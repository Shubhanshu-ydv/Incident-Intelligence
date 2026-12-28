"""Single entry point for chat planning.

A valid or rejected model decision is terminal. Only unavailable models can
delegate interpretation to the offline planner. No database means offline use.
"""

from app.assistant.offline_planner import (
    decision as decision,
    normalize as normalize,
    prepare_local,
)


def prepare(question, active=None, history=(), db=None):
    import os

    attempts = []
    if db is not None and os.getenv("ENABLE_FREE_LLM", "false").lower() == "true":
        from app.assistant.semantic import prepare_online

        plan, info = prepare_online(question, active, history, db)
        if plan is not None:
            return plan, info
        attempts = info
    p, m = prepare_local(question, active, history, db)
    m.update(
        planner="Local",
        planning_mode="offline",
        planning_attempts=attempts,
        response_mode="direct",
    )
    return p, m
