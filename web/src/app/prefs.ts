import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import type { Lighting } from "../scene/types";

export type Theme = "system" | Lighting;
export type Motion = "system" | "reduced";
const KEY = "dreamlab.preferences";

/** The only thing DreamLab ever writes to browser storage: theme and motion. */
function read(): { theme: Theme; motion: Motion } {
  try {
    const x = JSON.parse(localStorage.getItem(KEY) ?? "{}") as { theme?: Theme; motion?: Motion };
    return { theme: x.theme === "night" || x.theme === "day" ? x.theme : "system", motion: x.motion === "reduced" ? "reduced" : "system" };
  } catch { return { theme: "system", motion: "system" }; }
}
function useMedia(query: string): boolean {
  const list = window.matchMedia(query);
  return useSyncExternalStore((f) => { list.addEventListener("change", f); return () => list.removeEventListener("change", f); }, () => list.matches);
}
export function usePreferences(initial?: Theme) {
  const [prefs, setPrefs] = useState(() => ({ ...read(), ...(initial ? { theme: initial } : {}) }));
  const dark = !useMedia("(prefers-color-scheme: light)");
  const calm = useMedia("(prefers-reduced-motion: reduce)");
  const light: Lighting = prefs.theme === "system" ? (dark ? "night" : "day") : prefs.theme;
  const still = calm || prefs.motion === "reduced";
  useEffect(() => {
    document.documentElement.dataset.theme = light;
    document.documentElement.dataset.motion = still ? "reduced" : "full";
  }, [light, still]);
  const save = useCallback((change: Partial<{ theme: Theme; motion: Motion }>) => setPrefs((old) => {
    const next = { ...old, ...change };
    try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* Preferences are optional. */ }
    return next;
  }), []);
  return { ...prefs, light, still, systemStill: calm, save };
}
export type Preferences = ReturnType<typeof usePreferences>;
