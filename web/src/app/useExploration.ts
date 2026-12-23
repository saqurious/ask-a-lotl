import { useCallback, useEffect, useRef, useState } from "react";

import { explore, type Cluster, type ExplorationEvent, type Gap, type Paper, type Problem, type Stored } from "../api/client";

export interface MapCluster extends Cluster {
  gap: Gap | null;
  note: string;
  waiting: boolean; // its gap has not arrived yet
}

/** The map on screen, while it is being made or after. */
export interface Exploration {
  phase: "idle" | "retrieving" | "generating" | "done" | "error";
  terms: string[];
  works: Paper[];
  notices: string[];
  hub: string;
  clusters: MapCluster[];
  problem: Problem | null;
  versionId: string | null; // set once the server has stored this map
}

export const EMPTY: Exploration = {
  phase: "idle", terms: [], works: [], notices: [], hub: "", clusters: [], problem: null, versionId: null,
};

export function apply(state: Exploration, event: ExplorationEvent): Exploration {
  switch (event.name) {
    case "status":
      return { ...state, phase: event.data.step };
    case "papers": {
      const stale = event.data.stale ? ["The search service could not be reached, so these are saved results."] : [];
      return { ...state, terms: event.data.terms, works: event.data.works, notices: [...event.data.warnings, ...stale] };
    }
    case "clusters":
      return {
        ...state,
        hub: event.data.hub,
        notices: event.data.notice ? [...state.notices, event.data.notice] : state.notices,
        clusters: event.data.clusters.map((c) => ({ ...c, gap: null, note: "", waiting: true })),
      };
    case "gap":
      return {
        ...state,
        clusters: state.clusters.map((c) =>
          c.id === event.data.cluster_id ? { ...c, gap: event.data.gap, note: event.data.note, waiting: false } : c,
        ),
      };
    case "done":
      return {
        ...state,
        phase: "done",
        versionId: event.data.version_id ?? null,
        notices: event.data.version_id
          ? state.notices
          : [...state.notices, "This map could not be stored, so it cannot be saved or shortlisted from."],
      };
    case "error":
      // Keep what already arrived; the papers are useful even without a map.
      return {
        ...state,
        phase: "error",
        problem: event.data,
        clusters: state.clusters.map((c) => ({ ...c, waiting: false })),
      };
  }
}

function fromStored(stored: Stored): Exploration {
  const { map } = stored;
  return {
    phase: "done",
    terms: map.terms,
    works: map.works,
    notices: map.notice ? [...map.warnings, map.notice] : map.warnings,
    hub: map.hub,
    clusters: map.clusters.map((c) => ({ ...c, waiting: false })),
    problem: null,
    versionId: stored.version_id,
  };
}

export function useExploration() {
  const [state, setState] = useState<Exploration>(EMPTY);
  const running = useRef<AbortController | null>(null);
  useEffect(() => () => running.current?.abort(), []);

  const start = useCallback(
    (interests: string, explorationId: string | null, onStored: (id: string) => void) => {
      running.current?.abort();
      const controller = new AbortController();
      running.current = controller;
      setState({ ...EMPTY, phase: "retrieving" });
      const receive = (event: ExplorationEvent) => {
        setState((current) => apply(current, event));
        if (event.name === "done" && event.data.exploration_id) onStored(event.data.exploration_id);
      };
      void explore(interests, receive, controller.signal, explorationId);
    },
    [],
  );

  const reset = useCallback(() => {
    running.current?.abort();
    setState(EMPTY);
  }, []);

  /** Show a map that was stored earlier. */
  const show = useCallback((stored: Stored) => {
    running.current?.abort();
    setState(fromStored(stored));
  }, []);

  return { state, start, reset, show };
}

/** The interests as the API reads them, so that order, case and punctuation do not matter. */
export function sameInterests(text: string, terms: string[]) {
  const clean = text
    .split(/[,;\n]+/)
    .map((part) => part.replace(/[^\p{L}\p{N}\s-]/gu, " ").toLowerCase().split(/\s+/).filter(Boolean).join(" "))
    .filter(Boolean);
  return [...new Set(clean)].slice(0, 4).sort().join("|") === [...terms].sort().join("|");
}
