"""Bind opaque ticket references, preserve context and restrict model-visible data."""

import re
from app.llm.providers import redact
from app.assistant.conversation import previous
from app.assistant.intent_contract import SERVICE_NAMES, OPTIONS


def scrub(q):
    q = re.sub(
        r"(?i)\b(?:my name is|i am called|student name|name\s*[:=]|roll (?:no|number)|uid|student id|account number|phone|otp)\s*[:=]?\s*[\w.-]+(?:\s+[A-Z][a-z]+)?",
        "[private]",
        q,
    )
    q = re.sub(
        r"(?i)\b(?:sk-|gsk_|AIza|sb_secret_)[\w-]+|(?<!\w)(?:\+?\d[ -]?){9,}\b|\b(?=\w*\d)(?=\w*[a-z])\w{7,}\b",
        "[private]",
        q,
    )
    return redact(q)


def recent_investigation(history):
    """Allow the model to return to an investigation across a summary or clarification."""
    for h in history[:12]:
        if h.get("proposed") == "clarify" or h.get("planning_mode") == "unvalidated":
            continue
        if h.get("outcome_query"):
            continue
        state = h.get("state") or {}
        if state.get("ticket") and state.get("evidence"):
            return state
        break
    return None


def pending_options(history, question):
    if not history:
        return {}, None
    choices = history[0].get("choices") or []
    mapping = {label: code for code, label in OPTIONS.items()}
    if not choices or any(label not in mapping for label in choices):
        return {}, None
    options = {mapping[label]: label for label in choices}
    key = question.strip().casefold().rstrip(".!?")
    # Bind only exact menu selections, never infer intent from keywords.
    selected = next(
        (
            mapping[label]
            for i, label in enumerate(choices, 1)
            if key in (label.casefold(), str(i), f"option {i}")
        ),
        None,
    )
    return options, selected


def approved_observation(db, key):
    """Only disclose unchanged, accessible observations from the public synthetic catalog."""
    if db is None or not key or not key.startswith("LIVE-"):
        return None
    from app.assistant.briefing import public_examples

    ref = public_examples()[0].get(key)
    if not ref:
        return None
    row = db.execute(
        "select title,description,affected_system,symptoms,is_synthetic from incidents where incident_id=%s",
        (key,),
    ).fetchone()
    if (
        isinstance(row, dict)
        and row.get("is_synthetic")
        and all(
            row.get(k) == ref[k]
            for k in ("title", "description", "affected_system", "symptoms")
        )
    ):
        return dict(service=ref["affected_system"], observations=ref["symptoms"])
    return None


def context(q, active, history, db=None):
    ids = []

    def replace(m):
        key = (
            m[0].upper()
            if m[0].upper().startswith("INC-")
            else m[1].upper() + "-" + m[2].upper()
        )
        if key not in ids:
            ids.append(key)
        return "[ticket]"

    text = re.sub(
        r"(?i)\b(?:(live|hist)[ _-]*(\d{1,8})|inc-[a-z0-9]{1,32})\b", replace, q
    )
    turns = []
    for h in history[:6]:
        state = h.get("state", {})
        turn = dict(
            action=h.get("proposed") or h.get("intent"),
            parts=(h.get("reply") or {}).get("parts", []),
            filters={
                k: v
                for k, v in (h.get("filters") or state.get("filters") or {}).items()
                if k not in ("incident_id", "room")
            },
            results=len(h.get("selection") or []),
            matches=len(h.get("matches") or []),
            choices=[
                c
                for c in h.get("choices", [])
                if c in OPTIONS.values() or c in SERVICE_NAMES
            ],
            branch=(h.get("case_ctx") or {}).get("branch"),
            outcomes=(h.get("outcome_query") or {}).get("kinds"),
        )
        summary = {k: v for k, v in turn.items() if v}
        if not turns or summary != turns[-1] or turn["action"] != "clarify":
            turns.append(summary)
    case_codes = set(re.findall(r"\bCU3-\d+\b", text.upper()))
    text = re.sub(r"(?i)\bcu3-\d+\b", "[case]", text)
    state = previous(history)
    explicit = ids[0].split("-")[0] if ids else None
    data = dict(
        services=SERVICE_NAMES,
        diagnostic_options=OPTIONS,
        latest_first=turns,
        active_ticket=bool(active),
        explicit_ticket_type=explicit,
        has_population=state.population,
        selection_size=len(state.rows or []),
        has_matches=bool(state.evidence or (history and history[0].get("matches"))),
        question=scrub(text),
    )
    options, selected = pending_options(history, q)
    if options and not ids:
        data["pending_options"] = options
        if selected:
            data["selected_branch"] = selected
    prior = recent_investigation(history) if not active and not ids else None
    if prior:
        data["has_matches"] = True
        data["recent_investigation"] = dict(matches=len(prior["evidence"]))
    if not ids:
        observation = approved_observation(db, active or (prior or {}).get("ticket"))
        if observation:
            if prior:
                data["recent_investigation"].update(observation)
            else:
                data["current_ticket"] = observation
    if case_codes:
        data["explicit_case"] = True
    return data, ids
