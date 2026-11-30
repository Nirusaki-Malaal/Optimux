#!/usr/bin/env python3
import os
from pathlib import Path
logdir=Path.home()/'.local/state/optimus-control'
logdir.mkdir(parents=True,exist_ok=True)
with (logdir/'ui.log').open('a') as log:
    os.dup2(log.fileno(),1)
    os.dup2(log.fileno(),2)
binary='/home/nirusaki/.local/lib/optimus-control/optimus-control'
os.execv(binary,[binary])
