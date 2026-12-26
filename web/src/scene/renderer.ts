import {
  CircleGeometry, Color, CustomBlending, CylinderGeometry, DoubleSide, Float32BufferAttribute, Group, LineSegments, Mesh, NoBlending,
  OneFactor, OneMinusSrcAlphaFactor, OrthographicCamera, Points, Scene, ShaderMaterial, WebGLRenderer, ZeroFactor, BufferGeometry,
  type IUniform, type Object3D,
} from "three";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import { buildCity } from "./cities";
import { VIEW, type Lighting, type SceneCity } from "./types";

const LIT = /* glsl */ `
uniform float uLit; uniform float uFade; uniform vec3 uSlate;
vec3 dim(vec3 c){ float l = dot(c, vec3(.3,.55,.15)); return mix(uSlate*(.42+.75*l), c, uLit); }`;
const OUT = "gl_FragColor = vec4(clamp(dim(col),0.,1.)*uFade, uFade);";

const BOX = {
  v: /* glsl */ `attribute vec3 aPos,aSize,aFront,aSide,aTop; attribute vec4 aOpt;
varying vec3 vP,vS,vF,vR,vT,vN; varying vec4 vO;
void main(){ vN=normal; vP=position*aSize; vS=aSize; vF=aFront; vR=aSide; vT=aTop; vO=aOpt; gl_Position=projectionMatrix*modelViewMatrix*vec4(vP+aPos,1.); }`,
  f: /* glsl */ `varying vec3 vP,vS,vF,vR,vT,vN; varying vec4 vO; uniform vec3 uHot,uEdge,uDeep; ${LIT}
float hash(vec2 p){ return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453); }
void main(){
  vec2 uv,sz; vec3 col; float h=vP.y/vS.y; bool wall=abs(vN.y)<.5; float turn=0.;
  if(!wall){ uv=vP.xz+.5*vS.xz; sz=vS.xz; col=vT; }
  else if(abs(vN.x)>.5){ uv=vec2(vP.z+.5*vS.z,vP.y); sz=vS.zy; col=vR*mix(.72,1.12,h); turn=7.; }
  else { uv=vec2(vP.x+.5*vS.x,vP.y); sz=vS.xy; col=vF*mix(.62,1.1,h); }
  float mode=vO.x, glow=vO.w;
  if(wall && mode>.5 && uv.y<sz.y-2.){
    float n=max(1.,floor(sz.x/5.)); vec2 cell=vec2(sz.x/n,5.4); vec2 f=fract(uv/cell), id=floor(uv/cell);
    if(mode<1.5){
      float r=hash(id+vO.y*31.+turn); float on=step(.24,f.x)*step(f.x,.76)*step(.34,f.y)*step(f.y,.7);
      vec3 w=r<.42?mix(col,uDeep,.6):r>.84?uHot*1.05:uEdge; col=mix(col,w,on*(r<.42?.55:.9));
    } else { float on=step(.36,f.y)*step(f.y,.62); col=mix(col,mod(id.y,4.)<.5?uHot:mix(col,uEdge,.62),on*.9); }
  }
  col*=1.+glow*.45; vec2 d=min(uv,sz-uv); float e=1.-smoothstep(.15,1.05,min(d.x,d.y));
  col=mix(col,uEdge,e*vO.z*(wall?.7:1.)); ${OUT} }`,
};
const SOLID = {
  v: /* glsl */ `attribute vec4 aTint; varying vec4 vC; varying vec3 vN;
void main(){ vC=aTint; vN=normalize(mat3(modelMatrix)*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  f: /* glsl */ `varying vec4 vC; varying vec3 vN; uniform vec3 uEdge; ${LIT}
void main(){ vec3 n=normalize(vN); if(!gl_FrontFacing) n=-n;
  float k=.58+.34*max(dot(n,normalize(vec3(-.45,.75,.62))),0.)+.16*max(n.y,0.); vec3 col=vC.rgb*mix(k,1.08,vC.a);
  float rim=pow(1.-abs(dot(n,vec3(0.,.342,.94))),3.); col=mix(col,uEdge,rim*.28); ${OUT} }`,
};
const LINE = {
  v: "attribute vec3 aTint; varying vec3 vC; void main(){ vC=aTint; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
  f: `varying vec3 vC; ${LIT} void main(){ vec3 col=vC; ${OUT} }`,
};
const LAMP = {
  v: /* glsl */ `attribute vec3 aTint; attribute float aSize; uniform float uScale; varying vec3 vC;
void main(){ vC=aTint; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); gl_PointSize=aSize*uScale; }`,
  f: /* glsl */ `varying vec3 vC; uniform float uLit,uFade,uGlow;
void main(){ float d=length(gl_PointCoord-.5)*2.; if(d>1.) discard; float halo=pow(1.-d,2.4)*.55*uGlow, core=1.-smoothstep(.1,.2,d);
  float a=mix(.12,1.,uLit)*uFade; vec3 c=mix(vC*halo,vec3(1.),core)*a; gl_FragColor=vec4(c,max(core,halo*(1.-uGlow))*a); }`,
};
const GROUND = {
  v: "varying vec2 vP; void main(){ vP=position.xz; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
  f: /* glsl */ `varying vec2 vP; uniform vec3 uIce,uMid,uDeep,uHot,uEdge,uDeck; uniform float uWater,uPulse; ${LIT}
float band(float x,float w){ return 1.-smoothstep(w,w+.7,abs(x)); }
float hash(vec2 p){ return fract(sin(dot(p,vec2(41.3,289.1)))*45758.5453); }
void main(){ float r=length(vP); vec3 col;
  if(uWater>.5){ float t=clamp((vP.y+20.)/160.,0.,1.); col=mix(mix(uMid,uIce,.32),mix(uDeep,uMid,.35),smoothstep(0.,1.,t));
    vec2 g=vec2(vP.x/17.,vP.y/6.5), id=floor(g), f=fract(g); float q=hash(id);
    col=mix(col,uIce,step(.86,q)*step(.1,f.x)*step(f.x,.62)*band(f.y*6.5-3.,.35)*.8);
  } else { col=mix(uDeck,uMid,clamp(r/170.,0.,1.)*.8+.1); vec2 m=mod(vP+14.,28.)-14.; float d=min(abs(m.x),abs(m.y));
    col=mix(col,uDeep,band(d,1.9)*.85); col=mix(col,uHot,band(d,.3)*.75); vec2 f=abs(fract(vP/7.)-.5); col=mix(col,uIce,step(.49,max(f.x,f.y))*.1); }
  col=mix(col,uEdge,band(r-146.,.45)*.85); col=mix(col,uHot,band(r-138.,.5)*.8);
  col+=uIce*uPulse*(band(r-142.,5.)*.7+exp(-abs(r-140.*(1.-uPulse*.6))*.08)*.35); ${OUT} }`,
};
const RIM = {
  v: "attribute float aLayer; varying float vA,vH,vL; varying vec3 vN; void main(){ vA=uv.x; vH=uv.y; vL=aLayer; vN=normalize(mat3(modelMatrix)*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
  f: /* glsl */ `varying float vA,vH,vL; varying vec3 vN; uniform vec3 uIce,uMid,uDeep,uHot,uEdge,uAccent; uniform float uPulse; ${LIT}
void main(){ float x=vN.x; vec3 col=mix(uDeep,uMid,.35+.5*pow(max(vN.z,0.),2.)); col=mix(col,uAccent,smoothstep(.35,.9,x)*.4); col=mix(col,uMid,smoothstep(-.35,-.95,x)*.3);
  if(vL>2.5&&vL<3.5){ float f=fract(vA*34.); float on=step(.16,f)*step(f,.8)*step(.28,vH)*step(vH,.62); col=mix(col,mod(floor(vA*34.),4.)<.5?uHot:uEdge,on*.95); }
  else if(vL>1.5&&vL<2.5){ float f=fract(vA*224.); col=mix(col,mod(floor(vA*224.),4.)<.5?uHot:uMid,step(f,.4)*.6); }
  col=mix(col,uIce,step(.86,vH)*.75); col+=uIce*uPulse*.8; ${OUT} }`,
};
const GLOW = {
  v: "varying vec2 vP; void main(){ vP=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }",
  f: /* glsl */ `varying vec2 vP; uniform vec3 uColor; uniform float uAlpha,uLit,uFade,uFlat;
void main(){ float d=length(vP); if(d>1.) discard; float a=uAlpha*uFade*mix(.25,1.,uLit)*(uFlat>.5?smoothstep(1.,.97,d):pow(1.-d,1.7)); gl_FragColor=vec4(uColor*a,a); }`,
};

type Uniforms = Record<string, IUniform>;
interface Built { key: string; scene: Scene; island: Group; uniforms: Uniforms; anim: { lit: number; fade: number; pulse: number; seen: number; to: { lit: number; fade: number } } }
export interface Slot extends SceneCity { element: HTMLElement }

const LAYERS = [[104, -28, 5], [125, -23, 8], [137, -15, 6], [146, -8, 7], [150, -1, 3]] as const;

/** One canvas, one camera projection and one scissored rectangle per district. Renders only on demand. */
export class CityRenderer {
  private readonly gl: WebGLRenderer;
  private readonly camera = new OrthographicCamera(-VIEW.cx, VIEW.width - VIEW.cx, VIEW.cy, VIEW.cy - VIEW.height, 1, 1400);
  private readonly built = new Map<string, Built>();
  private slots: readonly Slot[] = [];
  private still = false;
  private frame = 0;
  private last = 0;
  private until = 0;
  private slow = 0;
  private dead = false;

  constructor(private readonly canvas: HTMLCanvasElement, private readonly lost: (why: "context" | "slow") => void) {
    this.gl = new WebGLRenderer({ canvas, alpha: true, antialias: true, premultipliedAlpha: true, powerPreference: "low-power" });
    this.gl.autoClear = false;
    this.gl.setClearColor(0x000000, 0);
    const e = (VIEW.tilt * Math.PI) / 180;
    this.camera.position.set(0, Math.sin(e) * 700, Math.cos(e) * 700);
    this.camera.lookAt(0, 0, 0);
    this.camera.updateMatrixWorld();
    canvas.addEventListener("webglcontextlost", this.onLost);
    document.addEventListener("visibilitychange", this.onVisible);
  }
  private readonly onLost = (e: Event) => { e.preventDefault(); this.lost("context"); };
  private readonly onVisible = () => { if (!document.hidden) this.wake(0); };

  update(slots: readonly Slot[], light: Lighting, still: boolean): void {
    this.slots = slots;
    this.still = still;
    for (const s of slots) {
      const key = `${s.art}:${light}`;
      let b = this.built.get(s.id);
      if (!b || b.key !== key) {
        const old = b?.anim;
        if (b) this.drop(b);
        b = this.make(s, key, light);
        if (old) b.anim = old;
        this.built.set(s.id, b);
      }
      b.anim.to = { lit: s.lit ? 1 : 0, fade: s.receded ? 0 : 1 };
      if (s.pulse !== b.anim.seen) { b.anim.seen = s.pulse; if (s.pulse > 0 && !still) b.anim.pulse = 1; }
    }
    for (const [id, b] of this.built) if (!slots.some((s) => s.id === id)) { this.drop(b); this.built.delete(id); }
    this.wake(still ? 0 : 460);
  }
  /** Keep drawing for `ms`, for example while the page moves the district rectangles. */
  wake(ms: number): void {
    this.until = Math.max(this.until, performance.now() + ms);
    if (!this.frame && !this.dead) { this.last = 0; this.frame = requestAnimationFrame(this.tick); }
  }
  dispose(): void {
    this.dead = true;
    cancelAnimationFrame(this.frame);
    this.canvas.removeEventListener("webglcontextlost", this.onLost);
    document.removeEventListener("visibilitychange", this.onVisible);
    for (const b of this.built.values()) this.drop(b);
    this.built.clear();
    this.gl.dispose();
  }

  private readonly tick = (now: number): void => {
    this.frame = 0;
    if (this.dead || document.hidden) return;
    const dt = this.last ? Math.min(now - this.last, 100) : 16;
    this.watch(this.last ? now - this.last : 0);
    this.last = now;
    let moving = now < this.until;
    for (const { anim: a } of this.built.values()) {
      for (const k of ["lit", "fade"] as const) {
        const gap = a.to[k] - a[k];
        a[k] = this.still || Math.abs(gap) < 0.004 ? a.to[k] : a[k] + gap * (1 - Math.exp(-dt / 70));
        moving ||= a[k] !== a.to[k];
      }
      a.pulse = this.still ? 0 : Math.max(0, a.pulse - dt / 900);
      moving ||= a.pulse > 0;
    }
    this.draw();
    if (moving) this.frame = requestAnimationFrame(this.tick);
  };
  /** Hand over to the vector art when frames stay far above budget. */
  private watch(ms: number): void {
    if (ms === 0) return;
    this.slow = ms > 66 ? this.slow + 1 : Math.max(0, this.slow - 1);
    if (this.slow === 24) this.lost("slow");
  }

  private draw(): void {
    const box = this.canvas.getBoundingClientRect();
    if (!box.width || !box.height) return;
    const rects = this.slots.map((s) => s.element.getBoundingClientRect());
    const ratio = Math.min(devicePixelRatio || 1, 1.5);
    const w = Math.round(box.width * ratio), h = Math.round(box.height * ratio);
    if (this.canvas.width !== w || this.canvas.height !== h) { this.gl.setPixelRatio(ratio); this.gl.setSize(box.width, box.height, false); }
    this.gl.setScissorTest(false);
    this.gl.clear();
    this.gl.setScissorTest(true);
    this.slots.forEach((s, i) => {
      const b = this.built.get(s.id), r = rects[i]!;
      if (!b || b.anim.fade < 0.01) return;
      const x = r.left - box.left, y = box.bottom - r.bottom;
      this.gl.setViewport(x, y, r.width, r.height);
      this.gl.setScissor(x, y, r.width, r.height);
      this.gl.clearDepth();
      b.island.rotation.y = (-s.yaw * Math.PI) / 180;
      const u = b.uniforms;
      u.uLit!.value = b.anim.lit; u.uFade!.value = b.anim.fade; u.uPulse!.value = Math.sin(b.anim.pulse * Math.PI) * 0.9;
      u.uScale!.value = (r.width / VIEW.width) * ratio * 2;
      this.gl.render(b.scene, this.camera);
    });
  }

  private make(s: Slot, key: string, light: Lighting): Built {
    const city = buildCity(s.art, light), p = city.pal, night = light === "night";
    const color = (hex: string) => ({ value: new Color().setStyle(hex, "srgb-linear") });
    const uniforms: Uniforms = {
      uLit: { value: s.lit ? 1 : 0 }, uFade: { value: 1 }, uPulse: { value: 0 }, uScale: { value: 1 }, uGlow: { value: night ? 1 : 0.55 },
      uWater: { value: city.water ? 1 : 0 }, uSlate: color(night ? "#5b6b92" : "#b9c4d8"), uIce: color(p.ice), uMid: color(p.mid), uDeep: color(p.deep),
      uHot: color(p.hot), uEdge: color(p.line), uDeck: color(p.deck), uAccent: color(p.accent),
    };
    const solid = (src: { v: string; f: string }) => new ShaderMaterial({ vertexShader: src.v, fragmentShader: src.f, uniforms, blending: NoBlending, side: DoubleSide });
    const blend = (src: { v: string; f: string }, extra: Uniforms = {}, add = false) => new ShaderMaterial({
      vertexShader: src.v, fragmentShader: src.f, uniforms: { ...uniforms, ...extra }, transparent: true, depthWrite: false, blending: CustomBlending,
      blendSrc: OneFactor, blendDst: add ? OneFactor : OneMinusSrcAlphaFactor, blendSrcAlpha: add ? ZeroFactor : OneFactor, blendDstAlpha: add ? OneFactor : OneMinusSrcAlphaFactor,
    });
    const island = new Group();
    const { boxes, solids, lines, lamps } = city.parts;
    const meshes: Object3D[] = [new Mesh(boxes, solid(BOX)), new Mesh(solids, solid(SOLID)), new LineSegments(lines, solid(LINE)), new Points(lamps, blend(LAMP, {}, night))];
    meshes.push(new Mesh(new CircleGeometry(150, 96).rotateX(-Math.PI / 2).translate(0, 2, 0), solid(GROUND)));
    const rims = LAYERS.map(([r, z, h], i) => {
      const g = new CylinderGeometry(r, r, h, 96, 1, i === LAYERS.length - 1).translate(0, z + h / 2, 0).toNonIndexed();
      return g.setAttribute("aLayer", new Float32BufferAttribute(new Float32Array(g.getAttribute("position").count).fill(i), 1)) as BufferGeometry;
    });
    meshes.push(new Mesh(mergeGeometries(rims), solid(RIM)));
    rims.forEach((g) => g.dispose());
    meshes.forEach((m) => { m.frustumCulled = false; island.add(m); });

    // Backdrop faces the camera and never turns with the island.
    const sky = new Group();
    sky.quaternion.copy(this.camera.quaternion);
    const disc = (x: number, y: number, z: number, rx: number, ry: number, hex: string, alpha: number, flat = false) => {
      const m = new Mesh(new CircleGeometry(1, 48), blend(GLOW, { uColor: color(hex), uAlpha: { value: alpha }, uFlat: { value: flat ? 1 : 0 } }));
      m.position.set(x, y, z); m.scale.set(rx, ry, 1); m.renderOrder = -1; m.frustumCulled = false; sky.add(m);
    };
    disc(0, 66, -420, 176, 150, p.ice, night ? 0.24 : 0.2);
    disc(0, -26, -410, 172, 70, night ? p.mid : p.deep, night ? 0.55 : 0.3);
    disc(city.moon[0], city.moon[1], -400, 31, 31, s.art === "pagoda" || s.art === "dome" ? "#ffd885" : p.line, night ? 0.32 : 0.45, true);
    for (const q of city.stars) if (!q.cross || night) disc(q.x - VIEW.cx, VIEW.cy - q.y, -405, q.r, q.r, q.cross ? p.ice : night ? p.white : p.mid, q.o * 0.8, true);
    const scene = new Scene();
    scene.add(sky, island);
    return { key, scene, island, uniforms, anim: { lit: s.lit ? 1 : 0, fade: 1, pulse: 0, seen: s.pulse, to: { lit: 1, fade: 1 } } };
  }
  private drop(b: Built): void {
    b.scene.traverse((o) => { if (o instanceof Mesh || o instanceof Points || o instanceof LineSegments) { o.geometry.dispose(); (o.material as ShaderMaterial).dispose(); } });
  }
}
