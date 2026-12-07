#!/usr/bin/env python3
"""Validate real module payloads and storage dependencies in a boot image."""
import argparse
import hashlib
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import shutil


def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def audit_image(image, kernel, manifest=None, extractor=None):
    report=dict(image=str(image),image_sha256=sha(image),kernel=kernel,
                passed=False,module_files=0,errors=[],dependencies={},matched_candidate_modules=[])
    with tempfile.TemporaryDirectory(prefix='boot-image-audit-') as directory:
        root=Path(directory)
        tool=extractor or ('mkinitcpio' if shutil.which('lsinitcpio') else 'dracut')
        command=['lsinitcpio','-x',str(image.resolve())] if tool=='mkinitcpio' else ['lsinitrd','--unpack',str(image.resolve())]
        subprocess.run(command,cwd=root,
                       stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,check=True)
        modules=root/'usr/lib/modules'/kernel
        for path in sorted(modules.rglob('*')):
            if '.ko' not in path.name:continue
            name=str(path.relative_to(root))
            if not stat.S_ISREG(path.lstat().st_mode):
                report['errors'].append(name+': module payload is not a regular file')
                continue
            result=subprocess.run(['modinfo','-F','vermagic',str(path)],capture_output=True,text=True)
            if result.returncode or not result.stdout.split() or result.stdout.split()[0]!=kernel:
                report['errors'].append(name+': invalid or mismatched module')
            report['module_files']+=1
        if not report['module_files']:report['errors'].append('No module payloads found')
        if not report['errors']:
            for name in ['nvme','i915','nvidia_drm','drm_handoff_control']:
                result=subprocess.run(['modprobe','-C','/dev/null','-d',str(root),'-S',kernel,
                                       '--show-depends',name],capture_output=True,text=True)
                report['dependencies'][name]=result.stdout.splitlines()
                if result.returncode:report['errors'].append(name+': '+result.stderr.strip())
                for line in result.stdout.splitlines():
                    if not line.startswith('insmod '):continue
                    path=Path(line.split()[1])
                    if not path.is_relative_to(root) or path.is_symlink() or not path.is_file():
                        report['errors'].append(name+': invalid dependency '+str(path))
        if manifest:
            for name,record in manifest['modules'].items():
                if name in ('kvmgt','nvidia-peermem'):continue
                installed=Path(record.get('path',''))
                module_root=Path('/usr/lib/modules')/kernel
                path=(modules/installed.relative_to(module_root) if installed.is_relative_to(module_root)
                      else modules/'updates/optimux'/(name+'.ko'))
                if path.is_symlink() or not path.is_file() or sha(path)!=record['sha256']:
                    report['errors'].append(name+': candidate module differs from manifest')
                else:report['matched_candidate_modules'].append(name)
    report['passed']=not report['errors']
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--kernel',required=True)
    parser.add_argument('--extractor',choices=('mkinitcpio','dracut'))
    parser.add_argument('--manifest',type=Path)
    parser.add_argument('--report',type=Path,required=True)
    args=parser.parse_args()
    manifest=json.loads(args.manifest.read_text()) if args.manifest else None
    report=audit_image(args.image,args.kernel,manifest,args.extractor)
    args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(dict(passed=report['passed'],module_files=report['module_files'],
                         error_count=len(report['errors']),errors=report['errors'][:3])))
    raise SystemExit(0 if report['passed'] else 1)


if __name__=='__main__':main()
