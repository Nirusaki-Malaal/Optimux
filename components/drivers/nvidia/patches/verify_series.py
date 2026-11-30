#!/usr/bin/env python3
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile

out=Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description='Verify immutable NVIDIA patches against pinned preimages.')
parser.add_argument('--base', type=Path)
args = parser.parse_args()
base = args.base or Path('/usr/src/nvidia-620.70.06')
if args.base is None and not base.exists():
 base = out.parent / 'nvidia-source-baseline/620.70.06'
manifest=json.loads((out/'source-manifest.json').read_text())
with tempfile.TemporaryDirectory(prefix='nvidia-mux-patch-check-') as tmp:
 root=Path(tmp)
 for name,data in manifest.items():
  if data['before_sha256'] is not None:
   raw=(base/name).read_bytes()
   assert hashlib.sha256(raw).hexdigest()==data['before_sha256'],name
   target=root/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
 subprocess.run(['git','init','-q','--initial-branch=verify/mux-discovery'],cwd=root,check=True)
 subprocess.run(['git','add','--all'],cwd=root,check=True)
 series=sorted(out.glob('[0-9][0-9][0-9][0-9]-*.patch'))
 assert [int(p.name[:4]) for p in series]==list(range(1,len(series)+1)), 'non-contiguous series'
 for patch in series:
  name=patch.name
  subprocess.run(['git','apply','--index','--check',str(out/name)],cwd=root,check=True)
  subprocess.run(['git','apply','--index',str(out/name)],cwd=root,check=True)
 for name,data in manifest.items():
  assert hashlib.sha256((root/name).read_bytes()).hexdigest()==data['after_sha256'],name
  assert (root/name).read_bytes()==(out.parent/'nvidia-driver-work'/name).read_bytes(),name
 print(f'PASS: {len(series)} NVIDIA patches apply sequentially and reproduce all {len(manifest)} changed files')
