#!/usr/bin/env python3
"""Retired installer: install the current diagnostic entry and clean older entries."""
from pathlib import Path
import runpy

latest = Path('/mnt/files/optimus-research/boot-test/diagnostic-v3/add-grub-entry.py')
if not latest.is_file():
    raise SystemExit('Latest diagnostic installer is missing; no boot changes made.')
runpy.run_path(str(latest), run_name='__main__')
