/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include "nvtypes.h"
#include "nvkms-mux-aux.h"
#include "nvos.h"
#include "nv_dpy_id.h"
#include "ctrl/ctrl0073/ctrl0073dfp.h"
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
#define EVO_LOG_INFO 0
#define nvEvoLogDebug(...) do {} while (0)
#define nvAssert(x) CHECK(x)
typedef enum { MUX_STATE_UNKNOWN, MUX_STATE_INTEGRATED, MUX_STATE_DISCRETE } NvMuxState;
typedef struct { NvU32 displayCommonHandle; } *NVDevEvoPtr;
typedef struct { NVDevEvoPtr pDevEvo; NVDpyIdList muxDisplays; } *NVDispEvoPtr;
struct connector { NVDpyId displayId; void *pDpLibConnector; enum NvKmsMuxAuxState muxAuxState; };
typedef struct { NVDispEvoPtr pDispEvo; NVDpyId id; NvBool internal;
                 struct connector *pConnectorEvo; } NVDpyEvoRec;
static struct { NvU32 clientHandle; } nvEvoGlobal = {19};
static NvU32 status, expected_flags, query_status, query_route;
static unsigned queries;
static unsigned calls, sleeps, pulses, timers, order;
static NvBool dp = TRUE;
static NvU32 nvRmApiControl(NvU32 client, NvU32 object, NvU32 cmd, void *ptr, NvU32 size)
{
    NV0073_CTRL_CMD_DFP_SWITCH_DISP_MUX_PARAMS *p = ptr;
    CHECK(client == 19 && object == 23);
    if (cmd == NV0073_CTRL_CMD_DFP_GET_DISP_MUX_STATUS) {
        NV0073_CTRL_CMD_DFP_GET_DISP_MUX_STATUS_PARAMS *query = ptr;
        CHECK(size == sizeof(*query) && query->displayId == 0x2000);
        queries++;
        query->muxStatus = query_route;
        return query_status;
    }
    CHECK(cmd == NV0073_CTRL_CMD_DFP_SWITCH_DISP_MUX && size == sizeof(*p));
    CHECK(p->displayId == 0x2000 && p->flags == expected_flags);
    CHECK(order++ == 0);
    calls++;
    return status;
}
static void nvkms_usleep(NvU32 delay) { CHECK(delay == 100000 && order++ == 1); sleeps++; }
static NvBool nvConnectorUsesDPLib(struct connector *p) { CHECK(p); return dp; }
static void nvDPNotifyShortPulse(void *p) { CHECK(p && order++ == 2); pulses++; }
static void nvDPFireExpiredTimers(NVDevEvoPtr p) { CHECK(p && order++ == 3); timers++; }
/* IMPLEMENTATION */
int main(void)
{
    struct { NvU32 displayCommonHandle; } device = {23};
    struct { NVDevEvoPtr pDevEvo; NVDpyIdList muxDisplays; } display = {
        (NVDevEvoPtr)&device, nvNvU32ToDpyIdList(0x2000)};
    struct connector connector = {nvNvU32ToDpyId(0x2000), &device, NVKMS_MUX_AUX_UNMANAGED};
    NVDpyEvoRec dpy = {(NVDispEvoPtr)&display, nvNvU32ToDpyId(0x2000), TRUE, &connector};
    const NvU32 statuses[] = {NV_OK, NV_ERR_GENERIC, NV_ERR_TIMEOUT,
        NV_ERR_INSUFFICIENT_PERMISSIONS, NV_ERR_NOT_SUPPORTED, NV_ERR_INVALID_ARGUMENT};
    unsigned i, internal, target;
    for (i = 0; i < sizeof(statuses)/sizeof(statuses[0]); i++) {
        for (internal = 0; internal < 2; internal++) {
            for (target = MUX_STATE_INTEGRATED; target <= MUX_STATE_DISCRETE; target++) {
                status = statuses[i]; dpy.internal = internal;
                expected_flags = target == MUX_STATE_DISCRETE ?
                    NV0073_CTRL_DFP_DISP_MUX_FLAGS_SWITCH_TYPE_IGPU_TO_DGPU :
                    NV0073_CTRL_DFP_DISP_MUX_FLAGS_SWITCH_TYPE_DGPU_TO_IGPU;
                calls = sleeps = pulses = timers = order = 0;
                struct NvRmMuxSwitchResult result = nvRmMuxSwitchResult(&dpy, target);
                CHECK(result.status == status);
                CHECK(result.submission == (status == NV_OK ? NV_RM_MUX_ACCEPTED : NV_RM_MUX_UNRESOLVED));
                CHECK(calls == 1);
                CHECK(sleeps == (status == NV_OK));
                CHECK(pulses == 0 && timers == 0);
                calls = sleeps = pulses = timers = order = 0;
                CHECK(nvRmMuxSwitch(&dpy, target) == (status == NV_OK));
                CHECK(calls == 1);
                CHECK(sleeps == (status == NV_OK));
                CHECK(pulses == (status == NV_OK && internal && target == MUX_STATE_DISCRETE));
                CHECK(timers == pulses);
            }
        }
    }
    calls = sleeps = pulses = timers = order = 0;
    struct NvRmMuxSwitchResult invalid = nvRmMuxSwitchResult(&dpy, MUX_STATE_UNKNOWN);
    CHECK(invalid.submission == NV_RM_MUX_NOT_SUBMITTED && invalid.status == NV_ERR_INVALID_ARGUMENT);
    CHECK(calls == 0 && sleeps == 0 && pulses == 0 && timers == 0);
    dpy.internal = TRUE;
    query_route = NV0073_CTRL_DFP_DISP_MUX_STATE_INTEGRATED_GPU;
    CHECK(!nvRmMuxEnableDiscreteLink(&dpy));
    CHECK(queries == 1 && pulses == 0 && timers == 0);
    query_route = NV0073_CTRL_DFP_DISP_MUX_STATE_DISCRETE_GPU;
    query_status = NV_ERR_TIMEOUT;
    CHECK(!nvRmMuxEnableDiscreteLink(&dpy));
    CHECK(queries == 2 && pulses == 0 && timers == 0);
    query_status = NV_OK;
    query_route = NV0073_CTRL_DFP_DISP_MUX_STATE_INVALID;
    CHECK(!nvRmMuxEnableDiscreteLink(&dpy));
    CHECK(queries == 3 && pulses == 0 && timers == 0);
    query_route = NV0073_CTRL_DFP_DISP_MUX_STATE_DISCRETE_GPU;
    connector.muxAuxState = NVKMS_MUX_AUX_UNCERTAIN;
    CHECK(!nvRmMuxEnableDiscreteLink(&dpy));
    connector.muxAuxState = NVKMS_MUX_AUX_HELD;
    CHECK(!nvRmMuxEnableDiscreteLink(&dpy));
    connector.muxAuxState = NVKMS_MUX_AUX_AWAIT_DISCRETE;
    order = 2;
    CHECK(nvRmMuxEnableDiscreteLink(&dpy));
    CHECK(queries == 4 && pulses == 1 && timers == 1);
    CHECK(connector.muxAuxState == NVKMS_MUX_AUX_DISCRETE);
    calls = sleeps = pulses = timers = order = 0;
    display.muxDisplays = nvNvU32ToDpyIdList(0);
    struct NvRmMuxSwitchResult unsupported = nvRmMuxSwitchResult(&dpy, MUX_STATE_DISCRETE);
    CHECK(unsupported.submission == NV_RM_MUX_NOT_SUBMITTED && unsupported.status == NV_ERR_NOT_SUPPORTED);
    CHECK(calls == 0 && sleeps == 0 && pulses == 0 && timers == 0);
    puts("PASS: separate submission and route-gated link work, legacy ordering, and unresolved failure classification");
}
