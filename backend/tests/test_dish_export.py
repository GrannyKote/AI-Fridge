from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from export_dishes import export


class ExportTest(unittest.TestCase):
    def test_standalone_catalog(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.sqlite"
            export(path)
            with self.assertRaises(FileExistsError):
                export(path)
            with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro",uri=True)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                self.assertEqual(db.execute("""
                    SELECT count(*), count(distinct dish_id), count(distinct ingredient)
                    FROM per_portion WHERE dish_id BETWEEN 1 AND 80
                """).fetchone(), (380, 80, 85))
                self.assertEqual(db.execute("SELECT amount*4,unit FROM per_portion WHERE dish=? AND ingredient=?",
                    ("Куриный плов","Рис")).fetchone(), (360,"г"))
