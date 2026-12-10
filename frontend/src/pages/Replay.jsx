import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play, CheckCircle2, XCircle, Shuffle, Snowflake, Search } from 'lucide-react'
import { useT } from '../i18n.jsx'
import { decide, session } from '../api.js'
import { runNight, diff, plan } from '../replay.js'
import night0 from '../data/night0.json'
import { BackendStatus } from './Overview.jsx'
import Why from './Why.jsx'

const rid = () => Math.random().toString(16).slice(2, 10)

function Decision({ body, status }) {
  if (!body) return <span className="chip err">HTTP {status}</span>
  if (body.error) return <span className="chip err">{status} {body.error}</span>
  return <span className={`chip ${body.decision}`}>{body.decision}</span>
}

export default function Replay() {
  const t = useT()
  const [list, setList] = useState([{ file: 'night0.json', label: 'Night 0 (official)', verified: true }])
  const [pick, setPick] = useState('night0.json')
  const [night, setNight] = useState({ ...night0, verified: true, title: 'Account takeover', description: 'The official practice night: logins, a SIM swap out of order, a rules update, then a transfer the rules hold.' })
  const [mode, setMode] = useState('live')
  const [wait, setWait] = useState(0)
  const [rows, setRows] = useState({})
  const [busy, setBusy] = useState(false)
  const [sid, setSid] = useState(null)
  const [snap, setSnap] = useState(null)
  const [err, setErr] = useState(null)
  const [why, setWhy] = useState(null)

  const rulesets = useMemo(() => night.deliveries
    .filter((d) => d.event?.type === 'SESSION_START' || d.event?.type === 'RULES_UPDATE')
    .map((d) => ({ seq: d.event.seq, rs: d.event.type === 'SESSION_START' ? d.event.config.rules : d.event.rules })), [night])

  useEffect(() => { fetch('/nights/index.json').then((r) => r.ok && r.json()).then((l) => l && setList(l)).catch(() => {}) }, [])
  useEffect(() => {
    setRows({}); setSnap(null); setSid(null)
    if (pick === 'night0.json') { setNight({ ...night0, verified: true, title: 'Account takeover', description: 'The official practice night: logins, a SIM swap out of order, a rules update, then a transfer the rules hold.' }); return }
    fetch(`/nights/${pick}`).then((r) => r.json()).then(setNight).catch(() => setErr(t.error))
  }, [pick])
  // One live run per minute, so a demo cannot flood the shared backend.
  useEffect(() => {
    const tick = () => { let last = 0; try { last = +localStorage.getItem('nw-last-run') || 0 } catch { /* ignore */ } setWait(Math.max(0, Math.ceil((last + 60000 - Date.now()) / 1000))) }
    tick(); const id = setInterval(tick, 1000); return () => clearInterval(id)
  }, [])

  // Recorded: the file's own answers, revealed with a short stagger (and the late-copy pause, shortened). No network.
  async function recorded() {
    setSid(null); setSnap(null); setErr(null); setRows({}); setBusy(true)
    let at = 0
    for (const step of plan(night)) {
      const d0 = night.deliveries[step[0]]
      await new Promise((r) => setTimeout(r, d0.delay_ms ? 900 : 160))
      for (const j of step) {
        const k = at++
        setRows((r) => ({ ...r, [j]: { status: night.deliveries[j].status, body: night.deliveries[j].body, ooo: step.length > 1, at: k, rec: true } }))
      }
    }
    setBusy(false)
  }

  async function run() {
    if (mode === 'recorded') return recorded()
    if (wait > 0) return
    try { localStorage.setItem('nw-last-run', String(Date.now())) } catch { /* ignore */ }
    setWait(60)
    const id = `DEMO-${rid()}`
    setSid(id); setRows({}); setSnap(null); setErr(null); setBusy(true)
    try { localStorage.setItem('nw-last-session', id) } catch { /* ignore */ }
    try {
      await runNight(night, id, decide, (j, got, ooo) => setRows((r) => ({ ...r, [j]: { ...got, ooo, at: Object.keys(r).length } })))
      setSnap(await session(id))
    } catch (e) {
      setErr(t.error)
    } finally { setBusy(false) }
  }

  const done = Object.entries(rows)
  const okCount = done.filter(([j, g]) => diff(night.deliveries[j], g).length === 0).length
  const ordered = done.sort((a, b) => a[1].at - b[1].at)
  const maxBal = snap ? Math.max(1, ...Object.values(snap.balances), ...snap.open_holds.map((h) => h.amount)) : 1

  return (
    <>
      <section className="hero photo-hero" style={{ backgroundImage: 'url(/photos/data-center.jpg)' }}>
        <div className="wrap" style={{ gridTemplateColumns: '1fr', paddingBottom: 36 }}>
          <div>
            <span className="label">Night {night.night} · {night.deliveries.length} {t.events}</span>
            <h1>{t.replayTitle}</h1>
            <p className="lead">{night.title ? <><b>{night.title}.</b> {night.description}</> : t.replaySub}</p>
            <div className="cta" style={{ alignItems: 'center' }}>
              <label className="muted scenario">Scenario{' '}
                <select value={pick} onChange={(e) => setPick(e.target.value)} disabled={busy}>
                  {list.map((n) => <option key={n.file} value={n.file}>{n.label}</option>)}
                </select>
              </label>
              <div className="seg" role="group" aria-label="Mode">
                <button aria-pressed={mode === 'live'} onClick={() => setMode('live')}>Live</button>
                <button aria-pressed={mode === 'recorded'} onClick={() => setMode('recorded')}>Recorded</button>
              </div>
              <button className="btn" onClick={run} disabled={busy || (mode === 'live' && wait > 0)}><Play size={16} /> {busy ? t.running : mode === 'live' && wait > 0 ? `Live again in ${wait}s` : mode === 'recorded' ? 'Show recorded answers' : t.run}</button>
              <BackendStatus />
            </div>
          </div>
        </div>
      </section>

      <section className="sec">
        <div className="wrap" style={{ display: 'grid', gridTemplateColumns: 'minmax(0,1.6fr) minmax(0,1fr)', gap: 20 }} id="replay-grid">
          <div className="card" style={{ alignSelf: 'start' }}>
            <div className="card-h"><span>ledger</span>{sid && <span>{t.fresh}: {sid}</span>}</div>
            <div className="row" style={{ alignItems: 'baseline', margin: '10px 0 4px' }}>
              {!night.verified && <span className="chip">no reference answers</span>}
              <span className="score" style={{ color: done.length && okCount === done.length ? 'var(--approve)' : 'var(--ink)' }}>{done.length ? `${okCount}/${night.deliveries.length}` : `0/${night.deliveries.length}`}</span>
              <span className="muted mono">{t.matched}</span>
            </div>
            {err && <p className="note" style={{ color: 'var(--decline)' }}><XCircle size={16} /> {err}</p>}
            {busy && mode === 'live' && !done.length && <p className="muted" style={{ marginTop: 14 }}>Waking the server… (up to ~50 s on the free tier)</p>}
            {!done.length && !busy && <p className="muted" style={{ marginTop: 14 }}>{t.replaySub}</p>}
            <ol className="tl" aria-live="polite">
              {ordered.map(([j, g]) => {
                const d = night.deliveries[j]
                const ds = diff(d, g)
                return (
                  <li key={j} className={`d-${g.body?.error || !g.body ? 'err' : g.body.decision}`}>
                    <span className="seq">seq {d.event?.seq ?? '?'}</span>
                    <div>
                      <div className="row" style={{ gap: 8 }}>
                        <span className="ty">{d.event?.type ?? 'raw body'}</span>
                        <Decision body={g.body} status={g.status} />
                        {g.ooo && <span className="chip"><Shuffle size={12} /> {t.oooTag}</span>}
                        {g.body?.actions?.length > 0 && <span className="chip DECLINE"><Snowflake size={12} /> FREEZE</span>}
                        {g.body?.decision && g.body.decision !== 'ACK' && <button className="btn ghost" style={{ padding: '2px 10px' }} onClick={() => setWhy(j)}>Why?</button>}
                      </div>
                      {g.body?.decision && g.body.decision !== 'ACK' && (
                        <div className="chips" style={{ marginTop: 6 }}>
                          {(g.body.reason_codes || []).map((r) => <span key={r} className="chip mono">{r}</span>)}
                          {(g.body.matched_rules || []).map((r) => <span key={r} className="chip mono">⚑ {r}</span>)}
                          {'balance_after' in g.body && <span className="chip line">৳ {g.body.balance_after?.toLocaleString()}</span>}
                        </div>
                      )}
                      {g.body?.facts && Object.keys(g.body.facts).length > 0 && (
                        <div className="chips" style={{ marginTop: 6 }}>
                          {Object.entries(g.body.facts).map(([k, v]) => <span key={k} className="chip mono">{k} = {JSON.stringify(v)}</span>)}
                        </div>
                      )}
                      {night.verified && ds.length > 0 && <div className="meta no" style={{ marginTop: 4 }}>{t.exp} ≠ {t.got}: {ds.join(', ')}</div>}
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      {!night.verified ? <span className="chip">no reference</span>
                        : ds.length === 0 ? <CheckCircle2 size={18} className="ok" aria-label="match" /> : <XCircle size={18} className="no" aria-label="diff" />}
                      <div className="meta">{g.rec ? 'recorded' : `${g.ms} ms`}</div>
                    </div>
                  </li>
                )
              })}
              {/* not yet answered: show the queue so the card is never an empty box */}
              {night.deliveries.map((d, j) => !(j in rows) && (
                <li key={`q${j}`} className="queued" aria-hidden="true">
                  <span className="seq">seq {d.event?.seq ?? '?'}</span>
                  <span className="ty">{d.event?.type ?? 'raw body'}</span>
                  <span className="meta">{d.delay_ms ? `+${d.delay_ms} ms` : 'queued'}</span>
                </li>
              ))}
            </ol>
          </div>

          <div style={{ display: 'grid', gap: 20, alignContent: 'start' }}>
            {snap && (
              <div className="card">
                <div className="card-h"><span>{t.bal}</span></div>
                {Object.entries(snap.balances).map(([acc, bal]) => (
                  <div key={acc} style={{ margin: '10px 0' }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}><span className="mono">{acc}</span><b className="mono">৳ {bal.toLocaleString()}</b></div>
                    <div className="bar2"><i style={{ width: `${(bal / maxBal) * 100}%` }} /></div>
                  </div>
                ))}
                <h3 style={{ marginTop: 16 }}>{t.holds}</h3>
                {snap.open_holds.length ? snap.open_holds.map((h) => (
                  <div key={h.seq} style={{ margin: '8px 0' }}>
                    <div className="row" style={{ justifyContent: 'space-between' }}><span className="mono">seq {h.seq} · {h.account_id}</span><b>৳ {h.amount.toLocaleString()}</b></div>
                    <div className="bar2"><i className="held" style={{ width: `${(h.amount / maxBal) * 100}%` }} /></div>
                  </div>
                )) : <p className="muted">{t.none}</p>}
                <h3 style={{ marginTop: 16 }}>{t.frozen}</h3>
                <p className="muted">{snap.frozen.length ? snap.frozen.join(', ') : t.none}</p>
                <Link to={`/inspect?s=${encodeURIComponent(sid)}`} className="btn ghost"><Search size={15} /> {t.inspect}</Link>
              </div>
            )}
            <div className="card">
              <div className="card-h"><span>{t.rules}</span></div>
              {rulesets.map(({ seq, rs }) => (
                <div key={seq} style={{ marginTop: 12 }}>
                  <div className="row" style={{ gap: 6 }}><span className="chip line">seq {seq}</span><span className="chip line">{rs.version}</span><span className="chip line">default {rs.default.decision}</span></div>
                  {rs.rules.map((r) => (
                    <div key={r.id} style={{ marginTop: 8 }}>
                      <span className="chip line">{r.id} · p{r.priority}{r.enabled ? '' : ' · off'}</span>
                      <pre className="rule">{r.text}</pre>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
      {why !== null && rows[why] && <Why night={night} delivery={night.deliveries[why]} got={rows[why]} onClose={() => setWhy(null)} />}
      <style>{`@media (max-width: 900px) { #replay-grid { grid-template-columns: 1fr !important; } }`}</style>
    </>
  )
}
