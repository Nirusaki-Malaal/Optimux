"""Check that boot and desktop module pins describe the same runtime."""
import hashlib
import json
from pathlib import Path


def validate_runtime(prefix,manifest=None):
    prefix=Path(prefix)
    manifest=manifest or json.loads((prefix/'manifest.json').read_text())
    runtime=prefix/'runtime'
    desktop=json.loads((runtime/'manifest.json').read_text())
    stack=json.loads((runtime/'stack-manifest.json').read_text())
    if any(record.get('kernel')!=manifest['kernel'] for record in (desktop,stack)):
        raise ValueError('Boot and desktop kernel versions differ')
    records={**stack['modules'],**desktop.get('kernel_modules',{})}
    for name,expected in manifest['modules'].items():
        if name in ('kvmgt','nvidia-peermem'):continue
        actual=records.get(name,{})
        if any(actual.get(key)!=expected.get(key) for key in ('sha256','elf_build_id')):
            raise ValueError('Boot and desktop module pins differ: '+name)
    binary=runtime/'bin/niri'
    with binary.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    if digest!=desktop['niri_sha256'] or digest!=manifest['niri_sha256']:
        raise ValueError('Boot and desktop compositor pins differ')
    return True
