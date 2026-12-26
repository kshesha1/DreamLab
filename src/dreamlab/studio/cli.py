"""Launcher for the local studio. Web packages are imported only here, after a friendly check."""

from __future__ import annotations

import argparse
import re
import socket
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from ..errors import DreamLabError

if TYPE_CHECKING:
    from .app import Studio

HERE = Path(__file__).resolve().parent


def examples_dir() -> Path | None:
    """Shipped examples in a wheel, or the repository's own in a checkout."""
    for path in (HERE / "examples", HERE.parents[2] / "examples"):
        if (path / "atlas" / "authored.json").is_file():
            return path
    return None


def _pairs(rows: Sequence[str], flag: str) -> dict[str, Path]:
    out = {}
    for row in rows:
        name, eq, file = row.partition("=")
        if not eq or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", name) or not Path(file).is_file():
            raise SystemExit(f"dreamlab-studio: {flag} expects NAME=FILE with an existing file")
        out[name] = Path(file).resolve()
    return out


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dreamlab-studio", description="Open the local DreamLab studio in a browser.")
    p.add_argument("--workspace", type=Path, required=True, help="private folder for cases, runs and analyses")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--runs-root", type=Path, action="append", default=[], help="existing runs to show, never changed")
    p.add_argument("--cases-root", type=Path, action="append", default=[], help="existing frozen cases to match")
    p.add_argument("--read-only", action="store_true", help="disable every change, including in the workspace")
    p.add_argument("--provider", action="append", default=[], metavar="NAME=FILE", help="register a provider file")
    p.add_argument("--allow-remote", action="store_true", help="permit configured non-loopback provider endpoints")
    p.add_argument("--redaction", action="append", default=[], metavar="NAME=FILE", help="register a redaction file")
    p.add_argument("--dev-origin", help="loopback origin of a Vite development server")
    p.add_argument("--open", action="store_true", help="open the browser")
    return p


def build(args: argparse.Namespace) -> Studio:
    from ..ingest.trace import load_redaction
    from ..providers.core import open_provider
    from ..readers.base import default_registry
    from .app import Access, Studio
    from .jobs import Jobs
    from .workspace import Settings, Workspace
    if args.dev_origin and not re.fullmatch(r"http://(127\.0\.0\.1|localhost):\d{1,5}", args.dev_origin):
        raise SystemExit("dreamlab-studio: --dev-origin must be a loopback origin such as http://127.0.0.1:5174")
    for root in (*args.runs_root, *args.cases_root):
        if not root.is_dir():
            raise SystemExit(f"dreamlab-studio: {root} is not a folder")
    providers, redactions = _pairs(args.provider, "--provider"), _pairs(args.redaction, "--redaction")
    registry = default_registry()
    for name, file in providers.items():
        registry.add_provider(name, open_provider(file, allow_remote=args.allow_remote))
    ws = Workspace(Settings(args.workspace, tuple(args.runs_root), tuple(args.cases_root), args.read_only, examples_dir(),
                            providers, redactions, args.allow_remote), registry,
                   {k: load_redaction(v) for k, v in redactions.items()})
    return Studio(ws, Jobs(ws), Access(args.port, args.dev_origin))


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        import fastapi  # noqa: F401
        import python_multipart  # noqa: F401
        import uvicorn
    except ModuleNotFoundError:
        print("dreamlab-studio needs its web packages. Install them with:\n\n  pip install 'dreamlab[studio]'", file=sys.stderr)
        return 2
    from .app import BUILD, STATIC, create_app
    from .errors import StudioError
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", args.port))
        except OSError:
            print(f"dreamlab-studio: port {args.port} is in use. Choose another with --port.", file=sys.stderr)
            return 2
    try:
        studio = build(args)
    except StudioError as exc:
        print(f"dreamlab-studio: {exc.body.message} {exc.body.remedy}", file=sys.stderr)
        return 2
    except DreamLabError as exc:
        print(f"dreamlab-studio: {exc.code}: {exc.message} {exc.remedy}", file=sys.stderr)
        return 2
    if not (STATIC / "index.html").is_file() and not args.dev_origin:
        print(f"The interface has not been built. From the repository root, run:\n\n  {BUILD}\n", file=sys.stderr)
    base = args.dev_origin or f"http://127.0.0.1:{args.port}"
    link = f"{base}/#launch={studio.access.secret}"
    print(f"DreamLab studio is running on this computer only.\n\n  {link}\n\n"
          "The link works once. Press Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(link)
    try:
        uvicorn.run(create_app(studio), host="127.0.0.1", port=args.port, log_level="warning", access_log=False,
                    server_header=False)
    finally:
        studio.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
