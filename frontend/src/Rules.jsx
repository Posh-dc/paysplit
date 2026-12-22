import { useCallback, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { RuleAllocationFields } from './AllocationFields.jsx'
import { ArrowLeft, MoreVertical, Pause, Pencil, Play, Plus, Search, Trash2 } from 'lucide-react'
import { activePlan, availableBalance, chartMonths, money, reviewRun, ruleAmount, runSplit, salary, salaryEstimate } from './demo.js'
import { Dialog, Empty, Next, PageTitle, Status, useDemo } from './shared.jsx'
import { ApiCollectionStatus } from './Destinations.jsx'
import { useApiCollection } from './useApiWallets.js'
import { demoModeEnabled, listDestinations, listTransactionHistory, salaryPreferenceApi, splitRuleApi, splitRunApi, walletApiMode } from './walletApi.js'
import { useVerification } from './VerificationState.jsx'
import { CreationSuccess } from './CustomerOverlays.jsx'
import { latestSalaryAllocation } from './salaryAllocations.js'
import { salarySchedule } from './payday.js'
import { dateLabel } from './demo.js'

async function loadRules(signal) {
  const [rules, destinations] = await Promise.all([splitRuleApi.list(signal), listDestinations(signal)])
  return { rules, destinations }
}

const ruleValue = (rule, estimate) => rule.status && rule.method === 'percentage'
  ? rule.value + '% of salary'
  : money(ruleAmount(rule, estimate))
const ruleStatus = rule => rule.status === 'draft' ? 'Draft' : rule.status === 'active' || rule.active ? 'Active' : 'Paused'

const palette = ['#30a5ee', '#16191a', '#19496b', '#072664', '#2189c8']
function AllocationLegend({ rules, baseline, total }) {
  return <div className="actions allocation-legend">
    {rules.map((rule, index) => <span key={rule.id}><i style={{ background: palette[index % palette.length] }}/>{rule.name}</span>)}
    {baseline > total && <span><i className="allocation-remaining-swatch"/>Spend Balance</span>}
  </div>
}
export function RulesTable({ rules, destinations, onToggle, onDelete, allocations, allocationPeriod, changing, estimate = salary, readOnly = false }) {
  if (!rules.length) return <Empty title="No matching split rules">Create a split rule or change the filters.</Empty>
  return <><div className="table-wrap rules-table" tabIndex={0} role="region" aria-label="Salary rules"><table>
    <thead><tr><th>Rule Name</th><th>Destination</th><th>Method</th><th>Priority</th><th>Status</th><th>Date Created</th><th>{allocationPeriod ? 'Allocated for ' + allocationPeriod : 'Allocated This Month'}</th>{!readOnly && <th>Action</th>}</tr></thead>
    <tbody>{rules.map(rule => {
      const path = '/rules/' + rule.id
      const active = ruleStatus(rule) === 'Active'
      const toggleLabel = (active ? 'Pause ' : 'Activate ') + rule.name
      return <tr key={rule.id}>
        <td>{readOnly ? rule.name : <Link to={path}>{rule.name}</Link>}</td>
        <td>{destinations.find(item => item.id === rule.destinationId)?.name ?? '—'}</td>
        <td>{rule.method === 'percentage' ? rule.value + '%' : money(rule.value)}</td>
        <td>{rule.priority}</td>
        <td><Status>{ruleStatus(rule)}</Status></td>
        <td>{rule.createdAt ? new Date(rule.createdAt).toLocaleString('en-NG', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Lagos' }) : '—'}</td>
        <td><strong>{allocations ? money(allocations.get(rule.id) ?? 0) : '—'}</strong></td>
        {!readOnly && <>
          <td><div className="actions rule-row-actions">
            <button type="button" aria-label={toggleLabel} title={toggleLabel} disabled={changing} onClick={() => onToggle(rule)}>{active ? <Pause size={16}/> : <Play size={16}/>}</button>
            <Link to={path + '/edit'} aria-label={'Edit ' + rule.name} title={'Edit ' + rule.name}><Pencil size={16}/></Link>
            <button type="button" aria-label={'Delete ' + rule.name} title={'Delete ' + rule.name} disabled={changing} onClick={() => onDelete(rule)}><Trash2 size={16}/></button>
          </div></td>
        </>}
      </tr>
    })}</tbody></table></div>{!readOnly && <ul className="rule-cards">{rules.map(rule => <li key={rule.id}><Link to={'/rules/' + rule.id}><span><strong>{rule.name}</strong><small>{destinations.find(item => item.id === rule.destinationId)?.name}</small></span><span><small>{rule.method === 'percentage' ? rule.value + '%' : money(rule.value)} · Priority {rule.priority}</small><Status>{ruleStatus(rule)}</Status></span><Next/></Link></li>)}</ul>}</>
}

export function monthlyAllocations(rows, month, hosted) {
  if (!rows) return null
  const reversed = new Set(rows.map(row => row.reversalOfId).filter(Boolean))
  const totals = new Map()
  for (const row of rows) {
    const included = hosted ? row.posted && !row.reversalOfId && !reversed.has(row.id) : row.status === 'Successful'
    if (!included || !row.ruleId || !(row.payCycle ?? row.date).startsWith(month)) continue
    totals.set(row.ruleId, (totals.get(row.ruleId) ?? 0) + row.amount)
  }
  return totals
}

function groupCycleAllocations(cycle) {
  const groups = new Map()
  for (const row of cycle?.allocations ?? []) {
    const amount = (groups.get(row.ruleId)?.amount ?? 0) + row.amount
    groups.set(row.ruleId, { id: row.ruleId, name: row.ruleName ?? row.name, amount })
  }
  return groups
}

function DeleteRuleDialog({ rule, changing, error, onClose, onDelete }) {
  return <Dialog title="Delete salary rule?" hideClose onClose={onClose}>
    <p>Delete {rule.name} from future splits? Its previous transactions will remain in your history.</p>
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions form-actions"><button type="button" disabled={changing} onClick={onClose}>Cancel</button><button type="button" className="primary" disabled={changing} onClick={onDelete}>Delete Rule</button></div>
  </Dialog>
}

export function Rules({ apiResult } = {}) {
  const { state, update } = useDemo()
  const navigate = useNavigate()
  const salary = salaryEstimate(state)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All')
  const [deleting, setDeleting] = useState(null)
  const [changing, setChanging] = useState(false)
  const [error, setError] = useState('')
  const ownResult = useApiCollection(walletApiMode && !apiResult, loadRules)
  const history = useApiCollection(walletApiMode, listTransactionHistory)
  const payday = useApiCollection(walletApiMode, salaryPreferenceApi.read)
  const credits = useApiCollection(walletApiMode, splitRunApi.listSalaryCredits)
  const remote = apiResult ?? ownResult
  const cycle = walletApiMode ? latestSalaryAllocation(history.items) : null
  const groups = groupCycleAllocations(cycle)
  const allocations = walletApiMode
    ? cycle && new Map([...groups].map(([id, group]) => [id, group.amount]))
    : monthlyAllocations(state.ledger, chartMonths.at(-1).key, false)
  async function changeRule(rule, remove = false) {
    if (changing) return
    if (walletApiMode && !remove && ruleStatus(rule) !== 'Active') {
      navigate('/rules/' + rule.id + '/edit?activate=1')
      return
    }
    setChanging(true)
    setError('')
    try {
      if (walletApiMode) {
        if (remove) await splitRuleApi.remove(rule.id)
        else await splitRuleApi.updateStatus(rule.id, 'paused')
        remote.retry()
      } else {
        update(previous => ({ ...previous, rules: remove
          ? previous.rules.filter(item => item.id !== rule.id)
          : previous.rules.map(item => item.id === rule.id ? { ...item, active: !item.active } : item) }))
      }
      if (remove) setDeleting(null)
    } catch (cause) {
      setError(cause.message)
    } finally {
      setChanging(false)
    }
  }
  const actions = { allocations, changing, onToggle: rule => changeRule(rule), onDelete: rule => { setError(''); setDeleting(rule) } }
  const deleteDialog = deleting && <DeleteRuleDialog rule={deleting} changing={changing} error={error} onClose={() => setDeleting(null)} onDelete={() => changeRule(deleting, true)}/>
  if (walletApiMode) {
    const workspace = remote.items
    const allocationPeriod = cycle?.salary.payCycle.slice(0, 7)
    const baseline = cycle?.salary.amount ?? null
    const allocated = cycle?.total ?? null
    const postedRules = [...groups.values()]
    const schedule = salarySchedule(payday.items?.expected_payday, credits.items)
    return <div className="page rules-page"><PageTitle title="Split Rules"><Link className="button" to="/rules/run">Preview Split</Link><Link className="button" to="/rules/execute"><Play size={16}/> Run Now</Link><Link className="button primary" to="/rules/new"><Plus size={17}/> Add New Rule</Link></PageTitle>
      <p className="crumb"><Link to="/dashboard">Dashboard</Link> / Split Rules</p>
      <section className="panel rules-workspace"><div className="allocation-overview"><div className="between allocation-totals"><div><small>{allocationPeriod ? 'Salary for ' + allocationPeriod : 'Confirmed Salary'}</small><strong className="amount">{baseline === null ? '—' : money(baseline)}</strong></div><div><small>Total Allocated</small><strong>{allocated === null ? '—' : money(allocated)}</strong></div><div><small>Unallocated Salary</small><strong className="green">{baseline === null ? '—' : money(baseline - allocated)}</strong></div><div className="mobile-unallocated"><small>Total Unallocated</small><strong>{baseline === null ? '—' : money(baseline - allocated)}</strong></div></div>
        <p>Allocation Progress{baseline ? ` (${Math.round(allocated / baseline * 100)}% of Salary)` : ''}</p><div className="allocation-bar" aria-hidden="true">{baseline > 0 && postedRules.map((rule, index) => <span key={rule.id} style={{ width: rule.amount / baseline * 100 + '%', background: palette[index % palette.length] }}/>)}</div>
        {baseline !== null && <AllocationLegend rules={postedRules} baseline={baseline} total={allocated}/>}
        {schedule.next && <p className="muted">Next expected split {dateLabel(schedule.next)} · On salary confirmation</p>}
        {schedule.awaiting && <p role="status">Awaiting salary for this pay cycle.</p>}
        {history.items && baseline === null && !schedule.awaiting && <p className="muted">No confirmed salary credit yet.</p>}
        </div>
        <div className="between panel-heading"><h2>All Salary Rules</h2><div className="actions"><label className="search"><Search size={17}/><span className="sr-only">Search split rules</span><input type="search" placeholder="Search" value={query} onChange={event => setQuery(event.target.value)}/></label><div className="segments" aria-label="Rule status">{['All', 'Active', 'Paused', 'Draft'].map(value => <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{value}</button>)}</div><Link className="button primary mobile-add-rule" to="/rules/new"><Plus size={17}/> Add New Rule</Link></div></div>
        {!deleting && error && <p className="error" role="alert">{error}</p>}
        {history.error && <ApiCollectionStatus result={history} label="monthly allocations"/>}
        {workspace ? <RulesTable rules={workspace.rules.filter(rule => rule.name.toLowerCase().includes(query.trim().toLowerCase()) && (filter === 'All' || ruleStatus(rule) === filter))} destinations={workspace.destinations} allocationPeriod={allocationPeriod} {...actions}/> : <ApiCollectionStatus result={remote} label="split rules"/>}
      </section>
      <SplitHistory/>
      {deleteDialog}
    </div>
  }
  const plan = activePlan(state)
  const total = plan.reduce((sum, item) => sum + ruleAmount(item, salary), 0)
  const matches = [...state.rules].sort((a, b) => a.priority - b.priority).filter(rule => rule.name.toLowerCase().includes(query.trim().toLowerCase()) && (filter === 'All' || rule.active === (filter === 'Active')))
  return <div className="page rules-page"><PageTitle title="Split Rules"><Link className="button" to="/rules/run"><Play size={16}/> Run Now</Link><Link className="button primary" to="/rules/new"><Plus size={17}/> Add New Rule</Link></PageTitle>
    <p className="crumb"><Link to="/dashboard">Dashboard</Link> / Split Rules</p>
    <section className="panel rules-workspace"><div className="allocation-overview"><div className="between allocation-totals"><div><small>Monthly Salary Estimate</small><strong className="amount">{money(salary)}</strong></div><div><small>Total Allocated</small><strong>{money(total)}</strong></div><div><small>Spend Account Remainder</small><strong className={total <= salary ? 'green' : 'error'}>{money(salary - total)}</strong></div><div className="mobile-unallocated"><small>Total Unallocated</small><strong>{money(Math.max(0, salary - total))}</strong></div></div>
      <p>Allocated Progress ({Math.round(salary ? total / salary * 100 : 0)}% of Salary)</p><div className="allocation-bar" aria-hidden="true">{plan.map((rule, index) => <span key={rule.id} style={{ width: ruleAmount(rule, salary) / Math.max(total, salary, 1) * 100 + '%', background: palette[index % palette.length] }}/>)}</div>
      <AllocationLegend rules={plan} baseline={salary} total={total}/>
      {total > salary && <p className="error">Active allocations exceed the salary estimate. Rules without available funds will be skipped in priority order.</p>}</div>
      <div className="between panel-heading"><h2>All Salary Rules</h2><div className="actions"><label className="search"><Search size={17}/><span className="sr-only">Search split rules</span><input type="search" placeholder="Search" value={query} onChange={event => setQuery(event.target.value)}/></label>
        <div className="segments" aria-label="Rule status">{['All', 'Active', 'Paused'].map(value => <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{value}</button>)}</div><Link className="button primary mobile-add-rule" to="/rules/new"><Plus size={17}/> Add New Rule</Link></div></div>
      <RulesTable rules={matches} destinations={state.destinations} estimate={salary} {...actions}/>
      <div className="panel-footer">{matches.length} {matches.length === 1 ? 'rule' : 'rules'}</div>
    </section>
    {deleteDialog}
  </div>
}
export function RuleForm({ edit = false, wizard }) {
  const { id } = useParams()
  const { state, update } = useDemo()
  const remote = useApiCollection(walletApiMode && !wizard, loadRules)
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const [created, setCreated] = useState(false)
  const workspace = wizard?.workspace ?? (walletApiMode ? remote.items : state)
  const current = edit ? workspace?.rules.find(rule => rule.id === id) : null
  const activate = Boolean(walletApiMode && current && current.status !== 'active' && params.has('activate'))

  async function save(draft, confirmActivation) {
    if (walletApiMode) {
      await splitRuleApi.save(draft, workspace.destinations.find(item => item.id === draft.destinationId), confirmActivation)
    } else {
      const item = { ...draft, id: current?.id ?? crypto.randomUUID(), createdAt: current?.createdAt ?? new Date().toISOString(), name: draft.name.trim(), value: Number(draft.value), priority: Number(draft.priority) }
      update(previous => ({ ...previous, firstRuleCreated: true, rules: edit ? previous.rules.map(rule => rule.id === id ? item : rule) : [...previous.rules, item] }))
    }
    if (wizard) return wizard.finish()
    if (!edit && window.matchMedia('(max-width: 600px)').matches) setCreated(true)
    else navigate('/rules')
  }

  if (wizard) return workspace.destinations.length ?
    <RuleEditor destinations={workspace.destinations} nextPriority={Math.max(0, ...workspace.rules.map(rule => rule.priority)) + 1}
      estimate={salaryEstimate(state)} onSave={save} wizard={wizard}/> : <><p>Add a wallet or beneficiary to configure a rule.</p>{wizard.footer(false, false)}</>

  if (created) return <><Rules/><CreationSuccess kind="rule" returnTo="/rules" onClose={() => navigate('/rules', { replace: true })}/></>
  return <><Rules apiResult={walletApiMode ? remote : undefined}/><Dialog title={activate ? 'Activate Split Rule' : edit ? 'Edit Split Rule' : 'Create Split Rule'} onClose={() => navigate('/rules')} className="destination-dialog rule-editor-dialog">
    {!workspace ? <ApiCollectionStatus result={remote} label="split rules"/> :
      edit && !current ? <Empty title="Rule unavailable">This split rule could not be found.</Empty> :
      !workspace.destinations.length ? <Empty title="Add a destination first"><Link to="/destinations">Go to destinations</Link></Empty> :
      <RuleEditor key={activate ? 'activation' : 'edit'} current={current} activate={activate} destinations={workspace.destinations}
        nextPriority={Math.max(0, ...workspace.rules.map(rule => rule.priority)) + 1} estimate={salaryEstimate(state)} onSave={save}/>}
  </Dialog></>
}

function RuleEditor({ current, activate = false, destinations, nextPriority, estimate, onSave, wizard }) {
  const [params] = useSearchParams()
  const { items: verification, loading: checkingEligibility } = useVerification()
  const [draft, setDraft] = useState(() => current ?? {
    name: '', destinationId: destinations.some(item => item.id === params.get('destination')) ? params.get('destination') : '',
    method: 'fixed', value: '', priority: walletApiMode ? Math.min(nextPriority, 10) : nextPriority, active: true
  })
  const [review, setReview] = useState(activate)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const activationRequested = !current || activate
  const needsVerification = walletApiMode && activationRequested && !verification?.financially_eligible
  const field = key => ({ value: draft[key], onChange: event => setDraft({ ...draft, [key]: event.target.value }) })
  function submit(event) {
    event.preventDefault()
    if (!draft.name.trim()) return setError('Enter a name for this split rule.')
    if (!draft.destinationId) return setError('Choose a destination for this split rule.')
    setError('')
    setReview(true)
  }
  async function save() {
    if (saving) return
    setSaving(true)
    setError('')
    try {
      await onSave(draft, walletApiMode && activationRequested && !needsVerification)
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSaving(false)
    }
  }
  const allocation = walletApiMode
    ? ruleValue({ ...draft, value: Number(draft.value), status: 'draft' })
    : (draft.method === 'percentage' ? draft.value + '% · ' : '') + money(ruleAmount({ ...draft, value: Number(draft.value) }, estimate))
  const destination = destinations.find(item => item.id === draft.destinationId)
  return review ?
    <section><h2>Review Split Rule</h2>
      {needsVerification && <p>Complete <Link to="/verification">identity verification</Link> before activating this draft.</p>}
      <dl>{[['Name', draft.name], ['Destination', destination?.name], ['Category', destination?.category],
        ['Method', draft.method === 'percentage' ? 'Percentage' : 'Fixed amount'], ['Allocation', allocation],
        ['Priority', draft.priority]].filter(([, value]) => value).map(([label, value]) => <div className="between" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
      {error && <p className="error" role="alert">{error}</p>}
      <div className={wizard ? 'partition-wizard-controls' : 'actions form-actions'}>
        <div className={wizard ? 'partition-wizard-footer' : 'actions'}>
          <button onClick={() => { setError(''); setReview(false) }} disabled={saving}>Go Back</button>
          <button className="primary" onClick={save} disabled={saving || (activationRequested && checkingEligibility) || (activate && needsVerification)}>
            {saving ? 'Saving…' : !activationRequested ? 'Save Changes' : needsVerification ? 'Save Draft' : 'Confirm Activation'}
          </button>
        </div>
      </div>
    </section> :
    <form onSubmit={submit}>{!wizard && <p className="rule-editor-summary">Configure automatic distribution of incoming funds.</p>}<div className="form-grid two">
      <label>Rule Name<input required maxLength={45} placeholder="e.g. Emergency Buffer" {...field('name')}/></label>
      {wizard && walletApiMode ? <label>Priority<select required {...field('priority')}>
        {Array.from({ length: 10 }, (_, index) => index + 1).map(priority => <option key={priority}>{priority}</option>)}
      </select></label> : <label>Priority<input required type="number" min="1" max={walletApiMode ? 10 : 999} {...field('priority')}/><small className="muted">Lower numbers run first.</small></label>}
      </div><RuleAllocationFields destinations={destinations} draft={draft} setDraft={setDraft} salary={walletApiMode ? 1_000_000_000 : estimate}/>
      {error && <p className="error" role="alert">{error}</p>}{wizard ? wizard.footer(saving) : <div className="actions form-actions matched-dialog-actions"><Link className="button" to="/rules">Cancel</Link><button className="primary">Review Rule <Next/></button></div>}
    </form>
}
export function RuleDetail() {
  const { state, update } = useDemo()
  const { id } = useParams()
  const navigate = useNavigate()
  const remote = useApiCollection(walletApiMode, loadRules)
  const history = useApiCollection(walletApiMode, listTransactionHistory)
  const verification = useVerification()
  const [changing, setChanging] = useState(false)
  const [error, setError] = useState('')
  const [deleting, setDeleting] = useState(false)
  const workspace = walletApiMode ? remote.items : state
  const rule = workspace?.rules.find(item => item.id === id)
  const cycle = walletApiMode ? latestSalaryAllocation(history.items) : null
  const allocated = walletApiMode ? cycle && (groupCycleAllocations(cycle).get(id)?.amount ?? 0)
    : monthlyAllocations(state.ledger, chartMonths.at(-1).key, false).get(id) ?? 0
  const active = rule && ruleStatus(rule) === 'Active'
  const canToggle = !walletApiMode || active || verification.items?.financially_eligible
  async function changeRule(remove = false) {
    if (changing) return
    if (walletApiMode && !remove && !active) {
      navigate('/rules/' + id + '/edit?activate=1')
      return
    }
    setChanging(true)
    setError('')
    try {
      if (walletApiMode) {
        if (remove) await splitRuleApi.remove(id)
        else await splitRuleApi.updateStatus(id, 'paused')
        if (!remove) remote.retry()
      } else {
        update(previous => ({ ...previous, rules: remove
          ? previous.rules.filter(item => item.id !== id)
          : previous.rules.map(item => item.id === id ? { ...item, active: !item.active } : item) }))
      }
      if (remove) navigate('/rules', { replace: true })
    } catch (cause) {
      setError(cause.message)
    } finally {
      setChanging(false)
    }
  }
  return <><Rules apiResult={walletApiMode ? remote : undefined}/><Dialog title="Salary Rule Details" className="sheet-dialog rule-detail-dialog" hideHeading hideClose onClose={() => navigate('/rules')}>
    <header className="between rule-detail-header"><div className="actions"><Link className="icon-button" to="/rules" aria-label="Back to rules"><ArrowLeft size={18}/></Link><h2><span className="rule-detail-desktop">Salary Rule </span>Details</h2></div>
      {rule && <details className="rule-detail-menu"><summary className="icon-button" aria-label="Rule actions"><MoreVertical size={20}/></summary>
        <div><Link to={'/rules/' + id + '/edit'}>Edit</Link><button disabled={changing || !canToggle} onClick={() => changeRule()}>{active ? 'Pause' : 'Activate'}</button>
          <button className="error" onClick={() => { setError(''); setDeleting(true) }}>Delete</button></div>
      </details>}
    </header>
    {!workspace ? <ApiCollectionStatus result={remote} label="split rule"/> : rule ? <><div className="rule-detail-card"><div className="actions"><span className="rule-method">{rule.method === 'percentage' ? 'Percentage' : 'Fixed Amount'}</span><Status>{ruleStatus(rule)}</Status></div>
      <div className="actions rule-detail-amount"><strong>{allocated === null ? '—' : money(allocated)}</strong><span>{cycle ? 'Allocated for ' + cycle.salary.payCycle.slice(0, 7) : walletApiMode ? 'Allocated' : 'Allocated this month'}</span></div><dl>{[
      ['Rule Name', rule.name], ['Destination', workspace.destinations.find(item => item.id === rule.destinationId)?.name ?? '—'],
      ['Method', rule.method === 'percentage' ? rule.value + '%' : money(rule.value)], ['Priority', rule.priority]
    ].map(([label, value]) => <div className="between" key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </div>{!deleting && error && <p className="error" role="alert">{error}</p>}
    {walletApiMode && rule.status !== 'active' && verification.items && !verification.items.financially_eligible && <p><Link to="/verification">Verify your identity</Link> before activating a rule.</p>}
    <div className="actions form-actions rule-detail-desktop"><button disabled={changing || !canToggle} onClick={() => changeRule()}>{active ? 'Pause Rule' : 'Activate Rule'}</button>
      <Link className="button primary" to={'/rules/' + id + '/edit'}>Edit Rule</Link></div>
    {walletApiMode && <section><h3>Execution History</h3>
      {!history.items ? <ApiCollectionStatus result={history} label="rule history"/> :
        history.items.some(row => row.ruleId === id) ? <ul>{history.items.filter(row => row.ruleId === id).map(row =>
          <li key={row.id}><Link to={'/transactions/' + row.id}>{splitTimestamp.format(new Date(row.date))}</Link> · {row.status} · {money(row.amount)}</li>
        )}</ul> : <p>No executions yet.</p>}
    </section>}</> : <Empty title="Rule unavailable">This split rule could not be found.</Empty>}
  </Dialog>{deleting && rule && <DeleteRuleDialog rule={rule} changing={changing} error={error} onClose={() => setDeleting(false)} onDelete={() => changeRule(true)}/>}</>
}
export function RunSplit() {
  return walletApiMode ? <ApiSplitPreview/> : <DemoRunSplit/>
}

function ApiSplitPreview() {
  const remote = useApiCollection(true, splitRuleApi.list)
  const [salary, setSalary] = useState('600000')
  const [selected, setSelected] = useState([])
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function submit(event) {
    event.preventDefault()
    setError('')
    setResult(null)
    setLoading(true)
    try {
      setResult(await splitRuleApi.preview(salary, selected))
    } catch (cause) {
      setError(cause.message)
    } finally {
      setLoading(false)
    }
  }

  return <div className="page"><PageTitle title="Split Preview"/><Link className="back" to="/rules"><ArrowLeft size={17}/> Split Rules</Link>
    <section className="panel form-panel"><h2>Salary Split Estimate</h2><p className="muted">Use a hypothetical salary and saved rules. This preview moves no money.</p>
      {!remote.items ? <ApiCollectionStatus result={remote} label="split rules"/> : !remote.items.length
        ? <Empty title="No saved rules"><Link to="/rules/new">Add a rule</Link></Empty> :
        <form onSubmit={submit}>
          <label>Hypothetical salary (₦)<input type="number" min="0" max="1000000000" step=".01" required disabled={loading} value={salary} onChange={event => { setSalary(event.target.value); setResult(null) }}/></label>
          <fieldset className="split-preview-rules" disabled={loading}><legend>Saved rules</legend>
            <button type="button" className="link-button" onClick={() => { setSelected(remote.items.map(rule => rule.id)); setResult(null) }}>Select all</button>
            {remote.items.map(rule => <label className="inline-check" key={rule.id}><input type="checkbox" checked={selected.includes(rule.id)} onChange={event => {
              setSelected(event.target.checked ? [...selected, rule.id] : selected.filter(id => id !== rule.id))
              setResult(null)
            }}/>{rule.name} · Priority {rule.priority} · {ruleStatus(rule)}</label>)}
          </fieldset>
          {error && <p className="error" role="alert">{error}</p>}
          <button className="primary" disabled={loading || !selected.length}>{loading ? 'Calculating…' : 'Calculate Estimate'}</button>
        </form>}
      {result && <dl aria-label="Split estimate results">{result.allocations.map(row => <div className="between" key={row.rule_id}><dt>{row.name}<small>Requested {money(row.requested_kobo / 100)}</small></dt><dd>{money(row.projected_kobo / 100)}{row.status === 'skipped' && <small>{outcomeLabels[row.skip_reason] ?? 'Skipped'}</small>}</dd></div>)}<div className="between"><dt>Remaining Salary</dt><dd><strong>{money(result.remaining_kobo / 100)}</strong></dd></div></dl>}
    </section>
  </div>
}

function DemoRunSplit() {
  const { state, update } = useDemo()
  const [result, setResult] = useState(null)
  const { rows, remaining } = result ?? reviewRun(state)
  const ready = state.profile.verified && rows.length > 0 && !result && rows.some(row => row.status === 'Successful')
  const run = () => {
    if (!ready) return
    const next = runSplit(state)
    setResult({ rows: next.ledger.slice(0, rows.length), remaining: availableBalance(next) })
    update(next)
  }
  return <div className="page"><PageTitle title={result ? 'Demo Split Results' : 'Run Now'}/><Link className="back" to="/rules"><ArrowLeft size={17}/> Split Rules</Link>
    <section className="panel form-panel"><h2>{result ? 'Simulated split complete' : 'Review Salary Split'}</h2><p className="muted">Demo only. This updates the fictional ledger and wallet balances in this browser.</p>
      {!state.profile.verified && <p className="error">Complete <Link to="/verification">demo verification</Link> to run a simulated split.</p>}
      {!rows.length ? <Empty title="No active rules">Add or resume a split rule first.</Empty> : <dl>{rows.map((row, index) => <div className="between" key={row.id ?? index}><dt>{state.destinations.find(item => item.id === row.destinationId)?.name}<small>{result ? row.note : row.status === 'Skipped' ? 'Will skip · ' + row.note : 'Will allocate'}</small></dt><dd>{money(row.amount)} {result && <Status>{row.status}</Status>}</dd></div>)}<div className="between"><dt>Salary Remaining</dt><dd><strong>{money(remaining)}</strong></dd></div></dl>}
      {!result && rows.length > 0 && rows.every(row => row.status === 'Skipped') && <p className="error">None of the active rules can run. Review the reasons above.</p>}
      {result ? <Link className="button primary" to="/transactions">View Transaction History</Link> : <button className="primary" disabled={!ready} onClick={run}>Run Demo Split</button>}
    </section>
  </div>
}


const outcomeLabels = {
  wallet_posted: 'Successful',
  beneficiary_simulated: 'Pending · Transfer not sent',
  beneficiary_queued: 'Queued for sandbox payout',
  awaiting_payout_integration: 'Pending · Transfer not sent',
  insufficient_funds: 'Skipped · Insufficient funds',
  rounds_to_zero: 'Skipped · Rounds down to zero',
  recipient_required: 'Skipped · Test payout details required'
}
const payoutLabels = { queued: 'Pending', pending: 'Pending', succeeded: 'Successful',
  failed: 'Failed · funds released', reversed: 'Failed · funds released' }

export function ApiRunNow() {
  const remote = useApiCollection(walletApiMode, splitRunApi.listSalaryCredits)
  const verification = useVerification()
  const [params] = useSearchParams()
  const [cycle, setCycle] = useState(() => {
    const value = params.get('cycle') ?? ''
    return /^\d{4}-\d{2}$/.test(value) ? value + '-01' : value
  })
  const [result, setResult] = useState(null)
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const selectedCycle = cycle || remote.items?.find(item => !item.reversed && !item.run_id)?.pay_cycle || remote.items?.[0]?.pay_cycle || ''
  const credit = remote.items?.find(item => item.pay_cycle === selectedCycle)
  async function submit(event) {
    event.preventDefault()
    if (!credit || loading || (credit.reversed && !credit.run_id)) return
    setError('')
    setResult(null)
    setLoading(true)
    try {
      if (!credit.run_id && !preview) {
        setPreview(await splitRunApi.preview(credit.pay_cycle))
        return
      }
      setCycle(credit.pay_cycle)
      setResult(credit.run_id ? await splitRunApi.read(credit.run_id) : await splitRunApi.run(credit.pay_cycle, preview.preview_id))
      setPreview(null)
      remote.retry()
    } catch (cause) {
      setError(cause.message)
      if (cause.status === 409) {
        setPreview(null)
        remote.retry()
      }
    } finally {
      setLoading(false)
    }
  }
  async function refreshPayouts() {
    setError('')
    setLoading(true)
    try {
      setResult(await splitRunApi.reconcile(result.id))
    } catch (cause) {
      setError(cause.message)
    } finally {
      setLoading(false)
    }
  }
  if (!walletApiMode) return <DemoRunSplit/>
  return <div className="page"><PageTitle title="Run Now"/><Link className="back" to="/rules"><ArrowLeft size={17}/> Split Rules</Link>
    <section className="panel form-panel"><h2>Run a Confirmed Salary Split</h2><p className="muted">Confirmed salary credits fund wallet allocations and eligible beneficiary outcomes.</p>
      {!remote.items ? <ApiCollectionStatus result={remote} label="confirmed salary credits"/> :
      remote.items.length === 0 ? <Empty title="No confirmed salary credits"><Link to="/rules/run">Preview a split</Link> with a hypothetical salary.</Empty> :
        <form onSubmit={submit}>
          <label>Confirmed pay cycle<select required disabled={loading} value={credit ? selectedCycle : ''} onChange={event => { setCycle(event.target.value); setResult(null); setPreview(null); setError('') }}>
            <option value="" disabled>Choose a pay cycle</option>
            {remote.items.map(item => <option key={item.pay_cycle} value={item.pay_cycle}>{item.pay_cycle.slice(0, 7)} · {money(item.salary_kobo / 100)}{item.reversed ? ' · Reversed' : item.run_id ? ' · Split recorded' : ''}</option>)}
          </select></label>
          {credit && !credit.run_id && verification.items && !verification.items.financially_eligible && <p><Link to="/verification">Verify your identity</Link> before running a split.</p>}
          {!credit && <p>No confirmed salary credit for the selected pay cycle.</p>}
          {credit?.reversed && <p>The salary credit for this pay cycle has been reversed.</p>}
          {credit?.run_id && <p>This pay cycle already has a split. Choose an unsplit pay cycle to use Run Now.</p>}
          {credit?.split_error && <p role="alert">The automatic split needs attention. {credit.split_error}</p>}
          {preview && <section aria-label="Review split allocations"><h3>Review allocations</h3>
            {preview.allocations.map(row => <div className="between" key={row.rule_id}><span>{row.name} · Priority {row.priority}
              {row.skip_reason && <small>{outcomeLabels[row.skip_reason]} · Requested {money(row.requested_kobo / 100)} · Available {money(row.available_kobo / 100)}</small>}</span><strong>{money(row.projected_kobo / 100)}</strong></div>)}
            <div className="between"><span>Remaining salary</span><strong>{money(preview.remaining_kobo / 100)}</strong></div>
            <button type="button" onClick={() => setPreview(null)}>Change selection</button>
          </section>}
          {error && <p className="error" role="alert">{error}</p>}
          <button className="primary" disabled={!credit || loading || Boolean(result) || (!credit.run_id && (credit.reversed || !verification.items?.financially_eligible))}>{loading ? 'Loading…' : credit?.run_id ? 'View Run' : preview ? 'Confirm Split' : 'Review Split'}</button>
        </form>}
      {result && <SplitResult result={result}/>}
      {result?.outcomes.some(row => row.payout_status) && <button disabled={loading} onClick={refreshPayouts}>Check Payout Status</button>}
      {result && <Link className="button" to="/transactions">View Transaction History</Link>}
    </section>
  </div>
}

const splitTimestamp = new Intl.DateTimeFormat('en-NG', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Lagos' })

function SplitHistory() {
  const history = useApiCollection(true, splitRunApi.list)
  return <section className="panel form-panel split-history">
    <h2>Split History</h2>
    {!history.items ? <ApiCollectionStatus result={history} label="split history"/> :
      !history.items.length ? <Empty title="No splits yet">Confirmed split executions appear here.</Empty> :
      <div className="table-wrap"><table>
        <thead><tr>{['Execution', 'Salary', 'Wallets', 'Beneficiaries transferred', 'Remaining salary', 'Status'].map(label => <th key={label}>{label}</th>)}</tr></thead>
        <tbody>{history.items.map(run => <tr key={run.id}>
          <td><Link to={'/rules/history/' + run.id}>{splitTimestamp.format(new Date(run.executed_at))}</Link> · {run.trigger}</td>
          <td>{money(run.salary_kobo / 100)}</td><td>{money(run.wallet_posted_kobo / 100)}</td>
          <td>{money(run.beneficiary_transferred_kobo / 100)}</td><td>{money(run.salary_unallocated_kobo / 100)}</td>
          <td><Status>{run.overall_status}</Status></td>
        </tr>)}</tbody>
      </table></div>}
  </section>
}

export function SplitRunDetail() {
  const { id } = useParams()
  const load = useCallback(signal => splitRunApi.read(id, signal), [id])
  const result = useApiCollection(walletApiMode, load)
  return <div className="page"><PageTitle title="Split Execution"/><Link className="back" to="/rules"><ArrowLeft size={17}/> Split Rules</Link>
    <section className="panel form-panel">{result.items ? <SplitResult result={result.items}/> :
      <ApiCollectionStatus result={result} label="split execution"/>}</section>
  </div>
}

function SplitResult({ result }) {
  return <dl aria-label="Split results">
    <div className="between"><dt>{result.trigger === 'automatic' ? 'Automatic Split' : 'Manual Split'} · {splitTimestamp.format(new Date(result.executed_at))}</dt><dd><Status>{result.overall_status}</Status></dd></div>
    <div className="between"><dt>{result.simulated ? 'Simulated Salary Credit' : 'Confirmed Salary'}</dt><dd>{money(result.salary_kobo / 100)}</dd></div>
    {result.outcomes.map(row => <div className="between" key={row.rule_id}><dt>
      <Link to={'/transactions/' + row.transaction_id}>{row.rule_name}</Link>
      <small>{row.destination_name ?? row.destination_type} · Priority {row.priority}</small>
      <small>{payoutLabels[row.payout_status] ?? (row.reversed ? 'Reversed' : outcomeLabels[row.skip_reason ?? row.status])}
        {' · Requested ' + money(row.requested_kobo / 100)}
        {row.skip_reason === 'insufficient_funds' && row.available_kobo != null && ' · Available ' + money(row.available_kobo / 100)}</small>
      {row.payout_reference && <small>{row.payout_reference}</small>}
    </dt><dd>{money(!row.reversed && (row.status === 'wallet_posted' || row.payout_status === 'succeeded') ? row.allocated_kobo / 100 : 0)}</dd></div>)}
    <div className="between"><dt>Wallet Postings</dt><dd>{money(result.wallet_posted_kobo / 100)}</dd></div>
    <div className="between"><dt>Beneficiaries Transferred</dt><dd>{money(result.beneficiary_transferred_kobo / 100)}</dd></div>
    <div className="between"><dt>Unallocated Salary</dt><dd><strong>{money(result.salary_unallocated_kobo / 100)}</strong></dd></div>
  </dl>
}
