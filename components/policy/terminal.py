"""Shared terminal dashboard and command frontend for Optimux."""
import argparse
import curses
import json
import locale
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time

from power_status import status as power_status


class Backend:
    def __init__(self, root):
        self.root = Path(root)
        self.adapter = None

    def connect(self):
        if self.adapter is None:
            from adapters import load
            adapter = load()
            base = Path(os.environ.get('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}'))
            os.environ.update(adapter.discover(base, os.environ.get('WAYLAND_DISPLAY')))
            self.adapter = adapter
        return self.adapter

    def policy(self, request, start=False):
        self.connect()
        from service import client
        return client(request, start=start)

    def snapshot(self):
        result = dict(power=power_status(), display={}, policy={}, errors=[])
        for name, read in [('display', lambda: self.connect().display_status()),
                           ('policy', lambda: self.policy(dict(command='status')))]:
            try:
                result[name] = read()
            except Exception as error:
                result['errors'].append(f'{name}: {error}')
        return result

    def switch(self, target):
        before = self.policy(dict(command='status'))
        if before.get('mode') != 'manual':
            raise RuntimeError('Select Manual mode before choosing a GPU.')
        if before.get('busy'):
            raise RuntimeError('A GPU switch is already running.')
        if power_status().get('reboot_required'):
            raise RuntimeError('Reboot to load the staged driver before switching GPUs.')
        # The existing frontend owns the switch checks and recovery path.
        result = subprocess.run([sys.executable, str(self.root/'policy/backend_cli.py'),
                                 'switch', target], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError((result.stderr or result.stdout or 'GPU switch failed')[-4000:])
        return self.snapshot()

    def mode(self, mode):
        if mode == 'auto' and power_status().get('reboot_required'):
            raise RuntimeError('Reboot to load the staged driver before enabling Auto.')
        return self.policy(dict(command='mode', mode=mode), start=True)

    def logs(self):
        state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))
        result = {}
        for directory in ('optimus-policy', 'optimus-control'):
            for path in sorted((state/directory).glob('*.log')):
                with path.open('rb') as stream:
                    stream.seek(0, 2)
                    stream.seek(max(0, stream.tell()-16000))
                    result[str(path)] = stream.read().decode(errors='replace')
        return result or {'logs': 'No log files found.'}

    def updates(self):
        result = {}
        for name, path in [('queue', '/var/lib/optimus-control-updates/request.json'),
                           ('build', '/var/lib/optimus-control-build/result.json')]:
            try:
                result[name] = json.loads(Path(path).read_text())
            except FileNotFoundError:
                result[name] = {'state': 'No recorded '+name}
            except (OSError, ValueError) as error:
                result[name] = {'error': str(error)}
        return result


ITEMS = [('intel', 'Switch to Intel'), ('nvidia', 'Switch to NVIDIA'),
         ('auto', 'Auto mode'), ('manual', 'Manual mode'), ('power', 'Power details'),
         ('logs', 'Logs'), ('updates', 'Update queue'), ('rules', 'Application rules'),
         ('gui', 'Open graphical control')]


def enabled(action, snapshot, working=False):
    if working:
        return False
    if action == 'auto' and snapshot.get('power', {}).get('reboot_required') is True:
        return False
    if action in ('intel', 'nvidia'):
        return (snapshot.get('policy', {}).get('mode') == 'manual'
                and not snapshot.get('policy', {}).get('busy')
                and action in snapshot.get('display', {}).get('available_targets', [])
                and snapshot.get('power', {}).get('reboot_required') is not True)
    return True


def dashboard(screen, backend):
    curses.curs_set(0)
    screen.keypad(True)
    screen.timeout(100)
    styles = dict(text=0, muted=curses.A_DIM, accent=curses.A_BOLD)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_GREEN, -1)
        styles['accent'] |= curses.color_pair(1)
    events = queue.Queue()
    snapshot = dict(display={}, policy={}, power={})
    selected = 0
    inflight = False
    last_refresh = 0
    detail = None
    scroll = 0
    message = 'Connecting to the current session…'

    def submit(action):
        nonlocal inflight
        inflight = True
        def work():
            try:
                if action in ('intel', 'nvidia'):
                    result = backend.switch(action)
                elif action in ('manual', 'auto'):
                    backend.mode(action)
                    result = backend.snapshot()
                elif action in ('refresh',):
                    result = backend.snapshot()
                elif action == 'power':
                    result = power_status()
                elif action == 'rules':
                    result = backend.policy(dict(command='status')).get('rules', [])
                elif action == 'gui':
                    subprocess.Popen([str(backend.root/'bin/optimus-control')],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)
                    result = 'Graphical control launched.'
                else:
                    result = getattr(backend, action)()
                events.put((action, result, None))
            except Exception as error:
                events.put((action, None, str(error)))
        threading.Thread(target=work, daemon=True).start()

    def draw(y, x, text, style='text'):
        height, width = screen.getmaxyx()
        if 0 <= y < height and x < width-1:
            try:
                limit = width-x-1
                if detail is None and height >= 23 and width >= 70 and x == 3 and 5 <= y <= 15:
                    limit = width-38
                screen.addnstr(y, x, str(text), max(0, limit), styles[style])
            except curses.error:
                pass

    while True:
        try:
            action, result, error = events.get_nowait()
            inflight = False
            if error:
                message = error
            elif action in ('refresh', 'intel', 'nvidia', 'manual', 'auto'):
                snapshot = result
                message = '; '.join(result.get('errors', [])) or 'Session status refreshed.'
            elif action == 'gui':
                message = result
            else:
                detail = json.dumps(result, indent=2, ensure_ascii=False).splitlines()
                scroll = 0
        except queue.Empty:
            pass
        if not inflight and detail is None and time.monotonic()-last_refresh > 3:
            last_refresh = time.monotonic()
            submit('refresh')
        screen.erase()
        height, width = screen.getmaxyx()
        draw(1, 3, 'OPTIMUX', 'accent')
        draw(2, 3, 'GPU control  /  current desktop session', 'muted')
        draw(3, 3, '─'*max(0, width-6), 'muted')
        if detail is not None:
            for row, line in enumerate(detail[scroll:scroll+max(1, height-8)], 5):
                draw(row, 3, line)
            draw(height-2, 3, '↑↓ Scroll   Esc Back   Q Quit', 'muted')
        elif height < 23 or width < 70:
            draw(5, 2, 'Resize to 70 × 23 or larger. Q exits.')
        else:
            display, policy, power = (snapshot.get(k, {}) for k in ('display', 'policy', 'power'))
            draw(5, 3, 'DISPLAY', 'muted')
            draw(6, 3, display.get('gpu', 'Unavailable'), 'accent')
            draw(7, 3, ' · '.join(str(display[k]) for k in ('output', 'resolution', 'refresh', 'scale') if k in display))
            draw(9, 3, 'POLICY', 'muted')
            draw(10, 3, f"Mode: {policy.get('mode', 'unavailable')}  |  Target: {policy.get('desired_route') or 'none'}")
            draw(11, 3, policy.get('reason', 'Backend has not responded.'))
            draw(13, 3, 'NVIDIA POWER', 'muted')
            devices = power.get('devices', [])
            draw(14, 3, ', '.join(f"{d['pci']}: {d['runtime_status']}" for d in devices) or 'No NVIDIA GPU detected')
            draw(15, 3, 'Reboot needed to load staged driver fix.' if power.get('reboot_required') else 'Idle power is measured without opening GPU device nodes.', 'muted')
            for row in range(5, 16):
                draw(row, width-32, '│', 'muted')
            for index, (action, label) in enumerate(ITEMS):
                active = enabled(action, snapshot, inflight)
                draw(5+index, max(40, width-29), ('› ' if index == selected else '  ')+label,
                     'accent' if index == selected and active else 'text' if active else 'muted')
            draw(height-5, 3, ('Working… ' if inflight else '')+message)
            draw(height-3, 3, 'Manual GPU controls are disabled in Auto mode.', 'muted')
            draw(height-2, 3, '↑↓ Navigate   Enter Select   R Refresh   Q Quit', 'muted')
        screen.refresh()
        key = screen.getch()
        if key in (ord('q'), ord('Q')):
            if not inflight:
                return
            message = 'Waiting for the current operation to finish.'
        elif detail is not None:
            if key == 27:
                detail = None
            elif key in (curses.KEY_DOWN, ord('j')):
                scroll = min(max(0, len(detail)-1), scroll+1)
            elif key in (curses.KEY_UP, ord('k')):
                scroll = max(0, scroll-1)
        elif key in (curses.KEY_UP, ord('k')):
            selected = (selected-1) % len(ITEMS)
        elif key in (curses.KEY_DOWN, ord('j')):
            selected = (selected+1) % len(ITEMS)
        elif key in (10, 13, curses.KEY_ENTER):
            action = ITEMS[selected][0]
            if enabled(action, snapshot, inflight):
                submit(action)
            else:
                message = 'Unavailable: check mode, handoff state and pending reboot.'
        elif key in (ord('r'), ord('R')) and not inflight:
            submit('refresh')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='optimux', description='Optimux terminal control')
    parser.add_argument('command', nargs='?', default='tui',
                        choices=['tui', 'status', 'power', 'switch', 'mode', 'logs', 'updates', 'gui', 'policy', 'session'])
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    root = Path(os.environ['OPTIMUS_CONTROL_ROOT'])
    backend = Backend(root)
    if args.command == 'session':
        if args.arguments:
            parser.error('session takes no arguments')
        helper = root/'libexec/system-session'
        os.execv(sys.executable, [sys.executable, str(helper)])
    if args.command == 'policy':
        os.execv(sys.executable, [sys.executable, str(root/'policy/service.py'), *args.arguments])
    if args.command in ('switch', 'mode'):
        choices = ('intel', 'nvidia') if args.command == 'switch' else ('manual', 'auto')
        if len(args.arguments) != 1 or args.arguments[0] not in choices:
            parser.error(args.command+' requires one of: '+', '.join(choices))
    elif args.arguments:
        parser.error('Unexpected arguments: '+' '.join(args.arguments))
    if args.command == 'tui':
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            parser.error('The dashboard needs a terminal. Use optimux status or optimux power for JSON.')
        locale.setlocale(locale.LC_ALL, '')
        curses.wrapper(lambda screen: dashboard(screen, backend))
        return 0
    if args.command == 'gui':
        os.execv(str(root/'bin/optimus-control'), [str(root/'bin/optimus-control')])
    if args.command in ('switch', 'mode'):
        result = getattr(backend, args.command)(args.arguments[0])
    elif args.command == 'status':
        result = backend.snapshot()
    elif args.command == 'power':
        result = power_status()
    else:
        result = getattr(backend, args.command)()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 1 if args.command == 'status' and result.get('errors') else 0
