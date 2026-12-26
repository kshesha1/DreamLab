import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

export const ROOT = fileURLToPath(new URL("../../../", import.meta.url));
export const PYTHON = process.env.DREAMLAB_PYTHON ?? (existsSync(join(ROOT, ".venv/bin/python")) ? join(ROOT, ".venv/bin/python") : "python3");

/** One set of real engine runs, shared by every worker and never written to by the studio. */
export default function setup() {
  const out = mkdtempSync(join(tmpdir(), "dreamlab-e2e-"));
  execFileSync(PYTHON, [join(ROOT, "web/tests/e2e/studies.py"), out], { stdio: "inherit" });
  process.env.DREAMLAB_STUDIES = out;
  return () => rmSync(out, { recursive: true, force: true });
}
