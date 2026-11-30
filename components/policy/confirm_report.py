#!/usr/bin/env python3
"""Attach an actual operator's post-resume confirmation to a real manual test.

Call only after the operator has explicitly confirmed the image and live input.
This does not claim the frozen pre-resume image was visually verified.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import time
from adapters import load
executor=load().executor


def confirm(source,reply,image_visible,input_working):
    if not image_visible or not input_working or not reply.strip():
        raise ValueError('An actual operator image and input confirmation is required')
    if source.stat().st_uid!=os.getuid():raise ValueError('Report is not owned by this desktop user')
    raw=source.read_bytes();report=json.loads(raw)
    if report.get('result')!='software_route_settled_visibility_unverified' or report.get('error'):
        raise ValueError('Need a successful, real software-settled manual test report')
    current=executor.identity();target=report['target']
    if report.get('kernel')!=current['kernel'] or any(report.get(k)!=current['pid'] for k in ('compositor_pid_before','compositor_pid_after')) or any(report.get(k)!=current['boot_id'] for k in ('boot_id_before','boot_id_after')):
        raise ValueError('Manual report does not belong to the current compositor/boot/kernel')
    handoff=executor.query('panel-switch-status');ticket=report['presentation_ticket']
    if handoff.get('transaction')!=ticket.get('transaction') or handoff.get('route')!=target or handoff.get('phase')!='idle' or handoff.get('error'):
        raise ValueError('The tested transaction is no longer the current settled route')
    panels=[o for o in report['outputs_before'].values() if o.get('logical') is not None and o['name'].startswith('eDP-')]
    if len(panels)!=1:raise ValueError('Missing original panel settings')
    panel=panels[0];mode=panel['modes'][panel['current_mode']]
    settings=[mode['width'],mode['height'],mode['refresh_rate'],panel['logical']['scale']]
    if not executor.desktop_ready(target,settings):raise ValueError('Native route/shell/mode/scale is not ready')
    report.update(result='physical_manual_route_confirmed',physical_handoff_claimed=True,
                  operator_confirmed_visible_frame=True,operator_confirmed_live_input=True,
                  confirmation_mode='operator_after_rendering_resumed',
                  operator_confirmation=dict(reply=reply,recorded_at=time.time(),
                     confirmation_source='actual operator reply in this chat',
                     source_age_at_recording_seconds=time.time()-source.stat().st_mtime,
                     frozen_image_verified=False,source_report=str(source),source_sha256=hashlib.sha256(raw).hexdigest()),
                  commissioned_identity=current,confirmation_status=handoff)
    output=source.with_name(source.stem+'-operator.json')
    with output.open('x') as stream:json.dump(report,stream,indent=2);stream.write('\n')
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report',type=Path)
    parser.add_argument('--operator-reply',required=True)
    parser.add_argument('--image-visible',action='store_true')
    parser.add_argument('--input-working',action='store_true')
    args=parser.parse_args()
    print(confirm(args.report,args.operator_reply,args.image_visible,args.input_working))
