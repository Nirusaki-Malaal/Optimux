#!/usr/bin/python3
"""Dispatch normal niri launches to the versioned compositor on the test kernel."""
import os
from pathlib import Path
import runpy
import sys

RUNTIME = Path('/opt/optimus-manual')
ORIGINAL = RUNTIME / 'backup/niri.packaged'

def main():
    if os.uname().release != '7.3.4-optimus-manual':
        os.execv(ORIGINAL, [str(ORIGINAL), *sys.argv[1:]])
    launcher = runpy.run_path(str(RUNTIME / 'session'))
    launcher['verify']()
    library = str(RUNTIME / 'package-root/usr/lib')
    os.environ['LD_LIBRARY_PATH'] = library + (':' + os.environ['LD_LIBRARY_PATH'] if os.environ.get('LD_LIBRARY_PATH') else '')
    os.environ['GBM_BACKENDS_PATH'] = str(RUNTIME / 'gbm')
    os.environ['__EGL_VENDOR_LIBRARY_FILENAMES'] = str(RUNTIME / 'package-root/usr/share/glvnd/egl_vendor.d/10_nvidia.json') + ':/usr/share/glvnd/egl_vendor.d/50_mesa.json'
    os.environ['OPTIMUS_NVIDIA_INTEL_DMABUF_CPU_COPY'] = '1'
    os.environ['OPTIMUS_FRAME_TIMINGS'] = '1'
    os.environ['RUST_LOG'] = os.environ.get('RUST_LOG', 'info') + ',niri::backend::tty::frame_metrics=info'
    os.environ['OPTIMUS_MANUAL_RUNTIME'] = str(RUNTIME)
    binary = RUNTIME / 'bin/niri'
    os.execv(binary, [str(binary), *sys.argv[1:]])

if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, KeyError) as error:
        print('niri test launcher: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
