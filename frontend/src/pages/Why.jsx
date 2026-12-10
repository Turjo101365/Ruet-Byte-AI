import { useEffect, useRef } from 'react'
import { X } from 'lucide-react'

// Deterministic "Why?" sheet: built only from the response, the event and the ruleset this night sent.
const LABEL = {
  'f.failed_logins_45m': 'failed logins, last 45 min', 'f.mins_since_sim_swap': 'minutes since SIM swap',
  'counterparty.is_new': 'payee never paid before', 'f.out_count_10m': 'outgoing payments, last 10 min',
  'counterparty.confirmed_fraud': 'payee confirmed as fraud', 'event.amount': 'amount (Taka)',
}
const SYS = { ACCOUNT_FROZEN: 'account was already frozen', INSUFFICIENT_FUNDS: 'not enough available balance', HOLD_CAPACITY_EXCEEDED: 'rules said HOLD, but analysts were full this hour (approved instead)' }

export function rulesAt(night, seq) {
  let rs = null
  for (const d of night.deliveries) {
    const e = d.event
    if (!e || typeof e !== 'object' || e.seq > seq) continue
    if (e.type === 'SESSION_START') rs = e.config?.rules
    if (e.type === 'RULES_UPDATE') rs = e.rules
  }
  return rs
}

export default function Why({ night, delivery, got, onClose }) {
  const box = useRef(null)
  useEffect(() => { box.current?.querySelector('button')?.focus() }, [])
  const b = got.body, ev = delivery.event
  const rs = rulesAt(night, ev.seq)
  const byId = Object.fromEntries((rs?.rules || []).map((r) => [r.id, r]))
  const sys = (b.reason_codes || []).find((r) => SYS[r])
  const at = sys ? SYS[sys] : b.matched_rules?.length ? 'rules' : `no rule matched; default ${rs?.default?.decision || ''}`
  const amt = ev.amount ?? 0
  const moved = b.decision === 'APPROVE' && sys !== 'HOLD_CAPACITY_EXCEEDED' ? 'debited' : b.decision === 'HOLD' ? 'reserved (HOLD)' : b.decision === 'APPROVE' ? 'debited' : 'unchanged'
  const before = moved === 'unchanged' ? b.balance_after : b.balance_after + amt
  const keys = (e) => {
    if (e.key === 'Escape') onClose()
    if (e.key !== 'Tab') return
    const f = box.current.querySelectorAll('button'); const first = f[0], last = f[f.length - 1]
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }
  return (
    <div className="why-back" onClick={onClose}>
      <aside ref={box} className="why" role="dialog" aria-modal="true" aria-label={`Why seq ${ev.seq}`} onKeyDown={keys} onClick={(e) => e.stopPropagation()}>
        <div className="row" style={{ justifyContent: 'space-between' }}><h3>Why? seq {ev.seq}</h3>
          <button className="iconbtn" aria-label="Close" onClick={onClose}><X size={16} /></button></div>
        <p><b>{b.decision}</b> because {b.matched_rules?.length ? `${b.matched_rules.join(', ')} matched` : at}{sys ? ` (${SYS[sys]})` : ''}.</p>
        <h4>Decided at</h4>
        <p>{at}{b.actions?.some((a) => a.type === 'FREEZE') ? ' · account frozen now' : ''}</p>
        {b.matched_rules?.length > 0 && <><h4>Matched rules, in order</h4>
          {b.matched_rules.map((id) => { const r = byId[id]; return (
            <div key={id} style={{ marginBottom: 10 }}>
              <span className="chip line">{id}</span>
              {r ? <pre className="rule">{r.text}</pre> : <p className="muted">rule text not in this night</p>}
            </div>) })}</>}
        {b.explanation && <><h4>Engine trace</h4><p className="mono" style={{ fontSize: '.8rem' }}>{b.explanation}</p></>}
        {'balance_after' in b && <><h4>Money effect</h4>
          <p className="mono">৳ {before?.toLocaleString()} → ৳ {b.balance_after?.toLocaleString()} · {moved}</p></>}
        {b.facts && Object.keys(b.facts).length > 0 && <><h4>Facts</h4>
          <table className="why-t"><tbody>{Object.entries(b.facts).map(([k, v]) => (
            <tr key={k}><td>{LABEL[k] || k}</td><td className="mono">{v === null ? 'missing' : JSON.stringify(v)}</td></tr>))}</tbody></table></>}
        <p className="muted" style={{ marginTop: 16, fontSize: '.8rem' }}>This explanation comes from code. AI translated the rule text once and never decides events.</p>
      </aside>
    </div>
  )
}
