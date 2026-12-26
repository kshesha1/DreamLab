import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { Header } from "../app/Header";
import { Icon } from "../app/Icon";
import type { Preferences } from "../app/prefs";
import { listWords, plural, rational, signedInt, signedRational, toNumber } from "../model/format";
import { KyotoIndex, type FactState } from "../model/kyoto";
import { reduce, start, YAW, type Action, type Selection } from "../model/selection";
import { Stage, type ArtMode, type City } from "../scene/Stage";
import type { Link } from "../scene/Paths";
import { CreditBars, Rail, Score, Switch, type Chip } from "./controls";
import { Timeline, type Step } from "./timeline";

export const LOOKUP_HELP = "After each possible request, one missing fact can be recovered perfectly. This is simulated.";
const STATE_WORD: Record<FactState, string> = { covered: "Covered", recovered: "Recovered by lookup", missing: "Missing" };

export function kyotoHome(index: KyotoIndex): Selection {
  return { source: "kyoto", analysis: "kyoto", arm: "none", law: index.scene.law.id, active: index.order, focusTask: null, inspectedItem: null, lens: "overview", target: null, versus: null, diagnosticMode: false };
}

const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);

/** The public sentence for one committed state, built from verified statuses. */
export function statusLine(index: KyotoIndex, arm: string, active: readonly string[]): string {
  const { results } = index.state(arm, active);
  const recovered = results.filter((r) => r.state === "recovered").length;
  const lost = results.filter((r) => r.state === "missing").map((r) => index.task(r.task));
  const parts: string[] = [];
  if (recovered) parts.push(`${recovered} recovered by lookup.`);
  if (lost.length) {
    const gaps = lost.map((t) => t.pair.filter((i) => !active.includes(i)));
    const shared = index.canonical([...new Set(gaps.flat())]);
    const what = shared.length === 1 || lost.length === 1 ? listWords(shared.map((i) => `the ${lower(index.fact(i).label)}`)) : "facts they need";
    parts.push(`${listWords(lost.map((t) => t.label))} ${lost.length === 1 ? "is" : "are"} missing ${what}.`);
  }
  return parts.length ? parts.join(" ") : "Every next request has the facts it needs.";
}

export function guide(index: KyotoIndex, dispatch: (a: Action) => void): Step[] {
  const home = kyotoHome(index);
  return [
    { at: 0, run: () => { dispatch({ type: "choose", active: home.active, diagnostic: false }); dispatch({ type: "arm", id: "none" }); dispatch({ type: "overview" }); dispatch({ type: "inspect", id: null }); dispatch({ type: "emphasis", value: { kind: "item", id: "time" } }); } },
    { at: 1400, run: () => dispatch({ type: "toggle", id: "time" }) },
    { at: 3200, run: () => dispatch({ type: "emphasis", value: null }) },
    { at: 5000, run: () => dispatch({ type: "focus", task: "pickup" }) },
    { at: 9800, run: () => dispatch({ type: "arm", id: "one" }) },
    { at: 14300, run: () => dispatch({ type: "overview" }) },
    { at: 17600, run: () => undefined },
  ];
}

interface Props {
  index: KyotoIndex;
  prefs: Preferences;
  initial?: Partial<Selection>;
  art?: ArtMode;
  title: ReactNode;
  actions?: ReactNode;
  footer?: ReactNode;
  onSelection?: (s: Selection) => void;
}

export function Kyoto({ index, prefs, initial, art = "auto", title, actions, footer, onSelection }: Props) {
  const home = useMemo(() => kyotoHome(index), [index]);
  const [state, dispatch] = useReducer(reduce, null, () => ({ ...start({ ...home, ...initial }, index.order), home }));
  const { selection: s, presentation: p } = state;
  const [step, setStep] = useState(0);
  const [used, setUsed] = useState(Boolean(initial && Object.keys(initial).length));
  const [quote, setQuote] = useState(false);
  const [timeline] = useState(() => new Timeline((value, at) => { dispatch({ type: "playback", value }); setStep(at); }));
  const back = useRef<string | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const visible = () => (document.hidden ? timeline.pause() : timeline.resume());
    document.addEventListener("visibilitychange", visible);
    return () => { document.removeEventListener("visibilitychange", visible); timeline.cancel(); };
  }, [timeline]);
  useEffect(() => { onSelection?.(s); }, [s, onSelection]);

  /** Every user action first cancels whatever playback still had scheduled. */
  const act = useCallback((a: Action) => { timeline.cancel(); dispatch({ type: "emphasis", value: null }); setUsed(true); dispatch(a); }, [timeline]);
  const playing = p.playback !== "idle";
  const play = () => { setUsed(true); setQuote(false); timeline.play(guide(index, dispatch)); };

  const suggest = (task: string) => { const pair = index.task(task).pair; return pair.find((i) => !s.active.includes(i)) ?? pair[0]; };
  const open = (task: string) => {
    if (s.focusTask === task) { close(); return; }
    back.current = `city-${task}`;
    act({ type: "focus", task, suggest: suggest(task) });
    requestAnimationFrame(() => heading.current?.focus());
  };
  const close = useCallback(() => {
    const to = back.current ?? (s.focusTask && `city-${s.focusTask}`);
    act({ type: "overview" });
    requestAnimationFrame(() => { if (to) document.getElementById(to)?.focus(); });
  }, [act, s.focusTask]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (timeline.state !== "idle") { timeline.cancel(); return; }
      if (s.lens === "math") act({ type: "back" });
      else if (s.focusTask) close();
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [act, close, s.lens, s.focusTask, timeline]);

  const now = index.state(s.arm, s.active);
  const lookup = s.arm === "one";
  const line = statusLine(index, s.arm, s.active);
  const spot = p.emphasis;
  const cities = useMemo<City[]>(() => index.scene.tasks.map((t) => {
    const r = now.results.find((x) => x.task === t.id)!;
    const gaps = t.pair.filter((i) => !s.active.includes(i)).length;
    return { id: t.id, label: t.label, art: t.art, status: r.state, statusText: r.state === "missing" ? `Missing ${plural(gaps, "fact")}` : STATE_WORD[r.state], emphasis: spot?.kind === "item" && t.pair.includes(spot.id) };
  }), [index, now, s.active, spot]);
  const links: Link[] = index.scene.tasks.flatMap((t) => t.pair.map((item): Link => {
    const on = s.active.includes(item), r = now.results.find((x) => x.task === t.id)!;
    return { item, city: t.id, tone: index.order.indexOf(item), state: on ? "remembered" : r.state === "recovered" ? "recoverable" : "missing",
      strong: spot?.kind === "item" ? spot.id === item : spot?.kind === "task" ? spot.id === t.id : s.focusTask === t.id, quiet: s.focusTask !== null && s.focusTask !== t.id };
  }));
  const chips: Chip[] = index.scene.facts.map((f, i) => {
    const uses = index.scene.tasks.filter((t) => t.pair.includes(f.id)).map((t) => t.label);
    return { id: f.id, label: f.label, value: f.value, on: s.active.includes(f.id), tone: i, inspected: s.inspectedItem === f.id, note: `Used by ${listWords(uses)}.`, hint: !used && f.id === "time" ? "Try removing the time" : undefined };
  });
  const hover = (kind: "item" | "task") => (id: string | null) => { if (!playing) dispatch({ type: "emphasis", value: id ? { kind, id } : null }); };
  const effect = s.inspectedItem ? index.effect(s.arm, s.active, s.inspectedItem) : null;

  return (
    <div className="app" data-playback={p.playback} data-testid={`experiment-${p.playback}`}>
      <Header title={title} badge="Simulation" prefs={prefs} onReset={() => { act({ type: "reset" }); setUsed(false); setQuote(false); }}>{actions}</Header>
      <main id="main" className="main">
        <h1 className="sr-only">Which memories matter for the next request?</h1>
        <div className="controls">
          <Score value={now.covered} of={index.scene.tasks.length} label="Futures covered" status={line} tone={now.covered === 3 ? "covered" : "missing"} />
          <div className="control-actions">
            <Switch on={lookup} label="One lookup" help={LOOKUP_HELP} onChange={(on) => act({ type: "arm", id: on ? "one" : "none" })} />
            {playing
              ? <div className="playing" role="group" aria-label="Demo playback">
                  <span className="step" aria-hidden="true">{Math.min(step, 7)} of 7</span>
                  {prefs.still && <button type="button" onClick={() => timeline.next()}><Icon name="next" />Next step</button>}
                  <button type="button" className="primary" onClick={() => timeline.cancel()}><Icon name="stop" />Stop</button>
                </div>
              : <button type="button" className="primary" onClick={play}><Icon name="play" />{step >= 7 ? "Replay" : "Play demo"}</button>}
          </div>
        </div>
        <p className="sr-only" role="status" aria-atomic="true">{`${now.covered} of 3 futures covered. ${line}`}</p>

        <Stage cities={cities} links={links} focus={s.focusTask} yaw={p.yaw} light={prefs.light} still={prefs.still} art={art}
          onOpen={open} onHover={hover("task")} onYaw={(id, value) => dispatch({ type: "yaw", id, value: Number.isFinite(value) ? value : YAW.initial })} onDragStart={() => timeline.cancel()}
          inspector={s.focusTask && <Inspector index={index} s={s} heading={heading} onBack={close} onOpen={(task) => { back.current = `city-${task}`; act({ type: "focus", task, suggest: suggest(task) }); }} onLens={(lens) => act({ type: "lens", lens })} />}
          rail={<Rail chips={chips} onToggle={(id) => act({ type: "toggle", id })} onHover={hover("item")} />} />

        <div className="result" data-testid="result">
          {effect && !quote ? (
            <>
              <p className="effect"><strong>{index.fact(effect.row.item).label}</strong>
                <span>With <b>{effect.on.covered}/3</b></span><span>Without <b>{effect.off.covered}/3</b></span>
                <span className="delta" data-sign={Math.sign(effect.futures)}>{signedInt(effect.futures)} {Math.abs(effect.futures) === 1 ? "future" : "futures"}</span></p>
              <p className="caption">{effect.background.length ? `${listWords(effect.background.map((i) => index.fact(i).label))} held fixed.` : "Nothing else remembered."}
                {lookup && effect.futures === 0 && effect.on.covered === 3 && " Each request can recover the one missing fact."}</p>
              <button type="button" className="link" onClick={() => setQuote(true)}><Icon name="message" />Show original message</button>
            </>
          ) : (
            <>
              <blockquote><Icon name="message" />{index.scene.source}</blockquote>
              {effect && <button type="button" className="link" onClick={() => setQuote(false)}>Back to the result</button>}
            </>
          )}
        </div>
        <details className="measured"><summary>How this is measured</summary>
          <p>The message and requests are made up. A future counts as covered when the facts it needs are available. DreamLab measured all 8 combinations of the three facts, for 3 requests, with and without a lookup: 48 results in all.</p>
          <p>Each request is assumed to be equally likely ({rational(index.scene.law.weights[index.scene.tasks[0]!.id]!)} each). The three cities are alternatives after the same message, not a sequence. The lookup is an ideal one that never fails. No language model was tested.</p>
          <p className="fine">Condition: {lookup ? "one perfect lookup per request" : "no lookup"}. Engine {index.scene.engine}.</p>
        </details>
        {footer}
      </main>
    </div>
  );
}

interface InspectorProps { index: KyotoIndex; s: Selection; heading: React.RefObject<HTMLHeadingElement | null>; onBack: () => void; onOpen: (task: string) => void; onLens: (lens: "evidence" | "math") => void }

function Inspector({ index, s, heading, onBack, onOpen, onLens }: InspectorProps) {
  const tasks = index.scene.tasks, at = tasks.findIndex((t) => t.id === s.focusTask), task = tasks[at]!;
  const result = index.result(s.arm, s.active, task.id);
  const gaps = task.pair.filter((i) => !s.active.includes(i));
  const effect = s.inspectedItem ? index.effect(s.arm, s.active, s.inspectedItem) : null;
  const outcome = (x: { results: { task: string; state: FactState }[] }) => x.results.find((r) => r.task === task.id)!.state;
  const step = (d: number) => tasks[(at + d + tasks.length) % tasks.length]!.id;
  return (
    <section className="inspector" aria-labelledby="request" data-testid="inspector">
      <div className="inspector-nav">
        <button type="button" className="link" onClick={onBack}><Icon name="back" />All futures</button>
        <span className="position">Future {at + 1} of {tasks.length}</span>
        <button type="button" className="quiet" aria-label="Previous future" onClick={() => onOpen(step(-1))}><Icon name="back" /></button>
        <button type="button" className="quiet" aria-label="Next future" onClick={() => onOpen(step(1))}><Icon name="chevron" /></button>
      </div>
      <h2 id="request" tabIndex={-1} ref={heading}>{task.request}</h2>
      {s.lens === "math" ? <PairMath index={index} s={s} task={task.id} onLens={onLens} /> : (
        <>
          <ul className="needs">{task.pair.map((i) => {
            const f = index.fact(i), on = s.active.includes(i), state = on ? "available" : result.state === "recovered" ? "recoverable" : "missing";
            return <li key={i} data-state={state} className={`tone-${index.order.indexOf(i)}`}><span className="dot" aria-hidden="true" /><span><span className="chip-label">{f.label}</span><b>{f.value}</b></span>
              <span className="state"><Icon name={on ? "check" : state === "missing" ? "gap" : "search"} />{on ? "Available" : state === "missing" ? "Missing" : "Recoverable"}</span></li>;
          })}</ul>
          {s.arm === "one" && gaps.length > 1 && <p className="note">One lookup cannot recover both.</p>}
          {effect && <div className="outcome"><p className="caption">This request, comparing {lower(index.fact(effect.row.item).label)} kept or not. {effect.background.length ? `${listWords(effect.background.map((i) => index.fact(i).label))} held fixed.` : "Nothing else remembered."}</p>
            <dl><div data-state={outcome(effect.on)}><dt>With it</dt><dd>{STATE_WORD[outcome(effect.on)]}</dd></div><div data-state={outcome(effect.off)}><dt>Without it</dt><dd>{STATE_WORD[outcome(effect.off)]}</dd></div></dl>
            {!task.pair.includes(effect.row.item) && <p className="note">Unchanged. This request uses the {listWords(task.pair.map((i) => lower(index.fact(i).label)))}.</p>}</div>}
          <button type="button" onClick={() => onLens("math")}>Inspect the math</button>
        </>
      )}
    </section>
  );
}

function PairMath({ index, s, task, onLens }: { index: KyotoIndex; s: Selection; task: string; onLens: InspectorProps["onLens"] }) {
  const d = index.detail(s.arm, task), t = index.task(task), [a, b] = d.target;
  const here = JSON.stringify(d.target.filter((i) => s.active.includes(i)));
  const name = (ids: readonly string[]) => (ids.length === 0 ? "Neither" : ids.length === 2 ? "Both" : `${index.fact(ids[0]!).label} only`);
  const inter = d.interactions[0]!.value;
  const outside = index.order.filter((i) => !d.target.includes(i)).map((i) => index.fact(i).label);
  return (
    <div className="math" data-testid="math">
      <table className="operands"><caption>{t.label} score for each combination of the pair</caption><tbody>{d.operands.map((o) => {
        const on = JSON.stringify(o.initial) === here;
        return <tr key={o.initial.join()} aria-current={on || undefined}><th scope="row">{name(o.initial)}{on && <span className="here">Now</span>}</th><td className="number">{rational(o.value)}</td></tr>;
      })}</tbody></table>
      <dl className="interaction"><dt>Pair interaction</dt><dd data-testid="interaction">{signedRational(inter)}</dd></dl>
      <p>{toNumber(inter) > 0 ? "Both facts are needed, so they are worth more together than apart." : "Either fact is enough, because the lookup can recover the other. Together they add less."}</p>
      <CreditBars caption="Shapley credit: the pair's gain, shared fairly" rows={[a, b].map((i) => ({ id: i, label: index.fact(i).label, value: rational(d.shapley[i]!), amount: toNumber(d.shapley[i]!) }))} />
      <p className="caption">This looks at the pair alone. {listWords(outside)} is outside the calculation. Credit is not the effect of switching one chip off.</p>
      <button type="button" onClick={() => onLens("evidence")}><Icon name="back" />Back to evidence</button>
    </div>
  );
}
