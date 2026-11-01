#!/usr/bin/env python3
"""Run a read-only IPC stream; reap it if its observer parent is killed."""
import ctypes
import os
import signal
import sys

parent=int(sys.argv[1])
libc=ctypes.CDLL(None,use_errno=True)
# This executes in a fresh, single-threaded interpreter, never preexec_fn.
if libc.prctl(1,signal.SIGTERM,0,0,0)!=0:
    raise OSError(ctypes.get_errno(),'Could not attach event-stream lifetime')
if os.getppid()!=parent:
    raise SystemExit(0)
os.execv(sys.argv[2],sys.argv[2:])
