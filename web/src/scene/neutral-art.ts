import { palette, tint } from "./builder-colors";
import { VIEW, type CityArt, type Lighting } from "./types";

/** Small projected vector art for neutral districts. Same projection as the approved generator; all inputs are enumerated. */
export function neutralSvg(art: Extract<CityArt, "spires" | "dome" | "terrace">, light: Lighting, yaw: number): string {
  const k = { spires: 0, dome: 1, terrace: 2 }[art], c = palette(k, light), a = (Math.min(50, Math.max(8, yaw)) * Math.PI) / 180;
  const C = Math.cos(a), S = Math.sin(a), v = Math.sin((VIEW.tilt * Math.PI) / 180), u = Math.cos((VIEW.tilt * Math.PI) / 180);
  const n = (x: number) => x.toFixed(1);
  const P = (x: number, y: number, z: number): [number, number] => [VIEW.cx + x * C - y * S, VIEW.cy + (x * S + y * C) * v - z * u];
  let out = "";
  const poly = (pts: [number, number][], fill: string) => { out += `<path d="M${pts.map((p) => p.map(n).join(",")).join("L")}Z" fill="${fill}"/>`; };
  const oval = (z: number, r: number, fill: string, stroke = "none") => { out += `<ellipse cx="${VIEW.cx}" cy="${n(VIEW.cy - z * u)}" rx="${n(r)}" ry="${n(r * v)}" fill="${fill}" stroke="${stroke}"/>`; };
  const box = (x: number, y: number, z: number, w: number, d: number, h: number, lit = false) => {
    const q = (z0: number) => [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => P(x + (i! * w) / 2, y + (j! * d) / 2, z0));
    const b = q(z), t = q(z + h);
    poly([b[1]!, b[2]!, t[2]!, t[1]!], tint(c.mid, c.deep, 0.5)); poly([b[2]!, b[3]!, t[3]!, t[2]!], lit ? "#ffd58c" : tint(c.mid, c.glass, 0.4)); poly(t as [number, number][], c.glass);
    for (let i = 6; i < h - 2; i += 6) { const [p, r, s] = [P(x - w / 2, y + d / 2, z + i), P(x + w / 2, y + d / 2, z + i), P(x + w / 2, y - d / 2, z + i)]; out += `<path d="M${[p, r, s].map((e) => e.map(n).join(",")).join("L")}" fill="none" stroke="${i % 24 === 0 ? c.hot : c.line}" stroke-width="1.2" opacity=".8"/>`; }
  };
  for (const [r, z] of [[104, -24], [125, -19], [140, -10], [150, 0]] as const) { oval(z - 5, r, c.deep); oval(z, r, c.mid, c.ice); }
  oval(2, 146, c.deck, c.line);
  for (const [x, y, h] of [[-82, -50, 44], [-40, -78, 58], [30, -80, 66], [80, -48, 40], [-96, 0, 30], [96, 6, 34]] as const) box(x, y, 3, 20, 18, h);
  if (art === "spires") for (const [x, y, h, w] of [[0, -8, 150, 26], [-32, 14, 104, 20], [32, 12, 120, 20]] as const) { box(x, y, 3, w, w, h * 0.6); box(x, y, 3 + h * 0.6, w * 0.6, w * 0.6, h * 0.4); }
  if (art === "terrace") for (let i = 0; i < 6; i++) box(0, 0, 3 + i * 17, 118 - i * 18, (118 - i * 18) * 0.72, 16);
  if (art === "dome") {
    oval(3, 60, c.glass); const y = VIEW.cy - 40 * u;
    out += `<rect x="${VIEW.cx - 54}" y="${n(y)}" width="108" height="${n(37 * u)}" fill="#ffd58c"/><path d="M${VIEW.cx - 54},${n(y)}A54,56 0 0 1 ${VIEW.cx + 54},${n(y)}Z" fill="${tint(c.accent, c.deep, 0.35)}"/>`;
    for (let i = -4; i <= 4; i++) out += `<path d="M${VIEW.cx + i * 13},${n(y)}v${n(37 * u)}M${VIEW.cx + i * 13},${n(y)}Q${VIEW.cx + i * 12},${n(y - 45)} ${VIEW.cx},${n(y - 56)}" fill="none" stroke="${c.hot}" stroke-width="1.6"/>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${VIEW.width} ${VIEW.height}">${out}</svg>`;
}
