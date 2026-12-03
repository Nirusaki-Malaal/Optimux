"""Readable terminal pages shared by interactive and plain-text output."""
from pathlib import Path
import re
import textwrap

TITLES = {'status': 'Overview', 'power': 'Power', 'logs': 'Activity',
          'updates': 'Updates', 'rules': 'Application rules', 'compatibility': 'Compatibility'}
ANSI = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\))')


def clean(value):
    text = ANSI.sub('', str(value))
    return ''.join(c if c in '\n\t' or ord(c) >= 32 and ord(c) != 127 else ' ' for c in text)


def duration(value):
    try:
        seconds = max(0, int(value)//1000)
    except (TypeError, ValueError):
        return 'Unknown'
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    return f'{hours}h {minutes}m {seconds}s' if hours else f'{minutes}m {seconds}s'


def rows(page, data, width, technical=False, selection=0):
    result = []
    width = max(12, width)
    def add(text='', style='text'):
        for line in clean(text).expandtabs(4).split('\n'):
            for part in textwrap.wrap(line, width, replace_whitespace=False, drop_whitespace=False) or ['']:
                result.append((style, part))
    def pair(label, value, style='text'):
        add(f'{label:<22} {value if value is not None else "Unknown"}', style)
    def heading(text):
        if result:
            add()
        add(text.upper(), 'accent')

    if data is None:
        add('Loading…', 'muted')
    elif page == 'compatibility':
        identity = data.get('identity', {})
        heading('Hardware')
        pair('Model', identity.get('product'))
        pair('BIOS', identity.get('bios'))
        pair('CPU', data.get('cpu'))
        pair('Kernel', data.get('kernel'))
        for gpu in data.get('gpus', []):
            pair('GPU', ' / '.join(str(gpu.get(k) or 'Unknown') for k in ('vendor', 'device', 'driver')))
        for panel in data.get('panels', []):
            pair('Panel', panel['connector']+' / '+str(panel.get('status') or 'Unknown'))
        heading('Compatibility evidence')
        matches = data.get('method_code_matches', {})
        pair('Reference methods', f'{sum(v is True for v in matches.values())}/{len(matches)} match')
        pair('Reviewed firmware profile', ', '.join(data.get('exact_profiles', [])) or 'No exact match')
        pair('KWin adapter', data.get('kwin', {}).get('state', 'Unknown'))
        for reason in data.get('blockers', []):
            add(reason, 'warn')
        for error in data.get('firmware_errors', []):
            add(error, 'muted')
        add('Read-only evidence. This report does not enable switching.', 'muted')
    elif page == 'power':
        heading('NVIDIA power')
        devices = data.get('devices', [])
        if not devices:
            add('No NVIDIA display GPU detected.', 'muted')
        for device in devices:
            state = device.get('runtime_status')
            sleeping = state == 'suspended'
            pair('State', 'Sleeping' if sleeping else 'Awake' if state == 'active' else state,
                 'good' if sleeping else 'accent')
            pair('PCI power state', device.get('power_state'))
            pair('Power management', 'Automatic' if device.get('control') == 'auto' else device.get('control'))
            pair('Time awake', duration(device.get('active_ms')))
            pair('Time sleeping', duration(device.get('suspended_ms')))
            pair('Deep sleep allowed', {'1': 'Yes', '0': 'No'}.get(device.get('d3cold_allowed'), 'Unknown'))
            if technical:
                pair('PCI address', device.get('pci'), 'muted')
            add()
        heading('Driver')
        pending = data.get('reboot_required')
        pair('Installed driver', 'Reboot needed' if pending else 'Loaded and up to date' if pending is False else 'Version check unavailable', 'warn' if pending else 'text')
        if data.get('pending_modules'):
            pair('Modules pending reboot', ', '.join(data['pending_modules']), 'warn')
        pair('Fine-grained idle PM', 'Selected' if data.get('fine_grained_explicitly_selected') else 'Not explicitly selected')
        add('An awake GPU may be rendering, displaying content or waiting for idle suspend.', 'muted')
        add('These checks do not open GPU device nodes.', 'muted')
        if technical:
            heading('Technical details')
            pair('Loaded build', data.get('loaded_nvidia_build_id'), 'muted')
            pair('Installed build', data.get('staged_nvidia_build_id'), 'muted')
            pair('Boot ID', data.get('boot_id'), 'muted')
    elif page == 'logs':
        names = list(data)
        if not names:
            add('No log files found.', 'muted')
        else:
            selection = min(selection, len(names)-1)
            path = names[selection]
            add(f'{selection+1} / {len(names)}   {Path(path).name}', 'accent')
            add(path, 'muted')
            add()
            for line in str(data[path]).splitlines() or ['This log is empty.']:
                lower = line.lower()
                style = 'error' if any(x in lower for x in ('traceback', 'error', 'failed', 'exception')) else 'warn' if 'warning' in lower else 'text'
                add(line, style)
    elif page == 'updates':
        for key, title in [('queue', 'Package update queue'), ('build', 'Component builds')]:
            item = data.get(key, {})
            heading(title)
            state = item.get('state', 'Queued' if item.get('targets') else 'No pending updates')
            pair('Status', state.replace('_', ' ').capitalize(), 'error' if state == 'failed' else 'accent')
            if item.get('targets'):
                pair('Packages', ', '.join(item['targets']))
            for key, label in [('reason', 'Reason'), ('error', 'Error')]:
                if item.get(key):
                    pair(label, item[key], 'error' if key == 'error' else 'text')
            for name, version in item.get('versions', {}).items():
                pair(name, version)
            for candidate in item.get('candidates', []):
                add(f"  {candidate.get('recipe', 'Component')}: {candidate.get('state', 'Unknown')}")
                if candidate.get('error'):
                    add(candidate['error'], 'error')
        add()
        add('Package hooks queue updates. Builds are staged before activation.', 'muted')
    elif page == 'rules':
        heading('Applications that request NVIDIA in Auto mode')
        rules = data.get('rules', []) if isinstance(data, dict) else data
        if not rules:
            add('No application rules configured.', 'muted')
        for rule in rules:
            mark = 'Enabled' if rule.get('enabled', True) else 'Disabled'
            add(f"{rule.get('label') or rule.get('app_id', 'Unknown application')}   [{mark}]", 'accent')
            if rule.get('label'):
                add('  '+rule.get('app_id', ''), 'muted')
        if isinstance(data, dict):
            heading('Policy')
            pair('Mode', data.get('mode', 'Unavailable').capitalize())
            pair('Live switching', 'Enabled' if data.get('execution_enabled') else 'Observe only')
            add(data.get('execution_gate') or 'Rules are evaluated by the workload policy.', 'muted')
    else:
        display, policy = data.get('display', {}), data.get('policy', {})
        heading('Display')
        pair('GPU', display.get('gpu', 'Unavailable'), 'accent')
        for key, label in [('output', 'Panel'), ('resolution', 'Resolution'), ('refresh', 'Refresh rate'), ('scale', 'Scale')]:
            pair(label, display.get(key))
        pair('Native rendering', 'Yes' if display.get('native') else 'Unavailable')
        heading('Automatic policy')
        pair('Mode', policy.get('mode', 'Unavailable').capitalize())
        pair('Current target', policy.get('desired_route') or 'None')
        add(policy.get('reason', 'Backend has not responded.'), 'muted')
        for error in data.get('errors', []):
            add(error, 'error')
    return result


def plain(page, data):
    return TITLES.get(page, page).upper()+'\n\n'+'\n'.join(text for _, text in rows(page, data, 100))
