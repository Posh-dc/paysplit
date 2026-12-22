const rememberDuration = 30 * 24 * 60 * 60 * 1000

function sessionId(value) {
  try {
    const payload = JSON.parse(value)?.access_token?.split('.')[1]
    return payload && JSON.parse(atob(payload.replaceAll('-', '+').replaceAll('_', '/'))).session_id
  } catch {
    return undefined
  }
}

export function createAuthSessionStorage(persistent, tab, now = Date.now) {
  let signInPreference
  const expiryKey = key => key + '-paysplit-remember-until'
  const isSession = key => key.endsWith('-auth-token')

  function removeItem(key) {
    persistent.removeItem(key)
    if (!isSession(key)) return
    tab.removeItem(key)
    persistent.removeItem(expiryKey(key))
  }

  const storage = {
    getItem(key) {
      if (!isSession(key)) return persistent.getItem(key)
      const tabSession = tab.getItem(key)
      if (tabSession !== null) return tabSession
      const expiry = persistent.getItem(expiryKey(key))
      if (expiry !== null && Number(expiry) <= now()) {
        removeItem(key)
        return null
      }
      return persistent.getItem(key)
    },
    setItem(key, value) {
      if (!isSession(key)) {
        persistent.setItem(key, value)
        return
      }
      const existing = tab.getItem(key) ?? persistent.getItem(key)
      const incomingId = signInPreference === undefined ? undefined : sessionId(value)
      const refreshInProgress = incomingId && incomingId === sessionId(existing)
      if (signInPreference !== undefined && !refreshInProgress) {
        if (signInPreference) {
          persistent.setItem(expiryKey(key), String(now() + rememberDuration))
          persistent.setItem(key, value)
          tab.removeItem(key)
        } else {
          persistent.removeItem(key)
          persistent.removeItem(expiryKey(key))
          tab.setItem(key, value)
        }
        signInPreference = undefined
      } else if (tab.getItem(key) !== null) {
        tab.setItem(key, value)
      } else {
        persistent.setItem(key, value)
      }
    },
    removeItem
  }

  async function signIn(remember, authenticate) {
    signInPreference = remember
    try {
      return await authenticate()
    } finally {
      signInPreference = undefined
    }
  }

  return { storage, signIn }
}
