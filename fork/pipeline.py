#!/usr/bin/env python3
"""Resume a verified fork update through signed publication; never invent code fixes."""
import argparse
import concurrent.futures
import hashlib
import json
import os
import pathlib
import platform
import re
import shlex
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON = sys.executable
BASELINE_LOCK = threading.Lock()


def run(args, cwd=ROOT, env=None):
    print('+', shlex.join(map(str, args)), flush=True)
    subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True).strip()


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n')
    temporary.replace(path)


def fingerprint():
    # Reuse evidence only for exactly the same committed tree AND maintenance environment.
    if git('status', '--porcelain'):
        raise SystemExit('Validation requires a clean committed source tree')
    return source_fingerprint(git('rev-parse', 'HEAD'))


def source_fingerprint(commit):
    values = [commit, platform.platform(), sys.version,
              subprocess.check_output([PYTHON, '-m', 'pip', 'freeze'], text=True),
              subprocess.check_output(['node', '--version'], text=True)]
    return hashlib.sha256('\n'.join(values).encode()).hexdigest()


def cache_key(fingerprint, args, cwd, env):
    # Tool invocation IDs and shell bookkeeping change between identical resumptions.
    stable = {k: v for k, v in env.items() if k not in {'CODEX_TOOL_CALL_ID', '_', 'SHLVL'}}
    return hashlib.sha256(json.dumps([fingerprint, list(map(str, args)), str(cwd), sorted(stable.items())]).encode()).hexdigest()


def junit_counts(path):
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else list(root.iter('testsuite'))
    return {name: sum(int(s.get(name, 0)) for s in suites)
            for name in ['tests', 'failures', 'errors', 'skipped']}


MAINTENANCE_ONLY = {'fork/pipeline.py', 'fork/update-release.sh', 'fork/verify_release_remote.py',
                    'fork/AUTOMATION.md', 'fork/PORTING.md', 'fork/test_pipeline.py'}
TEST_FIXTURES = {'terminal/tests/terminal/test_launch_hy4_flash.py',
                 'terminal/tests/terminal/test_launch_hy4_stop.py',
                 'terminal/tools/test_setup_probe_retry.py'}
PATCH_EXPORT = {'fork/refresh-patch.py', 'fork/patches/manifest.json', 'fork/patches/tool-constraints.patch'}


def maintenance_only(old, new):
    changed = set(git('diff', '--name-only', old, new).splitlines())
    return bool(changed) and changed <= MAINTENANCE_ONLY


def pool_stall(node):
    detail = ET.tostring(node, encoding='unicode').lower()
    return 'timeout' in detail or 'strata: the cpu expert pool stalled' in detail


def github(repo, endpoint):
    # Fresh reads; some anonymous proxies otherwise cache an old releases/latest response.
    separator = '&' if '?' in endpoint else '?'
    url = f'https://api.github.com/repos/{repo}/{endpoint}{separator}check={time.time_ns()}'
    request = urllib.request.Request(url, headers={'User-Agent': 'Strata-fork-release',
                                                 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


class Pipeline:
    def __init__(self, args):
        self.args = args
        self.label = f'{args.upstream}-p{args.patch}'
        self.work = pathlib.Path.home() / '.cache/strata-fork/pipeline' / self.label
        self.work.mkdir(parents=True, exist_ok=True)
        self.state_path = self.work / 'state.json'
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}
        self.env = {**os.environ, 'TMPDIR': '/tmp', 'STRATA_TOOL_MASK_STRICT': '0',
                    'PATH': str(pathlib.Path(PYTHON).parent) + os.pathsep + os.environ['PATH']}
        for key in ['STRATA_TOOL_MASK', 'STRATA_TOOL_NAME_ENUM']:
            self.env.pop(key, None)

    def save(self):
        write_json(self.state_path, self.state)

    def command(self, name, args, cwd=ROOT, env=None, timeout=7200, reuse_diagnostic=False):
        log = self.work / (name + '.log')
        receipt_path = self.work / (name + '.receipt.json')
        identity = cache_key(self.state.get('active_fingerprint'), args, cwd, env or self.env)
        if self.state.get('active_fingerprint') and receipt_path.exists() and log.exists():
            previous = json.loads(receipt_path.read_text())
            compatible = None
            if name in {'strict-constraints', 'constraints-compatibility', 'main', 'tui-walk',
                        'server', 'cpu-configure', 'cpu-build', 'cpu-tests', 'baseline-configure',
                        'baseline-build', 'baseline-tests'}:
                for evidence in self.state.get('compatible_evidence', []):
                    if name in {'main', 'tui-walk'} and not set(evidence.get('changed_files', [])) <= MAINTENANCE_ONLY:
                        continue
                    old_key = cache_key(evidence['fingerprint'], args, cwd, env or self.env)
                    legacy = (previous.get('legacy_fingerprint') == evidence['fingerprint']
                              and previous.get('tested_source_commit') == evidence['source_commit']
                              and previous['command'] == list(map(str, args)) and previous['cwd'] == str(cwd))
                    if previous.get('cache_key') == old_key or legacy:
                        compatible = evidence['source_commit']
                        break
            accepted = previous['returncode'] == 0 or (reuse_diagnostic and previous['returncode'] in [1, 8])
            if ((previous.get('cache_key') == identity or compatible) and accepted
                    and previous['log_sha256'] == hashlib.sha256(log.read_bytes()).hexdigest()):
                if compatible:
                    previous['tested_source_commit'] = compatible
                    previous['reuse_basis'] = 'Only maintenance orchestration files changed; runtime/test inputs are identical in Git.'
                print(f'[{name}] reusing recorded exact-input result (exit {previous["returncode"]})', flush=True)
                return previous
        print(f'[{name}] running; log: {log}', flush=True)
        started = time.monotonic()
        with log.open('w') as stream:
            try:
                result = subprocess.run(list(map(str, args)), cwd=cwd, env=env or self.env,
                                        stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
                code = result.returncode
            except subprocess.TimeoutExpired:
                code = 124
        receipt = {'command': list(map(str, args)), 'cwd': str(cwd), 'returncode': code,
                   'tested_source_commit': self.state.get('source_commit'),
                   'seconds': round(time.monotonic() - started, 2),
                   'log': str(log), 'log_sha256': hashlib.sha256(log.read_bytes()).hexdigest()}
        receipt['cache_key'] = identity
        receipt['cache_key_version'] = 2
        write_json(receipt_path, receipt)
        print(f'[{name}] exit {code}, {receipt["seconds"]} s', flush=True)
        return receipt

    def checked(self, name, args, **kwargs):
        receipt = self.command(name, args, **kwargs)
        if receipt['returncode']:
            raise RuntimeError(f'{name} failed; see {receipt["log"]}')
        return receipt

    def prepare(self):
        if self.state.get('source_commit'):
            source = self.state['source_commit']
            if git('branch', '--show-current') != 'fork/' + self.label:
                raise SystemExit('Resume on fork/' + self.label)
            if git('rev-parse', 'HEAD') not in [source, self.state.get('release_commit')]:
                if self.state.get('release_commit') or (ROOT / 'releases' / self.label).exists():
                    raise SystemExit('Already packaged: use a new patch revision for source changes')
                if git('status', '--porcelain'):
                    raise SystemExit('Commit the reviewed source correction before resuming')
                subprocess.run(['git', 'merge-base', '--is-ancestor', source, 'HEAD'], cwd=ROOT, check=True)
                new = git('rev-parse', 'HEAD')
                compatible = []
                changed = set(git('diff', '--name-only', source, new).splitlines())
                if changed <= MAINTENANCE_ONLY | TEST_FIXTURES | PATCH_EXPORT and self.state.get('active_fingerprint'):
                    # The first pipeline revision hashed volatile tool-call IDs. Upgrade its
                    # receipts using the recorded source and independently rechecked dependency
                    # fingerprint; no test result, command, time or log is changed.
                    if source_fingerprint(source) == self.state['active_fingerprint']:
                        for receipt_path in self.work.glob('*.receipt.json'):
                            receipt = json.loads(receipt_path.read_text())
                            log = pathlib.Path(receipt['log'])
                            if not receipt.get('cache_key_version') and log.exists() and receipt['log_sha256'] == hashlib.sha256(log.read_bytes()).hexdigest():
                                receipt['legacy_fingerprint'] = self.state['active_fingerprint']
                                receipt['tested_source_commit'] = source
                                receipt['migration_note'] = 'Original source/dependencies rechecked; old cache included volatile tool invocation metadata.'
                                write_json(receipt_path, receipt)
                    compatible = [*self.state.get('compatible_evidence', []),
                        {'source_commit': source, 'fingerprint': self.state['active_fingerprint'],
                         'changed_files': sorted(changed)}]
                self.state = {'source_commit': new, 'compatible_evidence': compatible}
                self.save()
                print('Correction committed; reusing only proven identical runtime/test inputs, rebuilding packages', flush=True)
            return
        meta = json.loads((ROOT / 'fork/release.json').read_text())
        if meta['release'] == self.label and git('status', '--porcelain') and not self.args.resume:
            raise SystemExit('Existing source changes: review them and explicitly continue with --resume')
        if meta['release'] != self.label:
            command = [PYTHON, ROOT / 'fork/update.py', '--upstream', self.args.upstream,
                       '--patch', str(self.args.patch)]
            if self.args.resume:
                command.append('--resume')
            run(command)
        if git('branch', '--show-current') != 'fork/' + self.label:
            raise SystemExit('Expected matching fork branch')
        if git('diff', '--name-only', '--diff-filter=U'):
            raise SystemExit('Unresolved merge conflicts')
        # update.py stages exact files; no blanket add, no unrelated user changes.
        if git('diff', '--name-only'):
            raise SystemExit('Review and stage remaining source changes individually before resuming')
        if git('diff', '--cached', '--name-only'):
            run(['git', 'commit', '-m', f'[Other] port fork constraints to Strata {self.args.upstream}'])
        self.state['source_commit'] = git('rev-parse', 'HEAD')
        self.save()

    def validate(self):
        if self.state.get('dependencies_for_source') != self.state['source_commit']:
            self.checked('python-dependencies', [PYTHON, '-m', 'pip', 'install', '--disable-pip-version-check',
                '-r', ROOT / 'terminal/requirements.txt', '-r', ROOT / 'terminal/requirements-dev.txt',
                '-r', ROOT / 'terminal/requirements-build.txt', 'jsonschema>=4.23,<5'])
            self.state['dependencies_for_source'] = self.state['source_commit']
            self.save()
        digest = fingerprint()
        if self.state.get('validated_fingerprint') == digest:
            print('Reusing successful validation for the exact source and environment', flush=True)
            return
        self.state['active_fingerprint'] = digest
        self.save()
        terminal = ROOT / 'terminal'
        def python_suites():
            results = {}
            strict_env = dict(self.env)
            strict_env.pop('STRATA_TOOL_MASK_STRICT', None)
            results['strict_constraints'] = self.checked('strict-constraints', [PYTHON, '-m', 'unittest',
                'serve.test_tool_name_constraint', 'serve.test_constrain'], cwd=terminal, env=strict_env)
            results['constraints_compatibility'] = self.checked('constraints-compatibility', [PYTHON, '-m', 'unittest',
                'serve.test_constrain', 'serve.test_structured', 'serve.test_tool_name_constraint'], cwd=terminal)
            results['main_python'] = self.main_python()
            results['tui_walk'] = self.checked('tui-walk', [PYTHON, '-m', 'pytest',
                'tests/terminal/test_launch_tui_walk.py', '-q', '--junitxml=' + str(self.work / 'walk.xml')], cwd=terminal)
            results['tui_walk']['counts'] = junit_counts(self.work / 'walk.xml')
            return results
        def host():
            self.checked('npm-install', ['npm', 'ci', '--ignore-scripts'], cwd=ROOT / 'app/host')
            host_env = {**self.env, 'TEMP': '/tmp', 'TMP': '/tmp'}
            result = self.command('host', ['npm', 'test'], cwd=ROOT / 'app/host', env=host_env)
            if result['returncode']:
                result = self.host_baseline(result, host_env)
            return {'host': result}
        def server():
            return {'server': self.checked('server', [PYTHON, '-m', 'unittest', 'discover',
                '-s', 'serve', '-p', 'test_*.py'], cwd=terminal)}
        def fork():
            return {'fork_tools': self.checked('fork-tools', [PYTHON, '-m', 'pytest',
                *sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'fork').glob('test*.py')), '-q',
                '--junitxml=' + str(self.work / 'fork.xml')])}
        def cpu():
            return {'cpu': self.cpu()}
        results, errors = {}, []
        # Independent test groups only. No parallel git worktree mutation.
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(fn) for fn in [python_suites, host, server, fork, cpu]]
            for future in concurrent.futures.as_completed(futures):
                try:
                    results.update(future.result())
                except Exception as error:
                    errors.append(str(error))
        write_json(self.work / 'software-results.json', {'results': results, 'errors': errors})
        if errors:
            raise RuntimeError('\n'.join(errors))
        self.checked('json-audit', [PYTHON, ROOT / 'fork/audit_json_patch.py', '--out', self.work / 'json-audit.json'])
        if digest != fingerprint():
            raise RuntimeError('Source or environment changed during validation')
        report = {'source_commit': self.state['source_commit'], 'fingerprint': digest,
                  'target': json.loads((ROOT / 'fork/release.json').read_text()),
                  'environment': {'platform': platform.platform(), 'python': sys.version,
                                  'temporary_directory': '/tmp',
                                  'main_temporary_directory': str(self.work / 'test-tmp'),
                                  'node': subprocess.check_output(['node', '--version'], text=True).strip(),
                                  'compiler': subprocess.check_output(['c++', '--version'], text=True).splitlines()[0]},
                  'tests': results, 'not_run': ['Real-model inference and speed benchmarks',
                  'CUDA/HIP/SYCL hardware builds', 'Windows CI'],
                  'limitations': ['JSON masking does not guarantee every JSON Schema keyword, including uniqueItems.',
                                  'Overlapping suites are reported separately; skipped tests are not passes.']}
        write_json(self.work / 'REGRESSION-VALIDATION.json', report)
        self.state['validated_fingerprint'] = digest
        self.save()

    def main_python(self):
        terminal = ROOT / 'terminal'
        main_xml = self.work / 'main.xml'
        main_env = {**self.env, 'TMPDIR': str(self.work / 'test-tmp')}
        pathlib.Path(main_env['TMPDIR']).mkdir(exist_ok=True)
        if any((p / '.git').exists() for p in [pathlib.Path(main_env['TMPDIR']), *pathlib.Path(main_env['TMPDIR']).parents]):
            raise RuntimeError('Test temporary directory must be outside every Git marker')
        # A reviewed fixture-only correction may reuse the completed full diagnostic run.
        # Every originally failed module AND every changed fixture module is rerun. Runtime
        # code changes always require a new full run, and the original failures stay visible.
        old_path = self.work / 'main.receipt.json'
        if old_path.exists() and main_xml.exists():
            old = json.loads(old_path.read_text())
            for evidence in self.state.get('compatible_evidence', []):
                changed = set(evidence.get('changed_files', []))
                if (old['returncode'] != 1 or not changed or
                        not changed <= MAINTENANCE_ONLY | TEST_FIXTURES | PATCH_EXPORT):
                    continue
                expected = cache_key(evidence['fingerprint'], old['command'], old['cwd'], self.env)
                legacy = (old.get('legacy_fingerprint') == evidence['fingerprint'] and
                          old.get('tested_source_commit') == evidence['source_commit'])
                if ((old['cache_key'] != expected and not legacy) or old['log_sha256'] !=
                        hashlib.sha256(pathlib.Path(old['log']).read_bytes()).hexdigest()):
                    continue
                nodes = [n for n in ET.parse(main_xml).iter('testcase')
                         if n.find('failure') is not None or n.find('error') is not None]
                if not nodes:
                    continue
                modules = {name.removeprefix('terminal/') for name in changed & TEST_FIXTURES}
                for node in nodes:
                    parts = node.attrib.get('classname', '').split('.')
                    candidates = [pathlib.Path(*parts[:i]).with_suffix('.py') for i in range(len(parts), 0, -1)]
                    module = next((p for p in candidates if (terminal / p).is_file() and p.name.startswith('test_')), None)
                    if module is None:
                        raise RuntimeError('Cannot map failed JUnit node to a module; run the full suite')
                    modules.add(str(module))
                corrected = self.checked('main-corrected-modules', [PYTHON, '-m', 'pytest', *sorted(modules),
                    '-q', '--junitxml=' + str(self.work / 'corrected.xml')], cwd=terminal, env=main_env)
                corrected['counts'] = junit_counts(self.work / 'corrected.xml')
                old['tested_source_commit'] = evidence['source_commit']
                old['counts'] = junit_counts(main_xml)
                return {'initial_full_run': old, 'affected_modules_after_correction': corrected,
                        'rerun_modules': sorted(modules), 'all_original_failures_rechecked': True,
                        'full_suite_repeated_after_correction': False,
                        'basis': 'Only reviewed test fixtures, patch export and maintenance changed; runtime code is identical in Git.'}
        result = self.command('main', [PYTHON, '-m', 'pytest', 'tests',
            *sorted(str(p.relative_to(terminal)) for p in (terminal / 'tools').glob('test_*.py')),
            '--ignore=tests/terminal/test_launch_tui_walk.py', '--junitxml=' + str(main_xml), '-q'], cwd=terminal, env=main_env)
        result['counts'] = junit_counts(main_xml)
        if result['returncode']:
            result = self.snapshot_baseline(result, main_xml, main_env)
        return result

    def snapshot_baseline(self, result, main_xml, env):
        # The config snapshot reads the HOST's AMD cards (serve/hip_graph_env.py -> hip_card_repair.card_archs).
        # On a maintenance host with a gfx103x GPU (bolder: the Raphael iGPU, gfx1036) every simulated HIP
        # machine gets the RX 6000 rule.  Accepted only when exactly these failures reproduce on the current
        # upstream AND both trees pass the whole snapshot suite as on a runner without an AMD card.
        nodes = [n for n in ET.parse(main_xml).iter('testcase')
                 if n.find('failure') is not None or n.find('error') is not None]
        snapshot = 'tests.snapshot.test_config_snapshot.ConfigSnapshot'
        if (result['returncode'] != 1 or not nodes or any(n.attrib.get('classname') != snapshot for n in nodes)
                or any('DEBUG_HIP_GRAPH_SEGMENT_SCHEDULING' not in ET.tostring(n, encoding='unicode') for n in nodes)):
            raise RuntimeError('main failed; see ' + result['log'])
        archs = subprocess.check_output([PYTHON, '-c', 'from serve import hip_card_repair; '
                                         'print(" ".join(hip_card_repair.card_archs().values()))'],
                                        cwd=ROOT / 'terminal', env=env, text=True).split()
        if not any(a.lower().startswith('gfx103') for a in archs):
            raise RuntimeError('Snapshot failures without a gfx103x host card; see ' + result['log'])
        failed = sorted({n.attrib['name'] for n in nodes})
        ids = ['tests/snapshot/test_config_snapshot.py::ConfigSnapshot::' + name for name in failed]
        upstream = self.upstream_tree()
        xml = self.work / 'baseline-snapshot.xml'
        baseline = self.command('baseline-snapshot', [PYTHON, '-m', 'pytest', *ids, '-q', '-p', 'no:cacheprovider',
                                                      '--junitxml=' + str(xml)], cwd=upstream / 'terminal', env=env)
        reproduced = sorted({n.attrib['name'] for n in ET.parse(xml).iter('testcase')
                             if n.find('failure') is not None or n.find('error') is not None})
        if baseline['returncode'] != 1 or reproduced != failed:
            raise RuntimeError('Snapshot failures not reproduced on current upstream')
        plugin = self.work / 'no-amd-card'
        plugin.mkdir(exist_ok=True)
        (plugin / 'no_amd_card.py').write_text('def pytest_configure(config):\n'
                                               '    from serve import hip_card_repair\n'
                                               '    hip_card_repair.card_archs = lambda *a, **k: {}\n')
        quiet = {**env, 'PYTHONPATH': str(plugin)}
        controls = {}
        for name, tree in [('snapshot-without-amd-card', ROOT), ('baseline-snapshot-without-amd-card', upstream)]:
            controls[name] = self.checked(name, [PYTHON, '-m', 'pytest', 'tests/snapshot', '-q', '-p', 'no:cacheprovider',
                                                 '-p', 'no_amd_card'], cwd=tree / 'terminal', env=quiet)
        result['host_amd_archs'] = archs
        result['upstream_comparison'] = baseline
        result['baseline_reproduced_failures'] = failed
        result['controls_without_host_amd_card'] = controls
        result['scope'] = ('Config snapshot reads the maintenance host\'s gfx103x card; the same failures reproduce on '
                           'current upstream and both trees pass the snapshot suite without a host AMD card')
        return result

    def upstream_tree(self):
        upstream = self.work / 'upstream'
        commit = json.loads((ROOT / 'fork/release.json').read_text())['upstream_commit']
        with BASELINE_LOCK:
            if not upstream.exists():
                run(['git', 'worktree', 'add', '--detach', upstream, commit])
            elif subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=upstream, text=True).strip() != commit:
                raise RuntimeError('Baseline checkout does not match current upstream')
        return upstream

    def host_baseline(self, result, env):
        # The desktop app is not shipped in these CLI/Metal packages. A single known
        # browser-environment failure may be reported only after same-upstream reproduction.
        text = pathlib.Path(result['log']).read_text()
        parts = text.split('failing tests:')
        # Each known failure with the marker that identifies its cause.  The second: a snap-packaged system
        # Chromium has a private /tmp and cannot open the test's file:///tmp page (ERR_FILE_NOT_FOUND).
        knowns = {'headless CDP visual browser opens staged HTML, snapshots @eN refs, glides cursor, clicks, and audits contrast/overflow':
                  'Browser action timed out (Page.navigate).',
                  'a system browser inherits the environment recorded before AppImage hooks': 'ERR_FILE_NOT_FOUND'}
        found = [(k, m) for k, m in knowns.items() if len(parts) == 2 and k in parts[1] and m in parts[1]]
        if len(parts) != 2 or not re.search(r'\bfail 1\b', text) or len(found) != 1:
            raise RuntimeError('New host failures: ' + result['log'])
        known, marker = found[0]
        upstream = self.upstream_tree()
        for name in ['app/host/server/visual-browser.mjs', 'app/host/server/agent/browser-probe.mjs',
                     'app/host/tests/visual-browser.test.mjs']:
            if (ROOT / name).read_bytes() != (upstream / name).read_bytes():
                raise RuntimeError('Browser code differs from upstream; cannot accept baseline exception')
        self.checked('baseline-npm-install', ['npm', 'ci', '--ignore-scripts'], cwd=upstream / 'app/host', env=env)
        baseline = self.command('baseline-visual-browser', ['node', '--test', 'tests/visual-browser.test.mjs'],
                                cwd=upstream / 'app/host', env=env, timeout=120)
        baseline_text = pathlib.Path(baseline['log']).read_text()
        if (baseline['returncode'] != 1 or known not in baseline_text or marker not in baseline_text
                or not re.search(r'\bfail 1\b', baseline_text)):
            raise RuntimeError('Host failure not reproduced on current upstream')
        result['upstream_comparison'] = baseline
        result['baseline_reproduced_failure'] = known
        result['scope'] = 'Desktop browser diagnostic; the desktop app is not part of this CLI/Metal release'
        return result

    def cpu(self):
        build = self.work / 'cpu'
        self.checked('cpu-configure', ['cmake', '-S', ROOT / 'engine', '-B', build, '-G', 'Ninja',
            '-DCMAKE_BUILD_TYPE=Release', '-DSTRATA_BUILD_TESTS=ON', '-DGGML_NATIVE=OFF'])
        self.checked('cpu-build', ['cmake', '--build', build, '--parallel', '6'])
        result = self.command('cpu-tests', ['ctest', '--test-dir', build, '--output-on-failure',
            '--parallel', '4', '--output-junit', self.work / 'cpu.xml'], timeout=1800, reuse_diagnostic=True)
        result['counts'] = junit_counts(self.work / 'cpu.xml')
        if result['returncode']:
            # Never carry forward an old release's exceptions. Reproduce on THIS upstream.
            failed = [n.attrib['name'] for n in ET.parse(self.work / 'cpu.xml').iter('testcase')
                      if n.find('failure') is not None]
            if not failed or set(failed) - {'pool_tasks_test', 'quant_parity'}:
                raise RuntimeError('New CPU failures: ' + ', '.join(failed))
            baseline = self.upstream_tree()
            base_build = self.work / 'upstream-cpu'
            self.checked('baseline-configure', ['cmake', '-S', baseline / 'engine', '-B', base_build,
                '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release', '-DSTRATA_BUILD_TESTS=ON', '-DGGML_NATIVE=OFF'])
            self.checked('baseline-build', ['cmake', '--build', base_build, '--target', *failed, '--parallel', '6'])
            base_result = self.command('baseline-tests', ['ctest', '--test-dir', base_build, '-R',
                '^(' + '|'.join(map(re.escape, failed)) + ')$', '--output-on-failure', '--parallel', '2',
                '--output-junit', self.work / 'baseline.xml'], timeout=900, reuse_diagnostic=True)
            def failures(path):
                return {n.attrib['name']: re.findall(r'^FAIL .*$', n.findtext('system-out', ''), re.M)
                        for n in ET.parse(path).iter('testcase') if n.find('failure') is not None}
            fork_failures = failures(self.work / 'cpu.xml')
            baseline_failures = failures(self.work / 'baseline.xml')
            if fork_failures != baseline_failures:
                raise RuntimeError('CPU failures differ from current upstream')
            # Match timeouts separately, not merely two empty error lists.
            for name in failed:
                if name == 'pool_tasks_test':
                    kernel_path = 'engine/src/kernels/cpu'
                    if git('diff', '--name-only',
                           json.loads((ROOT / 'fork/release.json').read_text())['upstream_commit'],
                           '--', kernel_path):
                        raise RuntimeError('CPU pool sources differ from upstream')
                    for path in [self.work / 'cpu.xml', self.work / 'baseline.xml']:
                        node = next(n for n in ET.parse(path).iter('testcase') if n.attrib['name'] == name)
                        if not pool_stall(node):
                            raise RuntimeError('Pool failure is not a reproduced pool stall')
                elif not fork_failures[name]:
                    raise RuntimeError('Missing exact quantization failure evidence')
            result['upstream_comparison'] = base_result
            result['baseline_reproduced_failures'] = fork_failures
        return result

    def build(self):
        if self.state.get('built'):
            changed = git('diff', '--name-only', self.state['source_commit']).splitlines()
            allowed = ['fork/LATEST', 'releases/stable/']
            allowed.append('releases/' + self.label + '/')
            if any(not any(name == path or (path.endswith('/') and name.startswith(path))
                           for path in allowed) for name in changed):
                raise RuntimeError('Source changed after validated build')
            return
        # Build the same immutable commit in an isolated worktree while tests run.
        # The package may finish first, but signing remains gated by complete validation.
        fingerprint()
        snapshot = self.work / 'build-source' / self.state['source_commit']
        if not snapshot.exists():
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            run(['git', 'worktree', 'add', '--detach', snapshot, self.state['source_commit']])
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            validation = executor.submit(self.validate)
            build = executor.submit(self.checked, 'build-macos',
                [PYTHON, snapshot / 'fork/release.py', 'build', '--builder', self.args.builder])
            errors = []
            for future in concurrent.futures.as_completed([validation, build]):
                try:
                    future.result()
                except Exception as error:
                    errors.append(str(error))
            if errors:
                raise RuntimeError('\n'.join(errors))
        self.state['built'] = True
        self.save()

    def stage(self):
        self.build()
        release = ROOT / 'releases' / self.label
        if not release.exists():
            artifacts = pathlib.Path.home() / '.cache/strata-fork' / self.state['source_commit'] / 'artifacts'
            self.checked('sign-release', [PYTHON, ROOT / 'fork/release.py', 'stage',
                '--artifacts', artifacts, '--key', self.args.key])
        report = json.loads((release / 'BUILD-REPORT.json').read_text())
        if report['source_commit'] != self.state['source_commit']:
            raise RuntimeError('Existing release belongs to different source; do not overwrite')
        self.install(release)
        regression = json.loads((self.work / 'REGRESSION-VALIDATION.json').read_text())
        write_json(release / 'REGRESSION-VALIDATION.json', regression)
        meta = json.loads((ROOT / 'fork/release.json').read_text())
        (release / 'RELEASE-NOTES.md').write_text(
            f'# Strata {self.label}\n\nBasis: Upstream {self.args.upstream}; Terminal {self.label[1:]}, '
            f'Metal-Engine und Control {meta["component_version"]}.\n\n'
            'Enthält die Fork-Patches für deklarierte Tool-Namen, Responses-Namespaces und '
            'JSON-Maskierung. Ein vom Server abgebrochener Request erhält auf allen API-Routen eine eindeutige '
            'Antwort (HTTP 503 mit Retry-After vor Antwortbeginn, sonst ein Fehler-Event); getrennte Clients erhalten '
            'keine Antwort mehr. Optional schützen STRATA_GUARD_HTTP_READS=1 und STRATA_SOCKET_DIAGNOSTICS=1 '
            'das Lesen von HTTP-Anfragen bei verlorenem Socket-Deskriptor bzw. protokollieren dessen Lebenszyklus. '
            'Der AVX-512-Kernel für q5_K-Skalarprodukte rundet die Minimum-Summe wie die AVX2-Referenz nur einmal '
            '(bisher wich er auf CPUs mit AVX-512 ab dem zweiten Block im letzten Bit ab). '
            'Die signierten Pakete unterstützen Apple Silicon ab macOS 15. '
            'Terminal, private Python-Laufzeit und Metal-Engine sind enthalten; Modellgewichte sind separat. '
            'Dies ist kein Desktop-DMG.\n\n'
            f'Installation: `sh install-fork.sh --version {self.label}` nach Download von '
            '`install-fork.sh` aus diesem Release.\n\n'
            'Die vollständigen Prüfergebnisse stehen in REGRESSION-VALIDATION.json. '
            'Dort dokumentierte CPU- oder Desktop-Diagnosefehler werden nur nach erneutem '
            'Vergleich mit der aktuellen unveränderten Upstream-Version eingeordnet; sie zählen nicht als bestanden. '
            'INSTALLATION-VALIDATION.json prüft die signierten Pakete mit ausgeblendeten Quell- und '
            'Build-Verzeichnissen, ohne Modelle oder LLM-Server zu starten. '
            'Es wurden keine neuen Inferenz- oder Geschwindigkeitsmessungen durchgeführt. '
            'CUDA/HIP/SYCL und Windows wurden nicht auf Hardware geprüft. '
            'Bekannte JSON-Schema-Grenzen, insbesondere uniqueItems, bleiben bestehen.\n')
        checksums = ''.join(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.relative_to(release).as_posix() + '\n'
                            for p in sorted(release.rglob('*')) if p.is_file() and p.name != 'SHA256SUMS')
        (release / 'SHA256SUMS').write_text(checksums)
        self.checked('checksums', ['sha256sum', '-c', 'SHA256SUMS'], cwd=release)
        self.checked('feed-signature', [PYTHON, ROOT / 'tools/packaging/feed_tool.py', 'verify-feed',
            release, '--pub', ROOT / 'terminal/strata_control/update_keys.json'])
        for p in sorted(release.rglob('*')):
            if p.is_file():
                run(['git', 'add', str(p.relative_to(ROOT))])
        for name in ['fork/LATEST', 'releases/stable/strata-feed.json', 'releases/stable/strata-feed.json.sig',
                     'releases/stable/install-manifest.txt']:
            run(['git', 'add', name])
        run(['git', 'diff', '--cached', '--check'])
        run(['git', 'commit', '-m', f'[Other] publish verified {self.label} Apple Silicon packages'])
        self.state['release_commit'] = git('rev-parse', 'HEAD')
        self.save()

    def install(self, release):
        proof = release / 'INSTALLATION-VALIDATION.json'
        if proof.exists():
            data = json.loads(proof.read_text())
            if (data.get('source_commit') == self.state['source_commit'] and len(data.get('checks', [])) >= 13
                    and all(c['passed'] for c in data['checks'])
                    and data.get('source_and_build_directories_unavailable_during_check')):
                return
            raise RuntimeError('Invalid existing installation proof')
        # Ask the builder for a free loopback port; the private key stays here.
        port = subprocess.check_output(['ssh', self.args.builder, '/opt/homebrew/bin/python3.12 -c '
            + shlex.quote('import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')], text=True).strip()
        fixture = self.work / ('fixture-' + uuid.uuid4().hex)
        self.checked('fixture', [PYTHON, ROOT / 'fork/make-install-test-feed.py', '--release', release,
            '--out', fixture, '--origin', 'http://127.0.0.1:' + port, '--key', self.args.key])
        archive = self.work / 'installer-fixture.tar.gz'
        with tarfile.open(archive, 'w:gz') as tar:
            tar.add(fixture, arcname='feed')
            for name in ['verify_installation.py', 'verify_release_remote.py']:
                tar.add(ROOT / 'fork' / name, arcname=name)
        remote = 'builds/strata-fork/install-tests/' + self.label + '-' + uuid.uuid4().hex[:12]
        run(['ssh', self.args.builder, 'mkdir -p ' + shlex.quote(remote)])
        run(['scp', archive, self.args.builder + ':' + remote + '/fixture.tar.gz'])
        run(['ssh', self.args.builder, 'tar -xzf ' + shlex.quote(remote + '/fixture.tar.gz') + ' -C ' + shlex.quote(remote)])
        port_file = self.work / 'fixture-port.json'
        write_json(port_file, {'port': int(port)})
        run(['scp', port_file, self.args.builder + ':' + remote + '/fixture-port.json'])
        self.checked('installer', ['ssh', self.args.builder, '/opt/homebrew/bin/python3.12 '
            + shlex.quote(remote + '/verify_release_remote.py') + ' --root ' + shlex.quote(remote)
            + ' --source ' + self.state['source_commit']])
        run(['scp', self.args.builder + ':' + remote + '/INSTALLATION-VALIDATION.json', proof])
        self.install(release)  # Validate the downloaded proof before accepting it.

    def wait_release(self, repo, commit, latest=False):
        deadline = time.monotonic() + 1800
        while time.monotonic() < deadline:
            runs = github(repo, 'actions/workflows/fork-release.yml/runs?per_page=10')['workflow_runs']
            matching = [r for r in runs if r['head_sha'] == commit and
                        ((r['head_branch'] == 'patched') if latest else (r['head_branch'] == self.label))]
            if matching and matching[0]['status'] == 'completed':
                if matching[0]['conclusion'] != 'success':
                    raise RuntimeError('Release workflow failed: ' + matching[0]['html_url'])
                release = github(repo, 'releases/latest' if latest else 'releases/tags/' + self.label)
                if release['tag_name'] != self.label or release['draft']:
                    raise RuntimeError('Published release or latest does not match target')
                return release
            print('Waiting for successful ' + ('latest' if latest else 'tag') + ' publication...', flush=True)
            time.sleep(45)
        raise RuntimeError('Publication timed out; resume without deleting or recreating tags')

    def publish(self):
        if not self.state.get('release_commit'):
            self.stage()
        commit = self.state['release_commit']
        if git('rev-parse', 'HEAD') != commit or git('status', '--porcelain'):
            raise RuntimeError('Publish requires the exact clean release commit')
        meta = json.loads((ROOT / 'fork/release.json').read_text())
        repo = meta['repository']
        tag = subprocess.run(['git', 'rev-parse', '--verify', 'refs/tags/' + self.label + '^{commit}'],
                             cwd=ROOT, text=True, capture_output=True)
        if tag.returncode:
            run(['git', 'tag', '-a', self.label, '-m', f'Upstream {self.args.upstream} plus patch {self.args.patch}'])
        elif tag.stdout.strip() != commit:
            raise RuntimeError('Existing tag belongs to another commit; use a new patch revision')
        run(['git', 'push', 'origin', self.label])
        release = self.wait_release(repo, commit)
        local = ROOT / 'releases' / self.label
        expected = {p.name: p.stat().st_size for p in local.iterdir() if p.is_file()}
        expected.update({p.name: p.stat().st_size for sub in ['control', 'engine'] for p in (local / sub).glob('*.tar.gz')})
        actual = {a['name']: a['size'] for a in release['assets']}
        if expected != actual:
            raise RuntimeError('Release asset names or sizes differ from verified packages')
        for asset in release['assets']:
            if asset.get('digest'):
                paths = [p for p in local.rglob(asset['name']) if p.is_file()]
                if len(paths) != 1 or asset['digest'] != 'sha256:' + hashlib.sha256(paths[0].read_bytes()).hexdigest():
                    raise RuntimeError('Published asset checksum differs: ' + asset['name'])
        run(['git', 'push', 'origin', 'HEAD:' + meta['distribution_branch'], 'HEAD:fork/' + self.label])
        self.wait_release(repo, commit, latest=True)
        self.state['published'] = True
        self.save()
        print(f'Published and verified Latest: https://github.com/{repo}/releases/tag/{self.label}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('upstream', help='official tag, e.g. v0.2.24')
    p.add_argument('--patch', type=int, default=1, help='new immutable fork revision, e.g. 2')
    p.add_argument('--builder', default='atlas')
    p.add_argument('--key', type=pathlib.Path, default=pathlib.Path.home() / '.config/strata-fork/tuhochi/feed-key.json')
    p.add_argument('--resume', action='store_true', help='continue after a reviewed merge conflict')
    p.add_argument('--phase', choices=['prepare', 'validate', 'build', 'stage', 'publish'], default='publish',
                   help='stop after this phase (default: publish including commit/tag/push)')
    a = p.parse_args()
    if not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2,3}', a.upstream) or not 1 <= a.patch <= 999:
        p.error('Invalid upstream tag or patch revision')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', a.builder):
        p.error('Expected an SSH builder alias')
    pipeline = Pipeline(a)
    # One maintenance process per worktree; parallel tests remain independent.
    import fcntl
    with open(pathlib.Path(git('rev-parse', '--absolute-git-dir')) / 'fork-pipeline.lock', 'w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('Another release pipeline is running in this worktree')
        pipeline.prepare()
        if a.phase != 'prepare':
            getattr(pipeline, a.phase)()


if __name__ == '__main__':
    main()
