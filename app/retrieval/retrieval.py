"""Rank authorized incident evidence and find compatible procedures."""

import json
import re
import os
from app.retrieval.model import MODEL, embed
from app.db.incident_queries import conditions
from app.retrieval.reranker import rerank
from app.retrieval.language import translated_symptom, repair_spelling, explicit_service

TICKET_FLOOR = 0.48
TEXT_FLOOR = 0.37
MIN_CORROBORATED_SCORE = 0.40


def keywords(text):
    return set(re.findall(r"[a-z]{4,}", text.lower())) - {
        "from",
        "when",
        "with",
        "that",
        "this",
        "were",
        "their",
        "have",
        "after",
        "they",
        "students",
        "student",
        "campus",
    }


def corroborated(query, row):
    # Shared site names and generic support words cannot rescue a weak pair score.
    common = {
        "hostel",
        "university",
        "department",
        "building",
        "block",
        "library",
        "desk",
        "lecture",
        "hall",
        "room",
        "floor",
        "where",
        "cannot",
        "will",
        "does",
        "other",
        "work",
        "works",
        "working",
        "problem",
        "issue",
        "report",
        "please",
        "same",
        "still",
    }
    symptoms = " ".join(row.get("symptoms") or [])
    return len((keywords(query) & keywords(symptoms)) - common) >= 2


def relevant(row, query=""):
    """A campus location alone is weak evidence for a free-text symptom.
    Scores are model-specific similarity/logit heuristics, never probabilities.
    Require corroboration from the pair model for marginal dense hits.
    """
    cosine = row["score"]
    logit = row.get("relevance")
    if cosine is None or cosine < TEXT_FLOOR:
        return False
    if cosine >= 0.52:
        return (
            logit is None
            or logit >= -6.0
            or (logit >= -7.0 and corroborated(query, row))
        )
    return cosine >= MIN_CORROBORATED_SCORE and logit is not None and logit >= -3.5


def compatible_observations(query, row):
    """A successful preview rules out records with an already broken preview."""
    if not re.search(
        r"\bpreviews? (?:is |looks? |was )?(?:correct|valid|fine|ok|works?|normal|good)\b",
        query,
        re.I,
    ):
        return True
    symptoms = " ".join(row.get("symptoms") or ())
    return not re.search(
        r"(?:no assigned venue|missing|empty|blank) (?:on|in) (?:the )?preview"
        r"|preview (?:is |was )?(?:empty|blank|missing|wrong)\b",
        symptoms,
        re.I,
    )


def filter_relevant(p, rows, query):
    compatible = [row for row in rows if compatible_observations(query, row)]
    kept = [row for row in compatible if relevant(row, query)]
    if not kept:
        if not rows:
            p.rejection_stage = "scope"
        elif not compatible:
            p.rejection_stage = "observations"
        elif max(row["score"] or 0 for row in compatible) < MIN_CORROBORATED_SCORE:
            p.rejection_stage = "similarity"
        else:
            p.rejection_stage = "pair_support"
    return kept


def distinct_events(rows):
    seen = set()
    for_return = []
    for row in rows:
        event = row.get("episode") or row["incident_id"]
        if event not in seen:
            seen.add(event)
            for_return.append(row)
    return for_return


def symptom_text(text):
    """Strip search framing after tool selection, retaining the actual symptom."""
    reduced = re.sub(
        r"^(?:please\s+)?(?:find|show|search(?:\s+for)?|list|retrieve)\s+(?:me\s+)?"
        r"(?:(?:similar|past|previous|historical|resolved|related|verified|all)\s+)*"
        r"(?:cases|incidents|tickets|reports)\s+(?:about|for|involving|where|of|related to)\s+",
        "",
        text.strip(),
        flags=re.I,
    )
    return reduced.strip(" ?.!") or text


def allows_examples(current):
    """One-way access to seed guidance. Never change a report's visibility."""
    return (
        not current["is_synthetic"]
        and os.getenv("II_SYNTHETIC_GUIDANCE", "true").lower() == "true"
    )


def compatible_sample(p, current, rows):
    """Recheck the original evidence boundary when reusing a previous sample."""
    if not current or not rows:
        return False
    if any(r["affected_system"] != current["affected_system"] for r in rows):
        return False
    origins = {r["is_synthetic"] for r in rows}
    if origins == {current["is_synthetic"]}:
        return True
    if (
        origins == {True}
        and allows_examples(current)
        and all(
            r["category"] == current["category"] and r["history_edition"] for r in rows
        )
    ):
        p._synthetic_guidance = current["affected_system"]
        return True
    return False


def retrieve(db, p):
    p.rejection_stage = None
    p._synthetic_guidance = None
    current = None
    query = symptom_text(p.semantic)
    if not p.active:
        query = translated_symptom(query) or repair_spelling(query)
    if p.active:
        current = db.execute(
            "select *,xmin::text as row_version from incidents where incident_id=%s",
            (p.active,),
        ).fetchone()
        if not current:
            return [], [], None
        observations = [current["title"].split(" · ", 1)[-1], *current["symptoms"]]
        query = ". ".join(dict.fromkeys(observations))
        if not current["symptoms"]:
            query += " " + current["description"]
    vec = json.dumps(embed([query])[0])
    # Every filter belongs to the candidate set. The ticket itself is only
    # a reference and must never be included among its own matches.
    scope = {k: v for k, v in p.filters.items() if not current or k != "incident_id"}
    where, args = conditions(scope, p.population)
    use_examples = current is not None and allows_examples(current)
    if current:
        where += " and i.affected_system=%s"
        args.append(current["affected_system"])
        if use_examples:
            # RLS restricts the edition. Never mix open seed tickets into guidance.
            where += """ and (not i.is_synthetic or (i.history_edition is not null
                and i.category=%s and r.verified and i.status='Resolved'))"""
            args.append(current["category"])
        else:
            where += " and i.is_synthetic=%s"
            args.append(current["is_synthetic"])
    if p.matched:
        where += " and i.incident_id=any(%s)"
        args.append(p.matched)
    join = (
        "left join"
        if p.intent == "search"
        and not p.reply
        and p.filters.get("status") != "Resolved"
        else "join"
    )
    size = None if p.intent == "search" and p.focus == "all" else max(p.limit, 80)
    # Lexical candidates are selected over the authorized population independently
    # of vector rank. Rank fusion is bounded and never overrides evidence floors.
    tokens = list(dict.fromkeys(re.findall(r"[a-z0-9]{3,}", query.lower())))[:48]
    lexical = " | ".join(tokens) or "unmatched"
    # Select the evidence population before the top-k cut. Even a large seed
    # collection must not push a qualifying private result out of both lists.
    population = "select * from authorized"
    if use_examples:
        population += """ where is_synthetic = (not exists (
            select from authorized where not is_synthetic and score >= %s))"""
        args.append(TICKET_FLOOR)
    cases = db.execute(
        f"""with q as (select to_tsquery('english',%s) terms),
        authorized as materialized (
        select i.incident_id,i.title,i.location,i.department,i.room,i.status,i.affected_system,i.symptoms,i.is_synthetic,h.episode,
          r.root_cause,r.resolution_steps,r.failed_attempts,r.diagnostic_steps,r.prevention_steps,r.resolution_time_minutes,
          i.category,i.xmin::text||'/'||r.xmin::text as row_version,
          1-(j.embedding OPERATOR(extensions.<=>) %s::extensions.vector) score,
          ts_rank_cd(to_tsvector('english',j.content),q.terms) lex
        from q cross join incidents i left join ii_history_context h on h.incident_id=i.incident_id join jobs j on j.source=i.incident_id {join} resolutions r on r.incident_id=i.incident_id and r.verified and i.status='Resolved'
        where j.kind='incidents' and j.model=%s and j.embedding is not null and i.incident_id<>%s and {where}),
        eligible as ({population}),
        dense as (select incident_id,row_number() over(order by score desc,incident_id) pos from eligible order by score desc,incident_id limit %s),
        words as (select incident_id,row_number() over(order by lex desc,score desc,incident_id) pos from eligible where lex>0 order by lex desc,score desc,incident_id limit %s)
        select e.*,coalesce(1.0/(60+d.pos),0)::float+coalesce(1.0/(60+w.pos),0)::float fusion
        from eligible e left join dense d using(incident_id) left join words w using(incident_id)
        where d.pos is not null or w.pos is not null order by score desc,e.incident_id""",
        [lexical, vec, MODEL, p.active or "", *args, size, size],
    ).fetchall()
    if current:
        if not cases or cases[0]["score"] < TICKET_FLOOR:
            p.rejection_stage = "similarity" if cases else "scope"
            return [], [], current
        if use_examples and cases[0]["is_synthetic"]:
            p._synthetic_guidance = current["affected_system"]
    if p.intent == "search":
        cases.sort(key=lambda c: c["score"] + 0.8 * c["fusion"], reverse=True)

        p.reranked = rerank(query, cases, TICKET_FLOOR if current else TEXT_FLOOR)
        if not current:
            cases = filter_relevant(p, cases, query)
        return cases if p.focus == "all" else cases[: p.limit], [], current
    sops = db.execute(
        """select s.sop_id,s.xmin::text as row_version,s.title,s.version,s.category,s.applicability,s.is_synthetic,s.verification,s.escalation,s.diagnostic_steps,s.recommended_actions,coalesce(1-(embedding OPERATOR(extensions.<=>) %s::extensions.vector),0) score
      from sops s left join jobs j on j.source=s.sop_id and j.model=%s
      where btrim(s.applicability)<>'' and (%s::text is null or
         (split_part(s.title,' · ',1)=%s and s.category=%s and s.is_synthetic=%s))
      order by score desc,s.created_at desc,s.sop_id limit 3""",
        (
            vec,
            MODEL,
            p.active,
            current and current["affected_system"],
            current and current["category"],
            current and cases[0]["is_synthetic"],
        ),
    ).fetchall()

    # Use independent agreement from procedure titles and case descriptions.
    # Explicit ticket service is stronger evidence than a shared location.
    terms = keywords(query)

    def alignment(c):
        words = keywords(" ".join([c["title"], *c["symptoms"]]))
        shared = len(terms & words) / max(1, len(terms))
        support = max(
            (
                s["score"]
                for s in sops
                if s["title"].partition(" · ")[0].casefold()
                == c["affected_system"].casefold()
            ),
            default=0,
        )
        clue = (c["symptoms"] or [""])[-1].casefold()
        observed = (current or {}).get("symptoms") or []
        precise = (
            len(clue) > 12
            and clue in [s.casefold() for s in observed[1:]]
            and not re.search(
                "pending|unknown|uncertain|not established|no comparison", clue
            )
        )
        return (
            c["score"]
            + c["fusion"]
            + 0.22 * shared
            + 0.20 * support
            + (0.10 if precise else 0)
        )

    if not current and not p.matched and not p.filters.get("affected_system"):
        # No change to the selected tool or database authorization. Never cite a
        # different service when a user supplied a single recognizable one.
        requested = explicit_service(query)
        if requested:
            cases = [c for c in cases if c["affected_system"] == requested]
    ranked = sorted(cases, key=alignment, reverse=True)
    if current and current["is_synthetic"] and ranked and not p.matched:
        # An observation unique to a branch is more useful than repeated boilerplate.
        # Keep unmodified vector scores for the existing evidence threshold.
        phrases = list(
            dict.fromkeys(c["symptoms"][-1] for c in ranked if c.get("symptoms"))
        )
        details = [
            s
            for s in current["symptoms"]
            if s.casefold() != current["title"].casefold()
        ]
        if not details and len(phrases) > 1 and p.reply and p.reply.parts == ["causes"]:
            p.route = "CLARIFY"
            p.clarification = (
                "Which observation fits the ticket? "
                + " / ".join(phrases[:3])
                + " / None of these"
            )
            return [], [], current
        if (
            details
            and 1 < len(phrases) <= 48
            and details[-1] not in phrases
            and not re.search(r"pending|uncertain|unknown", details[-1], re.I)
        ):
            query_vec, *clues = embed([details[-1], *phrases])
            weights = {
                s: sum(a * b for a, b in zip(query_vec, v))
                for s, v in zip(phrases, clues)
            }
            best, runner = sorted(weights.values(), reverse=True)[:2]
            if best >= 0.25 and best - runner >= 0.10:
                ranked.sort(
                    key=lambda c: (
                        alignment(c) + weights.get((c.get("symptoms") or [""])[-1], 0)
                        if c["score"] >= 0.48
                        else -1
                    ),
                    reverse=True,
                )
    if not ranked:
        p.rejection_stage = "scope"
        return [], [], current
    service = ranked[0]["affected_system"]
    # Avoid mixing correction procedures across unrelated campus services.
    selected = [
        c
        for c in ranked
        if c["affected_system"] == service
        and c["is_synthetic"] == ranked[0]["is_synthetic"]
        and c["category"] == ranked[0]["category"]
        and c["score"] >= ranked[0]["score"] - 0.12
    ]
    if current and re.search(r"pending|uncertain|unknown", query, re.I):
        # Preserve plausible alternatives when a discriminating observation is missing.
        selected.sort(key=lambda c: c["score"], reverse=True)
        first = {}
        for c in selected:
            first.setdefault(c["root_cause"], c)
        selected = list(first.values()) + [
            c for c in selected if c not in first.values()
        ]
    sops = [
        s
        for s in sops
        if (
            s["title"].partition(" · ")[0].casefold() == service.casefold()
            and s["category"] == ranked[0]["category"]
            and s["is_synthetic"] == ranked[0]["is_synthetic"]
            and s["applicability"]
        )
    ]
    if not current and not p.matched:
        selected = [row for row in selected if compatible_observations(query, row)]
    selected = distinct_events(selected)
    if not current and not p.matched:
        p.reranked = rerank(query, selected, TEXT_FLOOR)
        selected = filter_relevant(p, selected, query)
    matches = selected[:5]
    if (
        not current
        and len(matches) > 1
        and len({c["root_cause"] for c in matches}) == 1
    ):
        # A generic symptom with two near-equal explanations needs a counterexample.
        alternative = next(
            (
                c
                for c in selected[5:]
                if c["root_cause"] != matches[0]["root_cause"]
                and c["score"] >= matches[0]["score"] - 0.035
            ),
            None,
        )
        if alternative:
            matches[-1] = alternative
    if sops:
        p.procedure_version = sops[0]["version"]
    # Contrast with one verified case of the same service with a different cause.
    # Never include this additional example in the timing or failure population.
    if (
        current
        and (not p.reply or "comparison" in p.reply.parts)
        and matches
        and matches[0]["score"] >= 0.48
        and len({c["root_cause"] for c in matches}) == 1
    ):
        matches[0]["comparison"] = db.execute(
            """
            select i.incident_id,i.affected_system,i.is_synthetic,i.symptoms,r.root_cause,i.xmin::text||'/'||r.xmin::text as row_version,
                   r.resolution_steps,r.failed_attempts,r.prevention_steps
            from incidents i join resolutions r using(incident_id)
            where i.status='Resolved' and r.verified and i.affected_system=%s
            and i.incident_id<>%s and r.root_cause<>%s and i.is_synthetic=%s
            order by (i.symptoms[1]=%s) desc nulls last,i.reported_at desc,i.incident_id limit 1
        """,
            (
                service,
                p.active,
                matches[0]["root_cause"],
                matches[0]["is_synthetic"],
                (current.get("symptoms") or [""])[0],
            ),
        ).fetchone()
    return matches, sops, current
