import { useState } from 'react'
import { walletAuth } from './walletApi.js'

export function usePasswordChange() {
  const [needsCode, setNeedsCode] = useState(false)

  async function changePassword(fields) {
    const { error } = await walletAuth.auth.updateUser(fields)
    if (error?.code === 'reauthentication_needed' && !fields.nonce) {
      const { error: deliveryError } = await walletAuth.auth.reauthenticate()
      if (deliveryError) throw deliveryError
      setNeedsCode(true)
      return false
    }
    if (error) throw error
    setNeedsCode(false)
    return true
  }

  return { needsCode, changePassword }
}
