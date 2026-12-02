#!/usr/bin/env python3
"""Adapt an isolated, already-patched NVIDIA source tree to the stock SDK."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import runpy

HERE = Path(__file__).resolve().parent

def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError('Source context changed: ' + before[:80])
    return text.replace(before, after)


def prepare(root, sdk):
    directory = root / 'kernel-open/nvidia-drm'
    receipt = root / 'optimux-stock-port.json'
    if receipt.exists():
        raise ValueError('Stock port already prepared')
    power = HERE.parents[2] / 'drivers/nvidia/runtime-power/apply.py'
    power_status = runpy.run_path(str(power))['apply'](root)
    panel = HERE.parents[2] / 'drivers/nvidia/panel-recovery/apply.py'
    panel_status = runpy.run_path(str(panel))['apply'](root)
    changed = {}
    for path in directory.glob('*'):
        if path.suffix not in ('.c', '.h'):
            continue
        text = path.read_text()
        updated = text.replace('CONFIG_DRM_DMUX_AUTH_EPOCH', 'OPTIMUS_DRIVER_HANDOFF')
        updated = updated.replace('#include <drm/drm_display_handoff.h>', '#include "optimux-stock-compat.h"')
        if updated != text:
            changed[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
            path.write_text(updated)
    path = directory / 'nvidia-drm-priv.h'
    text = path.read_text().replace('#include <drm/drm_device.h>', '#include <drm/drm_device.h>\n#include "authority.h"')
    text = replace_once(text, '    struct drm_device *dev;', '    struct drm_device *dev;\n    struct optimus_authority authority;')
    path.write_text(text)
    path = directory / 'nvidia-drm-drv.c'
    text = path.read_text()
    text = replace_once(text, '''    if (dev->master_epoch == U64_MAX) {
        return -EOVERFLOW;
    }
    if (dev->master_epoch != epoch) {
        return -ESTALE;
    }''', '''    return optimus_authority_validate(&to_nv_device(dev)->authority, epoch);''')
    text = replace_once(text, '    return __nv_drm_master_set(dev, file_priv, from_open);', '''    optimus_authority_changed(&to_nv_device(dev)->authority);
    return __nv_drm_master_set(dev, file_priv, from_open);''')
    text = replace_once(text, '    if (__nv_drm_master_set(dev, file_priv, from_open) != 0) {', '''    optimus_authority_changed(&to_nv_device(dev)->authority);
    if (__nv_drm_master_set(dev, file_priv, from_open) != 0) {''')
    text = replace_once(text, '''void nv_drm_master_drop(struct drm_device *dev, struct drm_file *file_priv)
{
    struct nv_drm_device *nv_dev = to_nv_device(dev);''', '''void nv_drm_master_drop(struct drm_device *dev, struct drm_file *file_priv)
{
    struct nv_drm_device *nv_dev = to_nv_device(dev);

    optimus_authority_changed(&nv_dev->authority);''')
    text = replace_once(text, '    nv_dev->dev = dev;', '''    nv_dev->dev = dev;
    mutex_lock(&dev->master_mutex);
    handoff_status = optimus_authority_init(&nv_dev->authority, dev);
    mutex_unlock(&dev->master_mutex);
    if (handoff_status)
        goto failed_drm_load;''')
    text = replace_once(text, 'int nv_drm_handoff_publish(struct nv_drm_device *nv_dev)', '''static int nv_drm_handoff_epoch(struct drm_device *dev, u64 *epoch)
{
    return optimus_authority_read(&to_nv_device(dev)->authority, epoch);
}

int nv_drm_handoff_publish(struct nv_drm_device *nv_dev)''')
    text = replace_once(text, '''    static const struct drm_handoff_endpoint_ops ops = {
        .owner = THIS_MODULE,''', '''    static const struct drm_handoff_endpoint_ops ops = {
        .abi_version = OPTIMUS_HANDOFF_ABI,
        .authority_epoch = nv_drm_handoff_epoch,
        .owner = THIS_MODULE,''')
    text = replace_once(text, '''    nv_drm_dev_unload(dev);
    drm_dev_put(dev);
    nv_drm_free(nv_dev);''', '''    nv_drm_dev_unload(dev);
    mutex_lock(&dev->master_mutex);
    optimus_authority_retire(&nv_dev->authority);
    mutex_unlock(&dev->master_mutex);
    drm_dev_put(dev);
    nv_drm_free(nv_dev);''')
    path.write_text(text)
    for name, source in [('authority.h', HERE / 'authority.h'),
                         ('registry.h', HERE / 'registry.h'),
                         ('optimux-stock-compat.h', sdk / 'stock-compat.h')]:
        shutil.copy2(source, directory / name)
    path = directory / 'nvidia-drm.Kbuild'
    text = path.read_text()
    text = replace_once(text, 'NVIDIA_DRM_CFLAGS += -I$(src)/nvidia-drm', '''NVIDIA_DRM_CFLAGS += -I$(src)/nvidia-drm -DOPTIMUS_DRIVER_HANDOFF=1
NVIDIA_DRM_CFLAGS += -include $(src)/nvidia-drm/optimux-stock-compat.h
ifneq ($(shell grep -c '^struct drm_atomic_commit {' $(srctree)/include/drm/drm_atomic.h),0)
NVIDIA_DRM_CFLAGS += -DOPTIMUS_HAS_ATOMIC_COMMIT
endif''')
    path.write_text(text)
    receipt.write_text(json.dumps(dict(schema=1, source_version=(root/'version.mk').read_text().splitlines()[0],
        runtime_power_backport=power_status, panel_recovery=panel_status, prior_contexts=changed, sdk_sha256={name:hashlib.sha256((directory/name).read_bytes()).hexdigest()
        for name in ['authority.h','registry.h','optimux-stock-compat.h']},
        built=False, installed=False, hardware_verified=False), indent=2)+'\n')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--sdk', type=Path, required=True)
    args=parser.parse_args()
    prepare(args.source.resolve(), args.sdk.resolve())
