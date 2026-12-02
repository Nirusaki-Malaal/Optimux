import json
from pathlib import Path
import shutil
from installer import atom_json,sha


def desktop(prefix,sysroot=Path('/')):
    release=(prefix/'current').resolve()
    paths={
        'usr/share/applications/dev.optimus.Control.desktop':(
            '[Desktop Entry]\nType=Application\nName=Optimux\nComment=Choose the display GPU\nExec='+
            json.dumps(str(prefix/'current/bin/optimux'))+' gui'+
            '\nIcon=optimux\nTerminal=false\nCategories=Settings;HardwareSettings;\nStartupWMClass=dev.optimus.Control\n'),
        'usr/local/bin/optimux':str(prefix/'current/bin/optimux'),
}
    paths['usr/share/pixmaps/optimux.png']=str(prefix/'current/share/icons/optimux.png')
    links={'usr/local/bin/optimux','usr/share/pixmaps/optimux.png'}
    upgrades = set()
    for name,value in paths.items():
        target=sysroot/name
        if target.exists() or target.is_symlink():
            equal=target.is_symlink() and str(target.readlink())==value if name in links else target.is_file() and target.read_text()==value
            if not equal and name == 'usr/share/applications/dev.optimus.Control.desktop':
                previous = value.replace(json.dumps(str(prefix/'current/bin/optimux'))+' gui',
                                         json.dumps(str(prefix/'current/bin/optimus-control')))
                if target.is_file() and not target.is_symlink() and target.read_text() == previous:
                    upgrades.add(name)
                    equal = True
            if not equal:raise ValueError('Existing integration differs: '+str(target))
    for name,value in paths.items():
        target=sysroot/name;target.parent.mkdir(parents=True,exist_ok=True)
        if name in upgrades:
            target.write_text(value)
        elif not target.exists() and not target.is_symlink():
            if name in links:target.symlink_to(value)
            else:target.write_text(value);target.chmod(0o644)
    retired = {'usr/local/bin/optimus-control': prefix/'current/bin/optimus-control',
               'usr/local/bin/optimus-policy': prefix/'current/bin/optimus-policy'}
    for name, destination in retired.items():
        old = sysroot/name
        if old.is_symlink() and old.readlink() == destination:
            old.unlink()
    atom_json(prefix/'desktop-integration.json',dict(files=list(paths),stock_files_replaced=False))
    return dict(desktop_entry=True,commands=['optimux'],stock_files_replaced=False)
