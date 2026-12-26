import { useQuery } from "@tanstack/react-query";
import { createContext, use, useEffect, useRef, type ReactNode } from "react";
import { Icon } from "../app/Icon";
import type { Api, Metric, Study, TableName } from "../model/api";
import { rational } from "../model/format";
import { problemOf, type StudioSource } from "../sources/studio";
import { amount, show, term } from "./terms";

export const Source = createContext<StudioSource | null>(null);
export function useSource(): StudioSource {
  const s = use(Source);
  if (!s) throw new Error("no studio connection");
  return s;
}
/** Opens the calculation behind a value. */
export const Trail = createContext<(handle: string) => void>(() => undefined);

export function Value({ m, lineage, sign }: { m: Metric; lineage?: string | null; sign?: boolean }) {
  const open = use(Trail);
  const v = amount(m), exact = m.status === "complete" ? m.exact : null;
  const text = <span className="value" data-gap={m.status !== "complete" || undefined} data-sign={sign && v !== null ? Math.sign(v) : undefined} title={m.status === "complete" ? (exact ? `Exactly ${rational(exact)}` : undefined) : m.reason}>{show(m)}</span>;
  return lineage ? <button type="button" className="link trace" aria-label={`${show(m)}, show the calculation`} onClick={() => open(lineage)}>{text}</button> : text;
}

export function Trouble({ error, onRetry, children }: { error: unknown; onRetry?: () => void; children?: ReactNode }) {
  const p = problemOf(error);
  return (
    <div className="trouble" role="alert" data-code={p.code}><Icon name="info" />
      <div><p><strong>{sentence(p.message)}</strong></p>{p.remedy && <p>{sentence(p.remedy)}</p>}{p.objectId && <p className="caption">Concerns {p.objectId}.</p>}<Details of={p.details} />{children}</div>
      {onRetry && <button type="button" onClick={onRetry}>Try again</button>}</div>
  );
}
const sentence = (s: string) => { const t = s.charAt(0).toUpperCase() + s.slice(1); return /[.!?]$/.test(t) ? t : `${t}.`; };
function Details({ of }: { of: unknown }) {
  const rows = Array.isArray(of) ? of.slice(0, 8) : of && typeof of === "object" ? Object.entries(of).map(([k, v]) => ({ [k]: v })) : [];
  if (!rows.length) return null;
  const line = (x: unknown) => (x && typeof x === "object" && !Array.isArray(x) ? Object.entries(x).filter(([, v]) => v !== null).map(([k, v]) => `${k.replaceAll("_", " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ") : String(x));
  return <ul className="caption">{rows.map((r, i) => <li key={i}>{line(r)}</li>)}</ul>;
}
export const Loading = ({ what }: { what: string }) => <p className="waiting" role="status"><span className="spinner" aria-hidden="true" />Loading {what}</p>;
export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;

export function Panel({ title, note, actions, children, id }: { title: string; note?: ReactNode; actions?: ReactNode; children: ReactNode; id?: string }) {
  return <section className="panel" id={id} aria-label={title}><div className="panel-head"><div><h2>{title}</h2>{note && <p className="caption">{note}</p>}</div>{actions}</div>{children}</section>;
}

export function Choose({ label, value, options, onChange, disabled }: { label: string; value: string; options: readonly { value: string; label: string }[]; onChange: (v: string) => void; disabled?: boolean }) {
  return <label className="choose"><span>{label}</span><select value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>{options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select></label>;
}
export const SetTags = ({ ids, order }: { ids: readonly string[]; order: readonly string[] }) => ids.length === 0 ? <span className="caption">Nothing</span>
  : <span className="tags">{ids.map((i) => <span key={i} className={`tag tone-${Math.max(0, order.indexOf(i)) % 8}`}>{i}</span>)}</span>;

export interface Filter { column: string; op?: "eq" | "contains" | "missing"; value?: string | boolean | number | string[] | null }
type Sort = { column: string; descending?: boolean };
export function useTable(study: Study, table: TableName, filters: Filter[], opts: { sort?: Sort | null; cursor?: string | null; limit?: number; enabled?: boolean } = {}) {
  const source = useSource();
  const body = { table, filters: filters.map((f) => ({ op: "eq" as const, value: null, ...f })), sort: opts.sort ? { descending: false, ...opts.sort } : null, cursor: opts.cursor ?? null, limit: opts.limit ?? 200 };
  return useQuery({ queryKey: ["table", study.analysis, study.revision, body], enabled: opts.enabled ?? true, queryFn: ({ signal }) => source.table(study.analysis, body, signal) });
}

/** Typed access to one table row. */
export const cell = {
  metric: (v: unknown): Metric => (v && typeof v === "object" && "status" in v ? (v as Metric) : { status: "unavailable", reason: "Not reported for this row." }),
  set: (v: unknown): string[] => (Array.isArray(v) ? (v as string[]) : []),
  sets: (v: unknown): string[][] => (Array.isArray(v) ? (v as string[][]) : []),
  text: (v: unknown): string => (typeof v === "string" ? v : ""),
};
export function Cell({ column, value, order, lineage }: { column: Api["ColumnRef"]; value: unknown; order: readonly string[]; lineage?: string | null | undefined }) {
  if (column.kind === "metric") return <Value m={cell.metric(value)} lineage={lineage ?? null} sign={cell.metric(value).status === "complete" && (cell.metric(value) as Api["Measured"]).unit === "difference"} />;
  if (value === null || value === undefined) return <span className="caption">None</span>;
  switch (column.kind) {
    case "set": return <SetTags ids={cell.set(value)} order={order} />;
    case "sets": return cell.sets(value).length ? <span className="tags">{cell.sets(value).map((s) => <span key={s.join()} className="tag">{setLabel(s)}</span>)}</span> : <span className="caption">None</span>;
    case "flag": return <>{value ? "Yes" : "No"}</>;
    case "json": return <code>{typeof value === "object" ? Object.entries(value).map(([k, v]) => `${k} ${String(v)}`).join(", ") : String(value)}</code>;
    case "text": return <>{ENGINE_WORDS.has(column.name) ? term(String(value)) : String(value)}</>;
    default: return <>{String(value)}</>;
  }
}
/** Only engine vocabulary is translated. Names chosen by a person are shown exactly as written. */
const ENGINE_WORDS = new Set(["score_kind", "evidence_type", "label", "status", "comparison", "row_type", "index", "scope", "method", "family", "recovery", "mix_origin"]);
export const setLabel = (s: readonly string[]) => (s.length ? s.join(" + ") : "Nothing");

export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current, from = document.activeElement as HTMLElement | null;
    if (d && !d.open) d.showModal?.();
    return () => { d?.close?.(); from?.focus?.(); };
  }, []);
  return (
    <dialog ref={ref} className={wide ? "dialog wide-dialog" : "dialog"} aria-labelledby="dialog-title" onCancel={(e) => { e.preventDefault(); onClose(); }} onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="dialog-body"><div className="panel-head"><h2 id="dialog-title">{title}</h2><button type="button" className="quiet" aria-label="Close" onClick={onClose}><Icon name="close" /></button></div>{children}</div>
    </dialog>
  );
}
