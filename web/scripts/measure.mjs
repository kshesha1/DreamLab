// Speed checks against section 12 of the spec. Needs `npm run build:public`. Takes under a minute.
// Pass a fresh dreamlab-studio link to also time the workbench: node scripts/measure.mjs 'http://127.0.0.1:8765/#launch=...'
import { chromium } from "@playwright/test";
import { spawn } from "node:child_process";
import { cpus } from "node:os";

const port = 4199, url = `http://127.0.0.1:${port}/`;
const server = spawn("npx", ["vite", "preview", "--outDir", "dist", "--port", String(port), "--strictPort", "--host", "127.0.0.1"], { stdio: "ignore", detached: true });
const p95 = (v) => [...v].sort((a, b) => a - b)[Math.ceil(v.length * 0.95) - 1];
const out = { machine: cpus()[0].model };
try {
  for (let i = 0; i < 50 && !(await fetch(url).then((r) => r.ok, () => false)); i++) await new Promise((r) => setTimeout(r, 100));
  const browser = await chromium.launch({ args: ["--use-angle=metal", "--enable-gpu"] });
  out.browser = browser.version();
  const toggles = async (page) => {
    await page.getByTestId("chip-time").waitFor();
    return page.evaluate(async () => {
      const chip = document.querySelector("[data-testid=chip-time]"), score = document.querySelector("[data-testid=score]"), took = [];
      for (let i = 0; i < 50; i++) {
        const before = score.textContent, start = performance.now();
        const changed = new Promise((ok) => { const w = new MutationObserver(() => { if (score.textContent !== before) { w.disconnect(); ok(); } }); w.observe(score, { subtree: true, childList: true, characterData: true }); });
        chip.click(); await changed; await new Promise((ok) => requestAnimationFrame(() => ok()));
        took.push(performance.now() - start); await new Promise((ok) => setTimeout(ok, 60));
      }
      return took;
    });
  };
  const frames = (page) => page.evaluate(async () => {
    const at = []; let last = performance.now();
    await new Promise((ok) => { const step = (t) => { at.push(t - last); last = t; if (at.length < 150) requestAnimationFrame(step); else ok(); }; requestAnimationFrame(step); });
    const g = at.slice(5).sort((a, b) => a - b); return { median: 1000 / g[g.length >> 1], worst5: 1000 / g[Math.floor(g.length * 0.95)] };
  });
  const spin = async (page) => {
    const box = await page.locator("[data-status]").first().boundingBox(), y = box.y + box.height * 0.6, x = box.x + box.width / 2;
    await page.mouse.move(x, y); await page.mouse.down();
    let going = true; const drag = (async () => { for (let i = 0; going; i++) await page.mouse.move(x + 60 * Math.sin(i / 8), y); })();
    const f = await frames(page); going = false; await drag; await page.mouse.up(); return f;
  };
  for (const [name, options, slow] of [["desktop", { viewport: { width: 1440, height: 900 } }, null], ["phone", { viewport: { width: 390, height: 844 }, deviceScaleFactor: 3, isMobile: true, hasTouch: true }, { cpu: 4, down: 9e6 / 8, up: 1.5e6 / 8, latency: 60 }]]) {
    const context = await browser.newContext(options), page = await context.newPage();
    if (slow) { const c = await context.newCDPSession(page); await c.send("Emulation.setCPUThrottlingRate", { rate: slow.cpu }); await c.send("Network.enable"); await c.send("Network.emulateNetworkConditions", { offline: false, downloadThroughput: slow.down, uploadThroughput: slow.up, latency: slow.latency }); }
    const start = Date.now();
    await page.goto(url, { waitUntil: "commit" });
    await page.waitForFunction(() => document.querySelectorAll("[data-status]").length === 3 && document.querySelector("[data-testid=score]")?.textContent === "3 / 3");
    const usable = Date.now() - start;
    const paint = await page.evaluate(() => performance.getEntriesByName("first-contentful-paint")[0]?.startTime);
    await page.locator('.experiment[data-layer="3d"]').waitFor({ timeout: 20000 });
    const ready = Date.now() - start, took = await toggles(page);
    out[name] = { usable_ms: usable, first_paint_ms: Math.round(paint), three_d_ready_ms: ready, toggle_p95_ms: +p95(took).toFixed(1), toggle_max_ms: +Math.max(...took).toFixed(1), rotate_fps: await spin(page) };
    out.gpu ??= await page.evaluate(() => { const g = document.createElement("canvas").getContext("webgl2"), e = g?.getExtension("WEBGL_debug_renderer_info"); return e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : "none"; });
    await context.close();
  }
  if (process.argv[2]) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    await page.goto(process.argv[2]);
    await page.getByRole("link", { name: /^Open[^:]*: ledger$/ }).last().click();
    await page.getByTestId("summary").waitFor();
    const pick = page.locator(".control-actions select").first(), arms = await pick.locator("option").evaluateAll((o) => o.map((x) => x.value)), took = [];
    const laws = page.locator(".control-actions select").nth(1), names = await laws.locator("option").evaluateAll((o) => o.map((x) => x.value));
    for (const law of names) { await laws.selectOption(law); await page.waitForTimeout(150); const shown = await pick.inputValue(); for (const arm of arms.filter((x) => x !== shown)) { const answer = page.waitForResponse((r) => r.url().endsWith("/snapshot")), t = performance.now(); await pick.selectOption(arm); await answer; await page.evaluate(() => new Promise((ok) => requestAnimationFrame(() => ok()))); took.push(performance.now() - t); await page.waitForTimeout(60); } }
    out.studio = { study: "ledger, 2232 cells", new_selections: took.length, p95_ms: +p95(took).toFixed(1), max_ms: +Math.max(...took).toFixed(1) };
  }
  await browser.close();
} finally { process.kill(-server.pid); }
console.log(JSON.stringify(out, null, 1));
