import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api, getToken, setToken } from './api'
import Applications from './pages/Applications'
import DSA from './pages/DSA'
import FollowUps from './pages/FollowUps'
import Jobs from './pages/Jobs'
import Matching from './pages/Matching'
import Optimizer from './pages/Optimizer'
import Prep from './pages/Prep'
import ProgressPage from './pages/Progress'
import Recruiters from './pages/Recruiters'
import Settings from './pages/Settings'
import Sources from './pages/Sources'
import Start from './pages/Start'
import Tailor from './pages/Tailor'
import Today from './pages/Today'

// The job-search pipeline, in the order you work through it.
const NAV = [
  { to: '/', label: 'My jobs & prep', icon: '★' },
  { to: '/tailor', label: 'Tailor to a JD', icon: '✎' },
  { to: '/today', label: 'Today', icon: '⌂' },
  { to: '/jobs', label: 'Jobs', icon: '1' },
  { to: '/matching', label: 'Matching', icon: '2' },
  { to: '/optimizer', label: 'Resume', icon: '3' },
  { to: '/applications', label: 'Applications', icon: '4' },
  { to: '/recruiters', label: 'Recruiters', icon: '5' },
  { to: '/dsa', label: 'DSA', icon: '6' },
  { to: '/prep', label: 'Interview Prep', icon: '7' },
  { to: '/followups', label: 'Follow-ups', icon: '8' },
  { to: '/progress', label: 'Progress', icon: '9' },
]

type Theme = 'light' | 'dark' | 'system'

function readTheme(): Theme {
  try {
    return (localStorage.getItem('hiretrack-theme') as Theme) || 'system'
  } catch {
    return 'system'
  }
}

function Shell({ onStartOver }: { onStartOver: () => void }) {
  const location = useLocation()
  const [dueCount, setDueCount] = useState(0)
  const [theme, setTheme] = useState<Theme>(readTheme)

  useEffect(() => {
    api.followups
      .list(0)
      .then((items) => setDueCount(items.filter((i) => i.kind === 'application' || i.kind === 'recruiter').length))
      .catch(() => setDueCount(0))
  }, [location.pathname])

  useEffect(() => {
    const root = document.documentElement
    if (theme === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', theme)
    try {
      localStorage.setItem('hiretrack-theme', theme)
    } catch {
      /* storage unavailable */
    }
  }, [theme])

  const nextTheme: Record<Theme, Theme> = { system: 'light', light: 'dark', dark: 'system' }

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          HireTrack<small>Job search & interview prep</small>
        </div>
        <nav className="nav" aria-label="Main">
          {NAV.map((item) => (
            <NavLink key={item.to} to={item.to} end={item.to === '/'}>
              <span className="step">{item.icon}</span>
              {item.label}
              {item.to === '/followups' && dueCount > 0 && <span className="badge">{dueCount}</span>}
            </NavLink>
          ))}
          <div className="nav-sep" />
          <NavLink to="/sources">
            <span className="step">↻</span>Job sources
          </NavLink>
          <NavLink to="/settings">
            <span className="step">⚙</span>Profile & goals
          </NavLink>
        </nav>
        <div className="sidebar-foot">
          <button className="theme-toggle" onClick={() => setTheme(nextTheme[theme])}>
            Theme: {theme}
          </button>
          <button
            className="theme-toggle"
            onClick={() => window.confirm('Start over? Your résumé, jobs and progress in this session will be cleared.') && onStartOver()}
          >
            Start over
          </button>
        </div>
      </aside>
      <nav className="mobile-nav" aria-label="Main">
        {[...NAV, { to: '/sources', label: 'Sources' }, { to: '/settings', label: 'Profile' }].map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === '/'}>
            {item.label}
          </NavLink>
        ))}
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<Start />} />
          <Route path="/tailor" element={<Tailor />} />
          <Route path="/today" element={<Today />} />
          <Route path="/jobs" element={<Jobs />} />
          <Route path="/matching" element={<Matching />} />
          <Route path="/optimizer" element={<Optimizer />} />
          <Route path="/applications" element={<Applications />} />
          <Route path="/recruiters" element={<Recruiters />} />
          <Route path="/dsa" element={<DSA />} />
          <Route path="/prep" element={<Prep />} />
          <Route path="/followups" element={<FollowUps />} />
          <Route path="/progress" element={<ProgressPage />} />
          <Route path="/sources" element={<Sources />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </main>
    </div>
  )
}

/** Use the session token in this browser, or quietly start a private guest session. */
async function ensureSession(): Promise<void> {
  if (getToken()) {
    try {
      await api.auth.me()
      return
    } catch {
      setToken(null)
    }
  }
  setToken((await api.auth.guest()).token)
}

export default function App() {
  const [ready, setReady] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [session, setSession] = useState(0)

  const restart = useCallback(() => {
    setToken(null)
    setReady(false)
    setError(null)
    setSession((n) => n + 1)
  }, [])

  useEffect(() => {
    let cancelled = false
    ensureSession()
      .then(() => !cancelled && setReady(true))
      .catch(() => !cancelled && setError('Could not reach the server. Please reload the page in a minute.'))
    return () => {
      cancelled = true
    }
  }, [session])

  useEffect(() => {
    window.addEventListener('hiretrack-unauthorized', restart)
    return () => window.removeEventListener('hiretrack-unauthorized', restart)
  }, [restart])

  if (!ready) {
    return (
      <div className="muted" style={{ minHeight: '100vh', display: 'grid', placeItems: 'center', padding: 16, textAlign: 'center' }}>
        {error ?? 'Starting HireTrack… (the free server can take up to a minute to wake up)'}
      </div>
    )
  }
  return (
    <BrowserRouter>
      <Shell key={session} onStartOver={restart} />
    </BrowserRouter>
  )
}
