export const salary = 600000
export const demoVerificationCode = '184269'
export const cycle = 'Dec 2026'
export const account = { name: 'Paul Clarke', bank: 'PaySplit Demo Bank', lastFour: '2345' }
export const money = value => new Intl.NumberFormat('en-NG', { style: 'currency', currency: 'NGN', minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(value)
export const dateLabel = value => new Intl.DateTimeFormat('en-NG', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(value))
export const mask = lastFour => '•••• ••' + lastFour
export const categories = ['Vacation', 'Emergency', 'Investment', 'Savings', 'Bills', 'Personal']
export const fictionalAccounts = [
  { id: 'rent', name: 'Ada Okafor', bank: 'Demo Lagos Bank', lastFour: '7821' },
  { id: 'family', name: 'Tunde Bello', bank: 'Demo Mainland Bank', lastFour: '1046' },
  { id: 'utilities', name: 'Mariam Yusuf', bank: 'Demo Coast Bank', lastFour: '2618' }
]
const wallets = [
  { id: 'trip', name: 'Dec Trip Fund', category: 'Vacation', target: 400000 },
  { id: 'buffer', name: 'Emergency Buffer', category: 'Emergency', target: 500000 },
  { id: 'wealth', name: 'Wealth Pocket', category: 'Investment', target: 300000 }
].map(item => ({ ...item, type: 'wallet' }))
const beneficiaries = [{ id: 'housing', name: 'House Rent', accountId: 'rent', category: 'Bills', type: 'beneficiary' }]
const rules = [
  { id: 'r1', name: 'Travel Savings', destinationId: 'trip', method: 'percentage', value: 10 },
  { id: 'r2', name: 'Emergency Savings', destinationId: 'buffer', method: 'fixed', value: 100000 },
  { id: 'r3', name: 'Monthly Investment', destinationId: 'wealth', method: 'fixed', value: 50000 },
  { id: 'r4', name: 'Monthly Rent', destinationId: 'housing', method: 'fixed', value: 200000 }
].map((item, index) => ({ ...item, priority: index + 1, active: true, createdAt: '2026-04-01T12:00:00Z' }))

const pastMonths = [
  ['Apr', '2026-04-25', 0, 65000, 0, 0], ['May', '2026-05-25', 45000, 0, 85000, 0],
  ['Jun', '2026-06-25', 65000, 35000, 80000, 90000], ['Jul', '2026-07-25', 30000, 20000, 65000, 0],
  ['Aug', '2026-08-25', 60000, 100000, 50000, 110000], ['Sep', '2026-09-25', 0, 0, 0, 160000],
  ['Oct', '2026-10-25', 60000, 100000, 90000, 0], ['Nov', '2026-11-25', 45000, 60000, 0, 200000]
]
export const chartMonths = [...pastMonths.map(([label, date]) => ({ label, key: date.slice(0, 7) })), { label: 'Dec', key: '2026-12' }]
const ledger = pastMonths.flatMap(([month, date, ...amounts]) => amounts.flatMap((amount, index) =>
  amount ? [{ id: 'PS-' + month.toUpperCase() + '-' + (index + 1), ruleId: rules[index].id, date, destinationId: rules[index].destinationId, name: rules[index].name, amount, status: 'Successful' }] : []
)).reverse()
ledger.unshift(
  { id: 'PS-1203', date: '2026-12-03', destinationId: 'housing', name: 'Monthly Rent', amount: 200000, status: 'Pending', note: 'Awaiting a demo bank response.' },
  { id: 'PS-1202', date: '2026-12-02', destinationId: 'wealth', name: 'Monthly Investment', amount: 50000, status: 'Failed', note: 'The demo destination was unavailable.' },
  { id: 'PS-1201', date: '2026-12-01', destinationId: 'buffer', name: 'Emergency Savings', amount: 100000, status: 'Skipped', note: 'The rule was paused during this example.' }
)
export const initialState = {
  destinations: [...wallets, ...beneficiaries], rules, ledger,
  profile: { name: account.name, verified: true, alerts: true }, signedIn: true
}
function customerSnapshot(state) {
  const { destinations, rules, ledger, profile, salaryInfo, salaryAccount, setupComplete, demoDevices } = state
  return { destinations, rules, ledger, profile, salaryInfo, salaryAccount, setupComplete, demoDevices }
}
export function demoSignup(state, name) {
  return {
    ...state, signedIn: true, customerKind: 'custom',
    sampleCustomer: state.customerKind === 'custom' ? state.sampleCustomer : customerSnapshot(state),
    destinations: [], rules: [], ledger: [],
    profile: { name, verified: false, alerts: true },
    salaryInfo: { employer: '', amount: 0, payday: 25 },
    salaryAccount: undefined, demoDevices: undefined, setupComplete: false
  }
}
export function switchToSample(state) {
  return state.customerKind === 'custom'
    ? { ...state, ...customerSnapshot(state.sampleCustomer ?? initialState), customCustomer: customerSnapshot(state), signedIn: true, customerKind: 'sample' }
    : { ...state, signedIn: true }
}
export function switchToCustom(state) {
  return state.customerKind !== 'custom' && state.customCustomer
    ? { ...state, ...customerSnapshot(state.customCustomer), sampleCustomer: customerSnapshot(state), signedIn: true, customerKind: 'custom' }
    : { ...state, signedIn: true }
}
export const salaryInfo = state => state.salaryInfo ?? { employer: 'Demo Lagos Studio', amount: salary, payday: 25 }
export const salaryEstimate = state => salaryInfo(state).amount
const storageKey = 'paysplit-demo-v1'
export const demoStore = {
  read() {
    try {
      const state = JSON.parse(localStorage.getItem(storageKey)) ?? initialState
      return sessionStorage.getItem('paysplit-admin-session') === 'active' ? { ...state, adminSignedIn: true } : state
    } catch { return initialState }
  },
  write(state) {
    try {
      const sessionOnly = state.adminSignedIn && state.rememberAdmin === false
      if (sessionOnly) sessionStorage.setItem('paysplit-admin-session', 'active')
      else sessionStorage.removeItem('paysplit-admin-session')
      localStorage.setItem(storageKey, JSON.stringify(sessionOnly ? { ...state, adminSignedIn: false } : state))
    } catch { /* Session still works in memory. */ }
  }
}
export const ruleAmount = (rule, estimate = salary) => rule.method === 'fixed' ? rule.value : Math.round(estimate * rule.value) / 100
export const walletBalance = (state, id) => state.ledger.reduce((total, row) => row.destinationId === id && row.status === 'Successful' ? total + row.amount : total, 0)
export const activePlan = state => state.rules.filter(rule => rule.active).sort((a, b) => a.priority - b.priority)
export const availableBalance = state => salaryEstimate(state) - state.ledger.reduce((total, row) => row.cycle === cycle && row.status === 'Successful' ? total + row.amount : total, 0)
export function reviewRun(state) {
  let remaining = availableBalance(state)
  const rows = activePlan(state).map(rule => {
    const amount = ruleAmount(rule, salaryEstimate(state))
    const destination = state.destinations.find(item => item.id === rule.destinationId)
    const note = !destination ? 'Demo destination is unavailable.'
      : destination.paused ? 'The demo beneficiary is paused.'
      : amount <= 0 ? 'The rule has no allocation for this salary.'
      : Math.round(remaining * 100) < Math.round(amount * 100) ? 'Insufficient demo salary balance.' : ''
    if (!note) remaining = Math.round((remaining - amount) * 100) / 100
    return { ruleId: rule.id, destinationId: rule.destinationId, name: rule.name, amount, status: note ? 'Skipped' : 'Successful', note: note || 'Completed in PaySplit demo.' }
  })
  return { rows, remaining }
}
export function runSplit(state) {
  if (!state.profile.verified || !activePlan(state).length) return state
  const date = new Date().toISOString()
  const rows = reviewRun(state).rows.map(row => ({ ...row, date, cycle, payCycle: chartMonths.at(-1).key, id: 'PS-' + crypto.randomUUID().slice(0, 8).toUpperCase() }))
  return { ...state, ledger: [...rows, ...state.ledger] }
}

export const adminUsers = [
  { id: 'samuel', name: 'Samuel Osie', status: 'Verified', salary },
  { id: 'ada', name: 'Ada Okafor', status: 'Verified', salary: 850000 },
  { id: 'tunde', name: 'Tunde Bello', status: 'Pending', salary: 320000 },
  { id: 'mariam', name: 'Mariam Yusuf', status: 'Unverified', salary: 420000 },
  { id: 'zainab', name: 'Zainab Musa', status: 'Verified', salary: 760000 }
].map((user, index) => ({ ...user, joined: '2026-11-' + (11 + index) }))
export const adminSalaryPayments = adminUsers.map((user, index) => ({
  id: 'PAY-120' + (index + 1),
  name: user.name,
  date: '2026-11-25',
  amount: user.salary,
  status: user.status === 'Verified' ? 'Successful' : user.status === 'Pending' ? 'Pending' : 'Skipped'
}))
