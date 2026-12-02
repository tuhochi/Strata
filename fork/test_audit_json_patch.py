"""The JSON source audit supports both historical and split source layouts."""
from pathlib import Path
import tempfile
import unittest

from fork.audit_json_patch import terminal_source


class AuditSourceLayout(unittest.TestCase):
    def test_split_checkout_uses_terminal(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'terminal' / 'serve').mkdir(parents=True)
            self.assertEqual(terminal_source(root), root / 'terminal')

    def test_historical_checkout_and_terminal_directory_still_work(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'serve').mkdir()
            self.assertEqual(terminal_source(root), root)

    def test_unrelated_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(SystemExit, 'No Terminal serve source'):
                terminal_source(folder)
