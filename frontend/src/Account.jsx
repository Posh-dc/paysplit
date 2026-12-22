import { notificationPreferenceApi, profileSalaryDetails, providerApi, salaryPreferenceApi, targetKobo, walletApiMode, walletAuth } from './walletApi.js'
import { ApiVerification, VerificationScreen } from './ProviderSetup.jsx'
import { useVerification, verificationLabel } from './VerificationState.jsx'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Bell, Camera, ChevronRight, CircleUserRound, Copy, Eye, EyeOff, Fingerprint, KeyRound, Laptop, LogOut, ShieldCheck, Trash2, Wallet } from 'lucide-react'
import { account, mask, money, salaryInfo, walletBalance } from './demo.js'
import { Dialog, Next, PageTitle, Status, useCustomerSession, useDemo } from './shared.jsx'
import { DestinationIcon } from './Dashboard.jsx'
import { ApiCollectionStatus } from './Destinations.jsx'
import { useApiCollection, useApiWallets } from './useApiWallets.js'
import { usePasswordChange } from './usePasswordChange.js'
import desktopProfileAvatar from './assets/profile-demo-desktop.jpg'
import mobileProfileAvatar from './assets/profile-demo-mobile.png'
import detailsProfileAvatar from './assets/profile-demo-details.png'
import profileCopyIcon from './assets/figma-overlays/profile-vuesaxboldcopy.svg'

export function Verification() {
  return walletApiMode ? <ApiVerification/> : <DemoVerification/>
}

function DemoVerification() {
  const { state, update } = useDemo()
  return <VerificationScreen demo>
    {state.profile.verified ? <><p role="status"><Status>Verified</Status> Demo identity verification is complete.</p>
      <div className="actions"><Link className="button primary" to="/dashboard">Back to Dashboard</Link></div></> :
      <div className="actions"><button className="primary" onClick={() => update(previous => ({ ...previous, profile: { ...previous.profile, verified: true } }))}>Start verification</button></div>}
  </VerificationScreen>
}

export function PaydaySettings({ showEmployer = false, wizard } = {}) {
  const { state, update } = useDemo()
  const { user } = useCustomerSession()
  const employer = walletApiMode ? user?.user_metadata?.employer ?? '' : salaryInfo(state).employer
  const remote = useApiCollection(walletApiMode, salaryPreferenceApi.read)
  const savedDay = walletApiMode ? remote.items?.expected_payday : salaryInfo(state).payday
  const savedSalary = walletApiMode ? remote.items?.expected_salary_kobo : salaryInfo(state).amount * 100
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  async function save(event) {
    event.preventDefault()
    if (saving) return
    const fields = new FormData(event.currentTarget)
    const value = fields.get('salary')
    const dayValue = fields.get('payday')
    const nextEmployer = fields.get('employer')?.trim()
    setMessage('')
    setError('')
    let amount
    try {
      amount = value === '' ? null : targetKobo(value)
    } catch (cause) {
      setError(cause.message)
      return
    }
    const day = dayValue === '' ? null : Number(dayValue)
    setSaving(true)
    try {
      if (walletApiMode) {
        await salaryPreferenceApi.save({ expected_salary_kobo: amount, expected_payday: day })
        remote.retry()
        if (showEmployer && nextEmployer !== employer) {
          const { error } = await walletAuth.auth.updateUser({ data: { employer: nextEmployer } })
          if (error) throw new Error('Salary preferences were saved. ' + error.message)
        }
      } else {
        update(previous => ({
          ...previous,
          salaryInfo: { ...salaryInfo(previous), amount: (amount ?? 0) / 100, payday: day, ...(showEmployer && { employer: nextEmployer }) }
        }))
      }
      if (wizard) wizard.next()
      else setMessage('Salary planning preferences saved. No payment was created and no split was run.')
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSaving(false)
    }
  }

  return <>{walletApiMode && !remote.items ? <><ApiCollectionStatus result={remote} label="salary preferences"/>{wizard?.footer(false, false)}</> :
    <form className="form-grid profile-income-form" onSubmit={save}>
      {showEmployer && <label>Employer<input name="employer" defaultValue={employer} disabled={saving}/></label>}
      <div className="form-grid two">
      <label>Monthly Salary Amount (₦)<input key={'salary-' + (savedSalary ?? 'unset')} name="salary" type="number" min=".01" max="1000000000" step=".01" defaultValue={savedSalary === null || savedSalary === undefined ? '' : savedSalary / 100} disabled={saving}/></label>
      <label>Expected Payday Day of Month<select key={savedDay ?? 'unset'} name="payday" required={!walletApiMode} defaultValue={savedDay ?? ''} disabled={saving}>
        <option value="">Select payday</option>{Array.from({ length: 31 }, (_, index) => index + 1).map(day => <option key={day} value={day}>{day}</option>)}
      </select></label></div>
      {wizard ? wizard.footer(saving) : <>
        <p className="muted profile-field-note">Salary and payday are planning estimates. A split requires a confirmed salary credit.</p>
        <div className="actions"><button className="button" disabled={saving}>{saving ? 'Saving…' : 'Save salary preferences'}</button></div>
      </>}
    </form>}
    {message && <p role="status">{message}</p>}{error && <p className="error" role="alert">{error}</p>}
  </>
}

function ProfileDetailsForm({ mobile = false }) {
  const { state, update } = useDemo()
  const { user } = useCustomerSession()
  const metadata = user?.user_metadata
  const name = walletApiMode ? metadata?.full_name ?? '' : state.profile.name
  const [firstName, ...lastNames] = name.split(' ')
  const [saved, setSaved] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [editing, setEditing] = useState(false)

  async function save(event) {
    event.preventDefault()
    setSaved('')
    setError('')
    const fields = new FormData(event.currentTarget)
    const fullName = mobile ? fields.get('name').trim() : [fields.get('first').trim(), fields.get('last').trim()].filter(Boolean).join(' ')
    if (!fullName) return setError('Enter your name.')
    const [first, ...last] = fullName.split(/\s+/)
    const contactPhone = fields.get('phone').trim()
    if (!walletApiMode) {
      update(previous => ({ ...previous, profile: { ...previous.profile, name: fullName, phone: contactPhone } }))
      setSaved('Demo profile updated.')
      setEditing(false)
      return
    }
    setSaving(true)
    try {
      const { error: updateError } = await walletAuth.auth.updateUser({
        data: { full_name: fullName, first_name: first, last_name: last.join(' '), contact_phone: contactPhone },
      })
      if (updateError) throw updateError
      setSaved('Profile updated.')
      setEditing(false)
    } catch (cause) {
      setError(cause.message || 'Could not update your profile. Try again.')
    } finally {
      setSaving(false)
    }
  }

  return <form className="profile-personal-form" onSubmit={save} onChange={() => { setEditing(true); setSaved('') }}>
    <div className={mobile ? 'form-grid' : 'form-grid two'}>
      {mobile ? <label>Full Name<input name="name" required maxLength={71} defaultValue={name}/></label> :
        <><label>First name<input name="first" required maxLength={35} defaultValue={metadata?.first_name ?? firstName}/></label>
          <label>Last name<input name="last" maxLength={35} defaultValue={metadata?.last_name ?? lastNames.join(' ')}/></label></>}
      <label>Email address<input type="email" value={walletApiMode ? user?.email ?? '' : 'paul@example.test'} readOnly/></label>
      <label>Phone Number<input name="phone" autoComplete="tel" type="tel" maxLength={30}
        defaultValue={walletApiMode ? metadata?.contact_phone ?? user?.phone ?? '' : state.profile.phone ?? ''}/></label>
    </div>
    {editing && <button className="button" disabled={saving}>{saving ? 'Saving…' : 'Save Profile'}</button>}
    {error && <p role="alert" className="error">{error}</p>}{saved && <p role="status">{saved}</p>}
  </form>
}

function ProfilePhoto({ variant, label, onChange }) {
  const { user } = useCustomerSession()
  const key = 'paysplit-profile-photo-' + (walletApiMode ? user?.id : 'demo')
  const [photo, setPhoto] = useState(() => {
    try { return localStorage.getItem(key) } catch { return null }
  })
  const [error, setError] = useState('')
  const demoPhoto = { desktop: desktopProfileAvatar, mobile: mobileProfileAvatar, details: detailsProfileAvatar }[variant]
  const source = photo || (walletApiMode ? user?.user_metadata?.avatar_url : demoPhoto)
  async function choose(event) {
    const file = event.target.files?.[0]
    if (!file) return
    setError('')
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) return setError('Choose a PNG, JPEG, or WebP image.')
    const reader = new FileReader()
    reader.onerror = () => setError('Could not read this image.')
    reader.onload = () => {
      try {
        localStorage.setItem(key, reader.result)
        setPhoto(reader.result)
        onChange?.()
      } catch {
        setError('This browser could not save the image. Try a smaller file.')
      }
    }
    reader.readAsDataURL(file)
  }
  return <div className={'profile-photo profile-photo-' + variant}>
    {source ? <img src={source} alt=""/> : <CircleUserRound aria-hidden="true"/>}
    {label && <label className={variant === 'details' ? 'profile-photo-camera' : 'button profile-photo-upload'}>
      {variant === 'details' ? <><Camera size={18}/><span className="sr-only">{label}</span></> : label}
      <input type="file" className="sr-only" accept="image/png,image/jpeg,image/webp" onChange={choose}/>
    </label>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>
}

function ProfileNotifications({ mobile = false }) {
  const { state, update } = useDemo()
  const [channel, setChannel] = useState('push')
  const remote = useApiCollection(walletApiMode, notificationPreferenceApi.read)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const splitAlerts = walletApiMode ? remote.items?.split_alerts_enabled ?? false : state.profile.alerts ?? false
  async function changeSplitAlerts(enabled) {
    if (!walletApiMode) {
      update(previous => ({ ...previous, profile: { ...previous.profile, alerts: enabled } }))
      return
    }
    setSaving(true)
    setError('')
    try {
      await notificationPreferenceApi.save(enabled)
      remote.retry()
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSaving(false)
    }
  }
  const tabs = [['push', walletApiMode ? 'In-app notifications' : 'Push Notifications'], ['sms', 'SMS Alerts'], ['email', 'Email Notifications']]
  const options = channel === 'push' ? [['alerts', 'In-app split notifications']] :
    channel === 'sms' ? [['smsAlerts', 'Salary and split SMS alerts']] : [['emailAlerts', 'Salary and split email notifications']]
  if (mobile) return <div className="profile-notification-list">
    {[['alerts', walletApiMode ? 'In-app split notifications' : 'Push Notification'], ['smsAlerts', 'SMS Notification'], ['emailAlerts', 'Email Notification']].map(([key, label]) =>
      <label key={key} className="toggle between">{label}<input type="checkbox" role="switch"
        disabled={walletApiMode && (key !== 'alerts' || !remote.items || saving)}
        checked={walletApiMode && key === 'alerts' ? splitAlerts : state.profile[key] ?? false} onChange={event => {
          const enabled = event.target.checked
          if (key === 'alerts') changeSplitAlerts(enabled)
          else update(previous => ({ ...previous, profile: { ...previous.profile, [key]: enabled } }))
        }}/></label>)}
    {walletApiMode && <p className="muted">Optional SMS and email preferences are unavailable. Service emails are sent when delivery is configured.</p>}
    {error && <p className="error" role="alert">{error}</p>}
  </div>
  return <>
    <div className="segments" aria-label="Notification channels">{tabs.map(([key, label]) =>
      <button key={key} type="button" aria-pressed={channel === key} onClick={() => setChannel(key)}>{label}</button>)}</div>
    {walletApiMode && channel !== 'push' ? <p className="muted">Optional delivery preferences are unavailable. Service emails are sent when delivery is configured.</p> :
      options.map(([key, label]) => <label key={key} className="toggle between">{label}<input type="checkbox" role="switch"
        disabled={walletApiMode && (!remote.items || saving)}
        checked={walletApiMode ? splitAlerts : state.profile[key] ?? false} onChange={event => {
          const checked = event.target.checked
          if (walletApiMode) changeSplitAlerts(checked)
          else update(previous => ({ ...previous, profile: { ...previous.profile, [key]: checked } }))
        }}/></label>)}
    {error && <p className="error" role="alert">{error}</p>}
  </>
}

export function Settings() {
  const verification = useVerification()
  const { state, update } = useDemo()
  const { user } = useCustomerSession()
  const remoteWallets = useApiWallets(walletApiMode)
  const salaryAccount = useApiCollection(walletApiMode, providerApi.salaryAccount)
  const navigate = useNavigate()
  const displayName = walletApiMode ? user?.user_metadata?.full_name || 'Your profile' : state.profile.name
  const [signOutError, setSignOutError] = useState('')
  const [showDelete, setShowDelete] = useState(false)
  const [copied, setCopied] = useState(false)
  const [copiedSalaryNumber, setCopiedSalaryNumber] = useState(false)
  const [photoRevision, setPhotoRevision] = useState(0)
  async function signOut() {
    setSignOutError('')
    if (walletAuth) {
      try {
        const { error } = await walletAuth.auth.signOut({ scope: 'local' })
        if (error) {
          setSignOutError(error.message)
          return
        }
      } catch {
        setSignOutError('Could not sign out of Supabase. Try again.')
        return
      }
    }
    update(previous => ({ ...previous, signedIn: false }))
    navigate('/signin', { replace: true })
  }

  const demoAccount = state.salaryAccount ?? account
  const wallets = walletApiMode ? remoteWallets.items ?? [] : state.destinations.filter(item => item.type === 'wallet')
  const profileId = walletApiMode ? user?.id : 'USER0842196'
  const salaryDetails = profileSalaryDetails(salaryAccount.items, user?.user_metadata)
  const memberSince = user?.created_at && new Intl.DateTimeFormat('en', { month: 'long', year: 'numeric' }).format(new Date(user.created_at))
  const copyAccountId = async () => {
    try { await navigator.clipboard.writeText(profileId); setCopied(true) } catch { setCopied(false) }
  }
  const menuLink = ([to, label, Icon]) => <Link to={to} key={to}><Icon size={20} aria-hidden="true"/><span>{label}</span><ChevronRight size={17} aria-hidden="true"/></Link>
  return <div className="page profile-page"><div className="profile-desktop-header"><PageTitle title="Profile & Settings"/><p className="crumb"><Link to="/dashboard">Dashboard</Link> / Profile &amp; Settings</p></div>
    <section className="profile-mobile" aria-label="Profile settings">
      <header><Link className="icon-button" to="/dashboard" aria-label="Back to Dashboard"><ArrowLeft size={18}/></Link><h1>Profile</h1></header>
      <div className="profile-mobile-card"><Link className="profile-mobile-person" to="/settings/personal"><ProfilePhoto key={photoRevision} variant="mobile"/><span><strong>{displayName}</strong><small>{user?.email || 'Demo customer'}</small></span><ChevronRight size={17}/></Link>
        <div className="actions profile-id"><span>Account ID</span><code>{walletApiMode ? profileId?.slice(0, 8).toUpperCase() : profileId}</code><button type="button" className="icon-button bare" aria-label="Copy account ID" disabled={!profileId} onClick={copyAccountId}><Copy size={16}/></button>{copied && <small role="status">Copied</small>}</div>
      </div>
      <h2>Main</h2><nav aria-label="Main profile settings" className="profile-mobile-card profile-mobile-menu">{[
        ['/settings/account', 'Account Details', Wallet], ['/settings/notifications', 'Notification Preference', Bell]
      ].map(menuLink)}</nav>
      <h2>Security</h2><nav aria-label="Security settings" className="profile-mobile-card profile-mobile-menu">{[
        ['/settings/password', 'Change Password', KeyRound], ['/settings/two-factor', '2 Factor Authentication', ShieldCheck], ['/settings/devices', 'Device Management', Laptop]
      ].map(menuLink)}<label><Fingerprint size={20} aria-hidden="true"/><span>Biometrics</span><input type="checkbox" role="switch" aria-label="Biometrics"
        disabled={walletApiMode} checked={!walletApiMode && (state.profile.biometrics ?? true)} onChange={event => {
          const biometrics = event.target.checked
          update(previous => ({ ...previous, profile: { ...previous.profile, biometrics } }))
        }}/></label></nav>
      <h2>Actions</h2><div className="profile-mobile-card profile-mobile-menu profile-mobile-actions"><button onClick={signOut}><LogOut size={20}/> Logout</button><button onClick={() => setShowDelete(true)}><Trash2 size={20}/> Delete Account</button></div>
      {signOutError && <p className="error" role="alert">{signOutError}</p>}
    </section>
    <div className="panel settings-grid">
      <aside>
        <section className="profile-summary">
          <div className="actions"><ProfilePhoto variant="desktop" label="Change profile photo" onChange={() => setPhotoRevision(value => value + 1)}/>
            <div><h2>{displayName}</h2><Link className="muted" to="/verification">{walletApiMode ? verificationLabel(verification) : 'Tier 2'}</Link></div></div>
          <dl>
            <div className="between"><dt>Account ID</dt><dd className="actions">{walletApiMode ? profileId?.slice(0, 8).toUpperCase() : profileId}
              <button type="button" className="icon-button bare" aria-label="Copy account ID" disabled={!profileId} onClick={copyAccountId}><Copy size={16}/></button></dd></div>
            <div className="between"><dt>Member since</dt><dd>{walletApiMode ? memberSince ?? '—' : 'January 2024'}</dd></div>
          </dl>
          {copied && <small role="status">Account ID copied</small>}
        </section>
        <div className="profile-side-panel">
          <h2>Account Details</h2>
          <section className="profile-card profile-account-card">
            {walletApiMode && !salaryAccount.items ? <ApiCollectionStatus result={salaryAccount} label="salary account"/> :
              walletApiMode && !salaryDetails ? <Link to="/setup">Set up salary account <Next/></Link> : <dl>
                <div><dt className="between">Account Number{walletApiMode && <button type="button" className="icon-button bare" aria-label="Copy account number"
                  onClick={async () => { try { await navigator.clipboard.writeText(salaryDetails.account_number); setCopiedSalaryNumber(true) } catch { setCopiedSalaryNumber(false) } }}><img src={profileCopyIcon} width="24" height="24" alt=""/></button>}</dt>
                  <dd className="profile-account-number">{walletApiMode ? salaryDetails.account_number : mask(demoAccount.lastFour)}</dd>
                  {copiedSalaryNumber && <small role="status">Copied</small>}</div>
                <div><dt>Account Name</dt><dd>{walletApiMode ? salaryDetails.account_name ?? '—' : demoAccount.name}</dd></div>
                <div><dt>Bank Name</dt><dd>{walletApiMode ? salaryDetails.bank_name ?? '—' : demoAccount.bank}</dd></div>
              </dl>}
          </section>
          <h2>Wallets</h2>
          {walletApiMode && !remoteWallets.items ? <ApiCollectionStatus result={remoteWallets} label="wallets"/> :
            wallets.length ? wallets.slice(0, 3).map(item => <Link className={'wallet-row ' + item.category.toLowerCase()} to={'/destinations/' + item.id} key={item.id}>
              <DestinationIcon category={item.category}/><span>{item.name}<small>{item.category}</small></span><strong>{money(walletApiMode ? item.balance : walletBalance(state, item.id))}</strong><Next/>
            </Link>) : <div className="profile-card"><Link to="/destinations">View Destinations <Next/></Link></div>}
          <h2>Here to help</h2>
          <section className="profile-card"><p className="muted">Questions about your account? Contact PaySplit support through your organization.</p></section>
        </div>
      </aside>
      <div className="profile-main-panel">
        <h2>Personal details</h2><section className="profile-card"><ProfileDetailsForm/></section>
        <h2>Salary Income Source</h2><section className="profile-card"><PaydaySettings showEmployer/></section>
        <h2>Notifications</h2><section className="profile-card"><ProfileNotifications/></section>
        <h2>Security</h2><section className="profile-card between profile-security">
          <div><strong>Password</strong><p className="muted">Manage your sign-in password</p></div><Link className="button" to="/settings/password">Change password</Link>
        </section>
        <div className="actions profile-security-actions"><Link to="/settings/devices">Device Management</Link><button onClick={signOut}>Sign Out</button></div>
        {signOutError && <p role="alert" className="error">{signOutError}</p>}
      </div>
    </div>
    {showDelete && <Dialog title="Delete Account" onClose={() => setShowDelete(false)}><p>Account deletion is currently unavailable from PaySplit.</p><button onClick={() => setShowDelete(false)}>Cancel</button></Dialog>}
  </div>
}

const settingsTitles = { account: 'Account Details', personal: 'Profile Details', notifications: 'Notification Preference', password: 'Change Password', devices: 'Device Management', 'two-factor': '2 Factor Authentication' }
export function AccountSettings() {
  const { section } = useParams()
  const navigate = useNavigate()
  const salaryAccount = useApiCollection(walletApiMode && section === 'account', providerApi.salaryAccount)
  const [copied, setCopied] = useState(false)
  const [passwordShown, setPasswordShown] = useState({})
  const passwordChange = usePasswordChange()
  const [showSalaryPreferences] = useState(() => window.matchMedia('(min-width: 601px)').matches)
  const { state, update } = useDemo()
  const { user } = useCustomerSession()
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const demoAccount = state.salaryAccount ?? account
  const devices = state.demoDevices ?? [{ id: 'current', name: 'This browser', current: true }, { id: 'sample', name: 'Demo Android device', current: false }]
  const [remove, setRemove] = useState(null)
  const title = settingsTitles[section]
  const details = walletApiMode ? profileSalaryDetails(salaryAccount.items, user?.user_metadata) : demoAccount
  const accountNumber = walletApiMode ? details?.account_number : mask(demoAccount.lastFour)
  async function signOutAll() {
    setError('')
    if (walletApiMode) {
      const { error: signOutError } = await walletAuth.auth.signOut({ scope: 'global' })
      if (signOutError) return setError(signOutError.message)
    }
    update(previous => ({ ...previous, signedIn: false, demoDevices: [] }))
    navigate('/signin', { replace: true })
  }
  const passwordField = (name, label, autoComplete, minLength) => <label>{label}<span className="profile-password-field">
    <input name={name} required type={passwordShown[name] ? 'text' : 'password'} autoComplete={autoComplete} minLength={minLength}/>
    <button type="button" className="icon-button bare" aria-label={(passwordShown[name] ? 'Hide ' : 'Show ') + label.toLowerCase()}
      onClick={() => setPasswordShown(previous => ({ ...previous, [name]: !previous[name] }))}>{passwordShown[name] ? <EyeOff size={20}/> : <Eye size={20}/>}</button>
  </span></label>
  if (!title) return <div className="page"><PageTitle title="Setting unavailable"/><Link to="/settings">Back to Profile</Link></div>
  return <div className="page account-subpage"><header className="profile-subpage-header"><Link className="icon-button" to="/settings" aria-label="Back to Profile"><ArrowLeft size={18}/></Link><h1>{title}</h1></header>
    <section className="panel form-panel">
      {section === 'account' && <>
        {walletApiMode && !salaryAccount.items ? <ApiCollectionStatus result={salaryAccount} label="salary account"/> :
          !details ? <Link className="button" to="/setup">Set up salary account</Link> :
          <div className="profile-mobile-account">
            <div><div className="actions">Account Number{walletApiMode && accountNumber && <button type="button" className="icon-button bare" aria-label="Copy account number"
              onClick={async () => { try { await navigator.clipboard.writeText(accountNumber); setCopied(true) } catch { setCopied(false) } }}><Copy size={16}/></button>}</div>
              <strong>{accountNumber}</strong>{copied && <small role="status">Copied</small>}</div>
            <dl><dt>Account Name</dt><dd>{walletApiMode ? details.account_name ?? '—' : details.name}</dd><dt>Bank Name</dt><dd>{walletApiMode ? details.bank_name ?? '—' : details.bank}</dd></dl>
          </div>}
        <details className="profile-preferences-disclosure" open={showSalaryPreferences}><summary>Salary Preferences</summary><PaydaySettings/></details>
      </>}
      {section === 'personal' && <><ProfilePhoto variant="details" label="Change profile photo"/><ProfileDetailsForm mobile/><PaydaySettings showEmployer/><Link className="button" to="/verification">Profile Verification</Link></>}
      {section === 'two-factor' && <p>Two-factor authentication setup is currently unavailable in PaySplit.</p>}
      {section === 'notifications' && <ProfileNotifications mobile/>}
      {section === 'password' && <form onSubmit={async event => {
        event.preventDefault()
        if (saving) return
        const form = event.currentTarget
        const values = new FormData(form)
        setMessage('')
        setError('')
        setSaving(true)
        try {
          if (walletApiMode) {
            const saved = await passwordChange.changePassword({
              password: values.get('new'), current_password: values.get('current'), nonce: values.get('nonce') || undefined
            })
            if (!saved) return
          }
          form.reset()
          setMessage(walletApiMode ? 'Password updated.' : 'Demo password change complete.')
        } catch (error) {
          setError(error.message || 'Could not update your password. Try again.')
        } finally {
          setSaving(false)
        }
      }} className="profile-password-form">
        {passwordField('current', 'Current Password', 'current-password')}
        {passwordField('new', 'New Password', 'new-password', 8)}
        {passwordChange.needsCode && <label>Verification code<input name="nonce" required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code"/><small>Enter the code sent to your verified email or phone.</small></label>}
        {error && <p className="error" role="alert">{error}</p>}{message && <p role="status">{message}</p>}
        <button className="primary" disabled={saving}>{saving ? 'Updating…' : 'Change Password'}</button>
      </form>}
      {section === 'devices' && <div className="profile-device-list">
        {(walletApiMode ? [{ id: 'current', name: 'This browser', current: true }] : devices).map((device, index) =>
          <article className="profile-device" key={device.id}>
            <div className="between"><span className="profile-device-number">{index + 1}</span>
              {device.current ? <Status>Active Device</Status> : <button type="button" className="icon-button bare" aria-label={'Sign out ' + device.name} onClick={() => setRemove(device)}><Trash2 size={20}/></button>}</div>
            <strong>{device.name}</strong>
          </article>)}
        <button type="button" className="profile-signout-all" onClick={() => setRemove({ all: true })}><LogOut size={18}/> Log Out All Devices</button>
        {error && <p role="alert" className="error">{error}</p>}
      </div>}

    </section>
    {remove && <Dialog title={remove.all ? 'Log Out All Devices' : 'Sign out device?'} onClose={() => setRemove(null)}>
      <p>{remove.all ? 'End every PaySplit session for this account.' : remove.name}</p>
      <div className="actions form-actions"><button onClick={() => setRemove(null)}>Cancel</button><button className="primary"
        onClick={async () => {
          if (remove.all) await signOutAll()
          else update(previous => ({ ...previous, demoDevices: devices.filter(device => device.id !== remove.id) }))
          setRemove(null)
        }}>Sign out</button></div>
    </Dialog>}
  </div>
}
