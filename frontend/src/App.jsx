import { useEffect, useState } from 'react'
import { Routes, Route, NavLink, Link } from 'react-router-dom'
import { Menu, Moon, Sun, ArrowUp, Pause, Play, Info } from 'lucide-react'
import { LangCtx, STR } from './i18n.jsx'
import Overview from './pages/Overview.jsx'
import Replay from './pages/Replay.jsx'
import Inspector from './pages/Inspector.jsx'

function load(key, dflt) { try { return localStorage.getItem(key) || dflt } catch { return dflt } }
function save(key, v) { try { localStorage.setItem(key, v) } catch { /* private mode */ } }

// Night Watch mark: a watch-eye over a ledger line.
export function Logo({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6S2 12 2 12z" stroke="var(--ink)" strokeWidth="1.6" />
      <circle cx="12" cy="12" r="3" fill="var(--signal)" />
      <path d="M4 21h16" stroke="var(--signal)" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  )
}

export default function App() {
  const [lang, setLang] = useState(() => load('nw-lang', 'en'))
  const [theme, setTheme] = useState(() => load('nw-theme', 'light'))
  const [still, setStill] = useState(() => load('nw-still', '0') === '1')
  const [open, setOpen] = useState(false)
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
            <img src="/brand/night-watch-icon.svg" alt="" width="40" height="40" />
            <b>Night Watch</b><small>{t.brandSub}</small>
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

      <footer className="ftr">
        <div className="wrap">
          <div className="cols">
            <div>
              <div className="name">Night Watch</div>
              <p className="mono muted" style={{ fontSize: '.68rem', letterSpacing: '.12em', textTransform: 'uppercase', margin: '4px 0 12px' }}>FastAPI · Python · React · Byte City Bank</p>
              <p className="muted" style={{ fontSize: '.88rem', maxWidth: 400 }}>{t.foot}</p>
              <p className="note" style={{ marginTop: 0 }}><Info size={14} style={{ flex: 'none', marginTop: 3 }} /> {t.banner} {t.bannerSub}</p>
            </div>
            <div>
              <h3>{t.explore}</h3>
              <ul>{links.map(([to, label]) => <li key={to}><Link to={to}>{label}</Link></li>)}</ul>
            </div>
            <div>
              <h3>{t.built}</h3>
              <ul><li>FastAPI · Python</li><li>React · Vite</li><li>Claude (rule compiler)</li><li>Render</li></ul>
            </div>
          </div>
          <div className="bottom">
            <span>© 2026 {t.team} · RUET CSE Fest 2K27</span>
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
