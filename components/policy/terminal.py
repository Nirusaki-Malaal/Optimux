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
from terminal_views import TITLES, rows, plain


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
        return self.policy(dict(command='enable') if mode == 'auto' else dict(command='mode', mode=mode), start=True)

    def logs(self):
        state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))
        result = {}
        paths = []
        for directory in ('optimus-policy', 'optimus-control'):
            paths.extend(sorted((state/directory).glob('*.log')))
        sessions = sorted((state/'optimux/sessions').glob('*.log'),
                          key=lambda path: path.stat().st_mtime, reverse=True)
        paths.extend(sessions[:2])
        for path in paths:
            try:
                with path.open('rb') as stream:
                    stream.seek(0, 2)
                    stream.seek(max(0, stream.tell()-16000))
                    result[str(path)] = stream.read().decode(errors='replace')
            except OSError as error:
                result[str(path)] = 'Cannot read log: '+str(error)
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

    def compatibility(self):
        from hardware_check import collect
        return collect()


ITEMS = [('intel', 'Switch to Intel'), ('nvidia', 'Switch to NVIDIA'),
         ('auto', 'Auto mode'), ('manual', 'Manual mode'), ('power', 'Power details'),
         ('logs', 'Logs'), ('updates', 'Update queue'), ('rules', 'Application rules'),
         ('compatibility', 'Hardware compatibility'),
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


def dashboard(screen, backend, initial='status', initial_snapshot=None):
    curses.curs_set(0)
    screen.keypad(True)
    screen.timeout(100)
    styles = dict(text=0, muted=curses.A_DIM, accent=curses.A_BOLD, good=curses.A_BOLD, warn=curses.A_BOLD, error=curses.A_BOLD)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_GREEN, -1)
        styles['accent'] |= curses.color_pair(1)
        styles['good'] |= curses.color_pair(1)
        for index, (role, color) in enumerate([('warn', curses.COLOR_YELLOW), ('error', curses.COLOR_RED)], 2):
            curses.init_pair(index, color, -1)
            styles[role] |= curses.color_pair(index)
    events = queue.Queue()
    snapshot = initial_snapshot or dict(display={}, policy={}, power={})
    selected = 0
    inflight = False
    last_refresh = 0
    page = initial
    detail = None
    technical = False
    log_selection = 0
    data_page = None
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
                    result = backend.policy(dict(command='status'))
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
                if page == 'status' and height >= 23 and width >= 70 and x == 3 and 5 <= y <= 15:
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
                if action != 'refresh':
                    page = 'status'
                message = '; '.join(result.get('errors', [])) or 'Session status refreshed.'
            elif action == 'gui':
                message = result
            else:
                detail = result
                data_page = action
                message = 'Updated. R refreshes this page.'
        except queue.Empty:
            pass
        if not inflight and time.monotonic()-last_refresh > 3:
            last_refresh = time.monotonic()
            submit('refresh' if page == 'status' else page)
        screen.erase()
        height, width = screen.getmaxyx()
        draw(1, 3, 'OPTIMUX', 'accent')
        draw(2, 3, 'GPU control  /  '+TITLES.get(page, 'Overview'), 'muted')
        draw(3, 3, '─'*max(0, width-6), 'muted')
        x = 3
        for number, (name, label) in enumerate(TITLES.items(), 1):
            text = f'{number} {label}  '
            draw(4, x, text, 'accent' if page == name else 'muted')
            x += len(text)
        if page != 'status':
            content = rows(page, detail if data_page == page else None, width-6, technical, log_selection)
            viewport = max(1, height-11)
            scroll = min(scroll, max(0, len(content)-viewport))
            for y, (style, line) in enumerate(content[scroll:scroll+viewport], 5):
                draw(y, 3, line, style)
            draw(height-5, 3, ('Updating… ' if inflight else '')+message, 'muted')
            draw(height-4, 3, f'{scroll+1 if content else 0}–{min(len(content), scroll+viewport)} of {len(content)} lines', 'muted')
            keys = '←→ Log file   ' if page == 'logs' else 'D Driver details   ' if page == 'power' else ''
            draw(height-2, 3, keys+'↑↓ Scroll   PgUp/PgDn   R Refresh   Tab Pages   Esc Back   Q Quit', 'muted')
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
        elif ord('1') <= key < ord('1') + len(TITLES):
            page = list(TITLES)[key-ord('1')]
            scroll = 0
            last_refresh = 0
        elif key == 9:
            pages = list(TITLES)
            page = pages[(pages.index(page)+1) % len(pages)]
            scroll = 0
            last_refresh = 0
        elif page != 'status':
            if key == 27:
                page = 'status'
                scroll = 0
                last_refresh = 0
            elif key in (curses.KEY_DOWN, ord('j')):
                scroll += 1
            elif key in (curses.KEY_UP, ord('k')):
                scroll = max(0, scroll-1)
            elif key == curses.KEY_NPAGE:
                scroll += max(1, height-11)
            elif key == curses.KEY_PPAGE:
                scroll = max(0, scroll-max(1, height-11))
            elif key in (curses.KEY_HOME, ord('g')):
                scroll = 0
            elif key in (curses.KEY_END, ord('G')):
                scroll = max(0, len(content)-max(1, height-11))
            elif page == 'logs' and key in (curses.KEY_LEFT, curses.KEY_RIGHT):
                count = len(detail) if data_page == page and isinstance(detail, dict) else 0
                if count:
                    log_selection = (log_selection+(1 if key == curses.KEY_RIGHT else -1)) % count
                    scroll = 0
            elif page == 'power' and key in (ord('d'), ord('D')):
                technical = not technical
            elif key in (ord('r'), ord('R')) and not inflight:
                submit(page)
        elif key in (curses.KEY_UP, ord('k')):
            selected = (selected-1) % len(ITEMS)
        elif key in (curses.KEY_DOWN, ord('j')):
            selected = (selected+1) % len(ITEMS)
        elif key in (10, 13, curses.KEY_ENTER):
            action = ITEMS[selected][0]
            if enabled(action, snapshot, inflight):
                if action in TITLES:
                    page = action
                    scroll = 0
                submit(action)
            else:
                message = 'Unavailable: check mode, handoff state and pending reboot.'
        elif key in (ord('r'), ord('R')) and not inflight:
            submit('refresh')


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = '--json' in argv
    if as_json:
        argv.remove('--json')
    parser = argparse.ArgumentParser(prog='optimux', description='Optimux terminal control')
    parser.add_argument('--json', action='store_true', help='Explicit machine-readable output')
    parser.add_argument('command', nargs='?', default='tui',
                        choices=['tui', 'status', 'power', 'switch', 'mode', 'logs', 'updates', 'rules', 'compatibility', 'gui', 'policy', 'session'])
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    root = Path(os.environ['OPTIMUS_CONTROL_ROOT'])
    backend = Backend(root)
    if args.command == 'session':
        if args.arguments or as_json:
            parser.error('session takes no arguments')
        helper = root/'libexec/system-session'
        os.execv(sys.executable, [sys.executable, str(helper)])
    if args.command == 'gui':
        if args.arguments or as_json:
            parser.error('gui takes no arguments')
        os.execv(str(root/'bin/optimus-control'), [str(root/'bin/optimus-control')])
    page = 'status'
    value = None
    if args.command == 'policy':
        if args.arguments[:1] == ['daemon']:
            os.execv(sys.executable, [sys.executable, str(root/'policy/service.py'), *args.arguments])
        if not args.arguments or args.arguments == ['status']:
            args.command = 'rules'
            args.arguments = []
        else:
            backend.connect()
            result = subprocess.run([sys.executable, str(root/'policy/service.py'), *args.arguments],
                                    capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or 'Policy request failed')
            if any(flag in args.arguments for flag in ('-h', '--help')):
                print(result.stdout, end='')
                return 0
            value = json.loads(result.stdout)
            page = 'rules'
    if args.command in ('switch', 'mode'):
        choices = ('intel', 'nvidia') if args.command == 'switch' else ('manual', 'auto')
        if len(args.arguments) != 1 or args.arguments[0] not in choices:
            parser.error(args.command+' requires one of: '+', '.join(choices))
        getattr(backend, args.command)(args.arguments[0])
        value = backend.snapshot()
    elif args.command != 'policy' and args.arguments:
        parser.error('Unexpected arguments: '+' '.join(args.arguments))
    if args.command == 'tui' and as_json:
        parser.error('Choose a data command with --json, for example: optimux power --json')
    if args.command in TITLES:
        page = args.command
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and not as_json
    if interactive:
        locale.setlocale(locale.LC_ALL, '')
        curses.wrapper(lambda screen: dashboard(screen, backend, page, value if page == 'status' else None))
        return 0
    if args.command == 'tui':
        parser.error('The dashboard needs a terminal. Use optimux status for a readable report.')
    if value is None:
        if page == 'status':
            value = backend.snapshot()
        elif page == 'power':
            value = power_status()
        elif page == 'rules':
            value = backend.policy(dict(command='status'))
        else:
            value = getattr(backend, page)()
    print(json.dumps(value, indent=2, ensure_ascii=False) if as_json else plain(page, value))
    return 1 if page == 'status' and value.get('errors') else 0
