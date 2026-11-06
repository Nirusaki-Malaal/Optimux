def migrate_shell_renderer(report):
    """Move the current session shell after a settled GPU handoff, if needed."""
    import signal
    desired = request('rendering-info')['default_render_device']
    display = os.environ.get('WAYLAND_DISPLAY')
    if not display:
        report['shell_migration'] = {'result': 'skipped_missing_session_display'}
        return
    shells = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if proc.stat().st_uid != os.getuid() or (proc / 'exe').resolve() != Path('/usr/bin/noctalia').resolve():
                continue
            env = dict(item.split(b'=', 1) for item in (proc / 'environ').read_bytes().split(b'\0') if b'=' in item)
            if env.get(b'WAYLAND_DISPLAY') != os.fsencode(display):
                continue
            nodes = {os.readlink(fd) for fd in (proc / 'fd').iterdir() if fd.exists()}
            render_nodes = {node for node in nodes if node.startswith('/dev/dri/renderD')}
            shells.append((int(proc.name), render_nodes))
        except (OSError, ValueError):
            continue
    if not shells:
        report['shell_migration'] = {'result': 'no_running_session_shell'}
        return
    if len(shells) != 1:
        report['shell_migration'] = {'result': 'skipped_ambiguous_shells'}
        return
    pid, nodes = shells[0]
    if desired in nodes:
        report['shell_migration'] = {'result': 'already_native', 'pid': pid, 'render_nodes': sorted(nodes)}
        return
    if not nodes:
        report['shell_migration'] = {'result': 'skipped_unknown_renderer', 'pid': pid}
        return
    # pidfd binds the signal to this process even if its numeric PID is reused.
    handle = os.pidfd_open(pid)
    try:
        signal.pidfd_send_signal(handle, signal.SIGTERM)
        readable, _, _ = select.select([handle], [], [], 5)
        if not readable:
            report['shell_migration'] = {'result': 'shell_exit_timeout', 'pid': pid}
            return
    finally:
        os.close(handle)
    # Spawn through niri, which owns the adopted GPU environment and matching libraries.
    request('action', 'spawn', '--', 'noctalia')
    report['shell_migration'] = {'result': 'restart_requested', 'previous_pid': pid,
                               'previous_render_nodes': sorted(nodes), 'requested_render_node': desired}

