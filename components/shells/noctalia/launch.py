#!/usr/bin/env python3
"""Preserve this laptop's desktop widget placement across its paired eDP names."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import tomllib


def remap(text, target):
    """Change only desktop widgets bound to one of the paired internal endpoints."""
    document = tomllib.loads(text)
    widgets = document.get('desktop_widgets', {}).get('widget', {})
    changed = []
    for section in re.finditer(r'^([ \t]*\[desktop_widgets\.widget\.([^\]\n]+)\][^\n]*\n)(.*?)(?=^[ \t]*\[|\Z)', text, re.M | re.S):
        key = section[2].strip().strip('"')
        widget = widgets.get(key, {})
        if widget.get('output') not in ('eDP-1', 'eDP-2') or widget['output'] == target:
            continue
        body, count = re.subn(r'^(\s*output\s*=\s*)["\']eDP-[12]["\']',
                               lambda m: m[1] + json.dumps(target), section[3], count=1, flags=re.M)
        if count != 1:
            raise RuntimeError('Could not locate exact panel binding for ' + key)
        changed.append((section.start(3), section.end(3), body, key))
    for start, end, body, _ in reversed(changed):
        text = text[:start] + body + text[end:]
    tomllib.loads(text)
    return text, [entry[3] for entry in changed]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    changed = []
    target = None
    # These two DRM endpoints are a single verified panel on this machine only.
    if Path('/sys/class/dmi/id/product_name').read_text().strip() == 'Predator PHN16-71':
        target = None
        for _ in range(30):
            result = subprocess.run([str(Path(os.environ.get('OPTIMUS_MANUAL_RUNTIME','/opt/optimus-manual'))/'bin/niri'), 'msg', '--json', 'outputs'],
                                    capture_output=True, text=True, timeout=3)
            if result.returncode == 0:
                outputs = json.loads(result.stdout)
                panels = [name for name, o in outputs.items() if name in ('eDP-1','eDP-2') and o.get('logical') is not None]
                if len(panels) == 1:
                    target = panels[0]
                    break
            time.sleep(.1)
        if target:
            base = Path(os.environ.get('NOCTALIA_STATE_HOME') or os.environ.get('XDG_STATE_HOME') or Path.home()/'.local/state')
            settings = base/'noctalia/settings.toml'
            if settings.exists():
                original = settings.read_text()
                updated, changed = remap(original, target)
                if changed and not args.dry_run:
                    backups = settings.parent/'optimus-panel-backups'
                    backups.mkdir(mode=0o700, exist_ok=True)
                    backup = backups/(hashlib.sha256(original.encode()).hexdigest()+'.toml')
                    if not backup.exists():
                        shutil.copy2(settings, backup)
                    temporary = settings.with_name('.settings.optimus-panel.'+str(os.getpid()))
                    try:
                        temporary.write_text(updated)
                        os.chmod(temporary, settings.stat().st_mode & 0o777)
                        os.replace(temporary, settings)
                    finally:
                        temporary.unlink(missing_ok=True)
    if args.dry_run:
        print(json.dumps({'widgets_to_rebind': changed, 'target': target}))
        return
    os.execv('/usr/bin/noctalia', ['noctalia'])


if __name__ == '__main__':
    import sys
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print('Panel widget remap skipped: ' + str(error), file=sys.stderr)
        if '--dry-run' in sys.argv:
            raise SystemExit(1)
        os.execv('/usr/bin/noctalia', ['noctalia'])
