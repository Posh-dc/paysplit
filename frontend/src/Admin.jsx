import { useCallback, useState } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Bell, ChevronLeft, ChevronRight, CircleUserRound, Eye, Search } from 'lucide-react'
import { account, activePlan, adminSalaryPayments, adminUsers as users, chartMonths, dateLabel, initialState, mask, money } from './demo.js'
import { Brand, Dialog, Empty, Next, PageTitle, Status, useCustomerSession, useDemo } from './shared.jsx'
import { BeneficiaryTable, WalletCards } from './Destinations.jsx'
import { monthlyAllocations, RulesTable } from './Rules.jsx'
import { useApiCollection } from './useApiWallets.js'
import { usePasswordChange } from './usePasswordChange.js'
import { lagosMonth } from './payday.js'
import demoAvatar from './assets/profile-demo-desktop.jpg'
import { adminApi, targetKobo, walletApiMode, walletAuth } from './walletApi.js'

const adminState = initialState
const personPath = '/admin/users/'
const matchText = (value, query) => String(value ?? '').toLowerCase().includes(query.trim().toLowerCase())
const dayOrdinal = day => day + (day % 100 >= 11 && day % 100 <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[day % 10] ?? 'th'))
function demoUsers(state) {
  return users.map(user => ({
    ...user, email: user.name.toLowerCase().replaceAll(' ', '.') + '@example.test',
    expected_payday: 25, salary_bank_name: account.bank, salary_account_last_four: account.lastFour,
    status: state.adminReviews?.[user.id] ?? user.status,
  }))
}
function AdminStatus({ result, label }) {
  if (result.loading) return <p role="status">Loading {label}…</p>
  return <div className="empty"><p role="alert">{result.error?.message ?? 'Sign in to view ' + label + '.'}</p>
    {result.signIn ? <Link to="/admin/signin">Admin sign-in</Link> :
      result.error?.status !== 403 && result.error?.status !== 404 && <button onClick={result.retry}>Try again</button>}</div>
}
export function RequireAdmin() {
  const { state } = useDemo()
  const { pathname, search } = useLocation()
  const access = useApiCollection(walletApiMode, adminApi.session)
  if (!walletApiMode) return state.adminSignedIn ? <AdminLayout/> : <Navigate to="/admin/signin" replace/>
  if (access.signIn) return <Navigate to="/admin/signin" state={{ next: pathname + search }} replace/>
  return access.items ? <AdminLayout/> : <main className="page"><AdminStatus result={access} label="administrator access"/>
    {access.error?.status === 403 && <Link to="/admin/signin">Sign in with an administrator account</Link>}</main>
}

export function AdminLayout() {
  const [notifications, setNotifications] = useState(false)
  const { user } = useCustomerSession()
  const name = walletApiMode ? user?.user_metadata?.full_name || 'Admin' : sessionStorage.getItem('paysplit-admin-name') ?? 'Marcus Vance'
  return <><a className="skip" href="#content">Skip to content</a><header className="topbar admin-topbar"><Brand to="/admin"/><nav aria-label="Admin navigation"><NavLink to="/admin" end>Overview</NavLink><NavLink to="/admin/users">Manage Users</NavLink><NavLink to="/admin/settings">Settings</NavLink></nav><div className="actions admin-actions"><Link to="/admin/users?search=1" className="icon-button admin-search" aria-label="Search employees"><Search size={19}/></Link><button className="icon-button" aria-label="Admin notifications" onClick={() => setNotifications(true)}><Bell size={19}/></button><Link className="icon-button profile-link" to="/admin/settings"><CircleUserRound size={19}/> {name.split(' ')[0]}</Link></div></header><main id="content"><Outlet/></main>
    {notifications && <Dialog title="Admin Notifications" onClose={() => setNotifications(false)}><p>{walletApiMode ? 'View users with pending identity verification.' : 'Review pending requests in the demo user list.'}</p><Link className="button primary" to="/admin/users?status=Pending" onClick={() => setNotifications(false)}>View Pending Users <Next/></Link></Dialog>}
  </>
}
function Metrics({ items }) {
  return <div className="admin-metrics">{items.map(([label, value, note, to]) => to ? <Link to={to} className="metric" key={label}><span>{label}<Next/></span><strong>{value}</strong><small>{note}</small></Link> : <div className="metric" key={label}><span>{label}</span><strong>{value}</strong><small>{note}</small></div>)}</div>
}
function EmployeeIdentity({ user }) {
  return <span className="employee-identity"><span>{user.name}</span><small>{user.email || '—'}</small></span>
}

function UserTable({ items, compact = false, onPay }) {
  return items.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label="Employees"><table>
    <thead><tr><th>Employee</th>{!compact && <th>Country</th>}<th>{compact ? 'Joined' : 'Date Joined'}</th>
      <th>{compact ? 'Verification' : 'KYC Verification'}</th>
      {compact ? <th>Status</th> : <><th>Salary Account</th><th>Total Amount paid</th><th>Pay date</th><th>Salary Amount</th></>}
      <th>Action</th></tr></thead>
    <tbody>{items.map(user => <tr key={user.id}>
      <td><EmployeeIdentity user={user}/></td>
      {!compact && <td>{walletApiMode ? '—' : 'Nigeria'}</td>}
      <td>{dateLabel(user.joined)}</td>
      <td><Status>{user.status}</Status></td>
      {compact ? <td><Status>{user.status === 'Verified' ? 'Active' : user.status}</Status></td> : <>
        <td><span className="employee-identity"><span>{user.salary_bank_name ?? '—'}</span>{user.salary_account_last_four && <small>{mask(user.salary_account_last_four)} NGN</small>}</span></td>
        <td>{money((user.total_salary_kobo ?? 0) / 100)}</td>
        <td>{user.expected_payday ? dayOrdinal(user.expected_payday) : '—'}</td>
        <td>{(user.expectedSalary ?? user.salary) == null ? '—' : money(user.expectedSalary ?? user.salary)}</td>
      </>}
      <td><div className="actions admin-row-actions">
        {!compact && user.salary_paid_for_cycle ? <span className="salary-paid">Paid</span> :
          !compact && walletApiMode && (user.salary_checkout_enabled
            ? <button type="button" className="primary" onClick={() => onPay(user)}>Pay salary</button>
            : <small>{user.salary_checkout_reason}</small>)}
        <Link className="icon-button bare" to={personPath + user.id} aria-label={'View details for ' + user.name}><Eye size={17}/></Link>
      </div></td>
    </tr>)}</tbody></table></div> : <Empty title="No matching users">Change the status filter or search term.</Empty>
}

function RecentSalaryPayments({ rows, users }) {
  const employees = new Map(users?.map(user => [user.id, user]))
  return rows.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label="Recent salary payment"><table>
    <thead><tr><th>Employee</th><th>Pay ID</th><th>Status</th><th>Amount</th><th>Action</th></tr></thead>
    <tbody>{rows.slice(0, 7).map(row => {
      const user = employees.get(row.owner_id)
      return <tr key={row.reference}><td><EmployeeIdentity user={user ?? row}/></td><td>{row.reference}</td>
        <td><Status>{row.status === 'failed' ? 'Failed' : row.status === 'pending' ? 'Pending' : 'Successful'}</Status></td>
        <td className="blue">{money(row.amount_kobo / 100)}</td>
        <td>{user && <Link className="icon-button bare" to={personPath + user.id} aria-label={'View payment for ' + user.name}><Eye size={17}/></Link>}</td></tr>
    })}</tbody>
  </table></div> : <Empty title="No salary payments"/>
}

function PayInsTable({ rows, employees, currentEmployee }) {
  const [selected, setSelected] = useState(null)
  if (!rows.length) return <Empty title="No salary pay-ins">Confirmed payments will appear here.</Empty>
  const employeeFor = row => currentEmployee ?? employees.get(row.owner_id)
  return <><div className="table-wrap" tabIndex={0} role="region" aria-label="Salary pay-ins"><table>
    <thead><tr>{!currentEmployee && <th>Employee</th>}<th>Cycle</th><th>Amount</th><th>Payment Reference</th><th>Credit Status</th><th>Split Status</th><th>Action</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.id}>
      {!currentEmployee && <td>{employeeFor(row) ? <Link to={personPath + row.owner_id + '?tab=payins'}><EmployeeIdentity user={employeeFor(row)}/></Link> : '—'}</td>}
      <td>{row.pay_cycle.slice(0, 7)}</td><td>{money(row.amount_kobo / 100)}</td><td><code>{row.reference}</code></td>
      <td><Status>{row.reversed ? 'Reversed' : 'Confirmed'}</Status></td>
      <td><Status>{row.reversed ? 'Reversed' : row.run?.overall_status ?? (row.run_error ? 'Needs attention' : 'Not run')}</Status></td>
      <td><button type="button" className="button" onClick={() => setSelected(row)}>View details</button></td>
    </tr>)}</tbody>
  </table></div>{selected && <Dialog title="Salary pay-in details" className="sheet-dialog" onClose={() => setSelected(null)}>
    <dl>{[
      ['Employee', employeeFor(selected)?.name],
      ['Payment reference', selected.reference],
      ['Provider transaction ID', selected.provider_transaction_id],
      ['Amount', money(selected.amount_kobo / 100)],
      ['Recorded', dateLabel(selected.posted_at)],
      ['Recorded by', selected.recorded_by],
      ['Credit status', selected.reversed ? 'Reversed' : 'Confirmed']
    ].filter(([, value]) => value).map(([label, value]) => <div key={label} className="between"><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {selected.run ? <section><h3>Split outcome</h3><Status>{selected.run.overall_status}</Status>
      <dl>{selected.run.outcomes.map(outcome => <div className="between" key={outcome.rule_id}>
        <dt>{outcome.rule_name}<small>{outcome.destination_name ?? outcome.destination_type} · Priority {outcome.priority}</small></dt>
        <dd>{money(outcome.allocated_kobo / 100)} of {money(outcome.requested_kobo / 100)}
          <small>{outcome.reversed ? 'Reversed' : outcome.payout_status === 'succeeded' || outcome.status === 'wallet_posted' ? 'Successful'
            : outcome.skip_reason ? 'Skipped · ' + outcome.skip_reason.replaceAll('_', ' ') : outcome.payout_status ? outcome.payout_status : 'Pending'}</small></dd>
      </div>)}
      <div className="between"><dt>Unallocated salary</dt><dd>{money(selected.run.salary_unallocated_kobo / 100)}</dd></div></dl>
    </section> : <p>{selected.run_error || 'No split has been recorded.'}</p>}
  </Dialog>}</>
}
function AdminLedger({ rows, title }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All')
  const [page, setPage] = useState(1)
  const filters = title === 'All Wallet Activity' ? ['All', 'Money in', 'Money out'] : ['All', 'Wallet', 'Beneficiary']
  const visible = rows.filter(row => [row.id, row.name, row.category, row.status].some(value => matchText(value, query)) &&
    (filter === 'All' || (filter === 'Money in' && row.walletDirection === 'in') || (filter === 'Money out' && row.walletDirection === 'out') || row.category === filter))
  const pageCount = Math.max(1, Math.ceil(visible.length / 10))
  const currentPage = Math.min(page, pageCount)
  const currentRows = visible.slice((currentPage - 1) * 10, currentPage * 10)
  return <div className="panel admin-panel-frame"><section className="panel admin-inner-panel">
    <div className="between panel-heading"><h2>{title}</h2><div className="actions">
      <label className="search"><Search size={17}/><input type="search" placeholder="Search" aria-label={'Search ' + title.toLowerCase()} value={query} onChange={event => { setQuery(event.target.value); setPage(1) }}/></label>
      <div className="segments" aria-label="Activity filter">{filters.map(value =>
        <button key={value} type="button" aria-pressed={filter === value} onClick={() => { setFilter(value); setPage(1) }}>{value}</button>)}</div>
    </div></div>
    {visible.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label={title}><table>
      <thead><tr><th>Reference</th><th>Destination</th><th>Category</th><th>Date</th><th>Status</th><th>Amount</th></tr></thead>
      <tbody>{currentRows.map(row => <tr key={row.id}><td>{row.id}</td><td>{row.name}</td><td>{row.category ?? '—'}</td>
        <td>{row.date ? dateLabel(row.date) : '—'}</td><td><Status>{row.status}</Status></td><td className="blue">{money(row.amount)}</td></tr>)}</tbody>
    </table></div> : <Empty title="No matching activity"/>}
    <div className="panel-footer between"><span>Showing {currentRows.length} of {visible.length} activity entries</span>{pageCount > 1 &&
      <nav className="actions" aria-label="Activity pages"><button className="icon-button" aria-label="Previous page" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={16}/></button>
        <span>{currentPage} / {pageCount}</span><button className="icon-button" aria-label="Next page" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}><ChevronRight size={16}/></button></nav>}
    </div>
  </section></div>
}

function AdminSplitRules({ rules, destinations, allocations }) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('All')
  const visible = rules.filter(rule => (filter === 'All' || rule.active === (filter === 'Active')) &&
    [rule.name, destinations.find(item => item.id === rule.destinationId)?.name].some(value => matchText(value, query)))
  return <div className="panel admin-panel-frame"><section className="panel admin-inner-panel">
    <div className="between panel-heading"><h2>All Split Rules</h2><div className="actions">
      <label className="search"><Search size={17}/><input type="search" placeholder="Search" aria-label="Search employee split rules" value={query} onChange={event => setQuery(event.target.value)}/></label>
      <div className="segments" aria-label="Rule status">{['All', 'Active', 'Paused'].map(value =>
        <button key={value} type="button" aria-pressed={filter === value} onClick={() => setFilter(value)}>{value}</button>)}</div>
    </div></div>
    <RulesTable rules={visible} destinations={destinations} allocations={allocations} readOnly/>
    <div className="panel-footer">Showing {visible.length} of {rules.length} rules</div>
  </section></div>
}
function runRow(run, status) {
  return { id: run.id, name: 'Salary split · ' + dateLabel(run.pay_cycle), status: status ?? 'Recorded', date: run.created_at, category: 'Salary', amount: run.salary_kobo / 100 }
}
function PayInDialog({ id, user, accounts, rules, destinations, onClose }) {
  const [amount, setAmount] = useState(user.expectedSalary ?? user.salary ?? '')
  const [cycle, setCycle] = useState(lagosMonth)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const load = useCallback(signal => adminApi.user(id, signal), [id])
  const details = useApiCollection(!rules, load)
  const payeeAccounts = accounts ?? details.items?.salary_accounts
  const activeRules = (rules ?? details.items?.rules)?.filter(rule => rule.status === 'active')
  const payeeDestinations = destinations ?? [...(details.items?.wallets ?? []), ...(details.items?.beneficiaries ?? [])]
  async function submit(event) {
    event.preventDefault()
    if (submitting || !activeRules) return
    setError('')
    let amountKobo
    try {
      amountKobo = targetKobo(String(amount))
    } catch (cause) {
      setError(cause.message)
      return
    }
    setSubmitting(true)
    try {
      const payload = { amount_kobo: amountKobo, pay_cycle: cycle + '-01' }
      const payment = await adminApi.flutterwaveCheckout(id, payload)
      if (!payment.checkout_url) throw new Error('Flutterwave did not return a checkout link.')
      setResult(payment)
      window.location.assign(payment.checkout_url)
    } catch (cause) {
      setError(cause.status === 404 && cause.message === 'Not Found'
        ? 'The connected API does not expose Flutterwave checkout (HTTP 404).'
        : cause.message)
    } finally {
      setSubmitting(false)
    }
  }
  return <Dialog title="Pay salary" className="sheet-dialog" onClose={onClose}>
    <p className="muted">Open Flutterwave and select Bank Transfer. PaySplit verifies the transfer before recording salary.</p>
    <dl>
      <div className="between"><dt>Recipient</dt><dd>{user.name}</dd></div>
      <div className="between"><dt>Salary account</dt><dd>{payeeAccounts?.find(account => account.provider === 'flutterwave')?.shared ? 'Shared Flutterwave · ' : ''}{mask(user.salary_account_last_four)}</dd></div>
      <div className="between"><dt>PaySplit user</dt><dd><code>{id}</code></dd></div>
      <div className="between"><dt>Expected salary</dt><dd>{user.expectedSalary === null || user.expectedSalary === undefined ? 'Not set' : money(user.expectedSalary)}</dd></div>
    </dl>
    {activeRules ? <details open><summary>Active split rules</summary>
      {activeRules.length ? <RulesTable rules={activeRules} destinations={payeeDestinations} readOnly/>
        : <p>No active split rules.</p>}</details> : <AdminStatus result={details} label="employee salary setup"/>}
    {result?.checkout_url ? <section><h3>Checkout ready</h3><p>Reference {result.reference}</p>
      <a className="button primary" href={result.checkout_url}>Open Flutterwave checkout</a>
    </section> : <form onSubmit={submit}>
      <label>Recipient<input readOnly value={user.name}/></label>
      <label>Salary amount (₦)<input type="number" min=".01" max="1000000000" step=".01" required value={amount} onChange={event => setAmount(event.target.value)} disabled={submitting}/></label>
      <label>Salary cycle<input type="month" required value={cycle} onChange={event => setCycle(event.target.value)} disabled={submitting}/><small className="muted">Defaults to the current Africa/Lagos pay cycle.</small></label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions form-actions"><button type="button" onClick={onClose} disabled={submitting}>Cancel</button><button className="primary" disabled={submitting || !activeRules}>{submitting ? 'Please wait…' : 'Open Flutterwave'}</button></div>
    </form>}
  </Dialog>
}
function executionLedger(data) {
  const statuses = new Map(data.payins.filter(row => row.run_id).map(row => [row.run_id, row.run?.overall_status]))
  return data.executions.flatMap(run => [
    runRow(run, statuses.get(run.id)),
    ...data.outcomes.filter(row => row.run_id === run.id).flatMap(row => {
      const entry = {
        id: row.id, name: row.rule_name, destinationId: row.destination_id, date: run.created_at,
        category: row.destination_type === 'wallet' ? 'Wallet' : 'Beneficiary',
        walletDirection: row.status === 'wallet_posted' ? 'in' : null,
        status: row.payout_status === 'succeeded' ? 'Successful' : row.payout_status ? 'Payout ' + row.payout_status :
          ({ skipped: 'Failed', wallet_posted: 'Successful', beneficiary_simulated: 'Pending · Transfer not sent', beneficiary_queued: 'Pending' })[row.status],
        amount: row.allocated_kobo / 100
      }
      return row.reversal_id && entry.walletDirection === 'in' ? [entry, {
        ...entry, id: row.reversal_id, date: row.reversal_posted_at, walletDirection: 'out', status: 'Reversed', amount: -entry.amount
      }] : [entry]
    })
  ]).sort((first, second) => new Date(second.date) - new Date(first.date))
}
export function AdminOverview() {
  const { state } = useDemo()
  const { user } = useCustomerSession()
  const [userSearch, setUserSearch] = useState('')
  const [paymentSearch, setPaymentSearch] = useState('')
  const directory = useApiCollection(walletApiMode, adminApi.users)
  const history = useApiCollection(walletApiMode, adminApi.executions)
  const users = walletApiMode ? directory.items : demoUsers(state)
  const total = walletApiMode ? history.items?.total_salary_kobo / 100 : adminSalaryPayments.reduce((sum, row) => sum + (row.status === 'Successful' ? row.amount : 0), 0)
  const administrator = walletApiMode ? user?.user_metadata?.first_name ?? user?.user_metadata?.full_name?.split(' ')[0] : 'Marcus'
  const payments = walletApiMode ? history.items?.payins ?? [] : adminSalaryPayments.map(row => ({
    ...row, owner_id: users.find(item => item.name === row.name)?.id, reference: row.id, amount_kobo: row.amount * 100,
  }))
  const employees = new Map(users?.map(employee => [employee.id, employee]))
  const visiblePayments = payments.filter(row => {
    const employee = employees.get(row.owner_id)
    return [row.reference, employee?.name, employee?.email].some(value => matchText(value, paymentSearch))
  })
  const visibleUsers = users?.filter(employee => [employee.name, employee.email].some(value => matchText(value, userSearch)))
  const today = new Intl.DateTimeFormat('en-NG', { dateStyle: 'full' }).format(new Date())
  return <div className="page admin-overview-page"><PageTitle title={administrator ? 'Welcome, ' + administrator + '!' : 'Admin Overview'} description={today}/>
    {users ? <Metrics items={[
    ['Total Users', users.length, 'Enrolled Employees', '/admin/users'], ['Verified Users', users.filter(user => user.status === 'Verified').length, 'KYC verification rate', '/admin/users'],
    ['Unverified Users', users.filter(user => user.status !== 'Verified').length, 'Includes pending verification', '/admin/users'], [walletApiMode ? 'Total Salary Credited' : 'Total Salary Paid', Number.isFinite(total) ? money(total) : '—', walletApiMode ? 'Confirmed salary volume' : 'Demo salary volume', '/admin/users']
  ]}/> : <AdminStatus result={directory} label="users"/>}
    <div className="panel admin-overview admin-panel-frame">{visibleUsers && <section className="panel admin-inner-panel">
      <div className="between panel-heading"><h2>Recent Users</h2><label className="search"><Search size={17}/><input type="search" aria-label="Search recent users" placeholder="Search" value={userSearch} onChange={event => setUserSearch(event.target.value)}/></label></div>
      <UserTable items={visibleUsers.slice(0, 7)} compact/><div className="panel-footer"><Link to="/admin/users">View Full List <Next/></Link></div></section>}
      <section className="panel admin-inner-panel"><div className="between panel-heading"><h2>Recent Salary Payment</h2><label className="search"><Search size={17}/><input type="search" aria-label="Search salary payments" placeholder="Search" value={paymentSearch} onChange={event => setPaymentSearch(event.target.value)}/></label></div>
        {walletApiMode && !history.items ? <AdminStatus result={history} label="salary payments"/> :
          walletApiMode ? <PayInsTable rows={visiblePayments} employees={employees}/> : <RecentSalaryPayments users={users} rows={visiblePayments}/>}
        <div className="panel-footer"><Link to="/admin/users">Manage Users <Next/></Link></div>
      </section>
    </div></div>
}
export function AdminUsers() {
  const { state } = useDemo()
  const [params, setParams] = useSearchParams()
  const [query, setQuery] = useState('')
  const filter = params.get('status') ?? 'All'
  const [page, setPage] = useState(1)
  const [payee, setPayee] = useState(null)
  const directory = useApiCollection(walletApiMode, adminApi.users)
  const users = walletApiMode ? directory.items : demoUsers(state)
  if (!users) return <div className="page"><PageTitle title="Users"/><AdminStatus result={directory} label="users"/></div>
  const matches = users.filter(user => [user.name, user.email ?? '', user.id].some(value => value.toLowerCase().includes(query.trim().toLowerCase())) && (filter === 'All' || user.status === filter))
  const pageCount = Math.max(1, Math.ceil(matches.length / 10))
  const currentPage = Math.min(page, pageCount)
  const visible = matches.slice((currentPage - 1) * 10, currentPage * 10)
  return <div className="page"><PageTitle title="Users"/><p className="crumb"><Link to="/admin">Overview</Link> / Manage Users</p>
    <Metrics items={ [['Total Users', users.length, 'Enrolled Employees'], ['Verified Users', users.filter(user => user.status === 'Verified').length, 'Completed verification'], ['Pending Verification', users.filter(user => user.status === 'Pending').length, 'Pending review']] }/>
    <div className="panel admin-panel-frame"><section className="panel admin-inner-panel"><div className="between panel-heading"><h2>All Employees</h2><div className="actions"><label className="search"><Search size={17}/><span className="sr-only">Search employees</span><input autoFocus={params.has('search')} type="search" placeholder="Search" value={query} onChange={event => { setQuery(event.target.value); setPage(1) }}/></label><div className="segments" aria-label="Verification filter">{['All', 'Verified', 'Pending', 'Unverified'].map(value => <button key={value} aria-pressed={filter === value} onClick={() => { setParams(value === 'All' ? {} : { status: value }); setPage(1) }}>{value}</button>)}</div></div></div><UserTable items={visible} onPay={setPayee}/>
      <div className="panel-footer between"><span>Showing {visible.length} of {matches.length} employees</span>{pageCount > 1 &&
        <nav className="actions" aria-label="Employee pages"><button className="icon-button" aria-label="Previous page" disabled={currentPage === 1} onClick={() => setPage(currentPage - 1)}><ChevronLeft size={16}/></button>
          <span>{currentPage} / {pageCount}</span><button className="icon-button" aria-label="Next page" disabled={currentPage === pageCount} onClick={() => setPage(currentPage + 1)}><ChevronRight size={16}/></button></nav>}
      </div></section></div>
    {payee && <PayInDialog id={payee.id} user={payee} onClose={() => { setPayee(null); directory.retry() }}/>}
  </div>
}
export function AdminUser() {
  const { id } = useParams()
  const [params] = useSearchParams()
  const [tab, setTab] = useState(() => params.get('tab') === 'payins' ? 'Pay-ins' : 'Transactions')
  const [review, setReview] = useState(false)
  const [payInOpen, setPayInOpen] = useState(false)
  const [beneficiaryDetail, setBeneficiaryDetail] = useState(null)
  const { state, update } = useDemo()
  const load = useCallback(signal => adminApi.user(id, signal), [id])
  const result = useApiCollection(walletApiMode, load)
  const data = result.items
  if (walletApiMode && !data) return <div className="page"><PageTitle title="Users"/><AdminStatus result={result} label="user details"/>
    <Link to="/admin/users">Back to Manage Users</Link></div>
  const user = data?.user ?? demoUsers(state).find(item => item.id === id)
  if (!user) return <div className="page"><Empty title="User unavailable"><Link to="/admin/users">Back to Manage Users</Link></Empty></div>
  const sample = id === 'samuel'
  const wallets = data?.wallets ?? (sample ? adminState.destinations.filter(item => item.type === 'wallet') : [])
  const beneficiaries = data?.beneficiaries ?? (sample ? adminState.destinations.filter(item => item.type === 'beneficiary') : [])
  const ledger = data ? executionLedger(data) : sample ? adminState.ledger.map(row => ({
    ...row, category: wallets.some(wallet => wallet.id === row.destinationId) ? 'Wallet' : 'Beneficiary',
    walletDirection: row.status === 'Successful' && wallets.some(wallet => wallet.id === row.destinationId) ? 'in' : null,
  })) : []
  const rules = data?.rules ?? (sample ? activePlan(adminState) : [])
  const month = data ? lagosMonth() : chartMonths.at(-1).key
  const payCycles = new Map(data?.executions.map(run => [run.id, run.pay_cycle]))
  const allocations = data ? monthlyAllocations(data.outcomes.filter(row => row.rule_id && payCycles.has(row.run_id)).map(row => ({
    ruleId: row.rule_id, payCycle: payCycles.get(row.run_id), amount: row.allocated_kobo / 100,
    posted: !row.reversed && (row.status === 'wallet_posted' || row.payout_status === 'succeeded')
  })), month, true) : monthlyAllocations(sample ? adminState.ledger : [], month, false)
  return <div className="page"><PageTitle title="Users">{!walletApiMode && <button onClick={() => setReview(true)}>Review Demo KYC</button>}</PageTitle><p className="crumb"><Link to="/admin">Overview</Link> / <Link to="/admin/users">Manage Users</Link> / {user.name}</p>
    <section className="panel admin-person actions">
      {walletApiMode ? <CircleUserRound size={64}/> : <img className="admin-employee-avatar" src={demoAvatar} alt=""/>}<div><h2>{user.name} <Status>{user.status}</Status></h2>
        <div className="actions"><span>{user.email || '—'}</span><small className="muted">Joined {dateLabel(user.joined)}</small></div></div>
      {walletApiMode && <div><button className="primary" disabled={!user.salary_checkout_enabled} onClick={() => setPayInOpen(true)}>Pay salary</button>
        {!user.salary_checkout_enabled && <p className="muted">{user.salary_checkout_reason}</p>}</div>}
    </section>
    <Metrics items={ [['Active Wallet', wallets.length, walletApiMode ? 'Saved wallets' : 'Demo wallets'], ['Saved Beneficiaries', beneficiaries.length, walletApiMode ? 'Saved destinations' : 'Demo beneficiaries'], ['Active Split Rule', rules.filter(rule => rule.active).length, walletApiMode ? 'Active rules' : 'Demo rules'], ['Expected Salary Date', user.expected_payday ? dayOrdinal(user.expected_payday) + ' of month' : '—', 'Expected payday']] }/>
    <div className="segments admin-tabs" aria-label="User details">{['Transactions', 'Pay-ins', 'Split', 'Wallets', 'Beneficiary', 'Profile & Verification'].map(value => <button key={value} aria-pressed={tab === value} onClick={() => setTab(value)}>{value}</button>)}</div>
    {tab === 'Transactions' && <AdminLedger rows={ledger} title="Financial Activity"/>}
      {tab === 'Pay-ins' && <section className="panel"><div className="panel-heading"><h2>Salary Pay-ins</h2></div>
      <PayInsTable rows={data?.payins ?? []} currentEmployee={user}/>
    </section>}
    {tab === 'Split' && <AdminSplitRules rules={rules} destinations={data ? [...wallets, ...beneficiaries] : adminState.destinations} allocations={allocations}/>}
    {tab === 'Wallets' && <><section className="panel destination-panel">{wallets.length ? <WalletCards items={wallets} state={adminState} admin/> : <Empty title="No wallets">This user has no wallets.</Empty>}</section><AdminLedger title="All Wallet Activity" rows={ledger.filter(row => wallets.some(item => item.id === row.destinationId))}/></>}
    {tab === 'Beneficiary' && <section className="panel"><div className="panel-heading"><h2>All Beneficiary</h2></div><BeneficiaryTable items={beneficiaries} admin onView={setBeneficiaryDetail}/></section>}
    {beneficiaryDetail && <Dialog title="Beneficiary Details" className="sheet-dialog" onClose={() => setBeneficiaryDetail(null)}><p className="muted">{walletApiMode ? 'Read-only beneficiary details' : 'Demo beneficiary'}</p><dl>
      <div className="between"><dt>Recipient</dt><dd>{beneficiaryDetail.name}</dd></div><div className="between"><dt>Bank</dt><dd>{beneficiaryDetail.account?.bank ?? '—'}</dd></div><div className="between"><dt>Account Number</dt><dd>{beneficiaryDetail.account ? mask(beneficiaryDetail.account.lastFour) : '—'}</dd></div>
    </dl></Dialog>}
    {payInOpen && <PayInDialog id={id} user={user} accounts={data?.salary_accounts} rules={rules} destinations={[...wallets, ...beneficiaries]} onClose={() => { setPayInOpen(false); result.retry() }}/>}
    {review && <Dialog title="Review Demo Verification" onClose={() => setReview(false)}>
      <p>Set a fictional verification status for {user.name}.</p>
      <form onSubmit={event => { event.preventDefault(); const status = new FormData(event.currentTarget).get('status'); update(previous => ({ ...previous, adminReviews: { ...previous.adminReviews, [id]: status } })); setReview(false) }}>
        <label>Demo KYC Status<select name="status" defaultValue={user.status}>{['Pending', 'Verified', 'Unverified'].map(status => <option key={status}>{status}</option>)}</select></label><button className="primary">Save Demo Review</button>
      </form>
    </Dialog>}
    {tab === 'Profile & Verification' && <div className="panel admin-panel-frame admin-verification-grid">
      <div className="profile-side-panel">
        <h2>Account Details</h2>
        {data ? data.salary_accounts.length ? data.salary_accounts.map(item => <section key={item.provider} className="profile-card profile-account-card">
          <dl><div><dt>Account Number</dt><dd className="profile-account-number">{item.account_last_four ? mask(item.account_last_four) : '—'}</dd></div>
            {item.shared && <div><dt>Collection</dt><dd>Shared Flutterwave Test Mode</dd></div>}
            <div><dt>Bank Name</dt><dd>{item.bank_name || '—'}</dd></div>
            <div><dt>Account status</dt><dd><Status>{item.status === 'ready' ? 'Ready' : 'Failed'}</Status></dd></div></dl>
          </section>) : <p className="profile-card">No salary account provisioned.</p> :
          <section className="profile-card profile-account-card"><dl><div><dt>Account Number</dt><dd className="profile-account-number">{mask(account.lastFour)}</dd></div>
            <div><dt>Bank Name</dt><dd>{account.bank}</dd></div></dl></section>}
        <h2>Other Details</h2><section className="profile-card profile-account-card"><dl>
          <div><dt>Employee</dt><dd>{user.name}</dd></div>
          <div><dt>Email address</dt><dd>{user.email || '—'}</dd></div>
          <div><dt>Salary Amount</dt><dd>{(user.expectedSalary ?? user.salary) == null ? '—' : money(user.expectedSalary ?? user.salary)}</dd></div>
        </dl></section>
      </div>
      <div className="profile-main-panel"><h2>KYC Verification Checklist</h2>
        <section className="profile-card admin-verification-checks">
          {['Biometric Selfie', 'Identity Document'].map(label => <div key={label} className="between">
            <div><strong>{label}</strong>{data?.kyc_updated_at && <p className="muted">Submitted {dateLabel(data.kyc_updated_at)}</p>}</div>
            <Status>{data ? data.kyc_attempt_status === 'verified' ? 'Approved' :
              data.kyc_result === 'Verified' ? 'Unavailable' : data.kyc_result : user.status}</Status>
          </div>)}
          {data && <div className="between"><span>Financial eligibility</span><Status>{data.financially_eligible ? 'Eligible' : 'Ineligible'}</Status></div>}
        </section>
      </div>
    </div>}
  </div>
}
function ApiAdminSettings() {
  const passwordChange = usePasswordChange()
  const navigate = useNavigate()
  const profile = useApiCollection(true, adminApi.profile)
  const { user } = useCustomerSession()
  const [passwordSaving, setPasswordSaving] = useState(false)
  const [passwordStatus, setPasswordStatus] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const details = profile.items

  async function save(event) {
    event.preventDefault()
    if (saving) return
    const fields = new FormData(event.currentTarget)
    setSaving(true)
    setStatus('')
    setError('')
    try {
      await adminApi.updateProfile({
        first_name: fields.get('first_name').trim(),
        last_name: fields.get('last_name').trim(),
        phone: fields.get('phone').trim() || null
      })
      setStatus('Admin profile saved.')
      profile.retry()
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSaving(false)
    }
  }

  async function signOut() {
    setError('')
    try {
      const { error } = await walletAuth.auth.signOut({ scope: 'local' })
      if (error) throw error
      navigate('/admin/signin', { replace: true })
    } catch {
      setError('Could not sign out. Try again.')
    }
  }

  async function changePassword(event) {
    event.preventDefault()
    if (passwordSaving) return
    const form = event.currentTarget
    const fields = new FormData(form)
    setPasswordError('')
    setPasswordStatus('')
    if (fields.get('password') !== fields.get('confirmation')) {
      setPasswordError('The passwords must match.')
      return
    }
    setPasswordSaving(true)
    try {
      const saved = await passwordChange.changePassword({
        password: fields.get('password'), current_password: fields.get('current'), nonce: fields.get('nonce') || undefined
      })
      if (!saved) return
      form.reset()
      setPasswordStatus('Password updated.')
    } catch (cause) {
      setPasswordError(cause.message)
    } finally {
      setPasswordSaving(false)
    }
  }

  return <div className="page admin-settings-page"><PageTitle title="Setting"/><p className="crumb"><Link to="/admin">Dashboard</Link> / Setting</p>
    <div className="panel settings-grid">
      <aside className="profile-summary"><div className="actions"><CircleUserRound size={64}/><div>
        <h2>{[details?.first_name, details?.last_name].filter(Boolean).join(' ') || user?.user_metadata?.full_name || 'Admin'}</h2><small className="muted">Administrator</small></div></div>
        <dl><div className="between"><dt>Account ID</dt><dd>{user?.email ?? '—'}</dd></div>
          <div className="between"><dt>Created</dt><dd>{user?.created_at ? dateLabel(user.created_at) : '—'}</dd></div></dl>
        <button className="profile-photo-upload" onClick={signOut}>Sign Out</button>
      </aside>
      <div className="profile-main-panel"><h2>Personal details</h2><section className="profile-card">
        {details ? <form className="form-grid" onSubmit={save}>
          <div className="form-grid two"><label>First name<input name="first_name" maxLength={45} autoComplete="given-name" required defaultValue={details.first_name} disabled={saving}/></label>
            <label>Last name<input name="last_name" maxLength={45} autoComplete="family-name" required defaultValue={details.last_name} disabled={saving}/></label>
            <label>Email address<input type="email" value={user?.email ?? ''} readOnly/></label>
            <label>Phone Number<input name="phone" type="tel" autoComplete="tel" pattern="\+[1-9][0-9]{7,14}" maxLength={16} defaultValue={details.phone ?? ''} disabled={saving}/></label>
          </div>
          <div className="actions"><button className="button" disabled={saving}>{saving ? 'Saving…' : 'Save Profile'}</button></div>
        </form> : <AdminStatus result={profile} label="admin profile"/>}
        {status && <p role="status">{status}</p>}{error && <p role="alert">{error}</p>}
      </section>
      <h2>Security</h2><section className="profile-card">
        <form onSubmit={changePassword}>
          <h3>Password</h3>
          <label>Current Password<input name="current" type="password" required autoComplete="current-password" placeholder="Enter current password"/></label>
          <div className="form-grid two">
            <label>New Password<input name="password" type="password" required minLength={8} autoComplete="new-password" placeholder="Enter new password"/></label>
            <label>Confirm New Password<input name="confirmation" type="password" required minLength={8} autoComplete="new-password" placeholder="Re-enter new password"/></label>
          </div>
          {passwordChange.needsCode && <label>Verification code<input name="nonce" required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="one-time-code"/><small>Enter the code sent to your verified email or phone.</small></label>}
          <button className="button" disabled={passwordSaving}>Change password</button>
          {passwordStatus && <p role="status">{passwordStatus}</p>}{passwordError && <p role="alert" className="error">{passwordError}</p>}
        </form>
      </section></div>
    </div>
  </div>
}

export function AdminSettings() {
  return walletApiMode ? <ApiAdminSettings/> : <DemoAdminSettings/>
}

function DemoAdminSettings() {
  const { update } = useDemo()
  const navigate = useNavigate()
  const [name, setName] = useState(() => sessionStorage.getItem('paysplit-admin-name') ?? 'Marcus Vance')
  const [status, setStatus] = useState('')
  return <div className="page"><PageTitle title="Setting"/><p className="crumb"><Link to="/admin">Overview</Link> / Setting</p>
    <div className="panel settings-grid"><aside className="settings-section pale"><CircleUserRound size={39}/><h2>{name}</h2><p>Demo administrator</p><button onClick={() => { update(previous => ({ ...previous, adminSignedIn: false })); navigate('/admin/signin', { replace: true }) }}>Sign Out</button></aside><div>
      <form className="settings-section" onSubmit={event => { event.preventDefault(); if (!name.trim()) return setStatus('Enter a fictional display name.'); sessionStorage.setItem('paysplit-admin-name', name.trim()); setStatus('Demo admin profile saved.') }}><h2>Personal Details</h2><label>Display Name<input required maxLength={45} value={name} onChange={event => setName(event.target.value)}/></label><button className="primary">Save Profile</button></form>
      <form className="settings-section" onSubmit={event => { event.preventDefault(); const data = new FormData(event.currentTarget); if (data.get('password') !== data.get('confirm')) return setStatus('Demo passwords must match.'); event.currentTarget.reset(); setStatus('Demo password change simulated.') }}><h2>Security</h2><label>New Demo Password<input name="password" type="password" required minLength={8} autoComplete="new-password"/></label><label>Confirm Demo Password<input name="confirm" type="password" required minLength={8} autoComplete="new-password"/></label><button>Simulate Password Change</button></form><p role="status">{status}</p>
    </div></div>
  </div>
}
