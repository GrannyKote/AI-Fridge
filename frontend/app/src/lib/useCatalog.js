import { useEffect, useState } from 'react'
import { pantryApi } from '../api/client.js'

const empty = []

export function useCatalog(groupId) {
  const [bases, setBases] = useState([])
  const [family, setFamily] = useState(null)
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let active = true
    pantryApi.bases().then((items) => {
      if (active) setBases(items)
    }).catch(() => { /* Остаётся обычный поиск товаров. */ })
    return () => { active = false }
  }, [])
  useEffect(() => {
    let active = true
    pantryApi.familyAliases(groupId).then((items) => {
      if (active) setFamily({ groupId, items })
    }).catch(() => { if (active) setFamily(null) })
    return () => { active = false }
  }, [groupId, revision])
  return {
    bases,
    aliases: family && family.groupId === groupId ? family.items : empty,
    refreshAliases: () => setRevision((r) => r + 1),
  }
}
