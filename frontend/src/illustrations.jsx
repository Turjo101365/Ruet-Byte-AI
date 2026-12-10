// Original SVG illustrations for the demo. Decorative only: no data is shown that the backend does not produce.

// Night skyline of "Byte City", with a watchtower whose beam sweeps the sky. Sits on top of the dark footer.
export function CityNight() {
  const blocks = [
    [0, 120, 70], [74, 80, 54], [132, 150, 80], [216, 100, 60], [280, 190, 92], [376, 130, 66],
    [446, 90, 58], [508, 210, 110], [622, 140, 70], [696, 110, 64], [764, 170, 86], [854, 96, 60],
    [918, 150, 74], [996, 120, 66], [1066, 180, 84], [1154, 100, 46],
  ]
  const wins = []
  blocks.forEach(([x, h, w], bi) => {
    for (let r = 0; r < Math.floor((h - 24) / 22); r++) {
      for (let c = 0; c < Math.floor((w - 16) / 18); c++) {
        const k = (bi * 7 + r * 3 + c * 5) % 11
        if (k < 4) wins.push({ x: x + 10 + c * 18, y: 260 - h + 16 + r * 22, d: (k * 0.9 + bi * 0.37) % 6, on: k % 2 === 0 })
      }
    }
  })
  return (
    <div className="city" aria-hidden="true">
      <svg viewBox="0 0 1200 260" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="beam" x1="0" y1="1" x2="0" y2="0">
            <stop offset="0" stopColor="#f2d06b" stopOpacity=".55" />
            <stop offset="1" stopColor="#f2d06b" stopOpacity="0" />
          </linearGradient>
        </defs>
        {Array.from({ length: 40 }, (_, i) => (
          <circle key={i} className="star" cx={(i * 131) % 1200} cy={10 + ((i * 53) % 90)} r={i % 5 === 0 ? 1.6 : 1} style={{ animationDelay: `${(i % 7) * 0.6}s` }} />
        ))}
        <circle cx="1060" cy="78" r="22" fill="#f4ecd8" />
        <circle cx="1070" cy="72" r="20" fill="#121419" />
        <g className="beam"><polygon points="600,58 470,-160 560,-170" fill="url(#beam)" /></g>
        {blocks.map(([x, h, w], i) => <rect key={i} x={x} y={260 - h} width={w} height={h} fill={i % 3 ? '#1c1f27' : '#22252e'} />)}
        <rect x="590" y="40" width="20" height="220" fill="#2e313a" stroke="#3a3e48" />
        <rect x="580" y="40" width="40" height="18" rx="3" fill="#a5123a" />
        <circle className="lamp" cx="600" cy="49" r="5" fill="#f2d06b" />
        {wins.map((w, i) => <rect key={i} className={`win-l${w.on ? ' on' : ''}`} x={w.x} y={w.y} width="8" height="10" rx="1" style={{ animationDelay: `${w.d}s` }} />)}
      </svg>
    </div>
  )
}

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
