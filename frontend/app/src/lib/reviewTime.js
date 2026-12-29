// Local to the open review. Ignore hidden time and cap each inactivity gap.
export function reviewClock(now = () => performance.now()) {
  let last = now()
  let elapsed = 0
  function mark(visible = true) {
    const at = now()
    if (last !== null) elapsed += Math.min(30000, Math.max(0,at-last))
    last = visible ? at : null
    return Math.floor(elapsed / 1000)
  }
  return {mark}
}

export function editedReceiptFields(lines) {
  const norm = (field,value) => {
    const text = String(value ?? '').trim()
    if (text && (field === 'price' || field === 'quantity')) return Number(text.replace(',','.'))
    return text
  }
  let count = 0
  for (const line of lines) {
    if (!line.receiptLine || !line.checked || !line.initialFields) continue
    for (const field of ['name','quantity','unit','price']) {
      if (norm(field,line[field]) !== norm(field,line.initialFields[field])) count++
    }
  }
  return count
}
