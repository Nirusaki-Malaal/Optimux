#!/usr/bin/env python3
import os
from pathlib import Path
import sys

binary=Path(__file__).resolve().with_name('optimus-control')
os.execv(binary,[str(binary),'--policy',*sys.argv[1:]])
