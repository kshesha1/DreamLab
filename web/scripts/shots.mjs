// The screenshot set in docs/studio/screens. Needs `npm run build:public` and a fresh dreamlab-studio link:
//   node scripts/shots.mjs 'http://127.0.0.1:8765/#launch=...'
import { chromium } from "@playwright/test";
import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const out = fileURLToPath(new URL("../../docs/studio/screens/", import.meta.url)), port = 4198, demo = `http://127.0.0.1:${port}/`, studio = process.argv[2];
mkdirSync(out, { recursive: true });
const server = spawn("npx", ["vite", "preview", "--outDir", "dist", "--port", String(port), "--strictPort", "--host", "127.0.0.1"], { stdio: "ignore", detached: true });
try {
  for (let i = 0; i < 50 && !(await fetch(demo).then((r) => r.ok, () => false)); i++) await new Promise((r) => setTimeout(r, 100));
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu"] });
  const signed = await browser.newContext(), door = await signed.newPage();
  await door.goto(studio); await door.getByRole("heading", { name: "Studies" }).waitFor();
  const storageState = await signed.storageState(), base = new URL(studio).origin;
  const view = async (name, theme, [width, height], go) => {
    const c = await browser.newContext({ storageState, viewport: { width, height }, colorScheme: theme === "night" ? "dark" : "light", reducedMotion: "reduce" }), p = await c.newPage();
    await go(p); await p.waitForTimeout(500);
    await p.screenshot({ path: `${out}${name}-${theme}.png` }); await c.close();
  };
  const ready = (p) => p.locator('.experiment[data-layer="3d"]').waitFor({ timeout: 20000 });
  const study = (label, then) => async (p) => { await p.goto(`${base}/#/`); await p.getByRole("link", { name: new RegExp(`^Open[^:]*: ${label}$`) }).last().click(); await p.getByTestId("summary").waitFor(); await then?.(p); };
  const tab = (name) => (p) => p.getByRole("navigation", { name: "Views" }).getByRole("button", { name }).click();
  const big = [1440, 900], phone = [390, 844], jobs = [];
  for (const theme of ["night", "day"]) jobs.push(
    ["demo", theme, big, async (p) => { await p.goto(demo); await ready(p); }],
    ["demo-forgotten", theme, big, async (p) => { await p.goto(demo); await ready(p); await p.getByTestId("chip-time").click(); }],
    ["demo-math", theme, big, async (p) => { await p.goto(demo); await ready(p); await p.getByTestId("chip-time").click(); await p.locator("#city-pickup").click(); await p.getByRole("button", { name: "Inspect the math" }).click(); }],
    ["demo-phone", theme, phone, async (p) => { await p.goto(demo); await ready(p); await p.getByTestId("chip-time").click(); }],
    ["study", theme, big, study("atlas", ready)], ["matrix", theme, big, study("ledger")], ["together", theme, big, study("ledger", tab("Facts together"))],
    ["early", theme, big, study("ledger", tab("Deciding early"))], ["new", theme, big, (p) => p.goto(`${base}/#/new`)]);
  for (const j of jobs) await view(...j);
  await browser.close();
  console.log(`${jobs.length} screenshots`);
} finally { process.kill(-server.pid); }
