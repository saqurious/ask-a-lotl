import { useState } from "react";

import type { Candidate, Stored } from "../../api/client";
import { PaperLinks } from "../../components/PaperLinks";

interface Props {
  saved: Stored[];
  error: string;
  onOpen: (entry: Stored) => void;
  onDelete: (id: string) => void;
  onDeleteTopic: (topic: Candidate) => void;
}

const date = (iso: string) =>
  new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });

export function SavedTopics({ saved, error, onOpen, onDelete, onDeleteTopic }: Props) {
  const [search, setSearch] = useState("");
  const [leadOnly, setLeadOnly] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);

  const wanted = search.trim().toLowerCase();
  const has = (...texts: string[]) => texts.some((t) => t.toLowerCase().includes(wanted));
  const shown = saved
    .map((entry) => {
      const whole = has(entry.title, entry.terms.join(" "));
      const topics = entry.candidates.filter(
        (c) => (!leadOnly || c.status === "lead") && (whole || has(c.title, c.gap, c.domain, c.theme)),
      );
      // An exploration with no matching topic stays only if it matches and nothing narrows the topics.
      return { entry, topics, visible: topics.length > 0 || (whole && !leadOnly) };
    })
    .filter((s) => s.visible);

  return (
    <section className="saved" aria-labelledby="saved-title">
      <h1 id="saved-title">Saved topics</h1>
      {error && <p className="problem" role="alert">{error}</p>}
      {saved.length === 0 ? (
        <p className="quiet">Nothing saved yet. Make a map, then choose Save exploration.</p>
      ) : (
        <div className="filters">
          <input
            type="search"
            aria-label="Filter saved topics"
            placeholder="Filter by keyword or domain"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <label>
            <input type="checkbox" checked={leadOnly} onChange={(e) => setLeadOnly(e.target.checked)} />
            Lead candidates only
          </label>
        </div>
      )}
      {saved.length > 0 && shown.length === 0 && <p className="quiet">No saved topic matches this filter.</p>}

      {shown.map(({ entry, topics }) => (
        <article key={entry.id} className="saved-entry" aria-label={entry.title}>
          <header>
            <div>
              <h2>{entry.title}</h2>
              <p className="quiet small">{entry.terms.join(", ")}</p>
              <p className="quiet small">Saved {date(entry.saved_at!)}</p>
            </div>
            <div className="saved-actions">
              <button type="button" className="secondary" onClick={() => onOpen(entry)}>
                Open exploration
              </button>
              {confirming === entry.id ? (
                <button type="button" className="link danger" onClick={() => onDelete(entry.id)} onBlur={() => setConfirming(null)}>
                  Delete for good
                </button>
              ) : (
                <button type="button" className="link" onClick={() => setConfirming(entry.id)} aria-label={`Delete ${entry.title}`}>
                  Delete
                </button>
              )}
            </div>
          </header>
          {entry.candidates.length === 0 && <p className="quiet">No topics shortlisted in this exploration.</p>}
          <ul className="candidates">
            {topics.map((c) => (
              <li key={c.id} className={c.status === "lead" ? "candidate is-lead" : "candidate"}>
                {c.domain && <span className="tag">{c.domain}</span>}
                <h3>{c.status === "lead" ? `★ ${c.title}` : c.title}</h3>
                <p>{c.gap}</p>
                <PaperLinks papers={c.papers} />
                <button type="button" className="link" onClick={() => onDeleteTopic(c)} aria-label={`Delete topic ${c.title}`}>
                  Delete topic
                </button>
              </li>
            ))}
          </ul>
        </article>
      ))}
    </section>
  );
}
