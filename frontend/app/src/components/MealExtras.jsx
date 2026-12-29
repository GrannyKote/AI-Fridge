import { useEffect, useRef, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { ingredientOptions } from '../lib/ingredientOptions.js'

async function thumbnail(file) {
  if (!['image/jpeg','image/webp','image/png'].includes(file.type) || file.size > 8*1024*1024)
    throw Error('Выберите JPEG, PNG или WebP до 8 МБ.')
  const bitmap = await createImageBitmap(file)
  try {
    const canvas = document.createElement('canvas')
    const k = Math.min(1,480 / Math.max(bitmap.width, bitmap.height))
    canvas.width = Math.max(1,Math.round(bitmap.width*k))
    canvas.height = Math.max(1,Math.round(bitmap.height*k))
    canvas.getContext('2d').drawImage(bitmap,0,0,canvas.width,canvas.height)
    const photo = canvas.toDataURL('image/jpeg',0.74)
    if (photo.length > 200000) throw Error('Попробуйте фото меньшего размера.')
    return photo
  } finally { bitmap.close() }
}

export function MealExtras({groupId,draft,setDraft,busy,setBusy,saving}) {
  const [stock, setStock] = useState([])
  const [error, setError] = useState('')
  const active = useRef(false)
  useEffect(() => {
    let live = true
    active.current = true
    pantryApi.products(groupId).then(rows => { if (live) setStock(rows) })
      .catch(() => { if (live) setStock(null) })
    return () => { live = false; active.current = false }
  },[groupId])
  async function pick(event) {
    const [file] = event.target.files
    event.target.value = ''
    if (!file || busy || saving) return
    setBusy(true)
    setError('')
    try {
      const photo = await thumbnail(file)
      if (active.current) setDraft(current => current && ({...current,photo}))
    } catch (e) {
      setError(e.name === 'Error' ? e.message : 'Не удалось открыть изображение.')
    } finally { if (active.current) setBusy(false) }
  }
  const suggestions = (draft.ingredients || []).flatMap((item,index) =>
    ingredientOptions(item,stock || [],draft.planned_at?.slice(0,10)).map(option => ({...option,index,item})))
  return <div className="meal-extras">
    {!stock && <p>Кладовая недоступна. Состав можно изменить вручную.</p>}
    {!!suggestions.length && <details><summary>Варианты из кладовой ({suggestions.length})</summary>
      <p>Проверьте состав, аллергены, количество и способ приготовления. Выбор изменит только черновик.</p>
      {suggestions.map(({item,index,name,similar}) =>
        <button type="button" key={index+':'+name} onClick={() => setDraft({...draft,
          ingredients:draft.ingredients.map((row,n) => n === index ? {...row,name} : row)})}>
          {similar ? 'Уточнить' : 'Заменить'}: {item.name} → {name}
        </button>)}
    </details>}
    <details><summary>Фото и приготовление{draft.photo || draft.instructions ? ' · добавлено' : ''}</summary>
      <label>Как приготовить<textarea rows="5" maxLength={4000} value={draft.instructions || ''}
        onChange={e => setDraft({...draft,instructions:e.target.value})} /></label>
      <label>Фото для семьи (до 8 МБ)<input type="file" disabled={busy || saving}
        accept="image/jpeg,image/png,image/webp" onChange={pick} /></label>
      {busy && <p role="status">Уменьшаем фото…</p>}
      {error && <p role="alert">{error}</p>}
      {draft.photo && <><img src={draft.photo} alt="Фото рецепта" width="160" />
        <button type="button" disabled={busy || saving} onClick={() => setDraft({...draft,photo:null})}>Удалить фото</button></>}
    </details>
  </div>
}
