import { createContext, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { ArrowDownUp, Bell, ChevronRight, CircleUserRound, GitFork, LayoutGrid, Search, Wallet, X } from 'lucide-react'
import { dateLabel, demoStore, money } from './demo.js'
import { listNotifications, walletApiMode, walletAuth } from './walletApi.js'
import { useApiCollection } from './useApiWallets.js'
import { VerificationProvider } from './VerificationState.jsx'
import { CustomerProfileOverlay } from './CustomerOverlays.jsx'
import backIcon from './assets/otp-back.svg'

const DemoContext = createContext(null)
export function DemoProvider({ children }) {
  const [state, update] = useState(demoStore.read)
  useEffect(() => demoStore.write(state), [state])
  return <DemoContext.Provider value={{ state, update }}>{children}</DemoContext.Provider>
}
export const useDemo = () => useContext(DemoContext)
const SessionContext = createContext(null)
export function SessionProvider({ children }) {
  const { state } = useDemo()
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(Boolean(walletAuth))
  useEffect(() => {
    if (!walletAuth) return
    const { data: { subscription } } = walletAuth.auth.onAuthStateChange((event, current) => {
      setSession(current)
      setLoading(false)
    })
    return () => subscription.unsubscribe()
  }, [])
  return <SessionContext.Provider value={{ loading, signedIn: walletApiMode ? Boolean(session) : state.signedIn, user: session?.user }}>{children}</SessionContext.Provider>
}
export const useCustomerSession = () => useContext(SessionContext)
export const Brand = ({ to = '/' }) => <Link className="brand" to={to}><span className="brand-mark" aria-hidden="true" />Paysplit</Link>
export const Status = ({ children }) => <span className={'status ' + String(children).toLowerCase().replaceAll(' ', '-')}>{children}</span>
export const Empty = ({ title = 'Nothing to show yet', children }) => <div className="empty"><strong>{title}</strong><p>{children}</p></div>
export const Next = () => <ChevronRight size={17} aria-hidden="true" />
export function Dialog({ title, onClose, children, className, hideHeading = false, hideClose = false, closeLabel = 'Close dialog', closeIcon = <X size={19}/> }) {
  const ref = useRef()
  const trigger = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    trigger.current = document.activeElement
    dialog.showModal()
    return () => dialog.close()
  }, [])
  function close() {
    ref.current.close()
    trigger.current?.focus()
    onClose()
  }
  return <dialog ref={ref} className={className} aria-label={title} onCancel={event => { event.preventDefault(); close() }}>
    {(!hideHeading || !hideClose) && <div className={hideHeading ? 'dialog-close-only' : 'between'}>{!hideHeading && <h2>{title}</h2>}{!hideClose && <button type="button" className="icon-button" aria-label={closeLabel} onClick={close}>{closeIcon}</button>}</div>}
    {children}
  </dialog>
}
export function PageTitle({ title, children, description }) {
  return <div className="page-title between"><div><h1>{title}</h1>{description && <p className="muted">{description}</p>}</div><div className="actions">{children}</div></div>
}
const navigation = [
  ['/dashboard', 'Dashboard', LayoutGrid], ['/transactions', 'Transactions', ArrowDownUp],
  ['/destinations', 'Destination', Wallet], ['/rules', 'Split Rules', GitFork]
]

export function Notifications() {
  const { state, update } = useDemo()
  const [filter, setFilter] = useState('All')
  const activity = useApiCollection(walletApiMode, listNotifications)
  const read = state.readNotifications ?? []
  const entries = (walletApiMode ? activity.items : state.ledger) ?? []
  const visible = state.profile.alerts ? entries.filter(row => filter === 'All' || read.includes(row.id) === (filter === 'Read')) : []
  const today = new Date()
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  const dayKey = value => new Date(value).toLocaleDateString('en-CA')
  const groups = new Map()
  for (const row of visible) {
    const day = dayKey(row.date)
    const label = day === dayKey(today) ? 'Today' : day === dayKey(yesterday) ? 'Yesterday' : dateLabel(row.date)
    if (!groups.has(label)) groups.set(label, [])
    groups.get(label).push(row)
  }
  function markRead(id) {
    if (!read.includes(id)) update(previous => ({ ...previous, readNotifications: [...(previous.readNotifications ?? []), id] }))
  }
  return <div className="page notifications-page">
    <header><Link className="icon-button notification-back" to="/dashboard" aria-label="Back to Dashboard"><img src={backIcon} alt=""/></Link><h1>Notifications</h1></header>
    <div className="segments" aria-label="Notification status">{['All', 'Unread', 'Read'].map(label => <button key={label} aria-pressed={filter === label} onClick={() => setFilter(label)}>{label}</button>)}</div>
    {activity.loading ? <p role="status">Loading notifications…</p> : activity.error ? <p role="alert">{activity.error.message} <button onClick={activity.retry}>Try again</button></p> :
      groups.size ? [...groups].map(([label, rows]) => <section key={label}><h2>{label}</h2><ul className="notification-list">{rows.map(row => <li key={row.id}><Link to={row.path ?? '/transactions/' + row.id} onClick={() => markRead(row.id)}><Bell size={18} aria-hidden="true"/><span><strong>{row.name}</strong><small>{row.message ?? `${money(row.amount)} · ${row.status}`}</small></span></Link></li>)}</ul></section>) :
        <Empty title={state.profile.alerts ? 'No notifications' : 'Notifications are paused'}>{state.profile.alerts ? 'New account activity will appear here.' : <Link to="/settings/notifications">Notification preferences</Link>}</Empty>}
  </div>
}

export function CustomerLayout() {
  const { state } = useDemo()
  const { user } = useCustomerSession()
  const { pathname } = useLocation()
  const [profileOpen, setProfileOpen] = useState(false)
  const profileName = walletApiMode ? user?.user_metadata?.first_name || 'Profile' : state.profile.name.split(' ')[0]
  const [notifications, setNotifications] = useState(false)
  const activity = useApiCollection(walletApiMode && notifications, listNotifications)
  const recent = walletApiMode ? activity.items ?? [] : state.ledger
  return <>
    <a className="skip" href="#content">Skip to content</a>
    <header className="topbar customer-topbar"><Brand to="/dashboard"/>
      <nav aria-label="Main navigation">{navigation.map(([path, label, Icon]) => <NavLink key={path} to={path} end={path === '/dashboard'}><Icon size={20}/><span className="desktop-nav-label">{label}</span><span className="mobile-nav-label">{{ '/dashboard': 'Home', '/transactions': 'History', '/destinations': 'Destination', '/rules': 'Split Rules' }[path]}</span></NavLink>)}</nav>
      <div className="actions">
        <Link className="icon-button search-shortcut" to="/transactions?search=1" aria-label="Search transactions"><Search size={20}/></Link>
        <button className="icon-button desktop-notifications" onClick={() => setNotifications(true)} aria-label="Notifications"><Bell size={19}/></button>
        <Link className="icon-button mobile-notifications" to="/notifications" aria-label="Notifications"><Bell size={19}/></Link>
        {pathname === '/verification' ?
          <Link className="icon-button profile-link" to="/settings"><CircleUserRound size={19}/><span>{walletApiMode ? 'Profile' : profileName}</span><span className="sr-only"> settings</span></Link> :
          <><button className="icon-button profile-link profile-link-desktop" type="button" aria-haspopup="dialog" onClick={() => setProfileOpen(true)}><CircleUserRound size={19}/>{profileName}</button>
            <Link className="icon-button profile-link profile-link-mobile" to="/settings"><CircleUserRound size={19}/>{profileName}<span className="sr-only"> settings</span></Link></>}
      </div>
    </header>
    <main id="content" className="customer-main"><VerificationProvider><Outlet/></VerificationProvider></main>
    {profileOpen && <CustomerProfileOverlay onClose={() => setProfileOpen(false)}/>}
    {notifications && <Dialog title="Notifications" onClose={() => setNotifications(false)}>
      {activity.loading ? <p role="status">Loading activity…</p> : activity.error ? <p role="alert">{activity.error.message}</p> :
        activity.signIn ? <Link to="/signin" onClick={() => setNotifications(false)}>Sign in to view activity</Link> :
        state.profile.alerts && recent.length > 0 ? <ul className="notification-list">{recent.slice(0, 4).map(row => <li key={row.id}><Link to={row.path ?? '/transactions/' + row.id} onClick={() => setNotifications(false)}><Bell size={18}/><span><strong>{row.name}</strong><small>{row.message ?? `${dateLabel(row.date)} · ${row.status}`}</small></span>{!row.message && <strong>{money(row.amount)}</strong>}</Link></li>)}</ul> : <p>{state.profile.alerts ? 'No notifications yet.' : 'Split notifications are paused.'}</p>}
      <Link className="button primary" to={state.profile.alerts ? '/notifications' : '/settings'} onClick={() => setNotifications(false)}>{state.profile.alerts ? 'View notifications' : 'Notification settings'} <Next/></Link>
    </Dialog>}
  </>
}
