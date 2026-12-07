"""Use the same host capabilities as installed module helpers."""
from pathlib import Path
import runpy

api=runpy.run_path(str(Path(__file__).resolve().parents[1]/'components/packaging/host_support.py'))
manager=api['manager']
boot_tool=api['boot_tool']
nvidia_version=api['nvidia_version']
source_root=api['source_root']
install_command=api['install_command']
build_dependency_command=api['build_dependency_command']
