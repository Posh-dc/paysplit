import { createClient } from '@supabase/supabase-js'
import { createAuthSessionStorage } from './authSessionStorage.js'

const configuredApiUrl = import.meta.env.VITE_API_BASE_URL?.trim()
export const walletApiMode = Boolean(configuredApiUrl)
// Selects the local salary setup presentation for an API-backed demo.
export const demoModeEnabled = walletApiMode && import.meta.env.VITE_DEMO_MODE === 'true'
const apiPrefix = '/api/v1'
const apiUrlError = 'Set VITE_API_BASE_URL to an absolute PaySplit API URL, such as http://127.0.0.1:8000.'

function resolveApiUrl(value) {
  try {
    const url = new URL(value)
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) return null
    const path = url.pathname.replace(/\/+$/, '')
    return url.origin + (path.endsWith(apiPrefix) ? path : path + apiPrefix)
  } catch {
    return null
  }
}

const baseUrl = walletApiMode ? resolveApiUrl(configuredApiUrl) : null
const supabaseUrl = import.meta.env.VITE_SUPABASE_URL?.trim()
const publishableKey = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY?.trim()

function configureAuth() {
  if (!walletApiMode) return { client: null, error: '' }
  if (!baseUrl) return { client: null, error: apiUrlError }
  if (!supabaseUrl || !publishableKey) {
    return { client: null, error: 'Wallet API mode requires VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.' }
  }
  try {
    const persistence = createAuthSessionStorage(window.localStorage, window.sessionStorage)
    const client = createClient(supabaseUrl, publishableKey, { auth: { detectSessionInUrl: false, storage: persistence.storage } })
    return { client, persistence, error: '' }
  } catch {
    return { client: null, error: 'The Supabase settings for wallet API mode are invalid.' }
  }
}
const { client, persistence, error } = configureAuth()
export const walletAuth = client
export const walletConfigurationError = error
export const signInWithRemember = (credentials, remember) =>
  persistence.signIn(remember, () => walletAuth.auth.signInWithPassword(credentials))

export class WalletApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function request(path, { body, signal, method = body === undefined ? 'GET' : 'POST' } = {}) {
  if (!walletAuth) throw new WalletApiError(walletConfigurationError || 'Wallet API mode is disabled.')
  const { data: { session }, error: authError } = await walletAuth.auth.getSession()
  if (authError || !session?.access_token) {
    throw new WalletApiError('Sign in to your Supabase account to access PaySplit API data.', 401)
  }
  let response
  try {
    response = await fetch(baseUrl + path, {
      method,
      headers: {
        Authorization: 'Bearer ' + session.access_token,
        ...(body === undefined ? {} : { 'Content-Type': 'application/json' })
      },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal
    })
  } catch (cause) {
    if (cause.name === 'AbortError') throw cause
    throw new WalletApiError('The browser received no response from the PaySplit API. Check that FastAPI is running and allows this frontend origin.')
  }
  const result = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401) throw new WalletApiError('Your Supabase session was rejected. Sign in again.', 401)
    const detail = result?.detail
    if (response.status === 404 && (!detail || detail === 'Not Found')) {
      throw new WalletApiError(`PaySplit API route not found (HTTP 404, ${method} ${apiPrefix}${path}).`, 404)
    }
    const validation = Array.isArray(detail) ? detail[0]?.msg : null
    throw new WalletApiError(typeof detail === 'string' ? detail : validation || `PaySplit API request failed (HTTP ${response.status}).`, response.status)
  }
  if (response.status === 204) return
  if (!result) throw new WalletApiError('The configured PaySplit API returned a non-JSON response. Check VITE_API_BASE_URL.', response.status)
  return result
}

function displayWallet(wallet) {
  return {
    id: wallet.id,
    name: wallet.name,
    category: wallet.category,
    color: wallet.color,
    type: 'wallet',
    target: wallet.target_kobo === null ? 0 : wallet.target_kobo / 100,
    balance: wallet.balance_kobo / 100,
    description: wallet.description,
    createdAt: wallet.created_at
  }
}

export function targetKobo(value) {
  if (value === null || value === '') return null
  const parts = /^(\d*)(?:\.(\d{0,2}))?$/.exec(value)
  if (!parts || !/\d/.test(value)) {
    throw new WalletApiError('Enter a budget target with up to two decimal places.')
  }
  const amount = Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0'))
  if (!Number.isSafeInteger(amount) || amount < 1 || amount > 100_000_000_000) {
    throw new WalletApiError('Enter a target between ₦0.01 and ₦1,000,000,000.')
  }
  return amount
}

async function saveWallet({ name, category, target, color, description }, id) {
  const body = { name, category, target_kobo: targetKobo(target), color }
  if (description !== undefined) body.description = description
  const path = id ? '/wallets/' + id : '/wallets'
  return displayWallet(await request(path, { body, method: id ? 'PUT' : 'POST' }))
}

export const walletApi = {
  async list(signal) {
    const response = await request('/wallets', { signal })
    if (!Array.isArray(response)) throw new WalletApiError('The wallet API returned an unexpected wallet list.')
    return response.map(displayWallet)
  },
  create(draft) {
    return saveWallet(draft)
  },
  update(id, draft) {
    return saveWallet(draft, id)
  }
}


function displayBeneficiary(item) {
  return {
    id: item.id, name: item.name, category: item.category, narration: item.narration,
    type: 'beneficiary', bankName: item.bank_name, lastFour: item.account_last_four, payoutReady: item.payout_ready,
    createdAt: item.created_at
  }
}

export const beneficiaryApi = {
  async list(signal) {
    return (await request('/beneficiaries', { signal })).map(displayBeneficiary)
  },
  sendMoney(id, amountKobo, requestId) {
    return request('/beneficiaries/' + id + '/transfers', { body: { amount_kobo: amountKobo, request_id: requestId } })
  },
  remove(id) {
    return request('/beneficiaries/' + id, { method: 'DELETE' })
  },
  async save({ id, name, category, bankName, accountNumber, bankCode, narration }) {
    const body = { name, category, bank_name: bankName, narration }
    if (accountNumber) body.account_number = accountNumber
    if (bankCode) body.bank_code = bankCode
    const path = id ? '/beneficiaries/' + id : '/beneficiaries'
    return displayBeneficiary(await request(path, { body, method: id ? 'PUT' : 'POST' }))
  }
}

export async function listDestinations(signal) {
  const [wallets, beneficiaries] = await Promise.all([walletApi.list(signal), beneficiaryApi.list(signal)])
  return [...wallets, ...beneficiaries]
}

function scaledNumber(value, label, minimum, maximum) {
  const parts = /^(\d*)(?:\.(\d{0,2}))?$/.exec(value)
  const amount = parts && /\d/.test(value) ? Number(parts[1]) * 100 + Number((parts[2] || '').padEnd(2, '0')) : NaN
  if (!Number.isSafeInteger(amount) || amount < minimum || amount > maximum) {
    throw new WalletApiError(label)
  }
  return amount
}

export function previewSalaryKobo(value) {
  return scaledNumber(value, 'Enter a salary between ₦0 and ₦1,000,000,000 with up to two decimal places.', 0, 100_000_000_000)
}

function displayRule(rule) {
  return {
    id: rule.id, name: rule.name, priority: rule.priority, status: rule.status, createdAt: rule.created_at,
    destinationId: rule.wallet_id ?? rule.beneficiary_id,
    method: rule.fixed_kobo === null ? 'percentage' : 'fixed',
    value: (rule.fixed_kobo ?? rule.percentage_bps) / 100
  }
}

export const splitRuleApi = {
  async list(signal) {
    return (await request('/split-rules', { signal })).map(displayRule)
  },
  async save(draft, destination, confirmActivation) {
    if (!destination) throw new WalletApiError('Choose a destination.')
    const body = { name: draft.name.trim(), priority: Number(draft.priority), confirm_activation: confirmActivation }
    body[destination.type === 'wallet' ? 'wallet_id' : 'beneficiary_id'] = destination.id
    if (draft.method === 'percentage') {
      body.percentage_bps = scaledNumber(draft.value, 'Enter a percentage from 0.01 to 100 with up to two decimal places.', 1, 10_000)
    } else {
      body.fixed_kobo = targetKobo(draft.value)
    }
    const path = draft.id ? '/split-rules/' + draft.id : '/split-rules'
    return displayRule(await request(path, { body, method: draft.id ? 'PUT' : 'POST' }))
  },
  preview(salary, ruleIds, signal) {
    return request('/split-rules/preview', { body: { salary_kobo: previewSalaryKobo(salary), rule_ids: ruleIds }, signal })
  },
  updateStatus(id, status) {
    return request('/split-rules/' + id + '/status', { method: 'PUT', body: { status } })
  },
  remove(id) {
    return request('/split-rules/' + id, { method: 'DELETE' })
  }
}

export const splitRunApi = {
  listSalaryCredits(signal) {
    return request('/salary-credits', { signal })
  },
  preview(payCycle) {
    return request('/split-runs/preview', { body: { pay_cycle: payCycle } })
  },
  run(payCycle, previewId) {
    return request('/split-runs', { body: { pay_cycle: payCycle, preview_id: previewId } })
  },
  list(signal) {
    return request('/split-runs', { signal })
  },
  read(id, signal) {
    return request('/split-runs/' + id, { signal })
  },
  reconcile(id) {
    return request('/split-runs/' + id + '/reconcile', { method: 'POST' })
  }
}

export function profileFullName(metadata) {
  const name = [metadata?.first_name, metadata?.last_name]
    .filter(part => typeof part === 'string' && part.trim())
    .map(part => part.trim())
    .join(' ')
  return name || (typeof metadata?.full_name === 'string' ? metadata.full_name.trim() : '') || null
}

export function profileSalaryDetails(status, metadata) {
  const account = status?.shared_collection_account ?? status?.account
  return account && { ...account, account_name: profileFullName(metadata) }
}

export const providerApi = {
  registerProfile: () => request('/me'),
  profile: signal => request('/me', { signal }),
  identity(signal) {
    return request('/identity-verification', { signal })
  },
  startIdentity() {
    return request('/identity-verification/attempts', { method: 'POST' })
  },
  salaryAccount(signal) {
    return request('/salary-account', { signal })
  },
  provisionSalaryAccount(body) {
    return request('/salary-account', { body })
  },
  salaryBalance(signal) {
    return request('/salary-balance', { signal })
  }
}

const historyStatuses = {
  posted: 'Successful',
  awaiting_payout_integration: 'Pending',
  payout_queued: 'Pending',
  payout_pending: 'Pending',
  payout_succeeded: 'Successful',
  payout_failed: 'Failed',
  payout_reversed: 'Failed',
  skipped: 'Failed'
}

export async function listNotifications(signal) {
  return (await request('/notifications', { signal })).map(row => ({
    id: row.id,
    name: row.title,
    date: row.created_at,
    message: row.message,
    path: row.kind === 'verification_result' ? '/verification' :
      row.kind === 'payout_failed' ? '/transactions/' + row.source_id : '/transactions'
  }))
}

function adminUser(row) {
  return { ...row, name: row.full_name || 'User ' + row.id.slice(0, 8),
    status: { verified: 'Verified', pending: 'Pending', unverified: 'Unverified' }[row.kyc_status],
    salary: row.salary_kobo === null ? null : row.salary_kobo / 100,
    expectedSalary: row.expected_salary_kobo === null ? null : row.expected_salary_kobo / 100 }
}

export const adminApi = {
  session: signal => request('/admin/me', { signal }),
  profile: signal => request('/admin/profile', { signal }),
  updateProfile: body => request('/admin/profile', { method: 'PUT', body }),
  users: async signal => (await request('/admin/users', { signal })).map(adminUser),
  executions: signal => request('/admin/executions', { signal }),
  user: async (id, signal) => {
    const data = await request('/admin/users/' + encodeURIComponent(id), { signal })
    return { ...data, user: adminUser(data.user), wallets: data.wallets.map(displayWallet),
      beneficiaries: data.beneficiaries.map(row => ({ ...row, bankName: row.bank_name, lastFour: row.account_last_four })),
      rules: data.rules.map(row => ({ ...displayRule(row), active: row.status === 'active' }))
    }
  },
  flutterwaveCheckout: (id, body) => request('/admin/users/' + encodeURIComponent(id) + '/flutterwave-checkout', { body }),
  flutterwaveConfirm: body => request('/admin/flutterwave/confirm', { body }),
}

export const salaryPreferenceApi = {
  read: signal => request('/me/salary-preferences', { signal }),
  save: body => request('/me/salary-preferences', { method: 'PUT', body })
}

export const notificationPreferenceApi = {
  read: signal => request('/me/notification-preferences', { signal }),
  save: split_alerts_enabled => request('/me/notification-preferences', {
    method: 'PUT', body: { split_alerts_enabled }
  })
}

export const paydayApi = {
  read: signal => request('/me/payday', { signal }),
  save: expected_payday => request('/me/payday', { method: 'PUT', body: { expected_payday } })
}

export async function listTransactionHistory(signal) {
  return (await request('/transaction-history', { signal })).map(row => ({
    id: row.id,
    reference: row.reference,
    name: row.name,
    date: row.date,
    amount: row.amount_kobo / 100,
    status: historyStatuses[row.status],
    providerStatus: row.status,
    posted: row.status === 'posted' || row.status === 'payout_succeeded',
    destinationType: row.destination_type,
    destinationId: row.destination_id,
    walletDirection: row.wallet_direction,
    ruleId: row.rule_id,
    payCycle: row.pay_cycle,
    reversalOfId: row.reversal_of_id,
    simulated: row.simulated,
    note: row.reversal_of_id ? 'This movement reverses an earlier transaction.' :
      row.note === 'rounds_to_zero' ? 'Amount rounds down to zero' :
      row.note === 'insufficient_funds' ? 'Rule skipped because the salary balance was insufficient' :
      row.note === 'recipient_required' ? 'Transfer not sent. Recipient details are required.' :
      row.status === 'awaiting_payout_integration' ? 'Transfer not sent.' :
      row.status === 'payout_reversed' ? 'Transfer reversed.' : '',
    sourceName: row.source_name,
    destinationName: row.destination_name,
    ruleName: row.rule_name,
    providerReference: row.provider_reference
  }))
}
