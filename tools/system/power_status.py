#!/usr/bin/env python3
"""Run the shared passive NVIDIA power diagnostic from a source checkout."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[2]
policy = root/'components/policy'
sys.path.insert(0, str(policy if policy.is_dir() else root/'policy'))
from power_status import status

if __name__ == '__main__':
    print(json.dumps(status(), indent=2))
