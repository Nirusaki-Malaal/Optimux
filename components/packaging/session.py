#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

root=Path(__file__).resolve().parent.parent
settings=json.loads((root/'installation.json').read_text())
os.environ['OPTIMUS_CONTROL_ROOT']=str(root)
sys.path.insert(0,str(root/'policy'))
from adapters import load
load(settings['backend']).start_session(root,settings)
