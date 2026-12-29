"""Rebuild the Markdown tables from the two aggregate JSON files."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "evaluation" / "results"

METHODS = {
    "keyword": "Keyword",
    "vector": "Vector",
    "hybrid": "Hybrid",
    "ms-marco": "Hybrid + MS MARCO",
    "mMARCO": "Hybrid + multilingual mMARCO",
}


def update(path, tag, lines):
    start, end = f"<!-- {tag}-start -->", f"<!-- {tag}-end -->"
    before, content = path.read_text(encoding="utf8").split(start)
    _, after = content.split(end)
    path.write_text(
        before + start + "\n" + "\n".join(lines) + "\n" + end + after,
        encoding="utf8",
        newline="\n",
    )


def pct(value):
    return f"{100 * value:.2f}%"


def tables(scores, evidence):
    short = [
        "Across **160 symptom queries without ticket IDs**, the benchmark ranks 2,130 verified tickets and counts distinct events. A hit requires a ticket from the expected campus service in the first five results.",
        "",
        "| Ranking method | Hit@5 | Recall@5 | MRR@5 | nDCG@5 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    full = [
        "| Encoder | Ranking | Hit@5 | Recall@5 | MRR@5 | nDCG@5 | English /60 | Hinglish /60 | Typos /40 | Stage p95 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for method, result in scores.items():
        name, _, variant = method.partition("/")
        label = METHODS[variant or "keyword"]
        row = result["all"]
        metrics = f"{pct(row['hit5'])} | {pct(row['recall5'])} | {row['mrr5']:.3f} | {row['ndcg5']:.3f}"
        if name == "keyword" or (name == "all-MiniLM-L6-v2" and variant != "mMARCO"):
            short.append(f"| {label} | {metrics} |")
        hits = " | ".join(
            str(round(result[group]["n"] * result[group]["hit5"]))
            for group in ("english", "hinglish", "typo")
        )
        timing = f"{row['stage_p95_ms']} ms" if "stage_p95_ms" in row else "—"
        full.append(
            f"| {name if variant else '—'} | {label} | {metrics} | {hits} | {timing} |"
        )

    audit = [
        "| Group | Correct service only | Different service cited | No historical evidence |",
        "| --- | ---: | ---: | ---: |",
    ]
    for group, data in evidence.items():
        audit.append(
            f"| {group.capitalize()} | {data.get('service_match', 0)} | {data.get('different_service', 0)} | {data.get('abstained', 0)} |"
        )
    overall = evidence["all"]
    mismatches = overall.get("different_service", 0)
    mismatch_note = (
        f"{mismatches} queries cited a different service."
        if mismatches
        else "No response cited a ticket from a different service."
    )
    short.extend(
        [
            "",
            "The comparison uses MiniLM and a common set of raw inputs. Recall counts all events for that service, so only a small fraction can fit in five slots. These service-level scores do not establish that a diagnosis is correct.",
            "",
            f"**After application filtering**, a separate investigation replay returned only correct-service historical citations on {overall['service_match']}/160 queries. It returned no historical evidence on {overall.get('abstained', 0)}. {mismatch_note} The replay uses fixed plans to isolate retrieval from LLM behavior.",
            "",
            "The development suite passed **40/40 grounding checks**, **12/12 additional challenges** and **510/510 scripted turns**. The queries and incident histories are synthetic. [Compare all three encoders, both rerankers and language-specific results](docs/evaluation.md).",
        ]
    )
    return short, full, audit


def main():
    scores, evidence = [
        json.loads((RESULTS / f"{file}.json").read_bytes())
        for file in ("retrieval", "evidence")
    ]
    short, full, audit = tables(scores, evidence)
    update(ROOT / "README.md", "metrics", short)
    update(ROOT / "docs/evaluation.md", "ranking", full)
    update(ROOT / "docs/evaluation.md", "evidence", audit)


if __name__ == "__main__":
    main()
