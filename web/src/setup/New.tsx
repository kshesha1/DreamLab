import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { Api, Job } from "../model/api";
import { plural } from "../model/format";
import { Choose, Loading, Panel, Trouble, useSource } from "../research/parts";
import { term } from "../research/terms";
import { ApiError } from "../sources/studio";
import { CaseEditor, isCase, type CaseBody, type Decisions } from "./CaseEditor";
import { DesignEditor, isDesign, starter, type DesignBody } from "./DesignEditor";
import { JobPanel, useAction } from "./work";

type SourceView = Api["SourceView"];
const STEPS = ["Source", "Review", "Design", "Run"] as const;
export const jsonFile = (body: unknown): Blob => new Blob([JSON.stringify(body, null, 2)], { type: "application/json" });

export function Upload({ kind, onDone, label }: { kind: SourceView["kind"]; onDone: (s: SourceView) => void; label: string }) {
  const source = useSource(), client = useQueryClient();
  const [error, setError] = useState<unknown>(null), [busy, setBusy] = useState(false);
  const send = async (file: File) => {
    setBusy(true); setError(null);
    try {
      const s = await source.upload(kind, file, file.name);
      void client.invalidateQueries({ queryKey: ["sources"] });
      if (s.problem) setError(new ApiError(422, s.problem)); else onDone(s);
    } catch (e) { setError(e); } finally { setBusy(false); }
  };
  return <div><label className="file"><span>{busy ? "Opening the file" : label}</span><input type="file" disabled={busy} accept={kind === "trace" ? ".jsonl,.json,.txt" : ".json"} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void send(f); }} /></label>{error ? <Trouble error={error} /> : null}</div>;
}

interface Props { caps: Api["Capabilities"]; onRun: (run: string) => void; onStudy: (analysis: string) => void }
export function New({ caps, onRun, onStudy }: Props) {
  const source = useSource();
  const [step, setStep] = useState(0);
  const [picked, setPicked] = useState<SourceView | null>(null), [draft, setDraft] = useState<string | null>(null);
  const [frozen, setFrozen] = useState<Api["CaseView"] | null>(null), [plan, setPlan] = useState<Api["PlanView"] | null>(null);
  const sources = useQuery({ queryKey: ["sources"], queryFn: ({ signal }) => source.call("SourceList", "GET", "/sources", { signal }) });
  const heading = useRef<HTMLHeadingElement>(null), first = useRef(true);
  useEffect(() => { if (first.current) { first.current = false; return; } heading.current?.focus(); window.scrollTo({ top: 0 }); }, [step]);
  const all = sources.data?.sources ?? [];
  const from = (s: SourceView) => { setPicked(s); setDraft(null); setFrozen(null); setPlan(null); setStep(s.kind === "case" ? 1 : 0); };
  if (!caps.canCreate) return <><h1>New experiment</h1><p>This studio was started as read only, so it cannot create experiments.</p></>;
  return (
    <>
      <h1 ref={heading} tabIndex={-1}>New experiment</h1>
      <ol className="steps" aria-label="Progress">{STEPS.map((s, i) => <li key={s} aria-current={i === step ? "step" : undefined} data-done={i < step || undefined}>{i < step ? <button type="button" className="link" onClick={() => setStep(i)}>{s}</button> : s}</li>)}</ol>
      {frozen && step > 1 && <p className="caption">Case {frozen.label}: {plural(frozen.memories, "memory", "memories")}, {plural(frozen.tasks, "request")}, {frozen.budget.mode === "exact" ? "keep exactly" : "keep at most"} {frozen.budget.limit} {frozen.budget.unit === "items" ? "memories" : "cost"}.{frozen.provisional && " Provisional requests."}{frozen.singleTask && " One request only, so this is a diagnostic."}</p>}
      {step === 0 && (sources.isPending ? <Loading what="your files" /> : sources.error ? <Trouble error={sources.error} onRetry={() => void sources.refetch()} /> : <>
        <Panel title="Start from a written case" note="A case holds a history, the memories in it and the requests that might come next."><Pick rows={all.filter((s) => s.kind === "case")} onPick={from} /><Upload kind="case" label="Open a case file" onDone={from} /></Panel>
        <Panel title="Start from a conversation" note="DreamLab finds candidate memories and requests in the history. Nothing after your checkpoint is read."><Pick rows={all.filter((s) => s.kind === "trace")} onPick={from} chosen={picked?.handle} /><Upload kind="trace" label="Open a conversation file" onDone={from} /></Panel>
        {picked?.kind === "trace" && <Build key={picked.handle} from={picked} caps={caps} onReady={(d) => { setDraft(d); setStep(1); }} />}</>)}
      {step === 1 && picked && (draft ? <ReviewDraft key={draft} handle={draft} onFrozen={(c) => { setFrozen(c); setPlan(null); setStep(2); }} /> : <Authored key={picked.handle} from={picked} onFrozen={(c) => { setFrozen(c); setPlan(null); setStep(2); }} />)}
      {step === 2 && frozen && <Designing key={frozen.handle} frozen={frozen} caps={caps} designs={all.filter((s) => s.kind === "design")} plan={plan} onPlan={setPlan} onNext={() => setStep(3)} />}
      {step === 3 && plan && <Go plan={plan} caps={caps} onRun={onRun} onStudy={onStudy} />}
    </>
  );
}

function Pick({ rows, onPick, chosen }: { rows: SourceView[]; onPick: (s: SourceView) => void; chosen?: string | undefined }) {
  return <ul className="choices">{rows.map((s) => <li key={s.handle}><button type="button" aria-pressed={chosen ? chosen === s.handle : undefined} disabled={s.status === "invalid"} onClick={() => onPick(s)}><b>{s.label}</b><span className="caption">{s.status === "invalid" ? s.problem?.message ?? "This file cannot be used" : s.example ? "Made-up example" : "Your file"}</span></button></li>)}</ul>;
}

function Build({ from, caps, onReady }: { from: SourceView; caps: Api["Capabilities"]; onReady: (draft: string) => void }) {
  const source = useSource();
  const [session, setSession] = useState(from.sessions[0]?.session ?? "");
  const points = from.sessions.find((s) => s.session === session)?.checkpoints ?? [];
  const [through, setThrough] = useState(points[points.length - 1] ?? "");
  const [builder, setBuilder] = useState("rules"), [alias, setAlias] = useState(caps.providers.find((p) => p.scope.includes("construct"))?.alias ?? "");
  const [mode, setMode] = useState("exact"), [unit, setUnit] = useState("items"), [limit, setLimit] = useState(2), [profile, setProfile] = useState(""), [single, setSingle] = useState(false), [job, setJob] = useState<string | null>(null);
  const act = useAction((body, key) => source.start("/drafts", body, key), (a) => setJob(a.job));
  const done = useCallback((j: Job) => { if (j.phase === "succeeded" && j.resource?.handle) onReady(j.resource.handle); }, [onReady]);
  if (job) return <JobPanel id={job} onDone={done}>{(j) => j.phase !== "succeeded" && <button type="button" onClick={() => setJob(null)}>Change the settings</button>}</JobPanel>;
  const builders = caps.providers.filter((p) => p.scope.includes("construct"));
  return (
    <Panel title={`Build from ${from.label}`}>
      <form onSubmit={(e) => { e.preventDefault(); void act.go({ source: from.handle, session, through, builder, budget: { unit, mode, limit }, redactionProfile: profile || null, providerAlias: builder === "model" ? alias : null, singleTask: single }); }}>
        <div className="row-tools"><Choose label="Conversation" value={session} onChange={(v) => { setSession(v); const p = from.sessions.find((s) => s.session === v)?.checkpoints ?? []; setThrough(p[p.length - 1] ?? ""); }} options={from.sessions.map((s) => ({ value: s.session, label: s.session }))} />
          <Choose label="Use messages up to and including" value={through} onChange={setThrough} options={points.map((p) => ({ value: p, label: p }))} />
          <Choose label="Found by" value={builder} onChange={setBuilder} options={[{ value: "rules", label: "Rules, no model" }, ...(builders.length ? [{ value: "model", label: "A model" }] : [])]} />
          {builder === "model" && <Choose label="Provider" value={alias} onChange={setAlias} options={builders.map((p) => ({ value: p.alias, label: `${p.alias}${p.external ? ", sends text outside this computer" : ""}` }))} />}</div>
        <div className="row-tools"><Choose label="Keep" value={mode} onChange={setMode} options={[{ value: "exact", label: "Exactly" }, { value: "at_most", label: "At most" }]} /><label className="choose"><span>Limit</span><input type="number" min={0} value={limit} onChange={(e) => setLimit(Math.max(0, Math.trunc(Number(e.target.value) || 0)))} /></label>
          <Choose label="Counted in" value={unit} onChange={setUnit} options={[{ value: "items", label: "Memories" }, { value: "cost", label: "Cost" }]} />{caps.redactionProfiles.length > 0 && <Choose label="Hide text with" value={profile} onChange={setProfile} options={[{ value: "", label: "Nothing" }, ...caps.redactionProfiles.map((p) => ({ value: p, label: p }))]} />}
          <label className="check"><input type="checkbox" checked={single} onChange={(e) => setSingle(e.target.checked)} />Allow a single request (diagnostic only)</label></div>
        {act.view}{!act.asking && <button type="submit" className="primary" disabled={act.busy || !through}>Find memories</button>}</form>
    </Panel>
  );
}

function Authored({ from, onFrozen }: { from: SourceView; onFrozen: (c: Api["CaseView"]) => void }) {
  const source = useSource();
  const q = useQuery({ queryKey: ["source", from.handle], queryFn: ({ signal }) => source.call("SourceBody", "GET", `/sources/${from.handle}`, { signal }) });
  const [edited, setEdited] = useState<CaseBody | null>(null);
  const act = useAction(async (_, key) => {
    // An edited case is saved as a new file. The original is never changed.
    const s = edited ? await source.upload("case", jsonFile(edited), "edited case.json") : from;
    if (s.problem) throw new ApiError(422, s.problem);
    return source.call("CaseView", "POST", "/cases", { body: { source: s.handle }, key });
  }, onFrozen);
  if (q.isPending) return <Loading what="the case" />;
  if (q.error) return <Trouble error={q.error} />;
  const body = edited ?? q.data.body;
  return (
    <Panel title={`Review ${from.label}`} note="Check it, change anything you need, then freeze it. A frozen case cannot change, so results always match it.">
      {isCase(body) ? <CaseEditor body={body} onChange={setEdited} problem={act.error} /> : <p className="notice">This file does not look like a case.</p>}
      {act.view}<div className="buttons"><button type="button" className="primary" disabled={act.busy} onClick={() => void act.go({ edited })}>Freeze this case</button>{edited && <button type="button" onClick={() => setEdited(null)}>Undo all edits</button>}</div>
    </Panel>
  );
}

const EDITABLE = ["events", "memories", "tasks", "private", "budget"] as const;
function ReviewDraft({ handle, onFrozen }: { handle: string; onFrozen: (c: Api["CaseView"]) => void }) {
  const source = useSource();
  const q = useQuery({ queryKey: ["draft", handle], queryFn: ({ signal }) => source.call("DraftView", "GET", `/drafts/${handle}`, { signal }) });
  const [edited, setEdited] = useState<CaseBody | null>(null), [decisions, setDecisions] = useState<Decisions>({}), [who, setWho] = useState(""), [loose, setLoose] = useState(false);
  const act = useAction((body, key) => source.call("CaseView", "POST", "/cases", { body, key }), onFrozen);
  if (q.isPending) return <Loading what="the draft" />;
  if (q.error) return <Trouble error={q.error} />;
  const d = q.data, original = d.case as unknown, body = edited ?? original;
  if (!isCase(body)) return <p className="notice">This draft found nothing that can be tested. Choose a later checkpoint.</p>;
  const changes = edited ? Object.fromEntries(EDITABLE.filter((k) => JSON.stringify(edited[k]) !== JSON.stringify((original as CaseBody)[k])).map((k) => [k, edited[k]])) : {};
  const quarantined = (d.diagnostics.conflicts as unknown[] | undefined)?.length ?? 0;
  const send = () => act.go({ draft: handle, revision: d.revision, caseEdits: Object.keys(changes).length ? changes : null, review: Object.keys(decisions).length ? { reviewer: who.trim() || null, tasks: decisions } : null, acceptProvisional: loose });
  return (
    <Panel title="Review what was found" note={`${d.status === "eligible" ? "Ready to freeze" : "Needs your review"} · ${d.evidence === "model" ? "Suggested by a model" : "Found by rules"} · ${plural(d.constructionCalls, "call")} used`}>
      {d.reasons.length > 0 && <div className="notice"><ul>{d.reasons.map((r) => <li key={r}>{r}</li>)}</ul></div>}
      {quarantined > 0 && <p className="notice">{plural(quarantined, "conflict")} found in the history. Conflicting facts were left out.</p>}
      <CaseEditor body={body} onChange={setEdited} verification={d.verification} decisions={decisions} onDecide={setDecisions} problem={act.error} />
      <div className="row-tools"><button type="button" onClick={() => setDecisions(Object.fromEntries(body.tasks.map((t) => [t.id, { decision: "accept" as const, ...decisions[t.id] }])))}>Keep every request</button>
        <label className="choose"><span>Reviewer (optional)</span><input value={who} maxLength={64} onChange={(e) => setWho(e.target.value)} /></label>
        {d.provisional && <label className="check"><input type="checkbox" checked={loose} onChange={(e) => setLoose(e.target.checked)} />Accept requests that are only provisionally checked</label>}</div>
      <details><summary>How the draft was made</summary><pre className="raw" tabIndex={0}>{JSON.stringify(d.diagnostics, null, 2)}</pre></details>
      {act.view}<button type="button" className="primary" disabled={act.busy} onClick={() => void send()}>Freeze this case</button>
    </Panel>
  );
}

function Designing({ frozen, caps, designs, plan, onPlan, onNext }: { frozen: Api["CaseView"]; caps: Api["Capabilities"]; designs: SourceView[]; plan: Api["PlanView"] | null; onPlan: (p: Api["PlanView"] | null) => void; onNext: () => void }) {
  const source = useSource();
  const [from, setFrom] = useState(""), [body, setBody] = useState<DesignBody>(starter), [error, setError] = useState<unknown>(null);
  const change = (d: DesignBody) => { onPlan(null); setBody(d); };
  const load = async (handle: string) => {
    setFrom(handle); setError(null); onPlan(null);
    if (!handle) { setBody(starter()); return; }
    try { const b = (await source.call("SourceBody", "GET", `/sources/${handle}`)).body as unknown; if (isDesign(b)) setBody(b); else throw new Error("not a design"); } catch (e) { setError(e); }
  };
  const act = useAction(async (_, key) => {
    const s = await source.upload("design", jsonFile(body), "design.json");
    if (s.problem) throw new ApiError(422, s.problem);
    return source.call("PlanView", "POST", "/plans", { body: { caseHandle: frozen.handle, designSource: s.handle }, key });
  }, onPlan);
  return (
    <>
      <Panel title="Choose what to measure" actions={<div className="row-tools"><Choose label="Start from" value={from} onChange={(v) => void load(v)} options={[{ value: "", label: "A simple design" }, ...designs.filter((d) => d.status === "ready").map((d) => ({ value: d.handle, label: d.label }))]} /><Upload kind="design" label="Open a design file" onDone={(s) => void load(s.handle)} /></div>}>
        {frozen.warnings.map((w) => <p key={w} className="notice">{w}</p>)}{error ? <Trouble error={error} /> : null}
        <DesignEditor key={from} body={body} onChange={change} caps={caps} memories={frozen.memoryIds} />
        {act.view}<button type="button" className={plan ? "" : "primary"} disabled={act.busy} onClick={() => void act.go({ body })}>Work out the plan</button>
      </Panel>
      {plan && <PlanCard plan={plan}><button type="button" className="primary" onClick={onNext}>Continue to run</button></PlanCard>}
    </>
  );
}

const COUNT: [string, string][] = [["decisions", "Allowed sets"], ["diagnostics", "Other sets"], ["distinct_sets", "Sets in all"], ["tasks", "Requests"], ["logical_observations", "Results needed"], ["analytic", "Calculated"], ["reader_calls", "Reader calls"], ["retrieval_calls", "Searches"], ["external_calls_upper_bound", "Outside calls, at most"]];
export function PlanCard({ plan, children }: { plan: Api["PlanView"]; children?: ReactNode }) {
  return (
    <Panel title="The plan" note="Worked out before anything runs. The largest counts include retries.">
      <dl className="figures" data-testid="plan">{COUNT.map(([k, label]) => <div key={k}><dt>{label}</dt><dd>{(plan.counts[k] ?? 0).toLocaleString("en-US")}</dd></div>)}<div><dt>Cost, at most</dt><dd>{plan.costUsdUpperBound === null ? "Unknown" : `$${plan.costUsdUpperBound}`}</dd></div><div><dt>Calls already used to build the case</dt><dd>{plan.constructionCalls}</dd></div></dl>
      {plan.warnings.map((w) => <p key={w} className="notice">{w}</p>)}{plan.retainContent && <p className="notice">This plan keeps prompts and answers on this computer.</p>}
      <details><summary>By condition</summary><div className="scroll" tabIndex={0} role="region" aria-label="Conditions"><table className="data"><thead><tr><th scope="col">Condition</th><th scope="col">Scored by</th><th scope="col">Lookup</th><th scope="col" className="number">Results</th><th scope="col" className="number">Repeats</th><th scope="col" className="number">Orders</th><th scope="col" className="number">Reader calls</th><th scope="col" className="number">Searches</th><th scope="col" className="number">Outside calls</th></tr></thead>
        <tbody>{plan.arms.map((a) => <tr key={a.id}><th scope="row">{a.id}</th><td>{a.reader}</td><td>{term(a.recovery)}</td><td className="number">{a.cells}</td><td className="number">{a.repeats}</td><td className="number">{a.orderBlocks}</td><td className="number">{a.readerInvocations}</td><td className="number">{a.retrievalCalls}</td><td className="number">{a.externalCallsUpperBound}</td></tr>)}</tbody></table></div>
        <p className="caption">Limits: {Object.entries(plan.limits).map(([k, v]) => `${k.replaceAll("_", " ")} ${String(v)}`).join(", ")}. Plan <code>{plan.digest}</code></p></details>
      {children}
    </Panel>
  );
}

function Go({ plan, caps, onRun, onStudy }: { plan: Api["PlanView"]; caps: Api["Capabilities"]; onRun: (run: string) => void; onStudy: (a: string) => void }) {
  const source = useSource();
  const [workers, setWorkers] = useState("1"), [after, setAfter] = useState(true), [job, setJob] = useState<string | null>(null);
  const act = useAction((body, key) => source.start("/runs", body, key), (a) => setJob(a.job));
  const done = useCallback((j: Job) => { if (j.phase === "succeeded" && j.resource?.kind === "analysis" && j.resource.handle) onStudy(j.resource.handle); }, [onStudy]);
  if (job) return <JobPanel id={job} onDone={done}>{(j) => j.run && <button type="button" className="primary" onClick={() => onRun(j.run!)}>Open the run</button>}</JobPanel>;
  return (
    <PlanCard plan={plan}><div className="row-tools"><Choose label="Run at the same time" value={workers} onChange={setWorkers} options={Array.from({ length: caps.limits.workers }, (_, i) => ({ value: String(i + 1), label: String(i + 1) }))} />
      <label className="check"><input type="checkbox" checked={after} onChange={(e) => setAfter(e.target.checked)} />Analyze when it finishes</label></div>
      {act.view}{!act.asking && <button type="button" className="primary" disabled={act.busy} onClick={() => void act.go({ planHandle: plan.handle, expectedDigest: plan.digest, workers: Number(workers), analyzeAfter: after })}>{after ? "Run and analyze" : "Run"}</button>}</PlanCard>
  );
}
