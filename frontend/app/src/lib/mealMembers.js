import { createContext, useContext, useEffect, useState } from 'react'
import { familyApi } from '../api/family.js'

export const MealMembers = createContext({people:[],state:'loading'})
export function useMealMembers() { return useContext(MealMembers) }

// Не переносим вкусы и ограничения участников в данные о готовых порциях.
export function useMealRoster(groupId, selfId) {
  const [members, setMembers] = useState(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!groupId) return
    let live = true
    familyApi.get(groupId).then(({members}) => {
      if (live) setMembers(members.map(({user_id,login}) => ({
        id:user_id, name:login + (user_id === selfId ? ' (вы)' : ''),
      })))
    }).catch(()=>{ if (live) setMembers([]) })
    return () => { live = false }
  }, [groupId,selfId,retry])
  return {
    people:members || [], selfId,
    state:members == null ? 'loading' : members.length ? 'loaded' : 'failed',
    reload:()=>{ setMembers(null); setRetry(n=>n+1) },
  }
}
