// Original SVG illustrations for the demo. Decorative only: no data is shown that the backend does not produce.

// Three events arrive as seq 3, 1, 2. Seq 3 waits in the reorder buffer; 1 and 2 are processed; then 3.
export function SortAnim({ labels }) {
  const slot = (i) => 250 + i * 110
  return (
    <svg className="sorter" viewBox="0 0 600 230" role="img" aria-label={labels.aria}>
      <text x="20" y="28" className="lbl">{labels.arrive}</text>
      <text x="20" y="150" className="lbl">{labels.buffer}</text>
      <text x="250" y="28" className="lbl">{labels.process}</text>
      <line x1="20" y1="40" x2="200" y2="40" className="lane" />
      <rect x="20" y="160" width="190" height="56" rx="10" className="bufbox" />
      {[0, 1, 2].map((i) => (
        <g key={i}>
          <rect x={slot(i)} y="50" width="96" height="64" rx="10" className="slot" />
          <text x={slot(i) + 48} y="132" className="lbl" textAnchor="middle">next_seq {i + 1}</text>
        </g>
      ))}
      {[3, 1, 2].map((n) => (
        <g key={n} className={`pkt p${n}`}>
          <rect width="84" height="52" rx="9" />
          <text x="42" y="24" textAnchor="middle" className="t1">seq {n}</text>
          <text x="42" y="40" textAnchor="middle" className="t2">{n === 3 ? 'TRANSFER' : n === 1 ? 'LOGIN' : 'SIM_SWAP'}</text>
        </g>
      ))}
    </svg>
  )
}
