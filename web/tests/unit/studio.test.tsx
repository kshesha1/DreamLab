import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Metric } from "../../src/model/api";
import schemas from "../../src/model/schemas.gen.json";
import { checkEnvelope, checkFailure, mismatch } from "../../src/model/validate";
import { Value } from "../../src/research/parts";
import { show, term } from "../../src/research/terms";
import { useAction } from "../../src/setup/work";
import { ApiError, problemOf, StudioSource } from "../../src/sources/studio";

const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const failure = (code: string, details: unknown = null) => ({ schema: "dreamlab.studio/1", error: { namespace: "studio", code, stage: "", objectId: null, message: "no", remedy: "", details } });
const metric = (m: Partial<Metric>) => ({ status: "complete", exact: null, decimal: null, unit: "score", lineageHandle: null, reason: null, ...m }) as unknown as Metric;

describe("replies are checked before use", () => {
  it("accepts the documented error and names the first difference otherwise", () => {
    expect(checkFailure(failure("X"))).toBeNull();
    expect(checkFailure({ ...failure("X"), schema: "dreamlab.studio/2" })).toBe("$.schema has an unexpected value");
    expect(checkFailure({ schema: "dreamlab.studio/1" })).toBe("$.error is missing");
    expect(checkFailure(null)).toBe("$ should be an object");
    expect(checkEnvelope({}, "Nope")).toBe("no schema named Nope");
  });
  it.each([
    [1.5, { type: "integer" }, "$ should be a number"], [Number.NaN, { type: "number" }, "$ should be a number"], [3, { type: "integer", maximum: 2 }, "$ is out of range"],
    ["ab", { type: "string", pattern: "^a$" }, "$ has an unexpected form"], [["a", 1], { type: "array", items: { type: "string" } }, "$[1] should be text"],
    [{ a: 1, b: 2 }, { type: "object", properties: { a: { type: "integer" } }, additionalProperties: false }, "$.b is not expected"],
    [JSON.parse('{"__proto__":1}'), { type: "object", properties: {}, additionalProperties: false }, "$.__proto__ is not expected"], [2, { anyOf: [{ type: "null" }, { type: "integer" }] }, null],
  ])("checks %j", (value, node, want) => { expect(mismatch(value, node as never)).toBe(want); });
  it("uses only keywords the checker understands", () => {
    const known = new Set(["$ref", "type", "properties", "required", "additionalProperties", "anyOf", "oneOf", "enum", "const", "items", "pattern", "minimum", "maximum", "minItems", "maxItems", "minLength", "maxLength", "propertyNames", "title", "description", "default", "discriminator", "format"]), odd = new Set<string>();
    const walk = (n: Record<string, unknown>) => { for (const [k, v] of Object.entries(n)) { if (!known.has(k)) odd.add(k); if (k === "properties") Object.values(v as object).forEach(walk); else if (["items", "additionalProperties", "propertyNames"].includes(k) && typeof v === "object") walk(v as never); else if (k === "anyOf" || k === "oneOf") (v as never[]).forEach(walk); } };
    Object.values(schemas as unknown as Record<string, Record<string, unknown>>).forEach(walk);
    expect([...odd]).toEqual([]);
  });
});

describe("client", () => {
  const fetcher = vi.fn<typeof fetch>();
  beforeEach(() => { fetcher.mockReset(); vi.stubGlobal("fetch", fetcher); });
  afterEach(() => { history.replaceState(null, "", "/"); });

  it("removes the launch secret before the first request leaves", async () => {
    history.replaceState(null, "", "/#launch=abcdefghijklmnopqrstuvwx");
    let hash = "unset";
    fetcher.mockImplementation(async (_u, o) => { hash = location.hash; expect(JSON.parse(o!.body as string)).toEqual({ secret: "abcdefghijklmnopqrstuvwx" }); return reply(failure("NOPE"), 401); });
    await expect(new StudioSource().connect()).rejects.toThrow();
    expect(hash).toBe("");
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain("abcdefgh");
  });
  it("tells a lost reply from a refusal, and refuses data it cannot read", async () => {
    const s = new StudioSource();
    fetcher.mockRejectedValueOnce(new TypeError("down"));
    await expect(s.study("an_1")).rejects.toMatchObject({ status: 0, body: { code: "NO_CONNECTION" } });
    fetcher.mockResolvedValueOnce(reply(failure("HASH_MISMATCH"), 409));
    await expect(s.study("an_1")).rejects.toMatchObject({ status: 409, body: { code: "HASH_MISMATCH" } });
    fetcher.mockResolvedValueOnce(reply({ schema: "dreamlab.studio/1", data: { score: 1 } }));
    await expect(s.study("an_1")).rejects.toMatchObject({ body: { code: "BAD_RESPONSE" } });
    fetcher.mockResolvedValueOnce(new Response("<h1>Proxy: /Users/someone</h1>", { status: 502 }));
    await expect(s.study("an_1")).rejects.toMatchObject({ body: { code: "NO_CONNECTION" } });
    expect(problemOf(new Error("/secret/path")).message).not.toContain("secret");
  });
});

describe("one attempt, one key", () => {
  const seen: [object, string][] = [];
  let answers: (() => Promise<string>)[] = [];
  const done = vi.fn();
  function Start({ body }: { body: object }) { const a = useAction((b, k) => { seen.push([b, k]); return answers.shift()!(); }, done); return <>{a.view}<button onClick={() => void a.go(body)}>Go</button></>; }
  const no = (status: number, code: string, details: unknown = null) => () => Promise.reject(new ApiError(status, failure(code, details).error as never));
  const press = async (name: string) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); };
  beforeEach(() => { seen.length = 0; done.mockReset(); });

  it("repeats the key only when the reply was lost and nothing changed", async () => {
    answers = [no(0, "NO_CONNECTION"), no(0, "NO_CONNECTION"), () => Promise.resolve("ok"), () => Promise.resolve("ok")];
    const view = render(<Start body={{ a: 1 }} />);
    await press("Go"); await press("Go");
    view.rerender(<Start body={{ a: 2 }} />);
    await press("Go"); await press("Go");
    const keys = seen.map(([, k]) => k);
    expect(keys[0]).toBe(keys[1]);
    expect(new Set(keys).size).toBe(3);
    expect(done).toHaveBeenCalledTimes(2);
  });
  it("sends exactly the amounts shown, and only after a yes", async () => {
    answers = [no(409, "CONFIRMATION_REQUIRED", { externalCalls: 12, costUsd: "0.40", retainContent: true, uncertainCalls: 2 }), () => Promise.resolve("ok")];
    render(<Start body={{ plan: "p" }} />);
    await press("Go");
    const ask = screen.getByRole("alertdialog").textContent;
    for (const part of ["12 outside calls", "$0.40", "keeps answers and prompts", "2 calls may already"]) expect(ask).toContain(part);
    expect(seen).toHaveLength(1);
    await press("I understand, start");
    expect(seen[1]![0]).toEqual({ plan: "p", confirmation: { externalCalls: 12, costUsd: "0.40", retainContent: true, uncertainCalls: 2 } });
    expect(seen[1]![1]).not.toBe(seen[0]![1]);
  });
});

describe("values", () => {
  it("names every kind of gap and never shows one as zero", () => {
    expect(["missing", "unmeasured", "unavailable"].map((status) => show(metric({ status: status as never })))).toEqual(["Incomplete", "Not measured", "Unavailable"]);
    expect(show(metric({ decimal: "0" }))).toBe("0.0%");
    expect(show(metric({ decimal: "-0.15", unit: "difference" }))).toBe("\u221215.0 pts");
    expect(show(metric({ decimal: "0", unit: "difference" }))).toBe("0 pts");
    expect(term("a_new_engine_word")).toBe("a_new_engine_word");
  });
  it("marks a gap for assistive technology and styling", () => {
    render(<Value m={metric({ status: "missing" })} />);
    expect(screen.getByText("Incomplete")).toBeTruthy();
  });
});
