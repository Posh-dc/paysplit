import { useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ArrowLeft, Eye, MoreVertical, Plus, RotateCcw, Search, Trash2 } from 'lucide-react'
import { categories, dateLabel, fictionalAccounts, mask, money, walletBalance } from './demo.js'
import { DestinationIcon } from './Dashboard.jsx'
import { Dialog, Empty, Next, PageTitle, Status, useDemo } from './shared.jsx'
import { Ledger } from './Transactions.jsx'
import { WalletTargetFields, walletColors } from './AllocationFields.jsx'
import { beneficiaryApi, listDestinations, listTransactionHistory, providerApi, splitRuleApi, targetKobo, walletApi, walletApiMode } from './walletApi.js'
import { useApiCollection } from './useApiWallets.js'
import { CreationSuccess, IllustratedEmpty } from './CustomerOverlays.jsx'
import activityBack from './assets/figma-overlays/activity-back.svg'
import activitySearch from './assets/figma-overlays/activity-search.svg'
import activityCredit from './assets/figma-overlays/activity-credit.svg'
import activityDebit from './assets/figma-overlays/activity-debit.svg'
import activitySend from './assets/figma-overlays/activity-send.svg'
import destinationHeader from './assets/figma-overlays/picker-header.jpg'

const walletCategories = ['Savings', 'Emergency', 'Rent', 'Bills', 'Education', 'Travel', 'Investment', 'Other', 'Vacation', 'Personal']
const beneficiaryCategories = ['Family', 'Personal', 'Rent', 'Utilities', 'Education', 'Bills', 'Other', 'Vacation', 'Emergency', 'Investment', 'Savings']

export function WalletCards({ items, state, admin = false }) {
  const [visibleIndex, setVisibleIndex] = useState(0)
  function updateIndex(event) {
    const track = event.currentTarget
    const start = track.firstElementChild?.offsetLeft ?? 0
    const cards = Array.from(track.children)
    const centered = cards.reduce((closest, card, index) =>
      Math.abs(card.offsetLeft - start - track.scrollLeft) < Math.abs(cards[closest].offsetLeft - start - track.scrollLeft)
        ? index : closest, 0)
    setVisibleIndex(centered)
  }
  return <><div className="wallet-cards" onScroll={admin ? undefined : updateIndex}>{items.map(item => {
    const balance = item.balance ?? walletBalance(state, item.id)
    const progress = item.target ? Math.round(balance / item.target * 100) : 0
    const card = <><div className="wallet-card-heading"><DestinationIcon category={item.category} color={walletColors[item.color]}/><span><strong>{item.name}</strong><small>{item.category}</small></span><strong>{money(balance)}</strong></div>
      {item.target ? <><div className="between wallet-card-target"><span>Target: {money(item.target)}</span><strong>{progress}%</strong></div><progress max={item.target} value={Math.min(balance, item.target)} aria-label={item.name + ' target progress'}/></> : <small className="muted">Flexible wallet</small>}
      {(!admin || item.createdAt) && <div className="between wallet-card-footer">{item.createdAt && <small>Created: {dateLabel(item.createdAt)}</small>}{!admin && <span>View wallet <Next/></span>}</div>}</>
    return admin ? <article key={item.id} className={'wallet-card ' + item.category.toLowerCase()}>{card}</article> : <Link key={item.id} className={'wallet-card ' + item.category.toLowerCase()} to={'/destinations/' + item.id}>{card}</Link>
  })}</div>{!admin && items.length > 1 && <div className="wallet-carousel-indicator" aria-hidden="true">{items.map((item, index) => <span key={item.id} className={index === Math.min(visibleIndex, items.length - 1) ? 'current' : undefined}/>)}</div>}</>
}
export function BeneficiaryTable({ items, admin = false, onView }) {
  const entries = items.map(item => ({ ...item, account: item.lastFour ? { bank: item.bankName, lastFour: item.lastFour } : fictionalAccounts.find(entry => entry.id === item.accountId) }))
  return entries.length ? <><div className="table-wrap beneficiary-table" tabIndex={0} role="region" aria-label="Beneficiaries"><table><thead><tr><th>Recipient / Entity</th><th>Bank Name</th><th>Account Number</th><th>Category</th><th>Status</th><th>{admin ? 'Action' : 'Details'}</th></tr></thead>
    <tbody>{entries.map(item => <tr key={item.id}><td>{item.name}</td><td>{item.account?.bank}</td><td>{item.account && mask(item.account.lastFour)}</td><td>{item.category}</td><td><Status>{item.lastFour ? 'Unverified' : item.paused ? 'Paused' : 'Active'}</Status></td><td>{admin ? <div className="actions"><button className="icon-button bare" aria-label={'View ' + item.name} onClick={() => onView(item)}><Eye size={16}/></button><button className="icon-button bare" aria-label="Delete unavailable for demo beneficiary" title="Delete unavailable for demo beneficiary" disabled><Trash2 size={16}/></button></div> : <Link className="icon-button bare" to={'/destinations/' + item.id} aria-label={'View ' + item.name}><Next/></Link>}</td></tr>)}</tbody></table></div>
    {!admin && <ul className="beneficiary-cards rule-cards">{entries.map(item => <li key={item.id}><Link to={'/destinations/' + item.id}><span><strong>{item.name}</strong><small>{item.account?.bank} · {item.account && mask(item.account.lastFour)}</small></span><span><Status>{item.lastFour ? 'Unverified' : item.paused ? 'Paused' : 'Active'}</Status></span><Next/></Link></li>)}</ul>}
    </> : <Empty title="No matching beneficiaries">{admin ? 'This user has no saved beneficiaries.' : 'Add a beneficiary or try another search.'}</Empty>
}
export function ApiCollectionStatus({ result, label = 'wallets' }) {
  if (result.loading) return <p className="panel-heading" role="status">Loading {label}…</p>
  if (result.signIn) return <div className="empty">
    <p role={result.error ? 'alert' : undefined}>{result.error?.message ?? 'Sign in to view ' + label + '.'}</p>
    <Link className="button primary" to="/signin">Sign in</Link>
  </div>
  if (result.error) return <div className="empty">
    <p role="alert">{result.error.message}</p>
    {result.retry && <button onClick={result.retry}>Try again</button>}
  </div>
  return null
}

export function Destinations({ showBeneficiaries = false }) {
  const [params, setParams] = useSearchParams()
  const { state } = useDemo()
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All')
  const beneficiary = showBeneficiaries || params.get('tab') === 'beneficiaries'
  const remote = useApiCollection(walletApiMode, beneficiary ? beneficiaryApi.list : walletApi.list)
  const history = useApiCollection(walletApiMode && !beneficiary, listTransactionHistory)
  const items = walletApiMode ? (remote.items ?? []) : state.destinations.filter(item => item.type === (beneficiary ? 'beneficiary' : 'wallet'))
  const emptyBeneficiaries = beneficiary && (!walletApiMode || remote.items) && !items.length
  const create = <Link className="button primary" to={beneficiary ? '/destinations/beneficiaries/new' : '/destinations/wallets/new'}><Plus size={16}/>{beneficiary ? 'Add Beneficiary' : 'Create Wallet'}</Link>
  return <div className={'page destinations-page' + (emptyBeneficiaries ? ' empty-beneficiaries-page' : '')}><PageTitle title="Destination"/><p className="crumb"><Link to="/dashboard">Dashboard</Link> / Destinations</p>
    {emptyBeneficiaries && <div className="mobile-empty-beneficiaries">
      <header><Link className="icon-button" to="/destinations" aria-label="Back to wallets"><ArrowLeft size={18}/></Link><h1>Beneficiaries</h1><Link to="/destinations/beneficiaries/new">Add</Link></header>
      <IllustratedEmpty title="No Saved Beneficiary Yet"/>
    </div>}
    <section className="panel destination-panel"><div className="between panel-heading destination-toolbar"><div className="segments" aria-label="Destination type">{[['Wallet', false], ['Beneficiary', true]].map(([label, value]) => <button key={label} aria-pressed={beneficiary === value} onClick={() => setParams(value ? { tab: 'beneficiaries' } : {})}>{label}</button>)}</div><div className="destination-create-desktop">{create}</div></div>
    {(remote.loading || remote.signIn || remote.error) ? <ApiCollectionStatus result={remote} label={beneficiary ? 'beneficiaries' : 'wallets'}/> : beneficiary ? <><div className="between panel-heading"><h2>All Beneficiaries</h2><div className="actions"><label className="search"><Search size={16}/><span className="sr-only">Search beneficiaries</span><input type="search" placeholder="Search" value={query} onChange={event => setQuery(event.target.value)}/></label>{!walletApiMode && <div className="segments" aria-label="Beneficiary status">{['All', 'Active', 'Paused'].map(value => <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{value}</button>)}</div>}</div></div><BeneficiaryTable items={items.filter(item => item.name.toLowerCase().includes(query.trim().toLowerCase()) && (filter === 'All' || walletApiMode || !!item.paused === (filter === 'Paused')))}/></> :
      items.length ? <WalletCards items={items} state={state}/> : <Empty title="No wallets yet">Create a wallet to start saving.</Empty>}
      <div className="destination-create-mobile">{create}</div>
    </section>
    {!beneficiary && items.length > 0 && <WalletActivityPreview items={items} rows={walletApiMode ? history.items : state.ledger} path="/destinations/activity" result={history}/>}
    {!beneficiary && !walletApiMode && <Ledger title="All Wallet Activity" rows={state.ledger.filter(row => items.some(item => item.id === row.destinationId))}/>}
  </div>
}
export function DestinationForm({ type, edit = false, wizard }) {
  const { state, update } = useDemo()
  const { id } = useParams()
  const remote = useApiCollection(walletApiMode && edit, listDestinations)
  const current = edit ? (walletApiMode ? remote.items : state.destinations)?.find(item => item.id === id) : null
  const wallet = edit ? current?.type === 'wallet' : type === 'wallet'
  const navigate = useNavigate()
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)
  const [created, setCreated] = useState(false)
  const title = edit ? 'Edit ' + (wallet ? 'Wallet' : 'Beneficiary') : wallet ? 'Create New Wallet' : 'Create New Recipient / Beneficiary'
  const salaryAccount = useApiCollection(walletApiMode && !wallet, providerApi.salaryAccount)
  const hepaid = salaryAccount.items?.provider === 'hepaid'
  const [recipientNumber, setRecipientNumber] = useState('')
  const back = wallet ? '/destinations' : '/destinations?tab=beneficiaries'
  function finish(item, createRule) {
    if (wizard) return wizard.saved(item)
    const { id } = item
    if (createRule) navigate('/rules/new?destination=' + encodeURIComponent(id), { replace: true })
    else if (!edit && window.matchMedia('(max-width: 600px)').matches) setCreated(true)
    else navigate('/destinations/' + id)
  }
  async function save(event) {
    event.preventDefault()
    if (saving || wizard?.completed) return
    const createRule = !edit && event.nativeEvent.submitter?.value === 'rule'
    const data = new FormData(event.currentTarget)
    if (wizard?.skipEmpty) {
      const hasRecipientDetails = ['name', 'bankName', 'accountNumber', 'account', 'narration']
        .some(key => data.get(key)?.trim())
      if (!hasRecipientDetails) return wizard.skipEmpty()
      if (!event.currentTarget.reportValidity()) return
    }
    const name = data.get('name')?.trim()
    if (!name) return setError({ message: 'Enter a destination name.' })
    if (walletApiMode) {
      setSaving(true)
      setError(null)
      try {
        let item
        if (wallet) {
          const description = data.get('description')?.trim()
          const draft = { name, category: data.get('category'), target: data.get('target'), color: data.get('color') }
          if (description || current?.description) draft.description = description || null
          item = edit ? await walletApi.update(id, draft) : await walletApi.create(draft)
        } else {
          item = await beneficiaryApi.save({
            id: current?.id, name, category: data.get('category'), narration: data.get('narration'),
            bankName: data.get('bankName'), accountNumber: data.get('accountNumber'), bankCode: data.get('bankCode')
          })
        }
        finish(item, createRule)
      } catch (cause) {
        setError(cause)
      } finally {
        setSaving(false)
      }
      return
    }
    if (state.destinations.some(item => item.id !== current?.id && item.type === (wallet ? 'wallet' : 'beneficiary') && item.name.toLowerCase() === name.toLowerCase())) return setError({ message: 'A destination with that name already exists.' })
    const item = { ...current, id: current?.id ?? crypto.randomUUID(), name, type: wallet ? 'wallet' : 'beneficiary', category: data.get('category'), ...(wallet ? { target: Number(data.get('target')) || 0, color: data.get('color') } : { accountId: data.get('account'), narration: data.get('narration').trim() }) }
    update(previous => ({ ...previous, destinations: edit ? previous.destinations.map(entry => entry.id === id ? item : entry) : [...previous.destinations, item] }))
    finish(item, createRule)
  }
  if (edit && walletApiMode && (remote.loading || remote.error || remote.signIn)) return <div className="page"><ApiCollectionStatus result={remote} label="destination"/></div>
  if (edit && !current) return <div className="page"><Empty title="Destination unavailable">This destination could not be found.</Empty><Link to={back}>Back to destinations</Link></div>
  if (created) return <><Destinations showBeneficiaries={!wallet}/><CreationSuccess kind={type} returnTo={back} onClose={() => navigate(back, { replace: true })}/></>
  const form = <form onSubmit={save}>
      {!wizard && <p className="muted">{wallet ? 'Organise your salary around a savings goal.' : walletApiMode ? 'Use fictional account details. Beneficiaries remain unverified.' : 'Choose a fictional account for this demo beneficiary.'}</p>}
      <fieldset className="form-grid two destination-fields" disabled={wizard?.completed}>
      {(wallet || !wizard || !walletApiMode) && <label>{wallet ? 'Wallet Name' : 'Recipient Name'}<input name="name" required maxLength={45} defaultValue={current?.name} placeholder={wallet ? 'e.g. Holiday Fund' : 'e.g. Family Support'}/></label>}
      <label>Select Category<select name="category" defaultValue={current?.category ?? (wallet ? 'Savings' : 'Bills')}>{(walletApiMode ? wallet ? walletCategories : beneficiaryCategories : categories).map(category => <option key={category}>{category}</option>)}</select></label>
      {wallet ? <><WalletTargetFields initialTarget={current?.target} initialColor={current?.color}/>
        {walletApiMode && <label className="full-form-row">Description (optional)<input name="description" maxLength={240} defaultValue={current?.description ?? ''}/></label>}</> :
        <>{walletApiMode ? <>
        <label>Bank Name<input name="bankName" required maxLength={60} defaultValue={current?.bankName}/></label>
        <label>{edit ? 'Replacement Account Number (optional)' : wizard ? 'Account Number (10 Digits)' : 'Fictional Account Number'}<input name="accountNumber" required={!edit} inputMode="numeric" pattern="[0-9]{10}" maxLength={10} autoComplete="off" onChange={wizard ? event => setRecipientNumber(event.target.value) : undefined} placeholder={edit ? mask(current.lastFour) : '10 digits'}/></label>
        {wizard && /^[0-9]{10}$/.test(recipientNumber) && <label>Recipient Name<input name="name" required maxLength={45}/></label>}
        {hepaid && !wizard && <label>Test Bank Code (optional)<input name="bankCode" inputMode="numeric" pattern="[0-9]{3,8}" maxLength={8}/><small className="muted">Enter this with the full test account number to enable sandbox payouts.</small></label>}
        {salaryAccount.error && <p className="muted full-form-row">Payment provider details could not be loaded. You can still save this destination.</p>}
        </> : <label className="full-form-row">Fictional Bank Account<select name="account" required defaultValue={current?.accountId ?? ''}><option value="" disabled>Select a demo account</option>{fictionalAccounts.map(item => <option key={item.id} value={item.id}>{item.name} · {item.bank} · {mask(item.lastFour)}</option>)}</select></label>}
        <label className="full-form-row">Payment Narration / Reference Note (optional)<input name="narration" defaultValue={current?.narration} maxLength={80} placeholder="e.g. payment for rent"/></label></>}
      </fieldset>
      {error && <p role="alert" className="error">{error.message} {error.status === 401 && <Link to="/signin">Sign in</Link>}</p>}
      {wizard ? wizard.footer(saving) : <div className="actions form-actions matched-dialog-actions">{edit ?
        <><Link className="button" to={'/destinations/' + id}>Cancel</Link><button className="primary" disabled={saving}>{saving ? 'Saving…' : 'Save Changes'}</button></> :
        <><button disabled={saving}>{saving ? 'Saving…' : <><span className="desktop-auth-label">Save</span><span className="mobile-auth-label">{wallet ? 'Create Wallet' : walletApiMode ? 'Add Beneficiary' : 'Add Demo Beneficiary'}</span></>}</button>
          <button className="primary" value="rule" disabled={saving}>Create Rule</button></>}
      </div>}
    </form>
  if (wizard) return form
  return <><Destinations showBeneficiaries={!wallet}/><Dialog title={title} hideHeading onClose={() => navigate(edit ? '/destinations/' + id : back)} className="destination-dialog destination-form-dialog">
    <header><img src={destinationHeader} alt=""/><h2>{title}</h2></header>
    {form}
  </Dialog></>
}
export function DestinationDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { state, update } = useDemo()
  const remote = useApiCollection(walletApiMode, listDestinations)
  const savedRules = useApiCollection(walletApiMode, splitRuleApi.list)
  const item = (walletApiMode ? remote.items : state.destinations)?.find(entry => entry.id === id)
  const history = useApiCollection(walletApiMode && Boolean(item), listTransactionHistory)
  const salaryAccount = useApiCollection(walletApiMode && item?.type === 'beneficiary', providerApi.salaryAccount)
  const [sendingTo, setSendingTo] = useState(null)
  const [removing, setRemoving] = useState(false)
  const [removeBusy, setRemoveBusy] = useState(false)
  const [removeError, setRemoveError] = useState('')
  if (walletApiMode && (remote.loading || remote.signIn || remote.error)) {
    return <div className="page"><PageTitle title="Destination"/><ApiCollectionStatus result={remote} label="destinations"/><Link to="/destinations">Back to destinations</Link></div>
  }
  if (!item) return <div className="page"><Empty title="Destination unavailable">This destination could not be found.</Empty><Link to="/destinations">Back to destinations</Link></div>
  const wallet = item.type === 'wallet'
  const account = walletApiMode && !wallet ? { name: item.name, bank: item.bankName, lastFour: item.lastFour } : fictionalAccounts.find(entry => entry.id === item.accountId)
  const balance = walletApiMode ? item.balance ?? 0 : walletBalance(state, id)
  const rules = (walletApiMode ? savedRules.items ?? [] : state.rules).filter(rule => rule.destinationId === id)
  const ruleLink = rules.length ? '/rules/' + rules[0].id : '/rules/new?destination=' + id
  const rows = walletApiMode ? history.items : state.ledger
  const entries = rows?.filter(row => row.destinationId === id)
  const reversed = new Set(entries?.map(row => row.reversalOfId).filter(Boolean))
  const allocated = entries?.reduce((sum, row) => {
    const incoming = walletApiMode ? row.posted && row.walletDirection === 'in' && !row.reversalOfId && !reversed.has(row.id) : row.status === 'Successful'
    return incoming ? sum + row.amount : sum
  }, 0)
  const listPath = wallet ? '/destinations' : '/destinations?tab=beneficiaries'
  const editLink = '/destinations/' + id + '/edit'
  const canSend = !wallet && salaryAccount.items?.provider === 'flutterwave' &&
    salaryAccount.items.environment === 'test' && salaryAccount.items.financially_eligible
  async function removeBeneficiary() {
    if (removeBusy) return
    setRemoveBusy(true)
    setRemoveError('')
    try {
      await beneficiaryApi.remove(id)
      navigate(listPath, { replace: true })
    } catch (error) {
      setRemoveError(error.message)
      setRemoveBusy(false)
    }
  }
  return <div className={'page destination-details-page ' + (wallet ? 'wallet-detail-page' : 'beneficiary-detail-page')}><PageTitle title="Destinations"/>
    <p className="crumb"><Link to="/dashboard">Dashboard</Link> / <Link to={listPath}>Destinations</Link> / {item.name}</p>
    <header className="between destination-detail-desktop-header">
      <div className="actions"><Link className="icon-button bare" to={listPath} aria-label="Back to destinations"><ArrowLeft size={18}/></Link><h2>{item.name}</h2></div>
      <div className="actions">{!walletApiMode && !wallet && <button onClick={() => update(previous => ({ ...previous, destinations: previous.destinations.map(entry => entry.id === id ? { ...entry, paused: !entry.paused } : entry) }))}>{item.paused ? 'Resume Beneficiary' : 'Pause Beneficiary'}</button>}
        <Link className="button" to={editLink}>Edit {wallet ? 'Wallet' : 'Beneficiary'}</Link>{(!walletApiMode || savedRules.items) && <Link className="button primary" to={ruleLink}>{rules.length ? 'View Rule' : 'Configure Rule'}</Link>}
      </div>
    </header>
    {wallet && <header className="wallet-detail-mobile-header between"><div className="actions"><Link className="icon-button" to="/destinations" aria-label="Back to wallets"><ArrowLeft size={18}/></Link><h1>{item.name}</h1></div>
      <details className="rule-detail-menu"><summary className="icon-button" aria-label="Wallet actions"><MoreVertical size={20}/></summary><div><Link to={'/destinations/' + id + '/edit'}>Edit Wallet</Link>{(!walletApiMode || savedRules.items) && <Link to={ruleLink}>{rules.length ? 'View Rule' : 'Configure Rule'}</Link>}</div></details>
    </header>}
    <div className="destination-details-content"><div className="destination-details-summary">
    <section className="panel destination-detail"><div className="detail-grid"><div className="metric"><span>{wallet ? 'Available Balance' : walletApiMode ? 'Verification Status' : 'Total Allocated'}</span><strong>{walletApiMode && !wallet ? 'Unverified' : money(balance)}</strong><small>{wallet ? 'Available in Wallet' : item.category}</small></div>
      {wallet && <><div className="metric"><span>Total Allocated</span><strong>{allocated === undefined ? '—' : money(allocated)}</strong><small>Cumulative salary splits</small></div><div className="metric"><span>Total Moved Back</span><strong>—</strong><small>Wallet transfers unavailable</small></div>
        <div className="metric"><span>Goal Progress Target</span>{item.target > 0 ? <><div className="between"><small>Target {money(item.target)}</small><b>{Math.round(balance / item.target * 100)}%</b></div><progress aria-label="Goal progress" max={item.target} value={Math.min(item.target, balance)}/></> : <small>No target set</small>}</div></>}
      </div>
      {wallet && item.description && <p>{item.description}</p>}
    </section>
    <section className="destination-linked"><h2>Linked Rule</h2>
      {walletApiMode && !savedRules.items ? <ApiCollectionStatus result={savedRules} label="linked rule"/> : rules.length ? rules.map(rule => <article className="panel" key={rule.id}>
        <p className="muted">Allocation Method/Value</p><strong>{rule.method === 'percentage' ? `${rule.value}%` : money(rule.value)}</strong>
        <Link className="button" to={'/rules/' + rule.id + '/edit'}><RotateCcw size={15}/> Reconfigure Rule</Link>
      </article>) : <p className="muted">No split rule linked yet.</p>}
    </section>
    {!wallet && account && <section className="panel beneficiary-account-details"><dl>
      <div><dt>Account Number</dt><dd><strong>{mask(account.lastFour)}</strong></dd></div>
      <div><dt>Account Name</dt><dd>{account.name}</dd></div>
      <div><dt>Bank Name</dt><dd>{account.bank}</dd></div>
      <div><dt>Category</dt><dd>{item.category}</dd></div>
      {item.createdAt && <div><dt>Date added</dt><dd>{dateLabel(item.createdAt)}</dd></div>}
      {item.narration && <div><dt>Narration</dt><dd>{item.narration}</dd></div>}
    </dl><div className="actions">{canSend && <button className="primary" onClick={() => setSendingTo(id)}>Send Money</button>}
      {walletApiMode && <button type="button" onClick={() => { setRemoveError(''); setRemoving(true) }}>Remove Beneficiary</button>}</div></section>}</div>
    {wallet && <WalletActivityPreview items={[item]} rows={entries} path={'/destinations/' + id + '/activity'} result={history}/>}
    <div className="destination-detail-ledger">{entries ? <Ledger title={wallet ? 'Wallet Transaction History' : 'Transfer History'} rows={entries} testLedger={walletApiMode}/> :
      <section className="panel destination-history"><ApiCollectionStatus result={history} label="destination activity"/></section>}</div></div>
    {canSend && sendingTo === id && <SendMoneyDialog beneficiary={item} onClose={() => setSendingTo(null)}
      onSent={() => { setSendingTo(null); history.retry?.() }}/>}
    {removing && <Dialog title="Remove beneficiary?" onClose={() => { if (!removeBusy) setRemoving(false) }}>
      <p>Remove {item.name} from your destinations? Previous transfers and receipts will remain in your history.</p>
      {removeError && <p role="alert" className="error">{removeError}</p>}
      <div className="actions form-actions"><button type="button" disabled={removeBusy} onClick={() => setRemoving(false)}>Cancel</button>
        <button type="button" className="primary" disabled={removeBusy} onClick={removeBeneficiary}>Remove Beneficiary</button></div>
    </Dialog>}
  </div>
}

function SendMoneyDialog({ beneficiary, onClose, onSent }) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const submitting = useRef(false)

  async function submit(event) {
    event.preventDefault()
    if (submitting.current) return
    submitting.current = true
    setSaving(true)
    setError('')
    try {
      const amount = targetKobo(new FormData(event.currentTarget).get('amount'))
      const storageKey = `paysplit:send-money:${beneficiary.id}:${amount}`
      const requestId = sessionStorage.getItem(storageKey) ?? crypto.randomUUID()
      sessionStorage.setItem(storageKey, requestId)
      await beneficiaryApi.sendMoney(beneficiary.id, amount, requestId)
      sessionStorage.removeItem(storageKey)
      onSent()
    } catch (failure) {
      setError(failure.message)
    } finally {
      submitting.current = false
      setSaving(false)
    }
  }

  return <Dialog title="Send Money" onClose={() => { if (!submitting.current) onClose() }}>
    <form onSubmit={submit}>
      <label>Amount (₦)<input name="amount" type="number" inputMode="decimal" min="0.01" max="1000000000" step="0.01" required disabled={saving}/></label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions form-actions"><button type="button" disabled={saving} onClick={onClose}>Cancel</button>
        <button className="primary" disabled={saving}>Send Money</button></div>
    </form>
  </Dialog>
}

const activityMonth = new Intl.DateTimeFormat('en-NG', { month: 'long', year: 'numeric', timeZone: 'Africa/Lagos' })

function WalletActivityPreview({ items, rows, path, result }) {
  const names = new Map(items.map(item => [item.id, item.name]))
  const months = new Map()
  for (const row of rows?.filter(item => names.has(item.destinationId)).slice(0, 7) ?? []) {
    const month = activityMonth.format(new Date(row.date))
    if (!months.has(month)) months.set(month, [])
    months.get(month).push({ ...row, walletName: row.name || names.get(row.destinationId) })
  }
  return <div className="wallet-activity-preview">
    <div className="between"><h2>Recent Activity</h2><Link className="wallet-activity-link" to={path}>See all<span className="sr-only"> wallet activity</span></Link></div>
    {!rows ? <ApiCollectionStatus result={result} label="wallet activity"/> : months.size ? <WalletActivityGroups months={months} returnTo={path.slice(0, -'/activity'.length)}/> : <p className="muted">No recent wallet activity.</p>}
  </div>
}

function WalletActivityGroups({ months, returnTo }) {
  return [...months].map(([month, rows]) => <section key={month}><h2>{month}</h2><ul>
    {rows.map(row => <li key={row.id}><Link to={'/transactions/' + row.id} state={returnTo ? { returnTo } : undefined}>
      <img src={row.walletDirection === 'out' ? activityDebit : row.walletDirection === 'in' || row.status === 'Successful' ? activityCredit : activitySend} alt=""/>
      <span>{row.walletName}<small>{dateLabel(row.date)}</small></span>
      <span>{row.walletDirection === 'out' ? '−' : ''}{money(row.amount)}<Status>{row.status}</Status></span>
    </Link></li>)}</ul></section>)
}

export function WalletActivity() {
  const { id } = useParams()
  const { state } = useDemo()
  const history = useApiCollection(walletApiMode, listTransactionHistory)
  const remoteWallets = useApiCollection(walletApiMode, walletApi.list)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const wallets = walletApiMode ? remoteWallets.items ?? [] : state.destinations.filter(item => item.type === 'wallet')
  const byId = new Map(wallets.map(wallet => [wallet.id, wallet]))
  const source = walletApiMode ? history.items : state.ledger.map(row => ({ ...row, walletDirection: row.status === 'Successful' ? 'in' : null }))
  const back = id ? '/destinations/' + id : '/destinations'
  const returnTo = id ? back + '/activity' : '/destinations/activity'
  const months = new Map()
  for (const row of source ?? []) {
    const item = byId.get(row.destinationId)
    if (!item || (id && item.id !== id) || (filter !== 'all' && row.walletDirection !== filter)) continue
    const matches = [row.name, item.name, row.reference ?? row.id].some(value => value.toLowerCase().includes(query.trim().toLowerCase()))
    if (!matches) continue
    const month = activityMonth.format(new Date(row.date))
    if (!months.has(month)) months.set(month, [])
    months.get(month).push({ ...row, walletName: item.name })
  }
  return <div className="page wallet-activity-page">
    <header>
      <div className="wallet-activity-heading"><Link className="icon-button" to={back} aria-label="Back to wallets"><img src={activityBack} alt=""/></Link><h1>{id ? 'Details' : 'All Activities'}</h1></div>
      <label className="search"><img src={activitySearch} alt=""/><input type="search" aria-label="Search wallet activity" placeholder="Search" value={query} onChange={event => setQuery(event.target.value)}/></label>
      <div className="segments" aria-label="Activity direction">{[['all', 'All'], ['in', 'Money In'], ['out', 'Money Out']].map(([key, label]) =>
        <button type="button" key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}</div>
    </header>
    {walletApiMode && !remoteWallets.items ? <ApiCollectionStatus result={remoteWallets} label="wallets"/> :
      walletApiMode && !history.items ? <ApiCollectionStatus result={history} label="wallet activity"/> :
      id && !byId.has(id) ? <Empty title="Wallet unavailable"/> :
      months.size ? <WalletActivityGroups months={months} returnTo={returnTo}/> : <IllustratedEmpty title="No Wallet Activity Yet"/>}
  </div>
}
