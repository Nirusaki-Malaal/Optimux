#!/usr/bin/env python3
"""Install a staged KWin runtime as an additional experimental Plasma session."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def write_entry(entry,prefix):
    entry.parent.mkdir(parents=True,exist_ok=True)
    launcher=prefix/'bin/optimux-plasma-session'
    binary=prefix/'bin/kwin_wayland'
    text=('[Desktop Entry]\nType=Application\nName=Plasma (Optimux Test)\n'
          'Comment=Experimental Optimux KWin session\nDesktopNames=KDE\n'
          'Exec=/usr/lib/plasma-dbus-run-session-if-needed '+str(launcher)+'\n'
          'TryExec='+str(binary)+'\nX-Optimux-Managed=true\n')
    temporary=entry.with_suffix('.new');temporary.write_text(text);temporary.chmod(0o644);temporary.replace(entry)


def install(staged, prefix, root=Path('/')):
    staged, prefix = staged.resolve(strict=True), prefix.absolute()
    if os.geteuid() != 0:
        raise ValueError('Installing the system session requires root')
    if prefix.parent != root/'opt/optimux/compositors/kwin':
        raise ValueError('Choose a new version under /opt/optimux/compositors/kwin')
    if not (staged/'bin/kwin_wayland').is_file() or not (staged/'bin/kwin_wayland_wrapper').is_file():
        raise ValueError('The staged KWin runtime is incomplete')
    for path in staged.rglob('*'):
        if path.is_symlink() and not path.resolve().is_relative_to(staged):
            raise ValueError('Staged symlink escapes the runtime')
        if not (path.is_symlink() or path.is_file() or path.is_dir()):
            raise ValueError('Unsupported staged file')
    entry = root/'usr/local/share/wayland-sessions/plasma-optimux.desktop'
    if entry.exists() and 'X-Optimux-Managed=true' not in entry.read_text():
        raise ValueError('An unrelated Plasma session entry already exists')
    source_hash=hashlib.sha256((staged/'bin/kwin_wayland').read_bytes()).hexdigest()
    recipe=json.loads((HERE/'recipe/manifest.json').read_text())
    if prefix.exists():
        receipt=json.loads((prefix/'receipt.json').read_text())
        if receipt.get('source_binary_sha256')!=source_hash or receipt.get('source_recipe')!=recipe:
            raise ValueError('Existing KWin runtime belongs to another build')
        for name,digest in receipt['files'].items():
            path=prefix/name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                raise ValueError('Installed KWin file changed: '+name)
        write_entry(entry,prefix)
        return dict(prefix=str(prefix),session=str(entry),version=receipt['version'],running_desktop_replaced=False,physical_switch_tested=False)
    prefix.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copytree(staged,prefix,symlinks=True)
        prefix.chmod(0o755)
        launcher=prefix/'bin/optimux-plasma-session'
        shutil.copyfile(HERE/'session.py',launcher);launcher.chmod(0o755)
        binary=prefix/'bin/kwin_wayland'
        subprocess.run(['patchelf','--set-rpath',str(prefix/'lib'),str(binary)],check=True)
        env=dict(os.environ,LD_LIBRARY_PATH=str(prefix/'lib'),QT_QPA_PLATFORM='offscreen',LIBGL_ALWAYS_SOFTWARE='1')
        linked=subprocess.check_output(['ldd',str(binary)],env=env,text=True)
        if 'not found' in linked or str(prefix/'lib/libkwin.so.6') not in linked:
            raise ValueError('The private KWin library or a runtime dependency is unavailable')
        version=subprocess.check_output([str(binary),'--version'],env=env,text=True,stderr=subprocess.STDOUT).strip()
        subprocess.run(['setcap','cap_sys_nice=ep',str(binary)],check=True)
        records={str(path.relative_to(prefix)):hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in prefix.rglob('*') if path.is_file() and not path.is_symlink()}
        (prefix/'receipt.json').write_text(json.dumps(dict(schema=1,version=version,files=records,
            source_recipe=recipe,source_binary_sha256=source_hash,
            experimental=True,physical_handoff_verified=False),indent=2)+'\n')
        write_entry(entry,prefix)
    except BaseException:
        shutil.rmtree(prefix,ignore_errors=True)
        raise
    return dict(prefix=str(prefix),session=str(entry),version=version,
                running_desktop_replaced=False,physical_switch_tested=False)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--staged',type=Path,required=True)
    parser.add_argument('--prefix',type=Path,required=True)
    args=parser.parse_args()
    print(json.dumps(install(args.staged,args.prefix),indent=2))
