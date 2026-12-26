import { Component, StrictMode, useCallback, useEffect, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { Kyoto } from "../experiment/Kyoto";
import type { KyotoIndex } from "../model/kyoto";
import type { Selection } from "../model/selection";
import { loadKyoto } from "../sources/kyoto";
import { Copy, Header, Menu, MotionToggle } from "./Header";
import { readLink, writeLink } from "./link";
import { usePreferences } from "./prefs";
import "./app.css";

const INSTALL = `git clone https://github.com/kshesha1/DreamLab.git && cd DreamLab
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -e '.[studio]'
npm --prefix web ci && npm --prefix web run build:studio
dreamlab-studio --workspace ./studio-work`;

class Guard extends Component<{ children: ReactNode }, { bad: boolean }> {
  override state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  override render() { return this.state.bad ? <Unverified onRetry={() => location.reload()} /> : this.props.children; }
}
function Unverified({ onRetry }: { onRetry: () => void }) {
  return <main className="blocked" role="alert"><p>The demo results could not be verified. Reload the demo.</p><button type="button" className="primary" onClick={onRetry}>Reload the demo</button></main>;
}

function Public() {
  const [state, setState] = useState<{ index: KyotoIndex } | "loading" | "bad">("loading");
  const [round, setRound] = useState(0);
  useEffect(() => {
    const stop = new AbortController();
    loadKyoto(stop.signal).then((index) => setState({ index }), () => { if (!stop.signal.aborted) setState("bad"); });
    return () => stop.abort();
  }, [round]);
  if (state === "bad") return <Unverified onRetry={() => { setState("loading"); setRound(round + 1); }} />;
  if (state === "loading") return <p className="loading" role="status">Loading the experiment</p>;
  return <Demo index={state.index} />;
}

function Demo({ index }: { index: KyotoIndex }) {
  const [link] = useState(() => readLink(location.hash, index));
  const prefs = usePreferences(link.theme);
  const [own, setOwn] = useState(false);
  const share = useCallback((s: Selection) => history.replaceState(null, "", writeLink(s, index, link)), [index, link]);
  if (own) return (
    <div className="app"><Header title={<span>Your own run</span>} prefs={prefs} />
      <main id="main" className="main prose"><h1>Use your own run</h1>
        <p>DreamLab Studio opens your experiments on your computer. Your conversations stay there, and this website never receives them.</p>
        <p>You need Python 3.11 or newer, Node 22 or newer, and Git.</p><Copy text={INSTALL} />
        <p>The last command prints a link that opens the studio in your browser.</p>
        <button type="button" onClick={() => setOwn(false)}>Back to the demo</button></main></div>
  );
  return <Kyoto index={index} prefs={prefs} initial={link.selection} art={link.art} title={<span className="study">Kyoto arrival</span>} onSelection={share}
    actions={<Menu label="Study menu"><button type="button" className="quiet" onClick={() => setOwn(true)}>Use your own run</button><MotionToggle prefs={prefs} /></Menu>} />;
}

createRoot(document.getElementById("root")!).render(<StrictMode><Guard><Public /></Guard></StrictMode>);
