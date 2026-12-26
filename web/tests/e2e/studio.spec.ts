import AxeBuilder from "@axe-core/playwright";
import { condition, expect, figures, open, score, show, tab, test, workload } from "./studio.fixture";

const M = "\u2212";
const calm = (p: import("@playwright/test").Page) => new AxeBuilder({ page: p as never }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();

test.describe("Atlas", () => {
  test("best scores, ties and a diagnostic effect (A, A02)", async ({ studio: p }) => {
    await open(p, "atlas");
    for (const [arm, value] of [["cov0", "33.3%"], ["cov50", "66.7%"], ["cov1", "100.0%"], ["rules0", "33.3%"], ["rules_search", "66.7%"]] as const) {
      await condition(p, arm);
      await expect(score(p)).toHaveText(value);
      await expect(p.getByTestId("summary")).toContainText("tied with 2 more");
    }
    await condition(p, "cov0");
    await p.getByRole("button", { name: "Matrix", exact: true }).click();
    await p.getByTestId("matrix").getByRole("button", { name: "m02", exact: true }).click();
    expect(await figures(p, "impact")).toEqual({ "With m02": "33.3%", "Without m02 (not an allowed choice)": "0.0%", Change: "+33.3 pts" });
    await p.getByRole("button", { name: "+33.3 pts, show the calculation" }).first().click();
    const steps = p.getByRole("dialog", { name: "How this was calculated" });
    await expect(steps.locator("tbody tr")).toHaveCount(2);
    await expect(steps).toContainText(`${M}1`);
    await p.keyboard.press("Escape");
    await expect(steps).toHaveCount(0);
  });

  test("an exact budget is swapped, never silently broken", async ({ studio: p }) => {
    await open(p, "atlas");
    await p.getByTestId("chip-m01").click();
    await expect(p.getByTestId("summary")).toContainText("Keeping m01 + m02");
    const swap = p.getByRole("region", { name: "Choose a set without m01" });
    await expect(swap).toContainText("keeps exactly 2 memories");
    await swap.getByRole("button", { name: /m02\s*m03/ }).click();
    await expect(p.getByTestId("summary")).toContainText("Keeping m02 + m03");
    await expect(p.locator("#city-q03")).toContainText("Covered");
    await p.getByLabel("Include sets that are not allowed choices").check();
    await p.getByTestId("chip-m02").click();
    await expect(p.getByTestId("summary")).toContainText("Keeping m03. Not an allowed choice.");
    await p.getByLabel("Include sets that are not allowed choices").uncheck();
    await expect(p.getByTestId("summary")).toContainText("Keeping m02 + m03");
  });

  test("private text appears only on request and leaves with the page", async ({ studio: p }) => {
    await open(p, "atlas");
    await expect(p.locator("body")).not.toContainText("eu-west-1");
    await p.getByRole("button", { name: "Show text" }).click();
    await expect(p.getByTestId("chip-m01")).toContainText("The Atlas region is eu-west-1.");
    await p.locator("#city-q01").click();
    await expect(p.getByRole("heading", { name: "For Atlas, return region and queue." })).toBeFocused();
    await p.keyboard.press("Escape");
    await expect(p.locator("#city-q01")).toBeFocused();
    expect(p.url()).toMatch(/#\/study\/an_\w+$/);
    expect(await p.evaluate(() => [...Object.values(localStorage), ...Object.values(sessionStorage)].join())).not.toContain("Atlas");
    await p.reload();
    await expect(p.getByTestId("summary")).toBeVisible();
    await expect(p.locator("body")).not.toContainText("eu-west-1");
  });
});

test.describe("Ledger", () => {
  test("decision benchmarks and every tied winner (L01, L03)", async ({ studio: p }) => {
    await open(p, "ledger");
    await expect(score(p)).toHaveText("45.0%");
    await tab(p, "Deciding early");
    expect(await figures(p, "frontier")).toMatchObject({ "Supplied choice": "45.0%", "Best fixed choice": "60.0%", "Choose after the request": "100.0%", "Better fixed choice": "+15.0 pts", "Cost of deciding early": "+40.0 pts" });
    const winners = { none: "A + B + D.", half: "A + B + D.", nine: "A + B + D, A + D + G, A + D + H (3 tied).", one: "A + D + G, A + D + H, A + E + G, A + E + H (4 tied)." };
    for (const [arm, text] of Object.entries(winners)) { await condition(p, arm); await expect(p.getByRole("region", { name: "How costly is deciding early?" })).toContainText(`Exact best choice: ${text}`); }
    await expect(p.locator(".tie")).not.toHaveCount(0);
    await p.getByText("Values", { exact: true }).click();
    await expect(p.getByRole("row", { name: /Exactly 9\/10/ })).toContainText("A + B + D, A + D + G, A + D + H");
  });

  test("offsetting requests stay visible (L02)", async ({ studio: p }) => {
    await open(p, "ledger");
    await condition(p, "nine");
    await show(p, ["A", "D", "G"]);
    await tab(p, "Workloads");
    await p.getByLabel("Compare with").selectOption({ label: "A + B + D" });
    const rows = p.getByTestId("ledger").locator("tbody tr");
    await expect(rows).toHaveCount(6);
    await expect(rows.filter({ hasText: "P1" }).locator("td").last()).toHaveText(`${M}3.0 pts`);
    await expect(rows.filter({ hasText: "T2" }).locator("td").last()).toHaveText("+3.0 pts");
    for (const id of ["P2", "R1", "R2", "T1"]) await expect(rows.filter({ hasText: id }).locator("td").last()).toHaveText("0 pts");
    await expect(p.getByTestId("contrast-total")).toHaveText("0 pts");
  });

  test("the matrix scores six requests while cities draw three", async ({ studio: p }) => {
    await open(p, "ledger");
    await expect(p.getByTestId("matrix").locator("thead th")).toHaveCount(8);
    await expect(p.getByTestId("matrix").locator("tbody tr")).toHaveCount(8);
    await workload(p, "publish_heavy");
    await expect(score(p)).toHaveText("80.0%");
    await p.getByRole("button", { name: "Cities", exact: true }).click();
    await expect(p.getByText("3 of 6 requests drawn. The score uses all 6.")).toBeVisible();
    await expect(score(p)).toHaveText("80.0%");
  });

  test("tables page, filter and sort on the server", async ({ studio: p }) => {
    await open(p, "ledger");
    await tab(p, "All measurements");
    await expect(p.getByText("1 to 50 of 1,116")).toBeVisible();
    await p.getByRole("button", { name: "Next" }).click();
    await expect(p.getByText("51 to 100 of 1,116")).toBeVisible();
    await p.getByRole("region", { name: "All measurements" }).getByLabel("Table").selectOption({ label: "Scores by request" });
    await expect(p.getByText("1 to 50 of 2,232")).toBeVisible();
    await p.getByRole("region", { name: "All measurements" }).getByLabel("Condition").selectOption("one");
    await expect(p.getByText("1 to 50 of 558")).toBeVisible();
    await p.getByTestId("table").getByRole("button", { name: "Score", exact: true }).click();
    await expect(p.getByTestId("table").locator("tbody tr").first()).toContainText("100.0%");
  });
});

test.describe("Search can hurt", () => {
  test("a search beside kept memories loses 15 points (R01, R02)", async ({ studio: p }) => {
    await open(p, "ledger-reworded");
    await condition(p, "fusion");
    await show(p, ["A", "B", "D"]);
    await expect(score(p)).toHaveText("85.0%");
    await p.getByTestId("matrix").getByRole("button", { name: /^P2/ }).click();
    const lists = async (scope: ReturnType<typeof p.locator>) => Object.fromEntries(await scope.locator(".evidence dl > div").evaluateAll((d) => d.map((x) => [x.querySelector("dt")!.textContent, [...x.querySelectorAll(".tag")].map((t) => t.textContent).join("")])));
    await expect(p.getByTestId("example-trace")).toBeVisible();
    expect(await lists(p.getByTestId("example-trace"))).toMatchObject({ "Started with": "ABD", Fetched: "AFC", Added: "F", Dropped: "D", "Ended with": "ABF" });
    await condition(p, "search_only");
    await expect(score(p)).toHaveText("100.0%");
  });

  test("search only shares one result for every set (R03)", async ({ studio: p }) => {
    await open(p, "ledger-reworded");
    await condition(p, "search_only");
    await expect(p.getByText("Search ignores the selected memories in this condition.")).toBeVisible();
    await expect(score(p)).toHaveText("100.0%");
    await show(p, ["A", "D", "E"]);
    await expect(score(p)).toHaveText("100.0%");
    await expect(p.getByText("Search ignores the selected memories in this condition.")).toBeVisible();
  });
});

test("a run with gaps never shows a number for a gap", async ({ studio: p }) => {
  await open(p, "atlas_gaps");
  await expect(p.getByText("Some planned results are missing.")).toBeVisible();
  await expect(score(p)).toHaveText("0.0%");
  await show(p, ["m01", "m03"]);
  await expect(score(p)).toHaveText("Incomplete");
  await expect(p.getByTestId("summary")).not.toContainText("Exact best choice");
  await tab(p, "Facts together");
  await expect(p.getByRole("region", { name: "Which facts work together?" })).toBeVisible();
  await expect(p.locator("body")).not.toContainText("PRIVATE-CANARY");
});

test("a slow old answer never replaces a newer choice", async ({ studio: p }) => {
  await open(p, "atlas");
  let held = 0;
  await p.route("**/snapshot", async (route) => { if (route.request().postDataJSON().arm === "cov50") { held++; await new Promise((r) => setTimeout(r, 1200)); } await route.continue().catch(() => undefined); });
  await condition(p, "cov50");
  await condition(p, "cov1");
  await expect(score(p)).toHaveText("100.0%");
  await p.waitForTimeout(1500);
  expect(held).toBe(1);
  await expect(score(p)).toHaveText("100.0%");
});

test("comparison and combination (A, A04)", async ({ studio: p }) => {
  await p.goto("/#/aggregate");
  await p.getByLabel(/^atlas ·/).last().check();
  const change = p.getByRole("region", { name: "The change" });
  await change.getByRole("combobox", { name: "With" }).selectOption("rules_search");
  await change.getByRole("combobox", { name: "Against" }).selectOption("rules0");
  await p.getByRole("button", { name: "Combine" }).click();
  expect(await figures(p, "aggregate")).toEqual({ "Average change": "+33.3 pts", "Independent groups": "1", "Spread between groups": "Unavailable", "Standard error": "Unavailable" });
  await p.getByLabel(/^atlas_two ·/).check();
  await p.getByRole("button", { name: "Combine" }).click();
  await expect(p.getByRole("alert")).toBeVisible(); // A copy of the same history is refused.
  await p.getByLabel(/^atlas_two ·/).uncheck();
  await p.getByLabel(/^cedar ·/).check();
  await p.getByRole("button", { name: "Combine" }).click();
  await expect(p.getByTestId("aggregate")).toContainText("Independent groups2");
  await p.goto("/#/compare");
  const label = async (at: string, name: RegExp) => { const s = p.getByRole("combobox", { name: at, exact: true }); await s.selectOption(await s.locator("option").filter({ hasText: name }).last().getAttribute("value")); };
  await label("First", /^atlas ·/); await label("Second", /^ledger ·/);
  await p.getByLabel("Check that they measured exactly the same thing").check();
  await p.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(p.getByTestId("parity")).toContainText("They did not measure the same thing.");
  await label("Second", /^atlas_two ·/);
  await p.getByRole("button", { name: "Compare", exact: true }).click();
  await expect(p.getByTestId("parity")).toHaveText("They measured the same thing.");
});

test("every screen passes the accessibility checks in both themes", async ({ studio: p }) => {
  test.setTimeout(120_000);
  for (const theme of ["dark", "light"] as const) {
    await p.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
    for (const label of ["atlas", "ledger"]) {
      await open(p, label);
      for (const name of ["Choice", "Facts together", "Workloads", "Lookup", "Deciding early", "All measurements"]) {
        await tab(p, name);
        await expect(p.locator(".waiting")).toHaveCount(0);
        expect((await calm(p)).violations.map((v) => `${theme} ${label} ${name}: ${v.id} ${v.nodes[0]?.html}`)).toEqual([]);
      }
    }
    for (const at of ["", "new", "compare", "aggregate"]) { await p.goto(`/#/${at}`); await expect(p.locator(".waiting")).toHaveCount(0); expect((await calm(p)).violations.map((v) => `${theme} ${at}: ${v.id} ${v.nodes[0]?.html}`)).toEqual([]); }
  }
});

test("no screen scrolls sideways at any supported size", async ({ studio: p }) => {
  test.setTimeout(120_000);
  for (const [width, height] of [[1440, 900], [1280, 720], [768, 1024], [390, 844], [320, 640]] as const) {
    await p.setViewportSize({ width, height });
    for (const label of ["atlas", "ledger"]) { await open(p, label); for (const name of ["Choice", "Facts together", "Workloads", "Lookup", "Deciding early", "All measurements"]) { await tab(p, name); await expect(p.locator(".waiting")).toHaveCount(0); expect(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${label} ${name} at ${width}`).toBeLessThanOrEqual(0); } }
    for (const at of ["", "new", "compare", "aggregate"]) { await p.goto(`/#/${at}`); await expect(p.locator(".waiting")).toHaveCount(0); expect(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${at} at ${width}`).toBeLessThanOrEqual(0); }
  }
});

test("a study works with the keyboard alone", async ({ studio: p }) => {
  await open(p, "atlas");
  await p.getByTestId("chip-m01").focus(); await p.keyboard.press("Enter");
  const swap = p.getByRole("region", { name: "Choose a set without m01" }).getByRole("button", { name: /m02\s*m03/ });
  await swap.focus(); await p.keyboard.press("Space");
  await expect(p.getByTestId("summary")).toContainText("Keeping m02 + m03");
  await p.getByRole("button", { name: "Matrix", exact: true }).focus(); await p.keyboard.press("Enter");
  await p.locator("#task-q03").focus(); await p.keyboard.press("Enter");
  await expect(p.getByTestId("inspector").getByRole("heading")).toBeFocused();
  await p.keyboard.press("Escape");
  await expect(p.locator("#task-q03")).toBeFocused();
});
