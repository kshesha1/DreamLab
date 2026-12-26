import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { CreditBars } from "../experiment/controls";
import type { Explanation, Study } from "../model/api";
import { plural, toNumber } from "../model/format";
import type { RowScope } from "../sources/studio";
import { cell, Choose, Empty, Loading, Panel, SetTags, setLabel, Trouble, useSource, useTable, Value } from "./parts";
import { amount, sameSet, show, term } from "./terms";

interface Props { study: Study; arm: string; law: string; active: readonly string[]; task: string | null; onChoose: (ids: readonly string[]) => void }

/** Which facts work together: one named target, one named scope, exactly as the engine reports it. */
export function Attribution({ study, arm, law, active, task }: Props) {
  const source = useSource();
  const [scope, setScope] = useState<string>(task ? `task:${task}` : "law");
  const [picked, setPicked] = useState<string>("active");
  const order = study.memories.map((m) => m.id);
  const extra = study.targets.filter((t) => !sameSet(t, active));
  const target = picked === "active" ? active.filter((i) => !study.background.includes(i)) : extra[Number(picked)] ?? active;
  const row: RowScope = scope === "law" ? { kind: "law", id: law } : { kind: "task", id: scope.slice(5) };
  const q = useQuery({ queryKey: ["explain", study.analysis, study.revision, arm, target, row, null], enabled: target.length > 0, queryFn: ({ signal }) => source.explain(study.analysis, arm, target, row, null, signal) });
  return (
    <Panel title="Which facts work together?" note="Splits one set's total gain between its facts. This is not the effect of dropping a fact."
      actions={<div className="row-tools"><Choose label="Set" value={picked} onChange={setPicked} options={[{ value: "active", label: `Current: ${setLabel(active)}` }, ...extra.map((t, i) => ({ value: String(i), label: setLabel(t) }))]} />
        <Choose label="Measured on" value={scope} onChange={setScope} options={[{ value: "law", label: `All requests, ${law}` }, ...study.tasks.map((t) => ({ value: `task:${t.id}`, label: t.id }))]} /></div>}>
      {target.length === 0 ? <Empty>Keep at least one memory to split its credit.</Empty> : q.isPending ? <Loading what="the credit" /> : q.error ? <Trouble error={q.error} /> : <Result study={study} x={q.data} order={order} row={row} />}
    </Panel>
  );
}

function Result({ study, x, order, row }: { study: Study; x: Explanation; order: readonly string[]; row: RowScope }) {
  const gain = amount(x.targetScore) !== null && amount(x.baseline) !== null;
  return (
    <div className="columns">
      <div>
        <dl className="figures"><div><dt>Before adding the set</dt><dd><Value m={x.baseline} /></dd></div><div><dt>With the whole set</dt><dd><Value m={x.targetScore} /></dd></div></dl>
        <p className="caption">{x.background.length ? <>Always kept: <SetTags ids={x.background} order={order} /></> : "Nothing else is kept."} {term(x.scope)}{x.draws !== null && ` (${plural(x.draws, "order")})`}.</p>
        {gain && x.shapley.every((c) => c.value.status === "complete") ? <CreditBars caption="Shapley credit" rows={x.shapley.map((c) => ({ id: c.item, label: c.item, value: `${show(c.value)}${c.mcSe ? ` ± ${(toNumber(c.mcSe) * 100).toFixed(1)}` : ""}`, amount: amount(c.value) ?? 0 }))} />
          : <Empty>Credit needs every combination inside this set, and some are missing.</Empty>}
        <p className="caption">Check: the credits add up to the gain{x.efficiencyResidual.status === "complete" && toNumber(x.efficiencyResidual.decimal) !== 0 ? <>, off by <Value m={x.efficiencyResidual} /></> : " exactly"}.</p>
        {x.verification.includes("span_verified") && <p className="caption">Uses provisional requests.</p>}
      </div>
      <div><Pairs study={study} x={x} order={order} row={row} />
        <details><summary>Every combination in this set ({x.operands.length})</summary><div className="scroll" tabIndex={0} role="region" aria-label="Combinations"><table className="data"><thead><tr><th scope="col">Kept</th><th scope="col" className="number">Score</th></tr></thead>
          <tbody>{x.operands.map((o) => <tr key={o.initial.join()}><td><SetTags ids={o.initial} order={order} /></td><td className="number"><Value m={o.value} lineage={o.lineageHandle} /></td></tr>)}</tbody></table></div></details></div>
    </div>
  );
}

function Pairs({ study, x, order, row }: { study: Study; x: Explanation; order: readonly string[]; row: RowScope }) {
  const pairs = x.target.flatMap((a, i) => x.target.slice(i + 1).map((b) => [a, b] as const));
  const [at, setAt] = useState(0);
  const [back, setBack] = useState("0");
  const pair = pairs[Math.min(at, pairs.length - 1)];
  const others = pair ? x.target.filter((i) => !pair.includes(i)) : [];
  const backs = [x.background, ...(others.length ? [order.filter((i) => x.background.includes(i) || others.includes(i))] : [])];
  const ground = backs[Number(back)] ?? backs[0]!;
  const table = useTable(study, "interactions", [{ column: "arm", value: x.arm }, { column: row.kind, value: row.id }, { column: "index", value: "second_difference" }, { column: "pair", value: pair ? [...pair] : [] }, { column: "background", value: [...ground] }], { enabled: Boolean(pair), limit: 1 });
  if (!pair) return <Empty>Pairs need at least two facts.</Empty>;
  const find = (...add: string[]) => x.operands.find((o) => sameSet(o.initial, [...ground, ...add]));
  const cells = [["Neither", find()], [`Only ${pair[0]}`, find(pair[0])], [`Only ${pair[1]}`, find(pair[1])], ["Both", find(...pair)]] as const;
  const got = table.data?.rows[0];
  const second = got ? cell.metric(got.values.value) : null, v = second && amount(second);
  const index = x.interactions.find((r) => r.index === "sii" && sameSet(r.pair, pair));
  return (
    <div className="pair">
      <div className="row-tools">{pairs.length > 1 && <Choose label="Pair" value={String(Math.min(at, pairs.length - 1))} onChange={(i) => setAt(Number(i))} options={pairs.map((p, i) => ({ value: String(i), label: p.join(" and ") }))} />}
        {backs.length > 1 && <Choose label="Also kept" value={back} onChange={setBack} options={backs.map((b, i) => ({ value: String(i), label: setLabel(b) }))} />}</div>
      <table className="data"><caption>Four scores for this pair</caption><tbody>{cells.map(([k, o]) => <tr key={k}><th scope="row">{k}</th><td className="number">{o ? <Value m={o.value} lineage={o.lineageHandle} /> : "Not measured"}</td></tr>)}</tbody></table>
      <dl className="figures">{second && <div><dt>Working together</dt><dd data-testid="second-difference"><Value m={second} lineage={got?.lineageHandle ?? null} sign /></dd></div>}
        {index && <div><dt>{term("sii")}, whole set</dt><dd><Value m={index.value} sign /></dd></div>}</dl>
      {v !== null && v !== undefined && <p className="caption">{v > 0 ? "The two facts are worth more together than apart." : v < 0 ? "Each adds less once the other is there. That does not mean either is harmful." : "Neither changes what the other adds here."}</p>}
      {!second && !table.isPending && <p className="caption">This design did not measure this pair's interaction.</p>}
    </div>
  );
}
