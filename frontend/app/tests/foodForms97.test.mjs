import test from 'node:test'
import assert from 'node:assert/strict'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { parseFoodVoice } from '../src/lib/foodVoice.js'
import { foodSources } from '../src/lib/foodEntry.js'

test('Сегодня: проверка фразы не сохраняет еду, не запускает микрофон и не скрывает просрочку',async()=>{
  const vite = await createServer({
    configFile:false,appType:'custom',cacheDir:join(tmpdir(),'pd-food97-tests'),
    server:{middlewareMode:true,hmr:false},optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {AuthContext} = await vite.ssrLoadModule('/src/auth/authContext.js')
    const {FoodVoice} = await vite.ssrLoadModule('/src/components/FoodVoice.jsx')
    const {FoodReview} = await vite.ssrLoadModule('/src/components/FoodReview.jsx')
    const {RecognitionReview} = await vite.ssrLoadModule('/src/components/RecognitionReview.jsx')
    const day='2026-12-29'
    const products=[{id:2,name:'Яйца',unit:'шт',remaining:10,best_before:day},
      {id:1,name:'Молоко',unit:'л',remaining:1,best_before:day}]
    const meal={id:1,name:'Каша',serving_g:200,remaining_g:600,remaining:3,version:1,best_before:'2026-12-28'}
    const render=(component,props)=>renderToStaticMarkup(h(AuthContext.Provider,
      {value:{user:{id:7,groups:[{id:1}]}}},h(component,{groupId:1,userId:7,day,...props})))
    const home=render(FoodVoice)
    assert.match(home,/Голосом или текстом/)
    assert.match(home,/Фото чека/)
    assert.doesNotMatch(home,/Слушаю|Съели ·|textarea/)
    const review=(phrase,meals=[meal])=>render(FoodReview,{draft:{
      ...parseFoodVoice(phrase),sources:foodSources(products,meals),day}})
    const breakfast=review('На завтрак съел порцию каши, два яйца и выпил 200 мл молока')
    for (const caption of ['Просрочено','1 порц. · 200 г','Спишется: 2 шт','Спишется: 0,2 л',
      'Кто ел','Завтрак','Изменить фразу','Съели · 3']) assert.ok(breakfast.includes(caption),caption)
    assert.doesNotMatch(breakfast,/disabled=""/)
    const ambiguous=review('Съел порцию каши',[meal,{...meal,id:5}])
    assert.match(ambiguous,/Есть несколько совпадений/)
    assert.match(ambiguous,/disabled="">Съели · 1/)
    const waste=review('Выбросил порцию каши')
    assert.match(waste,/Выбросили · 1/)
    assert.doesNotMatch(waste,/Кто ел|Приём пищи/)
    const buy=render(RecognitionReview,{initialItems:parseFoodVoice('Купил литр молока и десять яиц').items,
      pantry:true,products,places:[],categories:[],units:[]})
    assert.match(buy,/Проверить партии · 2 из 2/)
    assert.match(buy,/value="10"/)
    assert.doesNotMatch(buy,/Зачислить в кладовую|Фото чека/)
  } finally { await vite.close() }
})
