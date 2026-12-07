#!/usr/bin/python3
"""Launch the current user's configured Optimux niri session."""
import json
import os
import runpy
import sys
from pathlib import Path


def command(config, uid):
    if config.stat().st_uid != uid or config.stat().st_mode & 0o022:
        raise RuntimeError('Optimux user session configuration has unsafe ownership or permissions')
    settings = json.loads(config.read_text())
    control = Path(settings['control'])
    if not control.is_absolute():
        raise ValueError('Control prefix must be absolute')
    binary = control/'current/bin/optimus-session'
    if not binary.is_file():
        raise RuntimeError('Optimux control is not installed at the configured prefix')
    return [str(binary)]


def main():
    config = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config'))/'optimux/session.json'
    runtime=None
    try:
        args = command(config, os.getuid())
        release = Path(args[0]).resolve().parents[1]
        settings = json.loads((release/'installation.json').read_text())
        runtime = release/'runtime' if settings['runtime']=='@release/runtime' else Path(settings['runtime'])
        runpy.run_path(str(runtime/'session'))['verify']()
    except (OSError,ValueError,KeyError,RuntimeError) as error:
        print('Optimux session unavailable: '+str(error),file=sys.stderr)
        binary=Path('/usr/bin/niri')
        if not binary.is_file() and runtime is not None:
            binary=runtime/'bin/niri'
        args = [str(binary),'--session']
    os.execv(args[0], args)


if __name__ == '__main__':
    main()
