#!/usr/bin/env python3
"""Verify a fresh installation with this release's source and build trees hidden."""
import argparse
import json
import pathlib
import signal

from verify_installation import verify


def main():
    def interrupted(signum, frame):
        raise SystemExit('Installer verification interrupted; restoring source/build trees')
    signal.signal(signal.SIGTERM, interrupted)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=pathlib.Path, required=True)
    p.add_argument('--source', required=True)
    a = p.parse_args()
    if len(a.source) != 40 or any(c not in '0123456789abcdef' for c in a.source):
        p.error('Expected an exact Git source commit')
    root = a.root.resolve()
    # The fixture URLs are re-signed on the release owner before transfer, so its port is fixed.
    port = json.loads((root / 'fixture-port.json').read_text())['port']
    output = root / 'INSTALLATION-VALIDATION.json'
    if output.exists():
        raise SystemExit('Use a new installer verification directory')
    hidden = []
    try:
        for kind in ['sources', 'builds']:
            path = pathlib.Path.home() / 'builds/strata-fork' / kind / a.source
            backup = path.with_name(path.name + '.installer-hidden')
            if backup.exists():
                raise SystemExit('Previous hidden tree needs recovery: ' + str(backup))
            if not path.is_dir():
                raise SystemExit('Expected source/build directory: ' + str(path))
            path.rename(backup)
            hidden.append((path, backup))
        verify(root / 'feed', port, root / 'Clean Prefix With Spaces', output)
        proof = json.loads(output.read_text())
        proof['source_and_build_directories_unavailable_during_check'] = True
        output.write_text(json.dumps(proof, indent=2) + '\n')
    finally:
        for path, backup in reversed(hidden):
            backup.rename(path)


if __name__ == '__main__':
    main()
