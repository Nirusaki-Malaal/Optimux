#!/usr/bin/env python3
"""Observe loaded modules without loading modules or issuing device ioctls."""
from pathlib import Path
import json,struct
root=Path(__file__).resolve().parent
expected=json.loads((root/'image-manifest.json').read_text())
boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
rows={}
for name in ['nvidia','nvidia-modeset','nvidia-drm','nvidia-uvm']:
 note=Path('/sys/module')/name.replace('-','_')/'notes/.note.gnu.build-id'
 actual=None
 if note.exists():
  raw=note.read_bytes()
  namesz,size,kind=struct.unpack_from('<III',raw)
  start=12+(namesz+3)//4*4
  if kind!=3 or raw[12:12+namesz]!=b'GNU\0' or start+size>len(raw):raise ValueError(f'invalid module note: {name}')
  actual=raw[start:start+size].hex()
 rows[name]={'loaded_elf_build_id':actual,'expected_elf_build_id':expected['modules'][name]['elf_build_id'],'match':actual==expected['modules'][name]['elf_build_id']}
result={'boot_id':boot,'boot_id_changed':boot!=expected['pretest_boot_id'],'kernel':Path('/proc/sys/kernel/osrelease').read_text().strip(),'modules':rows,'all_four_build_ids_match':all(row['match'] for row in rows.values())}
(root.parent.parent/'validation/discovery-diagnostic-v2-boot-observation.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))
