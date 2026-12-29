import test from 'node:test'
import assert from 'node:assert/strict'
import {
  changeText, costText, money, purchaseComparison, reportPeriod, reportRange, reportToday,
} from '../src/lib/insights.js'

test('Период отчёта: Москва, февраль високосного года и одна неделя в двух годах', () => {
  assert.equal(reportToday(new Date('2026-12-31T21:05:00Z')),'2027-01-01')
  assert.deepEqual(reportPeriod('month','2024-02-15'),{
    start:'2024-02-01',end:'2024-02-29',previous:'2024-01-01',next:'2024-03-01',
  })
  const week = {start:'2026-12-28',end:'2027-01-03',previous:'2026-12-21',next:'2027-01-04'}
  for (const date of ['2026-12-28','2027-01-01','2027-01-03']) {
    assert.deepEqual(reportPeriod('week',date),week)
  }
  assert.equal(reportPeriod('month','2026-02-29'),null)
  assert.equal(reportPeriod('week',''),null)
})

test('Неизвестная сумма не отображается как нулевая', () => {
  assert.equal(money(null),'Нет суммы')
  assert.match(money(0),/^0\s₽/)
  assert.match(money(10.25),/^10,25\s₽/)
})

test('Текущие неделя и месяц ограничены сегодняшним днём, будущий отчёт недоступен', () => {
  const today = '2027-01-02'
  assert.equal(reportRange('week','2026-12-30',today).end,today)
  assert.equal(reportRange('month','2027-01-01',today).end,today)
  assert.equal(reportRange('month','2026-12-01',today).end,'2026-12-31')
  assert.equal(reportRange('month','2027-02-01',today),null)
})

test('Нет операций, нет цен и частичное покрытие не дают ложной разницы', () => {
  const full = {amount:0,priced:1,missing:0}
  const partial = {amount:120,priced:2,missing:1}
  const empty = {amount:null,priced:0,missing:0}
  assert.equal(costText(empty),'Нет записей')
  assert.equal(costText({...empty,missing:2}),'Нет цен')
  assert.match(costText(partial),/неполная сумма/)
  assert.match(costText(full),/^0/)
  assert.equal(changeText(full,empty,null),'Недостаточно данных')
  assert.equal(changeText(full,partial,-120),'Не все цены известны')
  assert.equal(changeText(full,full,0),'Без изменений')
  assert.match(changeText({...full,amount:5},full,5),/^Больше на 5/)
  assert.match(changeText(full,{...full,amount:15},-15),/^Меньше на 15/)
})

test('Закупка: нет утверждения, внеплановый товар и замена отличаются от нуля', () => {
  const item = {name:'Кефир',planned:null,actual:0.25,unit:'л'}
  assert.equal(purchaseComparison(item),'Нет утверждённого количества · Куплено: 0,25 л')
  assert.match(purchaseComparison({...item,unplanned:true}),/^Вне плана/)
  assert.equal(purchaseComparison({...item,planned:1,replaced:'Молоко'}),'План: 1 л · Куплено: 0,25 л')
  assert.equal(purchaseComparison({...item,planned:1,actual:0}),'План: 1 л · Куплено: 0 л')
})
