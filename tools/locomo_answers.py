"""Do salient memories help a model answer? LoCoMo questions, real models, a hard spending cap.

Each model answers the same questions with the same instructions and the same token limit.
Only the memories differ. Results are saved as they arrive, so a stopped run continues where it left off.

    .venv/bin/python tools/locomo_answers.py --check     one tiny call per model
    .venv/bin/python tools/locomo_answers.py --cap 10    known questions, one conversation
    .venv/bin/python tools/locomo_answers.py --unseen --sample all --cap 25

    .venv/bin/python tools/locomo_answers.py --search --sample all --cap 15

    .venv/bin/python tools/locomo_answers.py --export      save the marks for the notebook, free

With --unseen, memories are chosen using one half of the questions and tested on the other half, then swapped.
With --search, every question also gets its own keyword search of the conversation. It asks whether always keeping
some important memories (chosen without seeing the question) beats spending the whole token limit on search.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import threading
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from dreamlab.recovery.lexical import ReadOnlyIndex
from dreamlab.studies.exact import best_set
from dreamlab.studies.locomo import load_questions

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "work/locomo/locomo10.json"
OUT = ROOT / "work/locomo/answers"

READERS = ["claude-haiku-5-5", "gpt-6-luna"]
GRADER, SECOND_GRADER = "claude-sonnet-5-6", "gpt-6.2-sol"  # the second re-grades one answer in four
PRICES = {  # dollars per million tokens: input, output. Cache discounts are ignored, so spend is never understated.
    "claude-haiku-5-5": (0.10, 0.50), "gpt-6-luna": (0.10, 0.50),
    "claude-sonnet-5-6": (2.0, 10.0), "gpt-6.2-sol": (2.0, 10.0),
}
SCORES = ROOT / "notebooks/locomo_answer_scores.csv"
MAX_OUTPUT = 3000
CORE_SHARE = 0.25  # with --search: part of the limit for always-kept memories. Fixed before seeing any result.

ANSWER = """You are answering a question about a past conversation between two people.
Below are the saved memories from that conversation, in order, each with its date.

<memories>
{memories}
</memories>

Question: {question}

Use the memories where they help. If they do not contain the answer, give your best guess.
Reply with the answer only, in one short sentence or phrase. Give dates as calendar dates, not as "last week"."""

GRADE = """Decide whether an answer to a question is correct.

Question: {question}
Reference answer: {reference}
Answer to grade: {answer}

CORRECT means it gives the same key facts as the reference. Different wording, extra detail that does not
contradict the reference, and different date formats are fine. If the reference lists several items, the answer
must include most of them. A missing, vague, contradictory or "I don't know" answer is WRONG.
Reply with one word: CORRECT or WRONG."""


class CapReached(Exception):
    pass


class NoCredit(Exception):
    """A provider account has run out of money. Every later call would fail too."""


class Models:
    """Calls either provider, records what each call cost, and refuses to pass the cap."""

    def __init__(self, cap: float, spent: float, ant_login: bool = False) -> None:
        import anthropic
        import openai

        for line in (ROOT / ".env").read_text().splitlines():
            name, _, value = line.partition("=")
            if value.strip() and not name.startswith("#"):
                os.environ[name.strip()] = value.strip().strip("\"'")
        if ant_login:  # a key would override the sign-in
            for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
                os.environ.pop(name, None)
        self.claude = anthropic.Anthropic(max_retries=8, timeout=120)
        self.gpt = openai.OpenAI(max_retries=8, timeout=120)
        self.cap, self.spent, self.lock = cap, spent, threading.Lock()
        self.empty = ""  # set to the provider whose credit ran out

    def ask(self, model: str, prompt: str) -> dict[str, Any]:
        price_in, price_out = PRICES[model]
        # Reserve the most this call could cost, then replace that with what it did cost.
        reserve = (len(prompt) / 2 * price_in + MAX_OUTPUT * price_out) / 1e6
        with self.lock:
            if self.empty:
                raise NoCredit(self.empty)
            if self.spent + reserve > self.cap:
                raise CapReached
            self.spent += reserve
        cost = reserve
        try:
            if model.startswith("claude"):
                got = self.claude.messages.create(model=model, max_tokens=MAX_OUTPUT, output_config={"effort": "low"},
                                                  messages=[{"role": "user", "content": prompt}])
                text = "".join(block.text for block in got.content if block.type == "text")
                tokens, stop = (got.usage.input_tokens, got.usage.output_tokens), got.stop_reason
            else:
                reply = self.gpt.responses.create(model=model, max_output_tokens=MAX_OUTPUT, store=False,
                                                  reasoning={"effort": "low"}, input=prompt)
                text = reply.output_text
                tokens, stop = (reply.usage.input_tokens, reply.usage.output_tokens), reply.status
            cost = (tokens[0] * price_in + tokens[1] * price_out) / 1e6
        except Exception as error:
            if getattr(error, "status_code", None):
                cost = 0.0  # the provider rejected the request, so nothing was billed
            if "credit balance" in str(error) or "insufficient_quota" in str(error):
                self.empty = "Anthropic" if model.startswith("claude") else "OpenAI"
                raise NoCredit(self.empty) from None
            raise  # a lost connection may still be billed, so its reserve stays counted
        finally:
            with self.lock:
                self.spent += cost - reserve
        return {"text": text.strip(), "in": tokens[0], "out": tokens[1], "stop": stop, "cost": cost}


def explain(error: Exception) -> str:
    """Error type and status only. Provider messages can echo part of a key."""
    return f"{type(error).__name__} status={getattr(error, 'status_code', None)} code={getattr(error, 'code', None)}"


def load(sample: str) -> dict[str, Any]:
    row = next(r for r in json.loads(DATA.read_text()) if r["sample_id"] == sample)
    talk = row["conversation"]
    sessions = sum(key.startswith("session_") and key[8:].isdigit() for key in talk)
    turns, evidence, _ = load_questions(DATA, sample, sessions)
    lines, body = {}, {}
    for i in range(1, sessions + 1):
        for turn in talk[f"session_{i}"]:
            photo = f" [shares a photo: {turn['blip_caption']}]" if turn.get("blip_caption") else ""
            body[turn["dia_id"]] = f"{turn['speaker']}: {turn['text']} {turn.get('blip_caption', '')}"
            lines[turn["dia_id"]] = f"[{talk[f'session_{i}_date_time']}] {turn['speaker']}: {turn['text']}{photo}"
    return {"turns": turns, "lines": lines, "body": body, "evidence": evidence,
            "qa": {n: (row["qa"][n - 1]["question"], str(row["qa"][n - 1]["answer"])) for n in evidence}}


def line_tokens(models: Models, sample: str, lines: dict[str, str]) -> dict[str, int]:
    """What each memory costs in tokens, from Anthropic's free counting endpoint."""
    path = OUT / f"{sample}-tokens.json"
    if not path.exists():
        def count(text: str) -> int:
            return models.claude.messages.count_tokens(
                model=READERS[0], messages=[{"role": "user", "content": text}]).input_tokens

        wrapper = count("a") - 1
        with ThreadPoolExecutor(8) as pool:
            sizes = list(pool.map(count, lines.values()))
        path.write_text(json.dumps({turn: size - wrapper for turn, size in zip(lines, sizes, strict=True)}))
    return json.loads(path.read_text())


def choose(turns: list[str], learn: list[list[str]], cost: dict[str, int], limit: float) -> dict[str, set[str]]:
    """Pick memories using only the questions in `learn`. Scores are ranked per token, since tokens are the limit."""
    credit: dict[str, float] = defaultdict(float)
    count: dict[str, float] = defaultdict(float)
    for needed in learn:
        for turn in needed:
            credit[turn] += 1 / len(needed)
            count[turn] += 1

    def fill(score: dict[str, float]) -> set[str]:
        order = random.Random(0).sample(turns, len(turns))
        order.sort(key=lambda turn: -score.get(turn, 0) / cost[turn])
        kept, space = set(), limit
        for turn in order:
            space -= cost[turn]
            if space < 0:
                break
            kept.add(turn)
        return kept

    return {"Random": fill({}), "Citation count": fill(count), "Shapley": fill(credit)}


def halves(chat: dict[str, Any]) -> list[list[int]]:
    """Split question numbers at random. Word-for-word repeats stay in the same half."""
    repeats: dict[str, list[int]] = defaultdict(list)
    for number, (question, _) in chat["qa"].items():
        repeats[question.lower().strip()].append(number)
    groups = random.Random(0).sample(list(repeats.values()), len(repeats))
    middle = len(groups) // 2
    return [[number for group in part for number in group] for part in (groups[:middle], groups[middle:])]


def plan(chat: dict[str, Any], cost: dict[str, int], limit: float, unseen: bool) -> dict[tuple[str, int], set[str]]:
    """The memories each question will be answered with, for every method."""
    evidence, turns = chat["evidence"], chat["turns"]
    if unseen:
        one, two = halves(chat)
        return {(arm, q): kept for learn, test in ((one, two), (two, one))
                for arm, kept in choose(turns, [evidence[q] for q in learn], cost, limit).items() for q in test}
    known = list(evidence.values())
    arms = {"No memory": set(), **choose(turns, known, cost, limit),
            "Best possible": best_set(known, cost, limit), "Whole conversation": set(turns)}
    return {(arm, q): kept for arm, kept in arms.items() for q in evidence}


def plan_search(chat: dict[str, Any], cost: dict[str, int], limit: float,
                share: float = CORE_SHARE) -> dict[tuple[str, int], set[str]]:
    """Search alone, or a small always-kept core with search filling the rest of the same limit."""
    one, two = halves(chat)
    index = ReadOnlyIndex(chat["body"])
    out: dict[tuple[str, int], set[str]] = {}
    for learn, test in ((one, two), (two, one)):
        cores = choose(chat["turns"], [chat["evidence"][q] for q in learn], cost, limit * share)
        arms = {"Search only": set(), "Search + Citation count": cores["Citation count"],
                "Search + Shapley": cores["Shapley"]}
        for q in test:
            found = [turn for turn, _ in index.search(chat["qa"][q][0])]
            for arm, core in arms.items():
                kept, space = set(core), limit - sum(cost[t] for t in core)
                for turn in found:
                    if turn not in kept:
                        space -= cost[turn]
                        if space < 0:
                            break
                        kept.add(turn)
                out[arm, q] = kept
    index.close()
    return out


def grade(models: Models, grader: str, sheet: str) -> dict[str, Any]:
    """Ask again if the reply is not a clear CORRECT or WRONG."""
    spent = 0.0
    for _ in range(3):
        mark = models.ask(grader, sheet)
        spent += mark["cost"]
        if mark["text"].strip(" .*").upper() in ("CORRECT", "WRONG"):
            return {"text": mark["text"].strip(" .*").upper(), "cost": spent}
    raise ValueError("unclear grade")


def export() -> None:
    """Save right/wrong marks for the notebook: one row per question and method, with no conversation text."""
    files = {"known": "conv-26-50", "unseen": "unseen-all-50", "search": "search-all-50"}
    short, check = {"claude-haiku-5-5": "haiku", "gpt-6-luna": "luna"}, "gpt-6.2-sol"
    lines = ["test,conversation,question,method,needed,kept,haiku,luna,haiku_check,luna_check"]
    for test, file in files.items():
        marks: dict[tuple[Any, ...], dict[str, int]] = defaultdict(dict)
        for row in map(json.loads, (OUT / f"{file}.jsonl").read_text().splitlines()):
            cell = marks[row.get("chat", "conv-26"), row["q"], row["arm"], row["needed"], row["kept"]]
            for grader, text in row["grades"].items():
                cell[short[row["model"]] + ("_check" if grader == check else "")] = int(text == "CORRECT")
        for key, cell in sorted(marks.items()):
            scores = (cell["haiku"], cell["luna"], cell.get("haiku_check", ""), cell.get("luna_check", ""))
            lines.append(",".join(map(str, (test, *key, *scores))))
    SCORES.write_text("\n".join(lines) + "\n")
    print(f"{len(lines) - 1:,} rows saved to {SCORES}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", default="conv-26", help="a conversation, or all")
    parser.add_argument("--unseen", action="store_true", help="choose memories without seeing the tested questions")
    parser.add_argument("--search", action="store_true", help="compare search with search plus always-kept memories")
    parser.add_argument("--plan", action="store_true", help="show the setup without asking any model")
    parser.add_argument("--budget", type=int, default=50, help="memory limit, in average-length turns")
    parser.add_argument("--cap", type=float, default=10.0, help="stop before total spend passes this many dollars")
    parser.add_argument("--check", action="store_true", help="make one tiny call per model and stop")
    parser.add_argument("--export", action="store_true", help="save right/wrong marks for the notebook and stop")
    parser.add_argument("--ant-login", action="store_true", help="use `ant auth login` for Claude, not the key in .env")
    args = parser.parse_args()
    if args.export:
        export()
        return
    kind = "search-" if args.search else "unseen-" if args.unseen else ""
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{kind}{args.sample}-{args.budget}.jsonl"
    done = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    lost = path.with_suffix(".lost")  # money spent on answers that could not be graded and saved
    wasted = sum(map(float, lost.read_text().split())) if lost.exists() else 0.0
    models = Models(args.cap, sum(row["cost"] for row in done) + wasted, args.ant_login)

    if args.check:
        for model in PRICES:
            try:
                got = models.ask(model, "Reply with one word: ready")
                print(model, "ok", repr(got["text"][:20]), got["stop"], got["in"], got["out"])
            except Exception as error:
                print(model, "FAILED", explain(error))

    names = [r["sample_id"] for r in json.loads(DATA.read_text())] if args.sample == "all" else [args.sample]
    chats, memories = {}, {}
    for name in names:
        chat = chats[name] = load(name)
        cost = line_tokens(models, name, chat["lines"])
        limit = args.budget * sum(cost.values()) / len(cost)
        memories[name] = plan_search(chat, cost, limit) if args.search else plan(chat, cost, limit, args.unseen)
        print(f"{name}: {len(chat['qa'])} questions, memory limit {limit:.0f} tokens")
        for arm in dict.fromkeys(arm for arm, _ in memories[name]):
            sets = {q: kept for (a, q), kept in memories[name].items() if a == arm}
            sizes = {sum(cost[t] for t in kept) for kept in sets.values()}
            hit = sum(kept.issuperset(chat["evidence"][q]) for q, kept in sets.items())
            print(f"  {arm:19} {min(sizes)}-{max(sizes)} tokens, all evidence kept for {hit} of {len(sets)}")
    if args.check or args.plan:
        return

    finished = {(row.get("chat", args.sample), row["arm"], row["model"], row["q"]) for row in done}
    jobs = [(name, arm, model, q) for name in names for arm, q in memories[name] for model in READERS
            if (name, arm, model, q) not in finished]
    random.Random(0).shuffle(jobs)  # a run stopped early still covers every arm evenly
    write, failures = threading.Lock(), defaultdict(int)

    def work(job: tuple[str, str, str, int]) -> None:
        name, arm, model, q = job
        chat = chats[name]
        question, reference = chat["qa"][q]
        kept = memories[name][arm, q]
        shown = "\n".join(chat["lines"][t] for t in chat["turns"] if t in kept) or "(none)"
        said = None
        try:
            said = models.ask(model, ANSWER.format(memories=shown, question=question))
            sheet = GRADE.format(question=question, reference=reference, answer=said["text"] or "(no answer)")
            graders = [GRADER] + [SECOND_GRADER] * (zlib.crc32(f"{name if kind else ''}{arm}{model}{q}".encode()) % 4 == 0)
            marks = {grader: grade(models, grader, sheet) for grader in graders}
        except Exception as error:
            reason = {CapReached: "cap reached", NoCredit: f"{error} account is out of credit"}.get(type(error))
            with write:
                failures[reason or explain(error)] += 1
                if said:
                    with lost.open("a") as file:
                        file.write(f"{said['cost']}\n")
            return
        needed = chat["evidence"][q]
        row = {"chat": name, "arm": arm, "model": model, "q": q, "answer": said["text"], "stop": said["stop"],
               "in": said["in"], "out": said["out"], "needed": len(needed), "kept": len(kept.intersection(needed)),
               "grades": {g: m["text"] for g, m in marks.items()},
               "cost": said["cost"] + sum(m["cost"] for m in marks.values())}
        with write, path.open("a") as file:
            file.write(json.dumps(row) + "\n")

    with ThreadPoolExecutor(32) as pool:
        list(pool.map(work, jobs))
    print(f"{len(jobs) - sum(failures.values())} of {len(jobs)} new answers saved. Total spend ${models.spent:.2f}")
    for reason, number in failures.items():
        print(f"  not done: {number} x {reason}")


if __name__ == "__main__":
    main()
