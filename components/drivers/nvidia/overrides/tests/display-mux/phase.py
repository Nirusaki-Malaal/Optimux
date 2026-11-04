#!/usr/bin/env python3
"""Exercise the real RM phase function with an RM transport double."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'src/nvidia-modeset/src/nvkms-rm.c').read_text()
begin = source.index('struct NvRmMuxSwitchResult nvRmMuxPhase(')
phase = source[begin:source.index('\n}', begin) + 2]

harness = r'''
#include <assert.h>
#include "nvtypes.h"
#include "nvos.h"
#include "nv_dpy_id.h"
#include "ctrl/ctrl0073/ctrl0073dfp.h"
typedef enum { MUX_STATE_UNKNOWN, MUX_STATE_INTEGRATED, MUX_STATE_DISCRETE } NvMuxState;
enum { NV_RM_MUX_NOT_SUBMITTED, NV_RM_MUX_ACCEPTED, NV_RM_MUX_UNRESOLVED };
struct NvRmMuxSwitchResult { int submission; NvU32 status; };
struct rm_device { NvU32 displayCommonHandle; };
struct rm_disp { struct rm_device *pDevEvo; NVDpyIdList muxDisplays; };
typedef struct rm_disp *NVDispEvoPtr;
struct port { NVDpyId displayId; };
typedef struct { NVDispEvoPtr pDispEvo; NVDpyId id; struct port *pConnectorEvo; } NVDpyEvoRec;
static struct { NvU32 clientHandle; } nvEvoGlobal;
static unsigned expected_cmd, expected_flags, reply, calls;
#define nvEvoLogDebug(...) ((void)0)
static NvU32 nvRmApiControl(NvU32 client, NvU32 handle, NvU32 cmd, void *params, NvU32 size)
{
    assert(client == 9 && handle == 7 && cmd == expected_cmd);
    if (cmd == NV0073_CTRL_CMD_DFP_RUN_PRE_DISP_MUX_OPERATIONS) {
        NV0073_CTRL_CMD_DFP_RUN_PRE_DISP_MUX_OPERATIONS_PARAMS *p = params;
        assert(size == sizeof(*p) && p->displayId == 0x2000 && p->flags == expected_flags);
        assert(p->subDeviceInstance == 0 && p->iGpuBrightness == 0);
    } else {
        NV0073_CTRL_CMD_DFP_RUN_POST_DISP_MUX_OPERATIONS_PARAMS *p = params;
        assert(size == sizeof(*p) && p->displayId == 0x2000 && p->flags == expected_flags);
        assert(p->subDeviceInstance == 0);
    }
    calls++;
    return reply;
}
'''

cases = r'''
int main(void)
{
    struct rm_device dev = { 7 };
    struct rm_disp disp = { &dev, nvNvU32ToDpyIdList(0x1000) };
    struct port port = { nvNvU32ToDpyId(0x2000) };
    NVDpyEvoRec panel = { &disp, nvNvU32ToDpyId(0x1000), &port };
    unsigned post, integrated, skip;

    nvEvoGlobal.clientHandle = 9;
    assert(nvRmMuxPhase(&panel, MUX_STATE_UNKNOWN, NV_FALSE, NV_TRUE).submission ==
           NV_RM_MUX_NOT_SUBMITTED);
    assert(calls == 0);
    for (post = 0; post < 2; post++) {
        expected_cmd = post ? NV0073_CTRL_CMD_DFP_RUN_POST_DISP_MUX_OPERATIONS
                            : NV0073_CTRL_CMD_DFP_RUN_PRE_DISP_MUX_OPERATIONS;
        for (integrated = 0; integrated < 2; integrated++) {
            NvMuxState target = integrated ? MUX_STATE_INTEGRATED : MUX_STATE_DISCRETE;
            for (skip = 0; skip < 2; skip++) {
                struct NvRmMuxSwitchResult result;

                expected_flags = integrated | (skip << 1);
                reply = NV_OK;
                assert(nvRmMuxPhase(&panel, target, post, skip).submission == NV_RM_MUX_ACCEPTED);
                reply = NV_ERR_TIMEOUT;
                result = nvRmMuxPhase(&panel, target, post, skip);
                assert(result.submission == NV_RM_MUX_UNRESOLVED && result.status == NV_ERR_TIMEOUT);
            }
        }
    }
    assert(calls == 16);
}
'''

with tempfile.TemporaryDirectory(prefix='nvkms-phase-') as directory:
    path = Path(directory) / 'phase.c'
    exe = path.with_suffix('')
    path.write_text(harness + phase + cases)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-I'+str(root/'src/common/sdk/nvidia/inc'),
                    '-I'+str(root/'src/common/unix/common/inc'), str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('PASS: PRE and POST RM commands, direction and self-refresh flags, timeout disposition')
