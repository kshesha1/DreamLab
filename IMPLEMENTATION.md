# Implementation progress

Start with [the LoCoMo pilot](README.md) on `salience-first`. Run `.venv/bin/dreamlab measure` for an offline measurement of annotated evidence coverage. The [pilot notes](docs/locomo.md) explain its assumptions. The Studio app remains on `studio-v1`.

## Original measurement backend

Contract: [docs/spec/DreamLab-Measurement-V1-Spec.md](docs/spec/DreamLab-Measurement-V1-Spec.md). Tests by requirement: [docs/acceptance.md](docs/acceptance.md).

| Milestone | Status | Evidence |
| --- | --- | --- |
| M0 Contract | done | Strict schemas, canonical digests, CI file, Atlas inputs, ledger builder; malformed-case tests |
| M1 One shared measurement | done | Authored and trace paths give the same 21 no-lookup cells; suffix, value and format tests |
| M2 Core measurement | done | Shapley, pair interactions, swaps, budget marginals, frontier and envelope match every number in section 17 |
| M3 Real evidence | done | Section 2 commands, 105-cell parity, lexical displacement, distractor, twins, isolation, public export |
| M4 General automatic path | done | Recorded narrative, renamed second world, 16 invalid proposals, one repair, loopback HTTP contract, provisional labels |
| M5 Scale and rigor | done | Killed process, uncertain calls, caps under 8 workers, sampled credit, cross-fit, groups, integrity |
| M6 Research release | done | Every command and report, ledger, edge-case and agent examples, runnable README and tutorial, synthetic public report |

**No live language model was evaluated.** The model builder and reader were exercised with scripted replies in process, a recorded transcript, and a local test server.

## Original release acceptance

Run from two clean clones on macOS, with outbound network blocked by the operating system.

| Python | SQLite | Tests | Ruff | mypy | Build |
| --- | --- | --- | --- | --- | --- |
| 3.11.14 | 3.50.4 | 282 passed, 0 failed | clean | clean, 52 files | wheel and sdist |
| 3.13.5 | 3.45.3 | 282 passed, 0 failed | clean | clean, 52 files | wheel and sdist |

## Additions agreed before implementation

The contract left two gaps. Both additions were approved by the project owner.

1. **`tolerances` in private keys.** The ledger dollars field needs a tolerance of 1e-8, but the case format had nowhere to put it. A key may carry a per-field map. Readers never see it.
2. **`ledger` reader.** Behavioral controls on the ledger needed a reader. It is a small program that uses only visible sentences and public rows, and it is labeled a deterministic program everywhere.

## Interpretations and equivalent choices

- Means of graded behavior are stored as exact fractions and shown as decimals. Their `_exact` columns stay blank so a sample average does not look like an exact result.
- One case per run. `dreamlab aggregate` combines runs from several histories. The contract allows several cases in one run but does not require it.
- A `lexical_only` arm ignores what was preloaded, so it is measured once per task and shared by every set. Counts state this.
- Planning rejects a design whose **worst case**, retries included, is over its call or cost limits. Provider limits are also enforced as each call is claimed.
- Without a tokenizer, bytes are used as an upper bound for tokens. This can overstate costs but not understate them.
- In `sampled` mode the sampled estimate is reported even when the target is small enough for an exact one.
- A recorded transcript allows only one repeat, since replaying one answer is not an independent observation.
- Answers from scripts and recordings carry their own label and are never described as model performance.
- The digest of a whole source file is kept only in local diagnostics. Identity uses the prefix, so later messages cannot change it.
- Extra optional fields: `supplied` decisions in designs; `policies` and `metadata` in cases; `renderer` and `max_retries` in arms; `scope`, `trust`, `transcript` and `pricing` in provider files.
- Extra commands: `aggregate`, `schemas`, and `export --synthetic`.

## Not implemented

- Importing an observed next request from a separate evaluator file (section 6.4, item 4). The contract marks it optional. A mapped real request can be added as a reviewed task, and historical counts can be supplied as an empirical law.
- A dedicated wording-sensitivity run. Rejected paraphrases are kept in the draft diagnostics; compare wordings by freezing two cases, as the ledger example does.
- Automatic segmentation of long traces. Oversized requests stop with `CONSTRUCTION_LIMIT`; choose an earlier checkpoint.

## Known limits

- FTS5 ranking was checked on SQLite 3.45.3, 3.50.4 and 3.53.1. Another build could rank differently, and the R01 test would flag it.
- Windows was not tested. The CI file has not run yet because nothing has been pushed.
- Exact global games are limited by `max_cells`. Sampled mode covers larger targets.
