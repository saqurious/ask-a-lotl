import type { Paper } from "../api/client";

export function PaperLinks({ papers, label = "Source papers" }: { papers: Paper[]; label?: string }) {
  if (papers.length === 0) return null;
  return (
    <details className="papers nodrag nopan">
      <summary>
        {label} ({papers.length})
      </summary>
      <ul>
        {papers.map((p) => (
          <li key={p.id}>
            <a href={p.url} target="_blank" rel="noreferrer">
              {p.title}
            </a>
            <span className="quiet">
              {p.authors.length > 0 && ` ${p.authors[0]}${p.authors.length > 1 ? " et al." : ""}`}
              {p.year ? `, ${p.year}` : ""}
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}
