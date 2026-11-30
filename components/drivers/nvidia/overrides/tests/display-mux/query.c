/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nvidia-modeset-os-interface.h"
#include "nvkms-api.h"
#include "nvkms-kapi.h"
#include "nvkms-kapi-internal.h"

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #expr); exit(1); \
} } while (0)

static NvU32 valid, initialized, requested;
static NvMuxState routeState;
static NvBool discoveryOk, routeOk;
static unsigned calls;
static int openToken;
static struct NvKmsKapiDevice device;

NvBool nvkms_query_display_mux_from_kapi(
    struct nvkms_per_open *popen,
    NvU32 cmd, void *address, const size_t size, NvU32 *acpiId)
{
    CHECK(popen == device.pKmsOpen);
    calls++;
    if (cmd == NVKMS_IOCTL_QUERY_DISP) {
        struct NvKmsQueryDispParams *p = address;
        CHECK(size == sizeof(*p));
        CHECK(calls == 1);
        CHECK(acpiId == NULL);
        CHECK(p->request.deviceHandle == device.hKmsDevice);
        CHECK(p->request.dispHandle == device.hKmsDisp);
        p->reply.validDpys = nvNvU32ToDpyIdList(valid);
        p->reply.muxDpys = nvNvU32ToDpyIdList(initialized);
        return discoveryOk;
    }
    CHECK(cmd == NVKMS_IOCTL_GET_MUX_STATE); /* Any actuator command fails the test. */
    {
        struct NvKmsGetMuxStateParams *p = address;
        CHECK(size == sizeof(*p));
        CHECK(calls == 2);
        CHECK(p->request.deviceHandle == device.hKmsDevice);
        CHECK(p->request.dispHandle == device.hKmsDisp);
        CHECK(nvDpyIdToNvU32(p->request.dpyId) == requested);
        CHECK(acpiId != NULL);
        if (routeOk) *acpiId = 0x8000a450;
        p->reply.state = routeState;
    }
    return routeOk;
}

static unsigned submissions;
static struct NvKmsKapiMuxSwitchResult firmware_result;

struct NvKmsKapiMuxSwitchResult nvkms_submit_display_mux_from_kapi(
    struct nvkms_per_open *popen, NvU32 deviceHandle, NvKmsKapiDisplay display,
    enum NvKmsKapiDisplayMuxState target)
{
    CHECK(popen == device.pKmsOpen);
    CHECK(deviceHandle == device.hKmsDevice);
    CHECK(display == 0x80000000U);
    CHECK(target == NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE);
    submissions++;
    return firmware_result;
}

static unsigned phases;
struct NvKmsKapiMuxSwitchResult nvkms_run_display_mux_phase_from_kapi(
    struct nvkms_per_open *popen, NvU32 handle, NvKmsKapiDisplay display,
    enum NvKmsKapiDisplayMuxState target, NvBool post)
{
    CHECK(popen == device.pKmsOpen && handle == device.hKmsDevice && display == 1);
    CHECK(target == NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE);
    CHECK(post == (phases != 0));
    phases++;
    return (struct NvKmsKapiMuxSwitchResult) { NVKMS_KAPI_MUX_UNRESOLVED, 0x1234 };
}

static unsigned linkCalls;
NvBool nvkms_enable_display_mux_link_from_kapi(struct nvkms_per_open *popen,
    NvU32 handle, NvKmsKapiDisplay display)
{
    CHECK(popen == device.pKmsOpen && handle == device.hKmsDevice && display == 1);
    linkCalls++;
    return linkCalls == 1;
}

static void reset(void)
{
    memset(&device, 0, sizeof(device));
    device.pKmsOpen = (struct nvkms_per_open *)&openToken;
    device.hKmsDevice = 42;
    device.hKmsDisp = 17;
    valid = initialized = requested = 1;
    routeState = MUX_STATE_INTEGRATED;
    discoveryOk = routeOk = NV_TRUE;
    calls = 0;
}

static struct NvKmsKapiDisplayMuxInfo poisoned(void)
{
    struct NvKmsKapiDisplayMuxInfo info;
    info.initialized = NV_TRUE;
    info.acpiId = 0xdeadbeef;
    info.state = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;
    return info;
}

static void unknown(const struct NvKmsKapiDisplayMuxInfo *info)
{
    CHECK(!info->initialized);
    CHECK(info->acpiId == 0);
    CHECK(info->state == NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN);
}

int nvkms_strcmp(const char *a, const char *b)
{
    return strcmp(a, b);
}

static void check_abi_gate(void)
{
    const char *expected = "620.70.06-display-mux-rfc8";
    const char *versions[] = {NULL, "620.70.06", "620.70.06-display-mux-rfc1", "620.70.06-display-mux-rfc2", "620.70.06-display-mux-rfc3", "620.70.06-display-mux-rfc4", "620.70.06-display-mux-rfc5", "620.70.06-display-mux-rfc6", "620.70.06-display-mux-rfc7", "old-display-mux-rfc0"};
    struct NvKmsKapiFunctionsTable table = {0};
    unsigned i;
    CHECK(!nvKmsKapiValidateFunctionsTableVersion(NULL, expected));
    CHECK(!nvKmsKapiValidateFunctionsTableVersion(&table, NULL));
    for (i = 0; i < sizeof(versions)/sizeof(versions[0]); i++) {
        /* Deliberately much smaller than the new table: ASan detects any write
         * past the version field on the mismatch path. */
        const char **old_table = malloc(sizeof(*old_table));
        CHECK(old_table != NULL);
        *old_table = versions[i];
        CHECK(!nvKmsKapiValidateFunctionsTableVersion((void *)old_table, expected));
        CHECK(strcmp(*old_table, expected) == 0);
        free(old_table);
    }
    table.versionString = expected;
    CHECK(nvKmsKapiValidateFunctionsTableVersion(&table, expected));
    CHECK(table.versionString == expected);
    puts("PASS: ABI gate rejects NULL/stock/old versions before table writes; matching ABI accepted");
}

static void check_phase_bridge(void)
{
    const enum NvKmsKapiDisplayMuxState target = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;
    struct NvKmsKapiMuxSwitchResult result;
    unsigned post;

    reset();
    CHECK(nvKmsKapiRunDisplayMuxPhase(NULL, 1, target, NV_FALSE).submission ==
          NVKMS_KAPI_MUX_NOT_SUBMITTED);
    CHECK(nvKmsKapiRunDisplayMuxPhase(&device, 3, target, NV_FALSE).submission ==
          NVKMS_KAPI_MUX_NOT_SUBMITTED);
    CHECK(phases == 0);
    for (post = 0; post < 2; post++) {
        result = nvKmsKapiRunDisplayMuxPhase(&device, 1, target, post);
        CHECK(result.submission == NVKMS_KAPI_MUX_UNRESOLVED && result.rmStatus == 0x1234);
    }
}

static void check_enable_bridge(void)
{
    reset();
    CHECK(!nvKmsKapiEnableDisplayMuxLink(NULL, 1));
    CHECK(!nvKmsKapiEnableDisplayMuxLink(&device, 3));
    CHECK(!nvKmsKapiEnableDisplayMuxLink(&device, 0));
    CHECK(linkCalls == 0);
    CHECK(nvKmsKapiEnableDisplayMuxLink(&device, 1));
    CHECK(!nvKmsKapiEnableDisplayMuxLink(&device, 1));
    CHECK(linkCalls == 2);
}

static void check_submit_bridge(void)
{
    struct NvKmsKapiMuxSwitchResult result;
    const enum NvKmsKapiDisplayMuxState target = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;

    reset();
    CHECK(nvKmsKapiSubmitDisplayMuxSwitch(NULL, 1, target).submission ==
          NVKMS_KAPI_MUX_NOT_SUBMITTED);
    CHECK(nvKmsKapiSubmitDisplayMuxSwitch(&device, 3, target).submission ==
          NVKMS_KAPI_MUX_NOT_SUBMITTED);
    CHECK(nvKmsKapiSubmitDisplayMuxSwitch(&device, 1,
          NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN).submission ==
          NVKMS_KAPI_MUX_NOT_SUBMITTED);
    CHECK(submissions == 0);
    firmware_result.submission = NVKMS_KAPI_MUX_UNRESOLVED;
    firmware_result.rmStatus = 0x1234;
    result = nvKmsKapiSubmitDisplayMuxSwitch(&device, 0x80000000U, target);
    CHECK(result.submission == NVKMS_KAPI_MUX_UNRESOLVED);
    CHECK(result.rmStatus == 0x1234);
    firmware_result.submission = NVKMS_KAPI_MUX_ACCEPTED;
    firmware_result.rmStatus = 0;
    result = nvKmsKapiSubmitDisplayMuxSwitch(&device, 0x80000000U, target);
    CHECK(result.submission == NVKMS_KAPI_MUX_ACCEPTED);
    CHECK(result.rmStatus == 0);
    CHECK(submissions == 2 && calls == 0);
    puts("PASS: switch bridge preserves disposition and RM status through OS boundary double");
}

int main(void)
{
    struct NvKmsKapiDisplayMuxInfo info;
    unsigned bit;
    const NvU32 invalidDisplays[] = {0, 3, 0xffffffffU, 0x80000001U};
    const NvMuxState unknownStates[] = {MUX_STATE_GET, MUX_STATE_UNKNOWN, (NvMuxState)99};
    size_t i;

    check_abi_gate();
    check_submit_bridge();
    check_enable_bridge();
    check_phase_bridge();
    reset();
    CHECK(!nvKmsKapiGetDisplayMuxInfo(&device, 1, NULL));
    CHECK(calls == 0);
    info = poisoned();
    CHECK(!nvKmsKapiGetDisplayMuxInfo(NULL, 1, &info));
    unknown(&info);
    CHECK(calls == 0);
    for (i = 0; i < sizeof(invalidDisplays)/sizeof(invalidDisplays[0]); i++) {
        info = poisoned();
        CHECK(!nvKmsKapiGetDisplayMuxInfo(&device, invalidDisplays[i], &info));
        unknown(&info);
        CHECK(calls == 0);
    }
    for (i = 0; i < 3; i++) {
        reset();
        if (i == 0) device.pKmsOpen = NULL;
        if (i == 1) device.hKmsDevice = 0;
        if (i == 2) device.hKmsDisp = 0;
        info = poisoned();
        CHECK(!nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
        unknown(&info);
        CHECK(calls == 0);
    }
    reset(); discoveryOk = NV_FALSE; info = poisoned();
    CHECK(!nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
    unknown(&info); CHECK(calls == 1);
    reset(); valid = 2; info = poisoned();
    CHECK(!nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
    unknown(&info); CHECK(calls == 1);
    reset(); initialized = 0; info = poisoned();
    CHECK(nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
    unknown(&info); CHECK(calls == 1);
    reset(); routeOk = NV_FALSE; info = poisoned();
    CHECK(nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
    CHECK(info.initialized); CHECK(info.state == NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN);
    CHECK(calls == 2);
    for (i = 0; i < sizeof(unknownStates)/sizeof(unknownStates[0]); i++) {
        reset(); routeState = unknownStates[i]; info = poisoned();
        CHECK(nvKmsKapiGetDisplayMuxInfo(&device, 1, &info));
        CHECK(info.initialized); CHECK(info.state == NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN);
        CHECK(calls == 2);
    }
    for (bit = 0; bit < 32; bit++) {
        for (i = 0; i < 2; i++) {
            reset(); requested = valid = initialized = 1U << bit;
            routeState = i == 0 ? MUX_STATE_INTEGRATED : MUX_STATE_DISCRETE;
            CHECK(nvKmsKapiGetDisplayMuxInfo(&device, requested, &info));
            CHECK(info.initialized);
            CHECK(info.acpiId == 0x8000a450);
            CHECK(info.state == (i == 0 ? NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED : NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE));
            CHECK(calls == 2);
        }
    }
    puts("PASS: invalid inputs, device absence, query failures, unsupported displays, unknown routes, all 32 display IDs in both directions; only read-only requests");
    return 0;
}
