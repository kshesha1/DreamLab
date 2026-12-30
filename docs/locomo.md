# LoCoMo pilot

The first task is choosing a fixed set of past dialogue turns before seeing an individual question. All the question annotations are available to the evaluator. The optimum is retrospective and specific to this workload. No future prediction, extraction or model call is involved.

## Source

Maharana et al., [Evaluating Very Long-Term Conversational Memory of LLM Agents](https://github.com/snap-research/locomo), ACL 2024. The source is [data/locomo10.json](https://github.com/snap-research/locomo/blob/main/data/locomo10.json), Git blob `d95b872480b413d935821fdc3c84f8a8f5f29e73`. The included [projection](../src/dreamlab/studies/locomo_sample.json) keeps only the first sample ID, session and turn IDs, question order, categories and evidence references. It includes no answers, dialogue text, images or question text.

The optional `--data` argument accepts the original local JSON array. Use the same checkpoint and sample to reproduce the included run.

```bash
.venv/bin/dreamlab measure --data /path/to/locomo10.json --sample conv-26 --sessions 6 --budget 3
```

## Counting rules

All candidate turns from the first six sessions are eligible, including uncited turns. Each costs one slot. The 199 annotated questions are filtered as follows, in order.

| Outcome | Count |
| --- | ---: |
| Outside categories 1–4, including adversarial questions | 47 |
| Empty or unusable evidence list | 2 |
| At least one reference outside the checkpoint or unresolved | 105 |
| All references match included turns | 45 |

Questions are numbered from 1 in file order. A question referencing both earlier and later turns is excluded as a whole. Its early references never become a new, easier task. Multiple references to the same turn within one item count once. The 45 included questions receive equal weight. They are probes about the history, not observed next requests. Changing the checkpoint also changes which questions qualify.

## What salience means here

A set earns one point for a question if it contains every cited turn. All references on a question are treated as jointly required. Annotations can be incomplete, redundant or refer to visual material. Treat this as an explicit measurement assumption. Uncited turns score zero here even if they are useful in conversation.

For example, turn `D4:3` is cited alone by questions 92, 93 and 94. Question 12 cites it together with `D3:13`. Its share of the total is `(3 + 1/2) / 45 = 7/90`, or 7.78 percentage points. Activities such as directly answering questions, grading a model or measuring retrieval quality require a separate experiment.

Shapley credit and the pair interaction index are evaluated without lookup over the full candidate pool. For each question only its cited turns can affect its score. DreamLab computes the exact game on those turns and averages the results. Unlisted interactions are zero. The choice of a best set is independent of that ranking. It uses exhaustive fixed-budget search and preserves all ties. Changing the budget can change the winner without changing the full-pool credit.

Ideal lookup is an upper bound for supplying one extra turn after each request. It knows which citation is missing and never evicts another turn. The best set is reselected for that condition. The JSON field `ideal_one_from_empty` is its no-preload baseline. No retrieval implementation is graded here.

The pilot stops above 250,000 sets, 12 million set–question or set–slot combinations, or 10 distinct citations per question. Reduce the session count or budget on oversized studies. Larger general studies can use the [existing planning and sampling tools](tutorial.md).
