#!/usr/bin/env python3
"""Select the private KWin binary for one Plasma session."""
import os
from pathlib import Path
import signal
import subprocess
import sys

PREFIX = Path(__file__).resolve().parents[1]
MARKER = '# Optimux experimental KWin session\n'


def override_text(prefix):
    # systemd expands specifiers even in quoted arguments.
    def quote(path):
        return '"'+str(path).replace('%','%%').replace('\\','\\\\').replace('"','\\"')+'"'
    return (MARKER+'[Service]\nExecStart=\nExecStart='+quote(prefix/'bin/kwin_wayland_wrapper')+' --xwayland\n'
            +'Environment="PATH='+str(prefix/'bin')+':/usr/local/bin:/usr/bin:/bin"\n'
            +'Environment="LD_LIBRARY_PATH='+str(prefix/'lib')+'"\n'
            +'Environment="QT_PLUGIN_PATH='+str(prefix/'lib/qt6/plugins')+'"\n'
            +'Environment="KWIN_OPTIMUX_MANUAL_TEST=1"\n'
            +'ExecStopPost='+quote(prefix/'bin/optimux-plasma-session')+' --cleanup\n')


def cleanup(prefix, runtime, run=subprocess.run):
    path = runtime/'systemd/user/plasma-kwin_wayland.service.d/90-optimux-test.conf'
    if path.is_file() and path.read_text() == override_text(prefix):
        path.unlink()
        run(['systemctl','--user','daemon-reload'], check=True, timeout=15)


def activate(prefix, runtime, run=subprocess.run):
    probe = run(['systemctl','--user','is-active','--quiet','plasma-kwin_wayland.service'], timeout=5)
    if probe.returncode == 0:
        raise RuntimeError('Log out before starting the Optimux Plasma session')
    path = runtime/'systemd/user/plasma-kwin_wayland.service.d/90-optimux-test.conf'
    text = override_text(prefix)
    if path.exists() and path.read_text() != text:
        raise RuntimeError('An unrelated runtime KWin override already exists')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(text)
    temporary.replace(path)
    try:
        run(['systemctl','--user','daemon-reload'], check=True, timeout=15)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def main():
    runtime = Path(os.environ['XDG_RUNTIME_DIR'])
    if sys.argv[1:] == ['--cleanup']:
        cleanup(PREFIX,runtime)
        return
    if sys.argv[1:]:
        raise RuntimeError('This launcher is selected through the login screen')
    child = None
    requested = 0
    activated = False
    def forward(number, _):
        nonlocal requested
        requested = number
        if child is not None:
            try:
                child.send_signal(number)
            except ProcessLookupError:
                pass
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number,forward)
    try:
        activate(PREFIX,runtime)
        activated = True
        if requested:
            return 128 + requested
        child = subprocess.Popen(['/usr/bin/startplasma-wayland'])
        if requested:
            child.send_signal(requested)
        return child.wait()
    finally:
        if activated:
            cleanup(PREFIX,runtime)


if __name__ == '__main__':
    try:
        raise SystemExit(main() or 0)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print('Optimux Plasma session: '+str(error),file=sys.stderr)
        raise SystemExit(1)
