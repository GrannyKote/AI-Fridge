import base64
from io import BytesIO
import unittest
from PIL import Image
from app.routers.meals import Plan


def photo(size):
    buf = BytesIO()
    Image.new("RGB", (size, 5), "navy").save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue() + b"extra bytes").decode()


class RecipePhotoTest(unittest.TestCase):
    def test_thumbnail(self):
        args = dict(name="Плов", planned_at="2028-05-05T12:00", portions=2,
                    ingredients=[dict(name="Рис", unit="г")])
        old = Plan(**args).snapshot()
        self.assertNotIn("photo", old)
        self.assertIsNone(old["ingredients"][0]["amount"])
        data = Plan(**args, instructions=" Промыть рис ", photo=photo(480),
                    template_id=34, save_recipe=True).snapshot()
        self.assertEqual(data["instructions"], "Промыть рис")
        self.assertNotIn(b"extra bytes", base64.b64decode(data["photo"].split(",")[1]))
        for bad in ("data:text/html,xxx", "data:image/jpeg;base64,YWJj", photo(481), "X"*200001):
            with self.assertRaises(ValueError):
                Plan(**args, photo=bad)
