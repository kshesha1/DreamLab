import type { Api } from "../model/api";
import { Choose } from "../research/parts";
import { term } from "../research/terms";
import { Json } from "./CaseEditor";

interface Arm { id: string; reader: string; recovery: { kind: string; rho?: string; max_queries?: number; candidate_depth?: number }; repeats?: number; final_limit?: number; provider?: string; renderer?: string; max_retries?: number; max_context_tokens?: number }
export interface DesignBody {
  schema: "dreamlab.design/1"; seed: number; ordering?: string; order_blocks?: number; retain_content?: boolean; supplied?: Record<string, string[]>; arms: Arm[];
  coalitions?: { mode?: string; explain?: string; pairs?: unknown; targets?: string[][]; background?: string[]; compare_sets?: string[][]; permutations?: number; pair_draws?: number }; limits?: { max_cells?: number; max_remote_calls?: number; max_cost_usd?: string }; [more: string]: unknown;
}
export const isDesign = (x: unknown): x is DesignBody => { const d = x as DesignBody; return Boolean(d) && typeof d === "object" && Array.isArray(d.arms) && d.arms.every((a) => a && typeof a === "object" && Boolean(a.recovery)); };
export const starter = (): DesignBody => ({
  schema: "dreamlab.design/1", seed: 17, coalitions: { mode: "downward", explain: "each_feasible", pairs: true }, ordering: "source", retain_content: false, limits: { max_cells: 20000, max_remote_calls: 0, max_cost_usd: "0" },
  arms: [{ id: "no_lookup", reader: "coverage", recovery: { kind: "none" }, repeats: 1 }, { id: "one_lookup", reader: "coverage", recovery: { kind: "ideal_one", rho: "1" }, repeats: 1 }],
});

const whole = (v: string, low = 0) => Math.max(low, Math.trunc(Number(v) || 0));
const parseSet = (v: string) => v.split(/[\s,+]+/).filter(Boolean);
export function DesignEditor({ body, onChange, caps, memories }: { body: DesignBody; onChange: (d: DesignBody) => void; caps: Api["Capabilities"]; memories: readonly string[] }) {
  const co = body.coalitions ?? {}, limits = body.limits ?? {}, mode = co.mode ?? "downward";
  const edit = (change: Partial<DesignBody>) => onChange({ ...body, ...change });
  const cut = <T extends object>(o: T): T => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined)) as T;
  const co2 = (change: Partial<NonNullable<DesignBody["coalitions"]>>) => edit({ coalitions: cut({ ...co, ...change }) });
  const arm = (i: number, change: Partial<Arm>) => edit({ arms: body.arms.map((a, n) => (n === i ? cut({ ...a, ...change }) : a)) });
  return (
    <div className="editor">
      <fieldset><legend>Which sets to measure</legend><div className="row-tools">
        <Choose label="Sets" value={mode} onChange={(v) => co2({ mode: v })} options={["decisions", "downward", "targets", "full_game", "sampled"].map((v) => ({ value: v, label: term(v) }))} />
        <Choose label="Explain" value={co.explain ?? ""} onChange={(v) => co2({ explain: v || undefined } as { explain: string })} options={[{ value: "", label: "Automatic" }, { value: "each_feasible", label: "Every allowed set" }, { value: "targets", label: "Chosen sets" }, { value: "off", label: "Nothing" }]} />
        <label className="check"><input type="checkbox" checked={co.pairs !== false} onChange={(e) => co2({ pairs: e.target.checked })} />Measure pairs</label></div>
        {(mode === "targets" || co.explain === "targets" || (co.targets?.length ?? 0) > 0) && <Line label="Chosen sets, separated by semicolons" value={(co.targets ?? []).map((t) => t.join(" ")).join("; ")} onCommit={(v) => co2({ targets: v.split(";").map(parseSet).filter((t) => t.length) })} hint={`Memories: ${memories.join(" ")}`} />}
        <Line label="Always kept" value={(co.background ?? []).join(" ")} onCommit={(v) => co2({ background: parseSet(v) })} hint="Leave empty to keep nothing fixed." />
        {mode === "sampled" && <div className="row-tools"><Num label="Orders to sample" value={co.permutations ?? 128} low={1} onChange={(n) => co2({ permutations: n })} /><Num label="Pair draws" value={co.pair_draws ?? 128} low={1} onChange={(n) => co2({ pair_draws: n })} /></div>}</fieldset>
      <fieldset><legend>Conditions</legend>
        {body.arms.map((a, i) => <div key={i} className="arm" role="group" aria-label={`Condition ${i + 1}`}>
          <Line label="Name" value={a.id} onCommit={(v) => arm(i, { id: v.trim() })} />
          <Choose label="Scored by" value={a.reader} onChange={(v) => arm(i, { reader: v })} options={[...new Set([...caps.readers, a.reader])].map((r) => ({ value: r, label: r }))} />
          <Choose label="Lookup" value={a.recovery.kind} onChange={(v) => arm(i, { recovery: v === "ideal_one" ? { kind: v, rho: a.recovery.rho ?? "1" } : { kind: v } })} options={[...new Set([...caps.recoveryKinds, a.recovery.kind])].map((k) => ({ value: k, label: term(k) }))} />
          {a.recovery.kind === "ideal_one" && <Line label="How often it works" value={a.recovery.rho ?? "1"} onCommit={(v) => arm(i, { recovery: { ...a.recovery, rho: v.trim() } })} />}
          <Num label="Repeats" value={a.repeats ?? 1} low={1} onChange={(n) => arm(i, { repeats: n })} />
          <details><summary>More</summary><div className="row-tools"><Line label="Space after lookup" value={a.final_limit === undefined ? "" : String(a.final_limit)} onCommit={(v) => arm(i, { final_limit: v.trim() ? whole(v) : undefined } as Partial<Arm>)} hint="Empty uses the same limit as before." />
            <Choose label="Layout" value={a.renderer ?? "plain"} onChange={(v) => arm(i, { renderer: v })} options={[{ value: "plain", label: "Plain" }, { value: "padded", label: "Padded" }]} /><Num label="Retries" value={a.max_retries ?? 2} low={0} onChange={(n) => arm(i, { max_retries: Math.min(2, n) })} />
            <Line label="Most context tokens" value={a.max_context_tokens === undefined ? "" : String(a.max_context_tokens)} onCommit={(v) => arm(i, { max_context_tokens: v.trim() ? whole(v, 1) : undefined } as Partial<Arm>)} />
            {caps.providers.length > 0 && <Choose label="Provider" value={a.provider ?? ""} onChange={(v) => arm(i, { provider: v || undefined } as Partial<Arm>)} options={[{ value: "", label: "None" }, ...caps.providers.map((p) => ({ value: p.alias, label: p.alias }))]} />}</div></details>
          {body.arms.length > 1 && <button type="button" className="link" onClick={() => edit({ arms: body.arms.filter((_, n) => n !== i) })}>Remove</button>}</div>)}
        <button type="button" onClick={() => edit({ arms: [...body.arms, { id: `condition${body.arms.length + 1}`, reader: "coverage", recovery: { kind: "none" }, repeats: 1 }] })}>Add a condition</button></fieldset>
      <fieldset><legend>Limits and records</legend><div className="row-tools">
        <Num label="Most results" value={limits.max_cells ?? 20000} low={1} onChange={(n) => edit({ limits: { ...limits, max_cells: n } })} /><Num label="Most outside calls" value={limits.max_remote_calls ?? 0} low={0} onChange={(n) => edit({ limits: { ...limits, max_remote_calls: n } })} />
        <Line label="Most cost in US dollars" value={limits.max_cost_usd ?? "0"} onCommit={(v) => edit({ limits: { ...limits, max_cost_usd: v.trim() } })} /><Num label="Seed" value={body.seed} low={0} onChange={(n) => edit({ seed: n })} />
        <Choose label="Order of memories" value={body.ordering ?? "source"} onChange={(v) => onChange(cut({ ...body, ordering: v, order_blocks: v === "source" ? undefined : body.order_blocks } as DesignBody))} options={[{ value: "source", label: "As in the history" }, { value: "balanced", label: "Balanced" }]} />
        {body.ordering === "balanced" && <Num label="Different orders" value={body.order_blocks ?? 2} low={1} onChange={(n) => edit({ order_blocks: n })} />}</div>
        <Line label="Supplied choices, such as mine = m01 m02" value={Object.entries(body.supplied ?? {}).map(([k, v]) => `${k} = ${v.join(" ")}`).join("; ")} onCommit={(v) => edit({ supplied: Object.fromEntries(v.split(";").map((p) => p.split("=")).filter((p) => p.length === 2 && p[0]!.trim()).map(([k, s]) => [k!.trim(), parseSet(s!)])) })} hint="A set you already picked, to compare with the best one." />
        <label className="check"><input type="checkbox" checked={Boolean(body.retain_content)} onChange={(e) => edit({ retain_content: e.target.checked })} />Keep prompts and answers in the run folder</label>
        {body.retain_content && <p className="notice">Private text will be saved on this computer with the run. It is needed only to regrade answers later.</p>}</fieldset>
      <Json label="Edit everything as JSON" value={body} check={(x) => (isDesign(x) ? null : "This needs a list of arms, each with a recovery.")} onChange={(x) => onChange(x as DesignBody)} />
    </div>
  );
}
const Num = ({ label, value, low, onChange }: { label: string; value: number; low: number; onChange: (n: number) => void }) => <label className="choose"><span>{label}</span><input type="number" min={low} value={value} onChange={(e) => onChange(whole(e.target.value, low))} /></label>;
/** Free text is applied when the field is left, so half-typed values never reach the design. */
const Line = ({ label, value, onCommit, hint }: { label: string; value: string; onCommit: (v: string) => void; hint?: string }) => <label className="choose"><span>{label}</span><input key={value} defaultValue={value} onBlur={(e) => { if (e.target.value !== value) onCommit(e.target.value); }} />{hint && <span className="caption">{hint}</span>}</label>;
