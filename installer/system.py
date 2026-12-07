"""Minimal privileged package phase; graphics modules remain loaded throughout."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import host


def install_packages(packages,build_dependencies=()):
    if os.geteuid()!=0:raise PermissionError('Package installation needs root')
    if any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9+_.:=@-]*',p) for p in packages):
        raise ValueError('Invalid package selection')
    if packages:subprocess.run(host.install_command(packages),check=True)
    for component in build_dependencies:
        command=host.build_dependency_command(component)
        try:subprocess.run(command,check=True)
        except subprocess.CalledProcessError as error:
            raise RuntimeError('Build dependency resolution failed. Enable the package manager builddep plugin/source repositories and retry: '+' '.join(command)) from error


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packages',nargs='*',default=[])
    parser.add_argument('--build-dependencies',nargs='*',choices=('kwin',),default=[])
    args=parser.parse_args()
    install_packages(args.packages,args.build_dependencies)
