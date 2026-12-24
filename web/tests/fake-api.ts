/** A small stand-in for the API, enough for the screen tests. The real one has its own tests. */
import { vi } from "vitest";

import type { Stored } from "../src/api/client";

export const sse = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
export const paper = { id: "W1", title: "Paper one", authors: ["A. Author", "B. Author"], year: 2025, doi: null, url: "https://journal.example/1" };
const gap = { id: "g1", title: "Open question", text: "Nobody has measured this.", work_ids: ["W1"], topics: [], domain: "Ecology", one_sided: false };
const cluster = { id: "c1", label: "Theme one", summary: "About it.", topics: [], pair: [] };

const events = (terms: string[], ids: object) =>
  sse("status", { step: "retrieving" }) +
  sse("papers", { terms, from_cache: false, stale: false, warnings: [], works: [paper] }) +
  ": keep-alive\n\n" +
  sse("clusters", { hub: "The hub", notice: "", clusters: [cluster] }) +
  sse("gap", { cluster_id: "c1", note: "", gap }) +
  sse("done", ids);

export const RUN = events(["reefs"], { exploration_id: "e1", version_id: "v1" });

/** A response whose body arrives in small pieces, as it does from the network. */
export function stream(text: string) {
  const bytes = new TextEncoder().encode(text);
  return new Response(
    new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += 7) controller.enqueue(bytes.slice(i, i + 7));
        controller.close();
      },
    }),
  );
}

export function fakeApi(options: { run?: () => string } = {}) {
  const server = { items: new Map<string, Stored>(), posts: [] as string[], failSave: false, name: null as string | null,
    hasPlace: true, signedOut: false, admin: false, changes: [] as unknown[], refuse: "", down: "", alerts: { available: true, paused: false }, people: null as { id: string; name: string; allowed: boolean }[] | null };
  let made = 0;
  let versions = 0;

  function generate(path: string, interests: string) {
    server.posts.push(path);
    if (options.run) return stream(options.run());
    const existing = path.split("/")[3];
    const id = existing ?? `e${++made}`;
    const version = `v${++versions}`;
    const terms = interests.split(",").map((t) => t.trim().toLowerCase());
    const old = server.items.get(id);
    server.items.set(id, {
      id, title: old?.title ?? "The hub", terms, saved_at: old?.saved_at ?? null, version_id: version,
      map: { terms, works: [paper], warnings: [], hub: "The hub", notice: "", clusters: [{ ...cluster, gap, note: "" }] },
      candidates: old?.candidates ?? [],
    });
    return stream(events(terms, { exploration_id: id, version_id: version }));
  }

  const json = (data: unknown) => new Response(JSON.stringify(data));
  const problem = (status: number, detail: string) => new Response(JSON.stringify({ title: "No", status, detail }), { status });

  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const body = init?.body ? JSON.parse(init.body as string) : {};
    const [, , kind, id, action] = url.split("/");
    if (url === "/healthz") return json({ status: "ok" });
    if (url === "/v1/me" && server.down) return problem(503, server.down);
    if (url === "/v1/me" && server.signedOut) return problem(401, "Sign in to use the app.");
    if (url === "/v1/me") return json({ name: server.name, has_place: server.hasPlace, admin: server.admin, places: 3, people: server.people });
    if (url === "/v1/admin/alerts") {
      if (method === "PATCH") server.alerts = { ...server.alerts, paused: body.paused };
      return json(server.alerts);
    }
    if (url === "/v1/admin/settings") {
      if (method === "PATCH") {
        server.changes.push(body);
        if (server.refuse) return problem(422, server.refuse);
      }
      const values = {
        llm_base_url: "https://api.openai.com/v1", llm_model: "gpt-6-luna", llm_reasoning_effort: "none", llm_context_tokens: 16384,
        llm_max_parallel: 4, daily_spend_cap_usd: 0.5, llm_input_usd_per_mtok: 0.1, llm_output_usd_per_mtok: 0.5, retrieval_min_year: 0, max_users: 3,
      };
      return json({
        values: { ...values, ...body.values }, defaults: values, changed: Object.keys(body.values ?? {}),
        keys: { llm_api_key: true, openalex_api_key: true }, keys_editable: true, keys_resettable: true,
      });
    }
    if (kind === "people") {
      server.people = server.people!.map((p) => (p.id === id ? { ...p, allowed: body.allowed } : p));
      return new Response(null, { status: 204 });
    }
    if (method === "POST" && (url === "/v1/explorations" || action === "regenerate")) return generate(url, body.interests);
    if (url === "/v1/explorations") return json([...server.items.values()].filter((s) => s.saved_at));
    if (kind === "candidates") {
      for (const item of server.items.values()) {
        if (method === "DELETE") item.candidates = item.candidates.filter((c) => c.id !== id);
        else item.candidates.forEach((c) => c.id === id && (c.status = body.status));
      }
      return method === "DELETE" ? new Response(null, { status: 204 }) : json({});
    }
    const item = server.items.get(id);
    if (!item) return problem(404, "No such exploration.");
    if (action === "candidates") {
      const added = {
        id: `k${item.candidates.length + 1}`, exploration_id: id, version_id: body.version_id, gap_id: body.gap_id,
        title: gap.title, gap: gap.text, domain: gap.domain, theme: cluster.label, status: "saved" as const, papers: [paper],
      };
      item.candidates = [...item.candidates, added];
      return json(added);
    }
    if (action === "save") {
      if (server.failSave) return problem(500, "No room");
      item.saved_at = "2026-12-23T10:00:00Z";
      if (body.title) item.title = body.title;
    } else if (method === "PATCH") item.title = body.title;
    else if (method === "DELETE") {
      server.items.delete(id);
      return new Response(null, { status: 204 });
    }
    return json(structuredClone(item));
  }));
  return server;
}
