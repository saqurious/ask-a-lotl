import { api, type Candidate } from "../../api/client";

type Change = (change: (now: Candidate[]) => Candidate[]) => void;

/** The shortlist of the exploration on screen. The server is asked first, then the screen changes. */
export function shortlist(change: Change) {
  return {
    async add(explorationId: string, versionId: string, gapId: string) {
      const added = await api.addCandidate(explorationId, versionId, gapId);
      change((now) => [...now.filter((c) => c.id !== added.id), added]);
    },
    /** Only one candidate leads at a time. */
    async toggleLead(candidate: Candidate) {
      const status = candidate.status === "lead" ? "saved" : "lead";
      await api.setStatus(candidate.id, status);
      change((now) => now.map((c) => ({ ...c, status: c.id === candidate.id ? status : "saved" })));
    },
    async remove(candidate: Candidate) {
      await api.removeCandidate(candidate.id);
      change((now) => now.filter((c) => c.id !== candidate.id));
    },
  };
}
