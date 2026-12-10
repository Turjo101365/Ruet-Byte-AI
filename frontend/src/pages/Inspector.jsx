import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Search, XCircle } from 'lucide-react'
import { useT } from '../i18n.jsx'
import { session } from '../api.js'

export default function Inspector() {
  const t = useT()
  const [params, setParams] = useSearchParams()
  const initial = params.get('s') || (() => { try { return localStorage.getItem('nw-last-session') || '' } catch { return '' } })()
  const [sid, setSid] = useState(initial)
  const [snap, setSnap] = useState(null)
  const [msg, setMsg] = useState(null)
  const [busy, setBusy] = useState(false)

  async function load(id) {
    if (!id) return
    setBusy(true); setMsg(null)
    try {
      const s = await session(id.trim())
      setSnap(s)
      if (!s) setMsg(t.notFound)
      setParams({ s: id.trim() }, { replace: true })
    } catch { setSnap(null); setMsg(t.error) } finally { setBusy(false) }
  }
  useEffect(() => { if (initial) load(initial) }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      <section className="hero photo-hero" style={{ backgroundImage: 'url(/photos/phone-pay.jpg)' }}>
        <div className="wrap" style={{ gridTemplateColumns: '1fr', paddingBottom: 36 }}>
          <div>
            <span className="label">GET /demo/sessions/:id</span>
            <h1>{t.inspectTitle}</h1>
            <p className="lead">{t.inspectSub}</p>
            <form className="row" style={{ maxWidth: 560, marginTop: 18 }} onSubmit={(e) => { e.preventDefault(); load(sid) }}>
              <label htmlFor="sid" className="muted" style={{ position: 'absolute', left: -9999 }}>{t.sid}</label>
              <input id="sid" type="text" value={sid} placeholder={t.sid} onChange={(e) => setSid(e.target.value)} />
              <button className="btn" disabled={busy || !sid}><Search size={16} /> {t.load}</button>
            </form>
            {msg && <p className="note" role="status"><XCircle size={16} /> {msg}</p>}
          </div>
        </div>
      </section>
      {snap && (
        <section className="sec">
          <div className="wrap grid3">
            <div className="card"><div className="card-h"><span>{t.bal}</span></div>
              <ul className="tl">{Object.entries(snap.balances).map(([a, b]) => <li key={a} style={{ gridTemplateColumns: '1fr auto', borderLeft: 0, paddingLeft: 0 }}><span className="mono">{a}</span><b>৳ {b.toLocaleString()}</b></li>)}</ul>
            </div>
            <div className="card"><div className="card-h"><span>{t.holds}</span></div>
              {snap.open_holds.length ? <ul className="tl">{snap.open_holds.map((h) => <li key={h.seq} style={{ gridTemplateColumns: '1fr auto', borderLeft: 0, paddingLeft: 0 }}><span className="mono">seq {h.seq} · {h.account_id}</span><b>৳ {h.amount.toLocaleString()}</b></li>)}</ul> : <p className="muted">{t.none}</p>}
            </div>
            <div className="card"><div className="card-h"><span>{t.frozen}</span></div><p className="muted">{snap.frozen.length ? snap.frozen.join(', ') : t.none}</p></div>
          </div>
          <div className="wrap" style={{ marginTop: 20 }}>
            <div className="card">
              <div className="card-h"><span>{t.history}</span></div>
              <div className="tablewrap">
                <table>
                  <thead><tr><th>{t.seq}</th><th>{t.type}</th><th>{t.decision}</th><th>{t.balance}</th></tr></thead>
                  <tbody>{snap.history.map((h) => (
                    <tr key={h.seq}><td className="mono">{h.seq}</td><td>{h.type}</td>
                      <td><span className={`chip ${h.decision}`}>{h.decision}</span></td>
                      <td className="mono">{h.balance_after == null ? '—' : `৳ ${h.balance_after.toLocaleString()}`}</td></tr>
                  ))}</tbody>
                </table>
              </div>
            </div>
          </div>
        </section>
      )}
    </>
  )
}
