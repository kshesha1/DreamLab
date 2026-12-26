import { useState } from "react";
import type { Study, TablePage } from "../model/api";
import { listWords, percent, plural } from "../model/format";
import { cell, Choose, Empty, Loading, Panel, SetTags, setLabel, Trouble, useTable, Value } from "./parts";
import { EvidenceLists } from "./Lineage";
import { term } from "./terms";

type Row = TablePage["rows"][number];
interface Props { study: Study; arm: string; law: string; active: readonly string[]; onTask: (id: string) => void }

/** What a lookup changed, for the same starting memories. */
export function Recovery({ study, arm, law, active }: Props) {
  const pairs = study.recoveryPairs;
  const [at, setAt] = useState(() => String(Math.max(0, pairs.findIndex((p) => p.treatment === arm))));
  const [open, setOpen] = useState<string | null>(null);
  const pair = pairs[Number(at)], order = study.memories.map((m) => m.id);
  const q = useTable(study, "recovery", pair ? [{ column: "baseline_arm", value: pair.baseline }, { column: "treatment_arm", value: pair.treatment }, { column: "set", value: [...active] }] : [], { enabled: Boolean(pair) });
  if (!pair) return <Panel title="What did the lookup change?"><Empty>This design has no pair of conditions that differ only in lookup.</Empty></Panel>;
  const rows = q.data?.rows ?? [], total = rows.find((r) => r.values.law === law), tasks = rows.filter((r) => r.values.task);
  const before = study.arms.find((a) => a.id === pair.baseline)!, after = study.arms.find((a) => a.id === pair.treatment)!;
  const differ = [before.reader !== after.reader && "the reader", before.finalLimit !== after.finalLimit && "the final size limit", before.renderer !== after.renderer && "the layout"].filter((x): x is string => Boolean(x));
  return (
    <Panel title="What did the lookup change?" note={<>Both start with {setLabel(active)}. {term(pair.comparison)}.</>} actions={<Choose label="Compare" value={at} onChange={setAt} options={pairs.map((p, i) => ({ value: String(i), label: `${p.treatment} against ${p.baseline}` }))} />}>
      {differ.length > 0 && <p className="notice">These conditions also differ in {listWords(differ)}, so the change is not only the lookup.</p>}
      {q.isPending ? <Loading what="the lookup results" /> : q.error ? <Trouble error={q.error} /> : rows.length === 0 ? <Empty>This pair was not measured for the current set.</Empty> : <>
        {total && <dl className="figures" data-testid="recovery-total"><div><dt>{pair.baseline}</dt><dd><Value m={cell.metric(total.values.baseline_score)} /></dd></div><div><dt>{pair.treatment}</dt><dd><Value m={cell.metric(total.values.treatment_score)} /></dd></div>
          <div><dt>Change on {law}</dt><dd><Value m={cell.metric(total.values.difference)} lineage={total.lineageHandle} sign /></dd></div><Shares row={total} /></dl>}
        <div className="scroll" tabIndex={0} role="region" aria-label="Lookup by request"><table className="data"><thead><tr><th scope="col">Request</th><th scope="col" className="number">Before</th><th scope="col" className="number">After</th><th scope="col" className="number">Change</th><th scope="col">Search</th></tr></thead>
          <tbody>{tasks.map((r) => { const id = cell.text(r.values.task); return <tr key={id}><th scope="row">{id}</th><td className="number"><Value m={cell.metric(r.values.baseline_score)} /></td><td className="number"><Value m={cell.metric(r.values.treatment_score)} /></td><td className="number"><Value m={cell.metric(r.values.difference)} lineage={r.lineageHandle} sign /></td>
            <td>{r.values.final ? <button type="button" className="link" aria-expanded={open === id} onClick={() => setOpen(open === id ? null : id)}>{plural(cell.set(r.values.admitted).length, "fact")} added</button> : <span className="caption">No search to show</span>}</td></tr>; })}</tbody></table></div>
        {open && tasks.filter((r) => r.values.task === open).map((r) => <div key={open} className="inset" data-testid="search-evidence"><h3>{open}</h3><EvidenceLists order={order} e={{ initial: cell.set(r.values.set), ranked: [], fetched: cell.set(r.values.fetched), admitted: cell.set(r.values.admitted), evicted: cell.set(r.values.evicted), final: cell.set(r.values.final), stop: cell.text(r.values.stop) || null, coveredFinal: null, missingAfter: typeof r.values.missing_after === "number" ? r.values.missing_after : null }} />
          {typeof r.values.missing_before === "number" && <p className="caption">{plural(r.values.missing_before, "needed fact")} missing before the search.</p>}{!r.values.final && <SetTags ids={[]} order={order} />}</div>)}
      </>}
    </Panel>
  );
}
function Shares({ row }: { row: Row }) {
  const rows = [["Rescued", "rescue"], ["Harmed", "harm"], ["Right both times", "both_correct"], ["Wrong both times", "both_wrong"]] as const;
  return rows.map(([label, key]) => { const m = cell.metric(row.values[key]); return m.status === "complete" ? <div key={key}><dt>{label}</dt><dd>{percent(m.decimal)}</dd></div> : null; });
}
