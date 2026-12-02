#!/usr/bin/env python3
"""Source-extracted link-recovery unit test with explicit NVKMS/DP doubles."""
import argparse
from pathlib import Path
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('source', type=Path)
args = parser.parse_args()
text = (args.source/'src/nvidia-modeset/src/nvkms.c').read_text()
start = text.index('NvBool nvKmsEnableDisplayMuxLink(')
end = text.index('\nstruct NvKmsKapiMuxSwitchResult nvKmsSubmitDisplayMuxSwitch', start)
body = text[start:end]
preamble = r'''
#include <assert.h>
#include <stddef.h>
typedef int NvBool;
typedef unsigned NvU32;
typedef unsigned NvKmsKapiDisplay;
#define TRUE 1
#define FALSE 0
enum { NVKMS_CLIENT_USER_SPACE, NVKMS_CLIENT_KERNEL_SPACE, NvKmsPerOpenTypeIoctl };
enum { NVKMS_MUX_AUX_HELD, NVKMS_MUX_AUX_UNCERTAIN, NVKMS_MUX_AUX_AWAIT_DISCRETE, NVKMS_MUX_AUX_DISCRETE };
enum { MUX_STATE_UNKNOWN, MUX_STATE_INTEGRATED, MUX_STATE_DISCRETE };
struct NvKmsPerOpen { int clientType, type; };
struct NvKmsPerOpenDev { int allowed; } owner = { 1 };
struct connector { int muxAuxState, dp; } connector = { NVKMS_MUX_AUX_DISCRETE, 1 };
struct disp { unsigned connectedDisplays; } disp;
struct panel { int internal; unsigned id; struct connector *pConnectorEvo; struct disp *pDispEvo; } panel = { 1, 1, &connector, &disp };
typedef struct panel *NVDpyEvoPtr;
static int route = MUX_STATE_DISCRETE;
static int trains;
static struct NvKmsPerOpenDev *GetPerOpenDev(struct NvKmsPerOpen *open, unsigned handle)
{ (void)open; return handle == 42 ? &owner : 0; }
static int nvKmsOpenDevHasSubOwnerPermissionOrBetter(struct NvKmsPerOpenDev *dev) { return dev->allowed; }
static unsigned nvNvU32ToDpyId(unsigned id) { return id; }
static NVDpyEvoPtr GetPerOpenDpy(struct NvKmsPerOpen *open, unsigned handle, unsigned id)
{ (void)open; return handle == 42 && id == 1 ? &panel : 0; }
static int nvConnectorUsesDPLib(struct connector *c) { return c->dp; }
static int nvRmMuxState(NVDpyEvoPtr p) { (void)p; return route; }
static int nvDpyIdIsInDpyIdList(unsigned id, unsigned list) { return (id & list) != 0; }
static int nvRmMuxEnableDiscreteLink(NVDpyEvoPtr p)
{
    assert(p == &panel && route == MUX_STATE_DISCRETE);
    assert(connector.muxAuxState == NVKMS_MUX_AUX_DISCRETE || connector.muxAuxState == NVKMS_MUX_AUX_AWAIT_DISCRETE);
    trains++;
    disp.connectedDisplays = panel.id;
    connector.muxAuxState = NVKMS_MUX_AUX_DISCRETE;
    return 1;
}
'''
cases = r'''
int main(void)
{
    struct NvKmsPerOpen open = { NVKMS_CLIENT_KERNEL_SPACE, NvKmsPerOpenTypeIoctl };
    /* A retained route with no sink must execute link recovery. */
    assert(nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(trains == 1);
    /* Connected links stay untouched on repeat detection. */
    assert(nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(trains == 1);
    /* A later modeset-owner teardown must not become a permanent no-op. */
    disp.connectedDisplays = 0;
    assert(nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(trains == 2);
    disp.connectedDisplays = 0;
    route = MUX_STATE_INTEGRATED;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    route = MUX_STATE_UNKNOWN;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    route = MUX_STATE_DISCRETE;
    connector.muxAuxState = NVKMS_MUX_AUX_UNCERTAIN;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    connector.muxAuxState = NVKMS_MUX_AUX_HELD;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    connector.muxAuxState = NVKMS_MUX_AUX_DISCRETE;
    owner.allowed = 0;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    owner.allowed = 1;
    panel.internal = 0;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    panel.internal = 1;
    open.clientType = NVKMS_CLIENT_USER_SPACE;
    assert(!nvKmsEnableDisplayMuxLink(&open, 42, 1));
    assert(trains == 2);
}
'''
with tempfile.TemporaryDirectory(prefix='optimux-panel-recovery-') as tmp:
    root = Path(tmp)
    (root/'test.c').write_text(preamble+body+cases)
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-fno-sanitize-recover=all', str(root/'test.c'), '-o', str(root/'test')], check=True)
    subprocess.run([str(root/'test')], check=True)
print('PASS: extracted NVKMS link recovery, connected-link idempotence and refusal guards; hardware not tested')
