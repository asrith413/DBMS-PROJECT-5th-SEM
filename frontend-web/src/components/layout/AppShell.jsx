import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  Activity,
  Boxes,
  ChartNoAxesCombined,
  ChevronLeft,
  Command,
  Database,
  FileClock,
  LayoutDashboard,
  LogOut,
  Menu,
  RadioTower,
  Search,
  Shield,
  ShieldAlert,
  Terminal,
  Users,
  X,
} from 'lucide-react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'

import ThemeToggle from '../common/ThemeToggle'
import { useAuth } from '../../context/AuthContext'
import { api } from '../../services/api'

const navigation = [
  { to: '/dashboard', label: 'SOC Overview', icon: LayoutDashboard, roles: ['ADMIN', 'ANALYST', 'REPORTER'] },
  { to: '/incidents', label: 'Incidents', icon: ShieldAlert, roles: ['ADMIN', 'ANALYST', 'REPORTER'] },
  { to: '/security-logs', label: 'Security Logs', icon: RadioTower, roles: ['ADMIN', 'ANALYST'] },
  { to: '/analysts', label: 'Analysts', icon: Users, roles: ['ADMIN'] },
  { to: '/assets', label: 'Assets', icon: Boxes, roles: ['ADMIN', 'ANALYST'] },
  { to: '/threat-actors', label: 'Threat Actors', icon: Activity, roles: ['ADMIN', 'ANALYST'] },
  { to: '/audit', label: 'Audit Trail', icon: FileClock, roles: ['ADMIN', 'ANALYST'] },
  { to: '/reports', label: 'Reports', icon: ChartNoAxesCombined, roles: ['ADMIN'] },
  { to: '/sql-console', label: 'SQL Console', icon: Database, roles: ['ADMIN'] },
  { to: '/db-lab', label: 'Database Lab', icon: Activity, roles: ['ADMIN'] },
]

function formatSocUtc(date) {
  const iso = date.toISOString()
  return `${iso.slice(11, 19)} UTC`
}

export default function AppShell() {
  const { user, logout } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true, state: null })
  }

  const [mobileOpen, setMobileOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(false)
  const [serviceState, setServiceState] = useState('checking')
  const [posture, setPosture] = useState('GUARDED')
  const [utcNow, setUtcNow] = useState(() => formatSocUtc(new Date()))
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [paletteQuery, setPaletteQuery] = useState('')
  const paletteInputRef = useRef(null)

  const allowed = useMemo(
    () => navigation.filter((item) => item.roles.includes(user.role)),
    [user.role],
  )

  useEffect(() => {
    const tick = window.setInterval(() => setUtcNow(formatSocUtc(new Date())), 1000)
    return () => window.clearInterval(tick)
  }, [])

  useEffect(() => {
    const onKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((open) => !open)
      } else if (event.key === 'Escape') {
        setPaletteOpen(false)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  useEffect(() => {
    if (paletteOpen) {
      setPaletteQuery('')
      requestAnimationFrame(() => paletteInputRef.current?.focus())
    }
  }, [paletteOpen])

  useEffect(() => {
    let active = true
    let timer
    const checkDependencies = async () => {
      try {
        const [depResult, incidentsResult] = await Promise.allSettled([
          api.system.dependencies(),
          api.incidents.list({ limit: 50 }),
        ])
        if (!active) return
        if (depResult.status === 'fulfilled') {
          const result = depResult.value
          setServiceState(
            result.postgresql === 'available' && result.mongodb === 'available'
              ? 'healthy'
              : 'degraded',
          )
        } else {
          setServiceState('offline')
        }
        if (incidentsResult.status === 'fulfilled' && Array.isArray(incidentsResult.value)) {
          const openCases = incidentsResult.value.filter(
            (item) => item.status !== 'Resolved' && item.status !== 'Closed',
          )
          const hasCritical = openCases.some(
            (item) => String(item.severity?.level || '').toLowerCase() === 'critical',
          )
          const hasBreach = openCases.some((item) => Boolean(item.sla?.sla_breached))
          setPosture(hasCritical ? 'CRITICAL' : hasBreach ? 'ELEVATED' : 'GUARDED')
        }
      } catch {
        if (active) setServiceState('offline')
      }
      if (active) timer = window.setTimeout(checkDependencies, 60000)
    }
    checkDependencies()
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [location.pathname])

  const serviceDisplay = {
    checking: { label: 'CHECKING', color: 'bg-slate-500', text: 'text-slate-400' },
    healthy: { label: 'SYSTEMS READY', color: 'bg-emerald-400', text: 'text-emerald-300' },
    degraded: { label: 'DEGRADED', color: 'bg-amber-400', text: 'text-amber-300' },
    offline: { label: 'API OFFLINE', color: 'bg-red-400', text: 'text-red-300' },
  }[serviceState]

  const postureStyle = {
    CRITICAL: 'border-red-500/40 bg-red-500/10 text-red-300',
    ELEVATED: 'border-amber-500/40 bg-amber-500/10 text-amber-300',
    GUARDED: 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300',
  }[posture]

  const paletteItems = useMemo(() => {
    const trimmed = paletteQuery.trim()
    const items = allowed.filter((item) =>
      item.label.toLowerCase().includes(trimmed.toLowerCase()),
    )
    const idMatch = trimmed.match(/^#?(\d+)$/)
    if (idMatch) {
      items.unshift({
        to: `/incidents/${idMatch[1]}`,
        label: `Jump to Incident #${idMatch[1]}`,
        icon: ShieldAlert,
      })
    }
    return items
  }, [allowed, paletteQuery])

  const SidebarContent = () => (
    <>
      <div className={`flex h-20 items-center border-b border-slate-700/70 ${collapsed ? 'justify-center px-3' : 'gap-3 px-5'}`}>
        <div className="grid h-10 w-10 shrink-0 place-items-center rounded-md border border-cyan-400/50 bg-cyan-400/10 text-cyan-300">
          <Shield className="h-5 w-5" />
        </div>
        {!collapsed && (
          <div className="min-w-0">
            <p className="font-display font-bold tracking-[0.16em] text-white">CIMS // SOC</p>
            <p className="truncate font-mono text-[10px] uppercase tracking-[0.14em] text-slate-400">PG16 + MONGO8</p>
          </div>
        )}
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto p-3" aria-label="Primary navigation">
        {!collapsed && (
          <p className="px-3 pb-2 pt-2 font-mono text-[10px] font-bold uppercase tracking-[0.18em] text-slate-500">
            Command Modules
          </p>
        )}
        {allowed.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) => `group flex min-h-11 items-center rounded-md border text-sm font-medium transition ${collapsed ? 'justify-center px-2' : 'gap-3 px-3'} ${isActive ? 'border-cyan-400/45 bg-cyan-400/10 text-cyan-300' : 'border-transparent text-slate-400 hover:bg-white/[0.04] hover:text-slate-100'}`}
            title={collapsed ? label : undefined}
          >
            <Icon className="h-[18px] w-[18px] shrink-0" />
            {!collapsed && <span>{label}</span>}
          </NavLink>
        ))}
      </nav>
      <div className="border-t border-slate-700/70 p-3">
        <div className={`mb-2 rounded-md border border-slate-700/70 bg-navy-900/90 ${collapsed ? 'p-2' : 'p-3'}`}>
          <div className={`flex items-center ${collapsed ? 'justify-center' : 'gap-3'}`}>
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-md border border-cyan-400/35 bg-cyan-400/10 font-mono text-sm font-bold text-cyan-300">
              {user.name?.slice(0, 1).toUpperCase()}
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-slate-200">{user.name}</p>
                <p className="font-mono text-[11px] uppercase tracking-wider text-cyan-300">{user.role}</p>
              </div>
            )}
          </div>
        </div>
        <button type="button" onClick={handleLogout} className={`flex min-h-10 w-full items-center rounded-md px-3 text-sm font-medium text-slate-400 transition hover:bg-red-500/10 hover:text-red-300 ${collapsed ? 'justify-center' : 'gap-3'}`} title="Sign out">
          <LogOut className="h-[18px] w-[18px]" />
          {!collapsed && 'Sign out'}
        </button>
      </div>
    </>
  )

  return (
    <div className="min-h-screen overflow-x-hidden bg-navy-950 text-slate-100">
      {mobileOpen && <button type="button" className="fixed inset-0 z-30 bg-black/70 lg:hidden" onClick={() => setMobileOpen(false)} aria-label="Close navigation" />}
      <aside className={`fixed inset-y-0 left-0 z-40 flex border-r border-slate-700/70 bg-navy-900 transition-all duration-200 ${mobileOpen ? 'translate-x-0' : '-translate-x-full'} ${collapsed ? 'w-20' : 'w-64'} lg:translate-x-0`}>
        <div className="flex w-full flex-col"><SidebarContent /></div>
        <button type="button" onClick={() => setMobileOpen(false)} className="absolute right-3 top-3 rounded p-2 text-slate-400 lg:hidden" aria-label="Close navigation"><X className="h-5 w-5" /></button>
      </aside>
      <div className={`transition-[padding] duration-200 ${collapsed ? 'lg:pl-20' : 'lg:pl-64'}`}>
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-slate-700/60 bg-navy-950/90 px-4 backdrop-blur sm:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button type="button" className="rounded-md p-2 text-slate-400 hover:bg-white/5 hover:text-white lg:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation"><Menu className="h-5 w-5" /></button>
            <button type="button" className="hidden rounded-md p-2 text-slate-500 hover:bg-white/5 hover:text-white lg:block" onClick={() => setCollapsed((value) => !value)} aria-label={collapsed ? 'Expand navigation' : 'Collapse navigation'}><ChevronLeft className={`h-5 w-5 transition ${collapsed ? 'rotate-180' : ''}`} /></button>
            <div className={`hidden items-center gap-2 rounded border px-2.5 py-1 font-mono text-[11px] font-semibold tracking-wider sm:inline-flex ${postureStyle}`}>
              <Terminal className="h-3.5 w-3.5" />
              <span>POSTURE: {posture}</span>
            </div>
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="hidden items-center gap-2 rounded-md border border-slate-700/70 bg-navy-900/90 px-2.5 py-1.5 text-xs text-slate-400 transition hover:border-cyan-400/50 hover:text-slate-100 md:inline-flex"
              title="Quick jump (Ctrl+K)"
            >
              <Search className="h-3.5 w-3.5" />
              <span>Quick jump…</span>
              <kbd className="rounded border border-slate-700 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">Ctrl+K</kbd>
            </button>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden font-mono text-[11px] tabular-nums text-slate-400 xl:inline">{utcNow}</span>
            <ThemeToggle showLabel />
            <div className="flex items-center gap-2 text-xs text-slate-500">
              <span className="hidden sm:inline">API</span>
              <span className={`h-2 w-2 rounded-full ${serviceDisplay.color}`} />
              <span className={`font-mono ${serviceDisplay.text}`}>{serviceDisplay.label}</span>
            </div>
          </div>
        </header>
        <main className="mx-auto min-h-[calc(100vh-4rem)] max-w-[1600px] min-w-0 px-4 py-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>
      </div>

      {paletteOpen && createPortal(
        <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 p-4 pt-24 backdrop-blur-sm" onClick={() => setPaletteOpen(false)}>
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Quick command jump"
            className="w-full max-w-lg overflow-hidden rounded-md border border-slate-700 bg-navy-900 shadow-2xl"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="flex items-center gap-3 border-b border-slate-700/80 px-4 py-3">
              <Command className="h-4 w-4 text-cyan-300" />
              <input
                ref={paletteInputRef}
                type="text"
                value={paletteQuery}
                onChange={(event) => setPaletteQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && paletteItems[0]) {
                    navigate(paletteItems[0].to)
                    setPaletteOpen(false)
                  }
                }}
                placeholder="Type module name or incident #ID (e.g. 1)…"
                className="w-full bg-transparent text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
              />
              <button type="button" onClick={() => setPaletteOpen(false)} className="rounded p-1 text-slate-400 hover:text-white" aria-label="Close command palette">
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="max-h-72 divide-y divide-slate-800 overflow-y-auto p-1.5">
              {paletteItems.length ? paletteItems.map(({ to, label, icon: Icon }) => (
                <button
                  key={to}
                  type="button"
                  onClick={() => {
                    navigate(to)
                    setPaletteOpen(false)
                  }}
                  className="flex w-full items-center gap-3 rounded px-3 py-2.5 text-left text-sm text-slate-200 transition hover:bg-cyan-400/10 hover:text-cyan-300"
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="flex-1">{label}</span>
                  <span className="font-mono text-[11px] text-slate-500">{to}</span>
                </button>
              )) : (
                <p className="px-3 py-6 text-center text-xs text-slate-500">No matching modules or incident IDs.</p>
              )}
            </div>
          </div>
        </div>,
        document.body,
      )}
    </div>
  )
}
