import type { ReactNode } from "react";
import { Aperture, Icon } from "./Icon";
import type { Preferences } from "./prefs";

export function Header({ title, badge, prefs, onReset, children }: { title: ReactNode; badge?: string | undefined; prefs: Preferences; onReset?: (() => void) | undefined; children?: ReactNode }) {
  const next = prefs.light === "night" ? "day" : "night";
  return (
    <header className="header">
      <a className="skip" href="#main">Skip to the experiment</a>
      <div className="brand"><Aperture /><span>DreamLab</span><span className="slash" aria-hidden="true">/</span>{title}{badge && <span className="badge">{badge}</span>}</div>
      <div className="header-actions">
        <button type="button" className="quiet" onClick={() => prefs.save({ theme: next })} aria-label={`Switch to ${next} theme`}><Icon name={next === "day" ? "sun" : "moon"} /></button>
        {onReset && <button type="button" className="quiet" onClick={onReset} aria-label="Reset"><Icon name="reset" /><span className="wide">Reset</span></button>}
        {children}
      </div>
    </header>
  );
}
export function Menu({ label, icon, children }: { label: string; icon?: ReactNode; children: ReactNode }) {
  return (
    <details className="menu" onKeyDown={(e) => { if (e.key === "Escape" && e.currentTarget.open) { e.stopPropagation(); e.currentTarget.open = false; e.currentTarget.querySelector("summary")?.focus(); } }}
      onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget) && e.relatedTarget) e.currentTarget.open = false; }}>
      <summary className="quiet" aria-label={label}>{icon ?? <Icon name="menu" />}</summary>
      <div className="menu-panel">{children}</div>
    </details>
  );
}
export function Copy({ text }: { text: string }) {
  return (
    <div className="copy"><pre tabIndex={0} aria-label="Command"><code>{text}</code></pre>
      <button type="button" className="quiet" onClick={(e) => { const b = e.currentTarget; void navigator.clipboard?.writeText(text).then(() => { b.dataset.done = ""; setTimeout(() => delete b.dataset.done, 1600); }); }}><Icon name="copy" /><span>Copy</span></button></div>
  );
}
export function MotionToggle({ prefs }: { prefs: Preferences }) {
  return (
    <label className="check"><input type="checkbox" checked={prefs.still} disabled={prefs.systemStill} onChange={(e) => prefs.save({ motion: e.target.checked ? "reduced" : "system" })} />
      Reduce motion{prefs.systemStill && " (set by your system)"}</label>
  );
}
