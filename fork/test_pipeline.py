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


if __name__ == '__main__':
    unittest.main()
