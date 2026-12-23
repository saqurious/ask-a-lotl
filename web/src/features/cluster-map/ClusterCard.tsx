import type { Paper } from "../../api/client";
import type { MapCluster } from "../../app/useExploration";
import { PaperLinks } from "../../components/PaperLinks";

interface Props {
  cluster: MapCluster;
  papers: Paper[];
  added: boolean;
  canAdd: boolean;
  selected: boolean;
  onSelect: () => void;
  onAdd: () => void;
}

export function ClusterCard({ cluster, papers, added, canAdd, selected, onSelect, onAdd }: Props) {
  const { gap } = cluster;
  return (
    <article className={selected ? "cluster is-selected" : "cluster"}>
      <button type="button" className="cluster-pill nodrag nopan" aria-pressed={selected} onClick={onSelect}>
        {cluster.label}
      </button>
      <p className="cluster-summary">{cluster.summary}</p>
      <div className="gap">
        {cluster.waiting && <p className="quiet waiting">Looking for an open question…</p>}
        {!cluster.waiting && !gap && <p className="quiet">{cluster.note || "No gap for this theme."}</p>}
        {gap && (
          <>
            <h3>{gap.title}</h3>
            <p>{gap.text}</p>
            {gap.one_sided && (
              <p className="caution">The cited papers cover only one side of this pairing, so check it with care.</p>
            )}
            <PaperLinks papers={papers} />
            <button type="button" className={added ? "add is-added nodrag nopan" : "add nodrag nopan"} disabled={added || !canAdd} title={added || canAdd ? undefined : "Available when the map is complete"} onClick={onAdd}>
              {added ? "Added" : "+ Add to candidates"}
            </button>
          </>
        )}
      </div>
    </article>
  );
}
