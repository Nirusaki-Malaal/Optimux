"""Read Intel DRM video-engine deltas. Engine activity does not reveal resolution.

Used as a conservative general hardware-media trigger when apps expose no
dimensions. Never interprets an open DRM file as active decoding.
"""
from pathlib import Path


def counters(pid,proc_root=Path('/proc'),pci_root=Path('/sys/bus/pci/devices')):
    result={}
    for file in (proc_root/str(pid)/'fdinfo').iterdir():
        try:
            fields=dict(line.split(':',1) for line in file.read_text().splitlines() if ':' in line)
            pdev=fields.get('drm-pdev','').strip();client=fields.get('drm-client-id','').strip()
            if not pdev or not client or (pci_root/pdev/'vendor').read_text().strip()!='0x8086':continue
            for key,value in fields.items():
                if key!='drm-engine-video' and not (key.startswith('drm-engine-video') and key.removeprefix('drm-engine-video').isdecimal()):continue
                words=value.strip().split()
                if len(words)!=2 or words[1]!='ns' or not words[0].isdecimal():continue
                identity=(pdev,client,key)
                result[identity]=max(result.get(identity,0),int(words[0]))
        except (OSError,ValueError):continue
    return result


class IntelMedia:
    def __init__(self):self.previous={}

    def observe(self,anchors,info,anchor_for):
        current={};active=set();unknown=False
        if not anchors:
            self.previous={}
            return active,unknown
        for proc in Path('/proc').iterdir():
            if not proc.name.isdecimal():continue
            pid=int(proc.name)
            node=info(pid)
            if node is None:continue
            anchor=anchor_for(pid)
            if anchor is None:continue
            try:values=counters(pid)
            except FileNotFoundError:continue
            except OSError:
                unknown=True;continue
            key=(pid,node['start']);old=self.previous.get(key,{})
            if any(k in old and value>old[k] for k,value in values.items()):
                active.add(anchor['pid'])
                anchor['members'][pid]=node['start']
            current[key]={k:max(value,old.get(k,value)) for k,value in values.items()}
        self.previous=current
        return active,unknown
