import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { FeedbackDialog } from './FeedbackDialog.jsx'
import { PilotPanel } from './PilotPanel.jsx'
import terms from '../content/pilot-terms.md?raw'
import '../styles/pilotHelp.css'

function Instructions() {
  return <details>
    <summary>Как пользоваться приложением</summary>
    <h3>Блюда и покупки</h3>
    <p>В <Link to="/menu">«Меню»</Link> выберите дни, добавьте блюдо, укажите порции и состав.
      Чтобы использовать рецепт ещё раз, отметьте «Сохранить как новый рецепт».</p>
    <p>Нажмите «Сверить». Ноль означает, что продукта нет. Если не уверены, выберите «Не знаю».
      Перенесите недостающее кнопкой «В список покупок», проверьте категорию и количество.</p>
    <p>В <Link to="/shopping">«Покупках»</Link> назначьте дату закупки. В «Ещё» выберите «Согласовать список».
      Нажмите «Начать покупки», оставьте только купленное и уточните количество. Нажмите «Зачислить в кладовую».
      Для докупки снова выберите «Начать покупки». После готовки проверьте расход в карточке блюда.</p>
    <h3>Кладовая и аналитика</h3>
    <p>В <Link to="/pantry">«Кладовой»</Link> нажмите название, чтобы изменить продукт, или значок слева,
      чтобы выбрать несколько позиций. При выделении нажмите место хранения для переноса.
      Для обычной фильтрации снимите выбор. «Сбросить поиск и фильтры» вернёт все товары.</p>
    <p>Через значок приборов отметьте расход или остаток. Ошибочную операцию отмените в «Истории кладовой».
      В «Аналитике» выберите раздел и период. Прогноз сам продукты не списывает.</p>
  </details>
}

function DraftTerms() {
  const {hash} = useLocation()
  useEffect(() => {
    if (hash !== '#pilot-terms') return
    const target = document.getElementById('pilot-terms')
    target.open = true
    target.scrollIntoView({block:'start'})
  },[hash])
  return <details id="pilot-terms">
    <summary>Проект условий пилота и конфиденциальность</summary>
    {terms.trim().split(/\n\s*\n/).map((line,index) => line.startsWith('## ')
      ? <h3 key={index}>{line.slice(3)}</h3> : <p key={index}>{line}</p>)}
  </details>
}

export function PilotHelp() {
  const [open,setOpen] = useState(false)
  const [receipt,setReceipt] = useState('')
  return <>
    <section className="pilot-help" aria-label="Помощь и обратная связь">
      <Instructions />
      <DraftTerms />
      <button type="button" className="btn btn--ghost" aria-haspopup="dialog"
        onClick={() => { setReceipt(''); setOpen(true) }}>Оставить отзыв</button>
      <p role="status">{receipt} Ответ поддержки ищите в «Новостях» в шапке приложения.</p>
    </section>
    <PilotPanel />
    {open && <FeedbackDialog onClose={() => setOpen(false)} onSent={result => {
      setOpen(false)
      setReceipt(result?.id ? 'Обращение №' + result.id + ' отправлено.' : 'Обращение отправлено.')
    }} />}
  </>
}
