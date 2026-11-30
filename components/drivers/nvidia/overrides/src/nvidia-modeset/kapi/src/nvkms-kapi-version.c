/* SPDX-License-Identifier: MIT */
#include "nvidia-modeset-os-interface.h"
#include "nvkms-api.h"
#include "nvkms-kapi.h"
#include "nvkms-kapi-internal.h"

/* Only the existing first field may be accessed until the ABI is matched. */
NvBool nvKmsKapiValidateFunctionsTableVersion(
    struct NvKmsKapiFunctionsTable *funcsTable,
    const char *version)
{
    if (funcsTable == NULL || version == NULL) {
        return NV_FALSE;
    }
    if (funcsTable->versionString == NULL ||
        nvkms_strcmp(funcsTable->versionString, version) != 0) {
        funcsTable->versionString = version;
        return NV_FALSE;
    }
    return NV_TRUE;
}
