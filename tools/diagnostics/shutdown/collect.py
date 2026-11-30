#!/usr/bin/env python3
"""Collect shutdown evidence; --arm enables same-boot console logging, without rebooting."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent
CONTROLS = {'/sys/module/kernel/parameters/initcall_debug': 'Y',
            '/proc/sys/kernel/printk': '8 4 1 7'}


def run(argv):
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        return dict(exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
    except (OSError, subprocess.TimeoutExpired) as error:
        return dict(error=str(error))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--arm', action='store_true')
    group.add_argument('--restore', type=Path, metavar='STATE_JSON')
    args = parser.parse_args()
    if (args.arm or args.restore) and os.geteuid() != 0:
        parser.error('Run this control action from a root-capable terminal.')
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    if args.restore:
        state = json.loads(args.restore.read_text())
        if state['boot_id'] != boot or set(state['controls']) != set(CONTROLS):
            parser.error('Wrong boot or unexpected control paths; nothing changed.')
        for name, value in state['controls'].items():
            Path(name).write_text(value)
        print('Restored same-boot diagnostics. No reboot triggered.')
        return
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    folder = ROOT / 'validation' / ('shutdown-' + stamp)
    folder.mkdir(mode=0o700)
    commands = {
        'boots': ['journalctl', '--list-boots', '--no-pager'],
        'previous-tail': ['journalctl', '-b', '-1', '--no-pager', '-n', '250'],
        'previous-kernel': ['journalctl', '-b', '-1', '-k', '--no-pager'],
        'current-kernel': ['journalctl', '-b', '0', '-k', '--no-pager'],
        'live': ['python3', str(ROOT / 'boot-test/manual-stack/observe-live.py')],
    }
    for label, argv in commands.items():
        (folder / (label + '.json')).write_text(json.dumps(run(argv), indent=2) + '\n')
    report = dict(boot_id=boot, kernel=os.uname().release, armed=False,
                  reboot_triggered=False, gpu_switch_triggered=False,
                  limits='Persistent journal ends before device shutdown. Console logging does not guarantee persistence or a working panel.')
    if args.arm:
        if Path('/sys/class/dmi/id/product_name').read_text().strip() != 'Predator PHN16-71':
            parser.error('Diagnostic controls scoped to Predator PHN16-71.')
        saved = {name: Path(name).read_text() for name in CONTROLS}
        (folder / 'restore-state.json').write_text(json.dumps(dict(boot_id=boot, controls=saved), indent=2) + '\n')
        changed = []
        try:
            for name, value in CONTROLS.items():
                Path(name).write_text(value + '\n')
                changed.append(name)
        except OSError:
            for name in reversed(changed):
                Path(name).write_text(saved[name])
            raise
        report['armed'] = True
        report['controls_after'] = {name: Path(name).read_text().strip() for name in CONTROLS}
    (folder / 'summary.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(evidence=str(folder), armed=report['armed'], reboot_triggered=False)))


if __name__ == '__main__':
    main()
