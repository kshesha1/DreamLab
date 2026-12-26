import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import raw from "../../src/fixtures/kyoto.scene.json";
import { usePreferences } from "../../src/app/prefs";
import { Kyoto } from "../../src/experiment/Kyoto";
import { KyotoIndex, parseKyoto } from "../../src/model/kyoto";

const index = new KyotoIndex(parseKyoto(raw));
function App() { return <Kyoto index={index} prefs={usePreferences()} art="svg" title="Kyoto arrival" />; }
const score = () => screen.getByTestId("score").textContent;
const chip = (name: RegExp) => screen.getByRole("button", { name });
const result = () => screen.getByTestId("result").textContent;
const city = (id: string) => screen.getByTestId(`city-${id}`);
const press = (el: HTMLElement) => fireEvent.click(el);

describe("Kyoto experience", () => {
  it("shows forgetting, inspection and recovery together (K02)", () => {
    render(<App />);
    expect(score()).toBe("3 / 3");
    press(chip(/8:20 PM/));
    expect(score()).toBe("1 / 3");
    expect(result()).toMatch(/With 3\/3.*Without 1\/3.*\+2 futures/);
    expect(["pickup", "checkin", "route"].map((t) => city(t).dataset.status)).toEqual(["missing", "missing", "covered"]);
    press(screen.getByRole("button", { name: /^Train pickup/ }));
    const panel = screen.getByTestId("inspector");
    expect(within(panel).getByRole("heading").textContent).toBe("Where and when should my friend meet me?");
    press(screen.getByRole("switch"));
    expect(score()).toBe("3 / 3");
    expect(result()).toMatch(/With 3\/3.*Without 3\/3.*0 futures/);
    press(within(panel).getByRole("button", { name: "All futures" }));
    expect(["pickup", "checkin", "route"].map((t) => city(t).dataset.status)).toEqual(["recovered", "recovered", "covered"]);
    expect(chip(/8:20 PM/).getAttribute("aria-pressed")).toBe("false");
    press(chip(/Kyoto Station/)); press(chip(/Hotel Sora/));
    expect(score()).toBe("0 / 3");
  });
  it("keeps full-pair values fixed while the highlighted row follows the chips (K03)", () => {
    render(<App />);
    press(screen.getByRole("button", { name: /^Train pickup/ })); press(screen.getByRole("button", { name: "Inspect the math" }));
    const math = screen.getByTestId("math"), row = () => math.querySelector("[aria-current]")!.textContent;
    expect(row()).toMatch(/^Both/);
    press(chip(/8:20 PM/)); expect(row()).toMatch(/^Station only/); expect(screen.getByTestId("interaction").textContent).toBe("+1");
    press(chip(/Kyoto Station/)); expect(row()).toMatch(/^Neither/); expect(screen.getByTestId("interaction").textContent).toBe("+1");
    press(screen.getByRole("switch")); expect(screen.getByTestId("interaction").textContent).toBe("\u22121");
    expect(math.textContent).toMatch(/Station1\/2.*Arrival time1\/2/);
  });
  it("does not switch away from an item the open request does not use", () => {
    render(<App />);
    press(chip(/8:20 PM/)); press(screen.getByRole("button", { name: /^Directions/ }));
    expect(screen.getByTestId("inspector").textContent).toMatch(/This request uses the station and hotel/);
  });
  it("says one lookup cannot recover two facts", () => {
    render(<App />);
    press(chip(/8:20 PM/)); press(chip(/Kyoto Station/)); press(screen.getByRole("switch")); press(screen.getByRole("button", { name: /^Train pickup/ }));
    expect(screen.getByTestId("inspector").textContent).toContain("One lookup cannot recover both.");
  });
  it("Escape leaves math, then the city, and returns focus", async () => {
    render(<App />);
    press(screen.getByRole("button", { name: /^Late check-in/ })); press(screen.getByRole("button", { name: "Inspect the math" }));
    fireEvent.keyDown(window, { key: "Escape" }); expect(screen.queryByTestId("math")).toBeNull(); expect(screen.getByTestId("inspector")).toBeTruthy();
    fireEvent.keyDown(window, { key: "Escape" }); expect(screen.queryByTestId("inspector")).toBeNull();
    await act(() => new Promise((r) => requestAnimationFrame(() => r(null))));
    expect(document.activeElement?.id).toBe("city-checkin");
  });

  describe("playback (K04)", () => {
    beforeEach(() => { vi.useFakeTimers(); return () => vi.useRealTimers(); });
    const wait = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });
    it("follows the script and leaves the last selection", () => {
      render(<App />); press(screen.getByRole("button", { name: "Play demo" }));
      expect(score()).toBe("3 / 3"); wait(1400); expect(score()).toBe("1 / 3");
      wait(3600); expect(screen.getByTestId("inspector")).toBeTruthy();
      wait(4800); expect(score()).toBe("3 / 3"); wait(4500); expect(screen.queryByTestId("inspector")).toBeNull();
      wait(3300); expect(screen.getByRole("button", { name: "Replay" })).toBeTruthy(); expect(chip(/8:20 PM/).getAttribute("aria-pressed")).toBe("false");
    });
    it.each([0, 1400, 3200, 5000, 9800, 14300, 17500])("a change at %i ms is never overwritten", (at) => {
      render(<App />); press(screen.getByRole("button", { name: "Play demo" })); wait(at);
      press(chip(/Hotel Sora/));
      const frozen = () => JSON.stringify([score(), result(), [...document.querySelectorAll("[aria-pressed]")].map((b) => b.getAttribute("aria-pressed")), screen.getByRole("switch").getAttribute("aria-checked"), Boolean(screen.queryByTestId("inspector"))]);
      const then = frozen(); wait(30_000); expect(frozen()).toBe(then);
    });
    it("Stop and Escape both cancel", () => {
      render(<App />);
      for (const stop of [() => press(screen.getByRole("button", { name: "Stop" })), () => fireEvent.keyDown(window, { key: "Escape" })]) {
        press(screen.getByRole("button", { name: /Play demo|Replay/ })); wait(1500); stop(); wait(30_000);
        expect(score()).toBe("1 / 3"); expect(screen.getByTestId("experiment-idle")).toBeTruthy();
      }
    });
    it("pauses while the page is hidden", () => {
      render(<App />); press(screen.getByRole("button", { name: "Play demo" }));
      const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true); act(() => { document.dispatchEvent(new Event("visibilitychange")); });
      wait(30_000); expect(score()).toBe("3 / 3");
      hidden.mockReturnValue(false); act(() => { document.dispatchEvent(new Event("visibilitychange")); }); wait(1400); expect(score()).toBe("1 / 3");
    });
  });
  it("stores only theme and motion", () => {
    render(<App />); press(chip(/8:20 PM/)); press(screen.getByRole("button", { name: /Switch to/ }));
    expect(Object.keys(localStorage)).toEqual(["dreamlab.preferences"]);
    expect(Object.keys(JSON.parse(localStorage.getItem("dreamlab.preferences")!)).sort()).toEqual(["motion", "theme"]);
  });
});
