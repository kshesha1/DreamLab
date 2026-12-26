import { useState } from "react";
import type { Study, TableName } from "../model/api";
import { Cell, Choose, Empty, Loading, Panel, Trouble, useTable, type Filter } from "./parts";

const LABEL: Record<TableName, string> = { cells: "Scores by request", sets: "Scores by set", marginals: "Effect of adding one memory", swaps: "Effect of swapping", shapley: "Shapley credit", interactions: "Pair interactions", budget_marginals: "Average effect within the budget", frontier: "Decision benchmarks", recovery: "Lookup changes", sensitivity: "Workload sensitivity" };
const COLUMN: Record<string, string> = { set: "Memories", item_i: "Memory", item_j: "Instead of", score_i: "Score with it", score_j: "Score with other", mc_se: "Sampling error", replicate_se: "Repeat error", replicate_sd: "Repeat spread", planned_k: "Planned", observed_k: "Observed", E: "Start empty", P: "Supplied", B: "Best fixed", W: "After request", arm: "Condition", law: "Workload", task: "Request", label: "Best is", baseline_arm: "Baseline condition", treatment_arm: "Lookup condition", law_left: "First workload", law_right: "Second workload", player: "Memory", aliases_all_sets: "Shared by every set", order_count: "Orders", rho_low: "Lookup works from", rho_high: "to" };
const title = (c: string) => COLUMN[c] ?? (c.charAt(0).toUpperCase() + c.slice(1)).replaceAll("_", " ");

export function Tables({ study }: { study: Study }) {
  const names = (Object.keys(LABEL) as TableName[]).filter((t) => study.tables[t]);
  const [table, setTable] = useState<TableName>("sets");
  const [arm, setArm] = useState(""), [law, setLaw] = useState(""), [item, setItem] = useState("");
  const [sort, setSort] = useState<{ column: string; descending: boolean } | null>(null);
  const [pages, setPages] = useState<(string | null)[]>([null]);
  const info = study.tables[table]!, columns = info.columns, has = (c: string) => columns.some((x) => x.name === c);
  const setColumn = ["set", "background", "target", "pair"].find(has);
  const filters: Filter[] = [...(arm && has("arm") ? [{ column: "arm", value: arm }] : []), ...(law && has("law") ? [{ column: "law", value: law }] : []), ...(item && setColumn ? [{ column: setColumn, op: "contains" as const, value: item }] : [])];
  const fresh = <T,>(f: (v: T) => void) => (v: T) => { setPages([null]); f(v); };
  const q = useTable(study, table, filters, { sort, cursor: pages[pages.length - 1] ?? null, limit: 50 });
  const order = study.memories.map((m) => m.id), start = (pages.length - 1) * 50;
  return (
    <Panel title="All measurements" note={info.available ? `${info.rows.toLocaleString("en-US")} rows in this table.` : undefined}
      actions={<div className="row-tools"><Choose label="Table" value={table} onChange={fresh((v: string) => { setTable(v as TableName); setSort(null); })} options={names.map((n) => ({ value: n, label: LABEL[n] }))} />
        {has("arm") && <Choose label="Condition" value={arm} onChange={fresh(setArm)} options={[{ value: "", label: "All" }, ...study.arms.map((a) => ({ value: a.id, label: a.id }))]} />}
        {has("law") && <Choose label="Workload" value={law} onChange={fresh(setLaw)} options={[{ value: "", label: "All" }, ...study.laws.map((w) => ({ value: w.id, label: w.id }))]} />}
        {setColumn && <Choose label="Includes" value={item} onChange={fresh(setItem)} options={[{ value: "", label: "Any memory" }, ...order.map((i) => ({ value: i, label: i }))]} />}</div>}>
      {!info.available ? <Empty>This design did not produce this table.</Empty> : q.isPending ? <Loading what="the table" /> : q.error ? <Trouble error={q.error} onRetry={() => setPages([null])} /> : <>
        <div className="scroll tall" tabIndex={0} role="region" aria-label={LABEL[table]}><table className="data" data-testid="table"><thead><tr>{columns.map((c) => <th key={c.name} scope="col" className={c.kind === "metric" || c.kind === "count" ? "number" : undefined} aria-sort={sort?.column === c.name ? (sort.descending ? "descending" : "ascending") : undefined}>
          {["metric", "count", "text", "flag"].includes(c.kind) ? <button type="button" className="sort" onClick={() => { setPages([null]); setSort(sort?.column === c.name ? (sort.descending ? { column: c.name, descending: false } : null) : { column: c.name, descending: true }); }}>{title(c.name)}</button> : title(c.name)}</th>)}</tr></thead>
          <tbody>{q.data.rows.map((r, i) => <tr key={i}>{columns.map((c, n) => <td key={c.name} className={c.kind === "metric" || c.kind === "count" ? "number" : undefined}><Cell column={c} value={r.values[c.name]} order={order} lineage={n === columns.findIndex((k) => k.kind === "metric" && (r.values[k.name] as { status?: string } | null)?.status === "complete") ? r.lineageHandle : null} /></td>)}</tr>)}</tbody></table></div>
        {q.data.total === 0 && <Empty>No rows match.</Empty>}
        <div className="pager"><span className="caption">{q.data.total ? `${start + 1} to ${start + q.data.rows.length} of ${q.data.total.toLocaleString("en-US")}` : ""}</span>{pages.length > 1 && <button type="button" onClick={() => setPages(pages.slice(0, -1))}>Previous</button>}{q.data.nextCursor && <button type="button" onClick={() => setPages([...pages, q.data.nextCursor])}>Next</button>}</div>
      </>}
    </Panel>
  );
}
