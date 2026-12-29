import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { familyApi } from '../api/family.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'

export function PurchaseAssignee({ groupId, purchaseId, revision }) {
  const [changed, setChanged] = useState(0)
  const [label, setLabel] = useState('Загрузка…')
  usePurchaseChanged(() => setChanged(n => n + 1))
  useEffect(() => {
    let current = true
    familyApi.get(groupId).then(({ purchase, members }) => {
      if (!current) return
      const person = members.find(member => member.user_id === purchase?.assignee_id)
      setLabel(purchase?.id === purchaseId ? person?.login || 'не назначен' : 'закупка изменилась')
    }).catch(() => { if (current) setLabel('не удалось загрузить') })
    return () => { current = false }
  }, [groupId, purchaseId, revision, changed])
  return <Link to="/settings#family">Ответственный: {label}</Link>
}
