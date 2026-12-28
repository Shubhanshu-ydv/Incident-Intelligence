"""Check free-text diagnostic evidence before fetching a branch-specific example."""

from functools import lru_cache
from . import BASE, build
from app.retrieval.model import embed


@lru_cache(maxsize=4)
def reference_vectors(service):
    # Only public, versioned observations. No user text is cached.
    rows = [r for r in build() if r["service"] == service and r["branch"] in BASE]
    vectors = embed([r["observation"] for r in rows])
    return [(row["branch"], vector) for row, vector in zip(rows, vectors, strict=True)]


def supports_candidate(text, branch):
    """Veto a weak or contradicted proposal. Only a provider may choose a replacement."""
    service = BASE[branch]["service"]
    query = embed([text])[0]
    best = {}
    for code, vector in reference_vectors(service):
        score = sum(a * b for a, b in zip(query, vector))
        best[code] = max(best.get(code, -1), score)
    candidate = best.get(branch, -1)
    return candidate >= 0.26 and max(best.values(), default=0) - candidate < 0.11
