import type { Lighting } from "./types";

export function tint(a: string, b: string, t: number): string {
  const f = (i: number) => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, "0");
  return `#${f(1)}${f(3)}${f(5)}`;
}
export function rng(seed: number): () => number {
  let s = seed;
  return () => (s = (1664525 * s + 1013904223) >>> 0) / 4294967296;
}

export interface Palette { ice: string; accent: string; deep: string; mid: string; hot: string; white: string; glass: string; line: string; deck: string; shade: string }
const NIGHT = [["#53caff", "#7475ff", "#132453", "#396bd0", "#a5f5ff"], ["#ffac99", "#bb76ff", "#391d54", "#a451a2", "#ffe197"], ["#72ffda", "#3a9be6", "#103455", "#177d95", "#adfffe"]];
const DAY = [["#58adff", "#665be1", "#263970", "#557dd4", "#9beaff"], ["#ff9989", "#a651c4", "#502862", "#bb65a0", "#ffe29d"], ["#33dfd0", "#338de4", "#114775", "#308da3", "#a0fff5"]];
export function palette(k: number, light: Lighting): Palette {
  const night = light === "night";
  const [ice, accent, deep, mid, hot] = (night ? NIGHT : DAY)[k] as [string, string, string, string, string];
  const white = night ? "#f1fcff" : "#ffffff";
  return { ice, accent, deep, mid, hot, white, shade: tint(deep, "#080e28", 0.62), line: tint(ice, white, 0.58),
    deck: night ? tint(deep, mid, 0.35) : tint(mid, white, 0.45), glass: tint(mid, white, night ? 0.36 : 0.7) };
}

