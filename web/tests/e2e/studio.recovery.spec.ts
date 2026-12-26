import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, figures, launch, score, tab, test } from "./studio.fixture";

interface Asked { operation: string; payload: { events: { id: string; text: string }[]; fields: Record<string, string> } }
/** A scripted stand-in on this computer. It answers from a fixed rule and drops one connection after reading the request. */
async function stand(dropRead: number) {
  const seen: string[] = [];
  let reads = 0;
  const bind = (memory: string, literal: string) => ({ memory, literal, occurrence: 0, op: "copy" });
  const task = (request: string, bindings: Record<string, ReturnType<typeof bind>>) => ({ request, fields: Object.fromEntries(Object.keys(bindings).map((k) => [k, "str"])), bindings, uncertain: false, supports: [[...new Set(Object.values(bindings).map((b) => b.memory))].sort()] });
  const server: Server = createServer((req, res) => {
    let text = "";
    req.on("data", (d: Buffer) => { text += d.toString(); });
    req.on("end", () => {
      const q = JSON.parse(text) as Asked;
      seen.push(q.operation);
      let output: unknown;
      if (q.operation === "extract") output = { ambiguities: [], candidates: q.payload.events.flatMap((e) => [...e.text.matchAll(/\S[^.]*\./g)].map((m) => ({ event: e.id, quote: m[0].trim(), occurrence: 0 }))) };
      else if (q.operation === "construct") output = { tasks: [task("Which city was chosen for Borealis, and who receives escalations?", { city: bind("m01", "Oslo"), contact: bind("m02", "Priya") }), task("Who receives escalations, and which day does support start?", { contact: bind("m02", "Priya"), day: bind("m03", "Thursday") })] };
      else { if (++reads === dropRead) return void req.socket.destroy(); output = Object.fromEntries(Object.keys(q.payload.fields).map((k) => [k, null])); }
      res.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ output, model_revision: "scripted", request_id: "r", usage: { input_tokens: 10, output_tokens: 5 } }));
    });
  });
  await new Promise<void>((ok) => server.listen(0, "127.0.0.1", ok));
  return { server, seen, reads: () => reads, port: (server.address() as AddressInfo).port };
}

test("an uncertain call is never repeated without a counted yes", async ({ browser }, info) => {
  test.setTimeout(120_000);
  const folder = mkdtempSync(join(tmpdir(), "dreamlab-model-")), model = await stand(3), provider = join(folder, "provider.json");
  writeFileSync(provider, JSON.stringify({ schema: "dreamlab.provider/1", transport: "http_bridge", endpoint: `http://127.0.0.1:${model.port}/v1`, model: "scripted", credential_env: null, trust: "loopback", timeout_seconds: 20, max_input_bytes: 24000, max_output_tokens: 1024, max_calls: 500, max_cost_usd: "0", pricing: "declared_local_zero", seed_supported: false }));
  const s = await launch(browser, 8890 + info.parallelIndex, folder, ["--provider", `p=${provider}`]);
  try {
    const c = await browser.newContext({ storageState: s.state, baseURL: s.url }), p = await c.newPage();
    const said = (text: string, i: number) => JSON.stringify({ session: "s", id: `e0${i + 1}`, seq: i + 1, role: "user", text });
    await p.goto("/#/new");
    await p.getByLabel("Open a conversation file").setInputFiles({ name: "talk.jsonl", mimeType: "application/jsonl", buffer: Buffer.from(["For Borealis we settled on Oslo. Route escalations to Priya.", "Support starts Thursday."].map(said).join("\n")) });
    await p.getByLabel("Found by").selectOption("model");
    await p.getByRole("button", { name: "Find memories" }).click();
    const ask = p.getByRole("alertdialog");
    await expect(ask).toContainText("up to 500 outside calls");
    expect(model.seen).toEqual([]); // Nothing is sent before the yes.
    await ask.getByRole("button", { name: "I understand, start" }).click();
    await expect(p.getByRole("region", { name: "Review what was found" })).toContainText("Suggested by a model");
    await p.getByRole("button", { name: "Freeze this case" }).click();
    await expect(p.getByRole("alert")).toHaveAttribute("data-code", "NEEDS_REVIEW");
    await p.getByLabel("Accept requests that are only provisionally checked").check();
    await p.getByRole("button", { name: "Freeze this case" }).click();
    await expect(p.getByRole("region", { name: "Choose what to measure" })).toBeVisible();
    await p.getByLabel("Open a design file").setInputFiles({ name: "d.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify({ schema: "dreamlab.design/1", seed: 17, limits: { max_cells: 200, max_remote_calls: 500, max_cost_usd: "0" }, arms: [{ id: "r", reader: "model", provider: "p", recovery: { kind: "none" }, max_context_tokens: 16000 }] })) });
    await p.getByRole("button", { name: "Work out the plan" }).click();
    const calls = Number((await figures(p, "plan"))["Outside calls, at most"]);
    expect(calls).toBeGreaterThanOrEqual(14);
    await p.getByRole("button", { name: "Continue to run" }).click();
    await p.getByRole("button", { name: "Run and analyze" }).click();
    await expect(ask).toContainText(`up to ${calls} outside calls`);
    expect(model.reads()).toBe(0);
    await ask.getByRole("button", { name: "I understand, start" }).click();
    await expect(p.getByText("Needs your decision")).toBeVisible({ timeout: 30_000 });
    expect(model.reads()).toBe(14);

    await p.goto("/#/");
    await p.getByRole("link", { name: /^Open the run:/ }).click();
    await p.getByRole("button", { name: "Analyze", exact: true }).click();
    await p.getByRole("button", { name: "Open the results" }).click();
    await expect(p.getByText("Some planned results are missing.")).toBeVisible();
    await tab(p, "All measurements");
    await expect(p.getByTestId("table")).toContainText("Incomplete");
    await p.getByLabel("Study menu").click();
    await p.getByRole("button", { name: "Run details" }).click();

    // Resuming alone leaves the uncertain call where it is.
    await p.getByRole("button", { name: "Resume the run" }).click();
    await ask.getByRole("button", { name: "I understand, start" }).click();
    await expect(p.getByText("Needs your decision").first()).toBeVisible({ timeout: 30_000 });
    expect(model.reads()).toBe(14);
    await p.reload();
    await p.getByLabel(/Send 1 uncertain call again/).check();
    await p.getByRole("button", { name: "Resume the run" }).click();
    await expect(ask).toContainText("1 call may already have gone through");
    await ask.getByRole("button", { name: "Cancel" }).click();
    expect(model.reads()).toBe(14);
    await p.getByRole("button", { name: "Resume the run" }).click();
    await ask.getByRole("button", { name: "I understand, start" }).click();
    await expect.poll(model.reads).toBe(15);
    await p.reload();
    await expect(p.getByRole("button", { name: "Resume the run" })).toHaveCount(0);
    await expect(p.getByRole("region", { name: "Analyze" })).toBeVisible();
    expect(s.log()).not.toMatch(/Oslo|Priya|Traceback/);
  } finally { await s.stop(); model.server.close(); rmSync(folder, { recursive: true, force: true }); }
});

test("a failed report is retried from the saved results", async ({ studio: p, server }) => {
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await p.getByLabel("Start from").selectOption({ label: "Atlas design" });
  await expect(p.getByLabel("Name", { exact: true }).first()).toHaveValue("cov0");
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await p.getByRole("button", { name: "Continue to run" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(score(p)).toHaveText("33.3%", { timeout: 30_000 });
  const study = p.url().split("/").pop()!;
  const run = await p.evaluate((a) => fetch(`/api/v1/analyses/${a}`).then((r) => r.json()).then((x) => x.data.run as string), study);
  await p.goto(`/#/run/${run}`);
  const used = p.getByRole("region", { name: "What it used" });
  const before = await used.innerText();
  await p.goto(`/#/study/${study}`);
  await p.getByLabel("Study menu").click();
  await p.route("**/report", (route) => route.fulfill({ status: 500, contentType: "application/json", body: JSON.stringify({ schema: "dreamlab.studio/1", error: { namespace: "studio", code: "INTERNAL", stage: "report", objectId: null, message: "The report could not be written.", remedy: "", details: null } }) }), { times: 1 });
  await p.getByRole("button", { name: "Read the report" }).click();
  await expect(p.getByRole("alert")).toContainText("The report could not be written.");
  await p.getByRole("button", { name: "Try again" }).click();
  await expect(p.getByRole("alert")).toHaveCount(0);
  await expect(p.getByRole("dialog").locator("pre")).toContainText("cov0");
  await p.goto(`/#/run/${run}`);
  expect(await used.innerText()).toBe(before);
  expect(server.log()).not.toContain("Traceback");
});
