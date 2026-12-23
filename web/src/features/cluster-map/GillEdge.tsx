import { getBezierPath, type EdgeProps } from "@xyflow/react";

/** A branch shaped like an axolotl's gill: a stem with fine filaments. */
export function GillEdge({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, data }: EdgeProps) {
  const [path] = getBezierPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition });
  const dim = data?.dim === true;
  return (
    <g className={dim ? "gill-edge is-dim" : "gill-edge"}>
      <path d={path} className="stem" />
      {/* A wide dashed copy of the stem draws the filaments. */}
      <path d={path} className="filaments" />
    </g>
  );
}
