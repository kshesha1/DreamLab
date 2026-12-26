import { useState } from "react";
import { Icon } from "../app/Icon";
import type { Snapshot, Study, TaskResult } from "../model/api";
import { points, rational, toNumber } from "../model/format";
import { amount, show, term } from "./terms";

export const MARK: Record<TaskResult["presentation"], { icon: "check" | "gap" | "search" | "partial" | "question"; word: string; status: "covered" | "missing" | "recovered" | "partial" | "unknown" }> = {
  covered: { icon: "check", word: "Covered", status: "covered" }, missing_support: { icon: "gap", word: "Missing a fact", status: "missing" }, recoverable: { icon: "search", word: "Recovered by lookup", status: "recovered" },
  fractional: { icon: "partial", word: "Partly covered", status: "partial" }, behavior: { icon: "partial", word: "Graded", status: "partial" }, unknown: { icon: "question", word: "Unknown", status: "unknown" },
};
type Order = "source" | "effect" | "cost";

interface Props {
  study: Study; view: Snapshot; text: Readonly<Record<string, string>>; pinned: readonly string[];
  onToggle: (id: string) => void; onInspect: (id: string) => void; onTask: (id: string) => void; onPage: (cursor: string | null) => void; paged: boolean;
}

/** Memories down, requests across. Totals come from the engine and always use every request, whatever is shown. */
export function Matrix({ study, view, text, onToggle, onInspect, onTask, onPage, paged, pinned }: Props) {
  const [order, setOrder] = useState<Order>("source");
  const focus = view.focus?.task;
  const rows = view.items.map((r, i) => ({ r, i, cost: study.memories[i]!.cost, by: amount(r.delta) }));
  if (order === "effect") rows.sort((a, b) => (b.by ?? -Infinity) - (a.by ?? -Infinity) || a.i - b.i);
  if (order === "cost") rows.sort((a, b) => a.cost - b.cost || a.i - b.i);
  const top = Math.max(1e-9, ...view.items.flatMap((r) => [r.delta, ...Object.values(r.tasks)]).map((m) => Math.abs(amount(m) ?? 0)));
  const shade = (v: number | null) => (v === null || v === 0 ? undefined : { background: `color-mix(in srgb, var(--${v > 0 ? "covered" : "missing"}) ${Math.round(8 + 34 * Math.min(1, Math.abs(v) / top))}%, transparent)` });
  const head = (id: Order, label: string) => <button type="button" className="sort" aria-pressed={order === id} onClick={() => setOrder(id)}>{label}</button>;
  return (
    <div className="matrix-wrap">
      <div className="row-tools"><span className="caption">Sort memories by</span><span className="segments" role="group" aria-label="Sort memories">{head("source", "Order in history")}{head("effect", "Effect")}{head("cost", "Cost")}</span>
        <span className="caption">Each cell is the change from keeping that memory, with the others fixed.</span></div>
      <div className="scroll" tabIndex={0} role="region" aria-label="Memories by request">
        <table className="data matrix" data-testid="matrix">
          <thead>
            <tr><th scope="col" className="sticky">Request</th><th scope="col">Overall</th>
              {view.tasks.map((t) => <th key={t.task} scope="col" data-status={MARK[t.presentation].status} aria-current={t.task === focus || undefined} className={pinned.includes(t.task) ? "pinned" : undefined}>
                <button type="button" className="column" id={`task-${t.task}`} onClick={() => onTask(t.task)}><span>{t.task}<Icon name="chevron" /></span>
                  <span className="status"><Icon name={MARK[t.presentation].icon} />{show(t.score)}</span><span className="caption">weight {rational(t.weight)}{toNumber(t.weight) === 0 && ", not counted"}</span>
                  {t.verification === "span_verified" && <span className="caption">{term(t.verification)}</span>}</button></th>)}</tr>
          </thead>
          <tbody>{rows.map(({ r, cost, i }) => {
            const inspected = view.impact?.item === r.item;
            return <tr key={r.item} aria-current={inspected || undefined}>
              <th scope="row" className="sticky"><span className={`memory tone-${i % 8}`}>
                <button type="button" className="keep" aria-pressed={r.active} aria-label={`Keep ${r.item}`} onClick={() => onToggle(r.item)}><Icon name={r.active ? "check" : "plus"} /></button>
                <button type="button" className="name" onClick={() => onInspect(r.item)}><b>{r.item}</b>{text[r.item] ? <span className="caption clamp">{text[r.item]}</span> : null}{study.budget.unit === "cost" && <span className="caption">cost {cost}</span>}</button></span></th>
              {r.delta.status === "unmeasured" && view.tasks.every((t) => r.tasks[t.task]?.status === "unmeasured")
                ? <td className="whole caption" colSpan={view.tasks.length + 1}>{r.active ? "Dropping" : "Adding"} only {r.item} was not measured. Press {r.active ? "its check mark" : "plus"} to see sets {r.active ? "without" : "with"} it.</td>
                : <><td className="number" style={shade(amount(r.delta))}>{delta(r.delta)}</td>
              {view.tasks.map((t) => <td key={t.task} className="number" style={shade(amount(r.tasks[t.task]!))}>{delta(r.tasks[t.task]!)}</td>)}</>}
            </tr>;
          })}</tbody>
        </table>
      </div>
      {(view.nextTaskCursor || paged) && <div className="pager"><span className="caption">Showing {view.tasks.length} of {view.totalTasks} requests. The score uses all {view.totalTasks}.</span>
        {paged && <button type="button" onClick={() => onPage(null)}>First requests</button>}{view.nextTaskCursor && <button type="button" onClick={() => onPage(view.nextTaskCursor)}>More requests</button>}</div>}
    </div>
  );
}
function delta(m: Snapshot["items"][number]["delta"]) {
  return m.status === "complete" ? <span>{points(m.decimal)}</span> : <span className="caption" title={m.reason}>{show(m)}</span>;
}
