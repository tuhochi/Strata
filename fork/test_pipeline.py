"""Exercise maintenance safety gates, resumable evidence and version conflict resolution."""
import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch


def load(name):
    spec = importlib.util.spec_from_file_location('fork_' + name, pathlib.Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


update = load('update')
pipeline = load('pipeline')


class VersionAdaptations(unittest.TestCase):
    def test_metal_keeps_all_upstream_flags(self):
        upstream = ('before\n' + 'target_compile_definitions(strata_metal_host PUBLIC STRATA_NATIVE_EXPERTS=1 '
                    'STRATA_NEW_FLAG=1 STRATA_VERSION="0.1.72-metal")\nafter\n')
        actual = update.metal_version(upstream)
        self.assertIn('STRATA_NEW_FLAG=1', actual)
        self.assertIn('STRATA_FORK_ENGINE_VERSION "0.1.72"', actual)
        self.assertTrue(actual.endswith('after\n'))

    def test_unknown_metal_declaration_stops(self):
        with self.assertRaises(ValueError):
            update.metal_version('target_compile_definitions(other STRATA_VERSION="0.1.72-metal")')

    def test_version_test_retains_new_upstream_assertions(self):
        upstream = '''import json
import strata_cli
ROOT = Path(__file__).resolve().parents[2]
self.assertEqual(strata_cli.PRODUCT_VERSION, "0.2.24")
self.assertIn('STRATA_VERSION="0.1.72-metal"', text)
self.assertTrue(done.stdout.startswith("strata 0.2.24 (build 0.1.72;"))
self.assertEqual(new_upstream_behavior, True)
'''
        actual = update.version_test(upstream)
        self.assertIn('FORK_PRODUCT_VERSION', actual)
        self.assertIn('build 0.1.72;', actual)
        self.assertIn('self.assertEqual(new_upstream_behavior, True)', actual)

    def test_version_test_accepts_build_passed_metal_version(self):
        upstream = '''import json
import strata_cli
ROOT = Path(__file__).resolve().parents[2]
self.assertEqual(strata_cli.PRODUCT_VERSION, "0.2.35")
self.assertIn('set(STRATA_METAL_VERSION "0.1.85-metal" CACHE STRING', metal)
self.assertTrue(done.stdout.startswith("strata 0.2.35 (build 0.1.85;"))
'''
        actual = update.version_test(upstream)
        self.assertIn('strata_cli.PRODUCT_VERSION, FORK_PRODUCT_VERSION', actual)
        self.assertIn('set(STRATA_METAL_VERSION "0.1.85-metal" CACHE STRING', actual)
        self.assertIn('f"strata {FORK_PRODUCT_VERSION} (build 0.1.85;"', actual)
        with self.assertRaises(ValueError):
            update.version_test(upstream.replace('STRATA_METAL_VERSION', 'OTHER'))

    def test_only_exact_known_fork_delta_may_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            file = root / 'terminal/strata_cli/__init__.py'
            file.parent.mkdir(parents=True)
            def git(*args):
                return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True, text=True)
            git('init', '-q'); git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.invalid')
            file.write_text('PRODUCT_VERSION = "0.2.23"\n')
            git('add', str(file)); git('commit', '-qm', 'base'); git('branch', 'upstream')
            file.write_text('PRODUCT_VERSION = "0.2.23-p1"\nextra_fork_behavior = True\n')
            git('add', str(file)); git('commit', '-qm', 'fork')
            git('switch', 'upstream')
            file.write_text('PRODUCT_VERSION = "0.2.24"\n')
            git('add', str(file)); git('commit', '-qm', 'upstream')
            git('switch', '-')
            subprocess.run(['git', 'merge', '--no-commit', 'upstream'], cwd=root, capture_output=True)
            with self.assertRaises(SystemExit):
                update.resolve_versions('v0.2.24-p1', root=root)
            self.assertIn('<<<<<<<', file.read_text())
            self.assertTrue(git('diff', '--name-only', '--diff-filter=U').stdout)


class EvidenceAndPublication(unittest.TestCase):
    def pipeline(self, root):
        obj = pipeline.Pipeline.__new__(pipeline.Pipeline)
        obj.work, obj.state, obj.env = root, {'active_fingerprint': 'source-and-env'}, dict(__import__('os').environ)
        return obj

    def test_success_reused_only_for_exact_source_command_environment_and_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            obj = self.pipeline(root)
            marker = root / 'count'
            args = [sys.executable, '-c', 'from pathlib import Path; p=Path(__import__("sys").argv[1]); '
                    'p.write_text(p.read_text()+"x" if p.exists() else "x")', str(marker)]
            obj.command('test', args)
            obj.command('test', args)
            self.assertEqual(marker.read_text(), 'x')
            obj.state['active_fingerprint'] = 'corrected-source'
            obj.command('test', args)
            self.assertEqual(marker.read_text(), 'xx')
            (root / 'test.log').write_text('tampered')
            obj.command('test', args)
            self.assertEqual(marker.read_text(), 'xxx')

    def test_failed_checks_are_never_reused_or_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.pipeline(pathlib.Path(tmp))
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    obj.checked('failure', [sys.executable, '-c', 'raise SystemExit(4)'])

    def test_cpu_diagnostic_keeps_failure_status_when_reusing_identical_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.pipeline(pathlib.Path(tmp))
            args = [sys.executable, '-c', 'raise SystemExit(8)']
            obj.command('cpu-tests', args)
            with patch.object(pipeline.subprocess, 'run', side_effect=AssertionError('must reuse')):
                result = obj.command('cpu-tests', args, reuse_diagnostic=True)
            self.assertEqual(result['returncode'], 8)

    def test_pool_diagnostic_accepts_both_upstream_stall_messages_but_not_other_crashes(self):
        for text in ['strata: the CPU expert pool stalled: 1 of 2 jobs done',
                     'strata: the CPU expert pool stalled after a phase (1 of 2 workers parked)', 'Timeout']:
            node = pipeline.ET.fromstring('<testcase><system-out/></testcase>')
            node.find('system-out').text = text
            self.assertTrue(pipeline.pool_stall(node))
        self.assertFalse(pipeline.pool_stall(pipeline.ET.fromstring('<testcase><failure message="segfault"/></testcase>')))

    def test_maintenance_correction_reuses_runtime_evidence_with_original_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.pipeline(pathlib.Path(tmp))
            obj.state['source_commit'] = 'old-commit'
            args = [sys.executable, '-c', 'print("measured runtime test")']
            obj.command('server', args)
            obj.state = {'source_commit': 'new-commit', 'active_fingerprint': 'new-fingerprint',
                         'compatible_evidence': [{'source_commit': 'old-commit', 'fingerprint': 'source-and-env'}]}
            with patch.object(pipeline.subprocess, 'run', side_effect=AssertionError('must reuse')):
                result = obj.command('server', args)
            self.assertEqual(result['tested_source_commit'], 'old-commit')
            self.assertIn('runtime/test inputs are identical', result['reuse_basis'])

    def test_runtime_changes_are_never_maintenance_only(self):
        with patch.object(pipeline, 'git', return_value='fork/pipeline.py\nterminal/serve/server.py'):
            self.assertFalse(pipeline.maintenance_only('old', 'new'))
        with patch.object(pipeline, 'git', return_value='fork/pipeline.py\nfork/AUTOMATION.md'):
            self.assertTrue(pipeline.maintenance_only('old', 'new'))

    def test_tool_call_metadata_does_not_invalidate_identical_checks(self):
        first = {'PATH': '/tools', 'TMPDIR': '/safe/tmp', 'CODEX_TOOL_CALL_ID': 'one', 'SHLVL': '1'}
        second = {**first, 'CODEX_TOOL_CALL_ID': 'two', 'SHLVL': '2'}
        self.assertEqual(pipeline.cache_key('source', ['test'], '/repo', first),
                         pipeline.cache_key('source', ['test'], '/repo', second))
        second['TMPDIR'] = '/different/tmp'
        self.assertNotEqual(pipeline.cache_key('source', ['test'], '/repo', first),
                            pipeline.cache_key('source', ['test'], '/repo', second))

    def test_fork_tests_are_repeated_after_maintenance_correction(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.pipeline(pathlib.Path(tmp))
            args = [sys.executable, '-c', 'print("fork tests")']
            obj.command('fork-tools', args)
            obj.state.update(active_fingerprint='new', compatible_evidence=[
                {'source_commit': 'old', 'fingerprint': 'source-and-env'}])
            with patch.object(pipeline.subprocess, 'run', wraps=subprocess.run) as called:
                obj.command('fork-tools', args)
            self.assertEqual(called.call_count, 1)

    def test_new_host_failure_cannot_be_accepted_as_browser_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            obj = self.pipeline(root)
            path = root / 'host.log'; path.write_text('fail 2\nfailing tests:\nnew regression')
            with self.assertRaisesRegex(RuntimeError, 'New host failures'):
                obj.host_baseline({'log': str(path)}, {})

    def test_junit_reports_skips_and_failures_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'tests.xml'
            path.write_text('<testsuites><testsuite tests="10" failures="1" errors="2" skipped="3"/></testsuites>')
            self.assertEqual(pipeline.junit_counts(path), {'tests': 10, 'failures': 1, 'errors': 2, 'skipped': 3})

    def test_failed_tag_workflow_prevents_latest_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = self.pipeline(pathlib.Path(tmp)); obj.label = 'v0.2.24-p1'
            failed = {'workflow_runs': [{'head_sha': 'abc', 'head_branch': obj.label,
                'status': 'completed', 'conclusion': 'failure', 'html_url': 'https://example.invalid/run'}]}
            with patch.object(pipeline, 'github', return_value=failed):
                with self.assertRaisesRegex(RuntimeError, 'workflow failed'):
                    obj.wait_release('owner/repo', 'abc')


class InstallationRecovery(unittest.TestCase):
    def test_failed_install_restores_hidden_source_and_build_trees(self):
        sys.path.insert(0, str(pathlib.Path(__file__).parent))
        try:
            remote = load('verify_release_remote')
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            home = pathlib.Path(tmp)
            source = 'a' * 40
            root = home / 'install-test'; root.mkdir()
            (root / 'fixture-port.json').write_text('{"port":18162}')
            paths = [home / 'builds/strata-fork' / kind / source for kind in ['sources', 'builds']]
            for path in paths:
                path.mkdir(parents=True)
                (path / 'preserved').write_text('source or build')
            def failing_verify(*args):
                self.assertTrue(all(not path.exists() for path in paths))
                raise RuntimeError('simulated installation failure')
            with patch.object(sys, 'argv', ['verify', '--root', str(root), '--source', source]), \
                    patch.object(remote.pathlib.Path, 'home', return_value=home), \
                    patch.object(remote.signal, 'signal'), \
                    patch.object(remote, 'verify', side_effect=failing_verify):
                with self.assertRaisesRegex(RuntimeError, 'simulated'):
                    remote.main()
            self.assertTrue(all((path / 'preserved').read_text() == 'source or build' for path in paths))


class TargetedCorrection(unittest.TestCase):
    def test_every_failed_and_changed_module_is_rechecked_and_original_failure_is_preserved(self):
        # A foreign /tmp/.git marker must not contaminate the test of our temp-folder guard.
        with tempfile.TemporaryDirectory(dir=pathlib.Path.home(), prefix='.strata-pipeline-test-') as tmp:
            root = pathlib.Path(tmp)
            obj = pipeline.Pipeline.__new__(pipeline.Pipeline)
            obj.work, obj.env = root, {}
            obj.state = {'source_commit': 'new', 'active_fingerprint': 'new-fp',
                'compatible_evidence': [{'source_commit': 'old', 'fingerprint': 'old-fp',
                    'changed_files': ['terminal/tests/terminal/test_launch_hy4_flash.py']}]}
            (root / 'main.xml').write_text('<testsuite tests="2" failures="1" skipped="0">'
                '<testcase classname="tests.terminal.test_launch_install.Feed" name="broken"><failure/></testcase>'
                '<testcase classname="tests.terminal.test_launch_install.Feed" name="passed"/></testsuite>')
            log = root / 'main.log'; log.write_text('actual initial failure')
            pipeline.write_json(root / 'main.receipt.json', {'command': ['pytest'], 'cwd': '/old',
                'returncode': 1, 'log': str(log), 'log_sha256': __import__('hashlib').sha256(log.read_bytes()).hexdigest(),
                'cache_key': 'legacy', 'legacy_fingerprint': 'old-fp', 'tested_source_commit': 'old'})
            calls = []
            def checked(name, args, **kwargs):
                calls.append((name, args))
                (root / 'corrected.xml').write_text('<testsuite tests="20" failures="0" errors="0" skipped="1"/>')
                return {'returncode': 0}
            obj.checked = checked
            report = obj.main_python()
            self.assertEqual(calls[0][0], 'main-corrected-modules')
            self.assertIn('tests/terminal/test_launch_install.py', calls[0][1])
            self.assertIn('tests/terminal/test_launch_hy4_flash.py', calls[0][1])
            self.assertEqual(report['initial_full_run']['returncode'], 1)
            self.assertEqual(report['initial_full_run']['counts']['failures'], 1)
            self.assertTrue(report['all_original_failures_rechecked'])
            self.assertFalse(report['full_suite_repeated_after_correction'])


if __name__ == '__main__':
    unittest.main()
