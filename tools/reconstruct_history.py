#!/usr/bin/env python3
"""Build a disclosed archive branch; never rewrite genuine main history."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
BRANCH='history/reconstructed-source-catalog'
NOTICE='''# Reconstructed source archive

This branch is an archival reconstruction, NOT the original development history.
It preserves existing source files and 79 genuine incremental patch artifacts.
The source-import groupings were created retrospectively on 30 November 2026.

Author timestamps distributed over 1-30 November are ILLUSTRATIVE archive display
timestamps. They are not evidence that coding happened on those dates, and are
not estimates of original author dates. Committer timestamps retain the real
archive creation time. Every commit is labelled reconstructed. Main retains its
actual Git history and is not rewritten or force-pushed.

Intermediate archive commits are partial source imports, not independently
buildable feature releases. The final source tree matches the main snapshot;
only this disclosure file is additional. Actual build, boot and hardware
validation must be established separately from the history presentation.
'''


def git(*args,env=None,data=None):
    return subprocess.check_output(['git',*args],cwd=ROOT,env=env,input=data)


def group(path):
    if path.startswith('components/policy/'):
        name=path.rsplit('/',1)[-1]
        if name.startswith('test_'):return 3
        if '/adapters/' in path:return 1
        if '/sensors/' in path or name in ('workloads.py','intel_media.py','nvml_probe.py','x11.py','x11_probe.c'):return 2
        return 0
    if path.startswith('components/control-ui/'):return 4 if '/src/' in path else 5
    if path.startswith('components/kernel/handoff/'):
        if '/stock-kernel/' in path:return 9
        if '/core/' in path and '_kunit' not in path:return 6
        if '/i915/' in path or '/registry/' in path:return 7
        return 8
    if path.startswith('components/drivers/nvidia/'):return 10
    if path.startswith('components/drivers/i915/'):return 11
    if path.startswith('components/packaging/'):
        return 13 if '/integration/' in path or path.endswith(('updates.py','rebuild-recipes.json')) else 12
    if path.startswith('tools/boot/'):return 15 if '/manual-stack/' in path else 14
    if path.startswith('tools/performance/'):return 16
    if path.startswith(('components/shells/','history/integration/')):return 17
    if path.startswith(('tools/diagnostics/','tests/upstream/')):return 18
    if path.startswith(('.github/','components/compositors/','tests/compositors/','assets/')):return 19
    return 20


def main():
    if subprocess.run(['git','show-ref','--verify','--quiet','refs/heads/'+BRANCH],cwd=ROOT).returncode==0:
        raise SystemExit('Archive branch already exists; refusing to rewrite it')
    head=git('rev-parse','HEAD').decode().strip()
    records=[]
    for raw in git('ls-tree','-rz',head).split(b'\0'):
        if not raw:continue
        header,path=raw.split(b'\t',1);mode,kind,oid=header.decode().split()
        records.append((mode,oid,path.decode()))
    patches=[];groups=[[] for _ in range(21)]
    for record in records:
        path=record[2]
        if path.endswith('.patch') and path.rsplit('/',1)[-1][:4].isdigit() and path.startswith((
            'history/compositors/','components/drivers/nvidia/patches/','components/kernel/handoff/patches/')):
            patches.append(record)
        else:groups[group(path)].append(record)
    assert len(patches)==79,len(patches)
    assert all(groups),[i for i,v in enumerate(groups) if not v]
    labels=['policy engine','compositor policy adapter','hardware telemetry','policy tests',
      'GPUI implementation','GUI resources and dependencies','transaction coordinator',
      'endpoint lifetime interfaces','kernel regressions and integration metadata',
      'stock-kernel module SDK','NVIDIA source overlays','Intel source overlays',
      'component installer','update queue integration','boot diagnostics',
      'manual-session integration','performance probes','shell integration',
      'shutdown and upstream reproduction','pinned CI component','source documentation and tooling']
    stages=[('Import '+labels[i],values) for i,values in enumerate(groups)]
    stages += [('Preserve patch '+record[2].rsplit('/',1)[-1],[record]) for record in sorted(patches,key=lambda r:r[2])]
    assert len(stages)==100
    with tempfile.TemporaryDirectory(prefix='optimux-history-') as tmp:
        env=dict(os.environ,GIT_INDEX_FILE=tmp+'/index')
        git('read-tree','--empty',env=env)
        oid=git('hash-object','-w','--stdin',data=NOTICE.encode()).decode().strip()
        git('update-index','--add','--cacheinfo','100644,'+oid+',RECONSTRUCTED_HISTORY.md',env=env)
        start=dt.datetime(2026,11,1,9,tzinfo=dt.timezone.utc)
        end=dt.datetime(2026,11,30,9,tzinfo=dt.timezone.utc)
        parent=None;commits=[]
        all_stages=[('Disclose archive reconstruction and illustrative timestamps',[])]+stages
        for index,(label,files) in enumerate(all_stages):
            if files:
                data=''.join(mode+' '+oid+'\t'+path+'\n' for mode,oid,path in files).encode()
                git('update-index','--index-info',env=env,data=data)
            tree=git('write-tree',env=env).decode().strip()
            timestamp=start+(end-start)*index/(len(all_stages)-1)
            commit_env=dict(env,GIT_AUTHOR_DATE=timestamp.isoformat())
            message=(f'[Reconstructed archive {index+1:03d}] {label}\n\n'
                'Retrospective import of existing source, not an original author-time commit.\n'
                'Author date is illustrative; committer date is the actual archive creation time.\n'
                'See RECONSTRUCTED_HISTORY.md. Main history is preserved.\n')
            args=['commit-tree',tree]
            if parent:args+=['-p',parent]
            parent=git(*args,env=commit_env,data=message.encode()).decode().strip()
            commits.append(parent)
        difference=git('diff','--name-status',head,parent).decode().strip()
        assert difference=='A\tRECONSTRUCTED_HISTORY.md',difference
        git('update-ref','refs/heads/'+BRANCH,parent,'0'*40)
    print(json.dumps(dict(branch=BRANCH,commits=len(commits),main_snapshot=head,
                          head=parent,main_rewritten=False,author_dates='explicitly illustrative',
                          committer_dates='actual creation times',source_tree_matches_main=True)))


if __name__=='__main__':main()
