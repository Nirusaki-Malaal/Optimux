/* SPDX-License-Identifier: MIT */
#ifndef NVKMS_MUX_AUX_H
#define NVKMS_MUX_AUX_H

/* Serialized by NVKMS. Unpaired connectors start with normal AUX access. */
enum NvKmsMuxAuxState {
    NVKMS_MUX_AUX_UNMANAGED = 0,
    NVKMS_MUX_AUX_HELD,
    NVKMS_MUX_AUX_AWAIT_DISCRETE,
    NVKMS_MUX_AUX_DISCRETE,
    NVKMS_MUX_AUX_UNCERTAIN,
};

static inline int nvMuxAuxBlocked(enum NvKmsMuxAuxState state)
{
    return state != NVKMS_MUX_AUX_UNMANAGED && state != NVKMS_MUX_AUX_DISCRETE;
}

#endif
