import { useEffect, useState } from 'react'
import { pantryApi } from '../api/client.js'

export function useCatalog() {
  const [bases, setBases] = useState([])
  useEffect(() => {
    let active = true
    pantryApi.bases().then((items) => {
      if (active) setBases(items)
    }).catch(() => { /* Остаётся обычный поиск товаров. */ })
    return () => { active = false }
  }, [])
  return bases
}
