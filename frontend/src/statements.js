const statementTimeZone = 'Africa/Lagos'
const dayFormat = new Intl.DateTimeFormat('en-CA', { timeZone: statementTimeZone, year: 'numeric', month: '2-digit', day: '2-digit' })
const amountFormat = new Intl.NumberFormat('en-NG', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

export function statementDay(value) {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const parts = Object.fromEntries(dayFormat.formatToParts(new Date(value)).map(({ type, value }) => [type, value]))
  return [parts.year, parts.month, parts.day].join('-')
}

export function statementRows(rows, testLedger, from = '', to = '') {
  return rows.map(row => ({
    reference: row.reference ?? row.id,
    name: row.name,
    source: row.sourceName ?? '',
    destination: row.destinationName ?? row.name,
    ruleReference: row.ruleId ?? '',
    providerReference: row.providerReference ?? '',
    date: statementDay(row.date),
    status: row.status,
    currency: 'NGN',
    amount: Number(row.amount).toFixed(2)
  })).filter(row => (!from || row.date >= from) && (!to || row.date <= to))
}

export function statementCsv(rows) {
  const escape = value => {
    const text = String(value)
    const safe = /^[=+@\-\s]/.test(text) ? "'" + text : text
    return '"' + safe.replaceAll('"', '""') + '"'
  }
  const total = rows.reduce((sum, row) => sum + Math.round(Number(row.amount) * 100), 0)
  return ['Date,Reference,Description,Source,Destination,Rule reference,Provider reference,Amount,Currency,Status', ...rows.map(row =>
    [row.date, row.reference, row.name, row.source, row.destination, row.ruleReference, row.providerReference, row.amount, row.currency, row.status].map(escape).join(',')
  ), [escape('Total'), '', '', '', '', '', '', escape((total / 100).toFixed(2)), escape('NGN'), ''].join(',')].join('\r\n')
}

export function downloadDocument(blob, filename) {
  const href = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = href
  anchor.download = filename
  anchor.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}

async function createTransactionPdf() {
  const [{ jsPDF }, fontResponse] = await Promise.all([import('jspdf'), fetch(statementFontUrl)])
  if (!fontResponse.ok) throw new Error('The document font could not be loaded.')
  const font = new Uint8Array(await fontResponse.arrayBuffer())
  const pdf = new jsPDF({ unit: 'mm', format: 'a4' })
  pdf.addFileToVFS('StatementSans.ttf', btoa(Array.from(font, byte => String.fromCharCode(byte)).join('')))
  pdf.addFont('StatementSans.ttf', 'StatementSans', 'normal')
  return pdf
}

export async function receiptPdf({ amount, status, details, note }) {
  const pdf = await createTransactionPdf()
  pdf.setTextColor('#15223c')
  pdf.setFont('helvetica', 'bold').setFontSize(19)
  pdf.text('PaySplit transaction receipt', 16, 21)
  pdf.setFillColor('#eef3fa')
  pdf.roundedRect(16, 30, 178, 29, 2, 2, 'F')
  pdf.setFont('StatementSans', 'normal').setFontSize(17)
  pdf.text(amount, 21, 42)
  pdf.setFont('helvetica', 'bold').setFontSize(12)
  pdf.text('Status: ' + status, 21, 52)

  let y = 73
  for (const [label, value] of details) {
    pdf.setFont('helvetica', 'bold').setFontSize(10)
    pdf.text(label, 16, y)
    pdf.setFont('StatementSans', 'normal')
    const lines = pdf.splitTextToSize(String(value).normalize('NFC'), 119)
    pdf.text(lines, 75, y)
    y += Math.max(lines.length * 5, 9)
  }
  if (note) {
    pdf.setFont('StatementSans', 'normal')
    pdf.text(pdf.splitTextToSize(note.normalize('NFC'), 178), 16, y + 4)
  }
  return pdf.output('blob')
}

export async function statementPdf(rows, { testLedger, from, to }) {
  const pdf = await createTransactionPdf()
  const columns = [
    { label: 'Reference', x: 14, width: 46 },
    { label: 'Description / destination', x: 62, width: 43 },
    { label: 'Date', x: 107, width: 24 },
    { label: 'Status', x: 133, width: 32 },
    { label: 'Amount (NGN)', x: 196, width: 30, align: 'right' }
  ]
  let y
  function header() {
    pdf.setTextColor('#15223c')
    pdf.setFont('helvetica', 'bold').setFontSize(19)
    pdf.text('PaySplit transaction statement', 14, 19)
    pdf.setFont('helvetica', 'normal').setFontSize(10)
    const range = !from && !to ? 'All dates' : [from || 'Earliest', to || 'Latest'].join(' to ')
    pdf.text(range + '  |  NGN  |  Africa/Lagos', 14, 27)
    pdf.setFillColor('#eef3fa')
    pdf.rect(12, 33, 186, 9, 'F')
    pdf.setFont('helvetica', 'bold').setFontSize(9)
    for (const column of columns) pdf.text(column.label, column.x, 39, { align: column.align })
    pdf.setFont('StatementSans', 'normal')
    y = 47
  }
  header()
  for (const row of rows) {
    const description = [row.name, row.source && 'From ' + row.source, row.destination && 'To ' + row.destination,
      row.ruleReference && 'Rule ' + row.ruleReference,
      row.providerReference && 'Provider ' + row.providerReference].filter(Boolean).join(' · ')
    const values = [row.reference, description, row.date, row.status, amountFormat.format(Number(row.amount))]
    const cells = columns.map((column, index) => pdf.splitTextToSize(values[index].normalize('NFC'), column.width))
    const height = Math.max(...cells.map(cell => cell.length)) * 4 + 3
    if (y + height > 281) {
      pdf.addPage()
      header()
    }
    cells.forEach((cell, index) => pdf.text(cell, columns[index].x, y, { align: columns[index].align, lineHeightFactor: 1.25 }))
    y += height
    pdf.setDrawColor('#e2e8f0')
    pdf.line(12, y - 3, 198, y - 3)
  }
  if (y > 274) {
    pdf.addPage()
    header()
  }
  const total = rows.reduce((sum, row) => sum + Math.round(Number(row.amount) * 100), 0)
  pdf.setFont('helvetica', 'bold').setFontSize(10)
  pdf.text('Total', 14, y + 3)
  pdf.text(amountFormat.format(total / 100) + ' NGN', 196, y + 3, { align: 'right' })
  const pages = pdf.getNumberOfPages()
  for (let page = 1; page <= pages; page += 1) {
    pdf.setPage(page)
    pdf.setFont('helvetica', 'normal').setFontSize(9)
    pdf.text('Page ' + page + ' of ' + pages, 196, 289, { align: 'right' })
  }
  return pdf.output('blob')
}
import statementFontUrl from './assets/statement-dejavu-sans.ttf?url'
