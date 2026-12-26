import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const chip = (p: Page, id: string) => p.getByTestId(`chip-${id}`);
const city = (p: Page, id: string) => p.locator(`#city-${id}`);
const score = (p: Page) => p.getByTestId("score");
const layer = (p: Page, name: string) => expect(p.locator(".experiment")).toHaveAttribute("data-layer", name, { timeout: 15_000 });
const outcome = (p: Page) => p.evaluate(() => ({
  score: document.querySelector("[data-testid=score]")!.textContent, result: document.querySelector("[data-testid=result]")!.textContent,
  cities: [...document.querySelectorAll<HTMLElement>("[data-status]")].map((c) => c.dataset.status), chips: [...document.querySelectorAll("[data-chip]")].map((c) => c.getAttribute("aria-pressed")),
  links: [...document.querySelectorAll<SVGElement>("[data-link]")].map((l) => l.dataset.state),
}));

/** K02 through one input method. Every path must end in the same place. */
async function walk(p: Page, press: (target: ReturnType<Page["locator"]>) => Promise<void>) {
  const seen = [];
  await expect(score(p)).toHaveText("3 / 3");
  await press(chip(p, "time")); seen.push(await outcome(p));
  await press(city(p, "pickup")); await expect(p.getByTestId("inspector")).toContainText("Where and when should my friend meet me?");
  await press(p.getByRole("switch")); seen.push(await outcome(p));
  await press(p.getByRole("button", { name: "Inspect the math" })); await expect(p.getByTestId("interaction")).toHaveText("\u22121");
  await press(p.getByRole("button", { name: "Back to evidence" }));
  await press(p.getByRole("button", { name: "All futures" })); seen.push(await outcome(p));
  await press(chip(p, "station")); await press(chip(p, "hotel")); seen.push(await outcome(p));
  return seen;
}
const EXPECTED = [["1 / 3", ["missing", "missing", "covered"]], ["3 / 3", ["recovered", "recovered", "covered"]], ["3 / 3", ["recovered", "recovered", "covered"]], ["0 / 3", ["missing", "missing", "missing"]]] as const;
const check = (seen: Awaited<ReturnType<typeof walk>>) => {
  EXPECTED.forEach(([s, c], i) => { expect(seen[i]!.score).toBe(s); expect(seen[i]!.cities).toEqual(c); });
  expect(seen[0]!.result).toContain("+2 futures"); expect(seen[1]!.result).toContain("0 futures");
  expect(seen[0]!.links.filter((x) => x === "missing")).toHaveLength(2); expect(seen[2]!.links.filter((x) => x === "recoverable")).toHaveLength(2);
};

test.describe("same outcome by every path (K02, K05)", () => {
  test("pointer with 3D", async ({ page }) => { await page.goto("./"); await layer(page, "3d"); check(await walk(page, (t) => t.click())); });
  test("keyboard", async ({ page }) => {
    await page.goto("./#/kyoto?art=svg");
    let n = 0;
    check(await walk(page, async (t) => { await t.focus(); await page.keyboard.press(n++ % 2 ? "Enter" : "Space"); }));
  });
  test("touch", async ({ browser, baseURL }) => {
    const c = await browser.newContext({ baseURL: baseURL!, viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const page = await c.newPage(); await page.goto("./"); check(await walk(page, (t) => t.tap())); await c.close();
  });
  test("no WebGL", async ({ page }) => {
    await page.addInitScript(() => { const get = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, k: string, ...a: unknown[]) { return k.startsWith("webgl") ? null : (get as (...x: unknown[]) => unknown).call(this, k, ...a); } as typeof get; });
    await page.goto("./#/kyoto?art=3d"); await expect(page.locator(".art img").first()).toBeVisible(); check(await walk(page, (t) => t.click())); await layer(page, "svg");
  });
  test("reduced motion", async ({ page }) => { await page.emulateMedia({ reducedMotion: "reduce" }); await page.goto("./"); check(await walk(page, (t) => t.click())); });
});

test("nothing leaves the page's own folder (K05)", async ({ page }) => {
  const urls: string[] = []; page.on("request", (r) => urls.push(r.url())); const errors: string[] = []; page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("./"); await layer(page, "3d"); await walk(page, (t) => t.click());
  expect(urls.length).toBeGreaterThan(5);
  expect(urls.filter((u) => !u.startsWith("http://127.0.0.1:4173/dreamlab/") && !/^(data|blob):/.test(u))).toEqual([]);
  expect(urls.filter((u) => u.includes("/api/"))).toEqual([]); expect(errors).toEqual([]);
  expect(await page.context().cookies()).toEqual([]);
});

test("the current choice survives a refresh through an enumerated link", async ({ page }) => {
  await page.goto("./#/kyoto?art=svg"); await chip(page, "time").click(); await page.getByRole("switch").click(); await city(page, "pickup").click();
  const before = await outcome(page); await page.reload(); await expect(page.getByTestId("inspector")).toBeVisible(); expect(await outcome(page)).toEqual(before);
  await page.goto("./#/kyoto?art=svg&keep=station,<b>x</b>&future=nowhere&theme=neon"); await page.reload(); await expect(score(page)).toHaveText("3 / 3"); await expect(page.getByTestId("inspector")).toHaveCount(0);
});

test("a broken bundle is reported, never replaced", async ({ page }) => {
  let bad = true;
  await page.route(/kyoto\.scene.*json/, async (r) => { const x = await r.fetch(); const j = await x.json(); if (bad) j.states[0].covered = 9; await r.fulfill({ json: j }); });
  await page.goto("./"); await expect(page.getByRole("alert")).toContainText("The demo results could not be verified. Reload the demo."); await expect(score(page)).toHaveCount(0);
  bad = false; await page.getByRole("button", { name: "Reload the demo" }).click(); await expect(score(page)).toHaveText("3 / 3");
});

test.describe("rotation", () => {
  for (const art of ["3d", "svg"]) test(`drag turns one district and never opens it (${art}, K04)`, async ({ page }) => {
    await page.goto(`./#/kyoto?art=${art}`); await layer(page, art);
    const box = (await city(page, "pickup").boundingBox())!, x = box.x + box.width / 2, y = box.y + box.height / 2;
    await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x - 40, y, { steps: 6 }); await page.mouse.up();
    await expect(city(page, "pickup")).toHaveAttribute("data-yaw", "34"); await expect(city(page, "checkin")).toHaveAttribute("data-yaw", "25");
    await expect(page.getByTestId("inspector")).toHaveCount(0);
    await page.mouse.down(); await page.mouse.move(x - 900, y, { steps: 6 }); await page.mouse.up(); await expect(city(page, "pickup")).toHaveAttribute("data-yaw", "50");
    await city(page, "pickup").focus(); await page.keyboard.press("ArrowRight"); await expect(city(page, "pickup")).toHaveAttribute("data-yaw", "45");
    await page.keyboard.press("Home"); await expect(city(page, "pickup")).toHaveAttribute("data-yaw", "25");
    await page.mouse.move(x, y); await page.mouse.click(x, y); await expect(page.getByTestId("inspector")).toBeVisible();
  });
  test("a lost 3D context falls back and keeps the selection", async ({ page }) => {
    await page.goto("./"); await layer(page, "3d"); await chip(page, "time").click(); const before = await outcome(page);
    await page.evaluate(() => { const c = document.querySelector<HTMLCanvasElement>("canvas.scene")!; c.getContext("webgl2")!.getExtension("WEBGL_lose_context")!.loseContext(); });
    await layer(page, "svg"); expect(await outcome(page)).toEqual(before); await expect(page.locator(".art img").first()).toBeVisible();
  });
});

test("playback stops for a real click, and reduced motion steps by hand", async ({ page }) => {
  await page.clock.install(); await page.goto("./#/kyoto?art=svg"); await page.getByRole("button", { name: "Play demo" }).click();
  await page.clock.runFor(1500); await expect(score(page)).toHaveText("1 / 3"); await chip(page, "hotel").click(); await page.clock.runFor(30_000);
  await expect(page.getByTestId("inspector")).toHaveCount(0); await expect(score(page)).toHaveText("0 / 3");
  await page.emulateMedia({ reducedMotion: "reduce" }); await page.getByRole("button", { name: "Reset" }).click(); await page.getByRole("button", { name: "Play demo" }).click();
  for (const want of ["1 / 3", "1 / 3", "1 / 3", "3 / 3", "3 / 3"]) { await page.getByRole("button", { name: "Next step" }).click(); await expect(score(page)).toHaveText(want); }
});

const SIZES = [[1440, 900], [1280, 720], [768, 1024], [390, 844], [320, 640]] as const;
const STATES: Record<string, string> = { on: "", absent: "keep=station,hotel&item=time", focused: "keep=station,hotel&item=time&future=pickup", math: "keep=station,hotel&item=time&future=pickup&view=math", recovered: "keep=station,hotel&item=time&lookup=1" };
for (const theme of ["night", "day"]) for (const [w, h] of SIZES) test(`layout and contrast, ${theme} ${w}x${h}`, async ({ page }, info) => {
  await page.setViewportSize({ width: w, height: h }); await page.emulateMedia({ reducedMotion: "reduce" });
  for (const [name, q] of Object.entries(STATES)) {
    await page.goto("about:blank"); await page.goto(`./#/kyoto?theme=${theme}&art=svg&${q}`); await expect(score(page)).toBeVisible();
    await page.waitForFunction(() => [...document.images].every((i) => i.complete && i.naturalWidth > 0)); await page.waitForTimeout(550);
    const faults = await page.evaluate(() => {
      const out: string[] = [], vw = document.documentElement.clientWidth;
      if (document.documentElement.scrollWidth > vw) out.push(`page scrolls sideways by ${document.documentElement.scrollWidth - vw}`);
      const shown = (e: Element) => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== "hidden" && !e.closest("[inert],.sr-only,.skip"); };
      for (const e of document.querySelectorAll("button,summary")) if (shown(e)) { const r = e.getBoundingClientRect(); if (r.height < 43.5 || r.width < 43.5) out.push(`small target ${e.textContent} ${r.width}x${r.height}`); }
      for (const e of document.querySelectorAll(".chip-value,.chip-label,.district-name,.status,.score-status,.effect,h2,button")) if (shown(e)) {
        const r = e.getBoundingClientRect(); if (r.left < -1 || r.right > vw + 1) out.push(`off screen: ${e.textContent}`);
        if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).display !== "inline" && !e.matches(".district-hit")) out.push(`clipped: ${e.textContent}`);
      }
      const labels = [...document.querySelectorAll(".district-label")].filter(shown).map((e) => e.getBoundingClientRect());
      labels.forEach((a, i) => { const b = labels[i + 1]; if (b && a.right > b.left + 1 && a.bottom > b.top && a.top < b.bottom) out.push("labels overlap"); });
      return out;
    });
    expect(faults, `${name} ${theme} ${w}x${h}`).toEqual([]);
    const axe = await new AxeBuilder({ page: page as never }).analyze(); expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target).join(" ")}`), name).toEqual([]);
    const shot = await page.screenshot({ path: process.env.CAPTURE ? `${process.env.CAPTURE}/kyoto-${name}-${theme}-${w}x${h}.png` : info.outputPath(`${name}.png`) });
    if (name === "absent") { await page.waitForTimeout(200); expect(Buffer.compare(shot, await page.screenshot()), "captures are repeatable").toBe(0); }
  }
});

test("overview fits the first desktop screen", async ({ page }) => {
  for (const [width, height] of [[1440, 900], [1280, 720], [1024, 768]] as const) {
    await page.setViewportSize({ width, height }); await page.goto("./#/kyoto?art=svg"); const r = (await page.getByTestId("result").boundingBox())!; expect(r.y + r.height).toBeLessThanOrEqual(height);
  }
});
