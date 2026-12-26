import { useCallback, useEffect, useLayoutEffect, useRef, type RefObject } from "react";
import { VIEW } from "./types";

export type LinkState = "remembered" | "missing" | "recoverable";
export interface Link { item: string; city: string; tone: number; state: LinkState; strong: boolean; quiet: boolean }

const SIN = Math.sin((VIEW.tilt * Math.PI) / 180);
/** Lower front rim of the island as fractions of the art box. */
export const PORT = { x: VIEW.cx / VIEW.width, y: (VIEW.cy + VIEW.radius * SIN + 9) / VIEW.height, rx: VIEW.radius / VIEW.width, ry: (VIEW.radius * SIN) / VIEW.height };

export function curve(from: [number, number], to: [number, number]): string {
  const f = (n: number) => n.toFixed(1), rise = to[1] - from[1];
  return `M${f(from[0])},${f(from[1])}C${f(from[0])},${f(from[1] + rise * 0.42)} ${f(to[0])},${f(from[1] + rise * 0.72)} ${f(to[0])},${f(to[1])}`;
}

/** Decorative overlay. The same relationships are written on the chips and in the inspector. */
export function Paths({ links, frame, moving }: { links: readonly Link[]; frame: RefObject<HTMLElement | null>; moving: string }) {
  const svg = useRef<SVGSVGElement>(null);
  const draw = useCallback(() => {
    const root = frame.current, el = svg.current;
    if (!root || !el) return;
    // All reads first, then all writes.
    const box = root.getBoundingClientRect();
    const rects = new Map<string, DOMRect>();
    root.querySelectorAll<HTMLElement>("[data-chip],[data-art]").forEach((n) => rects.set(n.dataset.chip ? `c:${n.dataset.chip}` : `a:${n.dataset.art}`, n.getBoundingClientRect()));
    const groups = [...el.querySelectorAll<SVGGElement>("g[data-link]")].map((g) => ({ g, item: rects.get(`c:${g.dataset.item}`), art: rects.get(`a:${g.dataset.city}`), city: g.dataset.city! }));
    const ports = new Map<string, typeof groups>();
    for (const x of groups) if (x.item && x.art) ports.set(x.city, [...(ports.get(x.city) ?? []), x]);
    el.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
    for (const list of ports.values()) {
      list.sort((p, q) => p.item!.left - q.item!.left);
      list.forEach(({ g, item, art }, i) => {
        const gap = Math.min(14, Math.max(8, art!.width * 0.035)), off = (i - (list.length - 1) / 2) * gap;
        const from: [number, number] = [item!.left + item!.width / 2 - box.left, item!.top - box.top - 1];
        const rx = art!.width * PORT.rx, to: [number, number] = [art!.left + art!.width * PORT.x + off - box.left, art!.top + art!.height * PORT.y - art!.height * PORT.ry * (1 - Math.sqrt(1 - (off / rx) ** 2)) - box.top];
        const d = curve(from, to);
        g.querySelectorAll("path").forEach((p) => p.setAttribute("d", d));
        const [a, b] = g.querySelectorAll("circle");
        a?.setAttribute("cx", String(from[0])); a?.setAttribute("cy", String(from[1]));
        b?.setAttribute("cx", String(to[0])); b?.setAttribute("cy", String(to[1]));
      });
    }
  }, [frame]);

  useLayoutEffect(draw);
  useEffect(() => {
    if (!frame.current) return;
    let id = 0;
    const once = () => { cancelAnimationFrame(id); id = requestAnimationFrame(draw); };
    const watch = new ResizeObserver(once);
    watch.observe(frame.current);
    return () => { cancelAnimationFrame(id); watch.disconnect(); };
  }, [draw, frame]);
  // Follow the districts while the layout transition runs.
  useEffect(() => {
    let id = 0;
    const end = performance.now() + 480;
    const step = () => { draw(); if (performance.now() < end) id = requestAnimationFrame(step); };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [moving, draw]);

  return (
    <svg ref={svg} className="paths" aria-hidden="true" preserveAspectRatio="none">
      {links.map((l) => (
        <g key={`${l.item} ${l.city}`} data-link data-item={l.item} data-city={l.city} data-state={l.state}
          className={`link tone-${l.tone % 8} ${l.state}${l.strong ? " strong" : ""}${l.quiet ? " quiet" : ""}`}>
          <path className="under" />
          <path className="wire" />
          {l.state === "recoverable" && <path className="pulse" pathLength={1} />}
          <circle r="3" /><circle r="3" />
        </g>
      ))}
    </svg>
  );
}
