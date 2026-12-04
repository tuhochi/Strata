"""Exercise the portable fix against both supported upstream directory layouts."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class StructuredPatch(unittest.TestCase):
    def command(self, *args, check=True):
        result = subprocess.run([sys.executable, str(ROOT / "fork/structured_patch.py"), *args],
                                capture_output=True, text=True)
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_apply_check_reapply_and_conflict_in_both_layouts(self):
        for ref, prefix in (("v0.2.11-p5", ""), ("v0.2.24-p1", "terminal/")):
            with self.subTest(ref=ref), tempfile.TemporaryDirectory(prefix="schema-port-") as temp:
                target = Path(temp) / "source"
                subprocess.run(["git", "worktree", "add", "--detach", str(target), ref],
                               cwd=ROOT, check=True, capture_output=True)
                try:
                    result = self.command("--target", str(target), "--check")
                    self.assertIn("applies cleanly", result.stdout)
                    self.assertFalse(subprocess.check_output(["git", "diff"], cwd=target))
                    server = target / (prefix + "serve/server.py")
                    original = server.read_text()
                    server.write_text(original.replace("def _with_constraint(", "def different_constraint("))
                    conflict = server.read_bytes()
                    result = self.command("--target", str(target), check=False)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(server.read_bytes(), conflict)
                    self.assertFalse((target / (prefix + "serve/format_trace.py")).exists())
                    server.write_text(original)
                    self.command("--target", str(target))
                    first = subprocess.check_output(["git", "diff", "--binary"], cwd=target)
                    trace = target / (prefix + "serve/format_trace.py")
                    digest = hashlib.sha256(trace.read_bytes()).hexdigest()
                    result = self.command("--target", str(target))
                    self.assertIn("already applied", result.stdout)
                    self.assertEqual(first, subprocess.check_output(["git", "diff", "--binary"], cwd=target))
                    self.assertEqual(digest, hashlib.sha256(trace.read_bytes()).hexdigest())
                    self.assertIn("X-Strata-Request-ID", server.read_text())
                    if prefix:
                        self.assertIn("self._bounded_pretty_json(req)", server.read_text())
                        self.assertIn("pass_n = 0", server.read_text())
                finally:
                    subprocess.run(["git", "worktree", "remove", "--force", str(target)],
                                   cwd=ROOT, check=True, capture_output=True)

    def test_checksum_error_precedes_any_target_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tools = root / "fork"
            (tools / "patches").mkdir(parents=True)
            shutil.copy2(ROOT / "fork/structured_patch.py", tools / "structured_patch.py")
            (tools / "patches/structured-output.patch").write_bytes(b"corrupt")
            (tools / "patches/structured-output.json").write_text(json.dumps({"sha256": "0" * 64}))
            target = root / "target"
            target.mkdir()
            result = subprocess.run([sys.executable, str(tools / "structured_patch.py"),
                                     "--target", str(target)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("checksum", result.stderr)
            self.assertEqual(list(target.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
