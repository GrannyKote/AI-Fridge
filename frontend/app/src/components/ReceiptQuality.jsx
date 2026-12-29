import { useState } from 'react'
import '../styles/receiptQuality.css'

function jump(index) {
  const line = document.getElementById('receipt-line-' + index)
  if (!line) return
  line.focus({preventScroll:true})
  line.scrollIntoView({block:'start', behavior:'instant'})
}

export function ReceiptQualitySummary({issues}) {
  const [choice, setChoice] = useState(null)
  const flagged = issues.flatMap((hints, index) => hints.length ? [index] : [])
  if (!flagged.length) return null
  const selected = flagged.includes(choice) ? choice : flagged[0]
  const many = flagged.length > 3
  return <div className="receipt-quality">
    <strong role="status">Строки для сверки: {flagged.length}</strong>
    <div className="receipt-quality__links">
      {many && <select className="field__input field__select" aria-label="Строка для сверки"
        value={selected} onChange={event => setChoice(Number(event.target.value))}>
        {flagged.map(index => <option key={index} value={index}>Строка {index+1}</option>)}
      </select>}
      {(many ? [selected] : flagged).map(index =>
        <button type="button" key={index} aria-controls={'receipt-line-' + index}
          aria-label={'К строке ' + (index+1) + '. ' + issues[index].join(' ')}
          onClick={() => jump(index)}>К строке {index+1}</button>)}
    </div>
  </div>
}

export function ReceiptQualityHint({issues}) {
  if (!issues?.length) return null
  return <div className="receipt-quality__hint">
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="12" cy="12" r="9" /><path d="M12 7v6m0 3v.2" />
    </svg>
    <span>{issues.join(' ')}</span>
  </div>
}
