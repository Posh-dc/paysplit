import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { adminApi } from './walletApi.js'

export function FlutterwaveReturn() {
  const [params] = useSearchParams()
  const reference = params.get('tx_ref')
  const id = Number(params.get('transaction_id'))
  const [attempt, retry] = useState(0)
  const [state, setState] = useState({ pending: true })

  useEffect(() => {
    if (!reference || !Number.isSafeInteger(id) || id < 1) {
      setState({ error: 'Flutterwave did not return a transaction ID to verify.' })
      return
    }
    let active = true
    setState({ pending: true })
    adminApi.flutterwaveConfirm({ reference, transaction_id: id }).then(
      result => { if (active) setState({ success: true, splitCompleted: Boolean(result.run_id), splitError: result.split_error }) },
      error => { if (active) setState({ error: error.message }) }
    )
    return () => { active = false }
  }, [reference, id, attempt])

  return <div className="page"><h1>Salary payment</h1><section className="panel form-panel">
    {state.pending && <p role="status">Verifying the Flutterwave payment…</p>}
    {state.success && <p role="status">{state.splitCompleted ? 'Salary credited and split completed.' : 'Salary paid.'}</p>}
    {state.splitError && <p className="error" role="alert">The automatic split needs attention. {state.splitError}</p>}
    {state.error && <p className="error" role="alert">{state.error}</p>}
    <div className="actions">
      {state.error && reference && id > 0 && <button onClick={() => retry(value => value + 1)}>Verify again</button>}
      {state.splitError && <button onClick={() => retry(value => value + 1)}>Retry split</button>}
      <Link to="/admin/users">Back to Manage Users</Link>
    </div>
  </section></div>
}
