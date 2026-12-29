import test from 'node:test'
import assert from 'node:assert/strict'
import {captureForm} from '../src/lib/importReview.js'

test('Рамка передаётся только при явной обрезке фотографии чека',()=>{
  const image=new File(['sample'],'private.jpg',{type:'image/jpeg'})
  const crop=[.2,.95,.7,.05]
  for (const mode of ['receipt','bounds']) {
    const form=captureForm(mode,image,'private')
    assert.deepEqual([...form.keys()],['file'])
    assert.equal(form.get('file').name,'image')
  }
  const form=captureForm('receipt',image,'',crop)
  assert.deepEqual(JSON.parse(form.get('crop')),crop)
  assert.throws(()=>captureForm('receipt',null,'abc',crop))
  assert.throws(()=>captureForm('receipt',new File(['%PDF-'],'a.pdf',{type:'application/pdf'}),'',crop))
  assert.throws(()=>captureForm('product',image,'',crop))
})
