#!/usr/bin/python3
"""Start Weston on the verified panel route using profile endpoint identities."""
import json
import os
from pathlib import Path
import sys


def command(config, sysroot=Path('/')):
    profile = json.loads(Path(config['profile']).read_text())
    fields = {'vendor': 'sys_vendor', 'product': 'product_name', 'bios': 'bios_version'}
    if not all((sysroot/'sys/class/dmi/id'/name).read_text().strip() == profile['dmi'][key]
               for key, name in fields.items()):
        return ['/usr/bin/weston', '--shell=kiosk']
    cards = {}
    for role, endpoint in profile['endpoints'].items():
        found = []
        for node in (sysroot/'sys/class/drm').glob('card[0-9]*'):
            if '-' in node.name:
                continue
            try:
                if ((node/'device/driver').resolve().name == endpoint['pci_driver'] and
                    (node/'device/firmware_node/path').read_text().strip() == endpoint['acpi_gpu']):
                    found.append(node.name)
            except OSError:
                continue
        if len(found) == 1:
            cards[role] = found[0]
    try:
        route = (sysroot/'run/optimus-greeter-route/route').read_text().strip()
    except OSError:
        route = 'unknown'
    target = cards.get({'intel': 'integrated', 'nvidia': 'discrete'}.get(route))
    if target is None:
        enabled = [card for card in cards.values() if any(
            (panel/'enabled').read_text().strip() == 'enabled'
            for panel in (sysroot/'sys/class/drm').glob(card+'-eDP-*') if (panel/'enabled').is_file())]
        if len(enabled) == 1:
            target = enabled[0]
    result = ['/usr/bin/weston', '--shell=kiosk']
    if target:
        result.append('--drm-device='+target)
    return result


if __name__ == '__main__':
    try:
        config = json.loads(Path('/etc/optimux/system.json').read_text())
        args = command(config)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print('Optimux greeter: ' + str(error), file=sys.stderr)
        args = ['/usr/bin/weston', '--shell=kiosk']
    if os.environ.get('OPTIMUX_PRINT_GREETER_COMMAND') == '1':
        print(json.dumps(args))
    else:
        os.execv(args[0], args)
