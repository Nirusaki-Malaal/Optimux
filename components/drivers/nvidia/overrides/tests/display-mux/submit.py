#!/usr/bin/env python3
"""Execute the NVKMS dispatch body with display and RM boundary doubles."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'src/nvidia-modeset/src/nvkms.c').read_text()
start = source.index('struct NvKmsKapiMuxSwitchResult nvKmsRunDisplayMuxPhase(')
end = source.index('\nstatic NvBool SwitchMux(', start)
dispatch = source[start:end]

preamble = r'''
#include <assert.h>
#include <stddef.h>
typedef int NvBool;
#define FALSE 0
#define TRUE 1
#include <stdint.h>
#include "nvkms-mux-aux.h"
typedef uint32_t NvU32, NvKmsKapiDisplay;
typedef enum { MUX_STATE_UNKNOWN, MUX_STATE_INTEGRATED, MUX_STATE_DISCRETE } NvMuxState;
enum NvKmsKapiDisplayMuxState { NVKMS_KAPI_DISPLAY_MUX_STATE_UNKNOWN,
    NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED, NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE };
enum { NVKMS_CLIENT_USER_SPACE, NVKMS_CLIENT_KERNEL_SPACE, NvKmsPerOpenTypeIoctl };
enum { NV_RM_MUX_NOT_SUBMITTED, NV_RM_MUX_ACCEPTED, NV_RM_MUX_UNRESOLVED };
enum { NVKMS_KAPI_MUX_NOT_SUBMITTED, NVKMS_KAPI_MUX_ACCEPTED, NVKMS_KAPI_MUX_UNRESOLVED };
struct NvKmsKapiMuxSwitchResult { int submission; NvU32 rmStatus; };
struct NvRmMuxSwitchResult { int submission; NvU32 status; };
struct NvKmsPerOpen { int clientType, type; };
struct NvKmsPerOpenDev { int permitted; } owner = { 1 };
struct connector { enum NvKmsMuxAuxState muxAuxState; } port;
struct dpy { int internal; struct connector *pConnectorEvo; NvU32 muxAcpiId; } panel = { 1, &port, 0x8000a450 };
typedef struct dpy *NVDpyEvoPtr;
static NvMuxState current, expected_target;
static struct NvRmMuxSwitchResult reply;
static unsigned switches;

static struct NvKmsPerOpenDev *GetPerOpenDev(struct NvKmsPerOpen *open, NvU32 id)
{
    assert(open->type == NvKmsPerOpenTypeIoctl);
    return id == 42 ? &owner : NULL;
}
static int nvKmsOpenDevHasSubOwnerPermissionOrBetter(struct NvKmsPerOpenDev *dev)
{ return dev->permitted; }
static NvU32 nvNvU32ToDpyId(NvU32 id) { return id; }
static NVDpyEvoPtr GetPerOpenDpy(struct NvKmsPerOpen *open, NvU32 handle, NvU32 id)
{ return GetPerOpenDev(open, handle) && id == 1 ? &panel : NULL; }
static int nvConnectorUsesDPLib(struct connector *connector) { return connector == &port; }
static NvMuxState nvRmMuxState(const struct dpy *dpy)
{ assert(dpy == &panel); return current; }
static struct NvRmMuxSwitchResult nvRmMuxSwitchResult(const struct dpy *dpy, NvMuxState target)
{ assert(dpy == &panel && target == expected_target); assert(port.muxAuxState == NVKMS_MUX_AUX_HELD); switches++; return reply; }
static unsigned linkCalls;
static NvBool nvRmMuxEnableDiscreteLink(struct dpy *dpy)
{
    assert(dpy == &panel && port.muxAuxState == NVKMS_MUX_AUX_AWAIT_DISCRETE);
    linkCalls++;
    if (current != MUX_STATE_DISCRETE) return 0;
    port.muxAuxState = NVKMS_MUX_AUX_DISCRETE;
    return 1;
}
static unsigned wakeCalls;
static NvBool wakeSuccess = 1;
static NvBool nvRmMuxWakeIntegratedSource(struct dpy *dpy)
{
    assert(dpy == &panel);
    assert(port.muxAuxState != NVKMS_MUX_AUX_HELD);
    wakeCalls++;
    return wakeSuccess;
}
static unsigned phaseCalls, expectedPost;
static struct NvRmMuxSwitchResult nvRmMuxPhase(struct dpy *dpy, NvMuxState target,
                                              NvBool post, NvBool skip)
{
    assert(dpy == &panel && target == expected_target && skip);
    assert(port.muxAuxState == NVKMS_MUX_AUX_HELD);
    assert((unsigned)post == expectedPost);
    phaseCalls++;
    return reply;
}
'''

cases = r'''
int main(void)
{
    struct NvKmsPerOpen open = { NVKMS_CLIENT_KERNEL_SPACE, NvKmsPerOpenTypeIoctl };
    struct NvKmsKapiMuxSwitchResult result;
    const enum NvKmsKapiDisplayMuxState discrete = NVKMS_KAPI_DISPLAY_MUX_STATE_DISCRETE;
    const enum NvKmsKapiDisplayMuxState integrated = NVKMS_KAPI_DISPLAY_MUX_STATE_INTEGRATED;
    const int rejected = NVKMS_KAPI_MUX_NOT_SUBMITTED;

    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    current = MUX_STATE_DISCRETE;
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    current = MUX_STATE_INTEGRATED;
    open.clientType = NVKMS_CLIENT_USER_SPACE;
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    open.clientType = NVKMS_CLIENT_KERNEL_SPACE;
    owner.permitted = 0;
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    owner.permitted = 1;
    panel.internal = 0;
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    panel.internal = 1;
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 2, discrete).submission == rejected);
    assert(switches == 0);

    expected_target = MUX_STATE_DISCRETE;
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_NOT_SUBMITTED, 0 };
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    assert(port.muxAuxState == NVKMS_MUX_AUX_UNMANAGED);
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_ACCEPTED, 0 };
    result = nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete);
    assert(result.submission == NVKMS_KAPI_MUX_ACCEPTED);
    assert(port.muxAuxState == NVKMS_MUX_AUX_AWAIT_DISCRETE);
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    current = MUX_STATE_DISCRETE;
    owner.permitted = 0;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    owner.permitted = 1;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 2));
    assert(nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(linkCalls == 2);
    current = MUX_STATE_UNKNOWN;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    current = MUX_STATE_DISCRETE;
    expected_target = MUX_STATE_INTEGRATED;
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_ACCEPTED, 0 };
    result = nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, integrated);
    assert(result.submission == NVKMS_KAPI_MUX_ACCEPTED && result.rmStatus == 0);
    assert(port.muxAuxState == NVKMS_MUX_AUX_HELD);
    current = MUX_STATE_INTEGRATED;
    expected_target = MUX_STATE_DISCRETE;
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_UNRESOLVED, 123 };
    result = nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete);
    assert(result.submission == NVKMS_KAPI_MUX_UNRESOLVED && result.rmStatus == 123);
    assert(port.muxAuxState == NVKMS_MUX_AUX_UNCERTAIN);
    assert(nvKmsSubmitDisplayMuxSwitch(&open, 42, 1, discrete).submission == rejected);
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(switches == 4);

    port.muxAuxState = NVKMS_MUX_AUX_UNMANAGED;
    panel.muxAcpiId = 0;
    assert(nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 0).submission == rejected);
    panel.muxAcpiId = 0x8000a450;
    assert(nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 1).submission == rejected);
    assert(phaseCalls == 0);
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_ACCEPTED, 0 };
    result = nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 0);
    assert(result.submission == NVKMS_KAPI_MUX_ACCEPTED);
    assert(port.muxAuxState == NVKMS_MUX_AUX_HELD);
    port.muxAuxState = NVKMS_MUX_AUX_DISCRETE;
    current = MUX_STATE_DISCRETE;
    expectedPost = 1;
    result = nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 1);
    assert(result.submission == NVKMS_KAPI_MUX_ACCEPTED);
    assert(port.muxAuxState == NVKMS_MUX_AUX_DISCRETE);
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_UNRESOLVED, 456 };
    result = nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 1);
    assert(result.submission == NVKMS_KAPI_MUX_UNRESOLVED && result.rmStatus == 456);
    assert(port.muxAuxState == NVKMS_MUX_AUX_UNCERTAIN);
    assert(nvKmsRunDisplayMuxPhase(&open, 42, 1, discrete, 1).submission == rejected);
    assert(phaseCalls == 3 && wakeCalls == 0);
    port.muxAuxState = NVKMS_MUX_AUX_DISCRETE;
    current = MUX_STATE_DISCRETE;
    expected_target = MUX_STATE_INTEGRATED;
    expectedPost = 0;
    wakeSuccess = 0;
    result = nvKmsRunDisplayMuxPhase(&open, 42, 1, integrated, 0);
    assert(result.submission == rejected && phaseCalls == 3);
    assert(port.muxAuxState == NVKMS_MUX_AUX_DISCRETE && wakeCalls == 1);
    wakeSuccess = 1;
    reply = (struct NvRmMuxSwitchResult) { NV_RM_MUX_ACCEPTED, 0 };
    result = nvKmsRunDisplayMuxPhase(&open, 42, 1, integrated, 0);
    assert(result.submission == NVKMS_KAPI_MUX_ACCEPTED && phaseCalls == 4);
    assert(port.muxAuxState == NVKMS_MUX_AUX_HELD && wakeCalls == 2);
}
'''

with tempfile.TemporaryDirectory(prefix='nvkms-submit-') as directory:
    test_source = Path(directory) / 'submit.c'
    executable = Path(directory) / 'submit'
    test_source.write_text(preamble + dispatch + cases)
    subprocess.run(['cc', '-I'+str(root/'src/nvidia-modeset/include'), '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(test_source), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
print('PASS: actual NVKMS dispatch rejects wrong routes, clients, permissions and displays, and preserves switch and phase disposition and AUX state')
