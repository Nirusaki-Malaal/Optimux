#!/usr/bin/env python3
"""Record a real operator reply covering a completed NVIDIA/Intel round trip.

The first route is verified from its retained runtime record; the second route
must still be the current settled transaction with native shell readiness.
Never call this without an actual image/input confirmation for both directions.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from adapters import load
executor=load().executor
from confirm_report import confirm


def record(paths,reply,image_visible,input_working):
    if not image_visible or not input_working or not reply.strip():raise ValueError('Actual confirmation of both images and input is required')
    current=executor.identity();reports=[];raws=[]
    for path,target in zip(paths,('nvidia','intel'),strict=True):
        if path.stat().st_uid!=os.getuid():raise ValueError('Foreign report owner')
        raw=path.read_bytes();r=json.loads(raw)
        if r.get('result')!='software_route_settled_visibility_unverified' or r.get('error') or r.get('target')!=target:raise ValueError('Need successful NVIDIA then Intel reports')
        if r.get('kernel')!=current['kernel'] or any(r.get(k)!=current['pid'] for k in ('compositor_pid_before','compositor_pid_after')) or any(r.get(k)!=current['boot_id'] for k in ('boot_id_before','boot_id_after')):raise ValueError('Round trip is from another boot/compositor/kernel')
        status=r.get('last_status',{})
        if status.get('phase')!='idle' or status.get('route')!=target or status.get('error') or status.get('transaction')!=r['presentation_ticket']['transaction']:raise ValueError('No retained settled transaction')
        rendering=r['rendering_after'];outputs=[o for o in rendering['outputs'] if o['output'].startswith('eDP-')]
        if len(outputs)!=1 or outputs[0]['cross_gpu_composition'] is not False or outputs[0]['composition_render_device']!=rendering['default_render_device']:raise ValueError('Retained native composition proof missing')
        vendor=(Path('/sys/class/drm')/Path(outputs[0]['scanout_device']).name/'device/vendor').read_text().strip()
        if vendor!=('0x10de' if target=='nvidia' else '0x8086'):raise ValueError('Retained scanout device differs')
        before={w['id'] for w in r['windows_before']};after={w['id'] for w in r['windows_after']}
        if not before<=after:raise ValueError('Window continuity was not preserved')
        reports.append(r);raws.append(raw)
    if reports[1]['last_status']['transaction']!=reports[0]['last_status']['transaction']+1:raise ValueError('Reports do not describe a consecutive round trip')
    # Reuse the stricter current-transaction and live readiness verification.
    latest=confirm(paths[1],reply,image_visible,input_working)
    first=reports[0]
    first.update(result='physical_manual_route_confirmed',physical_handoff_claimed=True,
                 operator_confirmed_visible_frame=True,operator_confirmed_live_input=True,
                 confirmation_mode='operator_confirmed_completed_roundtrip',commissioned_identity=current,
                 operator_confirmation=dict(reply=reply,recorded_at=time.time(),
                   confirmation_source='actual operator reply confirming both routes in this chat',
                   frozen_image_verified=False,source_report=str(paths[0]),
                   source_sha256=hashlib.sha256(raws[0]).hexdigest(),roundtrip_return_report=str(latest)))
    output=paths[0].with_name(paths[0].stem+'-operator.json')
    with output.open('x') as stream:json.dump(first,stream,indent=2);stream.write('\n')
    return [str(output),str(latest)]


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports',nargs=2,type=Path)
    parser.add_argument('--operator-reply',required=True)
    parser.add_argument('--image-visible',action='store_true')
    parser.add_argument('--input-working',action='store_true')
    args=parser.parse_args()
    print(json.dumps(record(args.reports,args.operator_reply,args.image_visible,args.input_working)))
