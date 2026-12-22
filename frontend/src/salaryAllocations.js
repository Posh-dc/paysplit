export function postedSplitAllocations(rows) {
  const reversed = new Set(rows.map(row => row.reversalOfId).filter(Boolean))
  return rows.filter(row => row.ruleId && row.posted && !row.reversalOfId && !reversed.has(row.id)
    && (row.destinationType === 'wallet' || row.destinationType === 'beneficiary'))
}

export function latestSalaryAllocation(rows) {
  if (!rows) return null
  const reversed = new Set(rows.map(row => row.reversalOfId).filter(Boolean))
  const salary = rows.find(row => row.destinationType === 'salary' && row.name === 'Salary credit'
    && row.posted && row.payCycle && !reversed.has(row.id))
  if (!salary) return null
  const allocations = postedSplitAllocations(rows).filter(row => row.payCycle === salary.payCycle)
  return {
    salary,
    allocations,
    total: allocations.reduce((sum, row) => sum + row.amount, 0),
    wallets: allocations.reduce((sum, row) => sum + (row.destinationType === 'wallet' ? row.amount : 0), 0)
  }
}
