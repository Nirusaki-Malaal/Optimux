"""Workload qualification and leases, independent of compositor IPC."""
import fnmatch
from constants import EXCLUDED


def window_is_visible(window):
    if 'visible' in window:
        return window['visible'] is True
    return window.get('layout', {}).get('tile_pos_in_workspace_view') is not None


class WorkloadTracker:
    def __init__(self, process_info, render_evidence, workloads):
        self.process_info = process_info
        self.render_evidence = render_evidence
        self.workloads = workloads
        self.leases = {}
        self.counters = {}
        self.general_verified = set()
        self.general_qualified = set()

    def observe_workloads(self, windows, rules):
        general = self.workloads.observe(windows)
        self.general_verified = general['verified_pids']
        self.general_qualified = general['qualified_pids']
        leases, unknown = self.observe_leases(windows, rules)
        return dict(
            demands=sorted({lease['app_id'] for lease in leases if lease['verified']} | set(general['demands'])),
            unknown_workload=unknown or general['unknown'],
            media_details=general['details'], gpu_telemetry=general['telemetry'],
            applications=[dict(app_id=lease['app_id'], pid=lease['pid'], renderer_verified=lease['verified']) for lease in leases],
            available_apps=sorted({window.get('app_id') for window in windows if window.get('app_id') and window['app_id'] not in EXCLUDED}),
        )

    def observe_leases(self,windows,rules):
        # Leases outlive window focus/minimization, but never outlive the same PID/start time.
        unknown=False
        for key,lease in list(self.leases.items()):
            try:
                info=self.process_info(lease['pid'])
                if info['start']!=lease['start'] or info['exe']!=lease['exe']:
                    del self.leases[key];self.counters.pop(key,None)
            except FileNotFoundError: del self.leases[key]
            except OSError: unknown=True
        for window in windows:
            app=window.get('app_id') or ''
            rule=next((r for r in rules if r.get('enabled',True) and fnmatch.fnmatchcase(app,r['app_id'])),None)
            if not rule or app in EXCLUDED:continue
            if not window.get('pid'):
                unknown=True;continue
            pid=window['pid']
            try:
                info=self.process_info(pid);key=(pid,info['start'])
                if rule.get('executable') and info['exe']!=rule['executable']: continue
                visible=window_is_visible(window)
                counters=self.render_evidence(pid);old=self.counters.get(key,{})
                proven=any(k in old and value>old[k] for k,value in counters.items())
                self.counters[key]={k:max(value,old.get(k,value)) for k,value in counters.items()}
                previous=self.leases.get(key,{})
                self.leases[key]=dict(info,app_id=app,verified=previous.get('verified',False) or ((proven or pid in self.general_verified) and visible))
            except OSError: unknown=True
        self.counters={key:value for key,value in self.counters.items() if key in self.leases}
        enabled=lambda lease:any(r.get('enabled',True) and fnmatch.fnmatchcase(lease['app_id'],r['app_id']) and (not r.get('executable') or r['executable']==lease['exe']) for r in rules)
        leases=[lease for lease in self.leases.values() if enabled(lease)]
        unknown=unknown or any(not lease['verified'] and lease['pid'] not in self.general_qualified for lease in leases)
        return leases,unknown

