import { PaperLinks } from "../../components/PaperLinks";
import type { Candidate } from "../../api/client";

interface Props {
  candidates: Candidate[];
  saved: boolean;
  onToggleLead: (candidate: Candidate) => void;
  onRemove: (candidate: Candidate) => void;
}

export function CandidateRail({ candidates, saved, onToggleLead, onRemove }: Props) {
  return (
    <>
      <h2>My topic candidates ({candidates.length})</h2>
      {candidates.length === 0 && (
        <p className="quiet">Add a research gap from the map to start your shortlist.</p>
      )}
      <ul className="candidates">
        {candidates.map((c) => (
          <li key={c.id} className={c.status === "lead" ? "candidate is-lead" : "candidate"}>
            {c.domain && <span className="tag">{c.domain}</span>}
            <h3>{c.title}</h3>
            <p>{c.gap}</p>
            <PaperLinks papers={c.papers} />
            <div className="candidate-actions">
              <button type="button" className="link" aria-pressed={c.status === "lead"} onClick={() => onToggleLead(c)}>
                {c.status === "lead" ? "★ Lead candidate" : "☆ Make lead"}
              </button>
              <button type="button" className="link" onClick={() => onRemove(c)} aria-label={`Remove ${c.title}`}>
                Remove
              </button>
            </div>
          </li>
        ))}
      </ul>
      {candidates.length > 0 && (
        <p className="quiet small">
          {saved ? "Saved with this exploration." : "Not listed under Saved topics yet. Use Save exploration."}
        </p>
      )}
    </>
  );
}
