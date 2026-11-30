#!/usr/bin/env python3
"""Build/run the real kernel transaction tests in an isolated UML kernel.

Does not load a module, install a kernel, or access display hardware.
The supplied Linux source tree must be a disposable extraction: this adds lib/dmux.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--source', type=Path, required=True)
parser.add_argument('--build', type=Path, required=True)
parser.add_argument('--host-bin', type=Path)
parser.add_argument('--jobs', type=int, default=4)
parser.add_argument('--arch', choices=('um', 'x86_64'), default='um')
parser.add_argument('--config', type=Path, default=root / 'core/.kunitconfig')
parser.add_argument('--label', default='dmux-kunit')
args = parser.parse_args()
source, build = args.source.resolve(), args.build.resolve()
if not (source / 'tools/testing/kunit/kunit.py').is_file():
    parser.error('source must contain the Linux KUnit runner')
if args.jobs < 1 or args.jobs > 16:
    parser.error('jobs must be between 1 and 16')
if '/' in args.label or args.label in ('', '.', '..'):
    parser.error('label must be a filename component')
if (source / '.git').exists():
    parser.error('use a disposable source extraction, not a Git checkout')
# Registry verification below applies source patches. Do not mutate shared
# inputs while the separate full manual-test kernel is still compiling.
manual_build = root / 'build-cache/manual-kernel'
if source == (root / 'build-cache/linux-7.3.4').resolve():
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            argv = (proc / 'cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if argv and Path(os.fsdecode(argv[0])).name in ('make', 'gmake') and any(
                os.fsencode(str(manual_build)) in arg for arg in argv):
            parser.error('manual kernel build is active; collect its completion before applying KUnit source patches')

patch_manifest = json.loads((root / 'patches/source-manifest.json').read_text())
states = []
for filename, expected in patch_manifest.items():
    digest = hashlib.sha256((source / filename).read_bytes()).hexdigest()
    if digest == expected['before_sha256']:
        states.append('before')
    elif digest == expected['after_sha256']:
        states.append('after')
    else:
        parser.error('DRM patch baseline changed: ' + filename)
if all(state == 'before' for state in states):
    subprocess.run(['git', 'apply', '--check', str(root / 'patches/0001-drm-master-epoch.patch')], cwd=source, check=True)
    subprocess.run(['git', 'apply', str(root / 'patches/0001-drm-master-epoch.patch')], cwd=source, check=True)
elif not all(state == 'after' for state in states):
    parser.error('DRM source patch is partially applied')
subprocess.run([sys.executable, str(root / 'registry/verify.py'),
                '--source', str(source), '--apply'], check=True)
registry_manifest = json.loads((root / 'patches/endpoint-source-manifest.json').read_text())
commit_manifest = root / 'patches/endpoint-commit-source-manifest.json'
if commit_manifest.exists():
    registry_manifest.update(json.loads(commit_manifest.read_text()))

switch_manifest = root / 'patches/endpoint-switch-source-manifest.json'
if switch_manifest.exists():
    registry_manifest.update(json.loads(switch_manifest.read_text()))

route_manifest = root / 'patches/endpoint-route-source-manifest.json'
if route_manifest.exists():
    registry_manifest.update(json.loads(route_manifest.read_text()))

registry_manifest.update(json.loads((root / 'patches/endpoint-identity-source-manifest.json').read_text()))

registry_manifest.update(json.loads((root / 'patches/endpoint-phase-source-manifest.json').read_text()))

registry_manifest.update(json.loads((root / 'patches/endpoint-file-source-manifest.json').read_text()))
registry_manifest.update(json.loads((root / 'patches/endpoint-mode-source-manifest.json').read_text()))

def ensure_series(entries):
    series = [(patch, json.loads((root / f'patches/{label}-source-manifest.json').read_text()))
              for label, patch in entries]
    expected = {}
    for _, changes in series:
        for name, row in changes.items():
            expected.setdefault(name, row['before_sha256'])
    current = {name: hashlib.sha256((source / name).read_bytes()).hexdigest() for name in expected}
    position = 0 if current == expected else None
    for idx, (_, changes) in enumerate(series, 1):
        for name, row in changes.items():
            assert expected[name] == row['before_sha256'], name
            expected[name] = row['after_sha256']
        if current == expected:
            position = idx
    if position is None:
        parser.error('Unexpected source state for ' + entries[0][0])
    for patch, _ in series[position:]:
        subprocess.run(['git', 'apply', str(root / 'patches' / patch)], cwd=source, check=True)
    for name, digest in expected.items():
        assert hashlib.sha256((source / name).read_bytes()).hexdigest() == digest, name
    for _, changes in series:
        registry_manifest.update(changes)

ensure_series([('dp-aux', '0009-drm-dp-reserve-local-aux.patch'),
               ('dp-aux-release', '0011-drm-dp-try-release-panel-aux.patch')])
ensure_series([('psr-exit', '0010-i915-report-edp-psr-exit.patch')])

dest = source / 'lib/dmux'
dest.mkdir(exist_ok=True)
hashes = {}
for name in ('dmux_core.c', 'dmux_core.h', 'dmux_kunit.c', 'dmux_drm.c', 'dmux_drm.h', 'dmux_phn16.c', 'dmux_platform_profiles.h', 'dmux_phn16_provider.c', 'dmux_phn16_provider.h', 'dmux_drm_kunit.c', 'dmux_nvkms_kunit.c', 'dmux_manual.c', 'dmux_manual.h', 'dmux_manual_uapi.h', 'dmux_manual_kunit.c'):
    data = (root / 'core' / name).read_bytes()
    (dest / name).write_bytes(data)
    hashes[name] = hashlib.sha256(data).hexdigest()
nvkms_path = root.parent / 'nvidia-driver-work/src/nvidia-modeset/kapi/src/nvkms-kapi.c'
nvkms_source = nvkms_path.read_text()
start = nvkms_source.index('static NvBool RetainDevice(')
end = nvkms_source.index('\nNvBool nvKmsKapiAllocateSystemMemory', start)
lifetime = nvkms_source[start:end]
(dest / 'nvkms_device_lifetime.inc').write_text(lifetime)
modeset = (root.parent / 'nvidia-driver-work/kernel-open/nvidia-drm/nvidia-drm-modeset.c').read_text()
start = modeset.index('int nv_drm_handoff_check_scanout(')
end = modeset.index('int nv_drm_atomic_commit_guarded(', start)
(dest / 'nvdrm_handoff_scanout.inc').write_text(modeset[start:end])
publication_body = modeset.split('/* UNRESERVED PUBLICATION BEGIN: compiled verbatim in boundary KUnit tests. */', 1)[1].split('/* UNRESERVED PUBLICATION END */', 1)[0]
(dest / 'nvdrm_unreserved_publication.inc').write_text(publication_body)

endpoint_path = root.parent / 'nvidia-driver-work/kernel-open/nvidia-drm/nvidia-drm-drv.c'
endpoint_source = endpoint_path.read_text()
endpoint = endpoint_source.split('/* HANDOFF RESERVATIONS BEGIN: copied verbatim into kernel boundary tests. */', 1)[1].split('/* HANDOFF RESERVATIONS END */', 1)[0]
(dest / 'nvdrm_endpoint_pin.inc').write_text(endpoint)
publication = endpoint_source.split('/* ENDPOINT PUBLICATION BEGIN: compiled verbatim in boundary KUnit tests. */', 1)[1].split('/* ENDPOINT PUBLICATION END */', 1)[0]
(dest / 'nvdrm_endpoint_publication.inc').write_text(publication)
endpoint_provenance = {'path': str(endpoint_path), 'source_sha256': hashlib.sha256(endpoint_source.encode()).hexdigest(),
                       'functions_sha256': hashlib.sha256(endpoint.encode()).hexdigest(),
                       'publication_sha256': hashlib.sha256(publication.encode()).hexdigest(),
                       'scope': 'verbatim endpoint pin bodies; real DRM/files/FB/PM counters; NVKMS and PM-error injection boundaries'}

i915_path = root / 'i915/i915_handoff.c'
i915_source = i915_path.read_text()
i915_body = i915_source.split('/* I915 HANDOFF BODY BEGIN: compiled verbatim in boundary KUnit tests. */', 1)[1].split('/* I915 HANDOFF BODY END */', 1)[0]
(dest / 'i915_endpoint_pin.inc').write_text(i915_body)
shutil.copy2(root / 'i915/i915_handoff.h', dest / 'i915_handoff.h')
i915_provenance = {'path': str(i915_path),
                   'source_sha256': hashlib.sha256(i915_source.encode()).hexdigest(),
                   'functions_sha256': hashlib.sha256(i915_body.encode()).hexdigest(),
                   'header_sha256': hashlib.sha256((root / 'i915/i915_handoff.h').read_bytes()).hexdigest(),
                   'scope': 'verbatim gate/endpoint bodies; real DRM/files/FB/PM accounting; minimal i915 shape and tracked-wakeref boundary double'}

nvkms_provenance = {'path': str(nvkms_path),
                    'source_sha256': hashlib.sha256(nvkms_source.encode()).hexdigest(),
                    'functions_sha256': hashlib.sha256(lifetime.encode()).hexdigest(),
                    'scope': 'verbatim reservation bodies; minimal device shape; Linux semaphores; destruction double'}
# The production control path includes the canonical registry declaration.
# Preserve its relative include without rewriting the source under test.
(dest.parent / 'registry').mkdir(exist_ok=True)
shutil.copy2(root / 'registry/drm_display_handoff.h', dest.parent / 'registry/drm_display_handoff.h')

(dest / 'Kconfig').write_text('config DMUX_KUNIT_TEST\n\tbool "Display handoff transaction tests"\n\tdepends on KUNIT\n\tselect DRM\n\tselect DRM_KUNIT_TEST_HELPERS\n\tselect DRM_DISPLAY_HELPER\n\tselect DRM_DISPLAY_DP_HELPER\n\tselect DRM_DMUX_AUTH_EPOCH\n')
(dest / 'Makefile').write_text('obj-$(CONFIG_DMUX_KUNIT_TEST) += dmux_test.o\ndmux_test-y := dmux_core.o dmux_kunit.o dmux_drm.o dmux_phn16.o dmux_phn16_provider.o dmux_drm_kunit.o dmux_nvkms_kunit.o dmux_manual_kunit.o\n')
for filename, line in [('lib/Kconfig.debug', 'source "lib/dmux/Kconfig"'),
                       ('lib/Makefile', 'obj-$(CONFIG_DMUX_KUNIT_TEST) += dmux/')]:
    path = source / filename
    content = path.read_text()
    if line not in content:
        path.write_text(content + '\n' + line + '\n')
env = os.environ.copy()
if args.host_bin:
    env['PATH'] = str(args.host_bin.resolve()) + os.pathsep + env['PATH']
if not shutil.which('bc', path=env['PATH']):
    parser.error('bc is needed; use --host-bin for an extracted local build utility')
validation = root.parent / 'validation'
command = [sys.executable, str(source / 'tools/testing/kunit/kunit.py'), 'run',
           'dmux-*', '--kunitconfig', str(args.config.resolve()), '--arch', args.arch,
           '--build_dir', str(build), '--jobs', str(args.jobs), '--timeout', '90',
           '--json=' + str(validation / (args.label + '.json'))]
if args.arch == 'x86_64':
    command.extend(['--qemu_args=-smp 4'])
with (validation / (args.label + '.log')).open('w') as log:
    result = subprocess.run(command, cwd=source, env=env, stdout=log, stderr=subprocess.STDOUT)
raw_path = build / 'test.log'
raw = raw_path.read_text(errors='replace') if raw_path.exists() else ''
if raw_path.exists():
    shutil.copy2(raw_path, validation / (args.label + '-raw.log'))
if (build / '.config').exists():
    shutil.copy2(build / '.config', validation / (args.label + '.config'))
markers = ('BUG:', 'WARNING:', 'Kernel panic', 'possible circular locking',
           'inconsistent lock state', 'sleeping function called')
diagnostics = [line for line in raw.splitlines() if any(m in line for m in markers)]
gate_status = result.returncode or (3 if diagnostics or not raw else 0)
manifest = {'command': command, 'source': str(source), 'build': str(build),
            'sha256': hashes, 'drm_core_patch': patch_manifest, 'exit_status': gate_status,
            'drm_endpoint_patch': registry_manifest,
            'kunit_exit_status': result.returncode, 'nvkms_lifetime_provenance': nvkms_provenance, 'endpoint_provenance': endpoint_provenance,
            'i915_provenance': i915_provenance,
            'unreserved_publication_sha256': hashlib.sha256(publication_body.encode()).hexdigest(),
            'kernel_diagnostics': diagnostics,
            'kernel_diagnostics_clean': bool(raw) and not diagnostics,
            'scope': args.arch + ' real kernel core, mocked paired hardware provider; no physical handoff'}
(validation / (args.label + '-manifest.json')).write_text(json.dumps(manifest, indent=2) + '\n')
sys.exit(gate_status)
