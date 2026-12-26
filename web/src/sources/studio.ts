import type { Api, Explanation, Job, RunDetail, Snapshot, Study, TablePage } from "../model/api";
import type { Selection } from "../model/selection";
import { checkEnvelope, checkFailure } from "../model/validate";

export type Problem = Api["ErrorBody"];
export class ApiError extends Error {
  constructor(readonly status: number, readonly body: Problem) { super(body.message); this.name = "ApiError"; }
}
const local = (code: string, message: string, remedy: string): Problem => ({ namespace: "studio", code, stage: "", objectId: null, message, remedy, details: null });
export const problemOf = (e: unknown): Problem => (e instanceof ApiError ? e.body : local("UNEXPECTED", "Something went wrong on this page.", "Reload the page."));

type View = { [K in keyof Api as K extends `Envelope_${infer N}_` ? N : never]: Api[K] extends { data: infer D } ? D : never };
export type RowScope = { kind: "task" | "law"; id: string };
interface Options { body?: unknown; form?: FormData; signal?: AbortSignal | undefined; key?: string }

/** Same-origin client. The session lives in an HttpOnly cookie and the token in memory; nothing is stored. */
export class StudioSource {
  private csrf = "";

  /** Exchange the one-time secret in the address, then remove it before anything else can read it. */
  async connect(): Promise<void> {
    const secret = /^#launch=([\w-]{16,128})$/.exec(location.hash)?.[1];
    if (secret) history.replaceState(null, "", location.pathname);
    const session = secret
      ? await this.call("SessionView", "POST", "/session", { body: { secret } }).catch(() => this.call("SessionView", "GET", "/session"))
      : await this.call("SessionView", "GET", "/session");
    this.csrf = session.csrf;
  }

  async call<N extends keyof View>(name: N, method: "GET" | "POST", path: string, o: Options = {}): Promise<View[N]> {
    const headers: Record<string, string> = {};
    if (method === "POST") {
      headers["X-DreamLab-CSRF"] = this.csrf;
      if (o.key) headers["Idempotency-Key"] = o.key;
      if (!o.form) headers["Content-Type"] = "application/json";
    }
    let response: Response, json: unknown;
    try {
      response = await fetch(`/api/v1${path}`, { method, headers, credentials: "same-origin", redirect: "error", body: o.form ?? (method === "POST" ? JSON.stringify(o.body ?? {}) : null), signal: o.signal ?? null });
      json = await response.json();
    } catch (e) {
      if (o.signal?.aborted) throw e;
      throw new ApiError(0, local("NO_CONNECTION", "The studio did not answer.", "Check that dreamlab-studio is still running. Work already started keeps running."));
    }
    if (!response.ok) {
      if (checkFailure(json)) throw new ApiError(response.status, local("BAD_RESPONSE", "The studio sent an unexpected reply.", "Reload the page."));
      throw new ApiError(response.status, (json as { error: Problem }).error);
    }
    const bad = checkEnvelope(json, name);
    if (bad) throw new ApiError(response.status, local("BAD_RESPONSE", "The studio sent results this page cannot read.", "Rebuild the interface so it matches the installed DreamLab version."));
    return (json as { data: View[N] }).data;
  }

  // Reading.
  study = (id: string, signal?: AbortSignal): Promise<Study> => this.call("Study", "GET", `/analyses/${id}`, { signal });
  run = (id: string, signal?: AbortSignal): Promise<RunDetail> => this.call("RunDetail", "GET", `/runs/${id}`, { signal });
  job = (id: string, signal?: AbortSignal): Promise<Job> => this.call("JobView", "GET", `/jobs/${id}`, { signal });
  snapshot = (s: Selection, taskCursor: string | null, signal?: AbortSignal): Promise<Snapshot> => this.call("Snapshot", "POST", `/analyses/${s.analysis}/snapshot`, {
    body: { arm: s.arm, law: s.law, active: s.active, inspectedItem: s.inspectedItem, focusTask: s.focusTask, taskCursor }, signal });
  table = (id: string, body: Partial<Api["TableRequest"]> & Pick<Api["TableRequest"], "table">, signal?: AbortSignal): Promise<TablePage> => this.call("TablePage", "POST", `/analyses/${id}/table`, { body, signal });
  explain = (id: string, arm: string, target: readonly string[], scope: RowScope, versus: readonly string[] | null, signal?: AbortSignal): Promise<Explanation> =>
    this.call("ExplanationView", "POST", `/analyses/${id}/explain`, { body: { arm, target, [scope.kind]: scope.id, ...(versus ? { versus } : {}) }, signal });
  lineage = (id: string, lineageHandle: string, cursor: string | null, signal?: AbortSignal) => this.call("LineageView", "POST", `/analyses/${id}/lineage`, { body: { lineageHandle, cursor }, signal });
  reveal = (id: string, kind: "memories" | "requests", ids: readonly string[]) => this.call("RevealView", "POST", `/analyses/${id}/reveal`, { body: { kind, ids } });

  // Changing. Every attempt carries its own key; a repeat of the same attempt can never start the work twice.
  start = (path: string, body: unknown, key: string) => this.call("Accepted", "POST", path, { body, key });
  upload(kind: Api["SourceView"]["kind"], file: Blob, name: string) {
    const form = new FormData();
    form.set("kind", kind);
    form.set("file", file, name);
    return this.call("SourceView", "POST", "/sources", { form, key: newKey() });
  }
}
export const newKey = (): string => crypto.randomUUID().replaceAll("-", "");
