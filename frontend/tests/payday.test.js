import assert from 'node:assert/strict'
import test from 'node:test'
import { nextExpectedPayday, salarySchedule } from '../src/payday.js'

test('payday uses the last calendar day in short months', () => {
  assert.equal(nextExpectedPayday(31, new Date('2026-02-01T12:00Z')), '2026-02-28')
  assert.equal(nextExpectedPayday(31, new Date('2028-02-29T12:00Z')), '2028-02-29')
  assert.equal(nextExpectedPayday(31, new Date('2026-04-15T12:00Z')), '2026-04-30')
})

test('payday rolls forward using the calendar date in Lagos', () => {
  assert.equal(nextExpectedPayday(28, new Date('2026-02-28T22:59Z')), '2026-02-28')
  assert.equal(nextExpectedPayday(28, new Date('2026-02-28T23:00Z')), '2026-03-28')
  assert.equal(nextExpectedPayday(1, new Date('2026-12-31T23:00Z')), '2027-01-01')
  assert.equal(nextExpectedPayday(null), null)
})

test('overdue salary stays awaited until a non-reversed current-cycle credit exists', () => {
  const now = new Date('2026-02-28T23:00Z')
  const previous = { pay_cycle: '2026-02-01', reversed: false }
  const current = { pay_cycle: '2026-03-01', reversed: false }
  const overdue = new Date('2026-03-03T12:00Z')
  assert.deepEqual(salarySchedule(1, [previous], now), { next: '2026-03-01', awaiting: false })
  assert.deepEqual(salarySchedule(1, [previous, { ...current, reversed: true }], overdue),
    { next: '2026-04-01', awaiting: true })
  assert.deepEqual(salarySchedule(1, [previous, current], overdue), { next: '2026-04-01', awaiting: false })
})
