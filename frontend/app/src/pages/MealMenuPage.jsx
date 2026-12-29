import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { pantryApi, shoppingApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AddPurchaseDialog } from '../components/AddPurchaseDialog.jsx'
import { AppHeader } from '../components/AppHeader.jsx'
import { MealCalendar } from '../components/MealCalendar.jsx'
import { Leftovers } from '../components/Leftovers.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { CartIcon } from '../components/icons.jsx'
import { displayProductName } from '../lib/pantry.js'
import { notifyPurchaseChanged } from '../lib/purchaseEvents.js'
import { useToast } from '../lib/useToast.js'
import { MealMembers, useMealRoster } from '../lib/mealMembers.js'
import '../styles/pantry.css'

export default function MealMenuPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id
  const roster = useMealRoster(groupId, user.id)
  const [search] = useSearchParams()
  const catalog = search.get('catalog') === '1'
  const ready = search.get('ready') === '1'
  const planner = search.get('stock') === '1' ? 'stock' : search.get('week') === '1' ? 'week' : ''
  const [toast, setToast] = useToast()
  const [draft, setDraft] = useState(null)
  const [pending, setPending] = useState(false)

  async function openPurchase(initial) {
    if (pending) return
    setPending(true)
    try {
      const [categories, current] = await Promise.all([pantryApi.categories(), shoppingApi.status(groupId)])
      const purchaseId = ['planned', 'partial'].includes(current?.status) ? current.id : undefined
      setDraft({ initial, categories, purchaseId })
    } catch (e) {
      setToast(e.message || 'Не удалось открыть список. Повторите попытку.')
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="pantry pantry--list pantry--menu">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />
        <main className="content">
          {groupId && <nav className="ready-tabs" aria-label="Разделы меню">
            <Link to="/menu" aria-current={!ready ? 'page' : undefined}>План готовки</Link>
            <Link to="/menu?ready=1" aria-current={ready ? 'page' : undefined}>Что съесть</Link>
          </nav>}
          <MealMembers.Provider value={roster}>
          {roster.state === 'failed' && <p role="alert">Не удалось загрузить участников. Доступен общий план.
            <button className="btn btn--ghost" onClick={roster.reload}>Повторить</button></p>}
          {!groupId ? <p role="alert">Для планирования нужна семейная группа.</p> :
            ready ? <Leftovers groupId={groupId} initialAdd={search.get('add') === '1'} /> :
            <MealCalendar key={`${groupId}:${catalog}:${planner}`} groupId={groupId} onAdd={openPurchase}
              defaultOpen initialCatalogOpen={catalog} allowPlanner initialPlanner={catalog ? '' : planner} />}
          </MealMembers.Provider>
          <Link className="btn btn--ghost" to="/shopping"><CartIcon />Перейти к покупкам</Link>
        </main>
      </div>
      <PantryDock />
      {draft && <AddPurchaseDialog {...draft} groupId={groupId} onClose={() => setDraft(null)}
        onCreated={item => {
          setDraft(null)
          setToast(`«${displayProductName(item.name)}» добавлен в список`)
          notifyPurchaseChanged()
        }} />}
      <div className={`toast${toast || pending ? ' is-visible' : ''}`} role="status">
        {pending ? 'Открываем список…' : toast}
      </div>
    </div>
  )
}
