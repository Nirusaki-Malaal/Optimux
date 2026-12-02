#!/usr/bin/env python3
"""Open the Optimux terminal frontend in the installed release."""
import os
from pathlib import Path
import sys

binary = Path(__file__).resolve().with_name('optimus-control')
os.execv(binary, [str(binary), '--terminal', *sys.argv[1:]])
