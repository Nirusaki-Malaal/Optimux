"""Compatibility import for existing validation tools."""
import sys
from adapters import niri_executor
sys.modules[__name__]=niri_executor
