import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createAuthSessionStorage } from '../src/authSessionStorage.js'

const token = 'sb-test-auth-token'
const day = 86_400_000

function memoryStorage() {
  const values = new Map()
  return {
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key)
  }
}

test('remembered sign-in survives a new tab and refresh preserves the original deadline', async () => {
  let now = 5 * day
  const persistent = memoryStorage()
  const first = createAuthSessionStorage(persistent, memoryStorage(), () => now)
  await first.signIn(true, () => first.storage.setItem(token, 'signed-in'))
  const second = createAuthSessionStorage(persistent, memoryStorage(), () => now)
  now += 29 * day
  assert.equal(second.storage.getItem(token), 'signed-in')
  second.storage.setItem(token, 'refreshed')
  assert.equal(first.storage.getItem(token), 'refreshed')
  now += day
  assert.equal(first.storage.getItem(token), null)
  assert.equal(persistent.getItem(token), null)
})

test('unchecked sign-in clears persisted credentials and survives only in the current tab storage', async () => {
  const persistent = memoryStorage()
  const tab = memoryStorage()
  persistent.setItem(token, 'legacy')
  const client = createAuthSessionStorage(persistent, tab)
  assert.equal(client.storage.getItem(token), 'legacy')
  await client.signIn(false, () => client.storage.setItem(token, 'tab session'))
  const reloaded = createAuthSessionStorage(persistent, tab)
  const newTab = createAuthSessionStorage(persistent, memoryStorage())
  assert.equal(reloaded.storage.getItem(token), 'tab session')
  assert.equal(newTab.storage.getItem(token), null)
  reloaded.storage.setItem(token, 'updated')
  assert.equal(client.storage.getItem(token), 'updated')
  reloaded.storage.removeItem(token)
  assert.equal(client.storage.getItem(token), null)
})

test('a failed sign-in preserves the existing storage choice and PKCE entries', async () => {
  const persistent = memoryStorage()
  const tab = memoryStorage()
  const client = createAuthSessionStorage(persistent, tab)
  await client.signIn(false, async () => ({ error: 'invalid credentials' }))
  client.storage.setItem(token, 'refreshed legacy')
  client.storage.setItem(token + '-code-verifier', 'pkce')
  assert.equal(persistent.getItem(token), 'refreshed legacy')
  assert.equal(persistent.getItem(token + '-code-verifier'), 'pkce')
})

test('a refresh during sign-in does not consume the new sign-in preference', async () => {
  const persisted = memoryStorage()
  const tab = memoryStorage()
  const client = createAuthSessionStorage(persisted, tab)
  const session = (id, version) => JSON.stringify({
    access_token: 'header.' + Buffer.from(JSON.stringify({ session_id: id, version })).toString('base64url') + '.signature'
  })
  client.storage.setItem(token, session('old', 1))
  await client.signIn(false, () => {
    client.storage.setItem(token, session('old', 2))
    assert.equal(persisted.getItem(token), session('old', 2))
    client.storage.setItem(token, session('new', 1))
  })
  assert.equal(persisted.getItem(token), null)
  assert.equal(tab.getItem(token), session('new', 1))
})
