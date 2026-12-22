import { useCallback, useEffect, useState } from 'react'
import { walletApi, walletAuth, walletConfigurationError } from './walletApi.js'

export function useApiCollection(enabled, load, { shouldPoll, intervalMs = 0, timeoutMs = 0, refreshMs = 0 } = {}) {
  const [session, setSession] = useState(undefined)
  const [result, setResult] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const retry = useCallback(() => setAttempt(value => value + 1), [])

  useEffect(() => {
    if (!enabled || !walletAuth) return
    const { data: { subscription } } = walletAuth.auth.onAuthStateChange((event, current) => {
      if (event === 'SIGNED_OUT') {
        setResult(null)
        setSession(null)
      } else {
        setSession(current)
      }
    })
    return () => subscription.unsubscribe()
  }, [enabled])

  const owner = session?.user.id
  useEffect(() => {
    if (!enabled || !owner) return
    const controller = new AbortController()
    let nextCheck
    let lastItems
    const deadline = shouldPoll ? setTimeout(() => {
      clearTimeout(nextCheck)
      controller.abort()
      setResult(previous => {
        const previousPending = previous?.owner === owner && previous.load === load &&
          previous.items && shouldPoll(previous.items)
        const items = lastItems ?? (previousPending ? previous.items : undefined)
        return items ? { owner, attempt, load, items, polling: false } :
          { owner, attempt, load, error: new Error('Verification status could not be checked in time.') }
      })
    }, timeoutMs) : undefined

    async function check() {
      try {
        const items = await load(controller.signal)
        if (controller.signal.aborted) return
        lastItems = items
        const polling = Boolean(shouldPoll?.(items))
        setResult({ owner, attempt, load, items, polling })
        if (polling) nextCheck = setTimeout(check, intervalMs)
        else {
          clearTimeout(deadline)
          if (refreshMs) nextCheck = setTimeout(check, refreshMs)
        }
      } catch (error) {
        if (controller.signal.aborted) return
        if (lastItems && shouldPoll?.(lastItems) && (!error.status || error.status >= 500)) {
          nextCheck = setTimeout(check, intervalMs)
          return
        }
        clearTimeout(deadline)
        if (refreshMs && (!error.status || error.status >= 500)) {
          if (lastItems === undefined) setResult({ owner, attempt, load, error })
          nextCheck = setTimeout(check, refreshMs)
          return
        }
        setResult({ owner, attempt, load, error })
      }
    }

    check()
    return () => {
      clearTimeout(nextCheck)
      clearTimeout(deadline)
      controller.abort()
    }
  }, [enabled, load, owner, attempt, shouldPoll, intervalMs, timeoutMs, refreshMs])

  if (!enabled) return {}
  if (!walletAuth) return { error: new Error(walletConfigurationError) }
  if (session === undefined) return { loading: true }
  if (!session) return { signIn: true }
  if (result?.owner !== owner || result.attempt !== attempt || result.load !== load) return { loading: true, retry }
  return { ...result, signIn: result.error?.status === 401, retry }
}

export const useApiWallets = (enabled, options) => useApiCollection(enabled, walletApi.list, options)
