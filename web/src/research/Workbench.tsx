import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type ReactNode } from "react";
import { Header, Menu, MotionToggle } from "../app/Header";
import { Icon } from "../app/Icon";
import type { Preferences } from "../app/prefs";
import { Rail, Score, type Chip } from "../experiment/controls";
import type { Api, ItemRow, Snapshot, Study } from "../model/api";
import { listWords, percent, plural, rational, toNumber } from "../model/format";
import { reduce, start, YAW, type Selection } from "../model/selection";
import { Stage, type City } from "../scene/Stage";
import type { Link } from "../scene/Paths";
import type { CityArt } from "../scene/types";
import { ApiError } from "../sources/studio";
import { Attribution } from "./Attribution";
import { Frontier } from "./Frontier";
import { EvidenceLists, Lineage } from "./Lineage";
import { MARK, Matrix } from "./Matrix";
import { cell, Choose, Dialog, Empty, Loading, Panel, SetTags, setLabel, Source, Trail, Trouble, useSource, useTable, Value } from "./parts";
import { Recovery } from "./Recovery";
import { Tables } from "./Tables";
import { amount, armNote, isBehavior, known, sameSet, scoreName, show, term } from "./terms";
import { Workloads } from "./Workloads";

const ART: readonly CityArt[] = ["spires", "dome", "terrace"];
const TABS = [["choice", "Choice"], ["together", "Facts together"], ["workloads", "Workloads"], ["lookup", "Lookup"], ["early", "Deciding early"], ["tables", "All measurements"]] as const;
type Tab = (typeof TABS)[number][0];

interface Props { handle: string; prefs: Preferences; onHome: () => void; onRun: (run: string) => void; actions?: (study: Study) => ReactNode }

export function Workbench(p: Props) {
  const source = useSource();
  const q = useQuery({ queryKey: ["study", p.handle], queryFn: ({ signal }) => source.study(p.handle, signal), refetchOnWindowFocus: true });
  if (q.error && !q.data) return <div className="app"><Header title={<span>Study</span>} prefs={p.prefs} /><main id="main" className="main prose"><h1>This study cannot be opened</h1><Trouble error={q.error} onRetry={() => void q.refetch()} /><button type="button" onClick={p.onHome}>Back to all studies</button></main></div>;
  if (!q.data) return <Loading what="the study" />;
  // A changed run gets a new revision, and with it a clean start from its own defaults.
  return <StudyView key={`${q.data.analysis} ${q.data.revision}`} study={q.data} {...p} onStale={() => void q.refetch()} />;
}

function StudyView({ study, prefs, onHome, onRun, actions, onStale }: Props & { study: Study; onStale: () => void }) {
  const source = useSource();
  const order = useMemo(() => study.memories.map((m) => m.id), [study]);
  const home = useMemo<Selection>(() => ({ source: "studio", analysis: study.analysis, arm: study.initial.arm, law: study.initial.law, active: study.initial.active, focusTask: null, inspectedItem: null, lens: "overview", target: null, versus: null, diagnosticMode: false }), [study]);
  const [{ selection: s, presentation }, dispatch] = useReducer(reduce, null, () => start(home, order));
  const [tab, setTab] = useState<Tab>("choice");
  const [layout, setLayout] = useState<"cities" | "matrix">(study.tasks.length <= 3 && order.length <= 6 ? "cities" : "matrix");
  const [pins, setPins] = useState<readonly string[]>(study.tasks.slice(0, 3).map((t) => t.id));
  const [cursor, setCursor] = useState<string | null>(null);
  const [swap, setSwap] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [trail, setTrail] = useState<string | null>(null);
  const [text, setText] = useState<Record<string, string>>({});
  const heading = useRef<HTMLHeadingElement>(null);

  // One request returns the score, tasks and effects of one selection, so they can never disagree.
  const q = useQuery({
    queryKey: ["snapshot", study.analysis, study.revision, s.arm, s.law, s.active, s.inspectedItem, s.focusTask, cursor],
    queryFn: async ({ signal }) => source.snapshot(s, cursor, signal), placeholderData: keepPreviousData,
  });
  const view = q.data;
  const stale = q.error instanceof ApiError && ["STALE_REVISION", "STALE_CURSOR", "HASH_MISMATCH"].includes(q.error.body.code);
  useEffect(() => { if (view && view.revision !== study.revision) onStale(); }, [view, study.revision, onStale]);

  const reveal = async () => {
    try {
      const [m, r] = await Promise.all([source.reveal(study.analysis, "memories", order.slice(0, 200)), source.reveal(study.analysis, "requests", study.tasks.slice(0, 200).map((t) => t.id))]);
      setText({ ...m.texts, ...r.texts });
    } catch (e) { setNotice(e instanceof ApiError ? e.message : "The text could not be shown."); }
  };
  const choose = (ids: readonly string[], inspect?: string) => { setSwap(null); setNotice(null); dispatch({ type: "choose", active: ids, ...(inspect ? { inspect } : {}) }); };
  const toggle = (id: string) => {
    const row = view?.items.find((r) => r.item === id);
    if (!row || q.isPlaceholderData) return;
    if (row.toggle && (row.toggle.eligible || s.diagnosticMode)) { choose(row.toggle.active, id); return; }
    dispatch({ type: "inspect", id });
    setSwap(id);
  };
  const inspect = (id: string) => { setSwap(null); dispatch({ type: "inspect", id: s.inspectedItem === id ? null : id }); };
  const back = useRef<string | null>(null);
  const openTask = (id: string) => {
    if (s.focusTask === id) { close(); return; }
    back.current = layout === "cities" ? `city-${id}` : `task-${id}`;
    dispatch({ type: "focus", task: id });
    requestAnimationFrame(() => heading.current?.focus());
  };
  const close = useCallback(() => { dispatch({ type: "overview" }); requestAnimationFrame(() => { if (back.current) document.getElementById(back.current)?.focus(); }); }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape" && !e.defaultPrevented && !document.querySelector("dialog[open]")) { if (swap) setSwap(null); else if (s.focusTask) close(); } };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [swap, s.focusTask, close]);

  const arm = study.arms.find((a) => a.id === s.arm)!;
  const flags = [study.synthetic && "Made-up example", study.partial && "Partial", !study.persisted && "Unsaved view", study.provisional && "Provisional requests", study.singleTask && "One request only"].filter((x): x is string => Boolean(x));
  const reset = () => { dispatch({ type: "reset" }); setTab("choice"); setSwap(null); setNotice(null); setCursor(null); };
  return (
    <Trail value={setTrail}><div className="app">
      <Header title={<span className="study">{study.label}{study.name !== "default" && ` · ${study.name}`}</span>} prefs={prefs} onReset={reset}>
        <Menu label="Study menu"><button type="button" className="quiet" onClick={onHome}>All studies</button><button type="button" className="quiet" onClick={() => onRun(study.run)}>Run details</button>
          {actions?.(study)}<MotionToggle prefs={prefs} /></Menu></Header>
      <main id="main" className="main studio">
        <h1 className="sr-only">{study.label}</h1>
        <div className="controls">
          {view ? <Summary study={study} view={view} busy={q.isPlaceholderData || q.isFetching} /> : <Loading what="the score" />}
          <div className="control-actions">
            <Choose label="Condition" value={s.arm} onChange={(id) => dispatch({ type: "arm", id })} options={study.arms.map((a) => ({ value: a.id, label: a.id }))} />
            <Choose label="Workload" value={s.law} onChange={(id) => dispatch({ type: "law", id })} options={study.laws.map((w) => ({ value: w.id, label: w.id }))} />
          </div>
        </div>
        <p className="caption context">{armNote(arm)} · {study.budget.mode === "exact" ? "keeps exactly" : "keeps at most"} {study.budget.unit === "items" ? plural(study.budget.limit, "memory", "memories") : `a cost of ${study.budget.limit}`} · {plural(study.tasks.length, "request")}
          {flags.map((f) => <span key={f} className="badge">{f}</span>)}</p>
        {study.partial && <p className="notice" role="note">Some planned results are missing. Scores that need them are left out, and no winner is named from them.</p>}
        {arm.aliasEmpty && <p className="notice" role="note">Search ignores the selected memories in this condition. Every set shares one result.</p>}
        {!known(arm.recovery) && <p className="notice" role="note">This condition uses a custom lookup, so its paths are not drawn.</p>}
        <nav className="tabs" aria-label="Views">{TABS.map(([id, label]) => <button key={id} type="button" aria-current={tab === id ? "page" : undefined} onClick={() => setTab(id)}>{label}</button>)}</nav>
        {q.error && !stale && <Trouble error={q.error}><button type="button" onClick={reset}>Back to the opening set</button></Trouble>}
        {stale && <Trouble error={q.error} onRetry={onStale} />}
        {notice && <p className="notice" role="alert">{notice}</p>}

        {tab === "choice" && view && <>
          <div className="row-tools view-tools">
            <span className="segments" role="group" aria-label="Layout"><button type="button" className="sort" aria-pressed={layout === "cities"} onClick={() => setLayout("cities")}>Cities</button><button type="button" className="sort" aria-pressed={layout === "matrix"} onClick={() => { setLayout("matrix"); }}>Matrix</button></span>
            {study.canReveal && (Object.keys(text).length ? <button type="button" className="link" onClick={() => setText({})}><Icon name="lock" />Hide text</button> : <button type="button" className="link" onClick={() => void reveal()}><Icon name="message" />Show text</button>)}
            <label className="check"><input type="checkbox" checked={s.diagnosticMode} onChange={(e) => { setSwap(null); dispatch({ type: "diagnostic", on: e.target.checked }); }} />Include sets that are not allowed choices</label>
          </div>
          {layout === "cities"
            ? <Cities study={study} view={view} s={s} text={text} pins={pins} onPins={setPins} yaw={presentation.yaw} prefs={prefs} onOpen={openTask} onToggle={toggle} onYaw={(id, value) => dispatch({ type: "yaw", id, value })} hovered={presentation.emphasis} onHover={(value) => dispatch({ type: "emphasis", value })}
                inspector={s.focusTask && <TaskPanel key={s.focusTask} study={study} view={view} s={s} text={text} heading={heading} onBack={close} onMath={() => setTab("together")} />} />
            : <><Matrix study={study} view={view} text={text} pinned={[]} onToggle={toggle} onInspect={inspect} onTask={openTask} onPage={setCursor} paged={cursor !== null} />{s.focusTask && <TaskPanel key={s.focusTask} study={study} view={view} s={s} text={text} heading={heading} onBack={close} onMath={() => setTab("together")} />}</>}
          {swap && <Swap study={study} row={view.items.find((r) => r.item === swap)!} active={view.active} onChoose={choose} onClose={() => setSwap(null)} />}
          <Effect study={study} view={view} />
          <SetBrowser study={study} s={s} view={view} onChoose={choose} />
        </>}
        {tab === "together" && <Attribution study={study} arm={s.arm} law={s.law} active={s.active} task={s.focusTask} onChoose={choose} />}
        {tab === "workloads" && <Workloads study={study} arm={s.arm} law={s.law} active={s.active} versus={s.versus} onPin={(ids) => dispatch({ type: "pin", ids })} onLaw={(id) => dispatch({ type: "law", id })} />}
        {tab === "lookup" && <Recovery key={s.arm} study={study} arm={s.arm} law={s.law} active={s.active} onTask={openTask} />}
        {tab === "early" && <Frontier study={study} arm={s.arm} law={s.law} />}
        {tab === "tables" && <Tables study={study} />}
        <Provenance study={study} arm={arm} />
      </main>
      {trail && <Lineage key={trail} study={study} handle={trail} onClose={() => setTrail(null)} />}
    </div></Trail>
  );
}

function Summary({ study, view, busy }: { study: Study; view: Snapshot; busy: boolean }) {
  const arm = study.arms.find((a) => a.id === view.arm)!;
  const place = !view.eligible ? "Not an allowed choice. Shown to explain other results." : view.winner ? `${term(view.estimateLabel)}${view.tieCount && view.tieCount > 1 ? `, tied with ${view.tieCount - 1} more` : ""}.` : "An allowed choice.";
  const status = <>Keeping {setLabel(view.active)}{study.budget.unit === "cost" && ` (cost ${view.cost})`}. {place}{view.replicateSe?.status === "complete" && ` Repeat error ${percent(view.replicateSe.decimal)}.`}</>;
  return (
    <div aria-busy={busy} className="summary" data-testid="summary">
      <Score value={<Value m={view.aggregate} lineage={view.lineageHandle} />} label={scoreName(arm)} status={status} />
      <p className="sr-only" role="status" aria-atomic="true">{busy ? "" : `${show(view.aggregate)}. Keeping ${setLabel(view.active)} in ${view.arm}.`}</p>
    </div>
  );
}

interface CityProps {
  study: Study; view: Snapshot; s: Selection; text: Record<string, string>; pins: readonly string[]; onPins: (ids: readonly string[]) => void; yaw: Readonly<Record<string, number>>; prefs: Preferences;
  onOpen: (id: string) => void; onToggle: (id: string) => void; onYaw: (id: string, v: number) => void; inspector: ReactNode; hovered: { kind: "item" | "task"; id: string } | null; onHover: (v: { kind: "item" | "task"; id: string } | null) => void;
}
/** The city view of any study. Paths are measured effects, never guesses about what a request needs. */
function Cities({ study, view, s, text, pins, onPins, yaw, prefs, onOpen, onToggle, onYaw, inspector, hovered, onHover }: CityProps) {
  const known = new Map(view.tasks.map((t) => [t.task, t]));
  if (view.focus) known.set(view.focus.task, view.focus);
  const shown = (s.focusTask && !pins.includes(s.focusTask) ? [s.focusTask, ...pins.slice(0, 2)] : pins).filter((id) => known.has(id));
  const cities: City[] = shown.map((id, i) => {
    const t = known.get(id)!, mark = MARK[t.presentation];
    return { id, label: id, art: ART[i % 3]!, status: mark.status, statusText: t.presentation === "behavior" || t.presentation === "fractional" ? `${show(t.score)} ${t.presentation === "behavior" ? "correct" : "covered"}` : mark.word, emphasis: hovered?.kind === "task" && hovered.id === id };
  });
  const order = study.memories.map((m) => m.id);
  const links: Link[] = order.length > 8 ? [] : view.items.flatMap((r, tone) => shown.flatMap((city): Link[] => {
    const v = amount(r.tasks[city] ?? { status: "unmeasured", reason: "" });
    if (v === null || v === 0) return [];
    return [{ item: r.item, city, tone, state: r.active ? "remembered" : "missing", strong: hovered?.kind === "item" ? hovered.id === r.item : hovered?.kind === "task" ? hovered.id === city : s.inspectedItem === r.item, quiet: s.focusTask !== null && s.focusTask !== city }];
  }));
  const chips: Chip[] = view.items.map((r, i) => ({
    id: r.item, label: text[r.item] ? r.item : study.budget.unit === "cost" ? `Cost ${study.memories[i]!.cost}` : "Memory", value: text[r.item] ?? r.item, on: r.active, tone: i, inspected: s.inspectedItem === r.item,
    note: r.toggle?.eligible || s.diagnosticMode ? `Changes the overall score by ${show(r.delta)}.` : "Choose a replacement to change this one.",
  }));
  return (
    <>
      {study.tasks.length > 3 && <div className="row-tools"><span className="caption">{shown.length} of {study.tasks.length} requests drawn. The score uses all {study.tasks.length}.</span>
        {[0, 1, 2].map((i) => <Choose key={i} label={`City ${i + 1}`} value={pins[i]!} onChange={(v) => onPins(pins.map((p, n) => (n === i ? v : p === v ? pins[i]! : p)))} options={[...known.keys()].map((t) => ({ value: t, label: t }))} />)}</div>}
      <Stage cities={cities} links={links} focus={s.focusTask} yaw={yaw} light={prefs.light} still={prefs.still} art="auto" onOpen={onOpen} onHover={(id) => onHover(id ? { kind: "task", id } : null)}
        onYaw={(id, v) => onYaw(id, Number.isFinite(v) ? v : YAW.initial)} onDragStart={() => undefined} inspector={inspector} rail={<Rail chips={chips} onToggle={onToggle} onHover={(id) => onHover(id ? { kind: "item", id } : null)} />} />
      <p className="caption centered">{links.length ? "A line means keeping that memory changes that request's measured score, with the others fixed. Dotted lines are memories not kept." : "No single memory changes these requests from here."}</p>
    </>
  );
}

function Swap({ study, row, active, onChoose, onClose }: { study: Study; row: ItemRow; active: readonly string[]; onChoose: (ids: readonly string[], inspect?: string) => void; onClose: () => void }) {
  const order = study.memories.map((m) => m.id), verb = row.active ? "without" : "with";
  const why = row.toggle ? `${row.active ? "Dropping" : "Adding"} only ${row.item} would not be an allowed choice, because this study keeps ${study.budget.mode === "exact" ? "exactly" : "at most"} ${study.budget.unit === "items" ? plural(study.budget.limit, "memory", "memories") : `a cost of ${study.budget.limit}`}.` : `${row.active ? "Dropping" : "Adding"} only ${row.item} was not measured.`;
  return (
    <Panel title={`Choose a set ${verb} ${row.item}`} note={why} actions={<button type="button" className="quiet" aria-label="Close" onClick={onClose}><Icon name="close" /></button>}>
      {row.replacements.length === 0 ? <Empty>No measured choice is {verb} {row.item}. A new plan could include one.</Empty> :
        <ul className="choices">{row.replacements.map((d) => <li key={d.active.join()}><button type="button" onClick={() => onChoose(d.active, row.item)}><SetTags ids={d.active} order={order} /><span className="caption">{swapWords(active, d.active)}{study.budget.unit === "cost" && ` · cost ${d.cost}`}</span></button></li>)}</ul>}
    </Panel>
  );
}
function swapWords(from: readonly string[], to: readonly string[]) {
  const out = from.filter((i) => !to.includes(i)), into = to.filter((i) => !from.includes(i));
  return [out.length && `drop ${listWords(out)}`, into.length && `add ${listWords(into)}`].filter(Boolean).join(", ");
}

function Effect({ study, view }: { study: Study; view: Snapshot }) {
  const i = view.impact, order = study.memories.map((m) => m.id);
  if (!i) return view.warnings.filter((w) => w.startsWith("The effect")).map((w) => <p key={w} className="notice" role="note">{w}</p>);
  return (
    <Panel title={`What does ${i.item} change?`} note={<>Kept the same: {i.background.length ? <SetTags ids={i.background} order={order} /> : "nothing else"}</>}>
      <dl className="figures" data-testid="impact"><div><dt>With {i.item}{!i.withEligible && " (not an allowed choice)"}</dt><dd><Value m={i.with} /></dd></div><div><dt>Without {i.item}{!i.withoutEligible && " (not an allowed choice)"}</dt><dd><Value m={i.without} /></dd></div>
        <div><dt>Change</dt><dd><Value m={i.delta} lineage={i.lineageHandle} sign /></dd></div>{study.budget.unit === "cost" && <div><dt>Added cost</dt><dd>{i.addedCost}</dd></div>}</dl>
      {i.massPositive !== null && i.massZero !== null && i.massNegative !== null && <p className="caption">Weighted by request: helps {percent(i.massPositive)}, no change {percent(i.massZero)}, hurts {percent(i.massNegative)}.{i.taskVariance?.status === "complete" && ` Variance across requests ${show(i.taskVariance)}.`}</p>}
      {i.delta.status === "complete" && toNumber(i.delta.decimal) === 0 && <p className="caption">No change here does not mean the memory is unrelated. Another kept memory or a lookup may already cover it.</p>}
    </Panel>
  );
}

function TaskPanel({ study, view, s, text, heading, onBack, onMath }: { study: Study; view: Snapshot; s: Selection; text: Record<string, string>; heading: React.RefObject<HTMLHeadingElement | null>; onBack: () => void; onMath: () => void }) {
  const source = useSource();
  const t = view.focus, order = study.memories.map((m) => m.id), arm = study.arms.find((a) => a.id === view.arm)!;
  const looked = !["none", "ideal_one", "ideal_all"].includes(arm.recovery), task = s.focusTask!;
  const target = arm.aliasEmpty ? [] : view.active.filter((i) => !study.background.includes(i));
  const q = useQuery({ queryKey: ["explain", study.analysis, study.revision, view.arm, target, { kind: "task", id: task }, null], enabled: looked, retry: false, queryFn: ({ signal }) => source.explain(study.analysis, view.arm, target, { kind: "task", id: task }, null, signal) });
  const operand = q.data?.operands.find((o) => sameSet(o.initial, arm.aliasEmpty ? [] : view.active));
  const near = t ? view.items.filter((r) => { const v = amount(r.tasks[t.task] ?? { status: "unmeasured", reason: "" }); return v !== null && v !== 0; }) : [];
  return (
    <section className="inspector" aria-labelledby="request" data-testid="inspector">
      <div className="inspector-nav"><button type="button" className="link" onClick={onBack}><Icon name="back" />All requests</button></div>
      <h2 id="request" tabIndex={-1} ref={heading}>{text[task] ?? task}</h2>
      {!t || t.task !== task ? <Loading what="this request" /> : <>
        <p className="task-score" data-status={MARK[t.presentation].status}><span className="status"><Icon name={MARK[t.presentation].icon} />{MARK[t.presentation].word}</span> <Value m={t.score} lineage={t.lineageHandle} /></p>
        <p className="caption">Weight {rational(t.weight)}{toNumber(t.weight) === 0 && ", so it does not count toward the score"} · {term(t.verification)}{t.planned !== null && ` · ${t.observed ?? 0} of ${plural(t.planned, "result")}`}{t.aliasOfEmpty && " · shared by every set"}</p>
        {near.length > 0 ? <ul className="needs">{near.map((r) => <li key={r.item} className={`tone-${order.indexOf(r.item) % 8}`}><span className="dot" aria-hidden="true" /><span><b>{r.item}</b><span className="chip-label">{text[r.item] ?? (r.active ? "Kept" : "Not kept")}</span></span><span className="state"><Value m={r.tasks[t.task]!} sign /></span></li>)}</ul>
          : <p className="note">No single memory changes this request from here.</p>}
        {looked && (q.isPending ? <Loading what="the search" /> : operand?.example ? <div data-testid="example-trace"><p><strong>Example search</strong>{operand.trials !== null && operand.trials > 1 && <span className="caption"> one of {operand.trials} trials</span>}</p><EvidenceLists e={operand.example} order={order} /></div> : <p className="caption">No search record is available for this set.</p>)}
        {!isBehavior(arm) && arm.recovery.startsWith("ideal") && <p className="caption">This lookup is calculated, so there is no search to show.</p>}
        {!arm.aliasEmpty && view.active.length > 0 && <button type="button" onClick={onMath}>Inspect the math</button>}
      </>}
    </section>
  );
}

/** Searchable list of measured sets: the fallback when a one-step change is not possible. */
function SetBrowser({ study, s, view, onChoose }: { study: Study; s: Selection; view: Snapshot; onChoose: (ids: readonly string[]) => void }) {
  const [open, setOpen] = useState(false), [item, setItem] = useState(""), [sort, setSort] = useState("source"), [pages, setPages] = useState<(string | null)[]>([null]);
  const order = study.memories.map((m) => m.id);
  const filters = [{ column: "arm", value: s.arm }, { column: "law", value: s.law }, ...(s.diagnosticMode ? [] : [{ column: "eligible", value: true }]), ...(item ? [{ column: "set", op: "contains" as const, value: item }] : [])];
  const q = useTable(study, "sets", filters, { enabled: open, limit: 50, cursor: pages[pages.length - 1] ?? null, sort: sort === "source" ? null : { column: sort, descending: sort === "score" } });
  return (
    <details className="panel" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}><summary>Browse {s.diagnosticMode ? `all ${study.decisions + study.diagnostics} measured sets` : `the ${plural(study.decisions, "allowed set")}`}</summary>
      <div className="row-tools"><Choose label="Includes" value={item} onChange={(v) => { setPages([null]); setItem(v); }} options={[{ value: "", label: "Any memory" }, ...order.map((i) => ({ value: i, label: i }))]} /><Choose label="Sort by" value={sort} onChange={(v) => { setPages([null]); setSort(v); }} options={[{ value: "source", label: "Order in history" }, { value: "score", label: "Score" }, { value: "cost", label: "Cost" }]} /></div>
      {!open ? null : q.error ? <Trouble error={q.error} onRetry={() => setPages([null])} /> : !q.data ? <Loading what="the sets" /> : <>
        <div className="scroll tall" tabIndex={0} role="region" aria-label="Measured sets"><table className="data"><thead><tr><th scope="col">Memories</th><th scope="col" className="number">Cost</th><th scope="col" className="number">Score</th><th scope="col">Status</th><th scope="col"><span className="sr-only">Choose</span></th></tr></thead>
          <tbody>{q.data.rows.map((r) => { const ids = cell.set(r.values.set), here = sameSet(ids, view.active); return <tr key={ids.join()} aria-current={here || undefined}><td><SetTags ids={ids} order={order} /></td><td className="number">{String(r.values.cost)}</td><td className="number"><Value m={cell.metric(r.values.score)} lineage={r.lineageHandle} /></td>
            <td>{r.values.eligible ? (r.values.winner ? term(cell.text(r.values.label)) : "Allowed") : "Not an allowed choice"}</td><td>{here ? <span className="caption">Showing</span> : <button type="button" className="link" aria-label={`Show ${setLabel(ids)}`} onClick={() => onChoose(ids)}>Show</button>}</td></tr>; })}</tbody></table></div>
        <div className="pager"><span className="caption">{plural(q.data.total, "set")}</span>{pages.length > 1 && <button type="button" onClick={() => setPages(pages.slice(0, -1))}>Previous</button>}{q.data.nextCursor && <button type="button" onClick={() => setPages([...pages, q.data.nextCursor])}>Next</button>}</div></>}
    </details>
  );
}

function Provenance({ study, arm }: { study: Study; arm: Api["ArmRef"] }) {
  const law = study.laws.map((w) => `${w.id} (${term(w.origin).toLowerCase()}${w.denominator ? `, ${w.denominator} counted` : ""})`).join(", ");
  const rows: [string, ReactNode][] = [["How it opened", study.initial.reason], ["Design", `${term(study.mode)}, ${plural(study.decisions, "allowed set")} and ${plural(study.diagnostics, "other set")}`], ["Reader", `${arm.reader}, ${term(arm.evidenceType).toLowerCase()}${arm.deterministic ? ", same answer every time" : ""}`], ["Repeats", `${arm.repeats}, in ${plural(arm.blocks, "order")}`],
    ["Space after lookup", String(arm.finalLimit)], ["Workloads", law], ["Requests", [...new Set(study.tasks.map((t) => term(t.verification)))].join(", ")], ["Order of memories", study.ordering === "source" ? "As in the history" : "Balanced across orders"], ["Calls to build the case", study.constructionCalls], ["Seed", study.seed], ["Plan", <code key="p">{study.planDigest.slice(0, 16)}</code>], ["Engine", `DreamLab ${study.engine}, SQLite ${study.sqlite}`]];
  return (
    <details className="measured"><summary>How this was measured</summary><dl className="facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
      {study.warnings.length > 0 && <ul className="warnings">{study.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      <p>{arm.evidenceType === "model_reader" ? "These are answers from one model with one setup. They do not describe other models." : "No language model was tested in this condition."}</p></details>
  );
}
export { Dialog, Source };
