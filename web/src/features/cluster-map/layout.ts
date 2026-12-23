export const CARD_WIDTH = 280;
export const HUB_WIDTH = 160;
const GUTTER = 36;
const ROW_GAP = 28;
export const MAP_WIDTH = CARD_WIDTH * 2 + HUB_WIDTH + GUTTER * 2;

/** Cards alternate left and right around the hub, stacked by their measured heights. */
export function arrange(ids: string[], heights: Record<string, number>, hubHeight: number) {
  const tops = [0, 0];
  const cards = ids.map((id, index) => {
    const side = index % 2;
    const position = { x: side === 0 ? 0 : MAP_WIDTH - CARD_WIDTH, y: tops[side] };
    tops[side] += (heights[id] ?? 220) + ROW_GAP;
    return { id, side, position };
  });
  const height = Math.max(Math.max(...tops) - ROW_GAP, hubHeight);
  const hub = { x: CARD_WIDTH + GUTTER, y: Math.max(0, (height - hubHeight) / 2) };
  return { cards, hub, height };
}
