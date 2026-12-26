import { useQuery } from "@tanstack/react-query";
import { useCallback, useState } from "react";
import type { Api, Job, RunDetail } from "../model/api";
import { listWords, plural } from "../model/format";
import { Choose, Empty, Loading, Panel, Trouble, useSource } from "../research/parts";
import { term } from "../research/terms";
import { ApiError } from "../sources/studio";
import { jsonFile, Upload } from "./New";
import { JobPanel, OPERATION, phaseWord, useAction } from "./work";

const NAMES: Record<string, string> = { logical_observations: "Results needed", independent_observations: "Measured separately", shared_observations: "Reused from a shared result", analytic_cells: "Calculated", reader_attempts: "Reader attempts", retrieval_calls: "Searches", external_calls: "Outside calls", charged_cost_usd_upper_bound: "Cost, at most (US dollars)", unknown_cost_attempts: "Attempts with unknown cost" };
const words = (k: string) => { if (NAMES[k]) return NAMES[k]; const t = k.replaceAll("_", " "); return t.charAt(0).toUpperCase() + t.slice(1); };
const plain = (v: unknown): string => (v === null || v === undefined ? "Not reported" : typeof v === "object" ? Object.entries(v).map(([k, x]) => `${k.replaceAll("_", " ")} ${plain(x)}`).join(", ") || "None" : typeof v === "boolean" ? (v ? "Yes" : "No") : String(v));
const Facts = ({ of }: { of: Record<string, unknown> }) => <dl className="facts">{Object.entries(of).map(([k, v]) => <div key={k}><dt>{words(k)}</dt><dd>{plain(v)}</dd></div>)}</dl>;

export function RunPage({ handle, caps, onStudy }: { handle: string; caps: Api["Capabilities"]; onStudy: (a: string) => void }) {
  const source = useSource();
  const q = useQuery({ queryKey: ["run", handle], queryFn: ({ signal }) => source.run(handle, signal) });
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => source.call("JobList", "GET", "/jobs", { signal }) });
  const [job, setJob] = useState<string | null>(null);
  const start = useCallback((a: Api["Accepted"]) => { setJob(a.job); window.scrollTo({ top: 0 }); }, []);
  if (q.isPending) return <Loading what="the run" />;
  if (q.error) return <><h1>This run cannot be opened</h1><Trouble error={q.error} onRetry={() => void q.refetch()} /></>;
  const r = q.data, mine = (jobs.data?.jobs ?? []).filter((j) => j.run === handle), open = job ?? mine.find((j) => !j.terminal)?.job ?? null;
  return (
    <>
      <h1>{r.label}</h1>
      <p className="caption">{term(r.status)} · {r.created ? new Date(r.created * 1000).toLocaleString() : "Date unknown"} · {r.evidence.map(term).join(", ")}{r.origin === "registered" && " · In a folder the studio never changes"}</p>
      {r.problem && <Trouble error={new ApiError(200, r.problem)} />}
      {open && <JobPanel key={open} id={open}>{(j) => <Result job={j} onStudy={onStudy} />}</JobPanel>}
      {!r.caseVerified && <p className="notice">The case for this run is not in a folder the studio knows, so its text stays hidden and it cannot be resumed.</p>}
      <Panel title="Results">
        {r.analyses.length === 0 ? <Empty>No analysis yet.{r.canAnalyze && " Make one below."}</Empty> : <ul className="choices">{r.analyses.map((a) => <li key={a.handle}><button type="button" onClick={() => onStudy(a.handle)}><b>{a.name === "default" ? "Main analysis" : a.name}</b><span className="caption">{a.partial ? "Partial" : "Complete"}{!a.persisted && ", not saved"}</span></button></li>)}</ul>}
      </Panel>
      {!caps.readOnly && r.writable && <>
        {r.canResume && <Resume run={r} caps={caps} onStart={start} />}
        {r.canAnalyze && <Analyze run={r} onStart={start} />}
        {r.canAnalyze && <Reweight run={r} onStart={start} />}
        {r.canRegrade && <Regrade run={r} onStart={start} />}
      </>}
      <Panel title="What it used" note="Shared results are counted once and reused.">
        <Facts of={{ results: r.observations, ...r.counts }} /><Facts of={r.accounting} />
        {r.limitReached && <p className="notice">This run stopped at one of its limits.</p>}
        {Object.keys(r.failures).length > 0 && <><h3>Failures</h3><Facts of={r.failures} /></>}
        <details><summary>Limits and environment</summary><Facts of={r.limits} /><Facts of={r.environment} /><p className="caption">Plan <code>{r.planDigest ?? "unknown"}</code></p></details></Panel>
      {mine.length > 0 && <Panel title="Work on this run"><ul className="plain">{mine.map((j) => <li key={j.job}>{OPERATION[j.operation] ?? j.operation}: {phaseWord(j.phase)} <span className="caption">{new Date(j.created * 1000).toLocaleString()}</span></li>)}</ul></Panel>}
    </>
  );
}
function Result({ job, onStudy }: { job: Job; onStudy: (a: string) => void }) {
  const r = job.resource;
  if (job.phase !== "succeeded" || !r) return null;
  if (r.kind === "analysis" && r.handle) return <>{job.operation === "reweight" && <p>Same measurements. 0 additional reader calls.</p>}<button type="button" className="primary" onClick={() => onStudy(r.handle!)}>Open the results</button></>;
  if (r.kind === "grades") return <><p>The new grades are saved beside the originals: {plain(r.detail?.grades)}.</p></>;
  return null;
}

type Act = { run: RunDetail; onStart: (a: Api["Accepted"]) => void };
function Resume({ run, caps, onStart }: Act & { caps: Api["Capabilities"] }) {
  const source = useSource(), [workers, setWorkers] = useState("1"), [again, setAgain] = useState(false), left = run.counts.uncertain ?? 0;
  const act = useAction((b, k) => source.start(`/runs/${run.handle}/resume`, b, k), onStart);
  return (
    <Panel title="Resume" note="Finished results are kept. Only what is missing runs.">
      <div className="row-tools"><Choose label="Run at the same time" value={workers} onChange={setWorkers} options={Array.from({ length: caps.limits.workers }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }))} />
        {left > 0 && <label className="check"><input type="checkbox" checked={again} onChange={(e) => setAgain(e.target.checked)} />Send {plural(left, "uncertain call")} again. Each may be charged twice.</label>}</div>
      {act.view}{!act.asking && <button type="button" className="primary" disabled={act.busy} onClick={() => void act.go({ expectedRevision: run.revision, workers: Number(workers), retryUncertain: again })}>Resume the run</button>}
    </Panel>
  );
}
function Analyze({ run, onStart }: Act) {
  const source = useSource(), whole = run.status === "complete", taken = run.analyses.filter((a) => a.persisted).map((a) => a.name);
  const [name, setName] = useState(whole ? (taken.includes("default") ? "second" : "default") : "partial"), [eps, setEps] = useState("0");
  const act = useAction((b, k) => source.start(`/runs/${run.handle}/analyses`, b, k), onStart);
  return (
    <Panel title={whole ? "Analyze" : "Analyze what is there"} note={whole ? "Uses the saved results. Nothing runs again." : "Some results are missing, so this is marked partial and names no winner that needs them."}>
      <form onSubmit={(e) => { e.preventDefault(); void act.go({ name, partial: !whole, epsilon: eps }); }}><div className="row-tools"><label className="choose"><span>Name</span><input required value={name} pattern="[A-Za-z][A-Za-z0-9_.\-]*" onChange={(e) => setName(e.target.value)} /></label><label className="choose"><span>Ignore differences up to</span><input value={eps} onChange={(e) => setEps(e.target.value)} /></label></div>
        {act.view}<button type="submit" disabled={act.busy}>Analyze</button></form>
    </Panel>
  );
}

function Reweight({ run, onStart }: Act) {
  const source = useSource(), base = run.analyses[0]?.handle ?? null;
  const study = useQuery({ queryKey: ["study", base], enabled: base !== null, queryFn: ({ signal }) => source.study(base!, signal) });
  const [name, setName] = useState("new_workload"), [law, setLaw] = useState("mine"), [file, setFile] = useState<Api["SourceView"] | null>(null), [counts, setCounts] = useState(false), [values, setValues] = useState<Record<string, string>>({}), [facts, setFacts] = useState({ source: "", window: "", mapping: "" });
  const tasks = study.data?.tasks.map((t) => t.id) ?? [], first = study.data?.laws[0]?.weights ?? {};
  const value = (t: string) => values[t] ?? (counts ? "0" : first[t] ?? "0");
  const act = useAction(async (b, k) => {
    let from = file;
    if (!from) {
      const row = counts ? { id: law, origin: "empirical", ...facts, counts: Object.fromEntries(tasks.map((t) => [t, Number(value(t))])) } : { id: law, origin: "authored", weights: Object.fromEntries(tasks.map((t) => [t, value(t).trim()])) };
      from = await source.upload("laws", jsonFile({ laws: [row] }), "workload.json");
    }
    if (from.problem && !counts) throw new ApiError(422, from.problem);
    const { name: called, normalizeCounts } = b as { name: string; normalizeCounts: boolean };
    return source.start(`/runs/${run.handle}/reweight`, { lawsSource: from.handle, name: called, normalizeCounts }, k);
  }, onStart);
  const total = counts ? tasks.reduce((n, t) => n + (Number(value(t)) || 0), 0) : null;
  return (
    <details className="panel"><summary>Change the workload</summary>
      <p className="caption">Ask how the same measurements look if other requests are more likely. Nothing runs again, and the original analysis stays.</p>
      <form onSubmit={(e) => { e.preventDefault(); void act.go({ name, normalizeCounts: counts, file: file?.handle, law, values: tasks.map(value), facts }); }}>
        <div className="row-tools"><label className="choose"><span>Name for the results</span><input required value={name} pattern="[A-Za-z][A-Za-z0-9_.\-]*" onChange={(e) => setName(e.target.value)} /></label><Upload kind="laws" label={file ? `Using ${file.label}` : "Open a workload file"} onDone={setFile} />{file && <button type="button" className="link" onClick={() => setFile(null)}>Type it instead</button>}
          <label className="check"><input type="checkbox" checked={counts} onChange={(e) => { setCounts(e.target.checked); setValues({}); }} />These are counts of past requests</label></div>
        {!file && (study.data ? <><label className="choose"><span>Workload name</span><input required value={law} onChange={(e) => setLaw(e.target.value)} /></label>
          {counts && <div className="row-tools">{([["source", "Where the counts come from"], ["window", "Period"], ["mapping", "How requests were matched"]] as const).map(([k, label]) => <label key={k} className="choose"><span>{label}</span><input required value={facts[k]} onChange={(e) => setFacts({ ...facts, [k]: e.target.value })} /></label>)}</div>}
          <div className="row-tools">{tasks.map((t) => <label key={t} className="choose"><span>{t}</span><input required inputMode={counts ? "numeric" : "text"} value={value(t)} onChange={(e) => setValues({ ...values, [t]: e.target.value })} /></label>)}</div>
          <p className="caption">{counts ? `${total} requests counted in all.` : "Use fractions. They must add up to exactly 1. A request with 0 stays visible."}</p></> : <p className="caption">Open a workload file, or analyze the run first to type weights here.</p>)}
        {act.view}<button type="submit" disabled={act.busy || (!file && !study.data)}>Apply the workload</button></form>
    </details>
  );
}
function Regrade({ run, onStart }: Act) {
  const source = useSource(), [pick, setPick] = useState("");
  const q = useQuery({ queryKey: ["cases"], queryFn: ({ signal }) => source.call("CaseList", "GET", "/cases", { signal }) });
  const act = useAction((b, k) => source.start(`/runs/${run.handle}/regrade`, b, k), onStart);
  const cases = q.data?.cases ?? [];
  return (
    <details className="panel"><summary>Grade the saved answers again</summary><p className="caption">Uses the answers this run kept, with another case's answer key. The original grades stay.</p>
      <Choose label="Answer key from" value={pick} onChange={setPick} options={[{ value: "", label: "Choose a case" }, ...cases.map((c) => ({ value: c.handle, label: `${c.label} (${listWords(c.laws.slice(0, 2))}) ${c.semanticDigest.slice(0, 6)}` }))]} />
      {act.view}<button type="button" disabled={!pick || act.busy} onClick={() => void act.go({ caseHandle: pick })}>Grade again</button></details>
  );
}
