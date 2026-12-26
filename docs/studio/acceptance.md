# Studio and demo acceptance

Section 13 of the [frontend contract](../spec/DreamLab-Frontend-V1-Spec.md), with the test or evidence for each gate. The engine has its own [acceptance map](../acceptance.md) and [record](../../IMPLEMENTATION.md).

All results below come from arithmetic, fixed programs or scripted answers. **No language model was called or evaluated.**

## What was run

Observed on one computer on 26 December 2026: Apple M4, macOS (Darwin 24.6), Chromium 151.

| Check | Result |
| --- | --- |
| Python suite, 3.13.5 with SQLite 3.45.3 | 344 passed |
| Python suite, 3.11.14 with SQLite 3.50.4 | 344 passed |
| `ruff check .`, `mypy` | Clean |
| TypeScript check, ESLint | Clean |
| Interface unit tests (Vitest) | 69 passed |
| Browser tests, public demo | 23 passed |
| Browser tests, studio on the source tree | 27 passed |
| Browser tests, studio on the installed wheel, Python 3.11, outside the source tree | 27 passed |
| Run-heavy browser tests, 10 times each | 40 of 40 passed |
| `tools/build_kyoto.py` | 48 results, 16 scenes, 24 effects and 6 pair explanations match |
| `tools/check_backend.py` | Passed |
| The demo's install commands, in a fresh clone of this branch | The studio started and answered |

Commands, from the project folder with `.[dev,studio]` installed:

```bash
pytest
```

```bash
ruff check . && mypy
```

```bash
python tools/build_kyoto.py && python tools/check_backend.py .
```

```bash
cd web && npm run lint && npm test && npm run build:public && npm run build:studio && npm run e2e
```

Set `DREAMLAB_PYTHON` to another Python to run the studio browser tests against an installed wheel.

**Engine revision.** `measurement-v1` at `9646e4b`, version 0.1.0, plus the one engine change below. No expected number differed between the two SQLite versions, including the search order in R02.

## Gates

`public`, `studio`, `setup` and `recovery` are the files in [web/tests/e2e](../../web/tests/e2e). `kyoto`, `experience`, `model` and `client` (`studio.test.tsx`) are in [web/tests/unit](../../web/tests/unit). The rest are in [tests/studio](../../tests/studio).

| Gate | Evidence |
| --- | --- |
| K01 values | `kyoto`: eight states per condition, 24 effects, six pair explanations, exact text, broken files refused. `tools/build_kyoto.py` against the engine |
| K02 forget and recover | `experience` K02; `public` "same outcome by every path" |
| K03 pair credit | `kyoto` and `experience` K03 |
| K04 playback and dragging | `experience` changes at seven points in the script; `public` rotation tests, 3D and flat |
| K05 every input path, no network | `public` pointer, keyboard, touch, no WebGL, reduced motion; "nothing leaves the page's own folder" |
| A01 both Atlas paths | `setup` "both Atlas paths, from source to results"; `test_flow` `test_both_atlas_paths_give_the_same_results` |
| A02 ties and a comparison that is not an allowed choice | `studio` "best scores, ties and a diagnostic effect"; `test_projection` `test_atlas_gate` |
| A03 new workload | `setup` "both Atlas paths" (+35.0, +17.5 and 0 points, 0 more reader calls, first study unchanged) |
| A04 combining histories | `studio` "comparison and combination" (+33.3 points, 1 group, no standard error) |
| L01, L03 benchmarks and all ties | `studio` "decision benchmarks and every tied winner"; `test_ledger_gate` |
| L02 offsetting requests | `studio` "offsetting requests stay visible" |
| R01, R02 search beside kept memories | `studio` "a search beside kept memories loses 15 points"; `test_reworded_gate` |
| R03 one result for every set | `studio` "search only shares one result for every set" |

| Section 14.1 | Evidence |
| --- | --- |
| Every snapshot and explanation equals the engine | `test_projection`: every arm, workload and set of four studies |
| Slow old reply after a new choice | `studio` "a slow old answer never replaces a newer choice" |
| Two presses, lost reply, reload | `setup` "one press runs once"; `client` key tests |
| Uncertain call | `recovery` "never repeated without a counted yes", with a scripted server on this computer |
| Report fails after the run | `recovery` "retried from the saved results" |
| Restart, one-time link | `setup` "a restart asks for a new link" |
| Gaps | `studio` "a run with gaps never shows a number for a gap" |
| Privacy canaries | `setup` "nothing after the checkpoint"; `test_boundary` |
| Origin, token, paths, links, read only | `test_boundary`; `setup` "read only" |
| Missing case folder | `test_a_run_without_its_case_opens_without_text` |
| Accessibility, both themes | axe on every screen in `studio` and `public`; keyboard-only tests |
| Five sizes, both themes | `public` layout tests; `studio` "no screen scrolls sideways" (one theme) |
| Contract matches code and browser types | `test_contract` |

## Speed

`npm run measure` in `web`. The phone row is Chromium with a phone screen, a processor slowed four times and a 9 Mbit/s connection. It is not a real phone.

| Measure | Target | Desktop | Phone profile |
| --- | --- | --- | --- |
| Demo usable | 2.5 s | 0.04 s | 0.36 s |
| Switch a fact, 95th percentile of 50 | 100 ms | 7 ms | 8 ms |
| Frames while turning a city, median | 60, 30 on a phone | 120 | 120 |

In the studio, a new selection on the 2,232-result ledger took at most 22 ms over 9 selections.

## Changes to the engine

One file changed, `src/dreamlab/engine/store.py`. Scores, identities, stored formats and call counts did not.

The browser tests found that a run could fail at its last step, after its results were saved, if anything else had the run open. A tight loop of readers made 28 of 30 runs fail. An open that failed also kept its connection. Now a failed open lets go, and the last step waits up to 30 seconds for a reader, then finishes anyway. Both have tests in `tests/integration/test_execution.py`.

## Choices where the contract left room

- The studio draws at most three requests as cities. The matrix and the score always use all of them.
- With an exact budget, removing a memory offers the allowed sets without it. It never shows a set of the wrong size unless you ask for those.
- The demo is also inside the studio, from the same file.
- Compiled files ship in the wheel. The web packages stay optional.
- A public copy goes through the engine's own export, unchanged.

## Not verified

- Real phones, Safari, Firefox, Windows and Linux. The browser tests used Chromium only.
- A screen reader used by a person. Names, focus and announcements were tested by program.
- A live model provider. None was called.
- The CI workflow. It was edited but has not run on GitHub.
- The demo's install commands clone the default branch, so they work only once this work is merged there.

## Screens

Made by `web/scripts/shots.mjs`. Each exists for `night` and `day` in [screens](screens).

| | |
| --- | --- |
| ![Demo with everything kept](screens/demo-night.png) | ![Demo after the arrival time is forgotten](screens/demo-forgotten-day.png) |
| ![The math for one pair](screens/demo-math-night.png) | ![A study as cities](screens/study-day.png) |
| ![A study as a matrix](screens/matrix-night.png) | ![Which facts work together](screens/together-day.png) |
| ![The cost of deciding early](screens/early-night.png) | ![A new experiment](screens/new-day.png) |
