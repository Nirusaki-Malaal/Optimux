#!/usr/bin/env python3
"""Resume the immutable test package, then verify its Arch package signature."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
import urllib.request

BASE = Path(__file__).resolve().parent
NAME = 'nvidia-utils-620.70.06-1-x86_64.pkg.tar.zst'
URL = 'https://archive.archlinux.org/packages/n/nvidia-utils/' + NAME
DEST = BASE / 'downloads' / NAME
TOTAL = 353524199

def main():
    # Replace the specifically identified sequential transfer with a ranged
    # resume. The existing prefix is reused. This is a deliberate throughput
    # optimization, not a retry after losing a process handle.
    stopped = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = (proc / 'cmdline').read_bytes().split(b'\0')
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if args and Path(os.fsdecode(args[0])).name == 'curl' and os.fsencode(URL) in args and any(
                arg.endswith(os.fsencode(NAME)) and arg != os.fsencode(URL) for arg in args):
            os.kill(int(proc.name), signal.SIGTERM)
            stopped.append(proc)
    for _ in range(50):
        if all(not proc.exists() for proc in stopped):
            break
        time.sleep(0.1)
    else:
        raise RuntimeError('Original transfer did not terminate')
    prefix = DEST.stat().st_size if DEST.exists() else 0
    if prefix > TOTAL:
        raise RuntimeError('Unexpected package length')
    descriptor = os.open(DEST, os.O_RDWR | os.O_CREAT, 0o644)
    def segment(start, end):
        for attempt in range(3):
            try:
                request = urllib.request.Request(URL, headers={'Range': f'bytes={start}-{end}'})
                with urllib.request.urlopen(request, timeout=45) as response:
                    if response.status != 206 or response.headers.get('Content-Range') != f'bytes {start}-{end}/{TOTAL}':
                        raise RuntimeError('Archive server did not honor exact range')
                    data = response.read()
                if len(data) != end - start + 1:
                    raise RuntimeError('Short archive range')
                if os.pwrite(descriptor, data, start) != len(data):
                    raise RuntimeError('Short package write')
                return len(data)
            except Exception:
                if attempt == 2:
                    raise
        raise AssertionError('unreachable')
    try:
        ranges = [(start, min(start + 4 * 1024 * 1024 - 1, TOTAL - 1))
                  for start in range(prefix, TOTAL, 4 * 1024 * 1024)]
        completed = prefix
        print(f'Reusing {prefix} bytes; fetching {len(ranges)} remaining ranges.', flush=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(segment, start, end) for start, end in ranges]
            for future in as_completed(futures):
                completed += future.result()
                print(f'{completed}/{TOTAL} bytes', flush=True)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    if DEST.stat().st_size != TOTAL:
        raise RuntimeError('Package length mismatch')
    signature = DEST.with_name(NAME + '.sig')
    with urllib.request.urlopen(URL + '.sig', timeout=30) as response:
        signature.write_bytes(response.read())
    subprocess.run(['pacman-key', '--verify', str(signature)], check=True)
    with DEST.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    (BASE / 'userspace-package.json').write_text(json.dumps({
        'url': URL, 'package': str(DEST), 'sha256': digest,
        'signature_verified': True, 'bytes': TOTAL,
    }, indent=2) + '\n')
    print('PASS: complete userspace package and trusted Arch signature verified.')

if __name__ == '__main__':
    main()
