# Tutorial

Run these from the repository root after installing. Everything is offline.

## 1. The ledger study

Eight memories, six possible requests, room for three memories. The mixed workload gives publishing and reconciling 45% each and auditing 10%.

```bash
dreamlab freeze examples/ledger/authored.json --out work/ledger
dreamlab run work/ledger --design examples/ledger/oracle.json --out runs/ledger
```

The report shows `{A, B, D}` winning at 60% with no lookup. The supplied original choice `{A, B, C}` scores 45%, so 15 points are lost to a poor choice and 40 to committing before the request is known.

As one-item lookup gets more reliable, the winner changes at exactly 9/10. To see why:

```bash
dreamlab explain runs/ledger --set A,D,G --versus A,B,D --law mixed --arm nine
```

Swapping B for G costs 3/100 on P1 and gains 3/100 on T2, so the sets tie.

## 2. Real search and a real (scripted) reader

`behavior.json` uses a small program that computes answers only from the sentences it can see.

```bash
dreamlab freeze examples/ledger/reworded.json --out work/reworded
dreamlab run work/reworded --design examples/ledger/behavior.json --out runs/reworded
```

With reworded requests, search alone finds everything. Preloading `{A, B, D}` and then fusing it with search pushes out C and costs 15 points. `recovery.csv` lists the evidence that moved.

`global.json` measures all 256 sets to give every memory a global credit. That is a diagnostic: sets over the budget never compete with real choices. `full_history.json` is the control in which the reader sees everything.

## 3. Your own conversation

Supported sources are `.jsonl` events, a `.json` chat export and `.txt` with `role: text` lines. `--through` is the last event that counts as the past. Nothing after it is used.

```bash
dreamlab from-trace examples/edge_cases/chat_export.json --through e03 --budget 2 --out work/chat
```

The `rules` builder reads only lines like `The Atlas region is eu-west-1.` For ordinary prose use the `model` builder. This demo replays scripted responses, so no model is contacted:

```bash
dreamlab from-trace examples/narrative/trace.jsonl --session ops-chat --through e02 --builder model --provider examples/narrative/provider_recorded.json --budget 2 --accept-provisional --out work/narrative
```

```bash
dreamlab run work/narrative --design examples/narrative/design.json --provider local=examples/narrative/provider_recorded.json --out runs/narrative
```

Model-built questions stay labeled **provisional** until someone reviews them. To review, edit `draft.json` and record a decision per task:

```json
{"review": {"reviewer": "you", "tasks": {"q01": {"decision": "accept"}, "q02": {"decision": "reject"}}}}
```

Then freeze the draft with `dreamlab freeze work/narrative/draft.json --out work/reviewed`. Use `"support": "unknown"` to accept an answer without vouching for its evidence labels.

### Using a live endpoint

Nothing is contacted unless you configure it. `examples/narrative/provider.json` targets a local chat endpoint. A remote one also needs `"trust": "remote"`, an explicit `scope`, token `pricing`, `max_calls`, `max_cost_usd` and the `--allow-remote` flag. Keys are read only from the environment variable named in `credential_env`. A design's `max_remote_calls` must cover the worst case, including retries. `dreamlab plan` prints that number.

## 4. Python

```python
from pathlib import Path

import dreamlab as dl

draft = dl.from_trace(Path("examples/atlas/trace.jsonl"), session="demo", through="e03", builder="rules",
                      budget=dl.Budget(unit="items", mode="exact", limit=2))
case = dl.freeze(draft, out=Path("work/py-atlas"))
plan = dl.plan(case, dl.load_design(Path("examples/atlas/design.json")))
run = dl.run(plan, out=Path("runs/py-atlas"))
analysis = dl.analyze(run)
why = dl.explain(analysis, target=("m01", "m02"), task="q01", arm="cov0")
print(why.to_text())
print(dl.report(analysis))
```

New workloads reuse the stored outcomes and make no new calls:

```python
laws = dl.load_laws(Path("examples/atlas/laws.json"))
other = dl.reweight(run, laws, name="sensitivity")
print([(r["arm"], str(r["gain"])) for r in other.tables["sensitivity"] if r["row_type"] == "adaptation"])
```

### Connect your own agent or search

[examples/agent/run_agent.py](../examples/agent/run_agent.py) is a complete example with a fake agent. A reader is any class with `answer(view, *, seed)`; a search tool has `recover(active, request, index, limits)`. Register a factory, not an instance, so each trial gets a new session. Turn off any memory of the agent's own, or it will leak into every condition. Change `revision` whenever the prompt, model or code changes; DreamLab then refuses to mix old and new results.

## 5. Interrupted, capped or uncertain runs

```bash
dreamlab resume runs/atlas-b
```

`resume` keeps finished work. If a paid call was sent and the answer lost, the trial is marked uncertain and is **not** repeated until you check with the provider and pass `--retry-uncertain`.

| Exit code | Meaning |
| --- | --- |
| 0 | Success |
| 2 | Invalid input or an analysis the data cannot support |
| 3 | A person needs to review the draft |
| 4 | Execution failed or a capability is missing |
| 5 | Limit reached or a call is unresolved |
| 6 | A file changed or a boundary was violated |

## 6. Repeats and several histories

For a reader with random behavior set `repeats` to 2 or more. DreamLab then picks winners on half the repeats and scores them on the other half, because the best score in a noisy grid is always optimistic.

To compare two methods over several independent histories, make one run per history:

```bash
dreamlab aggregate runs/atlas-a --treatment rules_search:m01,m02 --baseline rules0:m01,m02 --law uniform
```

With one history it reports the difference and declines to give an interval. Cases that share a `group_id` count once.

## Appendix. Reproduce Atlas through both input paths

The same small study, built two ways: written by hand, and built automatically from a raw conversation.

```bash
dreamlab doctor
dreamlab freeze examples/atlas/authored.json --out work/atlas-a
dreamlab from-trace examples/atlas/trace.jsonl --session demo --through e03 \
  --builder rules --budget 2 --out work/atlas-b
dreamlab plan work/atlas-b --design examples/atlas/design.json
dreamlab run work/atlas-a --design examples/atlas/design.json --out runs/atlas-a
dreamlab run work/atlas-b --design examples/atlas/design.json --out runs/atlas-b
dreamlab compare runs/atlas-a runs/atlas-b --parity
dreamlab report runs/atlas-b
dreamlab explain runs/atlas-b --set m01,m02 --task q01 --recovery none
dreamlab reweight runs/atlas-b --laws examples/atlas/laws.json --name sensitivity
```

Open `runs/atlas-b/analysis/default/report.md`. It starts with what ran and ends with how the result might mislead you.
