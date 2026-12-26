# DreamLab

DreamLab conducts the experiments for memory salience ie measurements and prediction of memory.

This first study, **Measurement V1**, answers one question. An agent can carry only a few memories into its next task and does not know what that task will be. Which memories should it keep, and how does the answer change when it can look something up later?

DreamLab removes and swaps memories, scores every combination against several possible next requests, and reports:

- the best set of memories, with every tie;
- how much credit each memory earns, alone and in pairs;
- how the choice changes with the workload;
- what search rescues, and what it pushes out.

It runs on your machine. The examples need no API keys and no network. It does not train or predict anything, and the shipped results are arithmetic or small scripted programs, **not language model performance**.

## Install

Python 3.11 or newer, with SQLite FTS5 (check with `dreamlab doctor`).

```bash
python3 -m venv .venv
.venv/bin/pip install -c constraints.txt -e ".[dev]"
source .venv/bin/activate
```

## Quick start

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

## In the browser

The studio shows the same results, and can set up and run a study for you. It runs on your computer only.

![The studio showing which requests a chosen pair of memories covers](docs/studio/screens/study-night.png)

```bash
.venv/bin/pip install -c constraints.txt -e ".[studio]"
npm --prefix web ci && npm --prefix web run build:studio
dreamlab-studio --workspace studio-work --runs-root runs --cases-root work
```

Open the link it prints. The [studio guide](docs/studio/README.md) also covers the public demo.

## Where to go next

| You want to | Read |
| --- | --- |
| Work through each feature, on the command line and in Python | [docs/tutorial.md](docs/tutorial.md) |
| Connect your own agent, search tool or model | [docs/tutorial.md](docs/tutorial.md#connect-your-own-agent-or-search) |
| Use the browser studio, or publish the demo | [docs/studio/README.md](docs/studio/README.md) |
| Know what is stored, what is private and what can be shared | [docs/data-handling.md](docs/data-handling.md) |
| See a finished, shareable report (synthetic data) | [docs/example-report/report.md](docs/example-report/report.md) |
| Check a file format | [docs/schemas](docs/schemas) |
| See which test proves which requirement | [docs/acceptance.md](docs/acceptance.md), [studio](docs/studio/acceptance.md) |
| See status, deviations and limits | [IMPLEMENTATION.md](IMPLEMENTATION.md) |
| Read the full contract | [docs/spec](docs/spec/DreamLab-Measurement-V1-Spec.md) |

## Reading results

- **Coverage** arms ask whether the declared evidence was present. They say nothing about whether a reader would use it.
- **Best set** is the best choice made *before* the next request is known. **After reveal** picks a set per request, so it is a benchmark and not something you could deploy.
- **Shapley credit** divides credit inside one set. It does not tell you which memories to pick.
- Workload weights are assumptions unless they are marked empirical.
- One conversation is one data point, however many cells the grid has.

## Develop

```bash
pytest
```

```bash
ruff check . && mypy
```

```bash
cd web && npm run lint && npm test && npm run build:public && npm run build:studio && npm run e2e
```

Install `.[dev,studio]` first. The browser tests also need `npx playwright install chromium`.
