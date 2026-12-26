# DreamLab report: case01

> **SYNTHETIC EXAMPLE.** The conversation, requests and answers were made up to demonstrate the software. Nothing here measures a real user or a language model.

## 1. What ran

- One frozen history, 3 candidate memories and 3 possible next requests. Task origin: authored. Verification: author_supplied.
- Budget: exact 2 items. Intervention mode `downward`: 3 decisions and 4 diagnostic sets.
- 105 logical observations: 63 calculated, 21 independent reader observations, 21 reuses of identical deterministic input, 0 external calls.
- Workload `w01` is **assumed**: t01 1/3, t02 1/3, t03 1/3. It is not an observed frequency.

| Arm | Reader | Recovery | Evidence type |
| --- | --- | --- | --- |
| a01 | coverage | none | modeled evidence sufficiency, not reader performance |
| a02 | coverage | ideal_one (reliability 1/2) | modeled evidence sufficiency, not reader performance |
| a03 | coverage | ideal_one (reliability 1) | modeled evidence sufficiency, not reader performance |
| a04 | assignment | none | answers from one specific deterministic program |
| a05 | assignment | lexical_replace_one | answers from one specific deterministic program |

## 2. What should occupy the slots under these assumptions?

`Best` is the best fixed choice before the request is known. `After reveal` picks a set per task and is a benchmark, not a policy. `Empty` starts with nothing and keeps the same recovery.

| Arm | Workload | Best set or ties | Best | After reveal | Commitment gap | Empty | Estimate |
| --- | --- | --- | --- | --- | --- | --- | --- |
| a01 | w01 | {k01, k02}, {k01, k03}, {k02, k03} | 33.3% (1/3) | 100.0% | 66.7% (2/3) | 0.0% | exact optimum |
| a02 | w01 | {k01, k02}, {k01, k03}, {k02, k03} | 66.7% (2/3) | 100.0% | 33.3% (1/3) | 0.0% | exact optimum |
| a03 | w01 | {k01, k02}, {k01, k03}, {k02, k03} | 100.0% | 100.0% | 0.0% | 0.0% | exact optimum |
| a04 | w01 | {k01, k02}, {k01, k03}, {k02, k03} | 33.3% | 100.0% | 66.7% | 0.0% | exact optimum |
| a05 | w01 | {k01, k02}, {k01, k03}, {k02, k03} | 66.7% | 100.0% | 33.3% | 0.0% | exact optimum |

- No original decision was supplied, so the selection opportunity gap is unavailable.

Exact winners as one ideal lookup improves (workload `w01`):

| Reliability | Winning sets | Best value |
| --- | --- | --- |
| between 0 and 1 | {k01, k02}, {k01, k03}, {k02, k03} | 1/3 to 1 |

## 3. Why?

{k01, k02} against the next evaluated choice {k01, k03} under `a01`:

| Task | Mass | {k01, k02} | {k01, k03} | Weighted difference |
| --- | --- | --- | --- | --- |
| t01 | 1/3 | 100.0% | 0.0% | 33.3% (1/3) |
| t02 | 1/3 | 0.0% | 100.0% | -33.3% (-1/3) |
| t03 | 1/3 | 0.0% | 0.0% | 0.0% |

The two sets tie: gains and losses cancel.

- Local Shapley credit within {k01, k02}, from a baseline of 0.0%: k01 16.7% (1/6), k02 16.7% (1/6). This divides the credit inside this set. It does not rank candidates for selection.
- Strongest positive interaction: k01 + k02 on background {} (empty), 33.3% (1/3); each adds more when the other is present.
- Strongest negative interaction: none observed.
- Recovery changes how k01 and k02 work together on t01 (background {} (empty)): interaction 1 under `a01` but -1 under `a03`. Needed together at first, they become replaceable once one can be looked up.
- Only one workload was analyzed, so there is no workload contrast. Use `dreamlab reweight`.

## 4. What changed when search was allowed?

- `a05`: search completed the evidence in 12 of 12 trials that started exactly one fact short. 21 searches, 0 empty, 9 trials lost a preloaded fact.
- Search rescue example (12 of 21 matched task comparisons): from {k01, k02} on t02, `a05` admitted {k03}, dropped {k02} and delivered {k01, k03}; score 0.0% to 100.0%.
- Search harm example (3 of 21 matched task comparisons): from {k01, k02} on t01, `a05` admitted {k03}, dropped {k01} and delivered {k02, k03}; score 100.0% to 0.0%.

| Baseline | Treatment | Comparison | Largest gain | Largest loss |
| --- | --- | --- | --- | --- |
| a01 | a02 | same preload with recovery | {k01, k02} +33.3% (1/3) | none observed |
| a01 | a03 | same preload with recovery | {k01, k02} +66.7% (2/3) | none observed |
| a04 | a05 | same preload with recovery | {k01, k02} +33.3% (1/3) | none observed |

- Costs, kept separate from accuracy: construction 0 calls once per case; retrieval 21 local searches; reader 21 attempts, 0 external, charged at most $0.

## 5. Where might this be misleading?

- One history is one independent unit, however many cells it has. No population interval is reported.
- The workload weights are assumptions unless marked empirical. Rankings can change under other weights.
- Coverage arms check declared evidence labels. Having the evidence does not prove a reader uses it.
- Ideal recovery knows what is missing. Its reliability is a parameter, not a search-engine measurement.
- Lexical search is an English keyword baseline. Rewording requests can change its hits.
- No live language model was evaluated in this run.
- Empty-preload control for `a04`: 0.0% averaged equally over tasks.
- Display order for `a04`: source order only, so order sensitivity was not measured.
- Outcomes for `a04`: 18 abstain, 3 correct.
- Empty-preload control for `a05`: 0.0% averaged equally over tasks.
- Display order for `a05`: source order only, so order sensitivity was not measured.
- Outcomes for `a05`: 9 abstain, 12 correct.
- Unresolved trials: none.

## 6. How to reproduce

- Case semantic digest `withheld`
- Plan digest `withheld`
- Results seal `withheld`
- Analysis `74c3226c00bf3862cc24278a72b033a4`
- DreamLab 0.1.0, Python 3.13.5, SQLite 3.45.3

```bash
dreamlab run CASE_DIR --design DESIGN.json --out NEW_RUN
dreamlab report NEW_RUN
dreamlab explain NEW_RUN --set IDS --law LAW --arm ARM
```

Tables in this folder: [cells.csv](./cells.csv), [sets.csv](./sets.csv), [marginals.csv](./marginals.csv), [swaps.csv](./swaps.csv), [shapley.csv](./shapley.csv), [interactions.csv](./interactions.csv), [budget_marginals.csv](./budget_marginals.csv), [recovery.csv](./recovery.csv), [frontier.csv](./frontier.csv), [sensitivity.csv](./sensitivity.csv), [lineage.jsonl](./lineage.jsonl).
Rows with a `lineage_key` resolve in `lineage.jsonl` to operands and coefficients.
