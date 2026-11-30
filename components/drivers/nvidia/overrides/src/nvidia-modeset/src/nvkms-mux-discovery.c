/* SPDX-License-Identifier: MIT */
#include "nvkms-mux-discovery.h"
#include "nvmisc.h"
#include <stddef.h>

NvBool nvBuildMuxAcpiMapping(
    NvU32 targetDisplayId,
    const NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS *nativeMap,
    const NvU32 *dod, NvU32 dodCount,
    NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS *mapping)
{
    NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS candidate = { 0 };
    NvU32 i, j, count = 0;
    NvBool found = NV_FALSE;

    if (mapping == NULL)
        return NV_FALSE;
    *mapping = candidate;
    if (nativeMap == NULL || dod == NULL || dodCount == 0 ||
        dodCount > NV0073_CTRL_SPECIFIC_MAX_ACPI_DEVICES ||
        nativeMap->subDeviceInstance != 0 ||
        targetDisplayId == 0 || (targetDisplayId & (targetDisplayId - 1)) != 0)
        return NV_FALSE;

    /* A malformed enumeration cannot authenticate a display relationship. */
    for (i = 0; i < dodCount; i++) {
        if (dod[i] == 0)
            return NV_FALSE;
        for (j = 0; j < i; j++)
            if (dod[i] == dod[j])
                return NV_FALSE;
    }
    for (i = 0; i < NV0073_CTRL_SYSTEM_ACPI_ID_MAP_MAX_DISPLAYS; i++) {
        const NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS *entry = &nativeMap->acpiIdMap[i];
        NvU32 dodIndex;
        if (entry->displayId == 0)
            continue;
        if ((entry->displayId & (entry->displayId - 1)) != 0)
            return NV_FALSE;
        for (j = 0; j < i; j++) {
            const NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS *previous = &nativeMap->acpiIdMap[j];
            if (previous->displayId != 0 &&
                (previous->displayId == entry->displayId ||
                 (entry->acpiId != 0 && previous->acpiId == entry->acpiId)))
                return NV_FALSE;
        }
        if (DRF_VAL(0073_CTRL_SYSTEM, _ACPI_ID_MAP, _ORIGIN, entry->flags) !=
                NV0073_CTRL_SYSTEM_ACPI_ID_MAP_ORIGIN_DOD) {
            if (entry->displayId == targetDisplayId)
                return NV_FALSE;
            continue;
        }
        for (dodIndex = 0; dodIndex < dodCount; dodIndex++)
            if (dod[dodIndex] == entry->acpiId)
                break;
        if (dodIndex == dodCount || count == NV0073_CTRL_SPECIFIC_MAX_ACPI_DEVICES)
            return NV_FALSE;
        candidate.mapTable[count].displayId = entry->displayId;
        candidate.mapTable[count].acpiId = entry->acpiId;
        candidate.mapTable[count].dodIndex = dodIndex;
        count++;
        if (entry->displayId == targetDisplayId)
            found = NV_TRUE;
    }
    if (!found)
        return NV_FALSE;
    *mapping = candidate;
    return NV_TRUE;
}
