import test from 'node:test'
import assert from 'node:assert/strict'
import {captureForm,isReceiptPdf,validatePhoto} from '../src/lib/importReview.js'

test('PDF доступен только для чека и не передаёт имя файла или соседний текст',()=>{
  for (const type of ['application/pdf','']) {
    const file=new File(['%PDF-1.7'],'private-name.PDF',{type})
    assert.ok(isReceiptPdf(file))
    const body=captureForm('receipt',file,'не отправлять')
    assert.deepEqual([...body.keys()],['file'])
    assert.equal(body.get('file').name,'receipt.pdf')
    for (const mode of ['qr','barcode','expiry','product','appearance'])
      assert.throws(()=>captureForm(mode,file,''))
  }
  assert.ok(!isReceiptPdf(null))
  for (const size of [0,8*1024*1024+1])
    assert.throws(()=>validatePhoto({type:'application/pdf',size},'receipt'),/8 МиБ/)
})
