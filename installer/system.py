"""Minimal privileged package phase; graphics modules remain loaded throughout."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys


def install_packages(packages):
    if os.geteuid()!=0:raise PermissionError('Package installation needs root')
    if not packages or any(not re.fullmatch(r'[a-z0-9][a-z0-9+_.-]*',p) for p in packages):
        raise ValueError('Invalid package selection')
    subprocess.run(['pacman','-S','--needed','--noconfirm',*packages],check=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packages',nargs='+',required=True)
    args=parser.parse_args()
    install_packages(args.packages)
