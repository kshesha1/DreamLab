import { useQuery } from "@tanstack/react-query";
import type { Study } from "../model/api";
import { rational } from "../model/format";
import { cell, Choose, Empty, Loading, Panel, SetTags, setLabel, Trouble, useSource, useTable, Value } from "./parts";
import { sameSet, term } from "./terms";

interface Props { study: Study; arm: string; law: string; active: readonly string[]; versus: readonly string[] | null; onPin: (ids: readonly string[]) => void; onLaw: (id: string) => void }

/** Does a different mix of requests change the decision? Every law reads the same observations. */
export function Workloads({ study, arm, law, active, versus, onPin, onLaw }: Props) {
  const source = useSource(), order = study.memories.map((m) => m.id);
  const sets = useTable(study, "sets", [{ column: "arm", value: arm }, { column: "law", value: law }, { column: "eligible", value: true }], { sort: { column: "score", descending: true } });
  const options = (sets.data?.rows ?? []).map((r) => cell.set(r.values.set));
  const right = versus && !sameSet(versus, active) ? versus : options.find((s) => !sameSet(s, active)) ?? null;
  const target = active.filter((i) => !study.background.includes(i));
  const q = useQuery({ queryKey: ["explain", study.analysis, study.revision, arm, target, law, right], enabled: right !== null, queryFn: ({ signal }) => source.explain(study.analysis, arm, target, { kind: "law", id: law }, right, signal) });
  const c = q.data?.contrast;
  return (
    <>
      <Panel title="Does the mix of requests change the choice?" note="Two sets, compared request by request. The same measurements are used for every workload."
        actions={<div className="row-tools"><Choose label="Compare with" value={right ? JSON.stringify(right) : ""} onChange={(v) => onPin(JSON.parse(v) as string[])} options={options.filter((s) => !sameSet(s, active)).map((s) => ({ value: JSON.stringify(s), label: setLabel(s) }))} />
          <Choose label="Workload" value={law} onChange={onLaw} options={study.laws.map((w) => ({ value: w.id, label: w.id }))} /></div>}>
        {right === null ? <Empty>This study has only one allowed set.</Empty> : q.isPending ? <Loading what="the comparison" /> : q.error ? <Trouble error={q.error} /> : c && <>
          <div className="scroll" tabIndex={0} role="region" aria-label="Request by request"><table className="data" data-testid="ledger">
            <thead><tr><th scope="col">Request</th><th scope="col" className="number">Weight</th><th scope="col" className="number"><SetTags ids={c.left} order={order} /></th><th scope="col" className="number"><SetTags ids={c.right} order={order} /></th><th scope="col" className="number">Difference</th><th scope="col" className="number">Weighted</th></tr></thead>
            <tbody>{c.ledger.map((r) => <tr key={r.task}><th scope="row">{r.task}</th><td className="number">{rational(r.mass)}</td><td className="number"><Value m={r.left} /></td><td className="number"><Value m={r.right} /></td><td className="number"><Value m={r.difference} sign /></td><td className="number"><Value m={r.weighted} sign /></td></tr>)}</tbody>
            <tfoot><tr><th scope="row" colSpan={5}>{setLabel(c.left)} minus {setLabel(c.right)}</th><td className="number" data-testid="contrast-total"><Value m={c.total} sign /></td></tr></tfoot></table></div>
        </>}
      </Panel>
      <Sensitivity study={study} arm={arm} />
    </>
  );
}

function Sensitivity({ study, arm }: { study: Study; arm: string }) {
  const q = useTable(study, "sensitivity", [{ column: "arm", value: arm }]);
  const rows = q.data?.rows ?? [], pairs = rows.filter((r) => r.values.row_type === "law_pair"), adapt = rows.find((r) => r.values.row_type === "adaptation");
  if (q.isPending) return <Loading what="the workloads" />;
  if (q.error) return <Trouble error={q.error} />;
  if (study.laws.length < 2) return <Panel title="Across workloads"><Empty>This analysis has one workload. Add another with <b>Change the workload</b> on the run page.</Empty></Panel>;
  return (
    <Panel title="Across workloads" note={`How often swapping one memory for another helps under one workload and hurts under the other. ${study.singleTask ? "This study has one request, so this is a diagnostic only." : ""}`}>
      {adapt && <dl className="figures" data-testid="adaptation"><div><dt>One choice for every workload</dt><dd><Value m={cell.metric(adapt.values.common)} /></dd></div><div><dt>Best choice for each workload</dt><dd><Value m={cell.metric(adapt.values.adapted)} /></dd></div>
        <div><dt>Gain from adapting</dt><dd><Value m={cell.metric(adapt.values.gain)} lineage={adapt.lineageHandle} sign /></dd></div></dl>}
      <p className="caption">Mix: {Object.entries(study.mix).map(([k, v]) => `${k} ${rational(v)}`).join(", ")} ({term(study.mixOrigin).toLowerCase()}).</p>
      <div className="scroll" tabIndex={0} role="region" aria-label="Workload pairs"><table className="data"><thead><tr><th scope="col">Workloads</th><th scope="col" className="number">Swaps</th><th scope="col" className="number">Reverse</th><th scope="col" className="number">Agree</th><th scope="col" className="number">Tie</th><th scope="col" className="number">Reverse by more than {rational(study.epsilon)}</th><th scope="col">Best sets</th></tr></thead>
        <tbody>{pairs.map((r) => <tr key={`${r.values.law_left} ${r.values.law_right}`}><th scope="row">{cell.text(r.values.law_left)} and {cell.text(r.values.law_right)}</th>{(["swaps", "flip", "same", "tie", "practical_flip"] as const).map((k) => <td key={k} className="number">{String(r.values[k] ?? "None")}</td>)}
          <td>{cell.sets(r.values.winners_left).map(setLabel).join(", ") || "None"} / {cell.sets(r.values.winners_right).map(setLabel).join(", ") || "None"}{cell.sets(r.values.winner_overlap).length > 0 && <span className="caption"> (shared: {cell.sets(r.values.winner_overlap).map(setLabel).join(", ")})</span>}</td></tr>)}</tbody></table></div>
    </Panel>
  );
}
