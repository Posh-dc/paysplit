import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { CircleUserRound } from 'lucide-react'
import { account, mask } from './demo.js'
import { Dialog, useCustomerSession, useDemo } from './shared.jsx'
import { useApiCollection } from './useApiWallets.js'
import { profileFullName, profileSalaryDetails, providerApi, walletApiMode, walletAuth } from './walletApi.js'
import demoAvatar from './assets/profile-demo-desktop.jpg'
import './customer-overlays.css'

const assets = import.meta.glob('./assets/figma-overlays/*.svg', { eager: true, query: '?url', import: 'default' })
const asset = name => assets['./assets/figma-overlays/' + name + '.svg']
const rayAngles = [0, 52.61, 105.22, 157.84, -149.55, -96.94, -44.33]

export function MobileSplash() {
  const navigate = useNavigate()
  useEffect(() => {
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const timer = setTimeout(() => navigate('/signin', { replace: true }), reducedMotion ? 0 : 5000)
    return () => clearTimeout(timer)
  }, [navigate])
  return <main className="mobile-splash" aria-label="Opening PaySplit"><img src={asset('splash-mark')} alt="PaySplit"/></main>
}

export function IllustratedEmpty({ title }) {
  return <div className="illustrated-empty"><img src={asset('empty-activity')} alt=""/><strong>{title}</strong></div>
}

export function WelcomeArtwork() {
  return <div className="welcome-artwork" aria-hidden="true">
    <Rays type="welcome"/>
    <div className="welcome-check"><img src={asset('welcome-stroke3')} alt=""/></div>
  </div>
}

function Rays({ type }) {
  return <div className="overlay-art" aria-hidden="true"><div className={'overlay-rays overlay-rays-' + type}>
    {rayAngles.map((angle, index) => <span key={angle} style={{ rotate: angle + 'deg' }}>
      <img src={asset(type + '-ellipse' + (3250 + index))} alt=""/>
    </span>)}
  </div></div>
}

const completionCopy = {
  wallet: ['Wallet Created Successfully', 'Your wallet has been created successfully!'],
  beneficiary: ['Beneficiary Created Successfully', 'Your beneficiary has been created successfully!'],
  rule: ['Split Rule Created', 'Your split rule has been created successfully!'],
}

export function CreationSuccess({ kind, returnTo, onClose }) {
  const [title, description] = completionCopy[kind]
  return <Dialog title={title} className="creation-success" hideHeading hideClose onClose={onClose}>
    <Rays type="success"/>
    <div className="creation-badge"><img src={asset('success-stroke3')} alt=""/></div>
    <div className="creation-copy"><h2>{title}</h2><p>{description}</p></div>
    <footer>
      <button type="button" onClick={onClose}>Close</button>
      <Link className="button primary" replace to={returnTo}>Go Home</Link>
    </footer>
  </Dialog>
}

export function AccountSetupChecklist({ onClose }) {
  return <Dialog title="Complete Onboarding" className="complete-onboarding-dialog" onClose={onClose}>
    <div className="complete-onboarding-body">
      <header>
        <div><h3>Complete your account setup</h3>
          <p>Verify your account to unlock salary splitting and salary collection.</p></div>
        <div className="onboarding-ring" aria-label="1 of 3 steps complete">
          <img src={asset('setup-ellipse19')} alt=""/>
          <img src={asset('setup-ellipse18')} alt=""/>
          <span>34%</span>
        </div>
      </header>
      <ol>
        <li><div><strong>Signup Account</strong><p>Create your Paysplit account</p></div>
          <span className="onboarding-done"><img src={asset('setup-vuesaxboldtickcircle')} alt=""/>Done</span></li>
        <li><div><strong>Complete KYC</strong><p>Verify using a government-issued ID</p></div>
          <Link className="button primary" to="/verification" aria-label="Start KYC">Start</Link></li>
        <li><div><strong>Setup Checklist</strong><p>Add salary source and set your first rule.</p></div>
          <button type="button" className="primary" disabled>Start<span className="sr-only"> Setup Checklist after KYC</span></button></li>
      </ol>
    </div>
  </Dialog>
}

export function CustomerProfileOverlay({ onClose }) {
  const { state, update } = useDemo()
  const { user } = useCustomerSession()
  const navigate = useNavigate()
  const [confirm, setConfirm] = useState(false)
  const [signingOut, setSigningOut] = useState(false)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState(false)
  const salaryAccount = useApiCollection(walletApiMode, providerApi.salaryAccount)
  const details = profileSalaryDetails(salaryAccount.items, user?.user_metadata)
  const sample = state.salaryAccount ?? account
  const name = walletApiMode ? profileFullName(user?.user_metadata) || 'Your profile' : state.profile.name
  const avatar = walletApiMode ? user?.user_metadata?.avatar_url : demoAvatar
  const accountNumber = walletApiMode ? details?.account_number : mask(sample.lastFour)

  async function signOut() {
    setSigningOut(true)
    setError('')
    try {
      if (walletAuth) {
        const { error } = await walletAuth.auth.signOut({ scope: 'local' })
        if (error) throw error
      }
      update(previous => ({ ...previous, signedIn: false }))
      onClose()
      navigate('/signin', { replace: true })
    } catch (cause) {
      setError(cause.message || 'Could not sign out. Try again.')
    } finally {
      setSigningOut(false)
    }
  }

  return confirm ? <Dialog key="sign-out" title="Sign out of Paysplit?" hideHeading hideClose className="profile-quick-dialog" onClose={onClose}>
    <div className="profile-quick-section"><h2>Sign out of Paysplit?</h2>
      <p>If you sign out you’ll need to sign in again to access your account.</p>
      {error && <p role="alert" className="error">{error}</p>}
    </div>
    <img className="profile-quick-divider" src={asset('profile-dividerwrap')} alt=""/>
    <footer><button onClick={() => setConfirm(false)} disabled={signingOut}>Cancel</button>
      <button className="primary" onClick={signOut} disabled={signingOut}>{signingOut ? 'Signing out…' : 'Sign out'}</button></footer>
  </Dialog> : <Dialog key="profile" title="Account profile" hideHeading
    closeIcon={<img src={asset('profile-xclose')} alt=""/>} className="profile-quick-dialog profile-quick-summary" onClose={onClose}>
    <header className="profile-quick-section">
      {avatar ? <img className="profile-quick-avatar" src={avatar} alt=""/> : <CircleUserRound size={40}/>}
      <div><h2>{name}</h2>{!walletApiMode && <p>Tier {state.profile.verified ? 2 : 1}</p>}</div>
    </header>
    <img className="profile-quick-divider" src={asset('profile-divider')} alt=""/>
    <div className="profile-quick-section">
      {salaryAccount.loading ? <p role="status">Loading salary account…</p> : salaryAccount.error ?
        <p role="alert">{salaryAccount.error.message}</p> : walletApiMode && !details ?
          <Link to="/settings/account" onClick={onClose}>View account details</Link> :
          <dl><div><dt>Account Number</dt><dd className="profile-quick-number">{accountNumber}</dd></div>
            <div><dt>Account Name</dt><dd>{walletApiMode ? details.account_name ?? '—' : sample.name}</dd></div>
            <div><dt>Bank Name</dt><dd>{walletApiMode ? details.bank_name ?? '—' : sample.bank}</dd></div></dl>}
      {accountNumber && <button className="icon-button bare profile-quick-copy" aria-label="Copy account number" onClick={async () => {
        try { await navigator.clipboard.writeText(accountNumber); setCopied(true) } catch { setCopied(false) }
      }}><img src={asset('profile-vuesaxboldcopy')} alt=""/></button>}
      {copied && <small role="status">Copied</small>}
    </div>
    <img className="profile-quick-divider" src={asset('profile-dividerwrap')} alt=""/>
    <footer><button onClick={() => setConfirm(true)}>Log Out</button><Link className="button primary" to="/settings" onClick={onClose}>View Profile</Link></footer>
  </Dialog>
}
