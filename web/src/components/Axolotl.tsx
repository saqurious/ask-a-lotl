/** The mascot. Its gills wave while the map is being made. */
export function Axolotl({ size = 64, busy = false }: { size?: number; busy?: boolean }) {
  const gills = (side: 1 | -1) => (
    <g transform={`translate(50 46) scale(${side} 1)`}>
      <g className="gill">
        <path d="M22 -10 Q36 -22 42 -28" />
        <path d="M25 2 Q40 0 48 -2" />
        <path d="M22 13 Q34 20 40 28" />
      </g>
    </g>
  );
  return (
    <svg className={busy ? "axolotl is-busy" : "axolotl"} width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <g fill="none" stroke="#e85d7a" strokeWidth="6" strokeLinecap="round">
        {gills(1)}
        {gills(-1)}
      </g>
      <ellipse cx="50" cy="50" rx="30" ry="25" fill="#ff8fa3" />
      <circle cx="38" cy="47" r="3.5" fill="#1a1a1a" />
      <circle cx="62" cy="47" r="3.5" fill="#1a1a1a" />
      <path d="M41 58 Q50 65 59 58" fill="none" stroke="#1a1a1a" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}
