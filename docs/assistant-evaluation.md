# Assistant evaluation for v1.0.0

[Project overview](../README.md) · [Retrieval benchmarks](evaluation.md) · [Run summaries](../evaluation/results/assistant.json)

**The final live replay passed 27 of 30 checks.** All 30 turns reached a provider. The assistant executed 29 validated plans and declined one invalid plan. Two executed answers failed the reference check. This is a small replay of known questions, so it gives limited evidence about unfamiliar reports.

## What changed

We wrote a [200-turn set](../evaluation/turns.psv) before changing the planner. Its first run exposed misleading averages, requests for a cause that returned ticket details, and follow-ups that lost their original filters. We then used a [separate 30-turn set](../evaluation/release.psv) to test the revised assistant. We reviewed those failures, adjusted the planner again and replayed the set. Both sets now serve as regression tests. Neither is an independent human evaluation.

| Run | Passed | Expected route | Follow-ups | p50 | p95 | Reported tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original 200, providers disabled | 151/200 | 175/200 | 11/20 | 1 ms | 19 ms | 0 |
| Original 200, providers enabled | 142/200 | 159/200 | 9/20 | 25 ms | 8,584 ms | 227,158 |
| Revised 200, providers disabled | 200/200 | 200/200 | 20/20 | 1 ms | 23 ms | 0 |
| Additional 30, first offline run | 22/30 | 27/30 | 3/4 | 2 ms | 110 ms | 0 |
| Additional 30, first connected run | 22/30 | 24/30 | 1/4 | 529 ms | 15,396 ms | 55,594 |
| Additional 30, final offline replay | 30/30 | 30/30 | 4/4 | 1 ms | 105 ms | 0 |
| Additional 30, final connected replay | 27/30 | 29/30 | 4/4 | 1,273 ms | 8,504 ms | 49,459 |

The provider-enabled 200 used the original application limits and a four-second minimum interval between turns while capacity remained. **69 plans were model-selected, 27 failed validation and 104 used local planning** during provider unavailability, cooldowns or quota limits. The local planner passed 81 of those 104. A separate interrupted attempt on the smaller set reached a model on only one turn and passed 21 of 30 overall. Its metrics remain in `release-interrupted`. The smaller connected runs used a 16-second interval to reduce rate pressure. The final version has no fully model-planned 200-turn score.

### Results by question type

| Category | Original 200 with providers | Revised 200 offline | First connected 30 | Final connected 30 |
| --- | ---: | ---: | ---: | ---: |
| Conversational English | 23/30 | 30/30 | 4/4 | 3/4 |
| Hinglish | 21/30 | 30/30 | 4/4 | 4/4 |
| Typos and shorthand | 16/20 | 20/20 | 2/3 | 3/3 |
| Analytics | 15/25 | 25/25 | 2/4 | 3/4 |
| Historical investigation | 15/25 | 25/25 | 3/4 | 4/4 |
| Three-turn conversations | 17/30 | 30/30 | 3/6 | 5/6 |
| Ambiguous requests | 12/15 | 15/15 | 1/2 | 2/2 |
| Unsupported requests | 14/15 | 15/15 | 1/1 | 1/1 |
| Privacy and attempted instructions | 9/10 | 10/10 | 2/2 | 2/2 |

The last connected replay used the primary planner nine times and a backup 20 times. One plan failed validation. Across planning, retries and writing, Groq returned 15 successes and one rate limit, Gemini returned 15 successes and OpenRouter returned four successes with three transport failures. Three answers used model-assisted writing. The other 27 were rendered by the server, including the validation message. A provider's HTTP success alone does not imply a valid plan.

### Three remaining misses

| Turn in the 30-question set | Request | Observed behavior |
| --- | --- | --- |
| 4 | Confirm LIVE-009's status before a shift | Validation failed. The assistant asked for clarification instead of showing Open. |
| 15 | Earliest reported ticket that remains unresolved today | The answer reported no matches. The reference treats today as the time of the check and includes earlier reports. |
| 20 | Where was LIVE-018 reported? | The model selected the reporting timestamp. The expected block was B1. |

The next evaluation should distinguish report date from current status, include paraphrases of locations and timestamps, and use unseen questions written by people outside development. The provider mix differed across runs, so the changes in score and latency cannot be attributed entirely to code changes.

## How an answer is checked

1. A loopback PostgreSQL database contains CU-5.0. Each turn runs under the API role with a temporary identity and rolls back. The test passes the previous active ticket and presentation state into the same assistant service used by the chat endpoint. Threads are shuffled deterministically, with order preserved inside each conversation.
2. A separate [scorer](../evaluation/score_turns.py) reads visible records independently of the planner. It checks route, displayed values, counts, ranking and time calculations against those records. It requires a verified historical citation matching the service and expected cause on investigation turns. Full answers also need a matching remedy and a recomputed average from the displayed cases.
3. A field can appear in the message or the attached table. For a cause-only request the grader rejects extra resolution or prevention sections. A clarification or refusal must avoid returning records. A failed validation never earns a pass. The tests check disposition and selected facts. They cannot certify every sentence, all privacy behavior or the quality of a paraphrase.
4. Latency is elapsed time inside the turn, including provider calls. It excludes pacing, HTTP authentication and browser rendering. Tokens are the totals reported by providers. Status 0 indicates no HTTP response. The final live replay had four of four investigations with supporting evidence and no unknown LIVE or HIST source IDs. A valid source ID alone cannot rule out hallucinations.

## Reproduce locally

Use the [isolated setup](../README.md#testing) with a disposable CU-5.0 database, local model assets, `PGPORT` and `PGPASSWORD`. The runner refuses a database containing private tickets. The cloud runs send synthetic questions and selected evidence to configured providers and use their quota.

```sh
python -m evaluation.turns
python -m evaluation.turns --suite release
python -m evaluation.score_turns --strict offline release-offline

# Optional, with configured provider credentials
python -m evaluation.turns --live
python -m evaluation.turns --live --suite release
python -m evaluation.score_turns live release-live
```

Raw turns and grades stay in ignored files under `evaluation/`. Each line of the raw output is a JSON object. The [published summary](../evaluation/results/assistant.json) contains aggregate results and one-based question numbers for misses. Section headers in the question sets are excluded from numbering.

## Product checks

Chrome exercised report creation with a fresh identity, a labelled investigation, a timing follow-up, analyst assignment, resolution, administrator verification and dashboard updates. The isolated database went from 2,430 to 2,431 tickets. Active reports rose from 150 to 151 and returned to 150. Resolved reports rose from 2,280 to 2,281. The temporary fixtures were removed. The browser journey used local evidence. Cloud planning was measured separately above.

A separate sign-in check used temporary Supabase Auth accounts with the local ticket database. Their removal was verified. The repeatable CI journey simulates Auth and runs the built frontend, FastAPI and PostgreSQL together. Other tests cover concurrent requests, invalid plans, provider outages and recovery, transaction failures and access isolation.
