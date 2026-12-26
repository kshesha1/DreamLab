import type { ReactNode } from "react";
import { Icon } from "../app/Icon";

export interface Chip { id: string; label: string; value: string; on: boolean; tone: number; inspected: boolean; note: string; disabled?: string | undefined; hint?: string | undefined }

/** Toggle buttons keep one stable name; `aria-pressed` alone carries the state. */
export function Rail({ chips, onToggle, onHover }: { chips: readonly Chip[]; onToggle: (id: string) => void; onHover: (id: string | null) => void }) {
  return (
    <div className="rail" role="group" aria-label="Memories the assistant keeps" data-count={chips.length}>
      {chips.map((c) => (
        <div key={c.id} className="chip-slot">
          {c.hint && <span className="cue" aria-hidden="true">{c.hint}</span>}
          <button type="button" data-chip={c.id} data-testid={`chip-${c.id}`} aria-pressed={c.on} aria-description={c.disabled ?? c.note} title={c.disabled}
            className={`chip tone-${c.tone % 8}${c.inspected ? " inspected" : ""}${c.disabled ? " blocked" : ""}`}
            onClick={() => onToggle(c.id)} onPointerEnter={(e) => { if (e.pointerType === "mouse") onHover(c.id); }} onPointerLeave={() => onHover(null)} onFocus={() => onHover(c.id)} onBlur={() => onHover(null)}>
            <span className="chip-text"><span className="chip-label">{c.label}</span>{" "}<span className="chip-value">{c.value}</span></span>
            <Icon name={c.on ? "close" : "plus"} />
          </button>
        </div>
      ))}
    </div>
  );
}

export function Score({ value, of, label, status, tone }: { value: ReactNode; of?: ReactNode; label: string; status: ReactNode; tone?: string }) {
  return (
    <div className="score" data-tone={tone}>
      <p className="score-number" data-testid="score"><strong>{value}</strong>{of !== undefined && <span className="of"> / {of}</span>}</p>
      <div><p className="score-label">{label}</p><p className="score-status">{status}</p></div>
    </div>
  );
}

export function Switch({ on, label, help, onChange }: { on: boolean; label: string; help: string; onChange: (on: boolean) => void }) {
  return (
    <div className="switch-row">
      <button type="button" role="switch" aria-checked={on} aria-label={label} aria-description={help} className="switch" onClick={() => onChange(!on)}><span className="track"><span /></span>{label}</button>
      <details className="help"><summary aria-label={`About ${label.toLowerCase()}`}><Icon name="info" /></summary><p>{help}</p></details>
    </div>
  );
}

export interface Bar { id: string; label: string; value: string; amount: number }
/** Signed credit around a shared zero line. */
export function CreditBars({ rows, caption }: { rows: readonly Bar[]; caption: string }) {
  const top = Math.max(...rows.map((r) => Math.abs(r.amount)), 1e-9);
  return (
    <table className="bars"><caption>{caption}</caption><tbody>{rows.map((r) => (
      <tr key={r.id}><th scope="row">{r.label}</th>
        <td className="bar-cell" aria-hidden="true"><span className={r.amount < 0 ? "bar minus" : "bar"} style={{ inlineSize: `${(Math.abs(r.amount) / top) * 50}%` }} /></td>
        <td className="number">{r.value}</td></tr>))}</tbody></table>
  );
}
