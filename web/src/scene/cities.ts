import { Builder, palette, rng, tint, type P3, type Palette } from "./builder";
import type { CityArt, Lighting } from "./types";

export const PALETTE_OF: Record<CityArt, number> = { tower: 0, pagoda: 1, bridge: 2, spires: 0, dome: 1, terrace: 2 };
const C = Math.cos((25 * Math.PI) / 180), S = Math.sin((25 * Math.PI) / 180);
const CORAL = "#f47b53", BRICK = "#ab4e58";

export interface Star { x: number; y: number; r: number; o: number; cross: boolean }
export interface City { parts: ReturnType<Builder["build"]>; stars: Star[]; pal: Palette; water: boolean; moon: [number, number] }

/** Same seed and draw order as the approved vector generator, so skylines keep their silhouettes. */
export function buildCity(art: CityArt, light: Lighting): City {
  const k = PALETTE_OF[art], c = palette(k, light), b = new Builder(), rnd = rng(88 + 41 * k);
  const stars: Star[] = [];
  for (let i = 0; i < 45; i++) {
    const x = 32 + rnd() * 285, y = 23 + rnd() * 169, cross = i % 11 === 0;
    stars.push(cross ? { x, y, r: 2.5, o: 0.9, cross } : { x, y, r: 0.5 + rnd() * 0.65, o: 0.18 + rnd() * 0.52, cross });
  }
  for (let j = 0; j < 66 * 4; j++) rnd();

  const highrise = (x: number, y: number, w: number, d: number, h: number, mode = 0) => {
    const r = rng(Math.round((x + 200) * 53 + (y + 200) * 7));
    b.box(x, y, 3, w, d, h, mode === 1 ? c.glass : tint(c.mid, c.glass, 0.45), tint(c.mid, c.deep, 0.55), c.glass, { edge: 0.75, mode: mode === 2 ? 2 : 1 });
    b.box(x, y, 3 + h, w * 0.68, d * 0.65, 2.4, c.mid, c.deep, c.line);
    if (h > 49 && r() > 0.38) { b.cyl(x, y, h + 5, 0.45, 11, c.hot, 0.45, 0.6, 5); b.lamp(x, y, h + 16, 7, c.ice); }
  };
  const tree = (x: number, y: number, h: number, plum = false) => {
    const r = rng(Math.round(500 + x * 29 + y * 3));
    const colors = plum ? ["#a44982", "#ea78a2", "#ffadba", "#ffe0cc"] : k === 2 ? ["#086675", "#009793", "#47d5ad", "#cdfbe3"] : [c.deep, c.mid, tint(c.mid, c.ice, 0.7), c.line];
    b.cyl(x, y, 2, 0.7, h * 0.7, c.deep, 0.7, 0, 5);
    for (let m = 0; m < 7; m++) {
      const rad = (0.17 + 0.14 * r()) * h;
      b.ball(x + (r() - 0.5) * h * 0.72, y + (r() - 0.5) * h * 0.5, 2 + h * (0.4 + m * 0.085 + r() * 0.1), rad, colors[Math.min(3, Math.floor(m / 2.1 + r() * 0.6))]!);
    }
  };

  for (let i = -4; i <= 4; i++) for (let j = -4; j <= 4; j++) {
    const x = i * 27, y = j * 27, dist = Math.hypot(x, y), rel = y * C + x * S;
    if (dist > 125 || dist < 39) continue;
    let h = (11 + rnd() ** 1.42 * 72) * Math.max(0.15, Math.min(1, (78 - rel) / 96));
    if (k === 1) h *= 0.63;
    if (k === 2) h *= 1.15;
    if (art === "bridge" && y >= -26) continue;
    if (art === "tower" && y > 30) continue;
    if (art === "pagoda" && rel > 28 && Math.abs(x) < 58) continue;
    if (PLAIN.has(art) && (y > 20 || Math.abs(x) < 50)) continue;
    const w = 12 + rnd() * 12, d = 12 + rnd() * 10, mode = Math.floor(rnd() * 3);
    if (k === 2) b.box(x, y, 2, 26, 26, 2, c.mid, c.deep, c.deck);
    if (rnd() > 0.09) highrise(x, y, w, d, h, mode);
  }
  ({ tower, pagoda, bridge, spires, dome, terrace })[art](b, c, highrise, tree, rnd);
  for (let i = 0; i < 48; i++) {
    const t = (Math.PI * 2 * i) / 48;
    b.lamp(143 * Math.cos(t), 143 * Math.sin(t), 3, i % 4 === 0 ? 8 : 4.5, c.ice);
  }
  return { parts: b.build(), stars, pal: c, water: art === "bridge", moon: ([[46, 132], [39, 128], [-58, 120]] as [number, number][])[k]! };
}

const PLAIN = new Set<CityArt>(["spires", "dome", "terrace"]);
type High = (x: number, y: number, w: number, d: number, h: number, mode?: number) => void;
type Tree = (x: number, y: number, h: number, plum?: boolean) => void;
type Make = (b: Builder, c: Palette, highrise: High, tree: Tree, rnd: () => number) => void;

const tower: Make = (b, c, highrise, tree, rnd) => {
  const x = -14, y = -14;
  b.box(x, y, 3, 45, 41, 15, c.glass, c.mid, c.line, { edge: 0.8 });
  b.cyl(x, y, 18, 18, 14, c.ice);
  b.cyl(x, y, 32, 13.5, 30, tint(c.mid, c.white, 0.4), 8);
  b.cyl(x, y, 62, 8, 52, tint(c.mid, c.white, 0.55), 4.5);
  for (let i = 0; i < 6; i++) b.line([x + Math.cos(i) * 13, y + Math.sin(i) * 13, 34], [x + Math.cos(i) * 5, y + Math.sin(i) * 5, 112], c.white);
  [[12, c.mid], [16, "#ffd885"], [16, c.mid], [12, c.hot]].forEach(([r, col], i) => b.cyl(x, y, 111 + i * 6, r as number, 5.8, col as string, r as number, i === 1 ? 0.75 : 0.1));
  b.cyl(x, y, 135, 5.5, 12, "#ffc478", 4.5, 0.7);
  for (let i = 0; i < 6; i++) b.cyl(x, y, 146 + i * 6, 3 - i * 0.32, 6, i % 2 ? c.white : "#fc8055", 2.7 - i * 0.32, 0.35, 12);
  b.cyl(x, y, 182, 0.7, 9, c.white, 0.4, 0.8, 6);
  b.lamp(x, y, 191, 20, c.ice);
  highrise(19, -6, 25, 22, 61, 2);
  highrise(-92, 36, 25, 19, 46, 1);
  b.box(-18, 37, 2, 110, 25, 27, c.deep, c.mid, c.hot);
  for (let i = -5; i <= 5; i++) b.box(i * 9 - 18, 48, 6, 6, 4, 20, c.line, c.mid, c.white, { glow: 0.35 });
  for (let i = 0; i < 5; i++) b.box(-18, 26 + 5 * i, 29, 114, 4.7, 3, c.mid, c.deep, i % 2 ? c.glass : c.white, { edge: 0.6 });
  b.box(-18, 47, 17, 114, 9, 2.4, c.hot, c.accent, c.white, { glow: 0.5 });
  for (let i = -4; i <= 4; i++) b.box(i * 24, 76, 2, 4, 7, 11, c.mid, c.deep, c.line);
  b.box(0, 76, 12, 219, 15, 4, c.deep, c.mid, c.glass, { edge: 0.5 });
  for (const dy of [70, 78, 83]) b.box(0, dy, 16, 216, 0.9, 0.8, c.white, c.white, c.white, { glow: 0.5 });
  for (let i = 0; i < 4; i++) {
    const at = i * 42 - 69;
    b.box(at, 77, 18, 41, 11, 9, "#ffffff", c.glass, "#effbff", { edge: 0.4 });
    b.box(at, 82.9, 19.8, 41, 0.5, 1.5, c.accent, c.mid, c.mid, { glow: 0.4 });
    for (let j = -2; j <= 2; j++) b.box(at + j * 7, 82.7, 22, 4.8, 0.5, 3, c.deep, c.mid, c.mid);
  }
  const L = 71.5, R = 82.5, nose: P3[] = [[77, R, 27], [91, R, 24], [99, R, 18.5], [77, R, 18]], back = nose.map(([a, , z]): P3 => [a, L, z]);
  b.faces([[nose[0]!, nose[3]!, nose[2]!], [nose[0]!, nose[2]!, nose[1]!]], "#ffffff");
  b.faces([[nose[0]!, nose[1]!, back[1]!], [nose[0]!, back[1]!, back[0]!], [nose[1]!, nose[2]!, back[2]!], [nose[1]!, back[2]!, back[1]!]], c.glass);
  b.lamp(98, 82, 20, 12, c.hot);
  for (let j = -6; j < 7; j++) tree(j * 13, 97 + rnd() * 10, 7 + rnd() * 8, j % 4 === 0);
};

const pagoda: Make = (b, c, _h, tree, rnd) => {
  b.box(0, 0, 3, 93, 87, 7, c.mid, c.deep, c.white, { edge: 0.5 });
  b.box(0, 0, 10, 82, 76, 6, c.accent, c.deep, c.hot, { edge: 0.5 });
  for (let floor = 0; floor < 5; floor++) {
    const w = 66 - 7.3 * floor, z = 16 + floor * 25, d = w * 0.85;
    b.box(0, 0, z, w, d, 17, "#ffd58c", "#f28a62", "#ffc478", { glow: 0.85 });
    for (let j = -3; j <= 3; j++) {
      b.box((w * j) / 6, d / 2 + 0.6, z, 2.2, 1.2, 17, "#833454", "#702f57", "#833454");
      b.box(w / 2 + 0.6, (d * j) / 6, z, 1.2, 2, 17, "#833454", "#702f57", "#833454");
    }
    b.box(0, 0, z + 2, w + 12, d + 12, 2, c.deep, c.deep, c.hot, { edge: 0.6 });
    // Each roof side is a curved surface from an upturned eave to a smaller ridge rectangle.
    const ew = (w + 26) / 2, ed = (d + 27) / 2, rw = w * 0.27, rd = d * 0.24, n = 12, m = 4;
    const corner = (h: number, i: number): [number, number] => ([[-1, 1], [1, 1], [1, -1], [-1, -1]] as [number, number][])[i % 4]!.map((s, a) => s * (h ? (a ? rd : rw) : a ? ed : ew)) as [number, number];
    for (let side = 0; side < 4; side++) {
      const at = (q: number, v: number): P3 => {
        const [ex, ey] = corner(0, side), [fx, fy] = corner(0, side + 1), [gx, gy] = corner(1, side), [hx, hy] = corner(1, side + 1);
        const x = (ex + (fx - ex) * q) * (1 - v) + (gx + (hx - gx) * q) * v, y = (ey + (fy - ey) * q) * (1 - v) + (gy + (hy - gy) * q) * v;
        return [x, y, z + 17 + 12 * v ** 1.35 + 6.5 * (2 * q - 1) ** 6 * (1 - v) ** 2];
      };
      const tri: [P3, P3, P3][] = [];
      for (let i = 0; i < n; i++) for (let j = 0; j < m; j++) {
        const p = at(i / n, j / m), q = at((i + 1) / n, j / m), r = at((i + 1) / n, (j + 1) / m), s = at(i / n, (j + 1) / m);
        tri.push([p, q, r], [p, r, s]);
      }
      b.faces(tri, tint(c.deep, c.accent, side % 2 ? 0.1 : 0.02));
      for (let i = 0; i <= n; i++) for (let j = 0; j < m; j++) {
        const lift = ([x, y, h]: P3): P3 => [x, y, h + 0.5];
        b.line(lift(at(i / n, j / m)), lift(at(i / n, (j + 1) / m)), tint(c.deep, c.glass, 0.55));
      }
      const eave = Array.from({ length: n + 1 }, (_, i) => at(i / n, 0));
      b.tube(eave, 0.85, c.hot, 0.8);
      b.tube(eave.map(([x, y, h]): P3 => [x, y, h - 1.9]), 0.7, "#fe835e", 0.4);
      const tip = at(0, 0);
      b.lamp(tip[0], tip[1], tip[2], 8, c.hot);
    }
    b.box(0, 0, z + 28, rw * 2, rd * 2, 1.4, c.mid, c.deep, c.mid);
  }
  b.cyl(0, 0, 144, 1.3, 47, "#eeae65", 0.6, 0.5, 8);
  for (let i = 0; i < 9; i++) b.cyl(0, 0, 146 + i * 3.8, 6 - i * 0.45, 1.25, c.hot, 6 - i * 0.45, 0.5, 18);
  b.lamp(0, 0, 191, 20, c.hot);
  for (let j = 0; j < 8; j++) b.box(0, 44 + 6 * j, 1, 29, 7, 13 - j * 1.5, c.mid, c.mid, tint(c.glass, c.white, 0.52), { edge: 0.4 });
  for (const dir of [-1, 1]) {
    for (let j = 0; j < 7; j++) { const t = 0.13 + j * 0.193; tree(dir * Math.cos(t) * 107, Math.sin(t) * 105, 15 + rnd() * 18, true); }
    for (let j = 0; j < 5; j++) { b.cyl(19 * dir, 56 + 12 * j, 2, 0.8, 13, c.deep, 0.8, 0, 6); b.lamp(19 * dir, 56 + 12 * j, 15, 13, c.hot); }
  }
};

const bridge: Make = (b, c, highrise, tree, rnd) => {
  for (let i = -2; i <= 2; i++) highrise(i * 25, -21, 20, 18, i === -1 ? 102 : 35 + Math.abs(i) * 8, 2);
  for (let i = -4; i <= 4; i++) { b.box(24 * i, -4, 2, 23, 13, 5, c.deep, c.mid, c.glass, { edge: 0.4 }); tree(24 * i, -5, 9 + 5 * rnd()); }
  for (const p of [-1, 1]) b.box(p * 64, 48, 2, 13, 24, 25, tint(c.deck, c.glass, 0.35), c.deep, c.glass, { edge: 0.4 });
  b.box(0, 48, 25, 255, 19, 4, c.deep, c.mid, c.glass, { edge: 0.4 });
  b.box(0, 48, 29.2, 254, 1, 0.5, c.white, c.white, c.white, { glow: 0.7 });
  for (const j of [40, 56]) {
    for (const f of [-1, 1]) { b.box(f * 64, j, 22, 5.3, 5.3, 82, CORAL, BRICK, c.hot, { edge: 0.35, glow: 0.12 }); b.lamp(f * 64, j, 105, 13, c.hot); }
    b.box(0, j, 30, 254, 1.4, 1.6, CORAL, BRICK, CORAL, { glow: 0.15 });
    for (const [x0, x1, z0, z1, sag] of [[-127, -64, 30, 99, 15], [-64, 64, 99, 99, 52], [64, 127, 99, 30, 15]] as const) {
      const cord = Array.from({ length: 33 }, (_, i): P3 => { const t = i / 32; return [x0 + t * (x1 - x0), j, z0 + t * (z1 - z0) - 4 * sag * t * (1 - t)]; });
      b.tube(cord, 1.15, CORAL, 0.25);
      cord.forEach((p, i) => { if (i % 2 === 0) b.line([p[0], j, 30], p, c.line); if (i) b.line([cord[i - 1]![0], j, cord[i - 1]![2] + 1.3], [p[0], j, p[2] + 1.3], c.hot); });
    }
  }
  for (const f of [-1, 1]) for (let q = 0; q < 3; q++) b.box(f * 64, 48, 64 + q * 16, 4, 14, 4, CORAL, BRICK, c.hot);
  for (let i = -2; i <= 2; i++) { b.box(43 * i + 6, 49, 30, 10, 5, 3, i % 2 ? c.hot : c.white, c.deep, c.white, { glow: 0.3 }); b.lamp(43 * i + 11, 50, 31, 8, c.hot); }
  for (let j = -2; j <= 2; j++) {
    const x = j * 29 - 7, y = 87 + 14 * rnd();
    b.faces([[[x - 11, y, 5], [x + 10, y, 5], [x, y + 4, 2]], [[x - 11, y, 5], [x, y - 4, 2], [x + 10, y, 5]], [[x - 11, y, 5], [x, y + 4, 2], [x, y - 4, 2]]], c.white, 0.2);
    b.faces([[[x, y, 21], [x, y, 6], [x + 8, y, 6]], [[x, y, 21], [x + 8, y, 6], [x, y, 6]], [[x - 1, y, 17], [x - 6, y, 6], [x - 1, y, 6]]], c.line, 0.3);
  }
};

// Neutral districts for a user's own studies. They share materials with the demo and no landmark.
const spires: Make = (b, c, highrise, tree, rnd) => {
  for (const [x, y, h, r] of [[0, -8, 138, 17], [-30, 14, 92, 13], [30, 12, 108, 13]] as const) {
    b.cyl(x, y, 2, r + 5, 8, c.glass, r + 3, 0, 6);
    for (let i = 0; i < 6; i++) b.cyl(x, y, 10 + (i * h) / 6, r * (1 - i * 0.13), h / 6 - 1.6, i % 2 ? c.mid : tint(c.mid, c.white, 0.45), r * (0.9 - i * 0.13), i % 2 ? 0.15 : 0.3, 6);
    b.cyl(x, y, 10 + h, 2, 22, c.white, 0.3, 0.6, 6);
    b.lamp(x, y, 33 + h, 16, c.ice);
  }
  highrise(-70, 10, 20, 18, 38, 2); highrise(68, 4, 20, 20, 44, 1);
  for (let j = -5; j < 6; j++) tree(j * 17, 84 + rnd() * 14, 8 + rnd() * 8, j % 3 === 0);
};
const dome: Make = (b, c, highrise, tree, rnd) => {
  b.cyl(0, 0, 2, 62, 6, c.glass, 60); b.cyl(0, 0, 8, 54, 28, "#ffd58c", 54, 0.7);
  for (let i = 0; i < 28; i++) { const t = (i / 28) * Math.PI * 2; b.cyl(Math.cos(t) * 57, Math.sin(t) * 57, 8, 2.2, 28, tint(c.mid, c.white, 0.5), 2.2, 0, 8); }
  b.cyl(0, 0, 36, 62, 5, c.mid, 60); b.dome(0, 0, 41, 52, tint(c.accent, c.deep, 0.35));
  for (let i = 0; i < 16; i++) { const t = (i / 16) * Math.PI * 2; for (let j = 0; j < 8; j++) { const p = (q: number): P3 => [Math.cos(t) * 52.6 * Math.cos((q * Math.PI) / 16), Math.sin(t) * 52.6 * Math.cos((q * Math.PI) / 16), 41 + 52.6 * Math.sin((q * Math.PI) / 16)]; b.line(p(j), p(j + 1), c.hot); } }
  b.cyl(0, 0, 92, 9, 12, "#ffc478", 8, 0.7); b.dome(0, 0, 104, 9, c.accent); b.cyl(0, 0, 112, 1, 20, c.hot, 0.3, 0.7, 6); b.lamp(0, 0, 132, 18, c.hot);
  highrise(-86, 8, 18, 18, 30, 1); highrise(86, 4, 18, 18, 34, 2);
  for (let j = 0; j < 9; j++) { const t = 0.35 + j * 0.305; tree(Math.cos(t) * 100, Math.sin(t) * 100, 12 + rnd() * 10, true); }
};
const terrace: Make = (b, c, highrise, tree, rnd) => {
  for (let i = 0; i < 6; i++) {
    const w = 118 - i * 18, z = 2 + i * 17;
    b.box(0, 0, z, w, w * 0.72, 15, tint(c.mid, c.glass, 0.3 + (i % 2) * 0.3), tint(c.mid, c.deep, 0.4), c.glass, { edge: 0.8, mode: 2 });
    b.box(0, 0, z + 15, w + 3, w * 0.72 + 3, 2, c.white, c.line, tint(c.ice, c.mid, 0.4), { glow: 0.25 });
    if (i < 5) for (const s of [-1, 1]) { tree(s * (w / 2 - 5), w * 0.36 - 4, 8 + rnd() * 5); b.lamp(s * (w / 2 - 14), w * 0.36, z + 19, 9, c.hot); }
  }
  b.cyl(0, 0, 104, 5, 26, c.hot, 1, 0.6, 8); b.lamp(0, 0, 131, 18, c.ice);
  highrise(-88, -10, 18, 18, 40, 1); highrise(88, -12, 18, 18, 52, 2);
  for (let j = -4; j < 5; j++) tree(j * 21, 88 + rnd() * 12, 8 + rnd() * 6);
};
