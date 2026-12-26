import { useEffect, useMemo, useState } from "react";
import type { Study, TablePage } from "../model/api";
import { percent, rational, toNumber } from "../model/format";
import { cell, Empty, Loading, Panel, setLabel, Trouble, useTable, Value } from "./parts";
import { term } from "./terms";

type Row = TablePage["rows"][number]["values"];
const TERMS = [["E", "Start empty"], ["P", "Supplied choice"], ["B", "Best fixed choice"], ["W", "Choose after the request"], ["selection_gap", "Better fixed choice"], ["commitment_gap", "Cost of deciding early"], ["preload_gain", "Gain over starting empty"]] as const;

/** How costly is deciding early? Benchmarks come from the engine; the drawing adds nothing between tested points. */
export function Frontier({ study, arm, law }: { study: Study; arm: string; law: string }) {
  const q = useTable(study, "frontier", [{ column: "law", value: law }]);
  const rows = (q.data?.rows ?? []).map((r) => r.values), mine = rows.filter((r) => r.row_type === "arm" && r.arm === arm), supplied = rows.filter((r) => r.row_type === "supplied" && r.arm === arm), folds = rows.filter((r) => r.row_type === "cross_fit" && r.arm === arm);
  const best = supplied.length ? supplied : mine;
  if (q.isPending) return <Loading what="the benchmarks" />;
  if (q.error) return <Trouble error={q.error} />;
  return (
    <>
      <Panel title="How costly is deciding early?" note="Compares a choice made in advance with one made after seeing the request, under the same condition and workload.">
        {best.length === 0 ? <Empty>This design did not produce these benchmarks.</Empty> : best.map((r, i) => (
          <div key={i}>{r.supplied_name ? <p className="caption">Supplied choice “{cell.text(r.supplied_name)}”: {setLabel(cell.set(r.supplied))}</p> : null}
            <dl className="figures" data-testid="frontier">{TERMS.map(([k, label]) => cell.metric(r[k]).status === "complete" ? <div key={k}><dt>{label}</dt><dd><Value m={cell.metric(r[k])} sign={k.includes("_")} /></dd></div> : null)}</dl>
            <p className="caption">{term(cell.text(r.label))}: {cell.sets(r.winners).map(setLabel).join(", ") || "none"}{typeof r.tie_count === "number" && r.tie_count > 1 && ` (${r.tie_count} tied)`}. {study.completeFamily ? "Every allowed set was measured." : "Only some allowed sets were measured."}</p></div>
        ))}
        {folds.length > 0 && <div className="inset"><h3>Tested on held-out repeats</h3><p className="caption">The choice is made on some repeats and scored on the rest, so a gap can be slightly negative.</p>{folds.map((r, i) => <dl key={i} className="figures">{TERMS.map(([k, label]) => cell.metric(r[k]).status === "complete" ? <div key={k}><dt>{label}</dt><dd><Value m={cell.metric(r[k])} sign={k.includes("_")} /></dd></div> : null)}</dl>)}</div>}
      </Panel>
      <Curve rows={rows} />
    </>
  );
}

const H = 272, L = 46, R = 132, T = 14, B = 50;
const y = (v: number) => T + (1 - v) * (H - T - B);

/** The drawing is as wide as its box, so its text stays the same size on a phone. */
function useWidth() {
  const [box, setBox] = useState<HTMLDivElement | null>(null), [width, setWidth] = useState(640);
  useEffect(() => {
    if (!box || typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(([e]) => { if (e && e.contentRect.width > 0) setWidth(Math.round(Math.max(260, e.contentRect.width))); });
    seen.observe(box);
    return () => seen.disconnect();
  }, [box]);
  return [setBox, width] as const;
}

function Curve({ rows }: { rows: Row[] }) {
  const [at, setAt] = useState<number | null>(null), [box, W] = useWidth();
  const x = (v: number) => L + v * (W - L - R);
  const num = (r: Row, k: string) => { const m = cell.metric(r[k]); return m.status === "complete" ? toNumber(m.decimal) : null; };
  const { grid, spans, ties } = useMemo(() => ({
    grid: rows.filter((r) => r.row_type === "grid").map((r) => ({ rho: num(r, "rho_low")!, b: num(r, "B"), w: num(r, "W"), r })).sort((p, q) => p.rho - q.rho),
    spans: rows.filter((r) => r.row_type === "envelope_interval").map((r) => ({ from: num(r, "rho_low")!, to: num(r, "rho_high")!, b0: num(r, "B")!, b1: num(r, "B_high")!, r })).sort((p, q) => p.from - q.from),
    ties: rows.filter((r) => r.row_type === "envelope_point").map((r) => ({ rho: num(r, "rho_low")!, b: num(r, "B")!, r })),
  }), [rows]);
  if (!grid.length) return null;
  const spot = at === null ? null : grid[at]!;
  const last = grid[grid.length - 1]!, lift = last.b !== null && last.w !== null && Math.abs(y(last.b) - y(last.w)) < 18 ? 18 : 0;
  return (
    <Panel title="If the lookup worked more often" note="A calculated benchmark for one ideal lookup. Dots are the tested rates.">
      <div className="chart" ref={box}><svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Best fixed choice and choice after the request, by lookup success rate. The table below has every value."
        onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(), v = (((e.clientX - r.left) / r.width) * W - L) / (W - L - R); setAt(grid.reduce((best, g, i) => (Math.abs(g.rho - v) < Math.abs(grid[best]!.rho - v) ? i : best), 0)); }} onPointerLeave={() => setAt(null)}>
        {[0, 0.5, 1].map((v) => <g key={v}><line className="gridline" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text className="axis" x={L - 8} y={y(v) + 4} textAnchor="end">{v * 100}%</text><text className="axis" x={x(v)} y={H - 30} textAnchor="middle">{v * 100}%</text></g>)}
        <text className="axis" x={x(0.5)} y={H - 8} textAnchor="middle">How often the lookup works</text>
        {spot && <line className="cross" x1={x(spot.rho)} x2={x(spot.rho)} y1={T} y2={H - B} />}
        {spans.map((s, i) => <line key={i} className="series-b" x1={x(s.from)} y1={y(s.b0)} x2={x(s.to)} y2={y(s.b1)} />)}
        {grid.map((g, i) => <g key={i}>{g.w !== null && <circle className="dot-w" cx={x(g.rho)} cy={y(g.w)} r={at === i ? 6 : 4.5} />}{g.b !== null && <circle className="dot-b" cx={x(g.rho)} cy={y(g.b)} r={at === i ? 6 : 4.5} />}</g>)}
        {ties.map((t, i) => <circle key={i} className="tie" cx={x(t.rho)} cy={y(t.b)} r="8" />)}
        {last.w !== null && <g className="end"><circle className="dot-w" cx={W - R + 18} cy={y(last.w)} r="4" /><text x={W - R + 28} y={y(last.w) + 4}>After request</text></g>}
        {last.b !== null && <g className="end"><circle className="dot-b" cx={W - R + 18} cy={y(last.b) + lift} r="4" /><text x={W - R + 28} y={y(last.b) + lift + 4}>Best fixed</text></g>}
      </svg>
        <p className="caption chart-read" aria-live="off">{spot ? <>When it works {percent(String(spot.rho), 0)} of the time: best fixed choice {spot.b === null ? "unavailable" : percent(String(spot.b))}, choice after the request {spot.w === null ? "unavailable" : percent(String(spot.w))}.</> : "Rings mark rates where the best set changes and sets tie."}</p></div>
      <details><summary>Values</summary><div className="scroll" tabIndex={0} role="region" aria-label="Lookup rate values"><table className="data"><thead><tr><th scope="col">Lookup works</th><th scope="col" className="number">Best fixed choice</th><th scope="col">Best sets</th></tr></thead>
        <tbody>{ties.map((t, i) => <tr key={`t${i}`}><th scope="row">Exactly {exact(t.r, "rho_low")}</th><td className="number"><Value m={cell.metric(t.r.B)} /></td><td>{cell.sets(t.r.winners).map(setLabel).join(", ")}</td></tr>)}{grid.map((g, i) => <tr key={i}><th scope="row">{exact(g.r, "rho_low")} (tested)</th><td className="number"><Value m={cell.metric(g.r.B)} /></td><td>{cell.sets(g.r.winners).map(setLabel).join(", ")}</td></tr>)}</tbody></table></div></details>
    </Panel>
  );
}
const exact = (r: Row, k: string) => { const m = cell.metric(r[k]); return m.status === "complete" ? rational(m.exact ?? m.decimal) : "unknown"; };
