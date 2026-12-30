"""Synthetic round trip from the local JS editor to the actual Python --gold reader."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools import score_receipt_rows as scorer


EDITOR = Path(__file__).resolve().parents[2] / "frontend/app/src/lib/receiptLabels.js"


@unittest.skipUnless(shutil.which("node") and EDITOR.is_file(), "Requires Node and the frontend checkout")
class ReceiptGoldBridge(unittest.TestCase):
    def test_editor_export_private_score_and_unchanged_drafts(self):
        # Use the real editor functions, not a Python reimplementation of the export.
        script = r"""
import assert from 'node:assert/strict'
const {newLabels, blindTask, readLabels, joinItems, verifiedLabels} = await import(process.argv[1])
const rice = {name:'Рис', quantity:'0,300000', unit:'кг', rate:'140', price:'42,0'}
const tea = {name:'Чай', quantity:'1', unit:'шт', rate:'10', price:'10,00'}
const a = {...newLabels(), id:'qa_hidden_id', reviewer:'qa_author',
  text:'Рис 0,3 кг 42,00\r\nЧай 1 шт 10,00\r\nЧай 1 шт 10,00\r\nИТОГО 62,00',
  total:'62,00', items:[rice, tea, {...tea}]}
const b = {...readLabels(JSON.stringify(blindTask(a))), reviewer:'qa_partner',
  total:'62', items:[tea, {...tea}, {...rice, quantity:'0.3', rate:''}]}
const saved = JSON.stringify([a,b])
assert.throws(() => joinItems(a.items,2))
// Even a balanced total must not hide a merged occurrence.
const merged = {...b, items:[{...tea,quantity:'2',price:'20'},rice]}
assert.throws(() => verifiedLabels(a,merged,true))
assert.throws(() => verifiedLabels(a,b,false))
const gold = verifiedLabels(a,b,true)
const exported = JSON.stringify(gold)
assert.equal(JSON.stringify([a,b]),saved)
assert.throws(() => readLabels(exported))
gold[0].items[0].name = 'Изменено после выгрузки'
assert.equal(JSON.stringify([a,b]),saved)
assert.deepEqual(JSON.parse(saved).map(d => readLabels(JSON.stringify(d))),[a,b])
process.stdout.write(exported)
"""
        with TemporaryDirectory() as tmp:
            result = subprocess.run(
                ["node", "--input-type=module", "-e", script, EDITOR.as_uri()],
                cwd=tmp, capture_output=True, timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode())
            path = Path(tmp) / "qa_private_file.json"
            path.write_bytes(result.stdout)
            doc, = scorer.load(path)
            self.assertEqual(doc["review"], "verified")
            self.assertEqual(doc["total"], "62.00")
            self.assertEqual([item["quantity"] for item in doc["items"]], ["0.3", "1", "1"])
            self.assertEqual(doc["items"][1], doc["items"][2])
            self.assertIn("\r\n", doc["text"])
            self.assertNotIn(b"qa_author", result.stdout)
            self.assertNotIn(b"qa_partner", result.stdout)

            def score():
                run = subprocess.run(
                    [sys.executable, "-B", scorer.__file__, "--gold", str(path)],
                    cwd=tmp, capture_output=True, timeout=30,
                )
                for marker in (doc["id"], path.name, tmp, "Рис", "Чай"):
                    self.assertNotIn(marker, (run.stdout + run.stderr).decode())
                return run

            report = score()
            self.assertEqual(report.returncode, 0, report.stderr)
            self.assertEqual(json.loads(report.stdout)["expected"], 3)
            self.assertEqual(path.read_bytes(), result.stdout)
            # An edited file with a mismatched total must fail without logging its contents.
            path.write_text(json.dumps([dict(doc, total="62.01")], ensure_ascii=False), encoding="utf-8")
            rejected = score()
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b"")
