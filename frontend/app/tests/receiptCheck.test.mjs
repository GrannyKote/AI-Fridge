import test from 'node:test'
import assert from 'node:assert/strict'
import { receiptCheck } from '../src/lib/receiptCheck.js'

const show = (papers, prices, qr = null) => receiptCheck(papers,qr,prices.map(price => ({price}))).join('\n')

test('Бумажный чек: сумма всех строк до правок не зависит от выбора и правок', () => {
  const papers = [{total:150.15, prices:[100.1,50.05]}]
  const original = show(papers,[])
  assert.match(original,/ИТОГО по чеку: 150,15 ₽/)
  assert.match(original,/Распознано до правок: 150,15 ₽. Сумма совпадает с итогом чека/)
  assert.match(original,/Товары не отмечены/)
  const fewer = show(papers,['100,10'])
  assert.match(fewer,/Отмечено с учётом правок: 100,10 ₽. Это на 50,05 ₽ меньше итога чека/)
  assert.doesNotMatch(fewer,/пропущенные строки/)
  const changed = show(papers,['100,11','50.05'])
  assert.match(changed,/на 0,01 ₽ больше итога чека/)
  assert.match(changed,/Распознано до правок: 150,15 ₽/)
  assert.equal(show(papers,[]),original)
})

test('Скидка или пропуск не распределяются по ценам; ручная правка сверяется отдельно', () => {
  const check = show([{total:80, prices:[89.91]}],['80,00'])
  assert.match(check,/Распознано до правок: 89,91 ₽. Это на 9,91 ₽ больше итога чека/)
  assert.match(check,/пропущенные строки, повторы и скидки/)
  assert.match(check,/Отмечено с учётом правок: 80,00 ₽. Сумма совпадает с итогом чека/)
})

test('Только целые копейки, включая ноль и суммы без ошибок двоичного округления', () => {
  const small = show([{total:0.3, prices:[0.1,0.2]}],['0,10','0.2'])
  assert.equal(small.match(/совпадает/g).length,2)
  assert.match(show([{total:0,prices:[0]}],['0']),/0,00 ₽. Сумма совпадает/)
  const large = show([{total:'90071992547409.93',prices:['90071992547409.92','0.01']}],['90071992547409.92'])
  assert.match(large,/совпадает с итогом чека/)
  assert.match(large,/на 0,01 ₽ меньше/)
})

test('Без цены или с неверной точностью не выдаём частичную сумму за полную', () => {
  for (const price of [null,undefined,'', ' ', '-0.01','1,005','2e2','1 2',Infinity,NaN]) {
    const check = show([{total:5,prices:[5,price]}],['5',price],{total:5})
    assert.match(check,/не хватает цен/)
    assert.match(check,/точностью до копейки/)
    assert.doesNotMatch(check,/совпадает|больше|меньше/)
  }
  const corrected = show([{total:5,prices:[null]}],['5'])
  assert.match(corrected,/не хватает цен/)
  assert.match(corrected,/Отмечено.*совпадает/)
})

test('QR не заменяет бумажный итог и продолжает работать независимо', () => {
  const check = show([{total:58.99, prices:[59]}],['59'],{total:59})
  assert.match(check,/Итоги на бумаге и в QR расходятся/)
  assert.match(check,/Отмечено.*0,01 ₽ больше итога чека.*совпадает с итогом QR/)
  assert.match(show([],['59'],{total:60}),/1,00 ₽ меньше итога QR/)
  assert.equal(show([],[],{total:60}),'')
  assert.equal(show([],['59']),'')
})

test('Нет уверенного ИТОГО или несколько снимков с разными итогами', () => {
  const unknown = show([{total:null,prices:[20]}],['20'],{total:20})
  assert.match(unknown,/однозначно прочитать ИТОГО/)
  assert.match(unknown,/совпадает с итогом QR/)
  assert.doesNotMatch(unknown,/совпадает с итогом чека/)
  const conflicting = show([{total:20,prices:[20]},{total:25,prices:[25]}],['45'])
  assert.match(conflicting,/разные итоги/)
  assert.doesNotMatch(conflicting,/ИТОГО по чеку: 45|совпадает/)
})
