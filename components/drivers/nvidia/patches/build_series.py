#!/usr/bin/env python3
from pathlib import Path
import difflib
import hashlib
import json

out=Path(__file__).resolve().parent
if (out/'0004-mux-eligibility-error-handling-and-diagnostics.patch').exists():
 raise SystemExit('Patches 1 through 3 are frozen after hardware boot; use build_followup.py for patch 4.')
work=out.parent/'nvidia-driver-work'
base=Path('/usr/src/nvidia-620.70.06')
groups={
 '0001-display-id-unsigned-shift.patch':[
  'src/common/unix/common/inc/nv_dpy_id.h','kernel-open/common/inc/nv_dpy_id.h'],
 '0002-read-only-mux-discovery-and-abi-guard.patch':[
  'src/nvidia-modeset/kapi/interface/nvkms-kapi.h','kernel-open/common/inc/nvkms-kapi.h',
  'src/nvidia-modeset/kapi/include/nvkms-kapi-internal.h','src/nvidia-modeset/kapi/src/nvkms-kapi.c',
  'src/nvidia-modeset/kapi/src/nvkms-kapi-mux.c','src/nvidia-modeset/kapi/src/nvkms-kapi-version.c',
  'src/nvidia-modeset/srcs.mk','kernel-open/nvidia-drm/nvidia-drm.c','kernel-open/nvidia-drm/nvidia-drm-encoder.c',
  'tests/display-mux/query.c','tests/display-mux/run.py','tests/display-mux/README.md','DISPLAY-MUX-RFC.md'],
 '0003-native-mapping-and-exact-panel-edid.patch':[
  'kernel-open/nvidia/nv-acpi.c','kernel-open/common/inc/nv.h','src/nvidia/arch/nvalloc/unix/include/nv.h','src/nvidia/arch/nvalloc/unix/src/os.c',
  'src/nvidia-modeset/src/nvkms-rm.c','src/nvidia-modeset/include/nvkms-mux-discovery.h','src/nvidia-modeset/src/nvkms-mux-discovery.c','src/nvidia-modeset/srcs.mk',
  'tests/acpi-ddc/harness.c','tests/acpi-ddc/bridge.c','tests/acpi-ddc/run.py','tests/acpi-ddc/README.md',
  'tests/acpi-dod/harness.c','tests/acpi-dod/run.py','tests/acpi-dod/README.md',
  'tests/mux-discovery/mapping.c','tests/mux-discovery/transport.c','tests/mux-discovery/run.py','tests/mux-discovery/README.md'],
}
manifest={}
virtual={} 
for name,paths in groups.items():
 chunks=[]
 for path in paths:
  before=(base/path).read_bytes() if (base/path).exists() else None
  old=virtual.get(path,before)
  new=(work/path).read_bytes()
  if name.startswith('0002-') and path=='src/nvidia-modeset/srcs.mk':
   new=new.replace(b'SRCS += src/nvkms-mux-discovery.c\n',b'')
  virtual[path]=new
  assert old!=new,path
  manifest[path]={'before_sha256':hashlib.sha256(before).hexdigest() if before is not None else None,'after_sha256':hashlib.sha256(new).hexdigest()}
  chunks.append(f'diff --git a/{path} b/{path}\n')
  if old is None: chunks.append('new file mode 100644\n')
  chunks.extend(difflib.unified_diff(old.decode().splitlines(keepends=True) if old is not None else [],new.decode().splitlines(keepends=True),fromfile=f'a/{path}' if old is not None else '/dev/null',tofile=f'b/{path}'))
 (out/name).write_text(''.join(chunks))
(out/'source-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(f'Packaged {len(groups)} patches, {len(manifest)} files')
