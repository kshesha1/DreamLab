# DreamLab in the browser

There are two builds from the same source in [web](../../web).

| Build | What it is | Talks to |
| --- | --- | --- |
| Public demo | One made-up trip to Kyoto. Switch facts off, see which requests fail, and bring them back with a lookup | Nothing. It reads one checked file |
| Studio | Set up, run and read your own studies | A private server on your computer, which uses the Python engine |

The numbers in the demo and in the shipped examples are arithmetic or small fixed programs. **They are not language model performance.**

## Start the studio

You need Python 3.11 or newer and Node 22 or newer. Node is only needed to build the interface.

```bash
python3 -m venv .venv && . .venv/bin/activate
```

```bash
python -m pip install -c constraints.txt -e '.[studio]'
```

```bash
npm --prefix web ci && npm --prefix web run build:studio
```

```bash
dreamlab-studio --workspace ./studio-work
```

It prints a link that works once. Open it in the browser you want to use. Press Ctrl+C to stop. Your work stays in the workspace folder, and a new start prints a new link.

| Option | Use it to |
| --- | --- |
| `--runs-root DIR` | Show runs you made on the command line. They are never changed |
| `--cases-root DIR` | Let the studio find the frozen cases behind those runs, so it can show text when you ask |
| `--read-only` | Turn off every change |
| `--provider NAME=FILE` | Offer a model you configured. See the [tutorial](../tutorial.md#using-a-live-endpoint) |
| `--allow-remote` | Permit a provider that is not on this computer |
| `--redaction NAME=FILE` | Offer a redaction file when building from a conversation |
| `--port N`, `--open` | Choose the port, open the browser |

## Build the public demo

```bash
npm --prefix web ci && npm --prefix web run build:public
```

Copy `web/dist` to any static host. It works below a path such as `/dreamlab/`. Publish only that folder.

## Work on the interface

`npm --prefix web run dev` serves the demo. For the studio, start the server with the address of the development page, then open the link with the port changed to 5174:

```bash
dreamlab-studio --workspace ./studio-work --dev-origin http://127.0.0.1:5174
```

```bash
npm --prefix web run dev:studio
```

## Regenerate checked files

| File | Command | Check |
| --- | --- | --- |
| `web/src/fixtures/kyoto.scene.json`, the demo's results | `python tools/build_kyoto.py --write NEW_FILE` | `python tools/build_kyoto.py` runs the engine and compares all 48 results |
| `docs/studio/openapi.json`, the interface contract | `python tools/export_openapi.py` | `tests/studio/test_contract.py` |
| `web/src/model/api.gen.ts`, `schemas.gen.json` | `npm --prefix web run types` | CI fails when they differ |
| `docs/studio/screens` | `node scripts/shots.mjs LINK` in `web` | Look at them |

The city art is drawn from [web/src/scene](../../web/src/scene). The same shapes make the 3D view and the flat fallback. A city never changes a score.

## How the server uses the engine

The full contract is [openapi.json](openapi.json). Every reply is `{"schema": "dreamlab.studio/1", "data": …}` or `{"schema": …, "error": …}`. The browser checks each reply against the contract and refuses one that does not fit.

| Address under `/api/v1` | Engine call |
| --- | --- |
| `sources`, `drafts`, `cases` | `from_trace`, `freeze`, `load_case` |
| `plans` | `plan` |
| `runs`, `runs/{r}/resume` | `run`, `resume` |
| `runs/{r}/analyses`, `analyses/{a}/report` | `analyze`, `report`, `load_analysis` |
| `runs/{r}/reweight`, `runs/{r}/regrade` | `reweight`, `regrade` |
| `analyses/{a}/snapshot`, `table`, `lineage` | Rows of the saved analysis, never recalculated in the browser |
| `analyses/{a}/explain` | `explain` |
| `compare`, `twins`, `aggregate` | `compare`, `matched_twins`, `aggregate` |
| `analyses/{a}/exports`, `downloads/{h}` | `export_public` |

- **Values.** A number arrives as text, exact where the engine is exact, with a unit and a status. A gap has a status and a reason but no number, so it cannot be drawn as zero.
- **Handles.** The browser only sees opaque handles. It cannot send a path, a file name, a provider address or a command.
- **Jobs.** Work that changes the disk runs one at a time. Each press carries its own key, so a lost reply cannot start the work twice.
- **Consent.** Outside calls, cost, kept text and uncertain calls are listed first. The server refuses to start until the same amounts come back.

## Privacy

- The server listens on `127.0.0.1` only and checks the host, the origin, a session cookie and a second token.
- Text from your history appears only after you press **Show text**. It is gone when you reload.
- The browser stores your theme and motion choice. Nothing else.
- Uploaded files are kept in the workspace for at most 24 hours. A frozen case, a draft and a run stay until you delete the folder.
- A conversation file you open is kept whole for that time, including messages after your checkpoint. Those messages never reach a case, run, reply or log.
- **Make a public copy** removes text and names, shows you the result and downloads it. It uploads nothing. Someone who knows your project may still recognize it.
