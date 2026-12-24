/** The HTTP API. The shapes are listed at http://127.0.0.1:8000/docs while the API runs. */

export interface Paper {
  id: string;
  title: string;
  authors: string[];
  year: number | null;
  doi: string | null;
  url: string;
}

export interface Cluster {
  id: string;
  label: string;
  summary: string;
  topics: string[];
  pair: string[];
}

export interface Gap {
  id: string;
  title: string;
  text: string;
  work_ids: string[];
  topics: string[];
  domain: string;
  one_sided: boolean;
}

export interface MapData {
  terms: string[];
  works: Paper[];
  warnings: string[];
  hub: string;
  notice: string;
  clusters: (Cluster & { gap: Gap | null; note: string })[];
}

export interface Candidate {
  id: string;
  exploration_id: string;
  version_id: string;
  gap_id: string;
  title: string;
  gap: string;
  domain: string;
  theme: string;
  status: "saved" | "lead";
  papers: Paper[];
}

export interface Stored {
  id: string;
  title: string;
  terms: string[];
  saved_at: string | null; // null: a draft
  version_id: string;
  map: MapData;
  candidates: Candidate[];
}

export interface Person {
  id: string;
  name: string;
  allowed: boolean; // false: the owner removed them
}

export interface Me {
  name: string | null; // null: there is no sign-in
  has_place: boolean;
  admin: boolean; // may open the Admin page
  places: number;
  people: Person[] | null; // the others, for the owner only
}

export type KeyName = "llm_api_key" | "openalex_api_key";

export interface AdminSettings {
  values: Record<string, string | number>; // in force now
  defaults: Record<string, string | number>; // from .env, or the app settings on Azure
  changed: string[]; // saved on the Admin page
  keys: Record<KeyName, boolean>; // whether each is set; a key is never sent here
  keys_editable: boolean;
  keys_resettable: boolean; // false with Key Vault, which holds no default to go back to
}

export interface SettingsChange {
  values?: Record<string, string | number>;
  keys?: Partial<Record<KeyName, string>>;
  reset?: string[];
}

export interface Alerts {
  available: boolean; // false where there is no alert rule, as on a developer's machine
  paused: boolean;
}

export interface Problem {
  title: string;
  status: number;
  detail: string;
}

export type ExplorationEvent =
  | { name: "status"; data: { step: "retrieving" | "generating" } }
  | { name: "papers"; data: { terms: string[]; from_cache: boolean; stale: boolean; warnings: string[]; works: Paper[] } }
  | { name: "clusters"; data: { hub: string; notice: string; clusters: Cluster[] } }
  | { name: "gap"; data: { cluster_id: string; note: string; gap: Gap | null } }
  | { name: "done"; data: { exploration_id?: string; version_id?: string } }
  | { name: "error"; data: Problem };

const NOT_RUNNING: Problem = {
  title: "The API is not responding",
  status: 0,
  detail: import.meta.env.DEV
    ? "Start it from the project root: uv run --project api uvicorn app.main:app --app-dir api"
    : "Check your connection and try again in a minute.",
};

const SIGNED_OUT: Problem = {
  title: "You are signed out",
  status: 401,
  detail: "Reload the page to sign in again.",
};

/** fetch, without following redirects: App Service sends one to the sign-in page when the session has ended. */
const send = (path: string, init: RequestInit) => fetch(path, { ...init, redirect: "manual" });
const signedOut = (response: Response) => response.type === "opaqueredirect" || response.status === 401;

/** One block of the stream. Comment lines (keep-alive) give null. */
export function parseBlock(block: string): ExplorationEvent | null {
  let name = "";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith("event:")) name = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
  }
  if (!name || data.length === 0) return null;
  return { name, data: JSON.parse(data.join("\n")) } as ExplorationEvent;
}

/**
 * Run one exploration, or another version of the one named. Every outcome is reported through onEvent, and the last event is
 * "done" or "error". Nothing is reported after the signal is aborted.
 */
export async function explore(
  interests: string,
  onEvent: (event: ExplorationEvent) => void,
  signal: AbortSignal,
  explorationId?: string | null,
): Promise<void> {
  let finished = false;
  const report = (event: ExplorationEvent) => {
    if (signal.aborted || finished) return;
    finished = event.name === "done" || event.name === "error";
    onEvent(event);
  };
  const fail = (problem: Problem) => report({ name: "error", data: problem });

  try {
    const path = explorationId ? `/v1/explorations/${explorationId}/regenerate` : "/v1/explorations";
    const response = await send(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ interests }),
      signal,
    });
    if (signedOut(response)) return fail(SIGNED_OUT);
    if (!response.ok || !response.body) {
      const problem = await response.json().catch(() => null);
      fail(problem?.detail ? (problem as Problem) : NOT_RUNNING);
      return;
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const event = parseBlock(block);
        if (event) report(event);
      }
    }
    fail({ title: "The connection closed early", status: 0, detail: "The map did not finish. Try again." });
  } catch {
    fail(NOT_RUNNING);
  }
}

export class ApiError extends Error {
  status: number;
  constructor(problem: Problem) {
    super(problem.detail);
    this.status = problem.status;
  }
}

async function call<T>(path: string, method = "GET", body?: object): Promise<T> {
  const response = await send(path, {
    method,
    headers: body && { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
  }).catch(() => {
    throw new ApiError(NOT_RUNNING);
  });
  if (signedOut(response)) throw new ApiError(SIGNED_OUT);
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(problem?.detail ? (problem as Problem) : NOT_RUNNING);
  }
  return (response.status === 204 ? undefined : await response.json()) as T;
}

export const api = {
  me: () => call<Me>("/v1/me"),
  settings: () => call<AdminSettings>("/v1/admin/settings"),
  alerts: () => call<Alerts>("/v1/admin/alerts"),
  pauseAlerts: (paused: boolean) => call<Alerts>("/v1/admin/alerts", "PATCH", { paused }),
  changeSettings: (change: SettingsChange) => call<AdminSettings>("/v1/admin/settings", "PATCH", change),
  setAllowed: (id: string, allowed: boolean) => call<void>(`/v1/people/${id}`, "PATCH", { allowed }),
  saved: () => call<Stored[]>("/v1/explorations"),
  load: (id: string) => call<Stored>(`/v1/explorations/${id}`),
  save: (id: string, title: string | null) => call<Stored>(`/v1/explorations/${id}/save`, "POST", { title }),
  rename: (id: string, title: string) => call<Stored>(`/v1/explorations/${id}`, "PATCH", { title }),
  remove: (id: string) => call<void>(`/v1/explorations/${id}`, "DELETE"),
  addCandidate: (id: string, version_id: string, gap_id: string) =>
    call<Candidate>(`/v1/explorations/${id}/candidates`, "POST", { version_id, gap_id }),
  setStatus: (id: string, status: Candidate["status"]) => call<Candidate>(`/v1/candidates/${id}`, "PATCH", { status }),
  removeCandidate: (id: string) => call<void>(`/v1/candidates/${id}`, "DELETE"),
};
