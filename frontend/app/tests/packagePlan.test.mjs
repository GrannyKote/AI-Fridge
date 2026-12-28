import test from 'node:test'
import assert from 'node:assert/strict'
import { suggestPackages, packageShare } from '../src/lib/packages.js'

test('Дефицит 300 г, пачка 250 г, резерв отдельный от округления', () => {
  const pack = {size:'0,25', unit:'кг', count:1}
  assert.deepEqual(suggestPackages(300,pack,'г'), {count:2,total:500,reserve:0,surplus:200,rounding:200})
  assert.deepEqual(suggestPackages(300,pack,'г','210'), {count:3,total:750,reserve:210,surplus:450,rounding:240})
  assert.equal(pack.count,1)
  assert.equal(suggestPackages(300,pack,'мл'),null)
  assert.equal(suggestPackages(300,pack,'г',-1),null)
})

test('Дробный объём без лишней упаковки', () => {
  assert.equal(suggestPackages(0.1,{unit:'мл',size:100},'л','0,2').count,3)
})
test('Доля от одной упаковки не зависит от количества упаковок', () => {
  const pack = {size:500, count:3, unit:'г'}
  assert.equal(packageShare(pack,'г',30,1500),150)
  assert.equal(packageShare(pack,'кг','12,5',1.5),0.0625)
  assert.equal(packageShare(pack,'г',30,100),null)
  assert.equal(packageShare(pack,'мл',30,1500),null)
  assert.equal(packageShare({size:3,count:1,unit:'шт'},'шт',50,3),null)
})
