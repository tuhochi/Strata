#!/usr/bin/env python3
"""Prepare an upstream tag plus the fork; resolve only known version-only conflicts."""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def git(*args, root=ROOT, check=True):
    return subprocess.run(['git', *args], cwd=root, check=check, text=True, capture_output=True)


def product_version(text, label):
    text, count = re.subn(r'PRODUCT_VERSION = "[^"\n]+"', 'PRODUCT_VERSION = "' + label[1:] + '"', text)
    if count != 1:
        raise ValueError('Expected exactly one PRODUCT_VERSION')
    return text


def metal_version(text):
    pattern = r'^(target_compile_definitions\(strata_metal_host PUBLIC [^\n]*STRATA_VERSION=")([0-9.]+)(-metal"\))$'
    match = re.search(pattern, text, re.M)
    if not match:
        raise ValueError('Unrecognized upstream Metal version declaration')
    return (text[:match.start()] + 'set(STRATA_FORK_ENGINE_VERSION "' + match[2] + '" CACHE STRING "Fork engine package version")\n'
            + match[1] + '${STRATA_FORK_ENGINE_VERSION}' + match[3] + text[match.end():])


def version_test(text):
    # Keep every new upstream assertion, changing only the fork product and engine override assertions.
    if 'FORK_PRODUCT_VERSION =' not in text:
        anchor = 'ROOT = Path(__file__).resolve().parents[2]'
        if text.count(anchor) != 1:
            raise ValueError('Unrecognized version test layout')
        text = text.replace(anchor, anchor + '\nFORK_PRODUCT_VERSION = json.loads((ROOT.parent / "fork/release.json").read_text())["release"][1:]')
    text, a = re.subn(r'self.assertEqual\(strata_cli.PRODUCT_VERSION, "[0-9.]+"\)',
                     'self.assertEqual(strata_cli.PRODUCT_VERSION, FORK_PRODUCT_VERSION)', text)
    text, b = re.subn(r"'STRATA_VERSION=\"[0-9.]+-metal\"'", "'STRATA_VERSION=\"${STRATA_FORK_ENGINE_VERSION}-metal\"'", text)
    text, c = re.subn(r'\.startswith\("strata [0-9.]+ \(build ([0-9.]+);"\)',
                     lambda m: '.startswith(f"strata {FORK_PRODUCT_VERSION} (build ' + m[1] + ';")', text)
    # Since 0.2.35 upstream passes the Metal version from the build (STRATA_METAL_VERSION), so the fork keeps
    # upstream's Metal assertions unchanged and the old literal assertion is absent.
    if (a, c) != (1, 1) or b > 1 or (b == 0 and 'STRATA_METAL_VERSION' not in text):
        raise ValueError('Unrecognized version test assertions')
    return text


def resolve_versions(label, root=ROOT):
    transforms = {'engine/metal/CMakeLists.txt': metal_version,
                  'terminal/strata_cli/__init__.py': lambda t: product_version(t, label),
                  'terminal/tests/terminal/test_tui2_023_versions.py': version_test}
    unresolved = git('diff', '--name-only', '--diff-filter=U', root=root).stdout.splitlines()
    for name in unresolved:
        if name not in transforms:
            continue
        base = git('show', ':1:' + name, root=root).stdout
        ours = git('show', ':2:' + name, root=root).stdout
        theirs = git('show', ':3:' + name, root=root).stdout
        transform = transforms[name]
        # Automatic resolution is allowed only if our entire delta is the known version adaptation.
        try:
            if name.endswith('__init__.py'):
                previous = re.search(r'PRODUCT_VERSION = "([^"\n]+)"', ours)[1]
                expected = product_version(base, 'v' + previous)
            else:
                expected = transform(base)
            if ours != expected:
                print('Needs review (additional fork changes):', name, flush=True)
                continue
            resolved = transform(theirs)
        except (ValueError, TypeError):
            continue
        (root / name).write_text(resolved)
        git('add', name, root=root)
        print('Resolved known version adaptation:', name, flush=True)
    if git('diff', '--name-only', '--diff-filter=U', root=root).stdout.strip():
        raise SystemExit('Resolve upstream conflicts, then rerun with --resume; nothing was published.')


def finalize(release, patch, upstream):
    label = release + '-p' + str(patch)
    resolve_versions(label)
    path = ROOT / 'fork/release.json'
    meta = json.loads(path.read_text())
    engine = re.search(r'project\(strata VERSION ([0-9.]+)', (ROOT / 'engine/CMakeLists.txt').read_text())[1]
    parts = engine.split('.')
    while len(parts) < 4:
        parts.append('0')
    parts[3] = str(int(parts[3]) * 1000 + patch)
    meta.update(release=label, upstream_release=release, upstream_commit=upstream,
                patch_revision=patch, component_version='.'.join(parts))
    path.write_text(json.dumps(meta, indent=2) + '\n')
    p = ROOT / 'terminal/strata_cli/__init__.py'
    p.write_text(product_version(p.read_text(), label))
    for name in ['fork/release.json', 'terminal/strata_cli/__init__.py']:
        git('add', name)
    subprocess.run([sys.executable, str(ROOT / 'fork/refresh-patch.py')], cwd=ROOT, check=True)
    for name in ['fork/patches/tool-constraints.patch', 'fork/patches/manifest.json']:
        git('add', name)
    readme = ROOT / 'fork/README.md'
    text = readme.read_text()
    marker = '## Tool-name patch'
    if marker not in text:
        raise SystemExit('Review fork README layout before continuing')
    readme.write_text(f'''# Gepatchte Apple-Silicon-Pakete

Aktuelle Fork-Version: **{label}**, basierend auf Upstream **{release}**
(`{upstream}`). Metal-Engine und Control: **{meta['component_version']}**.

Die signierten Pakete und Prüfnachweise stehen nach erfolgreicher Veröffentlichung
im [Release](https://github.com/{meta['repository']}/releases/tag/{label}).
Unterstützt werden Apple Silicon und macOS 15 oder neuer. Enthalten sind Terminal,
private Python-Laufzeit und Qwen-Metal-Engine; Modellgewichte sind separat.
Qwen3.6-35B-A3B wird von diesem Mac-Paket nicht unterstützt. Es gibt kein Desktop-DMG.

```sh
curl -fL https://raw.githubusercontent.com/{meta['repository']}/patched/fork/install.sh -o install-strata-fork.sh
sh install-strata-fork.sh
~/.local/bin/strata-fork --version
```

Für eine feste Version: `sh install-strata-fork.sh --version {label}`.
Ohne Versionsangabe folgt die Installation dem signierten stabilen Fork-Kanal.
Bestehende Upstream-Installationen bleiben getrennt. Der private Signierschlüssel
bleibt ausschließlich auf dem Release-Rechner und gelangt nie auf den Builder.

Updates und neue Patch-Revisionen führt [update-release.sh](update-release.sh) aus.
Der Ablauf, die Wiederaufnahme nach Fehlern und die Grenzen der Automatisierung
stehen in [AUTOMATION.md](AUTOMATION.md). Veröffentlichte Tags und Pakete sind unveränderlich.
Ältere Messungen gelten nicht automatisch für dieses Release. Modellinferenz und
Geschwindigkeit werden durch die Installationstests nicht geprüft.

''' + marker + text.split(marker, 1)[1])
    git('add', 'fork/README.md')
    print('Prepared', label, 'from', upstream, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--upstream', help='official tag; omitted: latest published release')
    parser.add_argument('--patch', type=int, default=1)
    parser.add_argument('--resume', action='store_true', help='finish an already started update on its target branch')
    args = parser.parse_args()
    if not 1 <= args.patch <= 999:
        parser.error('Patch revision must be between 1 and 999')
    release = args.upstream
    if not release:
        with urllib.request.urlopen('https://api.github.com/repos/Niko1221/Strata/releases/latest', timeout=30) as response:
            release = json.load(response)['tag_name']
    if not re.fullmatch(r'v[0-9]+(?:\.[0-9]+){2,3}', release):
        parser.error('Invalid upstream tag')
    label = release + '-p' + str(args.patch)
    if args.resume:
        if git('branch', '--show-current').stdout.strip() != 'fork/' + label:
            raise SystemExit('Resume only on the matching fork branch')
        upstream = git('rev-parse', 'MERGE_HEAD^{commit}', check=False)
        if upstream.returncode:
            upstream = git('rev-parse', 'FETCH_HEAD^{commit}')
        upstream = upstream.stdout.strip()
        # Refuse a stale FETCH_HEAD from another release.
        actual = git('ls-remote', 'https://github.com/Niko1221/Strata.git', 'refs/tags/' + release, 'refs/tags/' + release + '^{}').stdout
        if upstream not in actual:
            raise SystemExit('Pending merge does not match the requested upstream tag')
    else:
        if git('status', '--porcelain').stdout:
            raise SystemExit('Commit or resolve the current work before updating')
        git('fetch', '--no-tags', 'https://github.com/Niko1221/Strata.git', 'refs/tags/' + release)
        upstream = git('rev-parse', 'FETCH_HEAD^{commit}').stdout.strip()
        git('switch', '-c', 'fork/' + label)
        result = git('merge', '--no-commit', '--no-ff', upstream, check=False)
        print(result.stdout, result.stderr, flush=True)
        if result.returncode and not git('diff', '--name-only', '--diff-filter=U').stdout:
            raise SystemExit('Merge failed before conflict resolution')
    finalize(release, args.patch, upstream)


if __name__ == '__main__':
    main()
