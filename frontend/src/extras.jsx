import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { X } from 'lucide-react'
import { API } from './api.js'
import { startGradient } from './gradient.js'

// Living gradient: three blurred blobs drifting on transforms only. Frozen by reduced motion and "still".
// Live WebGL2 wave gradient behind the page; the CSS blobs stay as the no-WebGL2 fallback.
export function LiveGradient() {
  const ref = useRef(null)
  const [gl, setGl] = useState(true)
  useEffect(() => {
    let stop = null
    try { stop = startGradient(ref.current, () => setGl(false)) } catch (e) { console.warn('live gradient off:', e) }
    if (!stop) setGl(false)
    return () => stop?.()
  }, [])
  useEffect(() => { document.documentElement.classList.toggle('no-gl', !gl) }, [gl])
  return gl ? <canvas ref={ref} className="live-gl" aria-hidden="true" /> : <Aurora />
}

function Aurora() {
  return (
    <div className="aurora" aria-hidden="true">
      <span className="blob b1" /><span className="blob b2" /><span className="blob b3" />
    </div>
  )
}

// A pill that slides under the active nav link. Width is set instantly; only transform animates.
export function NavPill() {
  const { pathname } = useLocation()
  const me = useRef(null)
  const [box, setBox] = useState(null)
  useLayoutEffect(() => {
    const measure = () => {
      const a = me.current?.parentElement?.querySelector('a.active')
      setBox(a && a.offsetParent ? { x: a.offsetLeft, w: a.offsetWidth } : null)
    }
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [pathname])
  return <span ref={me} className="nav-pill" aria-hidden="true"
    style={box ? { width: box.w, transform: `translateX(${box.x}px)` } : { opacity: 0 }} />
}

// Fixed guide: every answer is written here, checked against the repo. No LLM, no event data, no scores.
const GUIDE = [
  { id: 'what', q: 'What is Night Watch?', keys: ['what', 'night watch', 'about', 'is this'],
    a: 'Night Watch is a real-time fraud rule engine for Byte City Bank. The risk desk speaks its rules in English; Night Watch compiles them to exact JSON, puts a late, doubled and shuffled event stream back in order, and answers every POST /decide with a decision, reason codes, matched rules, actions, the balance after and the facts it used.' },
  { id: 'replay', q: 'Replay a night', keys: ['replay', 'dashboard', 'run', 'night 0', 'demo'], go: '/replay', goLabel: 'Open live replay',
    a: 'The live replay sends the official Night 0 file to the real backend with its own test session and checks every graded field against the expected answer.' },
  { id: 'compile', q: 'How are English rules compiled?', keys: ['compile', 'english', 'rule', 'llm', 'model', 'json'],
    a: 'Only the rule texts go to language models, never event data. Several free models vote (NVIDIA nemotron and inkling, XPL gpt-6-luna); two identical answers win. Each vote is checked: known fact names only, valid JSON shape. Agreed rules are cached by text, so a repeated ruleset compiles instantly. A hand-written suite of 30 paraphrases scored 29 to 30 of 30 across runs.' },
  { id: 'order', q: 'What happens with out-of-order events?', keys: ['order', 'out-of-order', 'late', 'duplicate', 'seq', 'gap', 'shuffle'],
    a: 'Each session keeps a reorder buffer keyed by seq. An event that arrives early waits for the ones before it, then everything is decided in seq order. A duplicate gets the stored answer again; the same seq with a different payload gets 409.' },
  { id: 'score', q: 'How is it scored?', keys: ['score', 'graded', 'grade', 'test', 'tests', 'judge'],
    a: 'Automated tests compare every HTTP status, error code, decision, reason codes, matched rules, actions, balance after and each fact with a reference service. Locally: 45 tests pass and the Night 0 replay matches 7 of 7 deliveries.' },
  { id: 'arch', q: 'Show the architecture', keys: ['architecture', 'how it works', 'pipeline', 'design'], go: '/', goLabel: 'See how it works',
    a: 'One FastAPI service, one worker, all state in memory. Validate, then order (reorder buffer), then compile rules (model votes, checker, cache), then decide with a deterministic 7-step money pipeline. The models understand the rules; plain code enforces them.' },
]

function answer(text) {
  const t = text.toLowerCase()
  return GUIDE.find((g) => g.keys.some((k) => t.includes(k)))
}

const SPOT = 'nw-watchman'

// "Watchman": a face whose eyes follow the pointer; opens the guide. Arrow keys move it, Enter opens it.
export function Watchman() {
  const [open, setOpen] = useState(false)
  const [msgs, setMsgs] = useState([{ who: 'bot', text: 'Hi, I am Watchman. Ask about Night Watch or pick a question.' }])
  const [input, setInput] = useState('')
  const [pos, setPos] = useState(() => { try { return JSON.parse(localStorage.getItem(SPOT)) || { r: 20, b: 20 } } catch { return { r: 20, b: 20 } } })
  const [look, setLook] = useState({ x: 0, y: 0 })
  const face = useRef(null), panel = useRef(null), field = useRef(null), drag = useRef(null)
  const clamp = (r, b) => ({ r: Math.max(8, Math.min(window.innerWidth - 72, r)), b: Math.max(8, Math.min(window.innerHeight - 80, b)) })
  // Drag with mouse, pen or touch; a move under 5 px still counts as a click.
  const down = (e) => { drag.current = { x: e.clientX, y: e.clientY, r: pos.r, b: pos.b, moved: false }; e.currentTarget.setPointerCapture(e.pointerId) }
  const move = (e) => {
    const d = drag.current; if (!d) return
    const dx = e.clientX - d.x, dy = e.clientY - d.y
    if (!d.moved && Math.hypot(dx, dy) < 5) return
    d.moved = true; setPos(clamp(d.r - dx, d.b - dy))
  }
  const up = () => { const d = drag.current; drag.current = null; return d?.moved }
  const nav = useNavigate()

  useEffect(() => {
    const move = (e) => {
      const r = face.current?.getBoundingClientRect(); if (!r) return
      const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2)
      const d = Math.hypot(dx, dy) || 1
      setLook({ x: (dx / d) * 3, y: (dy / d) * 3 })
    }
    window.addEventListener('pointermove', move)
    return () => window.removeEventListener('pointermove', move)
  }, [])
  useEffect(() => { try { localStorage.setItem(SPOT, JSON.stringify(pos)) } catch { /* private mode */ } }, [pos])
  // A spot saved on a wide screen must still fit a phone: re-clamp on load and on resize.
  useEffect(() => {
    const fit = () => setPos((p) => clamp(p.r, p.b))
    fit(); window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])
  useEffect(() => { if (open) field.current?.focus() }, [open])

  const fixed = (text) => {
    const hit = answer(text)
    return hit ? { who: 'bot', text: hit.a, go: hit.go, goLabel: hit.goLabel, src: `Guide › ${hit.q}` }
      : { who: 'bot', text: 'I only know about Night Watch. Try one of the questions below.' }
  }
  // Chips use the fixed guide; typed questions go to a free model via /guide (question text only), with the fixed guide as fallback.
  const ask = async (text, typed) => {
    setInput('')
    if (!typed) { setMsgs((m) => [...m, { who: 'me', text }, fixed(text)]); return }
    setMsgs((m) => [...m, { who: 'me', text }, { who: 'bot', text: 'Thinking…', pending: true }])
    let reply
    try {
      const r = await fetch(`${API}/guide`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: text.slice(0, 400) }) })
      const j = await r.json()
      reply = r.ok && j.answer ? { who: 'bot', text: j.answer, src: 'AI guide (free model, answers only about Night Watch)' } : fixed(text)
    } catch { reply = fixed(text) }
    setMsgs((m) => [...m.filter((x) => !x.pending), reply])
  }
  const faceKeys = (e) => {
    const step = 16, k = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] }[e.key]
    if (!k) return
    e.preventDefault()
    setPos((p) => clamp(p.r + k[0], p.b + k[1]))
  }
  const panelKeys = (e) => {
    if (e.key === 'Escape') { setOpen(false); face.current?.focus(); return }
    if (e.key !== 'Tab') return
    const f = panel.current.querySelectorAll('button, input, a[href]')
    const first = f[0], last = f[f.length - 1]
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }

  return (
    <>
      <button ref={face} className="watchman" style={{ right: pos.r, bottom: pos.b }} onKeyDown={faceKeys}
        onPointerDown={down} onPointerMove={move} onPointerUp={(e) => { if (up()) e.preventDefault(); else setOpen((o) => !o) }}
        onClick={(e) => { if (e.detail === 0) setOpen((o) => !o) }}
        aria-expanded={open} aria-label="Watchman guide (drag or use arrow keys to move it)">
        <span className="cap"><span className="badge" /></span>
        <span className="eyes">
          <span className="eye"><span className="pupil" style={{ transform: `translate(${look.x}px, ${look.y}px)` }} /></span>
          <span className="eye"><span className="pupil" style={{ transform: `translate(${look.x}px, ${look.y}px)` }} /></span>
        </span>
      </button>
      {open && (
        <div ref={panel} className="wm-panel" role="dialog" aria-modal="true" aria-label="Watchman guide" onKeyDown={panelKeys}
          style={{ right: Math.max(8, Math.min(pos.r, window.innerWidth - 392)), bottom: Math.min(pos.b + 72, Math.max(8, window.innerHeight - 200)) }}>
          <div className="wm-head"><b>Watchman</b><span>guide · only about Night Watch</span>
            <button className="iconbtn" aria-label="Close" onClick={() => { setOpen(false); face.current?.focus() }}><X size={16} /></button></div>
          <div className="wm-log" aria-live="polite">
            {msgs.map((m, i) => (
              <div key={i} className={`wm-msg ${m.who}`}>
                <p>{m.text}</p>
                {m.go && <button className="btn" onClick={() => { nav(m.go); setOpen(false) }}>{m.goLabel}</button>}
                {m.src && <small>Source: {m.src}</small>}
              </div>
            ))}
          </div>
          <div className="wm-chips">{GUIDE.map((g) => <button key={g.id} onClick={() => ask(g.q)}>{g.q}</button>)}</div>
          <form className="wm-form" onSubmit={(e) => { e.preventDefault(); if (input.trim()) ask(input.trim(), true) }}>
            <input ref={field} value={input} onChange={(e) => setInput(e.target.value)} placeholder="Ask about Night Watch" maxLength={400} aria-label="Your question" />
            <button className="btn" type="submit">Ask</button>
          </form>
        </div>
      )}
    </>
  )
}
