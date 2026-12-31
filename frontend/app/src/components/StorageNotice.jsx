import { useEffect, useState } from 'react'
import { storageEvent } from '../lib/storagePlace.js'
import './StorageNotice.css'

export function StorageNotice() {
  const [groups,show] = useState([])
  useEffect(()=>{
    const receive = event => show(event.detail)
    window.addEventListener(storageEvent,receive)
    return ()=>window.removeEventListener(storageEvent,receive)
  },[])
  if (!groups.length) return null
  return <aside className="storage-notice" aria-label="Куда разложить продукты">
    <div role="status">
      <strong>Куда разложить продукты</strong>
      {groups.map(({place,items})=><p key={place}><b>{place}:</b> {items}</p>)}
      <small>Сверьте условия хранения с упаковкой.</small>
    </div>
    <button type="button" className="btn btn--ghost" onClick={()=>show([])}>Понятно</button>
  </aside>
}
