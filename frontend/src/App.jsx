import { useEffect, useState } from 'react'
import { Routes, Route, NavLink, Link } from 'react-router-dom'
import { Menu, Moon, Sun, Info, ArrowUp, Pause, Play } from 'lucide-react'
import { LangCtx, STR } from './i18n.jsx'
import Overview from './pages/Overview.jsx'
import Replay from './pages/Replay.jsx'
import Inspector from './pages/Inspector.jsx'

function load(key, dflt) { try { return localStorage.getItem(key) || dflt } catch { return dflt } }
function save(key, v) { try { localStorage.setItem(key, v) } catch { /* private mode */ } }

export function Logo({ size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 3a9 9 0 1 0 6.4 15.4A7 7 0 0 1 12 3z" fill="#efb34f" />
      <circle cx="17.5" cy="6.5" r="1.4" fill="#b9e2bd" />
      <circle cx="20" cy="11" r=".9" fill="#b9e2bd" />
    </svg>
  )
}

export default function App() {
  const [lang, setLang] = useState(() => load('nw-lang', 'en'))
  const [theme, setTheme] = useState(() => load('nw-theme',
    window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'))
  const [still, setStill] = useState(() => load('nw-still', '0') === '1')
  const [open, setOpen] = useState(false)
  const t = STR[lang]

  useEffect(() => { document.documentElement.dataset.theme = theme; save('nw-theme', theme) }, [theme])
  useEffect(() => { document.documentElement.lang = lang === 'bn' ? 'bn' : 'en'; save('nw-lang', lang) }, [lang])
  useEffect(() => { document.documentElement.classList.toggle('still', still); save('nw-still', still ? '1' : '0') }, [still])

  const links = [['/', t.overview], ['/replay', t.replay], ['/inspect', t.inspect]]

  return (
    <LangCtx.Provider value={{ lang, t }}>
      <a className="skip" href="#main">{t.skip}</a>
      <div className="banner" role="note"><Info size={14} style={{ verticalAlign: '-2px', marginRight: 6 }} /><b>{t.banner}</b>{t.bannerSub}</div>
      <header className="hdr">
        <div className="wrap">
          <Link to="/" className="brand" aria-label="Night Watch">
            <span className="logo"><Logo /></span>
            <span><b>Night Watch</b><small>{t.brandSub}</small></span>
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
              {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <button className="iconbtn menu-btn" aria-label="Menu" aria-expanded={open} onClick={() => setOpen(!open)}>
              <Menu size={18} />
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
          <div className="top">
            <h2 style={{ margin: 0, maxWidth: 460 }}>{t.ctaTitle}</h2>
            <Link to="/replay" className="btn gold">{t.runReplay}</Link>
          </div>
          <div className="cols">
            <div>
              <div className="brand" style={{ marginBottom: 10 }}>
                <span className="logo"><Logo /></span><span><b>Night Watch</b></span>
              </div>
              <p style={{ fontSize: '.9rem', opacity: .85, maxWidth: 380 }}>{t.foot}</p>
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
              <button onClick={() => setStill(!still)}>{still ? <Play size={13} /> : <Pause size={13} />} {still ? t.stillOff : t.stillOn}</button>
              <button onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}><ArrowUp size={13} /> {t.top}</button>
            </span>
          </div>
        </div>
      </footer>
    </LangCtx.Provider>
  )
}
