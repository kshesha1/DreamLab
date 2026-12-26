import { describe, expect, it } from "vitest";
import raw from "../../src/fixtures/kyoto.scene.json";
import { FixtureError, KyotoIndex, parseKyoto } from "../../src/model/kyoto";
import { toNumber } from "../../src/model/format";

const index = new KyotoIndex(parseKyoto(raw));
const sets = Array.from({ length: 8 }, (_, bits) => index.order.filter((_, i) => bits & (1 << i)));
// Stated here again, on purpose: the expectation must not come from the code under test.
const PAIRS: Record<string, string[]> = { pickup: ["station", "time"], checkin: ["time", "hotel"], route: ["station", "hotel"] };
const truth = (arm: string, active: readonly string[], task: string) => {
  const gaps = PAIRS[task]!.filter((i) => !active.includes(i)).length;
  return gaps === 0 ? "covered" : gaps === 1 && arm === "one" ? "recovered" : "missing";
};
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- deliberately malformed input
type Bundle = Record<string, any>;
const broken = (change: (b: Bundle) => void) => { const b = structuredClone(raw) as Bundle; change(b); return () => parseKyoto(b); };

describe("Kyoto bundle (K01)", () => {
  it.each(["none", "one"])("has all eight states under %s, in any input order", (arm) => {
    for (const s of sets) for (const order of [s, [...s].reverse()]) {
      const state = index.state(arm, order);
      for (const t of Object.keys(PAIRS)) expect(index.result(arm, order, t).state).toBe(truth(arm, s, t));
      expect(state.covered).toBe(Object.keys(PAIRS).filter((t) => truth(arm, s, t) !== "missing").length);
      expect(toNumber(state.score)).toBeCloseTo(state.covered / 3, 12);
    }
  });
  it("has 24 conditional effects that agree with their two states", () => {
    let n = 0;
    for (const arm of ["none", "one"]) for (const s of sets) for (const item of index.order) {
      const e = index.effect(arm, s, item);
      expect(e.background).not.toContain(item);
      expect(toNumber(e.row.delta)).toBeCloseTo(e.futures / 3, 12);
      if (!s.includes(item)) n += 1;
    }
    expect(n).toBe(24);
  });
  it("has six pair explanations: equal credit, interaction +1 without and -1 with a lookup (K03)", () => {
    for (const [arm, value] of [["none", "1"], ["one", "-1"]] as const) for (const [task, pair] of Object.entries(PAIRS)) {
      const d = index.detail(arm, task);
      expect(d.interactions[0]).toEqual({ index: "sii", pair, value });
      expect(Object.values(d.shapley)).toEqual(["1/2", "1/2"]);
      expect(d.efficiency_residual).toBe("0");
      expect(d.scope).toBe("local_exact");
    }
  });
  it("joins by key, so shuffled rows give the same answers", () => {
    const b = structuredClone(raw) as Bundle;
    for (const k of ["states", "impacts", "details"]) b[k].reverse();
    const other = new KyotoIndex(parseKyoto(b));
    for (const s of sets) expect(other.state("one", s)).toEqual(index.state("one", s));
  });
  it("keeps exact strings through JSON", () => expect(JSON.parse(JSON.stringify(raw))).toEqual(raw));

  it.each<[string, (b: Bundle) => void]>([
    ["unknown schema", (b) => { b.schema = "dreamlab.kyoto-scene/2"; }],
    ["an extra field", (b) => { b.private = {}; }],
    ["a missing state", (b) => { b.states.pop(); }],
    ["a duplicate state", (b) => { b.states[1] = b.states[0]; }],
    ["a duplicate effect", (b) => { b.impacts[1] = b.impacts[0]; }],
    ["a duplicate explanation", (b) => { b.details[1] = b.details[0]; }],
    ["a duplicate fact", (b) => { b.facts[1].id = b.facts[0].id; }],
    ["a set out of order", (b) => { b.states.find((s: Bundle) => s.active.length === 3).active.reverse(); }],
    ["an unknown memory", (b) => { b.states.find((s: Bundle) => s.active.length === 1).active = ["ticket"]; }],
    ["a float score", (b) => { b.states[0].score = 0.5; }],
    ["a status that disagrees with its score", (b) => { b.states[0].results[0].state = "covered"; b.states[0].results[0].score = "0"; }],
    ["a wrong count", (b) => { b.states[0].covered = 2; }],
    ["a wrong target", (b) => { b.details[0].target = ["station", "hotel"]; }],
    ["a non-synthetic flag", (b) => { b.synthetic = false; }],
    ["a missing weight", (b) => { delete b.law.weights.route; }],
  ])("rejects %s", (_, change) => expect(broken(change)).toThrow(FixtureError));
  it.each([null, [], "x", {}])("rejects %j", (x) => expect(() => parseKyoto(x)).toThrow(FixtureError));
});
