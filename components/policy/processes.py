"""Process identity and DRM activity evidence shared by compositor adapters."""
import os
from pathlib import Path

def process_info(pid):
    proc=Path('/proc')/str(pid)
    if proc.stat().st_uid!=os.getuid(): raise PermissionError('Foreign process')
    stat=(proc/'stat').read_text().rsplit(')',1)[1].split()
    if len(stat)<20:raise OSError('Incomplete process identity')
    if stat[0] in ('Z','X'):raise FileNotFoundError('Process has exited')
    return dict(pid=pid,start=stat[19],ppid=int(stat[1]),exe=str((proc/'exe').resolve(strict=True)))


def nvidia_render_evidence(pid,proc_root=Path("/proc"),pci_root=Path("/sys/bus/pci/devices")):
    """A render node handle alone is NOT verified GPU rendering evidence."""
    counters={}
    for file in (proc_root/str(pid)/'fdinfo').iterdir():
        try:
            fields=dict(line.split(':',1) for line in file.read_text().splitlines() if ':' in line)
            pdev=fields.get('drm-pdev','').strip()
            vendor=pci_root/pdev/'vendor'
            if not pdev or vendor.read_text().strip()!='0x10de': continue
            client=fields.get('drm-client-id')
            if not client: continue
            for key,value in fields.items():
                if key in ('drm-engine-gr','drm-engine-gfx','drm-engine-render','drm-engine-3d'):
                    values=value.strip().split()
                    if not values or len(values)>2 or (len(values)==2 and values[1]!='ns'):continue
                    counter=int(values[0])
                    if counter<0:continue
                    identity=(pdev,client.strip(),key)
                    counters[identity]=max(counter,counters.get(identity,0))
        except (OSError,ValueError): continue
    return counters

