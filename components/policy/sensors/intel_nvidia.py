import json
from pathlib import Path
import subprocess
import sys
from intel_media import IntelMedia
from workloads import Workloads
API_VERSION=1


def discrete_gpu(now):
    script=Path(__file__).resolve().parents[1]/'nvml_probe.py'
    p=subprocess.run([sys.executable,str(script)],capture_output=True,text=True,timeout=3,check=True)
    return json.loads(p.stdout)


def create(process_info):
    return Workloads(process_info,gpu_probe=discrete_gpu,media_probe=IntelMedia())
