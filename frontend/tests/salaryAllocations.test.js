import assert from 'node:assert/strict'
import test from 'node:test'
import { latestSalaryAllocation } from '../src/salaryAllocations.js'

test('latest pay-cycle allocation uses posted split history with paused or deleted rules', () => {
  const credit = { id: 'salary', name: 'Salary credit', amount: 100, posted: true, destinationType: 'salary', payCycle: '2027-04-01' }
  const split = { posted: true, payCycle: credit.payCycle }
  const wallet = { ...split, id: 'wallet', ruleId: 'paused', amount: 20, destinationType: 'wallet' }
  const beneficiary = { ...split, id: 'beneficiary', ruleId: 'deleted', amount: 40, destinationType: 'beneficiary' }
  const released = { ...split, id: 'released', ruleId: 'released-rule', amount: 10, destinationType: 'beneficiary' }
  const rows = [
    { ...released, id: 'reversal', reversalOfId: released.id },
    { ...split, amount: 15, destinationType: 'beneficiary' },
    { ...beneficiary, posted: false },
    { ...wallet, payCycle: '2027-03-01' },
    released, beneficiary, wallet, credit
  ]
  assert.deepEqual(latestSalaryAllocation(rows), { salary: credit, allocations: [beneficiary, wallet], total: 60, wallets: 20 })
})
