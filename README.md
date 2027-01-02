# DreamLab

**Which three memories would cover the most questions?** Start with one real LoCoMo conversation. DreamLab tries every three-turn set and explains how much credit each turn earned. The experiment is offline and requires no API key.

## Run

From this checkout with DreamLab installed in `.venv`, run

```bash
.venv/bin/dreamlab measure
```

For a fresh install, use Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -c constraints.txt -e .
.venv/bin/dreamlab measure
```

## Read the result

1. **Choose.** Keep three of 108 dialogue turns from the first six sessions of `conv-26`. A turn like `D4:3` means session 4, turn 3.
2. **Score.** Each of 45 questions counts once if every turn cited for it is present. The best sets cover 8 questions. All seven winning sets include `D4:3` and `D4:13`.
3. **Explain.** A single citation earns one question's credit. Two jointly required turns split the credit equally. These are the exact Shapley values for this scoring rule. A turn's credit over the full pool can differ from its contribution to a particular set.
4. **Compare.** Allow an ideal lookup to supply one missing turn per question. Starting empty already covers 39 questions. Choosing the best three turns for this condition raises that to 44.

This is **citation coverage**. The experiment uses LoCoMo's annotations as a proxy for needed evidence. No model answers questions. These figures cannot be compared to a published LoCoMo QA accuracy score.

### Why did `D4:3` rank first?

Caroline describes a necklace from her grandmother in Sweden. Three questions cite that turn alone. A fourth asks where Caroline moved from four years ago. That question also cites `D3:13`, where she mentions the move. Each turn gets half the credit for that question.

So `D4:3` earns **3½ out of 45**, or **7.78 percentage points**, tied with `D4:13`. If you keep only `D4:3`, you cover three whole questions. You need both turns to cover the fourth.

## Try one change

```bash
.venv/bin/dreamlab measure --budget 2
```

Two slots cover 6 questions without lookup. The third slot adds 2. Use `--json` to inspect every tie, exact fraction, pair interaction and question-to-turn mapping.

## See the full benchmark

[notebooks/locomo_benchmark.ipynb](notebooks/locomo_benchmark.ipynb) runs all 10 LoCoMo conversations with charts. It compares Shapley with simpler rules on known and unseen questions, and with published evidence search. It also tests whether the chosen memories help two AI models answer correctly.

## Study 02 · Inspect the memory index

One original message is one memory. The [index](src/dreamlab/studies/study_02/memory_index.py) reads only dialogue fields through the selected session. It runs locally with the full LoCoMo file used by the notebook, at `work/locomo/locomo10.json`. Use `--data PATH` for another location. The bundled Study 01 sample contains IDs only.

```bash
.venv/bin/dreamlab index --turn D4:3
.venv/bin/dreamlab index --sessions 6 --search necklace
```

The first command looks up Caroline's original message in all 419 turns of `conv-26`. The second searches only the first 108. Use `--sample conv-30` to change conversations. Add `--json` to inspect the session directory, checkpoint ID and matching turns. Text is printed only for explicit lookups or searches.

```python
from dreamlab.studies.study_02 import MemoryIndex

with MemoryIndex(through=6) as history:
    print(history.get_session(4))
    print(history.get_turn("conv-26/D4:3").line)
    print([turn.key for turn in history.search("necklace")])
```

## Where to look in the code

- [The experiment](src/dreamlab/studies/locomo.py) reads citations, tests choices and prepares the report.
- [The math](src/dreamlab/analysis/games.py) assigns credit and measures interactions.
- [The data notes](docs/locomo.md) explain the assumptions, exclusions and how to use your own LoCoMo file.

The [advanced tutorial](docs/tutorial.md) keeps the authored cases, trace builders, model readers and search experiments available. See [privacy](docs/data-handling.md) and [backend checks](docs/acceptance.md). The full browser app remains on the `studio-v1` branch.

For development install `.[dev]` in the virtual environment and run `pytest`, `ruff check .` and `mypy`.
