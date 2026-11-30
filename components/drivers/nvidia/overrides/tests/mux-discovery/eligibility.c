/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <stdarg.h>
#include <string.h>
#include "nvtypes.h"
#include "nvos.h"
#include "nv_dpy_id.h"
#include "ctrl/ctrl0073/ctrl0073system.h"
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
#define EVO_LOG_INFO 0
struct device { NvU32 displayCommonHandle; };
typedef struct { struct device *pDevEvo; } *NVDispEvoPtr;
static struct { NvU32 clientHandle; } nvEvoGlobal = {19};
static NvU32 status, mask;
static unsigned calls, logs;
static char message[512];
const char *nvstatusToString(NvU32 value) { (void)value; return "test-status"; }
static void nvEvoLogDisp(NVDispEvoPtr display, int level, const char *format, ...)
{
    va_list args;
    CHECK(display && level == EVO_LOG_INFO);
    va_start(args, format); vsnprintf(message, sizeof(message), format, args); va_end(args);
    logs++;
}
static NvU32 nvRmApiControl(NvU32 client, NvU32 object, NvU32 cmd, void *ptr, NvU32 size)
{
    NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX_PARAMS *p = ptr;
    CHECK(client == 19 && object == 23);
    CHECK(cmd == NV0073_CTRL_CMD_SYSTEM_QUERY_DISPLAY_IDS_WITH_MUX && size == sizeof(*p));
    CHECK(p->subDeviceInstance == 0 && p->muxDisplayMask == 0);
    calls++;
    /* Error replies may still have written output. None may authorize init. */
    p->muxDisplayMask = mask;
    return status;
}
/* IMPLEMENTATION */
int main(void)
{
    struct device device = {23};
    struct { struct device *pDevEvo; } display = {&device};
    const NvU32 errors[] = {NV_ERR_GENERIC, NV_ERR_INSUFFICIENT_PERMISSIONS,
                           NV_ERR_NOT_SUPPORTED, NV_ERR_INVALID_ARGUMENT};
    unsigned i, bit;
    for (i = 0; i < sizeof(errors)/sizeof(errors[0]); i++) {
        for (bit = 0; bit < 32; bit++) {
            status = errors[i]; mask = 1U << bit; calls = logs = 0;
            CHECK(nvDpyIdListToNvU32(GetValidMuxDpys((NVDispEvoPtr)&display)) == 0);
            CHECK(calls == 1 && logs == 1 && strstr(message, "failed"));
        }
    }
    status = NV_OK;
    for (bit = 0; bit < 34; bit++) {
        mask = bit < 32 ? 1U << bit : bit == 32 ? 0 : 0xffffffffU;
        calls = logs = 0;
        CHECK(nvDpyIdListToNvU32(GetValidMuxDpys((NVDispEvoPtr)&display)) == mask);
        CHECK(calls == 1 && logs == 1 && strstr(message, "succeeded"));
    }
    puts("PASS: actual eligibility query rejects all error masks, preserves success masks, logs status and never retries");
    return 0;
}
