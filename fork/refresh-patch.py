#!/usr/bin/env python3
"""Refresh the reviewed source patch after resolving an upstream update."""
import hashlib
import json
import pathlib
import subprocess

root = pathlib.Path(__file__).resolve().parents[1]
meta = json.loads((root / 'fork/release.json').read_text())
paths = ['terminal/tests/terminal/test_launch_hy4_flash.py', 'terminal/tests/terminal/test_launch_hy4_stop.py', 'terminal/tests/terminal/test_connections.py', 'terminal/tests/terminal/test_drafting_tuned.py', '.github/workflows/terminal-minimal-server.yml', 'engine/src/quant/x86/dot_avx512.cpp', 'terminal/tests/snapshot/world.py', 'app/host/tests/nemochonk-reserve.test.mjs', 'app/host/tests/visual-browser.test.mjs', 'terminal/tools/test_setup_download_tail.py', 'terminal/tools/test_setup_qwen4_mac.py', '.github/workflows/check.yml', '.github/workflows/snapshot.yml', 'app/host/tests/component-updates.test.mjs', 'terminal/tests/desktop/test_tester_readme.py', 'terminal/tests/terminal/launch_support.py', 'terminal/tests/terminal/test_launch_tui.py', 'terminal/tests/terminal/test_launch_tui_walk.py', 'terminal/tests/terminal/test_sycl_package.py', 'terminal/tests/terminal/test_tuiqa_wizard.py', 'terminal/tests/terminal/test_bench_stop.py', 'terminal/strata_cli/launch/screens.py', 'docs/DETAILS.md', 'engine/include/strata/core/token_mask.hpp', 'engine/include/strata/core/verify.hpp',
         'terminal/tools/test_docker_entrypoint.py', 'terminal/tools/test_setup_download.py', 'terminal/tools/test_setup_unsloth.py', 'tools/release_manifest.py', 'terminal/data/settings-register.json', 'terminal/requirements.txt', 'terminal/serve/constrain.py', 'terminal/serve/fake_mask_engine.py', 'terminal/serve/responses.py',
         'terminal/serve/server.py', 'terminal/serve/structured.py', 'terminal/serve/test_constrain.py', 'terminal/serve/test_server.py', 'terminal/serve/test_structured.py',
         'terminal/serve/test_tool_name_constraint.py', 'terminal/setup.py', 'engine/src/core/verify.cpp', 'engine/src/program/generate.cpp',
         'engine/sycl/include/strata/core/verify.hpp', 'engine/sycl/src/core/verify.cpp', 'engine/sycl/src/program/generate.cpp',
         'engine/metal/src/engine/window.cpp', 'engine/metal/CMakeLists.txt', 'docs/CAPABILITIES.md',
         # LLE-1: guarded HTTP reads and an explicit answer for every cancelled request
         'terminal/serve/server_parts/http_api.py', 'terminal/serve/guarded_connection.py', 'terminal/serve/socket_lifecycle.py',
         'terminal/serve/test_guarded_connection.py', 'terminal/serve/test_socket_lifecycle.py', 'terminal/serve/test_cancel_answers.py',
         'terminal/serve/test_responses.py', 'docs/TROUBLESHOOTING.md', 'docs/CLOSING.md']
patch = subprocess.check_output(['git', 'diff', '--binary', meta['upstream_commit'], '--', *paths], cwd=root)
if not patch: raise SystemExit('No source changes found')
(root / 'fork/patches/tool-constraints.patch').write_bytes(patch)
manifest = {'upstream_release': meta['upstream_release'], 'upstream_commit': meta['upstream_commit'],
            'upstream_patches': meta['upstream_patches'], 'paths': paths, 'sha256': hashlib.sha256(patch).hexdigest()}
(root / 'fork/patches/manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
print('Refreshed reviewed patch:', manifest['sha256'])
