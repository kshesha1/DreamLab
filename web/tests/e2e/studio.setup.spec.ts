import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import type { Page } from "@playwright/test";
import { condition, expect, figures, files, holds, launch, open, score, tab, test } from "./studio.fixture";
import { ROOT } from "./setup";

const design = async (p: Page, label: string) => { await p.getByLabel("Start from").selectOption({ label }); await expect(p.getByLabel("Name", { exact: true }).first()).toHaveValue("cov0"); };
const ATLAS_PLAN = { "Allowed sets": "3", "Other sets": "4", Requests: "3", "Results needed": "105", Calculated: "63", "Reader calls": "42", Searches: "21", "Outside calls, at most": "0", "Cost, at most": "$0" };
/** From a frozen case to an open study, the way a person does it. */
async function measure(p: Page) {
  await design(p, "Atlas design");
  await p.getByRole("button", { name: "Work out the plan" }).click();
  expect(await figures(p, "plan")).toMatchObject(ATLAS_PLAN);
  await p.getByRole("button", { name: "Continue to run" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
  await expect(score(p)).toHaveText("33.3%");
}

test("both Atlas paths, from source to results (A01, A03)", async ({ studio: p }) => {
  test.setTimeout(120_000);
  // A written case.
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await expect(p.getByText("Private evaluation: answers and needed facts")).toBeVisible();
  await expect(p.getByText("region: eu-west-1, queue: ops-7")).toBeHidden();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await measure(p);
  const first = p.url();
  await condition(p, "cov1"); await expect(score(p)).toHaveText("100.0%");

  // A conversation, built by rules.
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas trace/ }).click();
  await p.getByLabel("Use messages up to and including").selectOption("e03");
  await p.getByRole("button", { name: "Find memories" }).click();
  await expect(p.getByRole("region", { name: "Review what was found" })).toContainText("Ready to freeze");
  await expect(p.getByText("Checked by rules")).toHaveCount(3);
  await p.getByRole("button", { name: "Keep every request" }).click();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await measure(p);
  expect(p.url()).not.toBe(first);

  // What it used, under each count's own name.
  await p.getByLabel("Study menu").click();
  await p.getByRole("button", { name: "Run details" }).click();
  const used = p.getByRole("region", { name: "What it used" });
  for (const [k, v] of [["Results needed", "105"], ["Calculated", "63"], ["Reader attempts", "21"], ["Reused from a shared result", "21"], ["Outside calls", "0"]] as const) await expect(used.locator("dl > div").filter({ has: p.getByText(k, { exact: true }) }).locator("dd")).toHaveText(v);

  // Another workload over the same results.
  await p.getByText("Change the workload").click();
  await p.getByLabel("Open a workload file").setInputFiles(join(ROOT, "examples/atlas/laws.json"));
  await expect(p.getByText("Using laws.json")).toBeVisible();
  await p.getByRole("button", { name: "Apply the workload" }).click();
  await expect(p.getByText("Same measurements. 0 additional reader calls.")).toBeVisible({ timeout: 20_000 });
  await p.getByRole("button", { name: "Open the results" }).click();
  await tab(p, "Workloads");
  for (const [arm, gain] of [["cov0", "+35.0 pts"], ["cov50", "+17.5 pts"], ["cov1", "0 pts"]] as const) { await condition(p, arm); await expect(p.getByTestId("adaptation")).toContainText(`Gain from adapting${gain}`); }
  await p.goto(first); await expect(score(p)).toHaveText("33.3%");
});

test("one press runs once, even when the reply is lost and the page is reloaded", async ({ studio: p, server }) => {
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await design(p, "Atlas design");
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await p.getByRole("button", { name: "Continue to run" }).click();
  const before = await p.evaluate(() => fetch("/api/v1/runs").then((r) => r.json()).then((x) => x.data.total as number));
  const keys: string[] = [];
  let lost = true;
  await p.route("**/api/v1/runs", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    keys.push(route.request().headers()["idempotency-key"]!);
    if (lost) { lost = false; await route.fetch(); return route.abort(); } // The server did the work. The reply never arrived.
    return route.continue();
  });
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(p.getByRole("alert")).toContainText("The studio did not answer.");
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBe(keys[1]);
  expect(await p.evaluate(() => fetch("/api/v1/runs").then((r) => r.json()).then((x) => x.data.total as number))).toBe(before + 1);
  await p.reload();
  await expect(score(p)).toHaveText("33.3%");
  expect(server.log()).not.toMatch(/Traceback|eu-west-1/);
});

test("bad input points at the field and keeps the edits", async ({ studio: p }) => {
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await p.getByLabel("Weight of q01 in uniform").fill("1/2");
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await expect(p.getByRole("alert")).toContainText("weights must sum exactly to one");
  await expect(p.getByLabel("Weight of q01 in uniform")).toBeFocused();
  await expect(p.getByLabel("Weight of q01 in uniform")).toHaveValue("1/2");
  await p.getByLabel("Weight of q01 in uniform").fill("1/3");
  const limit = p.getByRole("group", { name: "How much can be kept" }).getByLabel("Limit");
  await limit.fill("99");
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await expect(p.getByRole("alert")).toHaveAttribute("data-code", "INFEASIBLE_BUDGET");
  await expect(limit).toBeFocused();
  await limit.fill("2");
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await expect(p.getByRole("region", { name: "Choose what to measure" })).toBeVisible();
  await p.getByLabel("Most results").fill("5");
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await expect(p.getByRole("alert")).toHaveAttribute("data-code", "PLAN_TOO_LARGE");
  await expect(p.getByRole("button", { name: "Continue to run" })).toHaveCount(0);
});

test("keeping private text needs a clear yes", async ({ studio: p }) => {
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await p.getByLabel("Keep prompts and answers in the run folder").check();
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await p.getByRole("button", { name: "Continue to run" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  const ask = p.getByRole("alertdialog");
  await expect(ask).toContainText("keeps answers and prompts");
  await ask.getByRole("button", { name: "Cancel" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await ask.getByRole("button", { name: "I understand, start" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
});

test("nothing after the checkpoint, and no private text, gets out", async ({ studio: p, server }) => {
  test.setTimeout(90_000);
  const seen: string[] = [];
  p.on("response", (r) => { if (r.url().includes("/api/")) void r.text().then((t) => seen.push(`${new URL(r.url()).pathname}\n${t}`), () => undefined); });
  const rows = [["e01", "The Atlas region is REGION-CANARY."], ["e02", "The Atlas queue is QUEUE-CANARY."], ["e03", "The Atlas owner is OWNER-CANARY."], ["e04", "SUFFIX-CANARY was said later."]];
  const text = rows.map(([id, t], i) => JSON.stringify({ session: "demo", id, seq: i + 1, role: "user", text: t })).join("\n");
  await p.goto("/#/new");
  await p.getByLabel("Open a conversation file").setInputFiles({ name: "private chat.jsonl", mimeType: "application/jsonl", buffer: Buffer.from(text) });
  await p.getByLabel("Use messages up to and including").selectOption("e03");
  await p.getByRole("button", { name: "Find memories" }).click();
  await expect(p.getByRole("region", { name: "Review what was found" })).toBeVisible();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await p.getByRole("button", { name: "Continue to run" }).click();
  const start = seen.length;
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
  for (const name of ["Facts together", "Workloads", "Lookup", "Deciding early", "All measurements", "Choice"]) { await tab(p, name); await expect(p.locator(".waiting")).toHaveCount(0); }
  await p.getByLabel("Study menu").click();
  await p.getByRole("button", { name: "Make a public copy" }).click();
  await expect(p.getByRole("dialog")).toContainText("Nothing is uploaded.");
  await p.getByRole("button", { name: "Make the copy" }).click();
  const [file] = await Promise.all([p.waitForEvent("download"), p.getByRole("link", { name: "Download the copy" }).click()]);
  const zip = await file.path();
  const everything = seen.join("\n");
  expect(everything).not.toContain("SUFFIX-CANARY");
  expect(seen.slice(start).join("\n")).not.toMatch(/(REGION|QUEUE|OWNER)-CANARY/); // Results never carry the text.
  const { execFileSync } = await import("node:child_process");
  const inside = execFileSync("unzip", ["-p", zip]).toString();
  expect(inside).toContain("dreamlab.public/1");
  expect(inside).not.toMatch(/CANARY|private chat|eu-west/);
  expect(server.log()).not.toContain("CANARY");
  expect(await p.evaluate(async () => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, await indexedDB.databases(), await caches.keys(), document.cookie, location.href]))).not.toMatch(/CANARY|demo|csrf/);
  expect(Object.keys(await p.evaluate(() => ({ ...localStorage }))).filter((k) => k !== "dreamlab.preferences")).toEqual([]);
  // The later message exists only in the file the person gave us, never in a case, run or export.
  const leaked = files(join(server.folder, "work")).filter((f) => !f.includes("/staged/") && holds(f, "SUFFIX-CANARY"));
  expect(leaked).toEqual([]);
});

test("read only means nothing can change", async ({ browser }, info) => {
  const folder = mkdtempSync(join(tmpdir(), "dreamlab-readonly-"));
  const s = await launch(browser, 8850 + info.parallelIndex, folder, ["--read-only"]);
  try {
    const c = await browser.newContext({ storageState: s.state, baseURL: s.url }), p = await c.newPage();
    await open(p, "ledger");
    await expect(score(p)).toHaveText("45.0%");
    await p.goto("/#/");
    await expect(p.getByText("Read only")).toBeVisible();
    await expect(p.getByRole("link", { name: /New experiment/ })).toHaveCount(1);
    await p.goto("/#/new");
    await expect(p.getByText("started as read only")).toBeVisible();
    await c.close();
  } finally { await s.stop(); rmSync(folder, { recursive: true, force: true }); }
});

test("a restart asks for a new link and keeps the work", async ({ browser }, info) => {
  const folder = mkdtempSync(join(tmpdir(), "dreamlab-restart-"));
  const s = await launch(browser, 8870 + info.parallelIndex, folder);
  try {
    const c = await browser.newContext({ storageState: s.state, baseURL: s.url }), p = await c.newPage();
    await open(p, "atlas");
    const at = p.url();
    await s.stop();
    await p.locator(".control-actions").getByLabel("Condition").selectOption("cov1");
    await expect(p.getByRole("alert")).toContainText("The studio did not answer.", { timeout: 15_000 });
    const link = await s.restart();
    await p.goto(at); await p.reload();
    await expect(p.getByRole("heading", { name: "Open the studio from its link" })).toBeVisible();
    await p.goto(link);
    await expect(p.getByRole("heading", { name: "Studies" })).toBeVisible();
    const again = await browser.newContext(), q = await again.newPage();
    await q.goto(link); // A launch link works once.
    await expect(q.getByRole("heading", { name: "Open the studio from its link" })).toBeVisible();
    await again.close(); await c.close();
  } finally { await s.stop(); rmSync(folder, { recursive: true, force: true }); }
});

test("the demo runs inside the studio without asking the engine", async ({ studio: p }) => {
  const calls: string[] = [];
  await p.goto("/#/kyoto");
  await expect(score(p)).toHaveText("3 / 3");
  p.on("request", (r) => { if (r.url().includes("/api/")) calls.push(r.url()); });
  await p.getByTestId("chip-time").click();
  await expect(score(p)).toHaveText("1 / 3");
  expect(calls).toEqual([]);
});

test("a rejected request leaves the draft, and typed weights make a new view", async ({ studio: p }) => {
  test.setTimeout(90_000);
  await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas trace/ }).click();
  await p.getByLabel("Use messages up to and including").selectOption("e03");
  await p.getByRole("button", { name: "Find memories" }).click();
  const review = p.getByRole("region", { name: "Review what was found" });
  await p.getByRole("button", { name: "Keep every request" }).click();
  await review.getByRole("combobox", { name: /^Use / }).last().selectOption("reject");
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await expect(p.getByRole("region", { name: "Choose what to measure" })).toBeVisible();
  await design(p, "Atlas design");
  await p.getByRole("button", { name: "Work out the plan" }).click();
  expect(await figures(p, "plan")).toMatchObject({ Requests: "2" });
  await p.getByRole("button", { name: "Continue to run" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
  await p.getByLabel("Study menu").click();
  await p.getByRole("button", { name: "Run details" }).click();
  await p.getByText("Change the workload").click();
  const box = p.locator("details", { hasText: "Change the workload" }), weights = box.locator(".row-tools").last().locator("input");
  await expect(weights).toHaveCount(2);
  await weights.nth(0).fill("1/4"); await weights.nth(1).fill("1/4");
  await box.getByRole("button", { name: "Apply the workload" }).click();
  await expect(box.getByRole("alert")).toBeVisible();
  await weights.nth(1).fill("3/4");
  await box.getByRole("button", { name: "Apply the workload" }).click();
  await expect(p.getByText("Same measurements. 0 additional reader calls.")).toBeVisible({ timeout: 20_000 });
  await p.getByRole("button", { name: "Open the results" }).click();
  await expect(p.locator(".control-actions").getByLabel("Workload")).toContainText("mine");
});

test("saved answers can be graded again without changing the originals", async ({ studio: p }) => {
  test.setTimeout(90_000);
  const changed = JSON.parse(readFileSync(join(ROOT, "examples/atlas/authored.json"), "utf8"));
  const key = changed.private.keys.q01;
  key.answer = Object.fromEntries(Object.keys(key.answer).map((k) => [k, "nowhere"])); key.supports = null; changed.case_id = "other-key";
  await p.goto("/#/new");
  await p.getByLabel("Open a case file").setInputFiles({ name: "other key.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(changed)) });
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await expect(p.getByRole("region", { name: "Choose what to measure" })).toBeVisible();
  // The answer key is part of what a case means, so this case has its own identity.
  const digest = await p.evaluate(() => fetch("/api/v1/cases").then((r) => r.json()).then((x) => (x.data.cases as { created?: number; semanticDigest: string; label: string }[]).find((c) => c.label.includes("other-key"))?.semanticDigest.slice(0, 6) ?? ""));
  expect(digest).not.toBe("");
  await p.goto("/#/"); await p.goto("/#/new");
  await p.getByRole("button", { name: /^Atlas case/ }).click();
  await p.getByRole("button", { name: "Freeze this case" }).click();
  await design(p, "Atlas design");
  await p.getByLabel("Keep prompts and answers in the run folder").check();
  await p.getByRole("button", { name: "Work out the plan" }).click();
  await p.getByRole("button", { name: "Continue to run" }).click();
  await p.getByRole("button", { name: "Run and analyze" }).click();
  await p.getByRole("alertdialog").getByRole("button", { name: "I understand, start" }).click();
  await expect(p.getByTestId("summary")).toBeVisible({ timeout: 30_000 });
  await condition(p, "rules0"); await expect(score(p)).toHaveText("33.3%");
  const study = p.url();
  await p.getByLabel("Study menu").click();
  await p.getByRole("button", { name: "Run details" }).click();
  await p.getByText("Grade the saved answers again").click();
  const list = p.getByLabel("Answer key from"), other = list.locator("option").filter({ hasText: digest });
  await list.selectOption(await other.first().getAttribute("value"));
  await p.getByRole("button", { name: "Grade again" }).click();
  await expect(p.getByText("The new grades are saved beside the originals")).toContainText("wrong 5, abstain 27, correct 10", { timeout: 20_000 });
  await p.goto(study); await condition(p, "rules0"); await expect(score(p)).toHaveText("33.3%");
});
