"""Render only requested sections from already authorized evidence."""

from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from app.assistant.plain_causes import PLAIN_CAUSES


def focused(
    cases,
    reply,
    current=None,
    sop=None,
    mean_line=None,
    label=None,
    single=False,
    query=None,
):
    refs = [c["incident_id"] for c in cases]
    n = len(cases)
    primary = cases[0]
    sections = {}
    parts = reply.parts
    subject = label or (
        current["incident_id"] if current else primary["affected_system"]
    )
    if current and len(parts) > 1:
        subject += " · " + primary["affected_system"]

    def add(key, title, value):
        sections[key] = title + "\n" + value

    if "causes" in parts:
        counts = Counter(c["root_cause"] for c in cases if c.get("root_cause"))
        if not counts:
            text = "No cause was documented."
        else:

            def wording(cause):
                bare = cause.rstrip(".")
                return PLAIN_CAUSES.get(bare, bare) if reply.style == "plain" else bare

            cause, count = counts.most_common(1)[0]
            if single:
                text = wording(cause) + "."
            elif len(counts) > 1:
                lines = []
                choices = counts.most_common(3)
                # A near tie among selected examples is a poor reason to declare
                # a diagnosis. Compare distinguishing observations directly.
                cues = {}
                if (
                    query
                    and not current
                    and len(counts) == 2
                    and choices[0][1] - choices[1][1] <= 1
                    and all(c.get("is_synthetic") and c.get("symptoms") for c in cases)
                ):
                    from app.retrieval.model import embed

                    examples = [
                        next(c for c in cases if c["root_cause"] == cause)
                        for cause, _ in choices
                    ]
                    clues = [c["symptoms"][-1] for c in examples]
                    if len(set(clues)) == 2:
                        vec, *vectors = embed([query, *clues])
                        scores = [sum(a * b for a, b in zip(vec, v)) for v in vectors]
                        cues = dict(zip([c["root_cause"] for c in examples], clues))
                        if scores[1] > scores[0]:
                            choices.reverse()
                        lines.append(
                            "Compare the reported symptoms with these historical observations."
                        )
                for value, num in choices:
                    example = next(
                        c["incident_id"] for c in cases if c.get("root_cause") == value
                    )
                    citation = f" · {example}" if not current else ""
                    cue = f"“{cues[value]}” — " if cues else ""
                    lines.append(f"{cue}{wording(value)} ({num} of {n}{citation}).")
                if not current and "score" in primary:
                    lines.append(
                        "These are selected examples. Counts do not estimate the likelihood of a cause."
                    )
                if len(counts) > 3:
                    lines.append(f"{len(counts) - 3} additional causes were recorded.")
                if sum(v == count for v in counts.values()) > 1:
                    lines.insert(0, "The evidence is tied. No single cause stands out.")
                text = "\n".join(lines)
            else:
                text = f"{wording(cause)}. Recorded in {count} of {n} similar verified cases."
            if current:
                text += " The current root cause still needs confirmation."
                if len(counts) > 1 or any(
                    "pending" in x.lower() for x in current.get("symptoms") or []
                ):
                    text += " Evidence is insufficient for a confident diagnosis. Match counts are not probabilities."
        add("causes", "Possible cause" if current else "Recorded causes", text)
    if "fixes" in parts:
        actions = {}
        for case in cases:
            steps = case.get("resolution_steps") or []
            if steps:
                actions.setdefault(steps[0], case)
        lines = []
        for step, case in list(actions.items())[:3]:
            cue = (
                case["root_cause"]
                if "causes" not in reply.excluded and "causes" not in parts
                else (case.get("symptoms") or [""])[-1]
            )
            condition = (
                (
                    "If confirmed, "
                    if len(actions) == 1
                    else f"If confirmed — {cue.rstrip('.')}. "
                )
                if current or (not single and len(actions) > 1)
                else ""
            )
            lines.append(
                condition
                + (
                    step[:1].lower() + step[1:]
                    if condition == "If confirmed, "
                    else step
                ).rstrip(".")
                + f". ({case['incident_id']})"
            )
        if current and len(parts) > 1 and len(actions) == 1:
            steps = next(iter(actions.values()))["resolution_steps"]
            if len(steps) > 1:
                lines.append("Verify — " + steps[-1].rstrip(".") + ".")
        if len(actions) > 3:
            lines.append(
                f"{len(actions) - 3} other fixes are documented. Narrow the search for more detail."
            )
        if sop and "procedure" not in parts and "procedure" not in reply.excluded:
            lines.append("Reference · " + sop["sop_id"])
            refs.append(sop["sop_id"])
        add(
            "fixes",
            "Previously worked" if current else "Verified fixes",
            "\n".join(lines) if actions else "No verified fix was recorded.",
        )
    if "failures" in parts:
        failures = Counter(
            x for c in cases for x in set(c.get("failed_attempts") or [])
        )
        failed = sum(bool(c.get("failed_attempts")) for c in cases)
        lines = (
            [f"{failed} of {n} matches recorded failed attempts."]
            if failed and not single
            else []
        )
        lines.extend(
            x.rstrip(".")
            + (
                "."
                if len(failures) == 1
                else f" ({count} {'case' if count == 1 else 'cases'})."
            )
            for x, count in failures.most_common(3)
        )
        add(
            "failures",
            "Failed attempts",
            "\n".join(lines) or "No failed attempts were documented in these cases.",
        )
    if "prevention" in parts:
        measures = dict.fromkeys(
            x for c in cases for x in c.get("prevention_steps") or []
        )
        add(
            "prevention",
            "Prevention",
            "\n".join(x.rstrip(".") + "." for x in list(measures)[:3])
            or "No preventive measures were documented.",
        )
    if "duration" in parts:
        if not mean_line:
            values = [
                r["resolution_time_minutes"]
                for r in cases
                if r.get("resolution_time_minutes") is not None
            ]
            if single and values:
                mean_line = f"{values[0]} minutes."
            elif values:
                avg = (Decimal(sum(values)) / len(values)).quantize(
                    Decimal(".01"), rounding=ROUND_HALF_UP
                )
                mean_line = f"Average resolution time across {len(values)} verified cases · {avg} minutes."
            else:
                mean_line = "No resolution time was recorded."
        if current and len(parts) > 1:
            mean_line += "\n" + " · ".join(
                f"{c['incident_id']} ({c['resolution_time_minutes']} min)"
                for c in cases
                if c.get("resolution_time_minutes") is not None
            )
        add("duration", "Resolution time", mean_line)
    if "comparison" in parts:
        other = next(
            (c for c in cases if c["root_cause"] != primary["root_cause"]), None
        ) or primary.get("comparison")
        text = "No distinct alternative was verified in the available cases."
        if other:
            key = other["incident_id"]
            cue = (other.get("symptoms") or [""])[-1]
            text = f"{other['root_cause'].rstrip('.')}. ({key})"
            if cue:
                text += "\nReported sign — " + cue.rstrip(".") + "."
            if key not in refs:
                refs.append(key)
        add("comparison", "Alternative to check", text)
    if "history" in parts:
        add(
            "history",
            "Verified history",
            f"{n} matching {primary['affected_system']} records · "
            + ", ".join(refs[: min(n, 5)])
            + (" …" if n > 5 else ""),
        )
    if "checks" in parts:
        checks = (
            (sop or {}).get("diagnostic_steps") or primary.get("diagnostic_steps") or []
        )
        add(
            "checks",
            "Diagnostic checks",
            "\n".join(checks) or "No checks were documented.",
        )
        if (
            sop
            and checks
            and "procedure" not in reply.excluded
            and sop["sop_id"] not in refs
        ):
            refs.append(sop["sop_id"])
    if "procedure" in parts:
        text = "No matching procedure was found."
        if sop:
            if sop["sop_id"] not in refs:
                refs.append(sop["sop_id"])
            text = (
                sop["sop_id"]
                + " · "
                + sop["title"]
                + "\n"
                + (
                    sop.get("escalation")
                    or sop.get("verification")
                    or "No escalation guidance recorded."
                )
            )
        add("procedure", "Procedure and escalation", text)
    # Keep the matching procedure as a secondary source for historical
    # research. No procedure content is added to a focused diagnosis.
    if (
        sop
        and ("history" in parts or (not current and not label and "causes" in parts))
        and "procedure" not in reply.excluded
        and sop["sop_id"] not in refs
    ):
        refs.append(sop["sop_id"])
    if (
        not sections
        or set(parts) != set(sections)
        or set(sections).intersection(reply.excluded)
    ):
        return "Please specify which findings to include.", [], None
    return "\n\n".join([subject, *[sections[k] for k in parts]]), refs, None
