import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Job, Study } from "../model/api";
import { plural } from "../model/format";
import { Dialog, Loading, Trouble, useSource } from "../research/parts";
import { JobPanel, useAction } from "./work";

/** The private report stays on this page. The public copy is a separate, reviewed action. */
export function StudyFiles({ study, canExport }: { study: Study; canExport: boolean }) {
  const [open, setOpen] = useState<"report" | "public" | null>(null);
  return <><button type="button" className="quiet" onClick={() => setOpen("report")}>Read the report</button>{canExport && <button type="button" className="quiet" onClick={() => setOpen("public")}>Make a public copy</button>}
    {open === "report" && <Report study={study} onClose={() => setOpen(null)} />}{open === "public" && <PublicCopy study={study} onClose={() => setOpen(null)} />}</>;
}
function Report({ study, onClose }: { study: Study; onClose: () => void }) {
  const source = useSource();
  const q = useQuery({ queryKey: ["report", study.analysis, study.revision], queryFn: ({ signal }) => source.call("ReportView", "POST", `/analyses/${study.analysis}/report`, { signal }) });
  return <Dialog title="Private report" onClose={onClose} wide><p className="caption">For you only. It uses the names in your case.</p>{q.isPending ? <Loading what="the report" /> : q.error ? <Trouble error={q.error} onRetry={() => void q.refetch()} /> : <pre className="raw" tabIndex={0}>{q.data.markdown}</pre>}</Dialog>;
}
function PublicCopy({ study, onClose }: { study: Study; onClose: () => void }) {
  const source = useSource(), [job, setJob] = useState<string | null>(null);
  const act = useAction((b, k) => source.start(`/analyses/${study.analysis}/exports`, b, k), (a) => setJob(a.job));
  return (
    <Dialog title="Make a public copy" onClose={onClose} wide>
      <p>This makes a new file with the text and names removed. Nothing is uploaded.</p>
      <dl className="facts"><div><dt>Removed</dt><dd>History text, requests, answers, needed facts, original names, prompts, file locations and provider details</dd></div><div><dt>Still visible</dt><dd>Scores, workload weights, how many memories and requests there are, their costs and how they are connected</dd></div></dl>
      <p className="notice">Someone who knows your project could still recognize it from its shape and numbers. Read the copy before you share it.</p>
      {job ? <JobPanel id={job}>{(j) => <Ready job={j} />}</JobPanel> : <>{act.view}<button type="button" className="primary" disabled={act.busy} onClick={() => void act.go({ kind: "public" })}>Make the copy</button></>}
    </Dialog>
  );
}
function Ready({ job }: { job: Job }) {
  const d = job.resource?.detail as { files?: { name: string; bytes: number }[]; bytes?: number; expiresIn?: number; report?: string } | undefined;
  if (job.phase !== "succeeded" || !job.resource?.handle) return null;
  return <><p>{plural(d?.files?.length ?? 0, "file")}: {d?.files?.map((f) => f.name).join(", ")}</p>{d?.report && <details><summary>Preview the report inside</summary><pre className="raw" tabIndex={0}>{d.report}</pre></details>}
    <p><a className="button primary" href={`/api/v1/downloads/${job.resource.handle}`} download="dreamlab-public.zip">Download the copy</a></p>{d?.expiresIn && <p className="caption">The download works for {plural(Math.round(d.expiresIn / 60), "minute")}, in this browser only.</p>}</>;
}
