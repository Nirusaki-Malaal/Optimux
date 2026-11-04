/* SPDX-License-Identifier: MIT */
#include "nvidia-modeset-os-interface.h"
#include "nvkms.h"
#include "nvkms-api.h"
#include "nvkms-kapi.h"
#include "nvkms-kapi-internal.h"

NvBool nvKmsKapiGetDisplayMuxInfo(
    struct NvKmsKapiDevice *device,
    NvKmsKapiDisplay display,
    struct NvKmsKapiDisplayMuxInfo *info)
{
    struct NvKmsQueryDispParams discovery = { };
    struct NvKmsGetMuxStateParams route = { };

    if (info == NULL) {
        return NV_FALSE;
    }
    info->initialized = NV_FALSE;
    info->acpiId = 0;
    info->state = NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN;

    /* A display handle is one nonzero bit, not an index or a set of displays. */
    if (device == NULL || device->pKmsOpen == NULL ||
        device->hKmsDevice == 0 || device->hKmsDisp == 0 ||
        display == 0 || (display & (display - 1)) != 0) {
        return NV_FALSE;
    }

    discovery.request.deviceHandle = device->hKmsDevice;
    discovery.request.dispHandle = device->hKmsDisp;
    if (!nvkms_query_display_mux_from_kapi(device->pKmsOpen,
            NVKMS_IOCTL_QUERY_DISP, &discovery, sizeof(discovery), NULL)) {
        return NV_FALSE;
    }
    if ((nvDpyIdListToNvU32(discovery.reply.validDpys) & display) == 0) {
        return NV_FALSE;
    }
    if ((nvDpyIdListToNvU32(discovery.reply.muxDpys) & display) == 0) {
        return NV_TRUE;
    }

    info->initialized = NV_TRUE;
    route.request.deviceHandle = device->hKmsDevice;
    route.request.dispHandle = device->hKmsDisp;
    /* display was validated as one bit above. */
    route.request.dpyId = nvNvU32ToDpyId(display);
    if (!nvkms_query_display_mux_from_kapi(device->pKmsOpen,
            NVKMS_IOCTL_GET_MUX_STATE, &route, sizeof(route), &info->acpiId)) {
        return NV_TRUE;
    }
    switch (route.reply.state) {
        case MUX_STATE_INTEGRATED:
            info->state = NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED;
            break;
        case MUX_STATE_DISCRETE:
            info->state = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;
            break;
        default:
            /* Never interpret UNKNOWN, GET or a future enum as a real route. */
            break;
    }
    return NV_TRUE;
}

struct NvKmsKapiMuxSwitchResult nvKmsKapiRunDisplayMuxPhase(
    struct NvKmsKapiDevice *device, NvKmsKapiDisplay display,
    enum NvKmsKapiDisplayMuxState target, NvBool post)
{
    if (device == NULL || device->pKmsOpen == NULL || device->hKmsDevice == 0 ||
        display == 0 || (display & (display - 1)) != 0 ||
        (target != NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED &&
         target != NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE)) {
        return (struct NvKmsKapiMuxSwitchResult) { 0 };
    }
    return nvkms_run_display_mux_phase_from_kapi(device->pKmsOpen, device->hKmsDevice,
                                               display, target, post);
}

NvBool nvKmsKapiEnableDisplayMuxLink(struct NvKmsKapiDevice *device, NvKmsKapiDisplay display)
{
    if (device == NULL || device->pKmsOpen == NULL || device->hKmsDevice == 0 ||
        display == 0 || (display & (display - 1)) != 0) {
        return NV_FALSE;
    }
    return nvkms_enable_display_mux_link_from_kapi(device->pKmsOpen, device->hKmsDevice, display);
}

struct NvKmsKapiMuxSwitchResult nvKmsKapiSubmitDisplayMuxSwitch(
    struct NvKmsKapiDevice *device, NvKmsKapiDisplay display,
    enum NvKmsKapiDisplayMuxState target)
{
    if (device == NULL || device->pKmsOpen == NULL ||
        device->hKmsDevice == 0 || display == 0 ||
        (display & (display - 1)) != 0 ||
        (target != NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED &&
         target != NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE)) {
        return (struct NvKmsKapiMuxSwitchResult) { 0 };
    }
    return nvkms_submit_display_mux_from_kapi(device->pKmsOpen,
                                            device->hKmsDevice, display, target);
}
