#!/usr/bin/env python3
"""Finish a requested shell migration even when its graceful exit is slow."""
import os
import select
import subprocess
import sys
from pathlib import Path


def wait_then_launch(fd, launch):
    while True:
        try:
            ready, _, _ = select.select([fd], [], [])
        except InterruptedError:
            continue
        if ready:
            break
    os.close(fd)
    return launch()


def main():
    fd = int(sys.argv[1])
    binary = sys.argv[2]
    launcher = str(Path(__file__).resolve().with_name('launch.py'))
    def launch():
        return subprocess.run([binary, 'msg', '--json', 'action', 'spawn', '--', 'python3', launcher],
                              capture_output=True, text=True, timeout=10, check=True)
    try:
        wait_then_launch(fd, launch)
        print('Shell migration: previous process exited; native relaunch requested.', flush=True)
    except (OSError, subprocess.SubprocessError) as error:
        print('Shell migration relaunch failed: '+str(error), file=sys.stderr, flush=True)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
