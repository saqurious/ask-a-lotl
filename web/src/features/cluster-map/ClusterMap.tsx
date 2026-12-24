import { Handle, Position, ReactFlow, type Node, type NodeProps, type OnNodesChange } from "@xyflow/react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import type { Paper } from "../../api/client";
import type { MapCluster } from "../../app/useExploration";
import { ClusterCard } from "./ClusterCard";
import { GillEdge } from "./GillEdge";
import { arrange, CARD_WIDTH, HUB_WIDTH, MAP_WIDTH } from "./layout";

/** Below this width the map would be too small to read, so the themes are listed. */
const MIN_MAP_WIDTH = 640;

interface Props {
  hub: string;
  clusters: MapCluster[];
  papersFor: (ids: string[]) => Paper[];
  isAdded: (cluster: MapCluster) => boolean;
  canAdd: boolean;
  onAdd: (cluster: MapCluster) => void;
}

type BoxData = { content: ReactNode; side: number; onHeight: (id: string, height: number) => void };

/** Reports the height of a node's content, so the cards below it can move. */
function Measured({ id, onHeight, children }: { id: string; onHeight: BoxData["onHeight"]; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(() => onHeight(id, element.offsetHeight));
    observer.observe(element);
    return () => observer.disconnect();
  }, [id, onHeight]);
  return <div ref={ref}>{children}</div>;
}

function CardNode({ id, data }: NodeProps<Node<BoxData>>) {
  return (
    <div style={{ width: CARD_WIDTH }}>
      <Handle type="target" position={data.side === 0 ? Position.Right : Position.Left} style={{ top: 22 }} />
      <Measured id={id} onHeight={data.onHeight}>{data.content}</Measured>
    </div>
  );
}

function HubNode({ id, data }: NodeProps<Node<BoxData>>) {
  return (
    <div style={{ width: HUB_WIDTH }}>
      <Handle id="left" type="source" position={Position.Left} />
      <Measured id={id} onHeight={data.onHeight}>{data.content}</Measured>
      <Handle id="right" type="source" position={Position.Right} />
    </div>
  );
}

const nodeTypes = { card: CardNode, hub: HubNode };
const edgeTypes = { gill: GillEdge };

export function ClusterMap({ hub, clusters, papersFor, isAdded, canAdd, onAdd }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [heights, setHeights] = useState<Record<string, number>>({});
  const [selected, setSelected] = useState<string | null>(null);
  // React Flow hides a node until it knows its size. The nodes are rebuilt on every
  // render, so the size it measured has to be handed back to it.
  const [measured, setMeasured] = useState<Record<string, NonNullable<Node["measured"]>>>({});
  const onNodesChange = useCallback<OnNodesChange<Node<BoxData>>>((changes) => {
    const sized = Array.from(changes).flatMap((c) => (c.type === "dimensions" && c.dimensions ? [[c.id, c.dimensions] as const] : []));
    if (sized.length) setMeasured((now) => ({ ...now, ...Object.fromEntries(sized) }));
  }, []);

  useEffect(() => {
    const element = frame.current;
    if (!element || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => setWidth(element.clientWidth));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const onHeight = useCallback((id: string, height: number) => {
    setHeights((now) => (now[id] === height ? now : { ...now, [id]: height }));
  }, []);

  const card = (cluster: MapCluster) => (
    <ClusterCard
      cluster={cluster}
      papers={cluster.gap ? papersFor(cluster.gap.work_ids) : []}
      added={isAdded(cluster)}
      canAdd={canAdd}
      selected={selected === cluster.id}
      onSelect={() => setSelected((now) => (now === cluster.id ? null : cluster.id))}
      onAdd={() => onAdd(cluster)}
    />
  );
  const hubButton = (
    <button type="button" className="hub nodrag nopan" onClick={() => setSelected(null)} title="Show all themes">
      {hub}
    </button>
  );

  if (width < MIN_MAP_WIDTH) {
    return (
      <div ref={frame} className="map-list">
        <p className="hub">{hub}</p>
        {clusters.map((cluster) => (
          <div key={cluster.id}>{card(cluster)}</div>
        ))}
      </div>
    );
  }

  const layout = arrange(clusters.map((c) => c.id), heights, heights.hub ?? 100);
  const scale = Math.min(1, (width - 24) / MAP_WIDTH);
  // React Flow turns clicks off for nodes that cannot be dragged or selected.
  const clickable = { pointerEvents: "all" } as const;
  const nodes: Node<BoxData>[] = [
    { id: "hub", type: "hub", position: layout.hub, style: clickable, data: { content: hubButton, side: 0, onHeight } },
    ...layout.cards.map(({ id, side, position }) => ({
      id,
      type: "card",
      position,
      style: clickable,
      data: { content: card(clusters.find((c) => c.id === id)!), side, onHeight },
    })),
  ];
  for (const node of nodes) node.measured = measured[node.id];
  const edges = layout.cards.map(({ id, side }) => ({
    id: `hub-${id}`,
    source: "hub",
    sourceHandle: side === 0 ? "left" : "right",
    target: id,
    type: "gill",
    data: { dim: selected !== null && selected !== id },
  }));

  return (
    <div ref={frame} className="map" style={{ height: layout.height * scale + 32 }}>
      <ReactFlow
        forceColorMode="light" // otherwise it turns black on a computer set to dark mode
        nodes={nodes}
        onNodesChange={onNodesChange}
        edges={edges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        viewport={{ x: (width - MAP_WIDTH * scale) / 2, y: 16, zoom: scale }}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
      />
    </div>
  );
}
