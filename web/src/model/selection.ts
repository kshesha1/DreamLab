export type Id = string;
export type Lens = "overview" | "evidence" | "math" | "matrix";

export interface Selection {
  source: "kyoto" | "studio";
  analysis: Id;
  arm: Id;
  law: Id;
  active: readonly Id[];
  focusTask: Id | null;
  inspectedItem: Id | null;
  lens: Lens;
  target: readonly Id[] | null;
  versus: readonly Id[] | null;
  diagnosticMode: boolean;
}

export interface Presentation {
  yaw: Readonly<Record<Id, number>>;
  emphasis: { kind: "item" | "task"; id: Id } | null;
  playback: "idle" | "playing" | "paused";
  generation: number;
}

export interface State {
  home: Selection;
  /** Source order from the engine. All sets are kept in this order. */
  order: readonly Id[];
  selection: Selection;
  presentation: Presentation;
  /** The last eligible set, restored when diagnostic inspection closes. */
  eligible: readonly Id[];
}

export type Action =
  | { type: "open"; selection: Selection; order: readonly Id[] }
  | { type: "toggle"; id: Id }
  | { type: "choose"; active: readonly Id[]; inspect?: Id; diagnostic?: boolean }
  | { type: "inspect"; id: Id | null }
  | { type: "focus"; task: Id; suggest?: Id }
  | { type: "arm"; id: Id }
  | { type: "law"; id: Id }
  | { type: "lens"; lens: Lens }
  | { type: "target"; ids: readonly Id[] | null }
  | { type: "pin"; ids: readonly Id[] | null }
  | { type: "diagnostic"; on: boolean }
  | { type: "back" }
  | { type: "overview" }
  | { type: "reset" }
  | { type: "yaw"; id: Id; value: number }
  | { type: "emphasis"; value: Presentation["emphasis"] }
  | { type: "playback"; value: Presentation["playback"] };

export const YAW = { initial: 25, min: 8, max: 50, perPixel: 0.22, key: 5 } as const;
export const clampYaw = (v: number): number => Math.min(YAW.max, Math.max(YAW.min, v));

const calm: Presentation = { yaw: {}, emphasis: null, playback: "idle", generation: 0 };

export function start(selection: Selection, order: readonly Id[]): State {
  return { home: selection, order, selection, presentation: calm, eligible: selection.active };
}

export function canonical(order: readonly Id[], ids: Iterable<Id>): Id[] {
  const s = new Set(ids);
  const out = order.filter((i) => s.has(i));
  if (out.length !== s.size) throw new Error("unknown memory in a selection");
  return out;
}

export function reduce(state: State, a: Action): State {
  const { selection: s, presentation: p } = state;
  // The generation moves with every change of meaning, so a late response can be recognised and dropped.
  const next = (change: Partial<Selection>, rest: Partial<State> = {}): State => ({
    ...state, ...rest, selection: { ...s, ...change }, presentation: { ...p, generation: p.generation + 1 },
  });
  const show = (change: Partial<Presentation>): State => ({ ...state, presentation: { ...p, ...change } });
  switch (a.type) {
    case "open":
      return { ...start(a.selection, a.order), presentation: { ...calm, generation: p.generation + 1 } };
    case "toggle": {
      const active = s.active.includes(a.id) ? s.active.filter((i) => i !== a.id) : canonical(state.order, [...s.active, a.id]);
      return next({ active, inspectedItem: a.id }, s.diagnosticMode ? {} : { eligible: active });
    }
    case "choose": {
      const active = canonical(state.order, a.active);
      return next(
        { active, inspectedItem: a.inspect ?? s.inspectedItem, diagnosticMode: a.diagnostic ?? s.diagnosticMode },
        a.diagnostic ?? s.diagnosticMode ? {} : { eligible: active },
      );
    }
    case "inspect": return next({ inspectedItem: a.id });
    case "focus":
      return next({ focusTask: a.task, lens: s.lens === "math" ? "math" : "evidence", inspectedItem: s.inspectedItem ?? a.suggest ?? null });
    case "arm": return next({ arm: a.id });
    case "law": return next({ law: a.id });
    case "lens": return next({ lens: a.lens });
    case "target": return next({ target: a.ids && canonical(state.order, a.ids) });
    case "pin": return next({ versus: a.ids && canonical(state.order, a.ids) });
    case "diagnostic": return a.on ? next({ diagnosticMode: true }) : next({ diagnosticMode: false, active: state.eligible });
    case "back": return s.lens === "math" ? next({ lens: "evidence" }) : next({ lens: "overview", focusTask: null });
    case "overview": return next({ lens: "overview", focusTask: null });
    case "reset":
      return { ...next({ ...state.home }, { eligible: state.home.active }), presentation: { ...calm, generation: p.generation + 1 } };
    case "yaw": return show({ yaw: { ...p.yaw, [a.id]: clampYaw(a.value) } });
    case "emphasis": return show({ emphasis: a.value });
    case "playback": return show({ playback: a.value });
  }
}
