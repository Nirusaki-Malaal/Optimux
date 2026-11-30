#!/usr/bin/env python3
"""Reconstruct the legacy integration workspace from the component source inventory."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();output=args.output.resolve()
    if output.exists():raise SystemExit('Choose a new workspace directory')
    manifest=json.loads((ROOT/'docs/source-import.json').read_text())
    for item in manifest['files']:
        source=ROOT/item['destination']
        if hashlib.sha256(source.read_bytes()).hexdigest()!=item['sha256']:
            raise SystemExit('Imported source changed: '+item['destination'])
    output.mkdir(parents=True)
    for item in manifest['files']:
        source=ROOT/item['destination'];target=output/item['source']
        target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    assets=output/'release/ci/assets';assets.mkdir(parents=True,exist_ok=True)
    for source in (ROOT/'assets').iterdir():
        if source.is_file():shutil.copy2(source,assets/source.name)
    print(json.dumps(dict(workspace=str(output),files=len(manifest['files']),
        upstream_trees_included=False,built=False,
        note='Fetch pinned upstream sources separately. Integration tools retain experimental local paths.')))

if __name__=='__main__':main()
