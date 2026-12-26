import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from "@tanstack/react-query";
import { Component, StrictMode, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Kyoto } from "../experiment/Kyoto";
import type { Api, RunSummary } from "../model/api";
import type { KyotoIndex } from "../model/kyoto";
import { plural } from "../model/format";
import { Aggregate, Compare, useRuns } from "../research/Compare";
import { Empty, Loading, Panel, Source, Trouble, useSource } from "../research/parts";
import { term } from "../research/terms";
import { Workbench } from "../research/Workbench";
import { New } from "../setup/New";
import { RunPage } from "../setup/RunPage";
import { StudyFiles } from "../setup/StudyFiles";
import { JobPanel, OPERATION, phaseWord, useAction } from "../setup/work";
import { loadKyoto } from "../sources/kyoto";
import { ApiError, StudioSource } from "../sources/studio";
import { Header, Menu, MotionToggle } from "./Header";
import { usePreferences, type Preferences } from "./prefs";
import "./app.css";
import "./studio.css";

const source = new StudioSource();
// Results change only when a run changes, and every key carries its revision. Nothing is kept outside memory.
const client = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, gcTime: 300_000, refetchOnWindowFocus: false, retry: (n, e) => n < 2 && e instanceof ApiError && e.status === 0 } } });

class Guard extends Component<{ children: ReactNode }, { bad: boolean }> {
  override state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  override render() { return this.state.bad ? <main className="blocked" role="alert"><p>This page ran into a problem. Your runs are safe.</p><button type="button" className="primary" onClick={() => { location.hash = "#/"; location.reload(); }}>Open all studies</button></main> : this.props.children; }
}

const go = (path: string) => { location.hash = `#/${path}`; };
const useHash = () => useSyncExternalStore((f) => { window.addEventListener("hashchange", f); return () => window.removeEventListener("hashchange", f); }, () => location.hash);

function App() {
  const prefs = usePreferences();
  const [state, setState] = useState<"opening" | "ready" | { error: unknown }>("opening");
  useEffect(() => { ready.then(() => setState("ready"), (error: unknown) => setState({ error })); }, []);
  if (state === "opening") return <p className="loading" role="status">Opening the studio</p>;
  if (state !== "ready") return <main className="blocked"><h1>Open the studio from its link</h1><p>Each start of dreamlab-studio prints a private link that works once. Open that link in this browser.</p>{state.error instanceof ApiError && state.error.status !== 401 && <Trouble error={state.error} />}<p className="caption">No link? Stop dreamlab-studio and start it again.</p></main>;
  return <Routes prefs={prefs} />;
}

function Routes({ prefs }: { prefs: Preferences }) {
  const caps = useQuery({ queryKey: ["capabilities"], staleTime: Infinity, queryFn: ({ signal }) => source.call("Capabilities", "GET", "/capabilities", { signal }) });
  const [, page = "", id = ""] = useHash().split("/");
  useEffect(() => { window.scrollTo({ top: 0 }); }, [page, id]);
  if (caps.error) return <main className="blocked"><Trouble error={caps.error} onRetry={() => void caps.refetch()} /></main>;
  if (!caps.data) return <p className="loading" role="status">Opening the studio</p>;
  const c = caps.data, study = (a: string) => go(`study/${a}`), run = (r: string) => go(`run/${r}`);
  if (page === "kyoto") return <KyotoPage prefs={prefs} />;
  if (page === "study") return <Workbench key={id} handle={id} prefs={prefs} onHome={() => go("")} onRun={run} actions={(s) => <StudyFiles study={s} canExport={c.canExport} />} />;
  const body = page === "new" ? <New caps={c} onRun={run} onStudy={study} /> : page === "run" ? <RunPage key={id} handle={id} caps={c} onStudy={study} /> : page === "compare" ? <Compare /> : page === "aggregate" ? <Aggregate /> : <Home caps={c} />;
  const at = ["new", "compare", "aggregate"].includes(page) ? page : "";
  return (
    <div className="app"><Header title={<span className="study">Studio</span>} badge={c.readOnly ? "Read only" : undefined} prefs={prefs}><Menu label="Studio menu"><MotionToggle prefs={prefs} /></Menu></Header>
      <main id="main" className="main studio pages"><nav className="tabs" aria-label="Studio">{([["", "Studies"], ["new", "New experiment"], ["compare", "Compare"], ["aggregate", "Combine"]] as const).map(([to, label]) => <a key={to} href={`#/${to}`} aria-current={at === to && (to !== "" || page !== "run") ? "page" : undefined}>{label}</a>)}</nav>
        {body}<footer className="caption">DreamLab {c.engine} · SQLite {c.sqlite} · {c.remoteEnabled ? "Outside providers are allowed, with your confirmation each time" : "Runs on this computer only"}{!c.fts5 && " · Search is unavailable in this SQLite, so conditions that search cannot run"}</footer></main></div>
  );
}

function KyotoPage({ prefs }: { prefs: Preferences }) {
  const [index, setIndex] = useState<KyotoIndex | null>(null), [bad, setBad] = useState(false);
  useEffect(() => { const stop = new AbortController(); loadKyoto(stop.signal).then(setIndex, () => { if (!stop.signal.aborted) setBad(true); }); return () => stop.abort(); }, []);
  if (bad) return <main className="blocked" role="alert"><p>The demo results could not be verified.</p><button type="button" onClick={() => go("")}>All studies</button></main>;
  if (!index) return <p className="loading" role="status">Loading the experiment</p>;
  return <Kyoto index={index} prefs={prefs} title={<span className="study">Kyoto arrival</span>} actions={<Menu label="Study menu"><button type="button" className="quiet" onClick={() => go("")}>All studies</button><MotionToggle prefs={prefs} /></Menu>} />;
}

function Home({ caps }: { caps: Api["Capabilities"] }) {
  const runs = useRuns(), api = useSource(), keep = useQueryClient();
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: ({ signal }) => api.call("JobList", "GET", "/jobs", { signal }) });
  const [scan, setScan] = useState<string | null>(null);
  const act = useAction((b, k) => api.start("/catalog/rescan", b, k), (a) => setScan(a.job));
  const open = (jobs.data?.jobs ?? []).filter((j) => !j.terminal && j.job !== scan);
  return (
    <>
      <h1>Studies</h1>
      {open.map((j) => <JobPanel key={j.job} id={j.job}>{(x) => x.run && <button type="button" onClick={() => go(`run/${x.run}`)}>Open the run</button>}</JobPanel>)}
      <div className="cards"><a className="card" href="#/kyoto"><b>Kyoto arrival</b><span className="caption">A short made-up story. Remove a memory and watch which futures go dark.</span></a>
        {caps.canCreate && <a className="card" href="#/new"><b>New experiment</b><span className="caption">Start from an example, a case file or a conversation.</span></a>}</div>
      <Panel title="Your runs" actions={<button type="button" disabled={act.busy} onClick={() => void act.go({})}>Look for new runs</button>}>
        {act.view}{scan && <JobPanel key={scan} id={scan} onDone={() => { setScan(null); void keep.invalidateQueries({ queryKey: ["runs"] }); }} />}
        {runs.isPending ? <Loading what="your runs" /> : runs.error ? <Trouble error={runs.error} onRetry={() => void runs.refetch()} /> : runs.data.length === 0 ? <Empty>No runs yet. Create an experiment, or start the studio with <code>--runs-root</code> to open runs you already have.</Empty> : <ul className="runs">{runs.data.map((r) => <RunRow key={r.handle} r={r} />)}</ul>}
      </Panel>
      {(jobs.data?.jobs.length ?? 0) > 0 && <details className="panel"><summary>Recent work</summary><ul className="plain">{jobs.data!.jobs.map((j) => <li key={j.job}>{OPERATION[j.operation] ?? j.operation}: {phaseWord(j.phase)} <span className="caption">{new Date(j.created * 1000).toLocaleString()}</span>{j.run && <> <a href={`#/run/${j.run}`}>Open the run</a></>}</li>)}</ul></details>}
    </>
  );
}
function RunRow({ r }: { r: RunSummary }) {
  const main = r.analyses.find((a) => a.name === "default" && a.persisted) ?? r.analyses[0], word = !main ? "" : !main.persisted ? "Open (not saved)" : main.partial ? "Open (partial)" : r.analyses.length > 1 ? "Open main analysis" : "Open";
  return (
    <li className="run"><div><b>{r.label}</b> <span className="badge">{r.problem ? "Cannot be opened" : term(r.status)}</span>{r.split && r.split !== "exploratory" && <span className="badge">{r.split}</span>}
      <p className="caption">{r.problem ? r.problem.message : <>{r.budget && `Keeps ${r.budget.mode === "exact" ? "exactly" : "at most"} ${r.budget.limit} ${r.budget.unit === "items" ? "memories" : "cost"} · `}{plural(r.memories ?? 0, "memory", "memories")} · {plural(r.tasks ?? 0, "request")} · {[...new Set(r.evidence.map(term))].join(", ")}{r.created && ` · ${new Date(r.created * 1000).toLocaleString()}`}</>}</p></div>
      <div className="buttons">{main && <a className="button primary" href={`#/study/${main.handle}`} aria-label={`${word}: ${r.label}`}>{word}</a>}<a className="button" href={`#/run/${r.handle}`} aria-label={`${main ? "Details" : "Open the run"}: ${r.label}`}>{main ? "Details" : "Open the run"}</a></div></li>
  );
}

const ready = source.connect();
// A new link pasted into an open tab changes only the fragment, so load again to use it.
window.addEventListener("hashchange", () => { if (location.hash.startsWith("#launch=")) location.reload(); });
if (!location.hash) history.replaceState(null, "", "#/");
createRoot(document.getElementById("root")!).render(<StrictMode><Guard><QueryClientProvider client={client}><Source value={source}><App /></Source></QueryClientProvider></Guard></StrictMode>);
