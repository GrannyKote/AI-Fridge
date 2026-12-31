import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from app.services.storage import resolve_storage_place_id


class StorageDefaults(unittest.TestCase):
    def test_recipe_and_override(self):
        places = [SimpleNamespace(id=i, name=n) for i, n in enumerate(
            ["Шкаф", "Холодильник", "Бакалея", "Морозилка"], 1)]
        db = Mock()
        db.scalars.return_value = places
        db.get.side_effect = lambda model, key: places[key - 1]
        def locate(name, explicit=None):
            return resolve_storage_place_id(db, product=SimpleNamespace(id_storage_place=1),
                                            name=name, category="По рецепту", explicit_id=explicit)
        self.assertEqual(locate("Молоко"), 2)
        self.assertEqual(locate(" МОЛОКО 3,2% "), 2)
        self.assertEqual(locate("Сухое молоко"), 3)
        self.assertEqual(locate("Овсяные хлопья"), 3)
        self.assertEqual(locate("Молоко", 4), 4)
        self.assertEqual(locate("Молоковоз"), 1)
