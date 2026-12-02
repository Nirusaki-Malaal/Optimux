import json
from pathlib import Path
import shutil
from installer import atom_json,sha


def desktop(prefix,sysroot=Path('/')):
    release=(prefix/'current').resolve()
    paths={
        'usr/share/applications/dev.optimus.Control.desktop':(
            '[Desktop Entry]\nType=Application\nName=Optimux\nComment=Choose the display GPU\nExec='+
            json.dumps(str(prefix/'current/bin/optimus-control'))+
            '\nIcon=optimux\nTerminal=false\nCategories=Settings;HardwareSettings;\nStartupWMClass=dev.optimus.Control\n'),
        'usr/local/bin/optimux':str(prefix/'current/bin/optimux'),
        'usr/local/bin/optimus-control':str(prefix/'current/bin/optimus-control'),
        'usr/local/bin/optimus-policy':str(prefix/'current/bin/optimus-policy')}
    paths['usr/share/pixmaps/optimux.png']=str(prefix/'current/share/icons/optimux.png')
    links={'usr/local/bin/optimux','usr/local/bin/optimus-control','usr/local/bin/optimus-policy','usr/share/pixmaps/optimux.png'}
    for name,value in paths.items():
        target=sysroot/name
        if target.exists() or target.is_symlink():
            equal=target.is_symlink() and str(target.readlink())==value if name in links else target.is_file() and target.read_text()==value
            if not equal:raise ValueError('Existing integration differs: '+str(target))
    for name,value in paths.items():
        target=sysroot/name;target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists() and not target.is_symlink():
            if name in links:target.symlink_to(value)
            else:target.write_text(value);target.chmod(0o644)
    atom_json(prefix/'desktop-integration.json',dict(files=list(paths),stock_files_replaced=False))
    return dict(desktop_entry=True,commands=['optimux','optimus-control','optimus-policy'],stock_files_replaced=False)
