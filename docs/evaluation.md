# Evaluating IncidentAtlas

[See the separate end-to-end assistant evaluation](assistant-evaluation.md) for live-provider runs, offline results and multi-turn checks.

[Project overview](../README.md) · [Raw ranking scores](../evaluation/results/retrieval.json) · [Evidence audit](../evaluation/results/evidence.json) · [Query labels](../evaluation/queries.psv)

## What the benchmark asks

Can the retriever find a prior event from the right campus service when the user gives a symptom without a ticket ID? A student may write “bank se fees kat gyi” while historical records describe a debit. To make that gap visible, each retrieval method receives the same original question, including misspellings. No model rewrites it first.

The [160 scored queries](../evaluation/queries.psv) cover 30 services. They were written separately from the incident generator using AI assistance. Labels name the expected service. They have not been reviewed by an independent help-desk team. They share the campus vocabulary of the synthetic history, so the scores may overstate generalization. Keep these examples as a development set. A future blind test should use independently collected questions and human relevance judgments for individual incidents.

## Ranking results

<!-- ranking-start -->
| Encoder | Ranking | Hit@5 | Recall@5 | MRR@5 | nDCG@5 | English /60 | Hinglish /60 | Typos /40 | Stage p95 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| — | Keyword | 82.50% | 4.71% | 0.758 | 0.668 | 53 | 56 | 23 | — |
| all-MiniLM-L6-v2 | Vector | 88.12% | 5.10% | 0.800 | 0.719 | 56 | 52 | 33 | 13.0 ms |
| all-MiniLM-L6-v2 | Hybrid | 89.38% | 5.20% | 0.805 | 0.731 | 56 | 54 | 33 | — |
| all-MiniLM-L6-v2 | Hybrid + MS MARCO | 91.25% | 5.56% | 0.866 | 0.792 | 56 | 57 | 33 | 118.1 ms |
| all-MiniLM-L6-v2 | Hybrid + multilingual mMARCO | 91.88% | 5.63% | 0.873 | 0.798 | 57 | 55 | 35 | 445.0 ms |
| bge-small-en-v1.5 | Vector | 84.38% | 4.60% | 0.774 | 0.665 | 54 | 53 | 28 | 19.5 ms |
| bge-small-en-v1.5 | Hybrid | 85.62% | 4.66% | 0.789 | 0.675 | 55 | 54 | 28 | — |
| bge-small-en-v1.5 | Hybrid + MS MARCO | 87.50% | 5.22% | 0.839 | 0.748 | 55 | 55 | 30 | 124.4 ms |
| bge-small-en-v1.5 | Hybrid + multilingual mMARCO | 87.50% | 5.20% | 0.820 | 0.740 | 55 | 56 | 29 | 461.0 ms |
| multilingual-e5-small | Vector | 83.75% | 4.51% | 0.766 | 0.655 | 50 | 49 | 35 | 17.5 ms |
| multilingual-e5-small | Hybrid | 86.88% | 4.89% | 0.798 | 0.701 | 52 | 51 | 36 | — |
| multilingual-e5-small | Hybrid + MS MARCO | 90.62% | 5.40% | 0.860 | 0.774 | 54 | 53 | 38 | 120.8 ms |
| multilingual-e5-small | Hybrid + multilingual mMARCO | 91.25% | 5.33% | 0.872 | 0.771 | 54 | 54 | 38 | 460.8 ms |
<!-- ranking-end -->

**Model decision.** MiniLM with MS MARCO found the expected service for 146 of 160 queries and 57 of 60 Hinglish queries. Switching just the reranker to mMARCO added one overall hit but lost two Hinglish hits. Its measured reranking p95 was 445 ms compared with 118 ms. The existing MiniLM and MS MARCO combination stays enabled. E5 with MS MARCO did best on the typo subset alongside E5 with mMARCO, recovering 38 of 40 queries. Re-indexing is unnecessary for this release.

All scores are macro averages over queries. Language columns count questions with a relevant result in the first five.

- **Hit@5** measures the share of questions with at least one correct-service event among the first five results.
- **Recall@5** divides relevant retrieved events by all verified events for that service. A service with 80 relevant events has a maximum recall of 6.25% at five. The absolute values reflect this broad definition.
- **MRR@5** gives one point for a first-place match, half for a second-place match and zero when no relevant event appears in the first five.
- **nDCG@5** rewards relevant items near the top, with binary service relevance and an ideal list as the denominator.

### Does pure reciprocal rank fusion help?

A [paired MiniLM experiment](../evaluation/results/fusion.json) used the same 160 raw queries, candidate limit and event deduplication. Pure RRF orders by the sum of reciprocal ranks alone.

| Ranking | Hits at 5 | MRR@5 | Recall@5 |
| --- | ---: | ---: | ---: |
| Cosine with RRF | 143/160 | 0.805 | 5.20% |
| Pure RRF | 142/160 | 0.811 | 5.23% |
| Cosine with RRF and MS MARCO | 146/160 | 0.866 | 5.56% |
| Pure RRF and MS MARCO | 144/160 | 0.857 | 5.65% |

Pure RRF improved recall slightly. The existing reranked method retained the higher first-hit rate and MRR, so the application keeps its current weighting. These differences are small on this set.

### How the comparison works

1. Load 2,130 verified, resolved historical tickets from CU-5.0. Verify their indexed text against PostgreSQL under the application role. Exclude open reports, unverified resolutions, procedures, casebook examples and answer labels from candidate text.
2. Compare lexical ranking using PostgreSQL English full-text search and `ts_rank_cd` with cosine ranking over locally computed, normalized vectors. MiniLM uses mean pooling. BGE uses the first token with a retrieval instruction on queries. Multilingual E5 uses masked mean pooling and separate query and passage prefixes.
3. The hybrid method takes up to 80 candidates from each ranking and adds 0.8 times the reciprocal rank fusion score to cosine similarity. The fusion constant is 60. Ties use deterministic ticket ordering, with cosine breaking lexical ties in the hybrid method.
4. Collapse repeated reports to one result per event. Credit requires the actual returned ticket to match the expected service. An event shared between services cannot earn credit through a different ticket.
5. Cross-encoders reorder the first ten distinct candidates using the service and symptoms. This controlled comparison omits interactive clarification, ticket-specific filters and relevance rejection so their effects can be examined separately.

Timing measures a warmed, two-thread CPU run on a development machine with concurrent work. Vector p95 includes query encoding, local scoring, sorting and event deduplication. Cross-encoder p95 measures just the additional top-ten reranking stage. These timings exclude index creation, network latency and answer generation. They are not comparable to end-to-end request latency.

### What reaches the user after filtering?

<!-- evidence-start -->
| Group | Correct service only | Different service cited | No historical evidence |
| --- | ---: | ---: | ---: |
| All | 136 | 0 | 24 |
| English | 48 | 0 | 12 |
| Hinglish | 53 | 0 | 7 |
| Typo | 35 | 0 | 5 |
<!-- evidence-end -->

The [initial replay](https://github.com/Shubhanshu-ydv/Incident-Intelligence/blob/f63a063df97a72b016e2a69667dbbb31142b7f4c/evaluation/results/evidence.json) gave 95 expected-service results, 60 abstentions and five wrong-service citations. After examining these failures, we added conservative spelling correction using the campus vocabulary and checked explicit service references before ranking investigation results. The [prior replay](https://github.com/Shubhanshu-ydv/Incident-Intelligence/blob/9bc9198e158b037d1c2e45ccc752c5b6d7aea753/evaluation/results/evidence.json) yielded 114 expected-service results and 46 abstentions. The new run returned 136 expected-service results and 24 abstentions after adding symptom translation and spelling improvements. Hinglish increased from 33 to 53 and typos from 32 to 35. English decreased from 49 to 48. The similarity and pair score thresholds stayed unchanged.

Of the 24 abstentions, seven had no compatible candidate above the minimum similarity needed for acceptance and 17 lacked enough additional support. These are rejection stages, not judgments about whether a valid fix existed. The development queries informed these changes. A separate blind evaluation is still needed.

For this second test, [evidence_audit.py](../evaluation/evidence_audit.py) forces a read-only investigation plan for each question and runs the application retrieval, query normalization, filtering and answer path. The planner and external generation are bypassed. A match requires at least one verified historical citation and all such citations to come from the expected service. An abstention has no verified historical citation. A different-service result contains a citation outside the expected service. These counts do not grade root-cause accuracy, every sentence of a response or live LLM behavior.

### Document length

Using the MiniLM tokenizer with truncation disabled, including special tokens, the longest indexed incident was 117 tokens across 2,430 tickets. The longest procedure was 60 tokens across 30 documents, and the longest diagnostic example was 39 tokens across 106 cases. None exceeded 256 tokens. These figures cover the synthetic snapshot. Longer user reports still require monitoring.

## Regression checks

| Check | Observed result | Scope |
| --- | ---: | --- |
| Grounding fixtures | 40/40 | Known, ambiguous and unsupported investigations |
| Additional retrieval cases | 12/12 | Free-text positives and unsupported reports |
| Dialogue suite | 510/510 turns | Scripted, local planning across 470 scenarios |
| [Paired lookups](../evaluation/followups.psv) | 40/40 turns | 20 ticket lookups and their follow-ups |
| [Ambiguous prompts](../evaluation/uncertain.txt) | 40/40 | Clarification or insufficient evidence with no sources |
| [Unsupported reports](../evaluation/unsupported.txt) | 30/30 | Forced investigation must abstain |
| [Indirect prompt injection](../tests/fixtures/injections.txt) | 30/30 payloads | Edited ticket fields, procedure text and historical actions excluded from model input |

The [local database harness](../tests/local_db.py) now runs the complete unit and integration suite and invokes the rolled-back permission checks in CI. [Ticket flow tests](../tests/test_ticket_flow.py) create private tickets through the real FastAPI routes, simulate Supabase identity, force transaction failures and verify access from a second account. These are development checks. The 510-turn suite includes 40 Hinglish and 50 typo variations that exercise structured lookups. In the first 40 ambiguous cases, four returned a broad list or an empty search. The offline fallback was adjusted and the same cases were rerun. The injection tests also reject a mocked model's attempt to change incident status. They do not demonstrate immunity to every attack.

## Reproduce the run

Complete [local setup](../README.md#local-setup) on a dedicated CU-5.0 installation. Run from the project root with external model calls disabled. The comparison downloads checksum-pinned, quantized ONNX files for [BGE](https://huggingface.co/Xenova/bge-small-en-v1.5), [multilingual E5](https://huggingface.co/Xenova/multilingual-e5-small) and [mMARCO](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1) into the ignored model directory. The regular workspace needs only MiniLM and its default cross-encoder.

```sh
python -m evaluation.benchmark
python -m evaluation.benchmark --fusion-only
python -m evaluation.evidence_audit
python -m evaluation.report
python -m evaluation.checks
python -m evaluation.verify_grounding
python -m evaluation.verify_challenge
python -m evaluation.dialogue_suite
python -m unittest tests.test_injection tests.test_benchmark
```

The first three commands replace the aggregate JSON reports in `evaluation/results/`. The report command rebuilds the score tables in this guide and the README. Raw per-turn output and cached embeddings remain local. The database sessions used for evaluation are read-only. The benchmark leaves the application index and model selection unchanged.
