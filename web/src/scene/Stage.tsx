import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { clampYaw, YAW } from "../model/selection";
import { Icon, type IconName } from "../app/Icon";
import { artSource, firstSource } from "./art";
import { Paths, type Link } from "./Paths";
import type { CityRenderer } from "./renderer";
import type { CityArt, Lighting } from "./types";

export interface City {
  id: string;
  label: string;
  art: CityArt;
  /** Presentation chosen upstream. The stage never derives it. */
  status: "covered" | "recovered" | "missing" | "partial" | "unknown";
  statusText: string;
  emphasis: boolean;
}
export type ArtMode = "auto" | "svg" | "3d";

const ICON: Record<City["status"], IconName> = { covered: "check", recovered: "search", missing: "gap", partial: "partial", unknown: "question" };
const DRAG = 6;

interface Props {
  cities: readonly City[];
  links: readonly Link[];
  focus: string | null;
  yaw: Readonly<Record<string, number>>;
  light: Lighting;
  still: boolean;
  art: ArtMode;
  onOpen: (id: string) => void;
  onHover: (id: string | null) => void;
  onYaw: (id: string, value: number) => void;
  onDragStart: () => void;
  inspector: ReactNode;
  rail: ReactNode;
}

export function Stage(p: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<CityRenderer | null>(null);
  const boxes = useRef(new Map<string, HTMLElement>());
  const pulses = useRef(new Map<string, { status: string; n: number }>());
  const [layer, setLayer] = useState<"svg" | "3d">("svg");
  const [broken, setBroken] = useState(false);
  const wanted = p.art === "3d" || (p.art === "auto" && !broken && !lowPower());

  // The vector scene is already usable. Geometry and the 3D library load afterwards.
  useEffect(() => {
    if (!wanted || broken) return;
    let live = true;
    const idle = window.setTimeout(() => {
      import("./renderer").then(({ CityRenderer: Make }) => {
        if (!live || !canvas.current) return;
        renderer.current = new Make(canvas.current, (why) => { if (why === "context" || p.art === "auto") { setLayer("svg"); setBroken(true); } });
        setLayer("3d");
      }).catch(() => { if (live) setBroken(true); });
    }, 60);
    return () => { live = false; clearTimeout(idle); renderer.current?.dispose(); renderer.current = null; setLayer("svg"); };
  }, [wanted, broken, p.art]);

  useLayoutEffect(() => {
    if (layer !== "3d" || !renderer.current) return;
    const slots = p.cities.flatMap((c) => {
      const element = boxes.current.get(c.id);
      const old = pulses.current.get(c.id);
      const pulse = { status: c.status, n: (old?.n ?? 0) + (old && old.status !== c.status && c.status === "recovered" ? 1 : 0) };
      pulses.current.set(c.id, pulse);
      return element ? [{ id: c.id, art: c.art, yaw: p.yaw[c.id] ?? YAW.initial, lit: c.status !== "missing" && c.status !== "unknown", pulse: pulse.n, receded: p.focus !== null && p.focus !== c.id, element }] : [];
    });
    renderer.current.update(slots, p.light, p.still);
  }, [layer, p.cities, p.focus, p.yaw, p.light, p.still]);
  useEffect(() => {
    if (!canvas.current) return;
    const watch = new ResizeObserver(() => renderer.current?.wake(0));
    watch.observe(canvas.current);
    return () => watch.disconnect();
  }, [layer]);

  return (
    <div className="experiment" ref={frame} data-focus={p.focus ?? undefined} data-layer={layer} data-cities={p.cities.length}>
      <div className="stage" role="group" aria-label="Possible next requests">
        <div className="floor" aria-hidden="true" />
        {wanted && !broken && <canvas ref={canvas} className="scene" aria-hidden="true" data-testid="scene" />}
        {p.cities.map((c, i) => (
          <District key={c.id} city={c} index={i} layer={layer} open={p.focus === c.id} receded={p.focus !== null && p.focus !== c.id}
            yaw={p.yaw[c.id] ?? YAW.initial} light={p.light} bind={(el) => { if (el) boxes.current.set(c.id, el); else boxes.current.delete(c.id); }}
            onOpen={p.onOpen} onHover={p.onHover} onYaw={p.onYaw} onDragStart={p.onDragStart} />
        ))}
        {p.inspector && <div className="inspector-slot">{p.inspector}</div>}
      </div>
      {p.rail}
      <Paths links={p.links} frame={frame} moving={`${p.focus} ${layer}`} />
    </div>
  );
}

const lowPower = () => (navigator.hardwareConcurrency ?? 4) <= 2;

interface DistrictProps {
  city: City; index: number; layer: "svg" | "3d"; open: boolean; receded: boolean; yaw: number; light: Lighting; bind: (el: HTMLElement | null) => void;
  onOpen: Props["onOpen"]; onHover: Props["onHover"]; onYaw: Props["onYaw"]; onDragStart: Props["onDragStart"];
}

function District({ city, index, layer, open, receded, yaw, light, bind, onOpen, onHover, onYaw, onDragStart }: DistrictProps) {
  const drag = useRef<{ x: number; y: number; yaw: number; on: boolean; last: number } | null>(null);
  const swallow = useRef(false);
  const [src, setSrc] = useState(() => firstSource(city.art, light));
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (layer === "3d") return;
    let live = true;
    void artSource(city.art, light, yaw).then((s) => { if (live) setSrc(s); });
    return () => { live = false; };
  }, [city.art, light, yaw, layer]);

  const down = (e: PointerEvent) => {
    swallow.current = false;
    if (e.isPrimary && e.button === 0) drag.current = { x: e.clientX, y: e.clientY, yaw, on: false, last: yaw };
  };
  const move = (e: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x;
    if (!d.on) {
      if (Math.abs(dx) < DRAG || Math.abs(dx) < Math.abs(e.clientY - d.y)) return;
      d.on = true;
      swallow.current = true;
      if (e.currentTarget.hasPointerCapture?.(e.pointerId) === false) e.currentTarget.setPointerCapture(e.pointerId);
      onDragStart();
    }
    d.last = clampYaw(d.yaw - dx * YAW.perPixel);
    // Vector art is redrawn once, on release.
    if (layer === "3d") onYaw(city.id, d.last);
  };
  const up = () => {
    const d = drag.current;
    drag.current = null;
    if (d?.on) onYaw(city.id, d.last);
  };
  const key = (e: KeyboardEvent) => {
    swallow.current = false;
    const to = e.key === "ArrowLeft" ? yaw + YAW.key : e.key === "ArrowRight" ? yaw - YAW.key : e.key === "Home" ? YAW.initial : null;
    if (to === null) return;
    e.preventDefault();
    onDragStart();
    onYaw(city.id, to);
  };
  return (
    <div className={`district at-${index}${open ? " open" : ""}${receded ? " receded" : ""}${city.emphasis ? " strong" : ""}`} data-status={city.status} data-testid={`city-${city.id}`} inert={receded}>
      <button type="button" className="district-hit" id={`city-${city.id}`} aria-expanded={open} data-yaw={Math.round(yaw)}
        onClick={() => { if (swallow.current) { swallow.current = false; return; } onOpen(city.id); }}
        onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onLostPointerCapture={up} onKeyDown={key}
        onPointerEnter={(e) => { if (e.pointerType === "mouse") onHover(city.id); }} onPointerLeave={() => onHover(null)} onFocus={() => onHover(city.id)} onBlur={() => onHover(null)}>
        <span className="district-label">
          <span className="district-name">{city.label}<Icon name="chevron" /></span>{" "}
          <span className="status"><Icon name={ICON[city.status]} />{city.statusText}</span>
        </span>
        <span className="art" data-art={city.id} ref={bind}>
          {failed ? <span className="art-text">{city.statusText}</span> : <img src={src} alt="" draggable={false} onError={() => setFailed(true)} />}
        </span>
      </button>
    </div>
  );
}
