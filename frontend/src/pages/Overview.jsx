import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ArrowUpRight, Check, X, Loader2, ShieldCheck, Lock, Languages } from 'lucide-react'
import { SortAnim } from '../illustrations.jsx'
import { useT } from '../i18n.jsx'
import { API, health } from '../api.js'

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

// Facts taken from the spec and from this codebase (app/*.py), not sample numbers.
const RIBBON = [
  ['8 s', 'per /decide, including held events'], ['1500 ms', 'gap timeout'], ['seq 1…N', 'processed strictly in order'],
  ['49', 'features'], ['8', 'built-in facts'], ['3 votes', 'per rule, temperature 0'], ['6.5 s', 'compile deadline'],
  ['1 worker', '1 lock per night'], ['0 diffs', 'on Night 0'],
]

const STAGES = [
  { file: 'VALIDATE.EXE', color: 'var(--bar-coral)', meta: 'app/validate.py · HTTP 400', title: 'Validate', tags: ['JSON', '15 event types', 'strict types'],
    screen: [['MALFORMED_JSON', 'not JSON / not an object'], ['MISSING_FIELD', 'absent or null'], ['INVALID_FIELD', 'wrong type, bad enum, bad ts'], ['UNKNOWN_TYPE', 'type not listed'], ['UNKNOWN_SESSION', 'no SESSION_START yet'], ['UNKNOWN_ACCOUNT', 'not in config.accounts']] },
  { file: 'SEQUENCER.EXE', color: 'var(--bar-sky)', meta: 'app/session.py · asyncio', title: 'Sequence', tags: ['reorder buffer', 'gap watcher', 'idempotent'],
    screen: [['seq == next', 'process, then drain buffer'], ['seq > next', 'wait in buffer'], ['gap ≥ 1500 ms', 'give up the missing seqs'], ['same seq, same body', 'stored response'], ['same seq, new body', '409 PAYLOAD_MISMATCH'], ['given up / passed', '409 STALE_SEQ']] },
  { file: 'RULES.EXE', color: 'var(--bar-green)', meta: 'app/compiler.py · app/features.py', title: 'Rules', tags: ['LLM', 'validated JSON', 'cache'],
    screen: [['text', '“failed to log in 2 or more times in the 45 minutes…”'], ['→', '{"fact":"f.failed_logins_45m","op":"gte","value":2}'], ['text', '“SIM was swapped 60 minutes ago or less”'], ['→', '{"fact":"f.mins_since_sim_swap","op":"lte","value":60}'], ['then', 'HOLD · ACCOUNT_TAKEOVER · stop false']] },
  { file: 'LEDGER.EXE', color: 'var(--bar-yellow)', meta: 'app/pipeline.py · §10.2', title: 'Money', tags: ['holds', 'freeze', 'verdicts'],
    screen: [['1', 'money in → credit, APPROVE'], ['2', 'frozen → DECLINE ACCOUNT_FROZEN'], ['3', 'funds low → DECLINE INSUFFICIENT_FUNDS'], ['4', 'rule engine'], ['5', 'hold capacity per Dhaka hour'], ['6', 'freeze on a DECLINE rule'], ['7', 'apply money, store response']] },
]

const SCORING = [
  ['Facts & features', 18], ['Rule engine', 14], ['Concurrency', 12], ['Out-of-order handling', 12], ['Consequences (Taka)', 12],
  ['Ledger', 10], ['Idempotency', 9], ['Validation', 7], ['Isolation', 6],
]

function useLiveChecks() {
  const [res, setRes] = useState([null, null, null, null, null])
  useEffect(() => {
    const sid = `PROBE-${Math.random().toString(16).slice(2, 8)}`
    const ts = '2026-12-10T22:00:00+06:00'
    const post = (body) => fetch(`${API}/decide`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body })
      .then(async (r) => [r.status, await r.json().catch(() => null)])
    const checks = [
      () => fetch(`${API}/health`).then(async (r) => r.status === 200 && (await r.json()).status === 'ok'),
      () => post('{not json').then(([s, b]) => s === 400 && b?.error === 'MALFORMED_JSON'),
      () => post(JSON.stringify({ session_id: sid, seq: 2, type: 'SESSION_END', ts, received_at: ts })).then(([s, b]) => s === 400 && b?.error === 'UNKNOWN_SESSION'),
      () => post(JSON.stringify({ session_id: sid, seq: 2, type: 'COFFEE_BREAK', ts, received_at: ts })).then(([s, b]) => s === 400 && b?.error === 'UNKNOWN_TYPE'),
      () => fetch(`${API}/demo/sessions/${sid}`).then((r) => r.status === 404),
    ]
    checks.forEach((fn, i) => fn().catch(() => false).then((ok) => setRes((r) => r.map((x, j) => (j === i ? ok : x)))))
  }, [])
  return res
}

function Win({ s }) {
  return (
    <article className="win">
      <div className="bar" style={{ background: s.color }}><span>{s.file}</span><span><i /><i /></span></div>
      <div className="screen">
        {s.screen.map(([a, b], i) => (
          <div key={i}><span className="d">nightwatch ›</span> <span className={a === '→' ? 'g' : a.startsWith('409') || /UNKNOWN|MALFORMED|MISSING|INVALID/.test(a) ? 'r' : 'y'}>{a}</span> <span>{b}</span></div>
        ))}
      </div>
      <div className="body">
        <div className="meta">{s.meta}</div>
        <h3 style={{ margin: '6px 0 0' }}>{s.title}</h3>
        <div className="tags">{s.tags.map((x) => <span key={x}>{x}</span>)}</div>
      </div>
    </article>
  )
}

export default function Overview() {
  const t = useT()
  const live = useLiveChecks()
  const passed = live.filter(Boolean).length
  const labels = [[t.c1, 'GET /health'], [t.c2, '400'], [t.c3, '400'], [t.c4, '400'], [t.c5, '404']]

  return (
    <>
      <section className="hero">
        <span className="float" style={{ width: 54, height: 54, left: '3%', top: '18%', borderColor: 'var(--indigo)' }} />
        <span className="float" style={{ width: 40, height: 40, right: '4%', top: '12%', borderColor: '#5aa9f0', animationDelay: '-2s' }} />
        <span className="float" style={{ width: 64, height: 64, right: '7%', bottom: '14%', borderColor: '#ff9a6b', animationDelay: '-4s' }} />
        <div className="wrap">
          <div>
            <h1>{t.h1a} <em>{t.h1b}</em> {t.h1c}</h1>
            <p className="prompt">{t.prompt}</p>
            <p className="lead">{t.lead2}</p>
            <div className="cta">
              <Link to="/replay" className="btn">{t.runReplay} <ArrowRight size={15} /></Link>
              <button type="button" className="btn ghost" onClick={() => document.getElementById('work')?.scrollIntoView({ behavior: 'smooth' })}>{t.seeWork}</button>
            </div>
            <p style={{ marginTop: 16 }}><BackendStatus /></p>
          </div>
          <div className="win" style={{ transform: 'rotate(1.5deg)' }}>
            <div className="bar" style={{ background: 'var(--bar-coral)' }}><span>DECIDE.LOG</span><span><i /><i /></span></div>
            <div className="screen typed" style={{ minHeight: 0 }}>
              <div><span className="d">POST</span> /decide <span className="d">seq 6 TRANSFER A-113 ৳15000</span></div>
              <div><span className="g">✓</span> validate <span className="d">· session S-014 · account A-113</span></div>
              <div><span className="g">✓</span> sequence <span className="d">· next_seq 6 · buffer empty</span></div>
              <div><span className="y">f.mins_since_sim_swap</span> = 15</div>
              <div><span className="y">counterparty.is_new</span> = true</div>
              <div><span className="y">f.out_count_10m</span> = 0 <span className="d">→ R-ATO-02 no match</span></div>
              <div><span className="y">f.failed_logins_45m</span> = 2 <span className="d">→ R-ATO-03 match</span></div>
              <div><span className="r">HOLD</span> ACCOUNT_TAKEOVER <span className="d">· balance_after</span> 65000</div>
            </div>
            <div className="body"><div className="meta">Night 0 · seq 6 · expected answer from the official file</div></div>
          </div>
        </div>
      </section>

      <div style={{ overflow: 'hidden' }}>
        <div className="ribbon" aria-hidden="true">
          <div className="track">{[...RIBBON, ...RIBBON].map(([a, b], i) => <span key={i}><b>{a}</b>{b}</span>)}</div>
        </div>
        <div className="facts wrap"><span>FastAPI · single worker</span><span>in-memory, one session per night</span><span>EN / বাং</span></div>
      </div>


      <section className="sec">
        <div className="wrap">
          <span className="label reveal">{t.galLabel}</span>
          <h2 className="reveal" style={{ maxWidth: 640 }}>{t.galTitle}</h2>
          <div className="gallery">
            {[['skyline-neon', t.gal1], ['dhaka-street', t.gal2], ['dhaka-highway', t.gal3]].map(([f, cap], i) => (
              <figure key={f} className={`ph reveal${i === 0 ? ' wide' : ''}`} style={{ transitionDelay: `${i * 0.08}s` }}>
                <img src={`/photos/${f}.jpg`} alt={cap} loading="lazy" decoding="async" />
                <figcaption>{cap}</figcaption>
              </figure>
            ))}
          </div>
        </div>
      </section>

      <section className="sec" id="work">
        <div className="wrap">
          <span className="label">{t.workLabel}</span>
          <h2 style={{ maxWidth: 640, marginBottom: 32 }}>{t.workTitle}</h2>
          <div className="wins">{STAGES.map((s) => <div className="reveal" key={s.file} style={{ display: 'flex' }}><Win s={s} /></div>)}</div>
          <div style={{ textAlign: 'center', marginTop: 36 }}>
            <Link to="/replay" className="btn chunky">{t.runReplay} <ArrowRight size={15} /></Link>
          </div>
        </div>
      </section>

      <section className="sec">
        <div className="wrap split sortsec">
          <div className="reveal">
            <span className="label">{t.sortLabel}</span>
            <h2>{t.sortTitle}</h2>
            <p className="muted">{t.sortBody}</p>
          </div>
          <div className="win reveal">
            <div className="bar" style={{ background: 'var(--bar-sky)' }}><span>REORDER.BUF</span><span><i /><i /></span></div>
            <div className="screen" style={{ padding: 14 }}>
              <SortAnim labels={{ aria: t.sortAria, arrive: t.sortArrive, buffer: t.sortBuffer, process: t.sortProcess }} />
            </div>
          </div>
        </div>
      </section>

      <section className="photo-band" style={{ backgroundImage: 'url(/photos/server-racks.jpg)' }}>
        <div className="wrap reveal"><p className="quote">{t.quote}</p><p className="cite">{t.quoteCite}</p></div>
      </section>

      <section className="sec">
        <div className="wrap">
          <p className="quote" style={{ textAlign: 'left', maxWidth: 680, margin: 0 }}>{t.q2}</p>
          <p className="muted" style={{ fontSize: '.85rem', margin: '10px 0 30px' }}>— {t.q2c}</p>
          <div className="grid3">
            {[[t.p1t, t.p1d, ShieldCheck], [t.p2t, t.p2d, Lock], [t.p3t, t.p3d, Languages]].map(([h, d, Ico], i) => (
              <div className="card reveal" key={h} style={{ transitionDelay: `${i * 0.1}s` }}><div className="row" style={{ justifyContent: 'space-between' }}><span className="ico"><Ico size={20} /></span><span className="n">0{i + 1}</span></div><h3 style={{ margin: '8px 0 6px' }}>{h}</h3><p className="muted" style={{ margin: 0, fontSize: '.9rem' }}>{d}</p></div>
            ))}
          </div>
        </div>
      </section>

      <section className="sec">
        <div className="wrap">
          <div className="dotgrid split reveal">
            <div>
              <span className="label">{t.checkLabel}</span>
              <h2>{t.checkTitle}</h2>
              <p className="muted">{t.checkSub}</p>
              <div className="cta"><Link to="/replay" className="btn outline">{t.runReplay} <ArrowRight size={14} /></Link><Link to="/inspect" className="btn ghost">{t.inspect} <ArrowRight size={14} /></Link></div>
            </div>
            <div>
              <div className="card" style={{ padding: 22 }}>
                <div className="row" style={{ justifyContent: 'space-between', marginBottom: 6 }}>
                  <span className="label" style={{ color: 'var(--mute)', margin: 0 }}>{API}</span>
                  <span className="big" aria-live="polite">{passed}<small> / 5</small></span>
                </div>
                <ul className="check">
                  {labels.map(([l, code], i) => (
                    <li key={l}>
                      {live[i] === null ? <Loader2 size={16} className="muted" /> : live[i] ? <Check size={16} className="ok" /> : <X size={16} className="no" />}
                      <span>{l}</span><span className="mono">{code}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div className="sticky"><span className="label">{t.sticky}</span>{t.stickyT}</div>
            </div>
          </div>
        </div>
      </section>

      <section className="sec">
        <div className="wrap split" style={{ alignItems: 'start' }}>
          <div>
            <span className="label">{t.resLabel}</span>
            <h2>{t.resTitle}</h2>
            <p className="muted">{t.limitsTitle} {t.l1}</p>
            <figure className="ph reveal" style={{ marginTop: 24 }}>
              <img src="/photos/contactless.jpg" alt={t.galPay} loading="lazy" decoding="async" />
              <figcaption>{t.galPay}</figcaption>
            </figure>
          </div>
          <ul className="results reveal">
            {SCORING.map(([d, m]) => <li key={d}><b>{d}</b><span className="mono">{m} marks</span></li>)}
          </ul>
        </div>
      </section>

      <section className="sec" style={{ borderBottom: 0 }}>
        <div className="wrap">
          <div className="card bigcta reveal">
            <h2>{t.ctaBig}</h2>
            <p className="muted">{t.ctaSub}</p>
            <Link to="/replay" className="btn">{t.runReplay} <ArrowUpRight size={15} /></Link>
          </div>
        </div>
      </section>
    </>
  )
}
