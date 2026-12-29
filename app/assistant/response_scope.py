"""Bound a response to requested findings independently of retrieval operations."""

import re
from typing import Literal
from pydantic import BaseModel, ConfigDict

Part = Literal[
    "causes",
    "fixes",
    "failures",
    "prevention",
    "duration",
    "history",
    "comparison",
    "procedure",
    "checks",
]
Style = Literal["focused", "plain", "full"]


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    parts: list[Part] = []
    excluded: list[Part] = []
    style: Style = "focused"


# Match intentions, not isolated words inside other requests ("time to fix",
# "failed fixes", "avoid repeating this", "what should we avoid?").
PARTS = {
    "causes": r"hypothes(?:is|es)|(?:probable|likely|possible|leading) explanation|what (?:(?:would|might|could|most likely) )?explains?|causes?|caused|causing|why|reasons?|triggers?|triggered|led to|root of|explain why|underlying issue|reasoning behind|brought (?:this|it|that) on|behind (?:this|it|that|the|live)|went wrong|culprit|origin|responsible for this happening|diagnos(?:is|e)",
    "fixes": r"solutions?|fix(?:ed|es|ing)?|resolv(?:e|ing)|resolution(?! time| duration)|remed(?:y|ies)|what worked|worked best|what helped|how .*?(?:resolved|handled|repaired|solved|fixed)|what (?:can|should|do) (?:i|we) do|what to do|how to (?:handle|address)|troubleshoot|solve|recover|repair|next steps?|recommend(?:ed|ations?)?|what now|steps|success rate|what to try|how .*? address|corrective actions?|best approach",
    "failures": r"failed attempts?|what failed|what (?:has|had) failed|failed fixes|which .*failed|failures(?: to avoid)?|what (?:did .*? )?try (?:that )?failed|what went unsuccessfully|(?:didn.t|did not|doesn.t|does not|never) work|unsuccessful|approach failed|what (?:should |do |must )?(?:we |i )?(?:avoid|skip|not (?:do|try))|what to avoid|didn.t help",
    "prevention": r"prevent\w*|avoid (?:this|it|recurrence|repeating|future)|stop .* happening|keep .* happening|stop .*recurring|avoidance",
    "duration": r"average|avg|mean(?! in)|mttr|duration|how long|time taken|time estimates?|estimated time|resolution time|time to (?:resolve|fix)|how much time|timing|minutes",
    "comparison": r"alternatives?|other (?:possibilities|explanations|causes)|what else|compare causes|comparison",
    "checks": r"diagnostic (?:checks?|steps?)|how .*?(?:verify|confirm|diagnose)|what (?:should|can|do|would|could|to|checks).*?(?:check|verify|confirm)|what to check|what should .*? look for|checks",
    "procedure": r"sops?|procedures?|escalat\w*|who (?:to|should .*?) contact",
    "history": r"has .*happened before|similar (?:history|incidents|cases|tickets) only|precedents?|has .*occurred before",
}
ALL = list(PARTS)


def hits(patterns, q):
    return [k for k, v in patterns.items() if re.search(r"\b(?:" + v + r")\b", q)]


def interpret(q, prior):
    plain = bool(
        re.search(
            r"\b(simple|simpler|plain|simplify|layman\w*|easier|rephrase|in other words|what does (?:that|it|this) mean)\b",
            q,
        )
    )
    full = bool(
        re.search(
            r"\b(?:(?:full|complete|entire|detailed|comprehensive) (?:analysis|report|investigation|breakdown|picture|briefing|recovery plan)|everything|investigate|full details|deep dive)\b",
            q,
        )
    )
    excluded = []

    def cut(m):
        # "without a ledger entry" is a symptom, not a section exclusion.
        topics = hits(PARTS, m[1])
        if not topics:
            return m[0]
        excluded.extend(topics)
        return " "

    clean = re.sub(
        r"\b(?:without|except(?: for)?|exclude|excluding|skip|omit|leave out|no|"
        r"not(?= (?:the )?(?:fix|solution|cause|step|prevention|duration|fail|timing|procedure))|"
        r"don.t (?:include|show|give|mention))\s+([^,.?!]+?)"
        r"(?=\s+(?:but|just|only|tell|show|give|include|and (?:identify|explain|find|give|show|how|what|why))\b|[,.?!]|$)",
        cut,
        q,
    )
    clean = re.sub(
        r"\b(?:time to|(?:how long|how much time) .*? to) (?:resolve|fix)\b",
        "duration",
        clean,
    )
    clean = re.sub(
        r"\b(?:failed|unsuccessful) (?:fixes|solutions|actions|steps)\b",
        "failed attempts",
        clean,
    )
    clean = re.sub(r"\b(?:alternative|other) causes?\b", "alternative", clean)
    clean = re.sub(
        r"\b(?:prevention|preventive|preventative) steps\b", "prevention", clean
    )
    clean = re.sub(
        r"\b(?:what does (?:that|it|this) mean|what do you mean)\b", "", clean
    )
    clean = re.sub(
        r"\b(?:diagnostic steps?|steps? (?:to|for) (?:check|verify|diagnose))\b",
        "checks",
        clean,
    )
    clean = re.sub(
        r"\b(?:steps?|fixes|solutions|approaches) (?:that )?failed\b",
        "failed attempts",
        clean,
    )
    clean = re.sub(
        r"\bwhat (?:can|should|do) (?:i|we) do to (?:prevent|avoid)\b", "prevent", clean
    )
    clean = re.sub(
        r"\b(?:how (?:do|can|should) (?:i|we) )?avoid .*? (?:again|recurring)\b",
        "prevent",
        clean,
    )
    # A comparison to a prior service failure is not a request for failed interventions.
    clean = re.sub(
        r"\b(?:previous|earlier|prior|past) (?:[\w-]+ ){1,3}failures\b",
        "previous incidents",
        clean,
    )
    parts = hits(PARTS, clean)

    if plain and not parts:
        parts = prior.get("reply", {}).get("parts", []) or ["causes"]
    if full and (not parts or not re.search(r"\b(?:only|just)\b", q)):
        parts = ALL
    elif parts:
        full = False
    return Reply(
        parts=[k for k in parts if k not in excluded],
        excluded=list(dict.fromkeys(excluded)),
        style="full" if full and not excluded else "plain" if plain else "focused",
    )


def resolve(request, model, *, allow_model):
    """A model can fill an implicit request. It cannot expand a clear one."""
    if (
        request.parts
        or request.excluded
        or not allow_model
        or not model
        or model.action != "investigate"
    ):
        return request
    parts = list(dict.fromkeys(k for k in model.parts if k not in model.excluded))
    return Reply(
        parts=parts,
        excluded=model.excluded,
        style="plain" if model.style == "plain" else "focused",
    )
