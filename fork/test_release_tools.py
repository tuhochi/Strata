"""Exercise patch replay and installer refusal paths without network or model downloads."""
import os
import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class ReleaseTools(unittest.TestCase):
    @unittest.skipUnless((ROOT / '.git').exists(), 'requires developer Git checkout')
    def test_patch_replays_idempotently_and_rejects_modified_payload(self):
        # Verify the exported Git bytes too: autocrlf must not invalidate the manifest.
        committed = json.loads(subprocess.check_output(
            ['git', 'show', 'HEAD:fork/patches/manifest.json'], cwd=ROOT))
        payload = subprocess.check_output(
            ['git', 'show', 'HEAD:fork/patches/tool-constraints.patch'], cwd=ROOT)
        self.assertEqual(hashlib.sha256(payload).hexdigest(), committed['sha256'],
                         'committed patch bytes must match their pinned checksum')
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / 'upstream'
            subprocess.run(['git', 'worktree', 'add', '--detach', str(target), json.loads((ROOT / 'fork/release.json').read_text())['upstream_commit']], cwd=ROOT, check=True, capture_output=True)
            try:
                command = [sys.executable, str(ROOT / 'fork/patch.py'), '--target', str(target)]
                subprocess.run(command + ['--check'], check=True, capture_output=True)
                self.assertFalse(subprocess.check_output(['git', 'diff', '--binary'], cwd=target))
                subprocess.run(command, check=True, capture_output=True)
                first = subprocess.check_output(['git', 'diff', '--binary'], cwd=target)
                self.assertTrue(first)
                subprocess.run(command, check=True, capture_output=True)
                self.assertEqual(first, subprocess.check_output(['git', 'diff', '--binary'], cwd=target))
                copy = pathlib.Path(tmp) / 'tools'
                copy.mkdir()
                shutil.copy2(ROOT / 'fork/patch.py', copy / 'patch.py')
                shutil.copytree(ROOT / 'fork/patches', copy / 'patches')
                with (copy / 'patches/tool-constraints.patch').open('ab') as stream:
                    stream.write(b'corrupted patch')
                result = subprocess.run([sys.executable, str(copy / 'patch.py'), '--target', str(target)], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('checksum', result.stderr)
                self.assertEqual(first, subprocess.check_output(['git', 'diff', '--binary'], cwd=target))
            finally:
                subprocess.run(['git', 'worktree', 'remove', '--force', str(target)], cwd=ROOT, check=True, capture_output=True)

    def test_installer_keeps_the_update_state_out_of_the_upstream_folder(self):
        # A Mac that already ran upstream Strata has a higher feed sequence in the default
        # component folder; the release installer must be told the fork's own folder, or it
        # refuses the fork feed as a replayed one.
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bin_dir = root / 'bin'
            bin_dir.mkdir()
            marker = root / 'installer-env'
            latest = json.loads((ROOT / 'fork/release.json').read_text())['release']
            release_installer = root / 'release-install.sh'
            release_installer.write_text(
                '#!/bin/sh\nset -eu\n'
                'printf "%s\\n%s\\n%s\\n" "$STRATA_DATA_DIR" "${STRATA_COMPONENTS_DIR:-unset}" "$STRATA_BIN_DIR" > "$INSTALL_ENV_MARKER"\n'
                'mkdir -p "$STRATA_DATA_DIR/bin"\n'
                'printf "#!/bin/sh\\nexit 0\\n" > "$STRATA_DATA_DIR/bin/strata"\n'
                'chmod 755 "$STRATA_DATA_DIR/bin/strata"\n')
            (bin_dir / 'uname').write_text('#!/bin/sh\ncase "$1" in -s) echo Darwin;; -m) echo arm64;; esac\n')
            (bin_dir / 'sw_vers').write_text('#!/bin/sh\necho 15.0\n')
            (bin_dir / 'curl').write_text(
                '#!/bin/sh\nout=; url=\n'
                'while [ $# -gt 0 ]; do\n'
                '  case "$1" in -o) out=$2; shift 2 ;; http*) url=$1; shift ;; *) shift ;; esac\n'
                'done\n'
                'case "$url" in\n'
                '  */fork/LATEST) printf "' + latest + '\\n" > "$out" ;;\n'
                '  */install.sh) cat "' + str(release_installer) + '" > "$out" ;;\n'
                '  *) exit 91 ;;\n'
                'esac\n')
            for p in bin_dir.iterdir(): p.chmod(0o755)
            data_dir = root / 'install'
            env = {**os.environ, 'PATH': str(bin_dir) + os.pathsep + os.defpath,
                   'STRATA_FORK_DATA_DIR': str(data_dir), 'STRATA_FORK_BIN_DIR': str(root / 'local-bin'),
                   'INSTALL_ENV_MARKER': str(marker)}
            result = subprocess.run(['sh', str(ROOT / 'fork/install.sh')], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data, components, bin_dir_seen = marker.read_text().splitlines()
            self.assertEqual(data, str(data_dir))
            self.assertEqual(bin_dir_seen, str(data_dir / 'bin'))
            self.assertEqual(components, str(data_dir / 'components'),
                             'the release installer must keep its accepted feed sequence in the fork folder')

    def test_invalid_install_requests_fail_before_any_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            bin_dir = root / 'bin'
            bin_dir.mkdir()
            marker = root / 'network-attempted'
            for name, script in {
                'uname': 'case "$1" in -s) echo Darwin;; -m) echo arm64;; esac',
                'sw_vers': 'echo 15.0',
                'curl': 'touch "' + str(marker) + '"; exit 90',
            }.items():
                p = bin_dir / name
                p.write_text('#!/bin/sh\n' + script + '\n')
                p.chmod(0o755)
            env = {**os.environ, 'PATH': str(bin_dir) + os.pathsep + os.defpath,
                   'STRATA_FORK_DATA_DIR': str(root / 'install')}
            for args in [['--repo', 'https://example.org/not-github', '--version', 'v0.2.11-p1'],
                         ['--version', 'v0.2.11-p0'], ['--version', '../../untrusted']]:
                result = subprocess.run(['sh', str(ROOT / 'fork/install.sh'), *args], env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(marker.exists())
            result = subprocess.run(['sh', str(ROOT / 'fork/install.sh'), '--help'], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0)
            self.assertFalse(marker.exists())


if __name__ == '__main__': unittest.main()
