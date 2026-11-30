#!/usr/bin/env python3
"""Prepare a module-only coordinator candidate without altering custom-kernel sources."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
CORE = HERE.parent / 'core'


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError('Source changed; port needs review: ' + old[:90])
    return text.replace(old, new)


def prepare(output):
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for source in CORE.iterdir():
        if source.suffix not in ('.c', '.h') or '_kunit' in source.name:
            continue
        hashes[source.name] = hashlib.sha256(source.read_bytes()).hexdigest()
        text = source.read_text()
        text = text.replace('IS_ENABLED(CONFIG_DRM_DMUX_AUTH_EPOCH)', '1')
        text = text.replace('#ifdef CONFIG_DRM_DMUX_AUTH_EPOCH', '#if 1')
        text = text.replace('#include <drm/drm_display_handoff.h>', '#include "stock-compat.h"')
        text = text.replace('#include "../registry/drm_display_handoff.h"', '#include "stock-compat.h"')
        if source.name == 'dmux_drm.c':
            text = replace(text, 'struct file *file[2];',
                           'struct file *file[2];\n\tstruct optimus_handoff_endpoint *registered[2];')
            text = replace(text, '\t\tfput(o->file[i]);',
                           '\t\toptimus_handoff_endpoint_put(o->registered[i]);\n\t\tfput(o->file[i]);')
            text = replace(text, '''#if 1
		else if (o->dev[i]->master_epoch == U64_MAX)
			ret = -EOVERFLOW;
		else if (o->master[i] && o->epoch[i] != o->dev[i]->master_epoch)
			ret = -EACCES;
#endif''', '''		if (!ret) {
			u64 epoch;
			ret = optimus_handoff_endpoint_epoch(o->registered[i], &epoch);
			if (!ret && o->master[i] && epoch != o->epoch[i])
				ret = -EACCES;
		}''')
            text = replace(text, '\tret = dmux_drm_begin(o, &guard);\n\tif (ret)\n\t\tgoto fail;', '''	for (i = 0; i < 2; i++) {
		o->registered[i] = optimus_handoff_endpoint_lookup(o->dev[i]);
		if (IS_ERR(o->registered[i])) {
			ret = PTR_ERR(o->registered[i]);
			o->registered[i] = NULL;
			goto fail;
		}
	}
	ret = dmux_drm_begin(o, &guard);
	if (ret)
		goto fail;''')
            text = replace(text, '''#if 1
		o->epoch[i] = o->dev[i]->master_epoch;
#endif''', '''		ret = optimus_handoff_endpoint_epoch(o->registered[i], &o->epoch[i]);
		if (ret) {
			dmux_drm_end(&guard);
			goto fail;
		}''')
            text = replace(text, '''static int dmux_check_source_psr(const struct drm_crtc_commit *commit,
				const struct drm_connector *nv_panel)''', '''static int dmux_check_source_psr(struct dmux_drm_pins *pins,
	const struct drm_crtc_commit *commit, const struct drm_connector *nv_panel)''')
            text = replace(text, '\tstatus = commit->handoff_psr_exit;', '''	{
		int i = pins->endpoint[0].dev == commit->crtc->dev ? 0 : 1;
		if (pins->endpoint[i].dev != commit->crtc->dev)
			return -EINVAL;
		status = optimus_handoff_endpoint_psr(pins->registered[i], pins->pin[i], commit);
	}''')
            text = text.replace('dmux_check_source_psr(commit, nv_panel)', 'dmux_check_source_psr(pins, commit, nv_panel)')
            text = text.replace('dmux_check_source_psr(d->disabled, d->route->nv_panel)', 'dmux_check_source_psr(pins, d->disabled, d->route->nv_panel)')
            text = text.replace('drm_dp_aux_handoff_hold(route->intel_panel, route)',
                                'dmux_stock_aux(pins, route, OPTIMUS_AUX_HOLD)')
            text = text.replace('drm_dp_aux_handoff_try_release(route->intel_panel, route)',
                                'dmux_stock_aux(pins, route, OPTIMUS_AUX_TRY_RELEASE)')
            at='enum dmux_mux_command { DMUX_FW_SWITCH, DMUX_FW_PRE, DMUX_FW_POST };'
            text = replace(text, at, '''int dmux_stock_aux(struct dmux_drm_pins *pins, struct dmux_drm_panel_route *route,
	enum optimus_aux_action action)
{
	int i;
	if (!pins || !route || !route->intel_panel)
		return -EINVAL;
	for (i = 0; i < 2; i++)
		if (pins->endpoint[i].dev == route->intel_panel->dev)
			return optimus_handoff_endpoint_aux(pins->registered[i], pins->pin[i],
				route->intel_panel, route, action);
	return -EINVAL;
}
''' + at)
        if source.name == 'dmux_phn16_provider.c':
            text = text.replace('drm_dp_aux_handoff_release(p->route.intel_panel, &p->route)',
                                'dmux_stock_aux(t->pins, &p->route, OPTIMUS_AUX_RELEASE)')
        if source.name == 'dmux_drm.h':
            text = text.replace('#define DMUX_DRM_H', '''#define DMUX_DRM_H
#include "stock-compat.h"''')
            text = text.replace('struct dmux_drm_owner;', '''struct dmux_drm_panel_route;
struct dmux_drm_pins;
int dmux_stock_aux(struct dmux_drm_pins *, struct dmux_drm_panel_route *, enum optimus_aux_action);
struct dmux_drm_owner;''')
        (output / source.name).write_text(text)
    registry = HERE / 'registry.h'
    names = sorted(set(__import__('re').findall(r'\boptimus_handoff_[A-Za-z0-9_]+', registry.read_text())))
    aliases = '\n'.join('#define '+name.replace('optimus_', 'drm_', 1)+' '+name for name in names)
    (output / 'stock-compat.h').write_text('''/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef DMUX_STOCK_COMPAT_H
#define DMUX_STOCK_COMPAT_H
#include "registry.h"
#ifndef OPTIMUS_HAS_ATOMIC_COMMIT
#define drm_atomic_commit drm_atomic_state
#endif
''' + aliases + '\n#endif\n')
    shutil.copy2(registry, output / 'registry.h')
    make = (CORE / 'Makefile').read_text()
    make += '''\nccflags-y += -include $(src)/stock-compat.h
ifneq ($(shell grep -c '^struct drm_atomic_commit {' $(srctree)/include/drm/drm_atomic.h),0)
ccflags-y += -DOPTIMUS_HAS_ATOMIC_COMMIT
endif
'''
    (output / 'Makefile').write_text(make)
    (output / 'source-manifest.json').write_text(json.dumps(hashes, indent=2) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    prepare(parser.parse_args().output.resolve())
