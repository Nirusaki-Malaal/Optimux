import configparser
import json
from pathlib import Path
import shutil
from installer import atom_json,sha



def migrate_session_entries(prefix, sysroot=Path('/')):
    directories = {'/usr/share/wayland-sessions', '/usr/local/share/wayland-sessions'}
    configs = sorted((sysroot/'etc/sddm.conf.d').glob('*.conf'))
    configs.append(sysroot/'etc/sddm.conf')
    for path in configs:
        if not path.is_file():
            continue
        config = configparser.ConfigParser(interpolation=None, strict=False)
        config.read(path)
        value = config.get('Wayland', 'SessionDir', fallback='')
        for directory in value.split(','):
            directory = directory.strip()
            if directory.startswith('/') and '..' not in Path(directory).parts:
                directories.add(directory)
    changes = []
    old = '/usr/local/bin/optimux-session'
    new = '/usr/lib/optimux/session'
    for directory in sorted(directories):
        for path in sorted((sysroot/directory.lstrip('/')).glob('*.desktop')):
            text = path.read_text()
            updated = text
            for key in ('Exec', 'TryExec'):
                for value in (old, '"'+old+'"'):
                    updated = updated.replace(key+'='+value+'\n', key+'='+new+'\n')
            if updated != text:
                if path.is_symlink():
                    raise ValueError('Resolve the managed session symlink before migration: '+str(path))
                changes.append((path, updated))
    if changes:
        helper = sysroot/new.lstrip('/')
        if not helper.is_file():
            source = prefix/'current/libexec/system-session'
            if not source.is_file():
                raise ValueError('Missing private session helper: '+str(source))
            helper.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, helper)
            helper.chmod(0o755)
        if not helper.stat().st_mode & 0o111:
            raise ValueError('Private session helper is not executable')
        for path, text in changes:
            temporary = path.with_name('.'+path.name+'.optimux-new')
            temporary.write_text(text)
            temporary.chmod(path.stat().st_mode & 0o777)
            temporary.replace(path)
    return [str(path) for path, _ in changes]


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
    migrate_session_entries(prefix, sysroot)
    retired = {'usr/local/bin/optimus-control': prefix/'current/bin/optimus-control',
               'usr/local/bin/optimus-policy': prefix/'current/bin/optimus-policy'}
    for name, destination in retired.items():
        old = sysroot/name
        if old.is_symlink() and old.readlink() == destination:
            old.unlink()
    atom_json(prefix/'desktop-integration.json',dict(files=list(paths),stock_files_replaced=False))
    return dict(desktop_entry=True,commands=['optimux'],stock_files_replaced=False)
