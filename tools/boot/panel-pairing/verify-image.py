#!/usr/bin/env python3
from pathlib import Path
import hashlib,json,subprocess,tempfile
root=Path(__file__).resolve().parent
manifest=json.loads((root/'image-manifest.json').read_text())
image=Path(manifest['image'])
assert hashlib.sha256(image.read_bytes()).hexdigest()==manifest['image_sha256']
required=['nvidia','nvidia-modeset','nvidia-drm','nvidia-uvm']
with tempfile.TemporaryDirectory(prefix='optimus-image-check-') as tmp:
 tree=Path(tmp)
 result=subprocess.run(['lsinitcpio','--cpio','--extract',str(image)],cwd=tree,capture_output=True,text=True)
 if result.returncode:raise RuntimeError(result.stderr)
 for name in required:
  files=list(tree.rglob(name+'.ko'))
  assert len(files)==1,(name,files)
  actual=hashlib.sha256(files[0].read_bytes()).hexdigest()
  assert actual==manifest['modules'][name]['sha256'],name
  if name in ['nvidia-drm','nvidia-modeset']:
   assert b'620.70.06-display-mux-rfc1' in files[0].read_bytes(),name
  if name == 'nvidia-drm':
   assert b'connector %s object %u type %u' in files[0].read_bytes()
  if name == 'nvidia-modeset':
   assert b'Dynamic MUX native mapping installed: display' in files[0].read_bytes()
 config=(tree/'buildconfig').read_text()
 assert all(name.replace('-','_') in config for name in required)
 result={'image_sha256':manifest['image_sha256'],'four_module_hashes_match':True,'both_kapi_abi_tags_present':True,'both_pairing_diagnostics_present':True,'forced_module_list_present':True,'installed_or_booted':False}
 (root/'image-verification.json').write_text(json.dumps(result,indent=2)+'\n')
 print('PASS: extracted image matches all four patched module hashes, ABI tags and explicit early-load configuration; not installed or booted')
