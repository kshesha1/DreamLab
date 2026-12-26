import { test as base, expect, type Browser, type Page } from "@playwright/test";
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { PYTHON, ROOT } from "./setup";

export interface Studio { url: string; folder: string; log: () => string; state: Awaited<ReturnType<Awaited<ReturnType<Browser["newContext"]>>["storageState"]>>; restart: () => Promise<string>; stop: () => Promise<void> }

/** The real launcher on its own workspace. Its printed link is the only way in. */
export async function launch(browser: Browser, port: number, folder: string, extra: string[] = []): Promise<Studio> {
  const studies = process.env.DREAMLAB_STUDIES!;
  let child: ChildProcess, text = "";
  const url = `http://127.0.0.1:${port}`;
  const up = async () => {
    text = "";
    child = spawn(PYTHON, ["-m", "dreamlab.studio.cli", "--workspace", join(folder, "work"), "--port", String(port), "--runs-root", join(studies, "runs"), "--cases-root", join(studies, "cases"), ...extra], { cwd: ROOT });
    child.stdout!.on("data", (d: Buffer) => { text += d.toString(); }); child.stderr!.on("data", (d: Buffer) => { text += d.toString(); });
    await expect.poll(() => /#launch=\S+/.test(text), { timeout: 20_000, message: "the studio starts" }).toBe(true);
    await expect.poll(() => fetch(url).then((r) => r.status, () => 0), { timeout: 20_000 }).toBe(200);
    return /http\S+#launch=\S+/.exec(text)![0];
  };
  const down = () => new Promise<void>((done) => { if (child.exitCode !== null || child.signalCode !== null) done(); else { child.once("exit", () => done()); child.kill("SIGTERM"); } });
  const link = await up();
  const context = await browser.newContext(), page = await context.newPage();
  await page.goto(link);
  await expect(page.getByRole("heading", { name: "Studies" })).toBeVisible();
  expect(page.url()).not.toContain("launch");
  const state = await context.storageState();
  await context.close();
  return { url, folder, state, log: () => text, restart: async () => { await down(); return up(); }, stop: down };
}

export const test = base.extend<{ studio: Page }, { server: Studio }>({
  server: [async ({ browser }, give, info) => {
    const folder = mkdtempSync(join(tmpdir(), "dreamlab-studio-"));
    const s = await launch(browser, 8800 + info.parallelIndex, folder);
    await give(s);
    await s.stop();
    rmSync(folder, { recursive: true, force: true });
  }, { scope: "worker", timeout: 60_000 }],
  studio: async ({ browser, server }, give) => {
    const context = await browser.newContext({ storageState: server.state, baseURL: server.url }), page = await context.newPage(), wrong: string[] = [];
    page.on("pageerror", (e) => wrong.push(String(e)));
    page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|net::ERR/.test(m.text())) wrong.push(m.text()); });
    // Nothing in the studio may ever leave this computer.
    page.on("request", (r) => { if (!r.url().startsWith(server.url) && !/^(data|blob):/.test(r.url())) wrong.push(`left the studio: ${r.url()}`); });
    await give(page);
    expect(wrong).toEqual([]);
    await context.close();
  },
});
export { expect };

export const open = async (p: Page, label: string) => {
  await p.goto("/#/");
  await p.getByRole("link", { name: new RegExp(`^Open[^:]*: ${label}$`) }).last().click();
  await expect(p.getByTestId("summary")).toBeVisible();
};
export const score = (p: Page) => p.getByTestId("score");
export const condition = (p: Page, id: string) => p.locator(".control-actions").getByLabel("Condition").selectOption(id);
export const workload = (p: Page, id: string) => p.locator(".control-actions").getByLabel("Workload").selectOption(id);
export const tab = (p: Page, name: string) => p.getByRole("navigation", { name: "Views" }).getByRole("button", { name }).click();
/** Reach a set the way a person would: through the list of measured sets. */
export const show = async (p: Page, ids: string[]) => {
  const list = p.locator("details.panel").filter({ hasText: /^Browse/ });
  if (!(await list.evaluate((d) => (d as HTMLDetailsElement).open))) await list.locator("summary").click();
  const row = list.locator("tbody tr").filter({ has: p.locator(".tags", { hasText: new RegExp(`^${ids.join("")}$`) }) });
  await row.getByRole("button", { name: `Show ${ids.join(" + ")}` }).click();
  await expect(p.getByTestId("summary")).toContainText(`Keeping ${ids.join(" + ")}`);
};
export const figures = async (p: Page, id: string) => { await expect(p.getByTestId(id)).toBeVisible(); return Object.fromEntries(await p.getByTestId(id).locator(":scope > div").evaluateAll((d) => d.map((x) => [x.querySelector("dt")!.textContent, x.querySelector("dd")!.textContent]))) as Record<string, string>; };
export function files(root: string): string[] {
  if (!existsSync(root)) return [];
  return readdirSync(root, { recursive: true, encoding: "utf8" }).map((f) => join(root, f)).filter((f) => statSync(f).isFile());
}
export const holds = (path: string, text: string) => readFileSync(path).includes(text);
