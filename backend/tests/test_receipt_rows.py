"""Independent scoring contract. No imports of the recognition service or database."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from tools import score_receipt_rows as rows


def gold(name="Тест", price="20.00"):
    return dict(name=name, quantity="2", unit="шт", price=price)


def item(name="Тест", price=20, **changes):
    return {**dict(name=name, quantity=2, unit="шт", price=price), **changes}


def document(*items):
    return dict(id="hidden-ref", text="hidden-input", total="20.00", items=list(items))


class RowScorer(unittest.TestCase):
    def compare(self, expected, actual):
        return rows.score([document(*expected)], lambda text: actual)

    def test_fixture_and_arithmetic(self):
        docs = rows.load()
        self.assertGreaterEqual(len(docs), 10)
        self.assertGreaterEqual(sum(len(doc["items"]) for doc in docs), 25)
        self.assertTrue(any(len({tuple(row.values()) for row in doc["items"]}) < len(doc["items"])
                            for doc in docs))
        for change in [dict(total="20.01"), dict(items=[]),
                       dict(items=[{**gold(), "unit": "ящик"}]),
                       dict(items=[{**gold(), "quantity": "NaN"}])]:
            with self.assertRaises(ValueError):
                rows.validate([{**document(gold()), **change}])

    def test_exact_occurrences_first(self):
        ref = [gold(), gold(), gold(price="22.00")]
        result = self.compare(ref, [item(price=22), item(), item()])
        self.assertEqual((result["tp"], result["exact_documents"], result["duplicate_excess"]), (3, 1, 0))
        result = self.compare(ref, [item(), item(price=22)])
        self.assertEqual((result["tp"], result["fn"], result["missing"]), (2, 1, 1))
        self.assertAlmostEqual(result["recall"], 2 / 3)
        result = self.compare(ref, [item(), item(), item(), item(price=22)])
        self.assertEqual((result["fp"], result["extra"], result["duplicate_excess"]), (1, 1, 1))
        self.assertEqual(result["precision"], 0.75)

    def test_exact_name_not_fuzzy_and_no_unit_conversion(self):
        result = self.compare([gold("Мёд лесной")], [item("  МЁД   лесной ")])
        self.assertEqual(result["tp"], 1)
        result = self.compare([gold("Мёд")], [item("Мед")])
        self.assertEqual(result["field_errors"]["name"], 1)
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (0, 1, 1))
        result = self.compare([{**gold(), "unit": "кг"}], [item(unit="г", quantity=2000)])
        self.assertEqual(result["field_errors"], dict(name=0, quantity=1, unit=1, price=0))
        self.assertEqual(result["field_error_rows"], 1)

    def test_repeated_name_price_error_and_extra(self):
        result = self.compare([gold(), gold(price="22.00")],
                              [item(price=22), item(price=22), item("Шум", price=45)])
        self.assertEqual((result["tp"], result["fp"], result["fn"]), (1, 2, 1))
        self.assertEqual(result["field_errors"]["price"], 1)
        self.assertEqual((result["extra"], result["missing"], result["duplicate_excess"]), (1, 0, 1))

    def test_no_cross_document_credit_or_reference_input(self):
        docs = [document(gold()), dict(document(gold()), id="second", text="separate")]
        called = []

        def predict(text):
            called.append(text)
            return [item(), item()] if text == "separate" else []

        result = rows.score(docs, predict)
        self.assertEqual(called, ["hidden-input", "separate"])
        self.assertEqual((result["tp"], result["fp"], result["fn"], result["exact_documents"]), (1, 1, 1, 0))
        self.assertEqual((result["precision"], result["recall"]), (0.5, 0.5))

    def test_empty_and_invalid_numbers(self):
        result = self.compare([gold()], [])
        self.assertEqual((result["precision"], result["recall"], result["missing"]), (0, 0, 1))
        for price in (None, "20.00", True, float("nan"), 20.01):
            result = self.compare([gold()], [item(price=price)])
            self.assertEqual(result["field_errors"]["price"], 1)

    def test_private_contract(self):
        doc = document(gold())
        with self.assertRaises(ValueError):
            rows.validate([doc], private=True)
        verified = {**doc, "review": "verified"}
        self.assertEqual(rows.validate([verified], private=True), [verified])
        with self.assertRaises(ValueError):
            rows.validate([verified, verified], private=True)
        with self.assertRaises(ValueError):
            rows.load(rows.FIXTURE)
        with self.assertRaises(ValueError):
            rows.unique([("price", "1.00"), ("price", "2.00")])

    def test_cli_strict_and_private_output(self):
        private = [{**document(gold("hidden-name")), "review": "verified"}]
        report = rows.score(private, lambda text: [])
        output = StringIO()
        with redirect_stdout(output), redirect_stderr(output), patch.object(rows, "load", return_value=private), \
                patch.object(rows, "run", return_value=report) as run:
            self.assertEqual(rows.main(["--gold", "hidden-file.json", "--strict"]), 1)
            self.assertEqual(rows.main([]), 0)
            def noisy_parser(documents):
                print("hidden-debug")
                raise ValueError("hidden-error")

            run.side_effect = noisy_parser
            self.assertEqual(rows.main(["--gold", "hidden-file.json"]), 2)
        self.assertNotIn("hidden", output.getvalue())
        self.assertNotIn("hidden", json.dumps(report))


class DocumentSplit(unittest.TestCase):
    def test_disjoint_whole_documents_stable_on_append_and_reorder(self):
        docs = rows.load()
        parts = rows.partition(docs)
        self.assertEqual({k: len(v) for k, v in parts.items()}, {"train": 9, "dev": 1, "test": 4})
        self.assertCountEqual([id(doc) for part in parts.values() for doc in part], list(map(id, docs)))
        more = rows.partition([document(gold()), *reversed(docs)])
        for key in rows.SPLITS:
            for doc in parts[key]:
                self.assertIn(doc, more[key])
                changed = dict(doc, id="changed", items=[], text="  " + doc["text"].upper())
                self.assertEqual(rows.partition([changed])[key], [changed])

    def test_duplicate_id_or_text_anywhere_rejected_before_prediction(self):
        docs = rows.load()
        original = dict(document(gold()), id="Ref-1", text="СЧЁТ\n  22")
        for duplicate in (dict(original, id=" ref-１ ", text="hidden-alternative"),
                          dict(original, id="another", text="счет\t22 ")):
            output = StringIO()
            with patch.object(rows, "load", return_value=[*docs, original, duplicate]), \
                    patch.object(rows, "run") as run, redirect_stdout(output), redirect_stderr(output):
                self.assertEqual(rows.main(["--gold", "hidden.json", "--split", "train"]), 2)
                run.assert_not_called()
            self.assertNotIn("hidden", output.getvalue())
            self.assertNotIn("СЧЁТ", output.getvalue())

    def test_only_selected_split_is_scored_and_default_unchanged(self):
        docs = rows.load()
        parts = rows.partition(docs)
        for selected in (None, *rows.SPLITS):
            expected = parts[selected] if selected else docs
            output = StringIO()
            args = ["--gold", "hidden.json", "--strict"]
            if selected:
                args.extend(["--split", selected])
            with patch.object(rows, "load", return_value=docs), \
                    patch.object(rows, "run", side_effect=lambda subset: rows.score(subset, lambda _: [])) as run, \
                    redirect_stdout(output):
                self.assertEqual(rows.main(args), 1)
                run.assert_called_once_with(expected)
            report = json.loads(output.getvalue())
            self.assertEqual(report["documents"], len(expected))
            self.assertEqual(report.get("split"), selected)
            self.assertEqual("split_documents" in report, bool(selected))
            self.assertNotIn("hidden", output.getvalue())

    def test_empty_split_fails_closed(self):
        docs = rows.partition(rows.load())["train"]
        with patch.object(rows, "load", return_value=docs), patch.object(rows, "run") as run, \
                redirect_stderr(StringIO()):
            self.assertEqual(rows.main(["--split", "test"]), 2)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
