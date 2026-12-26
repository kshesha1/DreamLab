import type { KyotoIndex } from "../model/kyoto";
import type { Selection } from "../model/selection";
import type { ArtMode } from "../scene/Stage";
import type { Theme } from "./prefs";

export interface DemoLink { selection: Partial<Selection>; theme?: Theme; art: ArtMode }

/** A shared link carries only enumerated demo choices. Anything unknown resets that choice. */
export function readLink(hash: string, index: KyotoIndex): DemoLink {
  const q = new URLSearchParams(hash.replace(/^#\/?(kyoto)?\??/, ""));
  const selection: Partial<Selection> = {};
  const keep = q.get("keep");
  if (keep !== null) {
    const ids = keep.split(",").filter(Boolean);
    if (ids.every((i) => index.order.includes(i)) && new Set(ids).size === ids.length) selection.active = index.canonical(ids);
  }
  if (q.get("lookup") === "1") selection.arm = "one";
  const item = q.get("item"), future = q.get("future");
  if (item && index.order.includes(item)) selection.inspectedItem = item;
  if (future && index.scene.tasks.some((t) => t.id === future)) { selection.focusTask = future; selection.lens = q.get("view") === "math" ? "math" : "evidence"; }
  const theme = q.get("theme"), art = q.get("art");
  return { selection, ...(theme === "night" || theme === "day" ? { theme } : {}), art: art === "svg" || art === "3d" ? art : "auto" };
}

export function writeLink(s: Selection, index: KyotoIndex, keep: DemoLink): string {
  const q = new URLSearchParams();
  if (s.active.length !== index.order.length) q.set("keep", s.active.join(","));
  if (s.arm === "one") q.set("lookup", "1");
  if (s.inspectedItem) q.set("item", s.inspectedItem);
  if (s.focusTask) { q.set("future", s.focusTask); if (s.lens === "math") q.set("view", "math"); }
  if (keep.theme) q.set("theme", keep.theme);
  if (keep.art !== "auto") q.set("art", keep.art);
  const text = q.toString().replaceAll("%2C", ",");
  return text ? `#/kyoto?${text}` : "#/kyoto";
}
