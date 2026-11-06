#!/usr/bin/python3
"""Read-only hardware sequence and compositor callback timing evidence."""
import argparse
from pathlib import Path
import subprocess
import json
import time
import re

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent.parent

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    result = {'boot_id': boot, 'observed_unix': time.time(), 'hardware_switch_triggered': False,
        'hardware_sequence_samples': [],
        'measurement_limits': 'CRTC sequence rate is hardware refresh; completion FPS includes idle gaps and callback scheduling. Render-submit time is not GPU timer-query time.'}
    for card in sorted(Path('/dev/dri').glob('card[0-9]*')):
        p = subprocess.run([str(BASE/'drm-refresh'), str(card)], capture_output=True, text=True, timeout=8)
        result['hardware_sequence_samples'].append({'device':str(card),'exit':p.returncode,
            'samples':[json.loads(row) for row in p.stdout.splitlines() if row.startswith('{')],
            'stderr':p.stderr})
    p = subprocess.run(['journalctl','--boot='+boot.replace('-',''),'_COMM=niri','--no-pager',
        '--grep=optimus-frame-timing','-n','20','-o','json'],capture_output=True,text=True,timeout=5)
    result['compositor_samples'] = [json.loads(row) for row in p.stdout.splitlines() if row.startswith('{')]
    for row in result['compositor_samples']:
        message = row.get('MESSAGE', '')
        if isinstance(message, list):
            message = bytes(message).decode('utf-8', errors='replace')
        plain = re.sub(r'\x1b\[[0-9;]*m', '', message)
        row['decoded_message'] = plain
        fields = {key:float(value) for key,value in re.findall(
            r'\b([a-z_][a-z_0-9]*)=([0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)', plain)}
        row['timing_fields'] = fields
    parsed = [row['timing_fields'] for row in result['compositor_samples']]
    fps = [row['observed_completion_fps'] for row in parsed if 'observed_completion_fps' in row]
    result['window_summary'] = {
        'completion_fps_range_including_idle': [min(fps),max(fps)] if fps else None,
        'cpu_transfer_attempts':sum(row.get('cpu_transfer_attempts',0) for row in parsed),
        'gpu_shadow_copies':sum(row.get('gpu_shadow_copies',0) for row in parsed),
        'controlled_animation_benchmark':False}
    result['journal_stderr'] = p.stderr
    result['compositor_measurement_available'] = bool(result['compositor_samples'])
    result['boot_unchanged'] = boot == Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    output = args.output or ROOT/'validation'/('timings-'+boot[:8]+'-'+str(time.time_ns())+'.json')
    with output.open('x') as f: json.dump(result,f,indent=2)
    print(json.dumps({'report':str(output),'compositor_measurement_available':result['compositor_measurement_available'],
        'hardware_switch_triggered':False}))
if __name__ == '__main__': main()
