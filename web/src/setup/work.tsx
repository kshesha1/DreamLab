import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { Api, Job } from "../model/api";
import { percent, plural } from "../model/format";
import { Panel, Trouble, useSource } from "../research/parts";
import { ApiError, newKey } from "../sources/studio";

type Confirm = Partial<Api["Confirmation"]>;
type Asked = { externalCalls?: number; costUsd?: string | null; retainContent?: boolean; uncertainCalls?: number };

/** One attempt, one key. Repeating the same request after a lost reply reuses the key, so work never starts twice. */
export function useAction<T>(send: (body: object, key: string) => Promise<T>, onDone: (value: T) => void) {
  const [state, set] = useState<{ busy: boolean; error: unknown; ask: { body: object; want: Asked } | null }>({ busy: false, error: null, ask: null });
  const last = useRef<{ text: string; key: string } | null>(null);
  const go = async (body: object) => {
    const text = JSON.stringify(body);
    if (last.current?.text !== text) last.current = { text, key: newKey() };
    set({ busy: true, error: null, ask: null });
    try {
      const value = await send(body, last.current.key);
      last.current = null;
      set({ busy: false, error: null, ask: null });
      onDone(value);
    } catch (error) {
      const lost = error instanceof ApiError && error.status === 0;
      if (!lost) last.current = null;
      if (error instanceof ApiError && error.body.code === "CONFIRMATION_REQUIRED") set({ busy: false, error: null, ask: { body, want: (error.body.details ?? {}) as Asked } });
      else set({ busy: false, error, ask: null });
    }
  };
  const confirm = () => { if (state.ask) { const w = state.ask.want, confirmation: Confirm = { externalCalls: w.externalCalls ?? null, costUsd: w.costUsd ?? null, retainContent: w.retainContent ?? null, uncertainCalls: w.uncertainCalls ?? null }; void go({ ...state.ask.body, confirmation }); } };
  const view = <>{state.error ? <Trouble error={state.error} /> : null}{state.ask && <Consent want={state.ask.want} onYes={confirm} onNo={() => set({ busy: false, error: null, ask: null })} />}</>;
  return { go, busy: state.busy, view, asking: state.ask !== null };
}

/** Everything that costs money, leaves this computer or keeps private text is stated before it can start. */
function Consent({ want, onYes, onNo }: { want: Asked; onYes: () => void; onNo: () => void }) {
  return (
    <div className="consent" role="alertdialog" aria-label="Confirm before starting"><h3>Before this starts</h3>
      <ul>{want.externalCalls ? <li>It can make up to <b>{plural(want.externalCalls, "outside call")}</b>, counting retries.</li> : null}
        {want.externalCalls ? <li>{want.costUsd === null || want.costUsd === undefined ? "Its cost is unknown." : <>It can cost up to <b>${want.costUsd}</b>.</>}</li> : null}
        {want.uncertainCalls ? <li><b>{plural(want.uncertainCalls, "call")}</b> may already have gone through. Sending them again can charge you twice.</li> : null}
        {want.retainContent ? <li>It <b>keeps answers and prompts</b> in the run folder on this computer.</li> : null}</ul>
      <div className="buttons"><button type="button" className="primary" onClick={onYes}>I understand, start</button><button type="button" onClick={onNo}>Cancel</button></div></div>
  );
}

const PHASE: Record<Job["phase"], string> = { queued: "Waiting to start", validating: "Checking inputs", running: "Running", analyzing: "Working out results", reporting: "Writing results", succeeded: "Done", incomplete: "Finished with gaps", failed: "Failed", interrupted: "Interrupted", requires_action: "Needs your decision" };
export const phaseWord = (p: Job["phase"]) => PHASE[p];
export const OPERATION: Record<string, string> = { run: "Run", resume: "Resume", analyze: "Analysis", reweight: "New workload", regrade: "Regrade", export: "Public copy", draft: "Draft", rescan: "Folder scan" };

export function useJob(id: string | null) {
  const source = useSource();
  return useQuery({
    queryKey: ["job", id], enabled: id !== null, queryFn: ({ signal }) => source.job(id!, signal), retry: false,
    // Half a second at first, slower once it is clearly long, slower still while the studio cannot be reached.
    refetchInterval: (q) => (q.state.data?.terminal ? false : q.state.error ? Math.min(8000, 1000 * 2 ** Math.min(3, q.state.errorUpdateCount)) : q.state.dataUpdateCount < 20 ? 500 : 1500),
  });
}

/** Follows one job, then the analysis it started. Only what the studio reports is shown. */
export function JobPanel({ id, onDone, children }: { id: string; onDone?: (job: Job) => void; children?: (job: Job) => ReactNode }) {
  const client = useQueryClient();
  const [at, setAt] = useState(id);
  const q = useJob(at), job = q.data, told = useRef<string | null>(null);
  useEffect(() => {
    if (!job?.terminal || told.current === job.job) return;
    told.current = job.job;
    void client.invalidateQueries({ predicate: (x) => ["run", "runs", "jobs", "cases", "sources", "study"].includes(String(x.queryKey[0])) });
    if (job.nextJob) setAt(job.nextJob); else onDone?.(job);
  }, [job, client, onDone]);
  if (!job) return <Panel title="Starting">{q.error ? <Trouble error={q.error} onRetry={() => void q.refetch()} /> : <p className="waiting" role="status"><span className="spinner" aria-hidden="true" />Starting</p>}</Panel>;
  const done = job.counts ? (job.counts.complete ?? 0) + (job.counts.failed ?? 0) : null;
  return (
    <Panel title={`${OPERATION[job.operation] ?? job.operation}: ${PHASE[job.phase]}`} id="job">
      <div role="status" aria-live="polite" data-testid="job" data-phase={job.phase}>
        {!job.terminal && <p className="waiting"><span className="spinner" aria-hidden="true" />{PHASE[job.phase]}{done !== null && job.planned ? `: ${done} of ${plural(job.planned, "result")} (${percent(`${done}/${job.planned}`, 0)})` : ""}. You can leave this page. It keeps going.</p>}
        {q.error && <p className="notice">The studio is not answering, so the current state is unknown. This page keeps checking.</p>}
        {job.phase === "succeeded" && <p>Finished.</p>}
        {(job.phase === "incomplete" || job.phase === "requires_action") && <p>{job.phase === "incomplete" ? "Some results are missing. You can resume the run or analyze what is there." : "The run stopped at a limit or has calls that may have gone through. Open it to decide."}</p>}
      </div>
      {job.error && <Trouble error={new ApiError(200, job.error)} />}
      {job.terminal && children?.(job)}
    </Panel>
  );
}
export function useNow<T>(value: T) { const r = useRef(value); useEffect(() => { r.current = value; }); return r; }
