#!/usr/bin/env python3
"""Publish authored source and patch history, excluding builds and machine data."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
SKIP={'__pycache__','.git','target','build-cache','downloads','artifacts','module-root','package-root','predator-rust','gbm'}
EXT={'.py','.rs','.toml','.lock','.c','.h','.md','.patch','.sh','.conf','.service','.rules','.lua','.kdl','.svg','.desktop','.csv','.hook','.timer'}
NAMES={'Makefile','session','switch-test','.gitignore','LICENSE','LICENSE.txt','COPYING','PKGBUILD','.SRCINFO','base-commit.txt','requirements-nvml.txt'}


def allowed(path):
    if any(part in SKIP for part in path.parts):return False
    if path.name.endswith('.mod.c'):return False
    return path.suffix in EXT or path.suffix in {'.svg','.desktop','.csv'} or path.name in NAMES or (path.suffix=='.json' and ('manifest' in path.name or path.name in {'source-extraction.json','source-verification.json','rebuild-recipes.json'}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    args=parser.parse_args();source=args.source.resolve();records=[]
    mappings={
        'policy':'components/policy',
        'platforms':'components/platforms',
        'gpu-switch-ui':'components/control-ui',
        'kernel-handoff':'components/kernel/handoff',
        'patches-nvidia':'components/drivers/nvidia/patches',
        'patches':'history/compositors/niri',
        'patches-smithay':'history/compositors/smithay',
        'shutdown-debug':'tools/diagnostics/shutdown',
        'boot-test':'tools/boot',
        'release':'components/packaging',
        'tools/noctalia-panel':'components/shells/noctalia',
        'tools/system':'tools/system',
        'switch-helper-update':'history/integration/switch-helper-update',
        'tools/native-client-probe':'tools/performance/native-client-probe',
    }
    def copy(path,target):
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
        records.append(dict(source=str(path.relative_to(source)),destination=str(target.relative_to(ROOT)),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    for old,new in mappings.items():
        directory=source/old
        for path in sorted(directory.rglob('*')):
            rel=path.relative_to(directory)
            if old=='release' and rel.parts[0]=='ci':continue
            if old=='boot-test' and rel.name=='IN_FLIGHT.md':continue
            if path.is_file() and not path.is_symlink() and (allowed(rel) or (old=='platforms' and rel.parts[0]=='profiles' and path.suffix=='.json')):copy(path,ROOT/new/rel)
    # Complete changed NVIDIA sources supplement the exact incremental patches.
    manifest=json.loads((source/'patches-nvidia/source-manifest.json').read_text())
    for name in manifest:
        path=source/'nvidia-driver-work'/name
        if path.is_file():copy(path,ROOT/'components/drivers/nvidia/overrides'/name)
    for name in ['COPYING','README.md']:
        path=source/'nvidia-driver-work'/name
        if path.is_file():copy(path,ROOT/'components/drivers/nvidia'/name)
    stock=Path('/home/nirusaki/.cache/optimus-research/stock-compat/linux-7.3.6')
    receipt=json.loads((stock/'optimux-i915-port.json').read_text())
    for name in receipt['source_changes']:
        path=stock/'drivers/gpu/drm/i915'/name
        if not path.is_file():raise ValueError('Missing changed i915 source: '+name)
        target=ROOT/'components/drivers/i915/overrides'/name
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target)
        records.append(dict(source='stock-i915-port/'+name,destination=str(target.relative_to(ROOT)),sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    copy(source/'COMPONENTS.md',ROOT/'docs/components.md')
    for path in sorted(source.glob('*.csv')):copy(path,ROOT/'docs/research'/path.name)
    for path in sorted((source/'tools').glob('*')):
        if path.is_file() and allowed(path.relative_to(source/'tools')):copy(path,ROOT/'tools/diagnostics'/path.name)
    directory=source/'upstream-fixes/nvkms-allocation-cleanup/tests/kapi-device'
    for path in sorted(directory.iterdir()):
        if path.is_file() and allowed(Path(path.name)):copy(path,ROOT/'tests/upstream/nvkms-allocation'/path.name)
    (ROOT/'docs/source-import.json').write_text(json.dumps(dict(schema=1,import_kind='Existing source snapshot, not reconstructed author history',files=records,excluded=['compiled binaries and objects','downloaded upstream trees','GPU/ACPI firmware dumps','runtime logs and screenshots','local credentials']),indent=2)+'\n')
    print(json.dumps(dict(files=len(records),total_bytes=sum((ROOT/item['destination']).stat().st_size for item in records))))


if __name__=='__main__':main()
