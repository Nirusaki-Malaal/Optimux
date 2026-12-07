"""Share current-session selection between the installer and installed launchers."""
import os


def detect_backend(env=None):
    env = os.environ if env is None else env
    aliases = {'niri':'niri','niri-optimux':'niri','kde':'kwin','plasma':'kwin',
               'plasmawayland':'kwin','plasma-optimux':'kwin'}
    for key in ('XDG_SESSION_DESKTOP','DESKTOP_SESSION'):
        value = env.get(key,'').lower().removesuffix('.desktop')
        if value in aliases:
            return aliases[value]
    desktops = env.get('XDG_CURRENT_DESKTOP','').lower().split(':')
    matches = {aliases[value] for value in desktops if value in aliases}
    if len(matches) == 1:
        return matches.pop()
    # A mixed desktop string can be inherited across nested/previous sessions.
    if not matches and env.get('XDG_SESSION_TYPE')=='wayland' and env.get('NIRI_SOCKET'):
        return 'niri'
    return None


def session_backend(configured):
    explicit = os.environ.get('OPTIMUS_BACKEND')
    if explicit:
        return explicit
    return detect_backend() or configured
