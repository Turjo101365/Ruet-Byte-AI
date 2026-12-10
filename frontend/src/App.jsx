import { useEffect, useState } from 'react'
import { Routes, Route, NavLink, Link, useLocation } from 'react-router-dom'
import { Menu, Moon, Sun, ArrowUp, ArrowUpRight, Pause, Play, Info, Copy, Check } from 'lucide-react'
import { LangCtx, STR } from './i18n.jsx'
import Overview, { BackendStatus } from './pages/Overview.jsx'
import { API } from './api.js'
import { CityNight } from './illustrations.jsx'
import Replay from './pages/Replay.jsx'
import Inspector from './pages/Inspector.jsx'

function load(key, dflt) { try { return localStorage.getItem(key) || dflt } catch { return dflt } }
function save(key, v) { try { localStorage.setItem(key, v) } catch { /* private mode */ } }

// Night Watch mark: a watch-eye over a ledger line.
// Logo A, "crescent eye": an open eye whose pupil is a crimson crescent moon, with one star.
export function Logo({ size = 32, title }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role={title ? 'img' : undefined} aria-hidden={title ? undefined : true} className="logo-mark">
      {title && <title>{title}</title>}
      <rect width="64" height="64" rx="14" fill="#14161c" />
      <path d="M8 32 C18 18 46 18 56 32 C46 46 18 46 8 32 Z" fill="none" stroke="#f4ecd8" strokeWidth="3" strokeLinejoin="round" />
      <circle cx="32" cy="32" r="9" fill="#a5123a" />
      <circle cx="35.5" cy="29" r="7.2" fill="#14161c" />
      <circle className="logo-star" cx="44" cy="14" r="1.4" fill="#f2d06b" />
    </svg>
  )
}

export default function App() {
  const [lang, setLang] = useState(() => load('nw-lang', 'en'))
  const [theme, setTheme] = useState(() => load('nw-theme', 'light'))
  const [still, setStill] = useState(() => load('nw-still', '0') === '1')
  const [open, setOpen] = useState(false)
  const [copied, setCopied] = useState(false)
  const loc = useLocation()
  useEffect(() => {
    const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target) } }), { threshold: 0.12 })
    const els = document.querySelectorAll('.reveal:not(.in)')
    els.forEach((el) => io.observe(el))
    return () => io.disconnect()
  }, [loc.pathname])
  const copyEp = () => {
    const url = `${API.startsWith('http') ? API : location.origin + API}/decide`
    navigator.clipboard?.writeText(url).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500) }).catch(() => {})
  }
  const t = STR[lang]

  useEffect(() => { document.documentElement.dataset.theme = theme; save('nw-theme', theme) }, [theme])
  useEffect(() => { document.documentElement.lang = lang === 'bn' ? 'bn' : 'en'; save('nw-lang', lang) }, [lang])
  useEffect(() => { document.documentElement.classList.toggle('still', still); save('nw-still', still ? '1' : '0') }, [still])

  const links = [['/', t.overview], ['/replay', t.replay], ['/inspect', t.inspect]]

  return (
    <LangCtx.Provider value={{ lang, t }}>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus() }}>{t.skip}</a>
      <header className="hdr">
        <div className="wrap">
          <Link to="/" className="brand" aria-label="Night Watch">
            <Logo size={34} /><b>Night Watch</b><small>{t.brandSub}</small>
          </Link>
          <nav className={`nav ${open ? 'open' : ''}`} aria-label="Main">
            {links.map(([to, label]) => (
              <NavLink key={to} to={to} end onClick={() => setOpen(false)}>{label}</NavLink>
            ))}
          </nav>
          <div className="tools">
            <div className="seg" role="group" aria-label="Language">
              <button aria-pressed={lang === 'en'} onClick={() => setLang('en')}>EN</button>
              <button aria-pressed={lang === 'bn'} onClick={() => setLang('bn')}>বাং</button>
            </div>
            <button className="iconbtn" aria-label={theme === 'dark' ? 'Light mode' : 'Dark mode'}
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>
              {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
            </button>
            <Link to="/replay" className="btn cta-top">{t.runReplay}</Link>
            <button className="iconbtn menu-btn" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
              <Menu size={17} />
            </button>
          </div>
        </div>
      </header>

      <main id="main">
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/replay" element={<Replay />} />
          <Route path="/inspect" element={<Inspector />} />
          <Route path="*" element={<Overview />} />
        </Routes>
      </main>

      <CityNight />
      <footer className="ftr">
        <div className="wrap">
          <div className="ftr-top">
            <div>
              <span className="ftr-k">RUET CSE Fest 2K27 · AI Hackathon</span>
              <div className="row" style={{ gap: 18, alignItems: 'center', marginBottom: 14 }}><Logo size={64} /><p className="ftr-big" style={{ margin: 0 }}>Night <em>Watch</em></p></div>
              <p className="ftr-lead">{t.foot}</p>
            </div>
            <div className="ftr-ep">
              <span className="ftr-k">{t.backend}</span>
              <code>{API.startsWith('http') ? API : `${location.origin}${API}`}/decide</code>
              <div className="row" style={{ justifyContent: 'space-between', marginTop: 12 }}>
                <BackendStatus />
                <button type="button" className="ftr-copy" onClick={copyEp}>{copied ? <Check size={13} /> : <Copy size={13} />} {copied ? 'Copied' : 'Copy'}</button>
              </div>
            </div>
          </div>
          <div className="ftr-cols">
            <div>
              <span className="ftr-k">{t.explore}</span>
              <ul>{links.map(([to, label]) => <li key={to}><Link to={to}>{label} <ArrowUpRight size={13} /></Link></li>)}</ul>
            </div>
            <div>
              <span className="ftr-k">{t.built}</span>
              <ul><li>FastAPI · Python 3.12</li><li>React 18 · Vite</li><li>Claude (rule compiler)</li><li>Render · Singapore</li></ul>
            </div>
            <div>
              <span className="ftr-k">Endpoints</span>
              <ul className="mono"><li>POST /decide</li><li>GET /health</li><li>GET /demo/sessions/:id</li></ul>
            </div>
          </div>
          <p className="ftr-note"><Info size={14} style={{ flex: 'none', marginTop: 2 }} /> {t.banner} {t.bannerSub}</p>
          <div className="ftr-bottom">
            <span>© 2026 {t.team}</span>
            <span className="row">
              <button onClick={() => setStill(!still)}>{still ? <Play size={12} /> : <Pause size={12} />} {still ? t.stillOff : t.stillOn}</button>
              <button onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}><ArrowUp size={12} /> {t.top}</button>
            </span>
          </div>
        </div>
      </footer>
    </LangCtx.Provider>
  )
}
