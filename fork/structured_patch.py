"""Apply the checksum-pinned schema patch; refuse conflicts before changing files."""
import argparse
import difflib
import hashlib
import json
import re
from pathlib import Path
import subprocess


def prepare(target, payload):
    text = payload.decode()
    if not (target / "terminal/serve").is_dir():
        return payload
    # Upstream moved the Terminal and packaging into separate directories.
    for prefix in ("a/", "b/"):
        for old, new in (("requirements.txt", "terminal/requirements.txt"),
                         ("serve/", "terminal/serve/"),
                         ("packaging/locks/", "tools/packaging/locks/")):
            text = text.replace(prefix + old, prefix + new)
    # Newer upstream inserts a generation-pass counter before the existing loop.
    # Only adapt unchanged context; all actual changes still pass git apply --check.
    lines = (target / "terminal/serve/server.py").read_text().splitlines()
    anchor = "sampling = self._with_constraint(sampling, tools, thinking, force=forced)"
    index = next(i for i, line in enumerate(lines) if anchor in line)
    following = next((line for line in lines[index + 1:index + 7]
                      if line.strip().startswith("pass_n = 0")), lines[index + 1])
    if following.strip().startswith("pass_n = 0"):
        text = text.replace('                     while True:\n', ' ' + following + '\n')
    # Preserve newer model-specific sampling keys while moving mask before GENI's file.
    source = (target / "terminal/serve/server.py").read_text()
    # Reconstruct only this known header when checking an already-applied patch.
    current_header = re.search(r"^        head = .*\{'GENI' if embeddings else 'GEN'\}.*\n", source, re.M)
    if current_header and "if embeddings else" in current_header.group() and "GENI" in current_header.group():
        value = current_header.group()
        combined = "{'GENI' if embeddings else 'GEN'}"
        if combined in value:
            old_header = value.replace(combined, "GENI").rstrip('\n')[:-1] + ' {embeddings}" if embeddings else \\\n'
            old_header += value.replace(combined, "GEN").replace("        head = ", "            ")
            source = source.replace(value, old_header, 1)
            source = source.replace('if self.supports_mask else None', 'if self.supports_mask and not embeddings else None', 1)
            source = source.replace('        if embeddings:\n'
                '            head += f" {embeddings}"                       # GENI keys must precede its embedding path\n', '', 1)
    native = re.search(r'        head = f"GENI .*?\n            f"GEN .*?\n', source)
    if native is None:
        raise SystemExit("Native GENI header changed; review mask argument placement")
    old = native.group()
    sampling = re.search(r"\{self.sampling_keys\(.*\)\}", old.splitlines()[1]).group()
    header = '        head = f"{\'GENI\' if embeddings else \'GEN\'} {int(max_new)}' + sampling + '"\n'
    changed = source.replace(old, header, 1).replace(
        'if self.supports_mask and not embeddings else None', 'if self.supports_mask else None', 1)
    key = '            head += " mask=1"                               # the engine asks MQ before every window\n'
    changed = changed.replace(key, key + '        if embeddings:\n'
        '            head += f" {embeddings}"                       # GENI keys must precede its embedding path\n', 1)
    replacement = "".join(list(difflib.unified_diff(source.splitlines(True), changed.splitlines(True), n=1))[2:])
    hunks = list(re.finditer(r"^@@ .*?(?=^@@ |^diff --git |\Z)", text, re.M | re.S))
    native_hunks = [h for h in hunks if '-        head = f"GENI ' in h.group()]
    if len(native_hunks) != 1:
        raise SystemExit("Expected one native GENI header patch")
    hunk = native_hunks[0]
    text = text[:hunk.start()] + replacement + text[hunk.end():]
    # A newer upstream fixture still expects object-only validation without the
    # optional dependency. Port its expectation to the explicit request refusal.
    test_path = target / "terminal/serve/test_structured.py"
    tests = test_path.read_text()
    if "def test_array_root_must_not_become_a_successful_object" in tests:
        anchor = ('        with mock.patch.object(structured, "_jsonschema", False):\n'
                  '            code, reply = self.chat(\'[\' + json.dumps(STORY) + \']\', response_format=FORMAT)\n')
        at = tests.find(anchor)
        if at < 0:
            raise SystemExit("New upstream schema fixture changed; review its missing-validator expectation")
        line = tests[:at].count("\n") + 1
        method = re.search(r"^    def test_without_jsonschema_(?:an_object_is_still_required|schema_requests_are_rejected)", tests, re.M)
        if method is None:
            raise SystemExit("Missing validator fixture changed; review before applying")
        method_line = tests[:method.start()].count("\n")
        start = text.index("diff --git a/terminal/serve/test_structured.py")
        end = text.find("\ndiff --git ", start + 1)
        if end < 0:
            end = len(text)
        block = text[start:end]
        block = re.sub(r"@@ -183,12 \+183,10 @@", f"@@ -{method_line},12 +{method_line},10 @@", block, count=1)
        extra = (f"@@ -{line},5 +{line},5 @@\n" +
                 "".join(" " + value for value in anchor.splitlines(keepends=True)) +
                 '-            self.assertEqual(code, 502)\n'
                 '-            self.assertEqual(reply["error"]["code"], "structured_output_failed")\n'
                 '+            self.assertEqual(code, 400)\n'
                 '+            self.assertIn("requires the jsonschema package", reply["error"]["message"])\n \n')
        header = "+++ b/terminal/serve/test_structured.py\n"
        block = block.replace(header, header + extra, 1)
        text = text[:start] + block + text[end:]
    return text.encode()


def apply(target, check=False):
    root = Path(__file__).resolve().parent
    payload = (root / "patches/structured-output.patch").read_bytes()
    manifest = json.loads((root / "patches/structured-output.json").read_text())
    if hashlib.sha256(payload).hexdigest() != manifest["sha256"]:
        raise SystemExit("Structured-output patch checksum differs from its manifest")
    target = target.resolve()
    if not any((target / path).is_dir() for path in ("serve", "terminal/serve")):
        raise SystemExit("Target does not contain a Strata server")
    payload = prepare(target, payload)
    def git(*args):
        return subprocess.run(["git", "-C", str(target), "apply", *args, "-"],
                              input=payload, capture_output=True)
    if git("--reverse", "--check").returncode == 0:
        print("Structured-output fix already applied; no files changed.")
        return
    probe = git("--check")
    if probe.returncode:
        raise SystemExit("Structured-output fix conflicts; no files changed.\n" + probe.stderr.decode())
    if check:
        print("Structured-output fix applies cleanly; no files changed.")
        return
    result = git()
    if result.returncode:
        raise SystemExit(result.stderr.decode())
    print("Structured-output fix applied. Run fork/check-structured-output.sh before building.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    apply(args.target, args.check)
