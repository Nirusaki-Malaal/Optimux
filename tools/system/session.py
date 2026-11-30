#!/usr/bin/python3
"""Launch the managed desktop, with a stock-compositor fallback."""
import json
import os
from pathlib import Path
import runpy
import sys


def main():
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
