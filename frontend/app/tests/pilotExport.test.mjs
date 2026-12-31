import assert from 'node:assert/strict'
import test from 'node:test'
import { pilotFiles } from '../src/lib/pilotExport.js'

const main = {wave:'main', started:160, n0:160, n1:131, n2:114, pending_first:0,
  pending_second:0, unknown_second:0, withdrawn_started:0, missing_start:0}

test('Закрытая волна: экспорт содержит только заданные показатели, без строк и формул из API', () => {
  const result = pilotFiles({...main, build:'=private', version:'private', login:'private'})
  assert.equal(result.csv, '\uFEFFN0;N1;N2\r\n160;131;114\r\n')
  assert.match(result.md, /75,18 %/)
  assert.match(result.md, /80,20 %/)
  assert.doesNotMatch(result.md, /private|подтверждена/)
  assert.match(pilotFiles({...main, n1:0, n2:0}).md, /H2 неопределённа/)
})

test('Малые ячейки, включая восстановимые по разности, не выгружаются', () => {
  for (const patch of [{n2:4}, {n1:159}, {n2:130}, {started:4,n0:4,n1:4,n2:4}])
    assert.deepEqual(Object.keys(pilotFiles({...main,...patch})), ['blocked'])
  assert.ok(pilotFiles({...main,n1:155,n2:150}).csv)
})

test('Репетиции, пропуски, несогласованные данные и открытые окна не выгружаются', () => {
  for (const patch of [{wave:'dry_run'}, {wave:'preliminary'}, {withdrawn_started:1},
    {missing_start:1}, {unknown_second:1}, {pending_first:1}, {pending_second:1},
    {n0:157}, {n1:'123'}, {n2:180}]) assert.equal(pilotFiles({...main,...patch}), null)
})
