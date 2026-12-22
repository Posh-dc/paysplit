import { useState } from 'react'
import { Link, Outlet, useLocation, useNavigate, useOutletContext, useParams, useSearchParams } from 'react-router-dom'
import { ArrowDownToLine, ArrowUpRight, Printer, Search, X } from 'lucide-react'
import { dateLabel, money } from './demo.js'
import { Dialog, Empty, Next, PageTitle, Status, useDemo } from './shared.jsx'
import { ApiCollectionStatus } from './Destinations.jsx'
import { useApiCollection } from './useApiWallets.js'
import { IllustratedEmpty } from './CustomerOverlays.jsx'
import { listTransactionHistory, walletApiMode } from './walletApi.js'
import { downloadDocument, receiptPdf, statementCsv, statementDay, statementPdf, statementRows } from './statements.js'
import backIcon from './assets/otp-back.svg'

const transactionTimestamp = new Intl.DateTimeFormat('en-NG', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Lagos'
})

function transactionDate(value) {
  return value.includes('T') ? transactionTimestamp.format(new Date(value)) : dateLabel(value)
}

function StatementDialog({ rows = [], testLedger, onClose }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [format, setFormat] = useState('csv')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const invalid = from && to && from > to
  const selected = invalid ? [] : statementRows(rows, testLedger, from, to)

  async function download(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const file = format === 'pdf' ? await statementPdf(selected, { testLedger, from, to }) :
        new Blob([statementCsv(selected)], { type: 'text/csv;charset=utf-8' })
      downloadDocument(file, 'paysplit-statement.' + format)
    } catch {
      setError('The statement could not be created. Please try again.')
    } finally {
      setBusy(false)
    }
  }

  return <Dialog title="Export Statement" onClose={onClose}>
    <form onSubmit={download} className="form-grid">
      <div className="form-grid two">
        <label>From date<input type="date" value={from} onChange={event => setFrom(event.target.value)}/></label>
        <label>To date<input type="date" value={to} onChange={event => setTo(event.target.value)}/></label>
      </div>
      <label>Format<select value={format} onChange={event => setFormat(event.target.value)}><option value="csv">CSV</option><option value="pdf">PDF</option></select></label>
      {invalid ? <p role="alert">The end date must be on or after the start date.</p> :
        <p className="muted" role="status">{selected.length ? selected.length + (selected.length === 1 ? ' transaction' : ' transactions') + ' · Africa/Lagos' : 'No transactions in this date range.'}</p>}
      {error && <p role="alert">{error}</p>}
      <div className="actions form-actions"><button className="primary" disabled={busy || !selected.length}><ArrowDownToLine size={16}/> {busy ? 'Preparing statement…' : 'Download statement'}</button></div>
    </form>
  </Dialog>
}

export function StatementExport({ rows, testLedger = false, children, ...props }) {
  const [open, setOpen] = useState(false)
  return <>
    <button {...props} onClick={() => setOpen(true)}>{children}</button>
    {open && <StatementDialog rows={rows} testLedger={testLedger} onClose={() => setOpen(false)}/>}
  </>
}

export function Ledger({ title, rows, compact = false, focusSearch = false, showReference = !compact, mobileExport, testLedger = false }) {
  const { state } = useDemo()
  const { pathname } = useLocation()
  const [query, setQuery] = useState('')
  const [type, setType] = useState('all')
  const [destinationFilter, setDestinationFilter] = useState('all')
  const [status, setStatus] = useState('all')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [page, setPage] = useState(1)
  const destinations = [...new Set(rows.map(row => row.destinationName).filter(Boolean))].sort()
  const matches = rows.map(row => ({
    ...row,
    destination: testLedger ? { type: row.destinationType, name: row.destinationName ?? row.name, category: { beneficiary: 'Beneficiary', wallet: 'Wallet', salary: 'Salary' }[row.destinationType] } :
      state.destinations.find(item => item.id === row.destinationId)
  })).filter(row =>
    (type === 'all' || row.destination?.type === type) &&
    (destinationFilter === 'all' || row.destinationName === destinationFilter) &&
    (status === 'all' || row.status === status) &&
    (!from || statementDay(row.date) >= from) && (!to || statementDay(row.date) <= to) &&
    [row.reference, row.id, row.name, row.sourceName, row.destinationName, row.ruleName,
      row.providerReference, row.destination?.name, row.destination?.category].some(value => value?.toLowerCase().includes(query.trim().toLowerCase()))
  )
  const limit = compact ? 3 : 10
  const pages = Math.max(1, Math.ceil(matches.length / limit))
  const current = Math.min(page, pages)
  const visible = matches.slice((current - 1) * limit, current * limit)
  const firstPage = Math.max(1, Math.min(current - 2, pages - 4))
  const pageNumbers = Array.from({ length: Math.min(5, pages) }, (_, index) => firstPage + index)
  return <section className="panel ledger">
    <div className="between panel-heading"><h2>{title}</h2><div className="actions toolbar">
      <label className="search"><Search size={17}/><span className="sr-only">Search {title}</span><input autoFocus={focusSearch} type="search" placeholder="Search" value={query} onChange={event => { setQuery(event.target.value); setPage(1) }}/></label>
      <div className="segments" aria-label="Destination filter">{[['all', compact ? 'All Transactions' : 'All'], ['wallet', 'Wallets'], ['beneficiary', 'Beneficiaries']].map(([value, label]) => <button key={value} aria-pressed={type === value} onClick={() => { setType(value); setPage(1) }}>{label}</button>)}</div>
      {!compact && destinations.length > 0 && <select aria-label="Specific destination" value={destinationFilter} onChange={event => { setDestinationFilter(event.target.value); setPage(1) }}><option value="all">All destinations</option>{destinations.map(name => <option key={name} value={name}>{name}</option>)}</select>}
      {!compact && <select aria-label="Status" value={status} onChange={event => { setStatus(event.target.value); setPage(1) }}><option value="all">All statuses</option>{['Successful', 'Pending', 'Failed'].map(value => <option key={value}>{value}</option>)}</select>}
      {!compact && <label>From<input type="date" value={from} onChange={event => { setFrom(event.target.value); setPage(1) }}/></label>}
      {!compact && <label>To<input type="date" min={from} value={to} onChange={event => { setTo(event.target.value); setPage(1) }}/></label>}
      {mobileExport && <button className="primary mobile-ledger-export" onClick={mobileExport}><ArrowDownToLine size={16}/> Export Statement</button>}
    </div></div>
    {visible.length ? <><div className="table-wrap" tabIndex={0} role="region" aria-label={title}><table><thead><tr>{showReference && <th>Reference</th>}<th>Destination / Rule</th><th>Source</th><th>Category</th><th>Date</th><th>Status</th><th>Amount</th><th><span className="sr-only">Details</span></th></tr></thead>
      <tbody>{visible.map(row => <tr key={row.id}>{showReference && <td>{row.reference ?? row.id}</td>}<td><span className="transaction-name"><ArrowUpRight size={17}/>{row.destination?.name ?? row.name}</span>{row.destination?.name && row.destination.name !== row.name && <small className="muted">{row.name}</small>}</td><td>{row.sourceName ?? '—'}</td><td><span className="tag">{row.destination?.category ?? 'Salary'}</span></td><td>{compact ? dateLabel(row.date) : transactionDate(row.date)}</td><td><Status>{row.status}</Status></td><td className="blue">{money(row.amount)}</td><td><Link className="icon-button bare" aria-label={'View receipt for transaction ' + row.id} to={'/transactions/' + row.id} state={{ fromHistory: pathname === '/transactions' }}><Next/></Link></td></tr>)}</tbody>
    </table></div><ul className="ledger-list" aria-label={title}>{visible.map(row => <li key={row.id}><Link aria-label={'View receipt for transaction ' + row.id} to={'/transactions/' + row.id} state={{ fromHistory: pathname === '/transactions' }}><ArrowUpRight size={19}/><span><strong>{row.destination?.name ?? row.name}</strong><small>{dateLabel(row.date)} · {row.destination?.category ?? 'Salary'}</small>{row.sourceName && <small>From {row.sourceName}</small>}</span><span><strong>{money(row.amount)}</strong><Status>{row.status}</Status></span></Link></li>)}</ul></> : <>
      {mobileExport && !rows.length && <IllustratedEmpty title="No Transaction Yet"/>}
      <Empty title={rows.length ? 'No matching transactions' : 'No transactions yet'}>{rows.length ? 'Try a different search or filter.' : 'Salary credits and split outcomes will appear here.'}</Empty>
    </>}
    <div className="between panel-footer"><span>{visible.length ? 'Showing ' + ((current - 1) * limit + 1) + '–' + ((current - 1) * limit + visible.length) + ' of ' + matches.length + ' entries' : '0 entries'}</span>
      {compact ? <Link to="/transactions">View Full Ledger <Next/></Link> : pages > 1 && <nav className="actions ledger-pagination" aria-label="Transaction pages">
        <button aria-label="Previous page" disabled={current === 1} onClick={() => setPage(current - 1)}>‹</button>
        {firstPage > 1 && <><button onClick={() => setPage(1)} aria-label="Page 1">1</button><span aria-hidden="true">…</span></>}
        {pageNumbers.map(number => <button key={number} aria-current={number === current ? 'page' : undefined}
          aria-label={'Page ' + number} onClick={() => setPage(number)}>{number}</button>)}
        {pageNumbers.at(-1) < pages && <><span aria-hidden="true">…</span><button onClick={() => setPage(pages)} aria-label={'Page ' + pages}>{pages}</button></>}
        <button aria-label="Next page" disabled={current === pages} onClick={() => setPage(current + 1)}>›</button>
      </nav>}
    </div>
  </section>
}
export function Transactions() {
  const { state } = useDemo()
  const [params] = useSearchParams()
  const remote = useApiCollection(walletApiMode, listTransactionHistory)
  const rows = walletApiMode ? remote.items : state.ledger
  const [exportOpen, setExportOpen] = useState(false)
  const openExport = () => setExportOpen(true)
  return <><div className={'page transactions-page' + (rows?.length === 0 ? ' empty-history-page' : '')}><PageTitle title={<><span className="transaction-desktop-title">Transactions</span><span className="transaction-mobile-title">History</span></>}>{rows && <button className="primary desktop-ledger-export" onClick={openExport}><ArrowDownToLine size={16}/> Export Statement</button>}</PageTitle>
    <p className="crumb"><Link to="/dashboard">Dashboard</Link> / Transactions</p>
    {rows ? <div className="transaction-ledger-frame"><Ledger title="Transaction & Splits History" rows={rows} focusSearch={params.has('search')} mobileExport={openExport} testLedger={walletApiMode}/></div> :
      <ApiCollectionStatus result={remote} label="transaction history"/>}
    {exportOpen && rows && <StatementDialog rows={rows} testLedger={walletApiMode} onClose={() => setExportOpen(false)}/>}
  </div><Outlet context={{ rows, remote }}/></>
}

export function TransactionReceipt() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { state: navigation } = useLocation()
  const { rows, remote } = useOutletContext()
  const returnTo = navigation?.returnTo
  const historyPath = typeof returnTo === 'string' && /^\/destinations(?:\/[^/?#]+){0,2}$/.test(returnTo) ? returnTo : '/transactions'

  function close() {
    if (navigation?.fromHistory) navigate(-1)
    else navigate(historyPath, { replace: true })
  }

  const row = rows?.find(item => item.id === id)
  return <Dialog key={id} title="Transaction Receipt" className="sheet-dialog transaction-sheet receipt-dialog" onClose={close} closeLabel="Cancel"
    closeIcon={<><X className="transaction-desktop-title" size={18} aria-hidden="true"/><img className="transaction-mobile-title" src={backIcon} alt=""/>Cancel</>}>
    {!rows ? <ApiCollectionStatus result={remote} label="transaction"/> : row ? <ReceiptContents row={row}/> :
      <Empty title="Transaction unavailable">This reference does not exist in your transaction history.</Empty>}
  </Dialog>
}

function ReceiptContents({ row }) {
  const { state } = useDemo()
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')
  const destination = walletApiMode ? null : state.destinations.find(item => item.id === row.destinationId)
  const type = row.destinationType ?? destination?.type
  const category = type === 'wallet' ? 'Wallet' : type === 'beneficiary' ? 'Beneficiary' : 'Salary'
  const amount = money(row.amount)
  const details = [
    ['Transaction Reference', row.reference ?? row.id],
    ['Description', row.name],
    ['Source', row.sourceName ?? '—'],
    ['Destination', row.destinationName ?? destination?.name ?? row.name],
    ['Destination Type', category],
    ['Timestamp', transactionDate(row.date)],
    ...(row.ruleName ? [['Split Rule', row.ruleName]] : []),
    ...(row.ruleId ? [['Split Rule Reference', row.ruleId]] : []),
    ...(row.providerReference ? [['Provider Reference', row.providerReference]] : [])
  ]

  async function exportReceipt() {
    setExporting(true)
    setError('')
    try {
      const file = await receiptPdf({ amount, status: row.status, details, note: row.note })
      downloadDocument(file, 'paysplit-receipt-' + row.id + '.pdf')
    } catch {
      setError('The receipt could not be exported. Please try again.')
    } finally {
      setExporting(false)
    }
  }

  return <section className="receipt">
    <div className="receipt-summary">
      <span className="receipt-amount-label">Transaction Amount</span>
      <span className="tag receipt-mobile-category">{destination?.category ?? category}</span>
      <strong className="amount">{amount}</strong><Status>{row.status}</Status>
    </div>
    <dl className="receipt-details">{details.map(([label, value]) =>
      <div key={label} className="between"><dt>{label}</dt><dd>{value}</dd></div>
    )}</dl>
    {row.note && <p className="muted receipt-note">{row.note}</p>}
    {error && <p className="error receipt-export-error" role="alert">{error}</p>}
    <div className="actions form-actions receipt-actions">
      <button type="button" onClick={() => window.print()}><Printer size={16}/> Print</button>
      <button type="button" className="primary" disabled={exporting} onClick={exportReceipt}><ArrowDownToLine size={16}/> {exporting ? 'Exporting…' : 'Export as PDF'}</button>
    </div>
  </section>
}
