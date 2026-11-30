import json
import os
from pathlib import Path
import runpy


def start(root,settings):
    runtime=root/'runtime' if settings['runtime']=='@release/runtime' else Path(settings['runtime'])
    manifest=runpy.run_path(str(runtime/'session'))['verify']()
    library=runtime/'package-root/usr/lib'
    env=dict(os.environ,OPTIMUS_CONTROL_ROOT=str(root),OPTIMUS_MANUAL_RUNTIME=str(runtime),
             OPTIMUS_BACKEND=settings['backend'],OPTIMUS_SHELL_PARTICIPANT=settings['shell'],
             OPTIMUS_SHELL_TOOLS=str(root/'plugins/noctalia'),XDG_CURRENT_DESKTOP='niri',XDG_SESSION_TYPE='wayland',
             OPTIMUS_NVIDIA_INTEL_DMABUF_CPU_COPY='1')
    if not manifest.get('use_system_graphics_libraries',False):
        env.update(LD_LIBRARY_PATH=str(library),GBM_BACKENDS_PATH=str(runtime/'gbm'),
            __EGL_VENDOR_LIBRARY_FILENAMES=str(runtime/'package-root/usr/share/glvnd/egl_vendor.d/10_nvidia.json')+':/usr/share/glvnd/egl_vendor.d/50_mesa.json')
    else:
        for key in ('LD_LIBRARY_PATH','GBM_BACKENDS_PATH','__EGL_VENDOR_LIBRARY_FILENAMES'):
            env.pop(key,None)
    from platform_profiles import session_profile
    profile=session_profile(root,settings)
    env.pop('OPTIMUX_PLATFORM_PROFILE',None)
    if profile:env['OPTIMUX_PLATFORM_PROFILE']=str(profile)
    env['OPTIMUS_TELEMETRY_PROFILE']=settings.get('telemetry','intel-nvidia')
    directory=Path(env['XDG_RUNTIME_DIR'])/'optimus-control';directory.mkdir(mode=0o700,exist_ok=True)
    config=Path(env.get('XDG_CONFIG_HOME',Path.home()/'.config'))/'niri/config.kdl'
    base=config if config.is_file() else root/'share/niri-default.kdl'
    session_config=directory/'session.kdl'
    session_config.write_text('include '+json.dumps(str(base))+'\nspawn-at-startup '+json.dumps(str(root/'bin/optimus-control'))+' "--policy" "daemon"\n')
    binary=runtime/'bin/niri'
    os.execve(binary,[str(binary),'--session','--config',str(session_config)],env)
