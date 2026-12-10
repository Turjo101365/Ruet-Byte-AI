import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ShieldCheck, ListOrdered, Languages, Wallet, AlertTriangle } from 'lucide-react'
import { useT } from '../i18n.jsx'
import { health } from '../api.js'

export function BackendStatus() {
  const t = useT()
  const [st, setSt] = useState('checking')
  useEffect(() => {
    let alive = true
    const check = () => health().then(() => alive && setSt('up')).catch(() => alive && setSt('down'))
    check()
    const id = setInterval(check, 15000)
    return () => { alive = false; clearInterval(id) }
  }, [])
  return (
    <span className="status" aria-live="polite">
      <span className={`dot ${st === 'up' ? 'up' : st === 'down' ? 'down' : ''}`} />
      {t.backend}: {st === 'up' ? t.up : st === 'down' ? t.down : t.checking}
    </span>
  )
}

function Pipeline() {
  // Diagram of the real request path (app/main.py -> validate -> session -> pipeline).
  const boxes = [['POST /decide', 'event JSON'], ['validate', '400 codes'], ['sequencer', 'seq order · lock'], ['rule engine', 'facts · features'], ['money', 'balance · hold · freeze']]
  return (
    <svg viewBox="0 0 560 300" width="100%" role="img" aria-label="Request path: POST /decide, validate, sequencer, rule engine, money">
      <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="currentColor" /></marker></defs>
      {boxes.map(([a, b], i) => {
        const y = 14 + i * 56
        return (
          <g key={a}>
            <rect x="150" y={y} width="260" height="42" rx="12" fill="var(--panel)" stroke={i === 0 ? 'var(--accent)' : 'var(--rule)'} strokeWidth="1.5" />
            <text x="166" y={y + 26} fontFamily="var(--mono)" fontSize="14" fontWeight="600" fill="var(--ink)">{a}</text>
            <text x="396" y={y + 26} textAnchor="end" fontSize="12" fill="var(--mute)">{b}</text>
            {i < boxes.length - 1 && <line x1="280" y1={y + 42} x2="280" y2={y + 54} stroke="var(--mute)" strokeWidth="1.5" markerEnd="url(#ar)" style={{ color: 'var(--mute)' }} />}
          </g>
        )
      })}
      <g fontSize="12" fill="var(--bad)">
        <line x1="410" y1="91" x2="470" y2="91" stroke="var(--bad)" strokeWidth="1.5" markerEnd="url(#ar)" style={{ color: 'var(--bad)' }} />
        <text x="476" y="95">400</text>
        <line x1="410" y1="147" x2="470" y2="147" stroke="var(--bad)" strokeWidth="1.5" markerEnd="url(#ar)" style={{ color: 'var(--bad)' }} />
        <text x="476" y="151">409</text>
      </g>
      <g fontSize="12" fill="var(--leaf)">
        <line x1="150" y1="203" x2="122" y2="203" stroke="var(--leaf)" strokeWidth="1.5" markerEnd="url(#ar)" style={{ color: 'var(--leaf)' }} />
        <text x="6" y="198">LLM compiler</text><text x="6" y="214" fill="var(--mute)">text → JSON</text>
      </g>
    </svg>
  )
}

export default function Overview() {
  const t = useT()
  const steps = [[ShieldCheck, t.s1, t.s1d], [ListOrdered, t.s2, t.s2d], [Languages, t.s3, t.s3d], [Wallet, t.s4, t.s4d]]
  return (
    <>
      <section className="hero">
        <div className="wrap">
          <div>
            <span className="tag">{t.heroTag}</span>
            <h1>{t.heroA}<br />{t.heroB} <span className="hl">{t.heroC}</span></h1>
            <p className="lead">{t.heroLead}</p>
            <div className="cta">
              <Link to="/replay" className="btn">{t.runReplay} <ArrowRight size={16} /></Link>
              <a href="#how" className="btn ghost">{t.howWorks}</a>
            </div>
            <p style={{ marginTop: 18 }}><BackendStatus /></p>
          </div>
          <div className="card"><Pipeline /></div>
        </div>
      </section>

      <section className="sec" id="how">
        <div className="wrap split">
          <div><h2>{t.pipeTitle}</h2><p className="muted">{t.pipeSub}</p></div>
          <ol className="steps">
            {steps.map(([Icon, h, d], i) => (
              <li key={h}><span className="n">{i + 1}</span><div><h3><Icon size={16} style={{ verticalAlign: '-3px', marginRight: 6, color: 'var(--leaf)' }} />{h}</h3><p className="muted" style={{ margin: 0 }}>{d}</p></div></li>
            ))}
          </ol>
        </div>
      </section>

      <section className="sec soft">
        <div className="wrap split">
          <div><h2>{t.limitsTitle}</h2></div>
          <ul className="steps">
            {[t.l1, t.l2, t.l3].map((x) => <li key={x}><span className="n"><AlertTriangle size={16} color="var(--accent)" /></span><p style={{ margin: 0 }}>{x}</p></li>)}
          </ul>
        </div>
      </section>
    </>
  )
}
