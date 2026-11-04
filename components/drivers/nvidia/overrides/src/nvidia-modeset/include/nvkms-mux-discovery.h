/* SPDX-License-Identifier: MIT */
#ifndef NVKMS_MUX_DISCOVERY_H
#define NVKMS_MUX_DISCOVERY_H
#include "nvtypes.h"
#include "ctrl/ctrl0073/ctrl0073system.h"
#include "ctrl/ctrl0073/ctrl0073specific.h"

/* Validate a native firmware-origin map against the current adapter's _DOD.
 * Returns a complete verified _DOD-origin subset, never a guessed relation.
 * Output is cleared on failure. This does not establish cross-GPU panel identity.
 */
NvBool nvBuildMuxAcpiMapping(
    NvU32 targetDisplayId,
    const NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS *nativeMap,
    const NvU32 *dod, NvU32 dodCount,
    NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS *mapping);
#endif
