#!/usr/bin/python3
"""Launch the managed desktop, with a stock-compositor fallback."""
import json
import os
from pathlib import Path
import runpy
import sys


def retain_session_log():
    state = Path(os.environ.get('XDG_STATE_HOME', Path.home() / '.local/state'))
    directory = state / 'optimux/sessions'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    path = directory / f'{boot}-{os.getpid()}.log'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.dup2(fd, 1)
        os.dup2(fd, 2)
    finally:
        os.close(fd)
    print(f'Optimux session boot={boot} pid={os.getpid()}', flush=True)


def main():
    try:
        retain_session_log()
    except OSError as error:
        print('Cannot retain Optimux session log: ' + str(error), file=sys.stderr)
    config = json.loads(Path('/etc/optimux/system.json').read_text())
    runtime = Path(config['runtime'])
    try:
        runpy.run_path(str(runtime / 'session'))['verify']()
    except (OSError, RuntimeError, KeyError) as error:
        print('Optimux runtime unavailable, starting stock niri: ' + str(error), file=sys.stderr)
        os.execv('/usr/bin/niri', ['niri', '--session', '--config', '/etc/optimux/stock-fallback.kdl'])
    launcher = Path(config['control']) / 'current/bin/optimus-session'
    os.execv(launcher, [str(launcher)])


if __name__ == '__main__':
    main()
