import test from 'node:test'
import assert from 'node:assert/strict'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

test('Импорт: оба входа и предварительная форма доступны без камеры и без обращения к серверу', async () => {
  const vite = await createServer({
    configFile:false, appType:'custom', cacheDir:join(tmpdir(),'pd-scan-tests'),
    server:{middlewareMode:true,hmr:false}, optimizeDeps:{noDiscovery:true,include:[]},
    oxc:{jsx:{runtime:'automatic'}},
  })
  try {
    const {AuthContext} = await vite.ssrLoadModule('/src/auth/authContext.js')
    const {RecognitionReview} = await vite.ssrLoadModule('/src/components/RecognitionReview.jsx')
    const {AddProductDialog} = await vite.ssrLoadModule('/src/components/AddProductDialog.jsx')
    const {CheckoutDialog} = await vite.ssrLoadModule('/src/components/CheckoutDialog.jsx')
    const render = (Component,props) => renderToStaticMarkup(h(AuthContext.Provider,
      {value:{user:{id:7,groups:[{id:1,data_mode:'real'}]}}},
      h(Component,{groupId:1,places:[],products:[],categories:[],units:[],...props})))
    const add = render(AddProductDialog)
    for (const label of ['Чек','Голос','Вручную']) assert.ok(add.includes(label))
    const checkout = render(CheckoutDialog,{purchaseId:5,items:[{id:1,name:'Рис',quantity:0.5,unit:'кг'}]})
    assert.match(checkout,/Чек, фото, штрихкод или голос/)
    const scan = render(RecognitionReview,{pantry:true})
    for (const label of ['Фото чека','QR чека','Штрихкод','Фото этикетки','Срок с упаковки','Голос или текст'])
      assert.ok(scan.includes(label))
    assert.doesNotMatch(scan,/Продукт по фото/)
    assert.match(scan,/Добавить строку вручную/)
    assert.doesNotMatch(scan,/Зачислить в кладовую/)
    const voice = render(RecognitionReview,{initialMode:'voice'})
    assert.match(voice,/Введите товары текстом/)
    assert.match(voice,/Разобрать заметку/)
    const photo = render(RecognitionReview,{pantry:true,receiptOnly:true})
    assert.match(photo,/Снять чек/)
    assert.match(photo,/Выбрать фото/)
    assert.match(photo,/QR-код не нужен/)
    assert.match(photo,/Выбрать PDF/)
    assert.match(photo,/accept="application\/pdf,.pdf"/)
    assert.equal((photo.match(/type="file"/g)||[]).length,3)
    assert.equal((photo.match(/capture="environment"/g)||[]).length,1)
    assert.match(photo,/disabled="">Распознать товары/)
    assert.doesNotMatch(photo,/QR чека|Штрихкод|textarea|Зачислить в кладовую/)
  } finally { await vite.close() }
})
