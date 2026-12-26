import { isRational, keyOf, type Rational } from "./format";

export type ArtId = "tower" | "pagoda" | "bridge";
export type FactState = "covered" | "recovered" | "missing";
export interface Fact { id: string; label: string; value: string }
export interface Task { id: string; label: string; request: string; pair: [string, string]; art: ArtId }
export interface Arm { id: string; kind: "none" | "ideal_one"; rho: string | null }
export interface TaskState { task: string; score: "0" | "1"; state: FactState }
export interface SceneState { arm: string; active: string[]; score: Rational; covered: number; results: TaskState[] }
export interface Impact { arm: string; background: string[]; item: string; without: Rational; with: Rational; delta: Rational }
export interface Detail {
  arm: string; task: string; target: [string, string]; scope: "local_exact"; background: string[];
  baseline: Rational; target_score: Rational; efficiency_residual: Rational;
  shapley: Record<string, Rational>;
  interactions: { index: "sii"; pair: string[]; value: Rational }[];
  operands: { initial: string[]; value: Rational }[];
}
export interface KyotoScene {
  engine: string; source: string; law: { id: string; origin: string; weights: Record<string, Rational> };
  facts: Fact[]; tasks: Task[]; arms: Arm[]; states: SceneState[]; impacts: Impact[]; details: Detail[];
}

export class FixtureError extends Error {}
const fail = (why: string): never => { throw new FixtureError(why); };
type Obj = Record<string, unknown>;

function obj(x: unknown, keys: string, where: string): Obj {
  if (typeof x !== "object" || x === null || Array.isArray(x)) return fail(`${where} is not an object`);
  const want = keys.split(" ").sort().join(" ");
  if (Object.keys(x).sort().join(" ") !== want) fail(`${where} has unexpected or missing fields`);
  return x as Obj;
}
const list = (x: unknown, n: number, where: string): unknown[] =>
  Array.isArray(x) && x.length === n ? x : fail(`${where} must have ${n} rows`);
const str = (x: unknown, where: string): string => (typeof x === "string" && x !== "" ? x : fail(`${where} is not text`));
const num = (x: unknown, where: string): Rational => (isRational(x) ? x : fail(`${where} is not an exact number`));
const one = <T extends string>(x: unknown, options: readonly T[], where: string): T =>
  options.includes(x as T) ? (x as T) : fail(`${where} is not an allowed value`);
const unique = (keys: string[], where: string) => { if (new Set(keys).size !== keys.length) fail(`${where} repeats a key`); };

/** Verify the checked bundle completely before any number is shown. Rejects rather than repairs. */
export function parseKyoto(raw: unknown): KyotoScene {
  const b = obj(raw, "schema engine synthetic scoreKind source law facts tasks arms states impacts details", "bundle");
  one(b.schema, ["dreamlab.kyoto-scene/1"], "schema");
  one(b.scoreKind, ["analytic_coverage"], "score kind");
  if (b.synthetic !== true) fail("bundle is not marked synthetic");
  const facts = list(b.facts, 3, "facts").map((f) => {
    const o = obj(f, "id label value", "fact");
    return { id: str(o.id, "fact id"), label: str(o.label, "fact label"), value: str(o.value, "fact value") };
  });
  const ids = facts.map((f) => f.id);
  unique(ids, "facts");
  /** Set members must be known, distinct and in source order, so a joined key is canonical. */
  const set = (x: unknown, where: string): string[] => {
    if (!Array.isArray(x)) return fail(`${where} is not a set`);
    const at = x.map((i) => ids.indexOf(i as string));
    if (at.some((i, k) => i < 0 || (k > 0 && i <= at[k - 1]!))) fail(`${where} is not a canonical set`);
    return x as string[];
  };
  const pair = (x: unknown, where: string): [string, string] => {
    const s = set(x, where);
    return s.length === 2 ? [s[0]!, s[1]!] : fail(`${where} is not a pair`);
  };
  const tasks = list(b.tasks, 3, "tasks").map((t): Task => {
    const o = obj(t, "id label request pair art", "task");
    return {
      id: str(o.id, "task id"), label: str(o.label, "task label"), request: str(o.request, "request"),
      pair: pair(o.pair, "task pair"), art: one(o.art, ["tower", "pagoda", "bridge"], "art"),
    };
  });
  const taskIds = tasks.map((t) => t.id);
  unique(taskIds, "tasks");
  unique(tasks.map((t) => t.art), "art");
  const arms = list(b.arms, 2, "arms").map((a): Arm => {
    const o = obj(a, "id kind rho", "arm");
    const kind = one(o.kind, ["none", "ideal_one"], "arm kind");
    if ((kind === "none") !== (o.rho === null)) fail("arm reliability does not match its kind");
    return { id: str(o.id, "arm id"), kind, rho: o.rho === null ? null : num(o.rho, "rho") };
  });
  const armIds = arms.map((a) => a.id);
  unique(armIds, "arms");
  if (armIds.join() !== "none,one") fail("unexpected arms");
  const l = obj(b.law, "id origin weights", "law");
  const w = obj(l.weights, taskIds.join(" "), "weights");
  const weights = Object.fromEntries(taskIds.map((q) => [q, num(w[q], "weight")]));

  const states = list(b.states, 16, "states").map((s): SceneState => {
    const o = obj(s, "arm active score covered results", "state");
    const results = list(o.results, 3, "results").map((r): TaskState => {
      const x = obj(r, "task score state", "result");
      const score = one(x.score, ["0", "1"], "score");
      const state = one(x.state, ["covered", "recovered", "missing"], "state");
      if ((score === "0") !== (state === "missing")) fail("a status disagrees with its score");
      return { task: one(x.task, taskIds, "result task"), score, state };
    });
    unique(results.map((r) => r.task), "results");
    if (o.covered !== results.filter((r) => r.score === "1").length) fail("a count disagrees with its results");
    return { arm: one(o.arm, armIds, "state arm"), active: set(o.active, "state set"), score: num(o.score, "score"), covered: o.covered as number, results };
  });
  const have = new Set(states.map((s) => keyOf(s.arm, s.active)));
  if (have.size !== 16) fail("states repeats a key");
  const impacts = list(b.impacts, 24, "impacts").map((i): Impact => {
    const o = obj(i, "arm background item without with delta", "impact");
    const background = set(o.background, "background");
    const item = one(o.item, ids, "item");
    if (background.includes(item)) fail("an effect includes its own item");
    return { arm: one(o.arm, armIds, "impact arm"), background, item, without: num(o.without, "without"), with: num(o.with, "with"), delta: num(o.delta, "delta") };
  });
  unique(impacts.map((i) => keyOf(i.arm, i.background, i.item)), "impacts");
  const details = list(b.details, 6, "details").map((d): Detail => {
    const o = obj(d, "arm task target scope background baseline target_score efficiency_residual shapley interactions operands", "detail");
    const target = pair(o.target, "target");
    const task = one(o.task, taskIds, "detail task");
    if (keyOf(target) !== keyOf(tasks.find((t) => t.id === task)!.pair)) fail("an explanation has the wrong target");
    const credit = obj(o.shapley, target.join(" "), "credit");
    const inter = obj(list(o.interactions, 1, "interactions")[0], "index pair value", "interaction");
    const operands = list(o.operands, 4, "operands").map((p) => {
      const x = obj(p, "initial value", "operand");
      return { initial: set(x.initial, "operand set"), value: num(x.value, "operand value") };
    });
    unique(operands.map((p) => keyOf(p.initial)), "operands");
    if (operands.some((p) => p.initial.some((m) => !target.includes(m)))) fail("an operand is outside its target");
    return {
      arm: one(o.arm, armIds, "detail arm"), task, target, scope: one(o.scope, ["local_exact"], "scope"),
      background: set(o.background, "detail background"), baseline: num(o.baseline, "baseline"),
      target_score: num(o.target_score, "target score"), efficiency_residual: num(o.efficiency_residual, "residual"),
      shapley: Object.fromEntries(target.map((m) => [m, num(credit[m], "credit")])),
      interactions: [{ index: one(inter.index, ["sii"], "index"), pair: pair(inter.pair, "interaction pair"), value: num(inter.value, "interaction") }],
      operands,
    };
  });
  unique(details.map((d) => keyOf(d.arm, d.task)), "details");
  return {
    engine: str(b.engine, "engine"), source: str(b.source, "source"), law: { id: str(l.id, "law id"), origin: str(l.origin, "origin"), weights },
    facts, tasks, arms, states, impacts, details,
  };
}

/** Keyed lookups over the verified bundle. Array position is never used for a join. */
export class KyotoIndex {
  private readonly states: Map<string, SceneState>;
  private readonly impacts: Map<string, Impact>;
  private readonly details: Map<string, Detail>;
  readonly order: readonly string[];

  constructor(readonly scene: KyotoScene) {
    this.order = scene.facts.map((f) => f.id);
    this.states = new Map(scene.states.map((s) => [keyOf(s.arm, s.active), s]));
    this.impacts = new Map(scene.impacts.map((i) => [keyOf(i.arm, i.background, i.item), i]));
    this.details = new Map(scene.details.map((d) => [keyOf(d.arm, d.task), d]));
  }

  canonical(ids: Iterable<string>): string[] {
    const s = new Set(ids);
    return this.order.filter((i) => s.has(i));
  }
  private need<T>(x: T | undefined): T { return x ?? fail("a selected result is missing from the bundle"); }
  state(arm: string, active: Iterable<string>): SceneState { return this.need(this.states.get(keyOf(arm, this.canonical(active)))); }
  result(arm: string, active: Iterable<string>, task: string): TaskState {
    return this.need(this.state(arm, active).results.find((r) => r.task === task));
  }
  detail(arm: string, task: string): Detail { return this.need(this.details.get(keyOf(arm, task))); }
  fact(id: string): Fact { return this.need(this.scene.facts.find((f) => f.id === id)); }
  task(id: string): Task { return this.need(this.scene.tasks.find((t) => t.id === id)); }

  /** With-minus-without for one item, holding the arm and every other active memory fixed. */
  effect(arm: string, active: readonly string[], item: string) {
    const background = this.canonical(active.filter((i) => i !== item));
    const row = this.need(this.impacts.get(keyOf(arm, background, item)));
    const on = this.state(arm, [...background, item]);
    const off = this.state(arm, background);
    return { background, row, on, off, futures: on.covered - off.covered };
  }
}
