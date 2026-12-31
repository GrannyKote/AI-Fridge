"""Проверки HTTP-сценариев с изолированной временной SQLite-базой."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app


def prediction(name, score=0.784):
    """Собрать исходное предсказание для проверки неизменности оценок."""
    return dict(raw_text=f"{name} 2 шт", proposed_name=name, read_score=score,
                match_score=0.63, method="ocr", quantity=2, unit="шт", price=45.0)


class ReviewTest(unittest.TestCase):
    def setUp(self):
        """Создать новый журнал без подключения к приложению или ML-весам."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "data.sqlite"
        self.client = create_app(self.db).test_client()

    def open(self, lines):
        """Проверить загрузку файла и вернуть адрес разбора и ID его строк."""
        with patch("recognize.recognize", return_value=("test-ocr", lines)):
            response = self.client.post("/api/drafts?source=file", data=b"%PDF-fixture")
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        draft = response.get_json()
        return f"/api/drafts/{draft['id']}", [r["id"] for r in draft["lines"]]

    def test_recipe_separate_from_purchases(self):
        with patch("prepare._gray"), patch("recognize._ocr", return_value=[
            ("На 4 порции", [.8]), ("Рис 300 г", [.9])
        ]):
            result = self.client.post("/api/recipe-text", data=b"\xff\xd8\xfffixture")
        self.assertEqual(result.json, {"text":"На 4 порции\nРис 300 г"})
        self.assertEqual(self.client.get("/api/drafts").json, [])
        self.assertEqual(self.client.post("/api/recipe-text", data=b"bad").status_code, 415)

    def test_barcode_roundtrip(self):
        import cv2
        import numpy as np
        # EAN-13 4006381333931, паритет левой половины LGLLGG.
        left = "0001101 0011001 0010011 0111101 0100011 0110001 0101111 0111011 0110111 0001011".split()
        right = [i.translate(str.maketrans("01", "10")) for i in left]
        bits = "0"*12 + "101" + "".join(
            left[int(n)] if p=="L" else right[int(n)][::-1] for n,p in zip("006381","LGLLGG")
        ) + "01010" + "".join(right[int(n)] for n in "333931") + "101" + "0"*12
        image = np.tile(np.repeat([255-int(v)*255 for v in bits], 4), (144,1)).astype("uint8")
        data = cv2.imencode(".png", image)[1].tobytes()
        def scan():
            return self.client.post("/api/drafts?source=barcode", data=data).json
        first = scan()
        row, = first["lines"]
        self.assertEqual(row["raw_text"], "4006381333931")
        self.assertFalse(row["selected"])
        path = f"/api/drafts/{first['id']}"
        self.client.patch(path + f"/lines/{row['id']}", json=dict(final_name="Рис", selected=True))
        self.assertFalse(scan()["lines"][0]["selected"])
        self.client.post(path + "/confirm")
        repeat, = scan()["lines"]
        self.assertEqual(repeat["proposed_name"], "Рис")
        self.assertIsNone(repeat["quantity"])

    def test_label_corrections(self):
        with patch("recognize.prepare._gray", return_value=None), patch(
            "recognize._ocr", return_value=[("МОЛОКО 900 мл", [.98]), ("Рис 1 кг", [.95])]
        ), patch("recognize.version", return_value="test") as version:
            response = self.client.post("/api/drafts?source=label", data=b"\xff\xd8\xfffixture")
        self.assertEqual(response.status_code, 201)
        version.assert_called_once_with("easyocr")
        result = response.json
        self.assertFalse(result["has_original"])
        milk, rice = result["lines"]
        self.assertEqual((milk["quantity"], milk["unit"], milk["price"]), (900, "мл", None))
        url = f"/api/drafts/{result['id']}"
        line = url + f"/lines/{milk['id']}"
        amount = dict(quantity=0.93, unit="л", price=79)
        for bad in [dict(quantity=-1), dict(price=True), dict(unit="???")]:
            self.assertEqual(self.client.patch(line, json={"amount":amount | bad}).status_code, 400)
        self.assertEqual(self.client.patch(line, json={"amount":amount}).status_code, 200)
        self.client.patch(url + f"/lines/{rice['id']}", json={"deleted":True})
        self.client = create_app(self.db).test_client()
        item, = self.client.post(url + "/confirm").json["items"]
        self.assertEqual(item, dict(amount, name="молоко", line_id=milk["id"]))
        self.assertEqual(self.client.patch(line, json={"amount":amount}).status_code, 409)

    def test_correct_restart_repeat_confirm(self):
        """Проверить автосохранение, неизменность предсказания и повторную выдачу."""
        url, (i,) = self.open([prediction("малако")])
        self.assertEqual(self.client.patch(f"{url}/lines/{i}",
                                          json={"final_name": "молоко"}).status_code, 200)
        self.client = create_app(self.db).test_client()
        row, = self.client.get(url).json["lines"]
        self.assertEqual((row["proposed_name"], row["final_name"]), ("малако", "молоко"))
        self.assertEqual(self.client.get("/api/feedback").json, [])
        result = self.client.post(url + "/confirm").json
        self.assertEqual(result["items"][0]["name"], "молоко")
        self.assertRegex(result["operation_id"], r"^receipt_[0-9a-f]{32}$")
        self.assertEqual(result["source"], "file")
        self.assertNotIn("raw_text", result["items"][0])
        self.client = create_app(self.db).test_client()
        self.assertEqual(self.client.post(url + "/confirm").json, result)
        sample, = self.client.get("/api/feedback").json
        self.assertEqual((sample["label"], sample["target_name"], sample["proposed_name"]),
                         ("corrected", "молоко", "малако"))
        self.assertEqual((sample["read_score"], sample["match_score"]), (0.784, 0.63))
        self.assertEqual(self.client.patch(f"{url}/lines/{i}",
                                          json={"deleted": True}).status_code, 409)

    def test_delete_versus_skip_versus_accept(self):
        """Различить явное удаление, снятую галочку и принятую позицию."""
        url, (a, b, c) = self.open([prediction(x) for x in ("а", "б", "в")])
        for _ in range(2):
            self.assertEqual(self.client.patch(f"{url}/lines/{a}",
                                              json={"deleted": True}).status_code, 200)
        self.client.patch(f"{url}/lines/{b}", json={"selected": False})
        self.client = create_app(self.db).test_client()
        self.assertEqual([x["id"] for x in self.client.get(url).json["lines"]], [b, c])
        self.assertEqual(self.client.patch(f"{url}/lines/{a}",
                                          json={"selected": True}).status_code, 404)
        result = self.client.post(url + "/confirm").json
        self.assertEqual([x["line_id"] for x in result["items"]], [c])
        export = self.client.get("/api/feedback").json
        self.assertEqual([(x["label"], x["target_name"]) for x in export],
                         [("deleted", None), ("accepted", "в")])

    def test_empty_manual_and_missing_match(self):
        """Не подменять отсутствие оценки нулём или ручную запись предсказанием."""
        item = dict(prediction("фрукт", score=0), proposed_name=None, match_score=None)
        url, (i,) = self.open([item])
        line = f"{url}/lines/{i}"
        self.assertFalse(self.client.get(url).json["lines"][0]["selected"])
        self.client.patch(line, json={"selected": True})
        self.assertEqual(self.client.post(url + "/confirm").status_code, 422)
        self.client.patch(line, json={"final_name": "киви"})
        self.assertEqual(self.client.post(url + "/lines", json={"final_name": "сок"}).status_code,
                         201)
        self.assertEqual(len(self.client.post(url + "/confirm").json["items"]), 2)
        sample, = self.client.get("/api/feedback").json
        self.assertEqual(sample["read_score"], 0)
        self.assertIsNone(sample["match_score"])
        empty, _ = self.open([])
        self.assertEqual(self.client.post(empty + "/confirm").json, {"items": []})

    def test_keep_bounds_saves_original_and_prepared(self):
        """Сохранить снимок для обучения границ; PDF без prepared; голос отклонить."""
        png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x00\x00\x00\x00:~\x9bU\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02"
            b"\x00\x01\xe5'\xde\xfc\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        with patch("recognize.recognize", return_value=("test-ocr", [prediction("хлеб")])):
            photo = self.client.post("/api/drafts?source=photo", data=png)
        self.assertTrue(photo.get_json()["has_original"])
        kept = self.client.post(f"/api/drafts/{photo.get_json()['id']}/bounds")
        self.assertEqual(kept.status_code, 201, kept.get_data(as_text=True))
        self.assertEqual(kept.get_json()["prepared"], "prepared.png")
        listed = self.client.get("/api/bounds").json
        self.assertEqual(listed[-1]["draft_id"], photo.get_json()["id"])
        with patch("recognize.recognize", return_value=("test-ocr", [])):
            pdf = self.client.post("/api/drafts?source=file", data=b"%PDF-fixture")
        card = self.client.post(f"/api/drafts/{pdf.get_json()['id']}/bounds").json
        self.assertIsNone(card["prepared"])
        with patch("recognize.recognize", return_value=("test-asr", [])):
            voice = self.client.post("/api/drafts?source=voice", data=b"RIFF....WEBM")
        self.assertEqual(self.client.post(
            f"/api/drafts/{voice.get_json()['id']}/bounds").status_code, 422)

    def test_invalid_upload_and_patch(self):
        """Проверить, что неудачная загрузка или чужой ID не изменяют черновик."""
        self.assertEqual(self.client.post("/api/drafts?source=photo", data=b"bad").status_code,
                         415)
        self.assertEqual(self.client.get("/api/drafts").json, [])
        url, (i,) = self.open([prediction("хлеб")])
        other, _ = self.open([])
        self.assertEqual(self.client.patch(f"{other}/lines/{i}",
                                          json={"deleted": True}).status_code, 404)
        self.assertEqual(self.client.patch(f"{url}/lines/{i}",
                                          json={"read_score": 1.0}).status_code, 400)
        self.assertEqual(self.client.get(url).json["lines"][0]["read_score"], 0.784)
