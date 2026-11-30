#!/usr/bin/env python3
"""Port only the i915 module sources; leave DRM core and kernel headers intact."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).resolve().parent

def once(text, old, new):
    if text.count(old)!=1:raise ValueError('Source context changed: '+old[:80])
    return text.replace(old,new)


def prepare(root, sdk):
    directory=root/'drivers/gpu/drm/i915'
    receipt=root/'optimux-i915-port.json'
    if receipt.exists():raise ValueError('Port already prepared')
    before={str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob('*') if p.is_file()}
    patches=[]
    for patch in sorted((HERE.parent/'patches').glob('[0-9][0-9][0-9][0-9]-*.patch')):
        if 'drivers/gpu/drm/i915/' not in patch.read_text():continue
        subprocess.run(['git','apply','--check','--include=drivers/gpu/drm/i915/**',str(patch)],cwd=root,check=True)
        subprocess.run(['git','apply','--include=drivers/gpu/drm/i915/**',str(patch)],cwd=root,check=True)
        patches.append(patch.name)
    for p in directory.rglob('*'):
        if p.suffix not in ('.c','.h'):continue
        text=p.read_text()
        updated=text.replace('CONFIG_DRM_DMUX_AUTH_EPOCH','OPTIMUS_DRIVER_HANDOFF')
        updated=updated.replace('#include <drm/drm_display_handoff.h>','#include "optimux-stock-compat.h"')
        if text!=updated:p.write_text(updated)
    p=directory/'i915_handoff.h';text=p.read_text()
    text=text.replace('#include <linux/types.h>','#include <linux/types.h>\n#include "authority.h"')
    text=once(text,'struct i915_handoff_gate {','struct i915_handoff_gate {\n\tstruct optimus_authority authority;')
    text=text.replace('void i915_handoff_init(', 'void i915_handoff_master_set(struct drm_device *, struct drm_file *, bool);\nvoid i915_handoff_master_drop(struct drm_device *, struct drm_file *);\nvoid i915_handoff_init(')
    text=text.replace('struct file;', 'struct file;\nstruct drm_file;')
    p.write_text(text)
    p=directory/'i915_handoff.c';text=p.read_text()
    text=text.replace('#include \"display/intel_display.h\"', '#include \"display/intel_display.h\"\n#include \"display/intel_display_types.h\"')
    text=text.replace('#include "i915_drv.h"','#include "i915_drv.h"\n#include "display/intel_display_types.h"')
    text=once(text,'\tg->endpoint = NULL;','''	g->endpoint = NULL;
	mutex_lock(&i915->drm.master_mutex);
	if (optimus_authority_init(&g->authority, &i915->drm)) {
		g->blocked = true;
		g->retiring = true;
	}
	mutex_unlock(&i915->drm.master_mutex);''') if text.count('\tg->endpoint = NULL;')==1 else text.replace('\tg->endpoint = NULL;', '''	g->endpoint = NULL;
	mutex_lock(&i915->drm.master_mutex);
	if (optimus_authority_init(&g->authority, &i915->drm)) {
		g->blocked = true;
		g->retiring = true;
	}
	mutex_unlock(&i915->drm.master_mutex);''',1)
    text=once(text, '''	if (dev->master_epoch == U64_MAX)
		return -EOVERFLOW;
	if (dev->master_epoch != epoch)
		return -ESTALE;''', '\treturn optimus_authority_validate(&to_i915(dev)->handoff.authority, epoch);')
    at='int i915_handoff_publish(struct drm_i915_private *i915)'
    callbacks='''void i915_handoff_master_set(struct drm_device *dev, struct drm_file *file, bool opened)
{
	optimus_authority_changed(&to_i915(dev)->handoff.authority);
}
void i915_handoff_master_drop(struct drm_device *dev, struct drm_file *file)
{
	optimus_authority_changed(&to_i915(dev)->handoff.authority);
}
static int i915_handoff_epoch(struct drm_device *dev, u64 *epoch)
{
	return optimus_authority_read(&to_i915(dev)->handoff.authority, epoch);
}
static int i915_handoff_psr(void *opaque, const struct drm_crtc_commit *commit)
{
	struct i915_handoff_pin *pin = opaque;
	struct i915_handoff_gate *g = &to_i915(pin->dev)->handoff;
	struct drm_crtc_state *state;
	int ret;
	if (commit->crtc->dev != pin->dev || !pin->borrowed)
		return -EINVAL;
	drm_modeset_lock_assert_held(&commit->crtc->mutex);
	if (!mutex_trylock(&g->lock))
		return -EAGAIN;
	ret = i915_handoff_gate_check(g);
	if (!ret && pin->generation != g->generation)
		ret = -ESTALE;
	state = commit->crtc->state;
	if (!ret && (!state || state->commit != commit || state->enable || state->active))
		ret = -ESTALE;
	if (!ret && !completion_done(&commit->cleanup_done))
		ret = -EAGAIN;
	if (!ret)
		ret = to_intel_crtc_state(state)->handoff_psr_exit;
	mutex_unlock(&g->lock);
	return ret;
}
static int i915_handoff_aux(void *opaque, struct drm_connector *panel,
	const void *owner, enum optimus_aux_action action)
{
	struct i915_handoff_pin *pin = opaque;
	struct i915_handoff_gate *g = &to_i915(pin->dev)->handoff;
	struct intel_dp *dp;
	int ret;
	if (panel->dev != pin->dev || !pin->borrowed || !owner ||
	    panel->connector_type != DRM_MODE_CONNECTOR_eDP)
		return -EINVAL;
	if (!mutex_trylock(&g->lock))
		return -EAGAIN;
	ret = i915_handoff_gate_check(g);
	if (!ret && pin->generation != g->generation)
		ret = -ESTALE;
	if (ret)
		goto unlock_gate;
	dp = intel_attached_dp(to_intel_connector(panel));
	if (!dp || dp->aux.drm_dev != pin->dev || dp->aux.is_remote ||
	    !panel->ddc || panel->ddc != &dp->aux.ddc) {
		ret = -EINVAL;
		goto unlock_gate;
	}
	if (action == OPTIMUS_AUX_RELEASE)
		mutex_lock(&dp->aux.hw_mutex);
	else if (!mutex_trylock(&dp->aux.hw_mutex)) {
		ret = -EAGAIN;
		goto unlock_gate;
	}
	if (action == OPTIMUS_AUX_HOLD) {
		if (dp->handoff_aux_owner)
			ret = -EBUSY;
		else
			dp->handoff_aux_owner = owner;
	} else if (dp->handoff_aux_owner != owner) {
		ret = -ESTALE;
	} else {
		dp->handoff_aux_owner = NULL;
	}
	mutex_unlock(&dp->aux.hw_mutex);
unlock_gate:
	mutex_unlock(&g->lock);
	return ret;
}

'''
    text=once(text,at,callbacks+at)
    text=once(text,'\t\t.owner = THIS_MODULE,','''		.abi_version = OPTIMUS_HANDOFF_ABI,
		.authority_epoch = i915_handoff_epoch,
		.psr_exit = i915_handoff_psr,
		.aux = i915_handoff_aux,
		.owner = THIS_MODULE,''')
    p.write_text(text)
    p=directory/'i915_driver.c';text=p.read_text()
    text=once(text,'static const struct drm_driver i915_drm_driver = {','''static const struct drm_driver i915_drm_driver = {
	.master_set = i915_handoff_master_set,
	.master_drop = i915_handoff_master_drop,''');p.write_text(text)
    p=directory/'display/intel_display_types.h';text=p.read_text()
    text=once(text,'\tstruct drm_crtc_state uapi;', '\tstruct drm_crtc_state uapi;\n\tint handoff_psr_exit;')
    text=once(text,'\tstruct drm_dp_aux aux;', '\tstruct drm_dp_aux aux;\n\tconst void *handoff_aux_owner;');p.write_text(text)
    p=directory/'display/intel_atomic.c';text=p.read_text()
    text=once(text,'\t__drm_atomic_helper_crtc_duplicate_state(crtc, &crtc_state->uapi);','\t__drm_atomic_helper_crtc_duplicate_state(crtc, &crtc_state->uapi);\n\tcrtc_state->handoff_psr_exit = 0;');p.write_text(text)
    p=directory/'display/intel_ddi.c';text=p.read_text()
    text=once(text,'next->commit->handoff_psr_exit = psr_status ? psr_status : 1;', 'to_intel_crtc_state(next)->handoff_psr_exit = psr_status ? psr_status : 1;');p.write_text(text)
    p=directory/'display/intel_dp_aux.c';text=p.read_text()
    text=once(text,'\tu8 txbuf[20], rxbuf[20];','''	u8 txbuf[20], rxbuf[20];''')
    # Put executable statements after declarations, before first hardware request.
    anchor='\tintel_dp_aux_header(txbuf, msg);'
    text=once(text,anchor,'''\tlockdep_assert_held(&aux->hw_mutex);
	if (intel_dp->handoff_aux_owner)
		return -EBUSY;

'''+anchor);p.write_text(text)
    for name,source in [('authority.h',HERE/'authority.h'),('registry.h',HERE/'registry.h'),('optimux-stock-compat.h',sdk/'stock-compat.h')]:
        shutil.copy2(source,directory/name)
    p=directory/'Makefile';text=p.read_text();text+='''\nsubdir-ccflags-y += -DOPTIMUS_DRIVER_HANDOFF=1 -include $(src)/optimux-stock-compat.h
subdir-ccflags-y += -I$(src)/../../../../include/trace
ifneq ($(shell grep -c '^struct drm_atomic_commit {' $(srctree)/include/drm/drm_atomic.h),0)
subdir-ccflags-y += -DOPTIMUS_HAS_ATOMIC_COMMIT
endif
''';p.write_text(text)
    after={str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest()
           for p in directory.rglob('*') if p.is_file()}
    receipt.write_text(json.dumps(dict(schema=1,patches=patches,source_changes={name:dict(before=before.get(name),after=digest)
        for name,digest in after.items() if before.get(name)!=digest},kernel_image_built=False,module_built=False,installed=False),indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('--sdk',type=Path,required=True)
    args=parser.parse_args();prepare(args.source.resolve(),args.sdk.resolve())
