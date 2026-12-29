import unittest
from app.services.recognition import preview, Unreadable


class DamagedMeasure(unittest.TestCase):
    def test_missing_digit_does_not_discard_purchase_or_invent_weight(self):
        line = "Рис @,3 кг 42,00"
        draft = preview("receipt", "Филе куриное 1 кг 300,00\n" + line + "\nИТОГО 342,00")
        self.assertEqual(draft["receipt_total"], 342)
        self.assertEqual(len(draft["items"]), 2)
        self.assertEqual(draft["items"][1], dict(raw=line, name="Рис", quantity=None, unit=None, price=42))

    def test_contacts_headings_and_unpriced_noise_remain_excluded(self):
        for line in ("Чек @,3 кг 42,00", "abc@example.org 42,00", "Рис @,3 кг",
                     "Цена @,3 кг 42,00", "Рис @,3 кг 42,00 abc@example.org"):
            with self.assertRaises(Unreadable):
                preview("receipt", line)
