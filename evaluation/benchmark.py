"""Read-only service retrieval benchmark on the CU-5.0 verified event set."""

from collections import defaultdict
from pathlib import Path
from time import perf_counter
import csv
import json
import re

import numpy as np
import psycopg

from app.db.config import check
from app.retrieval.reranker import encoder as english
from evaluation.encoders import BGE, E5, MINILM, MMARCO, documents, encoder, index

ROOT = Path(__file__).parent


def questions():
    with (ROOT / "queries.psv").open(encoding="utf8") as f:
        return list(csv.DictReader(f, delimiter="|"))


def lexical(rows, texts):
    """Use the production PostgreSQL analyzer without exposing non-synthetic data."""
    tokens = [
        " | ".join(list(dict.fromkeys(re.findall(r"[a-z0-9]{3,}", q.lower())))[:48])
        or "unmatched"
        for q in texts
    ]
    scores = np.zeros((len(tokens), len(rows)), dtype=np.float32)
    positions = {r["id"]: i for i, r in enumerate(rows)}
    with psycopg.connect(**check()) as db:
        db.execute("set transaction isolation level repeatable read read only")
        db.execute("set local role ii_api")
        db.execute("set local statement_timeout='40s'")
        docs = dict(
            db.execute("""
            select j.source, j.content from jobs j join incidents i on j.source=i.incident_id
            join resolutions r on r.incident_id=i.incident_id
            where i.is_synthetic and i.history_edition='CU-5.0' and i.status='Resolved'
              and r.verified and j.kind='incidents'
        """).fetchall()
        )
        if docs != {r["id"]: r["text"] for r in rows}:
            raise ValueError("Local and installed CU-5.0 records differ")
        for start in range(0, len(tokens), 40):
            batch = db.execute(
                """
                with d as materialized (
                    select source,to_tsvector('english',content) words
                    from jobs where source=any(%s)
                ), q as materialized (
                    select n, to_tsquery('english',v) terms
                    from unnest(%s::text[]) with ordinality a(v,n)
                )
                select n, source, ts_rank_cd(words,terms) from q cross join d
                where words @@ terms
            """,
                (list(positions), tokens[start : start + 40]),
            )
            for n, source, rank in batch:
                scores[start + n - 1, positions[source]] = rank
    return scores


def rank(scores):
    return np.argsort(-scores, kind="stable")


def hybrid(dense, word, *, pure_rrf=False):
    """Reproduce search candidate scoring before relevance thresholds."""
    fusion = np.zeros(len(dense))
    positive = np.lexsort((-dense, -word))
    for ids in (rank(dense)[:80], positive[word[positive] > 0][:80]):
        fusion[ids] += 1 / (61 + np.arange(len(ids)))
    candidates = np.flatnonzero(fusion)
    score = fusion if pure_rrf else dense + 0.8 * fusion
    return candidates[rank(score[candidates])]


def distinct(ids, rows):
    seen = set()
    for i in ids:
        if rows[i]["event"] not in seen:
            seen.add(rows[i]["event"])
            yield i


def measure(ids, rows, relevant):
    events = [(rows[i]["event"], rows[i]["service"]) for i in ids[:5]]
    hits = [i for i, event in enumerate(events, 1) if event in relevant]
    ideal = sum(1 / np.log2(i + 1) for i in range(1, min(5, len(relevant)) + 1))
    return dict(
        hit5=float(bool(hits)),
        recall5=len(hits) / len(relevant),
        mrr5=1 / hits[0] if hits else 0.0,
        ndcg5=sum(1 / np.log2(i + 1) for i in hits) / ideal,
    )


def ordered(predict, query, top, rows):
    scores = predict([(query, rows[i]["pair"]) for i in top[:10]])
    if len(scores) != min(len(top), 10) or not np.isfinite(scores).all():
        raise ValueError("Invalid pair scores")
    return [top[i] for i in rank(scores)]


def main(*, fusion_only=False):
    rows, queries = documents(), questions()
    labels = defaultdict(set)
    for row in rows:
        labels[row["service"]].add((row["event"], row["service"]))
    if any(q["service"] not in labels for q in queries):
        raise ValueError("Unknown expected service")
    texts = [q["question"] for q in queries]
    words = lexical(rows, texts)
    results = defaultdict(list)

    def record(key, i, ids, compute_ms=None):
        query = queries[i]
        metrics = measure(ids, rows, labels[query["service"]])
        results[key].append(dict(group=query["group"], ms=compute_ms, **metrics))

    for i, word in enumerate(words):
        ranked = [idx for idx in rank(word) if word[idx] > 0]
        record("keyword", i, list(distinct(ranked, rows)))
    pair_models = {"ms-marco": english()}
    if not fusion_only:
        pair_models["mMARCO"] = encoder(MMARCO)
    for predict in pair_models.values():
        predict([("warmup", "warmup")])
    for name in (MINILM,) if fusion_only else (MINILM, BGE, E5):
        encode = encoder(name)
        vectors = index(name, rows, encode)
        encode(["warmup"], query=True)
        for i, query in enumerate(texts):
            start = perf_counter()
            cosine = vectors @ encode([query], query=True)[0]
            vector = list(distinct(rank(cosine), rows))
            record(name + "/vector", i, vector, (perf_counter() - start) * 1000)
            top = list(distinct(hybrid(cosine, words[i]), rows))
            record(name + "/hybrid", i, top)
            if fusion_only:
                fused = list(distinct(hybrid(cosine, words[i], pure_rrf=True), rows))
                record(name + "/rrf", i, fused)
                record(
                    name + "/rrf-ms-marco",
                    i,
                    ordered(pair_models["ms-marco"], query, fused, rows),
                )
            for label, predict in pair_models.items():
                start = perf_counter()
                reordered = ordered(predict, query, top, rows)
                record(
                    name + "/" + label, i, reordered, (perf_counter() - start) * 1000
                )
        print("Finished", name, flush=True)
    summary = {}
    for method, records in results.items():
        summary[method] = {}
        for group in ("all", "english", "hinglish", "typo"):
            subset = [r for r in records if group == "all" or r["group"] == group]
            stats = {
                k: round(float(np.mean([r[k] for r in subset])), 5)
                for k in ("hit5", "recall5", "mrr5", "ndcg5")
            }
            if subset[0]["ms"] is not None:
                stats["stage_p95_ms"] = round(
                    float(np.percentile([r["ms"] for r in subset], 95)), 1
                )
            summary[method][group] = dict(n=len(subset), **stats)
        print(method, summary[method]["all"], summary[method]["hinglish"]["hit5"])
    path = ROOT / "results" / ("fusion.json" if fusion_only else "retrieval.json")
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fusion-only",
        action="store_true",
        help="Compare pure RRF and cosine-weighted fusion with MiniLM.",
    )
    main(**vars(parser.parse_args()))
