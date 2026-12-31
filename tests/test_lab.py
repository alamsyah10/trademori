from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from trademori import lab


class LabTests(TestCase):
    def test_bounds(self):
        data = dict(action="run", end="2024-05-01", days=90, hours=[8], train=60, test=30,
                    reserve=0, minimum=2, capital=5000, fee=".05", slip=".05", spread=0)
        self.assertIn("--train",lab.command(data))
        for invalid in (dict(hours=[8,8]),dict(hours=[True]),dict(action="order"),
                        dict(reserve=1),dict(minimum=0),dict(fee="NaN"),dict(days=800)):
            with self.assertRaises(ValueError):
                lab.command(dict(data,**invalid))

    def test_empty_read_only(self):
        with TemporaryDirectory() as folder, patch.object(lab.research,"DATA",Path(folder)):
            self.assertEqual(lab.catalog()["items"], [])
            self.assertFalse(list(Path(folder).iterdir()))
