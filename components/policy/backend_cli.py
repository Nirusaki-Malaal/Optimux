#!/usr/bin/env python3
"""Versioned compositor-independent frontend entry point for the GUI."""
import argparse
import json
from pathlib import Path
import sys
from adapters import load


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=('status','switch','capabilities'))
    parser.add_argument('target',nargs='?')
    args=parser.parse_args();adapter=load()
    if args.command=='capabilities':
        print(json.dumps(dict(api_version=adapter.API_VERSION,backend=adapter.BACKEND_ID,automatic_switching=getattr(adapter,'AUTO_SUPPORTED',True),manual_switching=getattr(adapter,'MANUAL_SUPPORTED',True))))
    elif args.command=='status':print(json.dumps(adapter.display_status()))
    else:
        import service
        if args.target not in adapter.display_status()['available_targets']:raise ValueError('GPU switch is unavailable')
        status=service.client(dict(command='mode',mode='manual'))
        if status.get('busy'):raise RuntimeError('Wait for the automatic handoff to settle')
        folder=service.state_dir();folder.mkdir(parents=True,exist_ok=True)
        log=folder/'manual-switch.log'
        result=adapter.manual_switch(args.target,log)
        try:print(log.read_text()[-32768:])
        except BrokenPipeError:pass
        return result


if __name__=='__main__':
    try:raise SystemExit(main() or 0)
    except Exception as error:print(str(error),file=sys.stderr);raise SystemExit(1)
