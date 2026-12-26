import { beforeEach, describe, expect, it, vi } from "vitest";
import { percent, points, rational, signedInt, signedRational, toNumber } from "../../src/model/format";
import { canonical, clampYaw, reduce, start, type Selection } from "../../src/model/selection";
import { Timeline } from "../../src/experiment/timeline";

describe("format", () => {
  it("signs differences, never zero", () => {
    expect(points("-3/20")).toBe("\u221215.0 pts");
    expect(points("1/3")).toBe("+33.3 pts");
    expect(points("0")).toBe("0 pts");
    expect([signedInt(2), signedInt(0), signedInt(-1)]).toEqual(["+2", "0", "\u22121"]);
    expect([signedRational("1"), signedRational("-1/2"), signedRational("0")]).toEqual(["+1", "\u22121/2", "0"]);
  });
  it("keeps fractions exact and never rounds a small value to zero", () => {
    expect(rational("47/60")).toBe("47/60");
    expect(percent("1/100000")).toBe("<0.1%");
    expect(percent("93/100")).toBe("93.0%");
    expect(toNumber("7/20")).toBe(0.35);
  });
  it("does not turn bad input into a number", () => { expect(percent("")).not.toMatch(/NaN/); expect(percent("n/a")).toBe("unavailable"); });
});

const home: Selection = { source: "kyoto", analysis: "k", arm: "none", law: "u", active: ["a", "b", "c"], focusTask: null, inspectedItem: null, lens: "overview", target: null, versus: null, diagnosticMode: false };
const order = ["a", "b", "c"];
describe("selection", () => {
  const s0 = start(home, order);
  it("toggles in source order and remembers what was inspected", () => {
    const off = reduce(s0, { type: "toggle", id: "a" });
    expect(off.selection).toMatchObject({ active: ["b", "c"], inspectedItem: "a" });
    expect(reduce(off, { type: "toggle", id: "a" }).selection.active).toEqual(order);
  });
  it("keeps set, item, arm, law and yaw when a detail closes", () => {
    let s = reduce(reduce(s0, { type: "toggle", id: "b" }), { type: "yaw", id: "q", value: 40 });
    s = reduce(reduce(s, { type: "focus", task: "q" }), { type: "arm", id: "one" });
    s = reduce(s, { type: "lens", lens: "math" });
    s = reduce(s, { type: "back" });
    expect(s.selection.lens).toBe("evidence");
    s = reduce(s, { type: "back" });
    expect(s.selection).toMatchObject({ focusTask: null, active: ["a", "c"], inspectedItem: "b", arm: "one", law: "u" });
    expect(s.presentation.yaw.q).toBe(40);
  });
  it("a spotlight changes neither the selection nor its generation", () => {
    const s = reduce(s0, { type: "emphasis", value: { kind: "item", id: "a" } });
    expect(s.selection).toBe(s0.selection);
    expect(s.presentation.generation).toBe(s0.presentation.generation);
  });
  it("returns to the last eligible set when diagnostics close", () => {
    let s = reduce(s0, { type: "diagnostic", on: true });
    s = reduce(s, { type: "choose", active: ["c"] });
    expect(reduce(s, { type: "diagnostic", on: false }).selection.active).toEqual(order);
  });
  it("rejects unknown memories and bounds yaw", () => {
    expect(() => canonical(order, ["z"])).toThrow();
    expect([clampYaw(-9), clampYaw(99), clampYaw(30)]).toEqual([8, 50, 30]);
  });
  it("reset restores the opening selection", () => {
    const s = reduce(reduce(s0, { type: "toggle", id: "a" }), { type: "reset" });
    expect(s.selection).toEqual(home);
    expect(s.presentation.generation).toBeGreaterThan(1);
  });
});

describe("timeline", () => {
  let ran: number[] = [];
  const steps = [0, 100, 300].map((at) => ({ at, run: () => ran.push(at) }));
  beforeEach(() => { ran = []; vi.useFakeTimers(); return () => vi.useRealTimers(); });
  const make = () => new Timeline(() => undefined, () => performance.now());
  it("runs on schedule and then stops", () => {
    const t = make(); t.play(steps); expect(ran).toEqual([0]);
    vi.advanceTimersByTime(120); expect(ran).toEqual([0, 100]);
    vi.advanceTimersByTime(200); expect(ran).toEqual([0, 100, 300]); expect(t.state).toBe("idle");
  });
  it("does not count time spent paused", () => {
    const t = make(); t.play(steps); vi.advanceTimersByTime(60); t.pause(); vi.advanceTimersByTime(30_000); expect(ran).toEqual([0]);
    t.resume(); vi.advanceTimersByTime(30); expect(ran).toEqual([0]); vi.advanceTimersByTime(20); expect(ran).toEqual([0, 100]);
  });
  it("steps by hand, and cancel drops everything still scheduled", () => {
    const t = make(); t.play(steps); t.next(); expect(ran).toEqual([0, 100]); t.cancel(); vi.advanceTimersByTime(30_000); expect(ran).toEqual([0, 100]);
  });
});
