"""Explicit compositor adapter registry. Only implementations are selectable."""
import os
from plugins import module_for

AVAILABLE={'niri':'adapters.niri','kwin':'adapters.kwin'}

def load(name=None):
    name=name or os.environ.get('OPTIMUS_BACKEND','niri')
    module=module_for('adapters',name,AVAILABLE)
    if module.API_VERSION!=1 or module.BACKEND_ID!=name:raise RuntimeError('Incompatible compositor adapter API')
    required=('Observer','Events','compositor_context','endpoint_name','available','display_status','manual_switch','discover','spawn','start_session')
    if any(not callable(getattr(module,key,None)) for key in required):raise RuntimeError('Incomplete compositor adapter')
    if any(not callable(getattr(module.executor,key,None)) for key in ('identity','validate_reports','desktop_ready','execute')):raise RuntimeError('Incomplete adapter executor')
    return module


from session_backend import session_backend
