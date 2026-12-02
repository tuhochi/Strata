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
import time
import urllib.error
import urllib.request
import uuid
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON = sys.executable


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
    values = [git('rev-parse', 'HEAD'), platform.platform(), sys.version,
              subprocess.check_output([PYTHON, '-m', 'pip', 'freeze'], text=True),
              subprocess.check_output(['node', '--version'], text=True)]
    return hashlib.sha256('\n'.join(values).encode()).hexdigest()


def junit_counts(path):
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == 'testsuite' else list(root.iter('testsuite'))
    return {name: sum(int(s.get(name, 0)) for s in suites)
            for name in ['tests', 'failures', 'errors', 'skipped']}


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

    def command(self, name, args, cwd=ROOT, env=None, timeout=7200):
        log = self.work / (name + '.log')
        receipt_path = self.work / (name + '.receipt.json')
        cache_key = hashlib.sha256(json.dumps([self.state.get('active_fingerprint'),
            list(map(str, args)), str(cwd), sorted((env or self.env).items())]).encode()).hexdigest()
        if self.state.get('active_fingerprint') and receipt_path.exists() and log.exists():
            previous = json.loads(receipt_path.read_text())
            if (previous.get('cache_key') == cache_key and previous['returncode'] == 0
                    and previous['log_sha256'] == hashlib.sha256(log.read_bytes()).hexdigest()):
                print(f'[{name}] reusing successful exact-input result', flush=True)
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
                   'seconds': round(time.monotonic() - started, 2),
                   'log': str(log), 'log_sha256': hashlib.sha256(log.read_bytes()).hexdigest()}
        receipt['cache_key'] = cache_key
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
                self.state = {'source_commit': git('rev-parse', 'HEAD')}
                self.save()
                print('Source correction committed; invalidated all previous test/build evidence', flush=True)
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
            main_xml = self.work / 'main.xml'
            results['main_python'] = self.checked('main', [PYTHON, '-m', 'pytest', 'tests',
                *sorted(str(p.relative_to(terminal)) for p in (terminal / 'tools').glob('test_*.py')),
                '--ignore=tests/terminal/test_launch_tui_walk.py', '--junitxml=' + str(main_xml), '-q'], cwd=terminal)
            results['main_python']['counts'] = junit_counts(main_xml)
            results['tui_walk'] = self.checked('tui-walk', [PYTHON, '-m', 'pytest',
                'tests/terminal/test_launch_tui_walk.py', '-q', '--junitxml=' + str(self.work / 'walk.xml')], cwd=terminal)
            results['tui_walk']['counts'] = junit_counts(self.work / 'walk.xml')
            return results
        def host():
            self.checked('npm-install', ['npm', 'ci', '--ignore-scripts'], cwd=ROOT / 'app/host')
            return {'host': self.checked('host', ['npm', 'test'], cwd=ROOT / 'app/host')}
        def server():
            return {'server': self.checked('server', [PYTHON, '-m', 'unittest', 'discover',
                '-s', 'serve', '-p', 'test_*.py'], cwd=terminal)}
        def fork():
            return {'fork_tools': self.checked('fork-tools', [PYTHON, '-m', 'pytest',
                *sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'fork').glob('test*.py')), '-q',
                '--junitxml=' + str(self.work / 'fork.xml')])}
        results, errors = {}, []
        # Independent test groups only. No parallel git worktree mutation.
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
            futures = [executor.submit(fn) for fn in [python_suites, host, server, fork]]
            for future in concurrent.futures.as_completed(futures):
                try:
                    results.update(future.result())
                except Exception as error:
                    errors.append(str(error))
        write_json(self.work / 'software-results.json', {'results': results, 'errors': errors})
        if errors:
            raise RuntimeError('\n'.join(errors))
        results['cpu'] = self.cpu()
        self.checked('json-audit', [PYTHON, ROOT / 'fork/audit_json_patch.py', '--out', self.work / 'json-audit.json'])
        if digest != fingerprint():
            raise RuntimeError('Source or environment changed during validation')
        report = {'source_commit': self.state['source_commit'], 'fingerprint': digest,
                  'target': json.loads((ROOT / 'fork/release.json').read_text()),
                  'environment': {'platform': platform.platform(), 'python': sys.version},
                  'tests': results, 'not_run': ['Real-model inference and speed benchmarks',
                  'CUDA/HIP/SYCL hardware builds', 'Windows CI'],
                  'limitations': ['JSON masking does not guarantee every JSON Schema keyword, including uniqueItems.',
                                  'Overlapping suites are reported separately; skipped tests are not passes.']}
        write_json(self.work / 'REGRESSION-VALIDATION.json', report)
        self.state['validated_fingerprint'] = digest
        self.save()

    def cpu(self):
        build = self.work / 'cpu'
        self.checked('cpu-configure', ['cmake', '-S', ROOT / 'engine', '-B', build, '-G', 'Ninja',
            '-DCMAKE_BUILD_TYPE=Release', '-DSTRATA_BUILD_TESTS=ON', '-DGGML_NATIVE=OFF'])
        self.checked('cpu-build', ['cmake', '--build', build, '--parallel', '6'])
        result = self.command('cpu-tests', ['ctest', '--test-dir', build, '--output-on-failure',
            '--parallel', '4', '--output-junit', self.work / 'cpu.xml'], timeout=1800)
        result['counts'] = junit_counts(self.work / 'cpu.xml')
        if result['returncode']:
            # Never carry forward an old release's exceptions. Reproduce on THIS upstream.
            failed = [n.attrib['name'] for n in ET.parse(self.work / 'cpu.xml').iter('testcase')
                      if n.find('failure') is not None]
            if not failed or set(failed) - {'pool_tasks_test', 'quant_parity'}:
                raise RuntimeError('New CPU failures: ' + ', '.join(failed))
            baseline = self.work / 'upstream'
            if not baseline.exists():
                meta = json.loads((ROOT / 'fork/release.json').read_text())
                run(['git', 'worktree', 'add', '--detach', baseline, meta['upstream_commit']])
            base_build = self.work / 'upstream-cpu'
            self.checked('baseline-configure', ['cmake', '-S', baseline / 'engine', '-B', base_build,
                '-G', 'Ninja', '-DCMAKE_BUILD_TYPE=Release', '-DSTRATA_BUILD_TESTS=ON', '-DGGML_NATIVE=OFF'])
            self.checked('baseline-build', ['cmake', '--build', base_build, '--target', *failed, '--parallel', '6'])
            base_result = self.command('baseline-tests', ['ctest', '--test-dir', base_build, '-R',
                '^(' + '|'.join(map(re.escape, failed)) + ')$', '--output-on-failure', '--parallel', '2',
                '--output-junit', self.work / 'baseline.xml'], timeout=900)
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
                    for path in [self.work / 'cpu.xml', self.work / 'baseline.xml']:
                        node = next(n for n in ET.parse(path).iter('testcase') if n.attrib['name'] == name)
                        if 'timeout' not in ET.tostring(node, encoding='unicode').lower():
                            raise RuntimeError('Pool failure is not the known timeout')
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
        self.validate()
        self.checked('build-macos', [PYTHON, ROOT / 'fork/release.py', 'build', '--builder', self.args.builder])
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
            'JSON-Maskierung. Die signierten Pakete unterstützen Apple Silicon ab macOS 15. '
            'Terminal, private Python-Laufzeit und Metal-Engine sind enthalten; Modellgewichte sind separat. '
            'Dies ist kein Desktop-DMG.\n\n'
            f'Installation: `sh install-fork.sh --version {self.label}` nach Download von '
            '`install-fork.sh` aus diesem Release.\n\n'
            'Die vollständigen Prüfergebnisse stehen in REGRESSION-VALIDATION.json. '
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
