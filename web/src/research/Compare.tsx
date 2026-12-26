import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Api, RunSummary, Study } from "../model/api";
import { plural } from "../model/format";
import { Choose, Empty, Loading, Panel, setLabel, Trouble, useSource, Value } from "./parts";
import { term } from "./terms";

export function useRuns() {
  const source = useSource();
  return useQuery({ queryKey: ["runs"], queryFn: async ({ signal }) => {
    const out: RunSummary[] = [];
    let cursor: string | null = null;
    do { const page: Api["RunList"] = await source.call("RunList", "GET", `/runs?limit=100${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`, { signal }); out.push(...page.runs); cursor = page.nextCursor; } while (cursor && out.length < 1000);
    return out;
  } });
}
const runName = (r: RunSummary) => `${r.label} · ${r.created ? new Date(r.created * 1000).toLocaleString() : r.handle.slice(3, 9)}`;
const pick = (rows: RunSummary[]) => [{ value: "", label: "Choose a run" }, ...rows.map((r) => ({ value: r.handle, label: runName(r) }))];

/** Two runs side by side. Every axis that differs is named, because a difference is not always the memory. */
export function Compare() {
  const source = useSource(), runs = useRuns();
  const [left, setLeft] = useState(""), [right, setRight] = useState(""), [strict, setStrict] = useState(false), [map, setMap] = useState("");
  const go = useMutation({ mutationFn: () => source.call("CompareView", "POST", "/compare", { body: { leftRun: left, rightRun: right, requireParity: strict, idMap: strict && map.trim() ? JSON.parse(map) as unknown : null } }) });
  if (runs.isPending) return <Loading what="your runs" />;
  if (runs.error) return <Trouble error={runs.error} />;
  const usable = runs.data.filter((r) => r.analyses.length > 0), v = go.data;
  return (
    <>
      <h1>Compare two runs</h1>
      {usable.length < 2 ? <Empty>You need two analyzed runs.</Empty> : <>
        <Panel title="Runs"><div className="row-tools"><Choose label="First" value={left} onChange={(x) => { go.reset(); setLeft(x); }} options={pick(usable)} /><Choose label="Second" value={right} onChange={(x) => { go.reset(); setRight(x); }} options={pick(usable)} />
          <label className="check"><input type="checkbox" checked={strict} onChange={(e) => { go.reset(); setStrict(e.target.checked); }} />Check that they measured exactly the same thing</label></div>
          {strict && <label className="choose"><span>Matching names, if they differ (JSON)</span><textarea rows={3} value={map} placeholder='{"memories": {"A": "m01"}, "tasks": {}}' onChange={(e) => setMap(e.target.value)} /></label>}
          {go.error && (go.error instanceof SyntaxError ? <p className="notice" role="alert">The matching names are not valid JSON.</p> : <Trouble error={go.error} />)}
          <button type="button" className="primary" disabled={!left || !right || left === right || go.isPending} onClick={() => go.mutate()}>Compare</button></Panel>
        {v && <Panel title="What differs" note={v.note}>
          {v.parity !== null && <p className={v.parity ? "" : "notice"} data-testid="parity">{v.parity ? "They measured the same thing." : `They did not measure the same thing. First difference: ${v.firstMismatch}.`}</p>}
          <p>{v.differingAxes.length ? `Different: ${v.differingAxes.map((a) => a.replaceAll("_", " ")).join(", ")}.` : "No setting differs."}{v.provenanceDiffers && " The cases also came from different sources."}</p>
          {v.bestValues.length > 0 && <div className="scroll" tabIndex={0} role="region" aria-label="Best scores"><table className="data"><thead><tr><th scope="col">Condition</th><th scope="col">Workload</th><th scope="col" className="number">First, best score</th><th scope="col" className="number">Second, best score</th><th scope="col">Best sets</th></tr></thead>
            <tbody>{v.bestValues.map((b) => <tr key={`${b.arm} ${b.law}`}><th scope="row">{b.arm}</th><td>{b.law}</td><td className="number"><Value m={b.left} /></td><td className="number"><Value m={b.right} /></td><td>{b.leftWinners.map(setLabel).join(", ") || "None"} / {b.rightWinners.map(setLabel).join(", ") || "None"}</td></tr>)}</tbody></table></div>}
        </Panel>}
        {left && right && left !== right && <Twins key={`${left}${right}`} left={usable.find((r) => r.handle === left)!} right={right} />}</>}
    </>
  );
}

function Twins({ left, right }: { left: RunSummary; right: string }) {
  const source = useSource();
  const s = useQuery({ queryKey: ["study", left.analyses[0]!.handle], queryFn: ({ signal }) => source.study(left.analyses[0]!.handle, signal) });
  const [arm, setArm] = useState(""), [initial, setInitial] = useState<string[] | null>(null);
  const go = useMutation({ mutationFn: (b: { arm: string; initial: readonly string[] }) => source.call("TwinView", "POST", "/twins", { body: { original: left.handle, changed: right, ...b } }) });
  if (!s.data) return null;
  const graded = s.data.arms.filter((a) => a.scoreKind === "graded_behavior"), at = arm || (graded[0]?.id ?? ""), kept = initial ?? s.data.initial.active;
  return (
    <details className="panel"><summary>One changed fact</summary><p className="caption">For two histories that differ in one fact. A request counts only if it is right in both, so a lucky fixed answer does not pass.</p>
      {graded.length === 0 ? <Empty>The first run has no graded answers.</Empty> : <><div className="row-tools"><Choose label="Condition" value={at} onChange={setArm} options={graded.map((a) => ({ value: a.id, label: a.id }))} /><Picks study={s.data} value={kept} onChange={setInitial} label="Keeping" /></div>
        {go.error && <Trouble error={go.error} />}<button type="button" disabled={go.isPending} onClick={() => go.mutate({ arm: at, initial: kept })}>Check both</button>
        {go.data && <table className="data"><thead><tr><th scope="col">Request</th><th scope="col">Answer changes</th><th scope="col">Right both times</th></tr></thead><tbody>{go.data.rows.map((r) => <tr key={r.task}><th scope="row">{r.task}</th><td>{r.changedAnswer ? "Yes" : "No"}</td><td>{r.bothCorrect ? "Yes" : "No"}</td></tr>)}</tbody></table>}</>}</details>
  );
}
function Picks({ study, value, onChange, label }: { study: Study; value: readonly string[]; onChange: (v: string[]) => void; label: string }) {
  return <fieldset className="picks"><legend>{label}</legend>{study.memories.map((m) => <label key={m.id} className="check"><input type="checkbox" checked={value.includes(m.id)} onChange={(e) => onChange(study.memories.map((x) => x.id).filter((i) => (i === m.id ? e.target.checked : value.includes(i))))} />{m.id}</label>)}</fieldset>;
}

/** One treatment against one baseline, over separate histories. */
export function Aggregate() {
  const source = useSource(), runs = useRuns();
  const [chosen, setChosen] = useState<string[]>([]), [law, setLaw] = useState(""), [arms, setArms] = useState({ treatment: "", baseline: "" }), [sets, setSets] = useState<{ treatment: string[]; baseline: string[] } | null>(null);
  const s = useQuery({ queryKey: ["study", chosen[0]], enabled: chosen.length > 0, queryFn: ({ signal }) => source.study(chosen[0]!, signal) });
  const go = useMutation({ mutationFn: (b: object) => source.call("AggregateView", "POST", "/aggregate", { body: b }) });
  if (runs.isPending) return <Loading what="your runs" />;
  if (runs.error) return <Trouble error={runs.error} />;
  const rows = runs.data.flatMap((r) => r.analyses.filter((a) => !a.partial).map((a) => ({ r, a }))), d = s.data, v = go.data;
  const at = d && { law: law || d.initial.law, treatment: arms.treatment || (d.arms.find((a) => a.baseline)?.id ?? d.initial.arm), baseline: arms.baseline || (d.arms.find((a) => a.baseline)?.baseline ?? d.initial.arm), t: sets?.treatment ?? d.initial.active, b: sets?.baseline ?? d.initial.active };
  const reset = () => go.reset();
  return (
    <>
      <h1>Combine separate histories</h1>
      <p>Average one change over several histories. Histories in the same group are averaged first, so a group counts once.</p>
      <Panel title="Histories">{rows.length === 0 ? <Empty>You have no complete analyses yet.</Empty> : <ul className="plain">{rows.map(({ r, a }) => <li key={a.handle}><label className="check"><input type="checkbox" checked={chosen.includes(a.handle)} onChange={(e) => { reset(); setChosen(e.target.checked ? [...chosen, a.handle] : chosen.filter((x) => x !== a.handle)); }} />{runName(r)}{a.name !== "default" && ` · ${a.name}`}</label></li>)}</ul>}</Panel>
      {d && at && <Panel title="The change"><Choose label="Workload" value={at.law} onChange={(x) => { reset(); setLaw(x); }} options={d.laws.map((w) => ({ value: w.id, label: w.id }))} />
        {(["treatment", "baseline"] as const).map((k) => <div key={k} className="row-tools"><Choose label={k === "treatment" ? "With" : "Against"} value={at[k]} onChange={(x) => { reset(); setArms({ ...arms, [k]: x }); }} options={d.arms.map((a) => ({ value: a.id, label: a.id }))} />
          <Picks study={d} label="Keeping" value={k === "treatment" ? at.t : at.b} onChange={(x) => { reset(); setSets({ treatment: at.t, baseline: at.b, [k]: x }); }} /></div>)}
        {go.error && <Trouble error={go.error} />}<button type="button" className="primary" disabled={go.isPending} onClick={() => go.mutate({ analysisHandles: chosen, law: at.law, treatment: { arm: at.treatment, active: at.t }, baseline: { arm: at.baseline, active: at.b } })}>Combine</button></Panel>}
      {v && <Panel title="Average change" note={`${v.population} ${v.weighting}`}>
        <dl className="figures" data-testid="aggregate"><div><dt>Average change</dt><dd><Value m={v.mean} sign /></dd></div><div><dt>Independent groups</dt><dd>{v.independentGroups}</dd></div><div><dt>Spread between groups</dt><dd><Value m={v.sd} /></dd></div><div><dt>Standard error</dt><dd><Value m={v.se} /></dd></div>{v.bootstrap && <div><dt>Bootstrap interval</dt><dd>{v.bootstrap.join(" to ")}</dd></div>}</dl>
        {v.notes.map((n) => <p key={n} className="caption">{n}</p>)}
        <table className="data"><thead><tr><th scope="col">History</th><th scope="col">Group</th><th scope="col">Split</th><th scope="col" className="number">Change</th></tr></thead><tbody>{v.histories.map((h, i) => <tr key={i}><th scope="row">{h.case}</th><td>{h.group}, {plural(v.histories.filter((x) => x.group === h.group).length, "history", "histories")}</td><td>{term(h.split)}</td><td className="number"><Value m={h.difference} sign /></td></tr>)}</tbody></table>
      </Panel>}
    </>
  );
}
