import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Icon } from "../app/Icon";
import type { Api, Study } from "../model/api";
import { plural, rational } from "../model/format";
import { Dialog, Loading, SetTags, Trouble, useSource, Value } from "./parts";
import { term } from "./terms";

/** Walks one calculation at a time, from a reported value down to its trials. */
export function Lineage({ study, handle, onClose }: { study: Study; handle: string; onClose: () => void }) {
  const source = useSource();
  const [path, setPath] = useState([handle]);
  const [cursor, setCursor] = useState<string | null>(null);
  const at = path[path.length - 1]!;
  const go = (next: string[]) => { setCursor(null); setPath(next); };
  const q = useQuery({ queryKey: ["lineage", study.analysis, study.revision, at, cursor], queryFn: ({ signal }) => source.lineage(study.analysis, at, cursor, signal) });
  const order = study.memories.map((m) => m.id);
  return (
    <Dialog title="How this was calculated" onClose={onClose} wide>
      {path.length > 1 && <button type="button" className="link" onClick={() => go(path.slice(0, -1))}><Icon name="back" />Previous step</button>}
      {q.isPending && <Loading what="the calculation" />}
      {q.error && <Trouble error={q.error} />}
      {q.data && <>
        <p className="lineage-title">{q.data.label}</p>
        <p><Value m={q.data.value} /> <span className="caption">from {plural(q.data.total, "input")} · <code>{q.data.formula}</code></span></p>
        <div className="scroll" tabIndex={0} role="region" aria-label="Inputs"><table className="data"><thead><tr><th scope="col">Input</th><th scope="col" className="number">Multiplied by</th><th scope="col" className="number">Value</th></tr></thead>
          <tbody>{q.data.operands.map((o, i) => <tr key={i}><td>{o.trial ? <Trial t={o.trial} order={order} /> : o.lineageHandle ? <button type="button" className="link" onClick={() => go([...path, o.lineageHandle!])}>{o.label}<Icon name="chevron" /></button> : o.label}</td>
            <td className="number">{rational(o.coefficient)}</td><td className="number"><Value m={o.value} /></td></tr>)}</tbody></table></div>
        {q.data.nextCursor && <button type="button" onClick={() => setCursor(q.data.nextCursor)}>More inputs</button>}
      </>}
    </Dialog>
  );
}

function Trial({ t, order }: { t: Api["TrialView"]; order: readonly string[] }) {
  return (
    <details><summary>Trial for {t.task}, repeat {t.repeat + 1}{t.shared && " (shared result)"}</summary>
      <dl className="facts"><div><dt>Condition</dt><dd>{t.arm}</dd></div><div><dt>Started with</dt><dd><SetTags ids={t.initial} order={order} /></dd></div><div><dt>Status</dt><dd>{term(t.status)}{t.failure && `, ${t.failure}`}</dd></div>
        <div><dt>Grade</dt><dd>{t.grade ? term(t.grade) : "None"}</dd></div><div><dt>Attempts</dt><dd>{t.attempts}</dd></div><div><dt>Order block</dt><dd>{t.orderBlock + 1}</dd></div></dl>
      {t.retrieval && <EvidenceLists e={t.retrieval} order={order} />}</details>
  );
}

/** The lists stay separate: something can be fetched and never admitted, or admitted without anything leaving. */
export function EvidenceLists({ e, order }: { e: Api["Evidence"]; order: readonly string[] }) {
  const rows = [["Started with", e.initial], ["Found, best first", e.ranked.length ? e.ranked : e.fetched], ["Fetched", e.fetched], ["Added", e.admitted], ["Dropped", e.evicted], ["Ended with", e.final]] as const;
  return (
    <div className="evidence"><dl className="facts">{rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd><SetTags ids={v} order={order} /></dd></div>)}</dl>
      <p className="caption">{e.stop && `Search ended: ${e.stop.replaceAll("_", " ")}.`} {e.missingAfter !== null && (e.missingAfter === 0 ? "Nothing needed was missing at the end." : `${plural(e.missingAfter, "needed fact")} missing at the end.`)}</p></div>
  );
}
