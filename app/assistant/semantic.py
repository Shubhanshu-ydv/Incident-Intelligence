"""Validate a model-selected tool and bind its arguments to authorized server operations."""

import re
from pydantic import ValidationError
from data.casebook import TRIAGE, EDITION, BASE
from data.casebook.support import supports_candidate
from app.assistant.query_plan import Plan
from app.assistant.response_scope import Reply
from app.llm import providers
from app.llm.providers import ask
from app.assistant.conversation import previous
from app.assistant.intent_contract import (
    validated_instruction,
    Instruction,
    filters,
    PROMPT,
    TICKET_PROMPT,
    OPTIONS,
)
from app.assistant.assistant_context import context, recent_investigation


def clarification(d, f, meta, active):
    notes = {
        "scope": "Which symptom or observation should I use?",
        "ticket": "Which incident ID should I check?",
        "service": "Which campus service is affected?",
        "date": "Which dates should I use?",
        "unsupported": "I can help with campus incident records and troubleshooting. Please ask a read-only incident question.",
        "network": "Which network is affected?",
        "conflict": "The observations disagree. Which one was confirmed?",
    }
    msg = notes[d.clarify]
    service = f.get("affected_system")
    if d.clarify == "network":
        meta["choices"] = ["Lab network", "Student Wi-Fi", "Hostel Wi-Fi"]
    elif service in TRIAGE and d.clarify in ("scope", "conflict"):
        t = TRIAGE[service]
        meta["choices"] = [t[f"option_{i}"] for i in range(1, 5)]
        meta["conflict"] = d.clarify == "conflict"
        msg = (t["if_conflicting"] + " " if meta["conflict"] else "") + t["ask_first"]
    return Plan(active=active, clarification=msg, filters=f)


class ScopeReview(ValueError):
    """An ambiguous scope requires a model to choose explicitly."""


def compile_plan(d, active, ids, history, codes=()):
    """Bind opaque references and implement tool contracts. Never reclassify the request."""
    a = d.action
    if d.order and (a != "lookup" or d.target not in ("none", "population")):
        raise ValueError("Report order applies only to lists")
    f = filters(d.filters)
    prev = history[0] if history else {}
    state = previous(history)
    matches = prev.get("matches") or state.evidence
    selection = prev.get("selection") or state.rows or []
    parts = list(dict.fromkeys(d.parts))
    attrs = list(dict.fromkeys(d.fields))
    meta = dict(proposed=a, response_mode=d.mode, filters=f, limit=d.limit)
    evidence_tool = a in ("cause_count", "support", "challenge", "evidence")
    if d.target == "investigation" or (
        evidence_tool
        and not ids
        and not active
        and not matches
        and d.target in ("active", "matches", "none")
        and recent_investigation(history)
    ):
        prior = recent_investigation(history)
        if (
            ids
            or active
            or not prior
            or a
            not in ("cause_count", "support", "challenge", "evidence", "investigate")
        ):
            raise ValueError()
        active, matches = prior["ticket"], prior["evidence"]
        meta["resumed_investigation"] = True
    if a == "clarify":
        if d.clarify == "ticket" and len(ids) == 1:
            raise ValueError()
        if (
            (active or ids)
            and f.get("affected_system")
            and d.clarify in ("scope", "conflict")
        ):
            raise ValueError()
        return clarification(d, f, meta, active), meta
    if a == "help":
        return Plan(route="NONE"), meta
    if len(ids) > 1:
        raise ValueError("one ticket required")
    ticket = None
    if ids:
        if d.target not in ("none", "ticket", "active", "matches"):
            raise ValueError()
        ticket = ids[0]
    elif d.target == "ticket":
        # Bind only when the current session and stored conversation agree.
        # run_turn checks that the record remains visible under current RLS.
        if not active or state.ticket != active or state.population:
            raise ValueError()
        ticket = active
    elif d.target in ("active", "matches", "investigation"):
        ticket = active
        if not ticket and d.target == "active":
            raise ValueError()
    elif d.target == "row":
        if not d.row or len(selection) < d.row:
            raise ValueError()
        ticket = selection[d.row - 1]
    if d.target == "matches" and (not matches or (ids and ticket != active)):
        raise ValueError()
    if d.target == "population":
        if not state.population:
            raise ScopeReview(
                "There is no prior population. Use target none for a new independent report, or clarify if a previous selection is required."
            )
        inherited = state.filters.copy()
        if "location" in f or "locations" in f:
            for k in ("location", "room", "locations", "department"):
                inherited.pop(k, None)
        f = {**inherited, **f}
    if d.target == "matches" and a not in (
        "investigate",
        "search",
        "evidence",
        "support",
        "challenge",
        "cause_count",
        "longest",
        "fastest",
    ):
        raise ValueError("This operation cannot consume matched evidence")
    if a in ("support", "challenge", "evidence", "fastest", "longest") and f:
        raise ValueError("Evidence tools only support the prior selection")
    if d.dimension and a not in ("group", "recurrence"):
        raise ValueError()
    if a in ("group", "recurrence") and not d.dimension:
        raise ValueError()
    if a == "average" and f.get("status", "Resolved") != "Resolved":
        raise ValueError()
    if attrs and (not ticket or a not in ("lookup", "investigate", "evidence")):
        raise ValueError()
    if ticket and a not in (
        "lookup",
        "investigate",
        "search",
        "outcome",
        "support",
        "cause_count",
        "challenge",
        "longest",
        "fastest",
        "evidence",
    ):
        raise ValueError()
    if d.target == "population" and a not in (
        "count",
        "average",
        "lookup",
        "group",
        "rank",
        "outcome",
        "failure_rate",
    ):
        raise ValueError()
    if d.outcomes and a != "outcome":
        raise ValueError()
    if d.branch and a != "diagnose":
        raise ValueError()
    if codes and a != "case_record":
        raise ValueError()
    p = Plan(
        route="SQL",
        filters=f,
        active=ticket,
        limit=d.limit,
        order=d.order,
        semantic=d.query,
    )
    if d.target == "population":
        p.population = state.rows
    if a in ("count", "average", "group", "rank", "lookup", "failure_rate"):
        if d.mode != "direct" or set(parts) - {"duration"}:
            raise ValueError()
        p.intent = "count" if a == "failure_rate" else a
        p.operations = [a]
        if d.dimension:
            p.filters["group"] = d.dimension
        if "duration" in parts and a in ("count", "group"):
            p.operations.append("average")
        if a == "rank":
            p.filters.setdefault("status", "all")
        if ticket:
            p.filters["incident_id"] = ticket
            if attrs:
                p.focus = "fields"
                p.operations = attrs
        if d.all_matches and a == "lookup" and not ticket:
            p.focus = "all"
    elif a == "outcome":
        p.intent = "lookup" if ticket or d.display == "list" else "count"
        p.focus = "history_outcome"
        if ticket:
            if d.outcomes or set(parts) - {
                "causes",
                "fixes",
                "failures",
                "prevention",
                "duration",
                "checks",
            }:
                raise ValueError()
            meta["record_parts"] = parts
            p.semantic = " ".join(
                (
                    d.display,
                    *[
                        "cause" if x == "causes" else "fix" if x == "fixes" else x
                        for x in parts
                    ],
                )
            )
        else:
            if not d.outcomes or d.display in ("record", "linked") or parts:
                raise ValueError()
            if (
                "confirmed" in d.outcomes
                and (state.evidence or prev.get("matches"))
                and not d.independent_scope
                and d.target != "population"
            ):
                raise ScopeReview(
                    "The previous investigation has a leading cause. To count incidents with that cause, choose cause_count with target active. A fresh outcome count requires independent_scope true."
                )
            meta["outcome_query"] = dict(
                kinds=d.outcomes,
                filters=f,
                listing=d.display == "list",
                by=d.display == "blocks",
            )
    elif a == "case_record":
        if len(codes) > 1:
            raise ValueError()
        old = prev.get("case_ctx") or {}
        code = next(iter(codes), None) or old.get("example")
        if not code:
            raise ValueError()
        topics = {
            "causes": "cause",
            "checks": "check",
            "fixes": "fix",
            "duration": "time",
            "failures": "attempt",
            "prevention": "prevention",
        }
        selected = [topics[x] for x in parts or ["causes"]]
        meta["case_ctx"] = dict(
            edition=EDITION, example=code, topics=selected, topic=selected[0]
        )
        p.intent = "lookup"
        p.focus = "casebook"
        p.operations = ["casebook", *selected]
    elif a == "diagnose":
        if not d.branch:
            raise ValueError()
        service = next(s for s, t in TRIAGE.items() if d.branch in t.values())
        if f.get("affected_system", service) != service:
            raise ValueError()
        topics = {
            "causes": "cause",
            "checks": "check",
            "fixes": "fix",
            "duration": "time",
            "failures": "attempt",
            "prevention": "prevention",
        }
        selected = [topics[x] for x in parts or ["causes"]]
        ctx = dict(
            edition=EDITION,
            branch=d.branch,
            service=service,
            topics=selected,
            topic=selected[0],
        )
        previous_case = prev.get("case_ctx") or {}
        if previous_case.get("branch") == d.branch:
            ctx["example"] = previous_case.get("example")
        meta["case_ctx"] = ctx
        p.route = "HYBRID"
        p.intent = "recommend"
        p.focus = "casebook"
        p.operations = ["casebook", *selected]
        p.semantic = d.query or OPTIONS[d.branch]
    elif a in ("support", "challenge", "cause_count", "longest", "fastest", "evidence"):
        if not matches or (ticket and active != ticket):
            raise ValueError()
        if a in ("support", "challenge", "cause_count") and state.diagnostic_sample:
            matches = state.diagnostic_sample
        if a == "evidence" and state.diagnostic_sample:
            meta["diagnostic_sample"] = state.diagnostic_sample
        if (
            a == "evidence"
            and prev.get("cause_group") is not None
            and d.target in ("matches", "none", "active")
        ):
            meta["diagnostic_sample"] = state.diagnostic_sample or matches
            matches = prev["cause_group"]
            if not matches:
                raise ValueError()
            meta["cause_group_used"] = True
        if (
            a in ("evidence", "longest", "fastest")
            and active
            and state.ticket == active
        ):
            p.active = active
        if a in ("support", "challenge", "cause_count") or meta.get(
            "resumed_investigation"
        ):
            if not active:
                raise ValueError()
            p.active = active
        p.matched = matches
        p.intent = "lookup"
        p.focus = a
        p.operations = parts or [a]
        if a == "evidence" and not parts:
            raise ValueError()
    elif a == "recurrence":
        p.intent = "recurrence"
        p.route = "HYBRID"
        p.filters["group"] = d.dimension
        p.operations = ["repeat", *parts]
    elif a == "service_history":
        if (
            f.get("status", "Resolved") != "Resolved"
            or not f.get("affected_system")
            or not parts
        ):
            raise ValueError()
        p.focus = "service"
        p.intent = "recommend"
        p.operations = parts
    else:
        if a == "investigate" and not parts and d.style != "full":
            raise ValueError()
        if not ticket and not d.query.strip():
            raise ValueError()
        if (a == "investigate" or parts) and f.get("status", "Resolved") != "Resolved":
            raise ValueError("Resolution evidence needs verified resolved records")
        if ticket and set(f) - {
            "location",
            "department",
            "room",
            "severity",
            "period",
            "from",
            "to",
            "failed",
            "verified",
            "status",
            "affected_system",
        }:
            raise ValueError()
        if d.style == "full" and not parts:
            parts = [
                "causes",
                "checks",
                "fixes",
                "failures",
                "duration",
                "procedure",
                "prevention",
                "comparison",
            ]
        p.intent = "recommend" if a == "investigate" else "search"
        p.operations = (
            (["lookup"] if ticket else [])
            + ["similar"]
            + [("average" if x == "duration" else x) for x in parts]
        )
        if "procedure" in parts or "checks" in parts or d.style == "full":
            p.operations.append("sop")
        p.route = "HYBRID" if ticket or f or "average" in p.operations else "VECTOR"
        if d.target == "matches":
            p.matched = matches
        if a == "search" and d.all_matches:
            p.focus = "all"
        elif len(parts) == 1:
            p.focus = parts[0]
    if parts and a in (
        "search",
        "investigate",
        "evidence",
        "service_history",
        "recurrence",
    ):
        p.reply = Reply(parts=parts, style=d.style)
        meta["reply"] = p.reply.model_dump()
        p.fields = attrs
    meta.update(
        intent=p.intent,
        operations=p.operations,
        filters={k: v for k, v in p.filters.items() if k != "incident_id"},
    )
    return p, meta


def prepare_online(question, active, history, db):
    payload, ids = context(question, active, history, db)
    attempts = []
    codes = set(re.findall(r"\bCU3-\d+\b", question.upper()))

    repair = {}
    selected = payload.get("selected_branch")
    pending = payload.get("pending_options", {})
    prompt = PROMPT
    if len(ids) == 1 and not codes:
        # A record reference limits available tools, but never selects an intent.
        prompt = TICKET_PROMPT
        payload = {
            k: v
            for k, v in payload.items()
            if k not in ("diagnostic_options", "services")
        }
    elif selected:
        # A menu click has a narrow contract. The provider still validates the
        # choice and must return a matching plan before any example is retrieved.
        prompt = """Check the user's explicit selection against the provided diagnostic menu.
Return one JSON object with action diagnose, mode direct, branch matching the selected code, and parts ["causes","checks"]. No other keys, prose, or SQL. If inconsistent return {"action":"clarify","mode":"direct"}."""
        payload = dict(
            question=payload["question"],
            pending_options=pending,
            selected_branch=selected,
        )
    elif pending:
        payload["example_observations"] = {k: BASE[k]["observation"] for k in pending}
        prompt += """\nThe previous question already asked for an observation. Do not repeat it. Use the supplied observation, existing evidence or a distinct clarification if there is a real conflict.
Compare the actual distinguishing observation against example_observations. A shared service or generic complaint alone cannot support a particular branch. If the observation matches a menu option, the JSON shape is {"action":"diagnose","mode":"direct","branch":"<code from pending_options>","parts":["causes","checks"]}. Never place a branch code in clarify. For a question about an earlier investigation, use the relevant evidence tool."""

    if not ids and not selected and not pending:
        if payload.get("has_population"):
            prompt += "\nFor a refinement or replacement of the previous result, use target population. Include only changed filters. The server preserves all other restrictions."
        elif not active:
            prompt += '\nNo prior list is available. Use target none for new reports. For example, the earliest active case uses {"action":"lookup","mode":"direct","target":"none","filters":{"status":"active"},"order":"oldest","limit":1}. If the user references a missing item, list or group return {"action":"clarify","mode":"direct","clarify":"ticket"}. Never choose a service without evidence.'
        else:
            prompt += "\nAn existing conversation ticket is available. For a follow-up about a single attribute return lookup with target active and the requested fields only."

    def validate(value):
        try:
            d = validated_instruction(value, pending)
            if selected and (d.action != "diagnose" or d.branch != selected):
                repair.update(
                    provider=attempts[-1]["provider"],
                    reason="The explicit choice requires diagnose with exactly the supplied selected_branch and no target.",
                )
                return None
            if (
                d.action == "diagnose"
                and d.branch
                and pending
                and not selected
                and d.branch in pending
            ):
                if not supports_candidate(payload["question"], d.branch):
                    repair.update(
                        provider=attempts[-1]["provider"],
                        reason="The proposed branch was not supported by the observations. Compare the menu examples again, use existing ticket evidence if applicable or state a conflict.",
                    )
                    return None
                # Search within the accepted branch using the reported observation.
                d.query = payload["question"][:400]
            if d.action == "clarify" and history and not ids:
                proposed = clarification(d, filters(d.filters), {}, active)
                last = history[0]
                repeated = last.get("proposed") == "clarify" and (
                    last.get("clarification") == proposed.clarification
                    or (
                        pending
                        and d.clarify == "scope"
                        and (
                            not d.filters.service
                            or d.filters.service
                            == (last.get("filters") or {}).get("affected_system")
                        )
                    )
                )
                if repeated:
                    repair.update(
                        provider=attempts[-1]["provider"],
                        reason="That clarification was already asked. Use provided observations and previous evidence. Do not repeat a question.",
                    )
                    return None
            if d.action == "investigate" and not d.parts and d.style != "full":
                repair["provider"] = attempts[-1]["provider"] if attempts else None
                return None
            plan, meta = compile_plan(d, active, ids, history, codes)
            if d.action == "clarify":
                meta["clarification"] = plan.clarification
            return plan, meta
        except ScopeReview as problem:
            repair.update(provider=attempts[-1]["provider"], reason=str(problem))
            return None
        except ValidationError as problem:
            # Allow one fresh decision for malformed enum arrays. Do not echo
            # arbitrary model text, authorize extra keys or repair a refusal.
            issues = problem.errors(include_input=False, include_url=False)
            optional = {"fields", "parts", "mode", "target", "style", "action"}
            if issues and all(
                e["loc"]
                and e["loc"][0] in optional
                and e["type"] in ("literal_error", "missing", "list_type")
                for e in issues
            ):
                keys = ", ".join(sorted({str(e["loc"][0]) for e in issues}))
                repair.update(
                    provider=attempts[-1]["provider"] if attempts else None,
                    reason=f"Recheck the schema for {keys}. Supply action and mode. Use only listed enum values and arrays for fields or parts. Omit all unused keys.",
                )
            elif pending and attempts:
                repair.update(
                    provider=attempts[-1]["provider"],
                    reason="Use diagnose with the matching offered branch. Do not repeat the question.",
                )
            return None
        except (ValueError, StopIteration, KeyError, IndexError, TypeError):
            if pending:
                repair.update(
                    provider=attempts[-1]["provider"],
                    reason="Use only the documented JSON keys. A diagnostic code belongs in branch with action diagnose and no target. Do not repeat the previous question.",
                )
            return None

    result, name = ask(
        db, prompt, payload, routing=True, validate=validate, attempts=attempts
    )
    if (
        result is None
        and repair.get("provider")
        and all(x["result"] not in ("refused", "rejected") for x in attempts)
    ):
        result, name = ask(
            db,
            prompt
            + "\nCorrect your invalid plan. "
            + repair.get(
                "reason",
                "You omitted required investigation parts. If a symptom lacks an observation, instead ask for scope with action clarify and filters.service. Return a valid JSON plan.",
            ),
            payload,
            routing=True,
            validate=validate,
            attempts=attempts,
            only=repair["provider"],
        )
    if result is not None:
        p, m = result
        m.update(
            planner=name,
            planning_mode=(
                "primary"
                if name == "GROQ" and attempts[-1].get("model") == providers.ROUTER
                else "backup"
            ),
            planning_attempts=attempts,
        )
        return p, m
    if any(
        x["result"] in ("invalid", "refused", "rejected", "oversize", "deadline")
        for x in attempts
    ):
        msg = "I couldn't validate a plan for this request. Please clarify the incident or the result you need."
        if pending or selected:
            msg = "I couldn't validate a diagnosis from that reply. You don't need to repeat it. If you have an incident ID, ask for its full investigation."
        if repair.get("reason", "").startswith("The previous investigation"):
            msg = "Should I count verified reports with the same leading cause, or all confirmed campus reports?"
        if any(x["result"] == "deadline" for x in attempts):
            msg = "The AI planning deadline expired. Please retry in a moment."
        if any(x["result"] == "refused" for x in attempts):
            msg = "The AI declined this request. Please ask a campus incident question."
        return Plan(active=active, clarification=msg), dict(
            planner=None, planning_mode="unvalidated", planning_attempts=attempts
        )
    return None, attempts
