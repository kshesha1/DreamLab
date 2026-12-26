"""One SQLite file per run: transactional claims, reservations, lineage and sealing."""

from __future__ import annotations

import json
import os
import socket
import sqlite3
import threading
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Any

from ..design.plan import Plan
from ..errors import DreamLabError
from ..schema.canonical import canonical_text, digest
from ..version import __version__

STORE_VERSION = 1
PICO = Decimal(10) ** 12
JOURNAL_WAIT = 30.0

_DDL = """
CREATE TABLE runs(run_id TEXT PRIMARY KEY, plan_digest TEXT NOT NULL, software TEXT NOT NULL,
  environment TEXT NOT NULL, limits TEXT NOT NULL, created REAL NOT NULL, sealed REAL, status TEXT NOT NULL,
  seal_digest TEXT, owner TEXT);
CREATE TABLE cases(run_id TEXT NOT NULL REFERENCES runs, case_key TEXT NOT NULL, semantic_digest TEXT NOT NULL,
  manifest_digest TEXT NOT NULL, group_id TEXT NOT NULL, split TEXT NOT NULL, meta TEXT NOT NULL,
  PRIMARY KEY(run_id, case_key));
CREATE TABLE arms(run_id TEXT NOT NULL REFERENCES runs, arm_id TEXT NOT NULL, spec TEXT NOT NULL,
  PRIMARY KEY(run_id, arm_id));
CREATE TABLE coalitions(case_key TEXT NOT NULL, set_key TEXT NOT NULL, ids TEXT NOT NULL, cost INTEGER NOT NULL,
  eligible INTEGER NOT NULL, roles TEXT NOT NULL, PRIMARY KEY(case_key, set_key));
CREATE TABLE trials(trial_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs, case_key TEXT NOT NULL,
  arm_id TEXT NOT NULL, set_key TEXT NOT NULL, task_id TEXT NOT NULL, repeat INTEGER NOT NULL,
  order_block INTEGER NOT NULL, position INTEGER NOT NULL, seed TEXT NOT NULL, status TEXT NOT NULL,
  observation_id TEXT REFERENCES observations, failure TEXT, analytic INTEGER NOT NULL, external INTEGER NOT NULL,
  reserved_calls INTEGER NOT NULL DEFAULT 0, reserved_pico INTEGER NOT NULL DEFAULT 0, owner TEXT,
  interruptions INTEGER NOT NULL DEFAULT 0,
  UNIQUE(run_id, case_key, arm_id, set_key, task_id, repeat, order_block));
CREATE INDEX trial_queue ON trials(status, position);
CREATE TABLE attempts(trial_id TEXT NOT NULL REFERENCES trials, attempt_no INTEGER NOT NULL, stage TEXT NOT NULL,
  external INTEGER NOT NULL, started REAL NOT NULL, ended REAL, timeout REAL, charged_pico INTEGER NOT NULL,
  observed_cost_usd TEXT, request_id TEXT, response_digest TEXT, disposition TEXT NOT NULL,
  PRIMARY KEY(trial_id, attempt_no));
CREATE TABLE recoveries(trial_id TEXT PRIMARY KEY REFERENCES trials, body TEXT NOT NULL, elapsed REAL NOT NULL);
CREATE TABLE observations(observation_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response_digest TEXT NOT NULL,
  payload_ref TEXT, settings TEXT NOT NULL, usage TEXT NOT NULL, first_trial TEXT NOT NULL, elapsed REAL NOT NULL);
CREATE TABLE grades(trial_id TEXT NOT NULL REFERENCES trials, revision TEXT NOT NULL, kind TEXT NOT NULL,
  status TEXT NOT NULL, num INTEGER NOT NULL, den INTEGER NOT NULL, fields TEXT NOT NULL, error TEXT,
  PRIMARY KEY(trial_id, revision));
CREATE TABLE analyses(analysis_id TEXT PRIMARY KEY, name TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE draws(analysis_id TEXT NOT NULL, target TEXT NOT NULL, draw_id TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY(analysis_id, target, draw_id));
"""


def set_key(s: Sequence[str]) -> str:
    return json.dumps(list(s), separators=(",", ":"))


def pico(value: Decimal) -> int:
    return int((value * PICO).to_integral_value(rounding=ROUND_CEILING))


def _alive(owner: str | None) -> bool:
    if not owner:
        return False
    host, pid, *_ = owner.rsplit("|", 2)
    if host != socket.gethostname():
        return True  # Cannot be checked from here, so never assume the other host stopped.
    if int(pid) == os.getpid():
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def owner_token() -> str:
    return f"{socket.gethostname().replace('|', '-')}|{os.getpid()}|{time.monotonic_ns()}"


def _journal(conn: sqlite3.Connection, mode: str) -> bool:
    """Switch the journal mode. SQLite refuses at once, without its usual wait, while anyone else has the file open."""
    deadline = time.monotonic() + JOURNAL_WAIT
    while True:
        try:
            conn.execute(f"PRAGMA journal_mode={mode}")
            return True
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode & 0xFF not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.005)


class Store:
    def __init__(self, path: Path, *, create: bool = False) -> None:
        if not create and not path.exists():
            raise DreamLabError("SCHEMA_INVALID", "run database not found", stage="load", object_id=path.name)
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        try:
            self._open(create)
        except BaseException:
            # A failed open must not keep holding the file, or the run being written could not finish cleanly.
            self._conn.close()
            raise

    def _open(self, create: bool) -> None:
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        if create:
            _journal(self._conn, "WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(_DDL)
            self._conn.execute(f"PRAGMA user_version={STORE_VERSION}")
        elif self._conn.execute("PRAGMA user_version").fetchone()[0] != STORE_VERSION:
            raise DreamLabError("SCHEMA_INVALID", "run database has an unsupported schema version", stage="load",
                                remedy="Use the DreamLab version that created this run.")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            self._conn.execute("COMMIT")

    def rows(self, sql: str, args: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: Sequence[Any] = ()) -> Any:
        rows = self.rows(sql, args)
        return rows[0][0] if rows else None

    @property
    def run(self) -> sqlite3.Row:
        return self.rows("SELECT * FROM runs")[0]

    def initialize(self, plan: Plan, environment: dict[str, Any], owner: str) -> str:
        now = time.time()
        run_id = digest([plan.digest, now, owner])[:32]
        meta, family = plan.data["case"], plan.data["family"]
        key = meta["semantic_digest"][:16]
        decisions = {tuple(s) for s in family["decisions"]}
        roles: dict[tuple[str, ...], list[str]] = {tuple(s): [] for s in family["union"]}
        for s in roles:
            roles[s].append("decision" if s in decisions else "diagnostic")
        for t in family["targets"]:
            for s in roles:
                if set(s) - set(family["background"]) <= set(t):
                    roles[s].append("target_operand")
                    if len(set(s) - set(family["background"])) == len(t):
                        roles[s].append("target")
        arms = {a.id: a for a in plan.arms}
        with self.tx() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,NULL,'running',NULL,?)",
                      (run_id, plan.digest, __version__, canonical_text(environment),
                       canonical_text(plan.data["design"]["limits"]), now, owner))
            c.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?)",
                      (run_id, key, meta["semantic_digest"], meta["manifest_digest"], meta["group_id"], meta["split"],
                       canonical_text(meta)))
            c.executemany("INSERT INTO arms VALUES(?,?,?)",
                          [(run_id, a.id, canonical_text(a.dump())) for a in plan.arms])
            c.executemany("INSERT INTO coalitions VALUES(?,?,?,?,?,?)", [
                (key, set_key(s), set_key(s), sum(meta["costs"][m] for m in s), int(s in decisions),
                 canonical_text(sorted(set(r)))) for s, r in roles.items()])
            c.executemany(
                "INSERT INTO trials(trial_id,run_id,case_key,arm_id,set_key,task_id,repeat,order_block,position,seed,"
                "status,analytic,external) VALUES(?,?,?,?,?,?,?,?,?,?,'pending',?,?)",
                [(t.trial_id, run_id, key, t.arm, set_key(t.set), t.task, t.repeat, t.block, t.position, str(t.seed),
                  int(arms[t.arm].analytic), int(arms[t.arm].external)) for t in plan.trials])
        return run_id

    # ------------------------------------------------------------ claims

    def usage(self, c: sqlite3.Connection | None = None) -> tuple[int, int]:
        """External calls and cost already committed: every attempt sent plus live reservations."""
        conn = c or self._conn
        with self._lock:
            sent = conn.execute("SELECT COUNT(*), COALESCE(SUM(charged_pico),0) FROM attempts WHERE external=1"
                                ).fetchone()
            held = conn.execute("SELECT COALESCE(SUM(reserved_calls),0), COALESCE(SUM(reserved_pico),0) FROM trials "
                                "WHERE status='running'").fetchone()
        return int(sent[0] + held[0]), int(sent[1] + held[1])

    def claim(self, owner: str, *, calls: dict[str, int], price: dict[str, int], max_calls: int,
              max_pico: int, batch: int = 500) -> tuple[list[sqlite3.Row], bool]:
        """Atomically claim work and reserve its worst case. Returns (trials, blocked_by_limit)."""
        with self.tx() as c:
            head = c.execute("SELECT * FROM trials WHERE status='pending' ORDER BY position LIMIT 1").fetchone()
            if head is None:
                return [], False
            blocked = False
            if head["external"]:
                used_calls, used_pico = self.usage(c)
                need = calls[head["arm_id"]]
                cost = need * price[head["arm_id"]]
                if used_calls + need > max_calls or used_pico + cost > max_pico:
                    blocked = True
                    head = c.execute("SELECT * FROM trials WHERE status='pending' AND external=0 "
                                     "ORDER BY position LIMIT 1").fetchone()
                    if head is None:
                        return [], True
                else:
                    c.execute("UPDATE trials SET status='running', owner=?, reserved_calls=?, reserved_pico=? "
                              "WHERE trial_id=?", (owner, need, cost, head["trial_id"]))
                    return [head], False
            rows = [head]
            if head["analytic"]:
                rows = c.execute("SELECT * FROM trials WHERE status='pending' AND analytic=1 ORDER BY position "
                                 "LIMIT ?", (batch,)).fetchall()
            c.executemany("UPDATE trials SET status='running', owner=? WHERE trial_id=?",
                          [(owner, r["trial_id"]) for r in rows])
            return rows, blocked

    def begin_attempt(self, trial_id: str, *, external: bool, price: int, timeout: float | None) -> int:
        """Record the send before it happens, moving one unit from reservation to committed use."""
        with self.tx() as c:
            number = c.execute("SELECT COUNT(*) FROM attempts WHERE trial_id=?", (trial_id,)).fetchone()[0] + 1
            c.execute("INSERT INTO attempts VALUES(?,?,?,?,?,NULL,?,?,NULL,NULL,NULL,'sent')",
                      (trial_id, number, "read", int(external), time.time(), timeout, price))
            if external:
                c.execute("UPDATE trials SET reserved_calls=reserved_calls-1, reserved_pico=reserved_pico-? "
                          "WHERE trial_id=? AND reserved_calls>0", (price, trial_id))
            return int(number)

    def end_attempt(self, trial_id: str, number: int, disposition: str, *, cost: Decimal | None = None,
                    request_id: str | None = None, response_digest: str | None = None) -> None:
        with self.tx() as c:
            c.execute("UPDATE attempts SET ended=?, disposition=?, observed_cost_usd=?, request_id=?, "
                      "response_digest=?, charged_pico=COALESCE(?, charged_pico) WHERE trial_id=? AND attempt_no=?",
                      (time.time(), disposition, None if cost is None else str(cost), request_id, response_digest,
                       None if cost is None else pico(cost), trial_id, number))

    def finish(self, results: Sequence[dict[str, Any]]) -> None:
        """Persist evidence, observation, grade and status together."""
        with self.tx() as c:
            for r in results:
                tid = r["trial_id"]
                if (rec := r.get("recovery")) is not None:
                    c.execute("INSERT OR REPLACE INTO recoveries VALUES(?,?,?)",
                              (tid, canonical_text(rec), r.get("elapsed", 0.0)))
                if (obs := r.get("observation")) is not None:
                    c.execute("INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?)",
                              (obs["id"], obs["fingerprint"], obs["response_digest"], obs["payload_ref"],
                               canonical_text(obs["settings"]), canonical_text(obs["usage"]), tid, obs["elapsed"]))
                if (g := r.get("grade")) is not None:
                    c.execute("INSERT INTO grades VALUES(?,?,?,?,?,?,?,?)",
                              (tid, g["revision"], g["kind"], g["status"], g["num"], g["den"],
                               canonical_text(g["fields"]), g["error"]))
                changed = c.execute(
                    "UPDATE trials SET status=?, failure=?, observation_id=?, reserved_calls=0, reserved_pico=0, "
                    "owner=NULL WHERE trial_id=? AND status='running'",
                    (r["status"], r.get("failure"), r.get("observation_id"), tid)).rowcount
                if changed != 1:
                    raise DreamLabError("BOUNDARY_VIOLATION", "a trial was completed twice", stage="execute",
                                        object_id=tid)

    # ------------------------------------------------------------ lifecycle

    def take_over(self, owner: str) -> None:
        with self.tx() as c:
            row = c.execute("SELECT * FROM runs").fetchone()
            if row["status"] == "running" and _alive(row["owner"]):
                raise DreamLabError("DESTINATION_CONFLICT", "another process is executing this run", stage="resume",
                                    remedy="Wait for it to finish, or stop that process first.")
            c.execute("UPDATE runs SET owner=?, status='running'", (owner,))
            # An external attempt with no recorded end may have been billed. Everything else is safe to redo.
            c.execute("UPDATE trials SET status='uncertain', failure='LOST_RESPONSE', reserved_calls=0, "
                      "reserved_pico=0, owner=NULL WHERE status='running' AND external=1 AND trial_id IN "
                      "(SELECT trial_id FROM attempts WHERE external=1 AND disposition='sent')")
            c.execute("UPDATE attempts SET disposition='uncertain' WHERE disposition='sent' AND external=1")
            c.execute("UPDATE attempts SET disposition='interrupted' WHERE disposition='sent' AND external=0")
            c.execute("UPDATE trials SET status='interrupted', interruptions=interruptions+1, reserved_calls=0, "
                      "reserved_pico=0, owner=NULL WHERE status='running'")
            c.execute("UPDATE trials SET status='pending' WHERE status IN ('interrupted','failed')")

    def release_uncertain(self) -> int:
        with self.tx() as c:
            return int(c.execute("UPDATE trials SET status='pending', failure=NULL WHERE status='uncertain'").rowcount)

    def counts(self) -> dict[str, int]:
        return {r[0]: r[1] for r in self.rows("SELECT status, COUNT(*) FROM trials GROUP BY status ORDER BY status")}

    def result_digest(self) -> str:
        """Outcome fingerprint. Wall times and attempt history are excluded on purpose."""
        rows = self.rows("SELECT t.trial_id, t.arm_id, t.set_key, t.task_id, t.repeat, t.order_block, t.status, "
                         "t.observation_id, g.revision, g.kind, g.status, g.num, g.den, g.fields, g.error, r.body "
                         "FROM trials t LEFT JOIN grades g ON g.trial_id=t.trial_id AND g.rowid=(SELECT MIN(rowid) "
                         "FROM grades WHERE trial_id=t.trial_id) LEFT JOIN recoveries r ON r.trial_id=t.trial_id "
                         "ORDER BY t.trial_id")
        obs = self.rows("SELECT observation_id, fingerprint, response_digest FROM observations ORDER BY observation_id")
        arms = self.rows("SELECT arm_id, spec FROM arms ORDER BY arm_id")
        return digest([self.run["plan_digest"], [list(r) for r in rows], [list(r) for r in obs],
                       [list(r) for r in arms]])

    def close_run(self) -> str:
        complete = set(self.counts()) == {"complete"}
        with self.tx() as c:
            if complete:
                c.execute("UPDATE runs SET status='complete', sealed=?, seal_digest=?, owner=NULL",
                          (time.time(), self.result_digest()))
            else:
                c.execute("UPDATE runs SET status='incomplete', owner=NULL")
        if complete:
            with self._lock:
                # Tidying only: the sealed results are already committed, so a lasting reader cannot fail the run.
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                _journal(self._conn, "DELETE")
        return "complete" if complete else "incomplete"

    def verify_seal(self) -> None:
        row = self.run
        if row["status"] == "complete" and row["seal_digest"] != self.result_digest():
            raise DreamLabError("HASH_MISMATCH", "sealed run results were changed", stage="load",
                                remedy="Discard this copy and rerun or restore the original.")

    def save_analysis(self, analysis_id: str, name: str, body: dict[str, Any],
                      draws: Sequence[tuple[str, str, dict[str, Any]]]) -> None:
        with self.tx() as c:
            c.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?)", (analysis_id, name, canonical_text(body)))
            c.executemany("INSERT OR REPLACE INTO draws VALUES(?,?,?,?)",
                          [(analysis_id, t, i, canonical_text(b)) for t, i, b in draws])
