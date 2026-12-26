import {
  BufferAttribute, BufferGeometry, CylinderGeometry, Float32BufferAttribute, IcosahedronGeometry, InstancedBufferAttribute,
  InstancedBufferGeometry, SphereGeometry, TubeGeometry, CatmullRomCurve3, Vector3, BoxGeometry, Color,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";

export type P3 = readonly [number, number, number];
/** Art space is x right, y toward the viewer, z up. World space is X right, Z toward the viewer, Y up. */
export const world = ([x, y, z]: P3): Vector3 => new Vector3(x, z, y);

export { palette, rng, tint, type Palette } from "./builder-colors";

const parse = (hex: string): Color => new Color().setStyle(hex, "srgb-linear");
export interface BoxStyle { edge?: number; mode?: 0 | 1 | 2; glow?: number }

/** Accumulates one city into a few buffers: instanced boxes, one merged solid mesh, lines and lamps. */
export class Builder {
  private boxes: number[][] = [];
  private solids: BufferGeometry[] = [];
  private segments: number[] = [];
  private segmentColors: number[] = [];
  private points: number[][] = [];

  box(x: number, y: number, z: number, w: number, d: number, h: number, front: string, side: string, top: string, s: BoxStyle = {}): void {
    const [f, r, t] = [parse(front), parse(side), parse(top)];
    this.boxes.push([x, z, y, w, h, d, f.r, f.g, f.b, r.r, r.g, r.b, t.r, t.g, t.b, s.mode ?? 0, (Math.abs(x * 53 + y * 7) % 97) / 97, s.edge ?? 0, s.glow ?? 0]);
  }
  solid(g: BufferGeometry, color: string, glow = 0): void {
    const flat = g.index ? g.toNonIndexed() : g;
    const n = flat.getAttribute("position").count;
    const c = parse(color);
    const data = new Float32Array(n * 4);
    for (let i = 0; i < n; i++) data.set([c.r, c.g, c.b, glow], i * 4);
    const out = new BufferGeometry();
    out.setAttribute("position", flat.getAttribute("position"));
    out.setAttribute("normal", flat.getAttribute("normal"));
    out.setAttribute("aTint", new BufferAttribute(data, 4));
    this.solids.push(out);
    if (flat !== g) g.dispose();
  }
  cyl(x: number, y: number, z: number, r: number, h: number, color: string, top = r, glow = 0, sides = 28): void {
    this.solid(new CylinderGeometry(top, r, h, sides).translate(x, z + h / 2, y), color, glow);
  }
  ball(x: number, y: number, z: number, r: number, color: string, detail = 1): void {
    this.solid(new IcosahedronGeometry(r, detail).translate(x, z, y), color);
  }
  dome(x: number, y: number, z: number, r: number, color: string): void {
    this.solid(new SphereGeometry(r, 36, 14, 0, Math.PI * 2, 0, Math.PI / 2).translate(x, z, y), color);
  }
  tube(points: readonly P3[], r: number, color: string, glow = 0): void {
    this.solid(new TubeGeometry(new CatmullRomCurve3(points.map(world)), points.length * 2, r, 6), color, glow);
  }
  /** A flat-shaded surface from explicit triangles in art space. */
  faces(triangles: readonly (readonly [P3, P3, P3])[], color: string, glow = 0): void {
    const g = new BufferGeometry();
    g.setAttribute("position", new Float32BufferAttribute(triangles.flat().flatMap((p) => world(p).toArray()), 3));
    g.computeVertexNormals();
    this.solid(g, color, glow);
  }
  line(a: P3, b: P3, color: string): void {
    this.segments.push(...world(a).toArray(), ...world(b).toArray());
    const c = parse(color);
    this.segmentColors.push(c.r, c.g, c.b, c.r, c.g, c.b);
  }
  lamp(x: number, y: number, z: number, size: number, color: string): void {
    const c = parse(color);
    this.points.push([x, z, y, size, c.r, c.g, c.b]);
  }

  build() {
    const cube = new BoxGeometry(1, 1, 1).translate(0, 0.5, 0);
    const boxes = new InstancedBufferGeometry();
    boxes.index = cube.index;
    boxes.setAttribute("position", cube.getAttribute("position"));
    boxes.setAttribute("normal", cube.getAttribute("normal"));
    const part = (from: number, size: number) => new InstancedBufferAttribute(new Float32Array(this.boxes.flatMap((b) => b.slice(from, from + size))), size);
    boxes.setAttribute("aPos", part(0, 3));
    boxes.setAttribute("aSize", part(3, 3));
    boxes.setAttribute("aFront", part(6, 3));
    boxes.setAttribute("aSide", part(9, 3));
    boxes.setAttribute("aTop", part(12, 3));
    boxes.setAttribute("aOpt", part(15, 4));
    boxes.instanceCount = this.boxes.length;
    const solids = this.solids.length ? mergeGeometries(this.solids) : new BufferGeometry();
    this.solids.forEach((g) => g.dispose());
    const lines = new BufferGeometry();
    lines.setAttribute("position", new Float32BufferAttribute(this.segments, 3));
    lines.setAttribute("aTint", new Float32BufferAttribute(this.segmentColors, 3));
    const lamps = new BufferGeometry();
    lamps.setAttribute("position", new Float32BufferAttribute(this.points.flatMap((p) => p.slice(0, 3)), 3));
    lamps.setAttribute("aSize", new Float32BufferAttribute(this.points.map((p) => p[3]!), 1));
    lamps.setAttribute("aTint", new Float32BufferAttribute(this.points.flatMap((p) => p.slice(4)), 3));
    return { boxes, solids, lines, lamps };
  }
}
