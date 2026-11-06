#!/usr/bin/env python3
"""Summarize kernel handoff logs; timings do not measure optical blackout."""
import argparse
import json
import re
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--boot', default='-1')
args = parser.parse_args()
result = subprocess.run(['journalctl', '--boot='+args.boot, '-k', '--no-pager', '-o', 'json'],
                        capture_output=True, text=True, check=True)
pattern = re.compile(r'dmux-phn16 tx=(\d+) op=(\d+) stage=(\d+) target=(\d+) result=(-?\d+).*?(?:elapsed_us=(\d+))?$')
transactions = {}
for line in result.stdout.splitlines():
    row = json.loads(line)
    match = pattern.search(row.get('MESSAGE', ''))
    if not match:
        continue
    tx, op, stage, target, error = map(int, match.groups()[:5])
    entry = dict(operation=op, stage=stage, target=target, result=error,
                 journal_monotonic_us=int(row['__MONOTONIC_TIMESTAMP']))
    if match[6] is not None:
        entry['stage_elapsed_us'] = int(match[6])
    records = transactions.setdefault(str(tx), [])
    if records:
        entry['since_previous_stage_record_us'] = entry['journal_monotonic_us'] - records[-1]['journal_monotonic_us']
    records.append(entry)
print(json.dumps(dict(boot=args.boot, transactions=transactions,
                     optical_blackout_measured=False,
                     limits='Journal record gaps include scheduling and observer waits; they are not exact stage duration or panel blackout.'), indent=2))
