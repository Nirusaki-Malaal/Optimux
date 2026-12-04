"""Choose the current desktop without importing compositor-specific runtime paths."""
import os

def session_backend(configured):
    explicit=os.environ.get('OPTIMUS_BACKEND')
    if explicit:return explicit
    desktops=os.environ.get('XDG_CURRENT_DESKTOP','').lower().split(':')
    if 'kde' in desktops:return 'kwin'
    if 'niri' in desktops:return 'niri'
    return configured
