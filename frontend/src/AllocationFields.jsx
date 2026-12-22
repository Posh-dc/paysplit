import { useState } from 'react'
import { Users, Wallet } from 'lucide-react'
import { Dialog } from './shared.jsx'
import { fictionalAccounts } from './demo.js'
import pickerHeader from './assets/figma-overlays/picker-header.jpg'
import pickerArrow from './assets/figma-overlays/picker-arrow.svg'
import pickerClose from './assets/figma-overlays/setup-vuesaxlinearclosecircle.svg'

export const walletColors = {
  Green: '#138a25', Blue: '#217db6', Orange: '#c84e1a', Purple: '#7743a7', Black: '#292c31'
}

export function WalletTargetFields({ initialTarget, initialColor, targetProps = {}, colorProps = {} }) {
  const [noTarget, setNoTarget] = useState(false)
  const [target, setTarget] = useState(initialTarget || '')
  const [color, setColor] = useState(initialColor || 'Green')
  const selectedColor = colorProps.value || color
  return <>
    <div className="target-fields">
      <label>Budget Target Amount (optional)<input type="number" name="target" min=".01" max="1000000000" step=".01" placeholder="₦0" value={noTarget ? '' : targetProps.value ?? target} onChange={event => { setTarget(event.target.value); targetProps.onChange?.(event) }} disabled={noTarget}/></label>
      <label className="inline-check"><input name="noTarget" type="checkbox" checked={noTarget} onChange={event => setNoTarget(event.target.checked)}/> No Targeted Amount</label>
    </div>
    <label>Account Color<span className="select-swatch"><i aria-hidden="true" style={{ backgroundColor: walletColors[selectedColor] }}/><select name="color" value={selectedColor} onChange={event => { setColor(event.target.value); colorProps.onChange?.(event) }}>{Object.keys(walletColors).map(option => <option key={option}>{option}</option>)}</select></span></label>
  </>
}

export function RuleAllocationFields({ destinations, draft, setDraft, salary }) {
  const selected = destinations.find(item => item.id === draft.destinationId)
  const [type, setType] = useState(() => selected?.type ?? (destinations.some(item => item.type === 'wallet') ? 'wallet' : 'beneficiary'))
  const [picker, setPicker] = useState(false)
  const options = destinations.filter(item => item.type === type)
  const title = type === 'wallet' ? 'Choose Wallet' : 'Choose Beneficiary'
  const choose = id => setDraft({ ...draft, destinationId: id })
  return <>
    <fieldset className="allocation-choice"><legend>Destination Type</legend><div className="form-grid two">
      {[['wallet', 'Move to Wallet', 'Internal budget or savings', Wallet], ['beneficiary', 'Send to Beneficiary', 'External bank payout', Users]].map(([value, title, description, Icon]) => <label key={value}>
        <Icon size={20} aria-hidden="true"/><span><strong>{title}</strong><small>{description}</small></span>
        <input type="radio" name="destinationType" value={value} checked={type === value} onChange={() => { setType(value); setDraft({ ...draft, destinationId: '' }) }}/>
      </label>)}
    </div></fieldset>
    <label className="destination-native-field">{type === 'wallet' ? 'Select Wallet' : 'Select Beneficiary'}
      <select aria-label="Select Destination" value={draft.destinationId} onChange={event => choose(event.target.value)}>
        <option value="">{title}</option>{options.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
    </label>
    <span className="destination-picker-mobile-label" aria-hidden="true">{type === 'wallet' ? 'Select Wallet' : 'Select Beneficiary'}</span>
    <button type="button" className="destination-picker-trigger" aria-label={selected ? title + ', ' + selected.name : title} aria-haspopup="dialog" onClick={() => setPicker(true)}>
      {selected?.name ?? title}<img src={pickerArrow} alt=""/>
    </button>
    {picker && <Dialog title={title} hideHeading closeIcon={<img src={pickerClose} alt=""/>}
      className="destination-picker" onClose={() => setPicker(false)}>
      <header><img src={pickerHeader} alt=""/><h2>{title}</h2>
        <p>Select the {type} you want to add to the split rule</p></header>
      <div className="destination-picker-options">{options.length ? options.map(item => <button key={item.id} type="button"
        aria-pressed={item.id === draft.destinationId} onClick={() => { choose(item.id); setPicker(false) }}>
        {type === 'wallet' && <i aria-hidden="true" style={{ backgroundColor: walletColors[item.color] ?? walletColors.Blue }}/>}
        <span>{item.name}{type === 'beneficiary' && <small>{item.bankName ?? fictionalAccounts.find(bank => bank.id === item.accountId)?.bank}</small>}</span>
        <img src={pickerArrow} alt=""/>
      </button>) : <p>No saved {type === 'wallet' ? 'wallets' : 'beneficiaries'} yet.</p>}</div>
    </Dialog>}
    <fieldset className="allocation-choice allocation-method"><legend>Allocation Method &amp; Value</legend><div className="segments">
      {[['fixed', 'Fixed Amount (₦)'], ['percentage', 'Percentage (%)']].map(([value, label]) => <button key={value} type="button" aria-pressed={draft.method === value} onClick={() => setDraft({ ...draft, method: value, value: draft.method === value ? draft.value : '' })}>{label}</button>)}
    </div>
    <div className="allocation-value-input"><select className="mobile-allocation-method" aria-label="Allocation method" value={draft.method} onChange={event => setDraft({ ...draft, method: event.target.value, value: '' })}><option value="fixed">Fixed</option><option value="percentage">Percent</option></select>
      <input aria-label={draft.method === 'fixed' ? 'Fixed Amount (₦)' : 'Percentage (%)'} type="number" required min=".01" step=".01" max={draft.method === 'percentage' ? 100 : Math.max(salary, 1)} placeholder={draft.method === 'fixed' ? 'Amount in naira' : 'Enter percentage'} value={draft.value} onChange={event => setDraft({ ...draft, value: event.target.value })}/></div>
    </fieldset>
  </>
}
