#!/usr/bin/env python3
"""Build on a Mac over SSH, retrieve artifacts, and sign an immutable release on bolder.

Build: python fork/release.py build --builder atlas
Stage: python fork/release.py stage --artifacts ~/.cache/strata-fork/<source>/artifacts --key ~/.config/strata-fork/tuhochi/feed-key.json
Publish only after testing and authorization: commit, tag, push the tag, then push HEAD:patched separately.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'terminal'))
sys.path.insert(0, str(ROOT / 'tools' / 'packaging'))
import feed_tool
from strata_control import feed, signing


def metadata():
    d = json.loads((ROOT / 'fork/release.json').read_text())
    if not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2,3}-p[1-9][0-9]*', d['release']):
        raise SystemExit('Invalid release label')
    feed.version_key(d['component_version'])
    return d


def source_commit():
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()


def build(builder):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', builder):
        raise SystemExit('Use an SSH host alias')
    if subprocess.check_output(['git', 'status', '--porcelain'], cwd=ROOT):
        raise SystemExit('Commit the exact source before building')
    sha = source_commit()
    remote = f'builds/strata-fork/sources/{sha}'
    subprocess.run(['ssh', builder, 'mkdir -p "$HOME/' + remote + '"'], check=True)
    archive = subprocess.Popen(['git', 'archive', sha], cwd=ROOT, stdout=subprocess.PIPE)
    subprocess.run(['ssh', builder, 'tar -x -C "$HOME/' + remote + '"'], stdin=archive.stdout, check=True)
    archive.stdout.close()
    if archive.wait():
        raise SystemExit('Source archive failed')
    command = f'STRATA_SOURCE_COMMIT={sha} bash "$HOME/{remote}/fork/build-macos.sh"'
    subprocess.run(['ssh', builder, command], check=True)
    local = pathlib.Path.home() / '.cache/strata-fork' / sha / 'artifacts'
    local.mkdir(parents=True, exist_ok=True)
    subprocess.run(['rsync', '-az', f'{builder}:builds/strata-fork/artifacts/{sha}/', str(local) + '/'], check=True)
    print('Retrieved verified build outputs:', local)


def stage(artifacts, key_path):
    meta = metadata()
    version, label = meta['component_version'], meta['release']
    engine = artifacts / 'engine' / f'{version}-macos-arm64-metal'
    provenance = json.loads((engine / 'BUILD.json').read_text())
    sha = source_commit()
    if provenance['source_commit'] != sha:
        raise SystemExit('Artifacts do not match the current source commit')
    target = ROOT / 'releases' / label
    if target.exists():
        raise SystemExit('Release folder already exists; releases are immutable')
    key = feed_tool._load_key(key_path)
    trusted = signing.load_trusted_keys(ROOT / 'terminal/strata_control/update_keys.json', environ={})
    if key['key_id'] not in trusted:
        raise SystemExit('Signing key is not trusted by this Control build')
    previous = ROOT / 'releases/stable/strata-feed.json'
    sequence = json.loads(previous.read_text())['sequence'] + 1 if previous.exists() else 1
    cache = pathlib.Path.home() / '.cache/strata-fork'
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sign-release-', dir=cache) as tmp:
        work = pathlib.Path(tmp)
        release = work / 'release'
        release.mkdir()
        signed_engine = work / 'engine'
        shutil.copytree(engine, signed_engine)
        feed_tool.sign_package(signed_engine, key)
        prefix = f'https://raw.githubusercontent.com/{meta["repository"]}/{label}/releases/{label}/'
        e = feed_tool.pack_engine(signed_engine, release / 'engine', url_prefix=prefix + 'engine/')
        archive = artifacts / 'control' / f'strata-terminal-{version}-darwin-arm64.tar.gz'
        unpack = work / 'control'
        unpack.mkdir()
        with tarfile.open(archive) as tar:
            tar.extractall(unpack, filter='data')
        bundle = unpack / f'strata-terminal-{version}-darwin-arm64'
        if (bundle / 'COMMIT').read_text().strip() != sha:
            raise SystemExit('Control and engine came from different commits')
        c = feed_tool.pack_control(bundle, release / 'control', version=version, platform='macos-arm64', url_prefix=prefix + 'control/')
        # Strata retired DeepSeek V4.1 in 0.2.14, so this feed has no dsv41 engine of its own. The previous feed's frozen
        # entry rides along as it was (its absolute url still points at the release that holds the archive), so a 0.2.13-p1
        # Terminal keeps its DeepSeek engine.
        carried = feed_tool.carried_dsv41(previous, f'https://github.com/{meta["repository"]}/releases/download/v0.2.13-p1/') if previous.exists() else None
        doc = feed_tool.build_feed(release, key=key, sequence=sequence, engine_dir=release / 'engine',
                                   control_dir=release / 'control', dsv41_member=carried)
        shutil.copy2(ROOT / 'tools/packaging/install.sh', release / 'install.sh')
        shutil.copy2(ROOT / 'fork/install.sh', release / 'install-fork.sh')
        report = {'release': label, 'source_commit': sha, 'provenance': provenance,
                  'component_version': version, 'feed_sequence': sequence, 'engine': e, 'control': c,
                  'models': ['Qwen3.8-Flash-Next'],
                  'unavailable_models': ['Qwen3.6-35B-A3B'],
                  'scope': 'Apple Silicon macOS 15+; Qwen3.8 uses the Metal engine. Qwen3.6 is not supported by this Mac build. Strata 0.2.14 retired DeepSeek V4.1: the feed carries the frozen 0.2.13-p1 entry for older Terminals and ships no DeepSeek engine of its own. No CUDA/HIP/SYCL runtime claim.'}
        (release / 'BUILD-REPORT.json').write_text(json.dumps(report, indent=2) + '\n')
        lines = []
        for p in sorted(release.rglob('*')):
            if p.is_file():
                lines.append(hashlib.sha256(p.read_bytes()).hexdigest() + '  ' + p.relative_to(release).as_posix())
        (release / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')
        feed.fetch(str(release), trusted)
        target.parent.mkdir(exist_ok=True)
        shutil.copytree(release, target)
    stable = ROOT / 'releases/stable'
    stable.mkdir(exist_ok=True)
    for name in ['strata-feed.json', 'strata-feed.json.sig', 'install-manifest.txt']:
        shutil.copy2(target / name, stable / name)
    (ROOT / 'fork/LATEST').write_text(label + '\n')
    print('Staged immutable signed release:', target)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('--builder', default='atlas')
    s = sub.add_parser('stage'); s.add_argument('--artifacts', type=pathlib.Path, required=True); s.add_argument('--key', type=pathlib.Path, required=True)
    args = parser.parse_args()
    if args.cmd == 'build': build(args.builder)
    else: stage(args.artifacts.resolve(), args.key.resolve())
