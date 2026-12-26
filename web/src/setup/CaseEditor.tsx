import { useEffect, useRef, useState } from "react";
import { rational } from "../model/format";
import { Choose } from "../research/parts";
import { setText, term } from "../research/terms";
import { problemOf } from "../sources/studio";

interface Memory { id: string; event: string; start?: number; end?: number; cost: number }
interface Key { answer: Record<string, unknown>; supports: string[][] | null; tolerances?: Record<string, string> }
interface Law { id: string; origin: string; weights: Record<string, string>; rationale?: string }
export interface CaseBody {
  events: { id: string; seq: number; role: string; text: string }[]; memories: Memory[]; tasks: { id: string; request: string; fields: Record<string, string> }[];
  private: { keys: Record<string, Key>; laws: Law[] }; budget: { unit: "items" | "cost"; mode: "exact" | "at_most"; limit: number }; [more: string]: unknown;
}
export type Decisions = Record<string, { decision: "accept" | "reject"; support?: "certified" | "unknown" }>;
export const isCase = (x: unknown): x is CaseBody => {
  const c = x as CaseBody;
  return Boolean(c) && typeof c === "object" && Array.isArray(c.events) && Array.isArray(c.memories) && Array.isArray(c.tasks) && Boolean(c.budget) && Array.isArray(c.private?.laws) && Boolean(c.private.keys);
};
/** Engine offsets count code points, not UTF-16 units. */
const span = (text: string, a?: number, b?: number) => (a === undefined ? text : [...text].slice(a, b).join(""));

interface Props { body: CaseBody; onChange: (next: CaseBody) => void; verification?: Record<string, string>; decisions?: Decisions; onDecide?: (next: Decisions) => void; problem?: unknown }
/** Where a refused case went wrong: the engine's own JSON path, or the request it names. */
export function fieldFor(form: ParentNode, problem: unknown): HTMLElement | null {
  const p = problemOf(problem), at = Array.isArray(p.details) ? (p.details as { path?: string }[]).flatMap((d) => (d.path ? [d.path] : [])) : [];
  const fields = [...form.querySelectorAll<HTMLElement>("[data-path]")];
  for (const path of at) {
    const near = fields.filter((f) => { const own = f.dataset.path!; return own === path || own.startsWith(`${path}.`) || own.startsWith(`${path}[`) || path.startsWith(`${own}.`) || path.startsWith(`${own}[`); });
    if (near[0]) return near[0];
  }
  if (p.code === "INFEASIBLE_BUDGET") return fields.find((f) => f.dataset.path === "$.budget.limit") ?? null;
  return p.objectId ? fields.find((f) => f.dataset.task === p.objectId) ?? null : null;
}
export function CaseEditor({ body, onChange, verification, decisions, onDecide, problem }: Props) {
  const form = useRef<HTMLDivElement>(null);
  useEffect(() => { if (problem && form.current) fieldFor(form.current, problem)?.focus(); }, [problem]);
  const text = new Map(body.events.map((e) => [e.id, e.text]));
  const edit = (change: Partial<CaseBody>) => onChange({ ...body, ...change });
  const law = (i: number, change: Partial<Law>) => edit({ private: { ...body.private, laws: body.private.laws.map((w, n) => (n === i ? { ...w, ...change } : w)) } });
  const decide = (id: string, change: Partial<Decisions[string]>) => onDecide?.({ ...decisions, [id]: { decision: "accept", ...decisions?.[id], ...change } });
  return (
    <div className="editor" ref={form}>
      <fieldset><legend>How much can be kept</legend><div className="row-tools">
        <Choose label="Rule" value={body.budget.mode} onChange={(v) => edit({ budget: { ...body.budget, mode: v as "exact" } })} options={[{ value: "exact", label: "Exactly" }, { value: "at_most", label: "At most" }]} />
        <label className="choose"><span>Limit</span><input type="number" min={0} data-path="$.budget.limit" value={body.budget.limit} onChange={(e) => edit({ budget: { ...body.budget, limit: Math.max(0, Math.trunc(Number(e.target.value) || 0)) } })} /></label>
        <Choose label="Counted in" value={body.budget.unit} onChange={(v) => edit({ budget: { ...body.budget, unit: v as "items" } })} options={[{ value: "items", label: "Memories" }, { value: "cost", label: "Cost" }]} /></div></fieldset>
      <h3>History</h3>
      <ol className="history">{body.events.map((e) => <li key={e.id}><span className="caption">{e.id} · {e.role}</span><p>{e.text}</p></li>)}</ol>
      <h3>Memories</h3>
      <div className="scroll" tabIndex={0} role="region" aria-label="Memories"><table className="data"><thead><tr><th scope="col">Memory</th><th scope="col">Text from the history</th><th scope="col">From</th><th scope="col">Cost</th></tr></thead>
        <tbody>{body.memories.map((m, i) => <tr key={m.id}><th scope="row">{m.id}</th><td className="wrap">{span(text.get(m.event) ?? "", m.start, m.end)}</td><td>{m.event}{m.start === undefined ? ", all of it" : `, characters ${m.start} to ${m.end}`}</td>
          <td><input type="number" min={0} data-path={`$.memories[${i}]`} aria-label={`Cost of ${m.id}`} value={m.cost} onChange={(e) => edit({ memories: body.memories.map((x, n) => (n === i ? { ...x, cost: Math.max(0, Math.trunc(Number(e.target.value) || 0)) } : x)) })} /></td></tr>)}</tbody></table></div>
      <h3>Possible requests</h3>
      <div className="scroll" tabIndex={0} role="region" aria-label="Requests"><table className="data"><thead><tr><th scope="col">Request</th><th scope="col">Wording</th><th scope="col">Answer fields</th>{verification && <th scope="col">Check</th>}{onDecide && <th scope="col">Use it?</th>}{onDecide && <th scope="col">Needed facts are</th>}</tr></thead>
        <tbody>{body.tasks.map((t, i) => { const d = decisions?.[t.id]; return <tr key={t.id}><th scope="row">{t.id}</th>
          <td className="wrap"><textarea data-path={`$.tasks[${i}]`} aria-label={`Wording of ${t.id}`} rows={2} value={t.request} onChange={(e) => edit({ tasks: body.tasks.map((x, n) => (n === i ? { ...x, request: e.target.value } : x)) })} /></td>
          <td>{Object.entries(t.fields).map(([k, v]) => `${k} (${v})`).join(", ")}</td>{verification && <td>{term(verification[t.id])}</td>}
          {onDecide && <td><select data-path={`$.decisions.${t.id}`} data-task={t.id} aria-label={`Use ${t.id}`} value={d?.decision ?? ""} onChange={(e) => decide(t.id, { decision: e.target.value as "accept" })}><option value="" disabled>Not reviewed</option><option value="accept">Keep</option><option value="reject">Leave out</option></select></td>}
          {onDecide && <td><select aria-label={`Needed facts for ${t.id}`} value={d?.support ?? "same"} disabled={!d || d.decision === "reject"} onChange={(e) => { const keep = { decision: d!.decision }; onDecide({ ...decisions, [t.id]: e.target.value === "same" ? keep : { ...keep, support: e.target.value as "certified" } }); }}><option value="same">As generated</option><option value="certified">Confirmed by me</option><option value="unknown">Unknown</option></select></td>}</tr>; })}</tbody></table></div>
      <h3>Workloads</h3>
      <p className="caption">How likely each request is. Use fractions such as 1/3. Each column must add up to exactly 1.</p>
      <div className="scroll" tabIndex={0} role="region" aria-label="Workloads"><table className="data"><thead><tr><th scope="col">Request</th>{body.private.laws.map((w) => <th key={w.id} scope="col">{w.id}<span className="caption"> {term(w.origin).toLowerCase()}</span></th>)}</tr></thead>
        <tbody>{body.tasks.map((t) => <tr key={t.id}><th scope="row">{t.id}</th>{body.private.laws.map((w, i) => <td key={w.id}><input data-path={`$.private.laws[${i}].weights.${t.id}`} aria-label={`Weight of ${t.id} in ${w.id}`} value={w.weights[t.id] ?? "0"} onChange={(e) => law(i, { weights: { ...w.weights, [t.id]: e.target.value } })} /></td>)}</tr>)}</tbody></table></div>
      <details className="private"><summary>Private evaluation: answers and needed facts</summary>
        <p className="caption">Only you see this. It is never given to a reader or a search.</p>
        <div className="scroll" tabIndex={0} role="region" aria-label="Answers"><table className="data"><thead><tr><th scope="col">Request</th><th scope="col">Answer</th><th scope="col">Any one of these groups is enough</th><th scope="col">Tolerance</th></tr></thead>
          <tbody>{Object.entries(body.private.keys).map(([id, k]) => <tr key={id}><th scope="row">{id}</th><td className="wrap">{Object.entries(k.answer).map(([f, v]) => `${f}: ${String(v)}`).join(", ")}</td><td>{k.supports === null ? "Unknown" : k.supports.map(setText).join(" or ")}</td><td>{k.tolerances ? Object.entries(k.tolerances).map(([f, v]) => `${f} ± ${rational(v)}`).join(", ") : "Exact"}</td></tr>)}</tbody></table></div></details>
      <Json label="Edit everything as JSON" value={body} check={(x) => (isCase(x) ? null : "This needs events, memories, tasks, budget and private sections.")} onChange={(x) => onChange(x as CaseBody)} />
    </div>
  );
}

/** Raw editing. Nothing replaces the form until it parses. */
export function Json({ label, value, onChange, check }: { label: string; value: unknown; onChange: (x: unknown) => void; check?: (x: unknown) => string | null }) {
  const [text, setText] = useState<string | null>(null), [bad, setBad] = useState<string | null>(null);
  const apply = () => {
    if (text === null) return;
    let x: unknown;
    try { x = JSON.parse(text); } catch (e) { setBad(e instanceof Error ? e.message : "This is not valid JSON."); return; }
    const problem = check?.(x) ?? null;
    setBad(problem);
    if (!problem) { onChange(x); setText(null); }
  };
  return (
    <details className="json"><summary>{label}</summary><textarea aria-label={label} spellCheck={false} rows={16} value={text ?? JSON.stringify(value, null, 2)} aria-invalid={bad !== null} onChange={(e) => setText(e.target.value)} />
      {bad && <p className="notice" role="alert">{bad}</p>}<div className="buttons"><button type="button" disabled={text === null} onClick={apply}>Apply</button><button type="button" disabled={text === null} onClick={() => { setText(null); setBad(null); }}>Discard edits</button></div></details>
  );
}
