import test from 'node:test'
import assert from 'node:assert/strict'
import { consumptionDraft } from '../src/lib/voiceConsume.js'

const rice = {id:1,name:'Рис',unit:'кг',remaining:0.1+0.2,best_before:'2027-01-02'}
const check = (s, rows=[rice]) => consumptionDraft(s,rows,'2027-01-01')
test('Пересчёт г в кг, ожидаемый остаток и запрет перерасхода',()=>{
  const result = check('Съели сто граммов риса.')
  assert.equal(result.waste,false)
  assert.deepEqual(result.options,[{product:rice,amount:0.1,expected:0.3,error:''}])
  assert.match(check('Съели 301 г риса').options[0].error,/Недостаточно/)
  assert.match(check('Спиши 100 мл риса').options[0].error,/Единицы/)
})
test('Порча и расход различаются, у партии без срока нет автоматического расхода',()=>{
  const milk = [{name:'Молоко',unit:'мл',remaining:500,best_before:null}]
  assert.match(check('Выпили поллитра молока',milk).options[0].error,/Срок/)
  const waste = check('Выбросили 0,5 л молока',milk)
  assert.equal(waste.waste,true)
  assert.equal(waste.options[0].amount,500)
  assert.equal(waste.options[0].error,'')
  assert.match(check('Выбросили 100 г риса',[{...rice,needs_review:true}]).options[0].error,/сверьте/)
})
test('Истёкший срок подсвечивается без запрета отметки. Перерасход по-прежнему запрещён',()=>{
  const yesterday = [{...rice,best_before:'2026-12-31'}]
  const used = check('Съели 100 г риса',yesterday).options[0]
  assert.equal(used.expired,true)
  assert.equal(used.error,'')
  assert.match(check('Съели 400 г риса',yesterday).options[0].error,/Недостаточно/)
  assert.ok(!check('Съели 100 г риса',[{...rice,best_before:'2027-01-01'}]).options[0].expired)
})
test('Не угадываем партию, команду, наименование и число',()=>{
  assert.equal(check('Спиши 50 г риса',[rice,{...rice,id:2}]).options.length,2)
  for (const bad of ['Съели рис','Спиши 20 г риса и 50 г сыра','Купили 200 г риса',
                     'Съели 20 г риса басмати','Съели 0 г риса','Съели -10 г риса'])
    assert.throws(()=>check(bad))
})
