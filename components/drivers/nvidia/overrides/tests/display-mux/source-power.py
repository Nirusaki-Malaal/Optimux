#!/usr/bin/env python3
"""Exercise the actual source-power helper with mocked AUX and power callbacks."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
source = (root / 'src/nvidia-modeset/src/nvkms-rm.c').read_text()
begin = source.index('NvBool nvRmMuxWakeIntegratedSource(')
end = source.index('NvBool nvRmMuxPre(', begin)
helper = source[begin:end]
harness = r'''
#include <assert.h>
#include "nvtypes.h"
#define TRUE NV_TRUE
#define FALSE NV_FALSE
#include "displayport/dpcd.h"
#include "nvmisc.h"
#include "nvkms-mux-aux.h"
struct device { int unused; };
typedef struct device *NVDevEvoPtr;
struct display { NVDevEvoPtr pDevEvo; };
struct connector { int muxAuxState; };
struct panel { struct display *pDispEvo; struct connector *pConnectorEvo; };
typedef struct panel *NVDpyEvoPtr;
static unsigned reads, wakes;
static NvU8 power, restored;
static NvBool fail_first, fail_second;
#define nvEvoLogDev(...) ((void)dev)
static NvBool ReadDPCDReg(void *connector, NvU32 addr, NvU8 *value) {
    assert(connector && addr == NV_DPCD_SET_POWER);
    reads++;
    if ((reads == 1 && fail_first) || (reads == 2 && fail_second)) return 0;
    *value = power;
    return 1;
}
static void nvDPDeviceSetPowerState(NVDpyEvoPtr panel, NvBool on) {
    assert(panel && on);
    wakes++;
    power = restored;
}
'''
cases = r'''
static void reset(NvU8 initial) {
    reads = wakes = 0;
    fail_first = fail_second = 0;
    power = initial;
    restored = NV_DPCD_SET_POWER_VAL_D0_NORMAL;
}
int main(void) {
    struct device dev = {0};
    struct display display = {&dev};
    struct connector connector = {NVKMS_MUX_AUX_DISCRETE};
    struct panel panel = {&display, &connector};
    reset(NV_DPCD_SET_POWER_VAL_D0_NORMAL);
    assert(nvRmMuxWakeIntegratedSource(&panel) && reads == 1 && wakes == 0);
    reset(NV_DPCD_SET_POWER_VAL_D3_PWRDWN);
    assert(nvRmMuxWakeIntegratedSource(&panel) && reads == 2 && wakes == 1);
    reset(NV_DPCD_SET_POWER_VAL_D3_PWRDWN);
    fail_first = 1;
    assert(nvRmMuxWakeIntegratedSource(&panel) && wakes == 1 && reads == 2);
    reset(NV_DPCD_SET_POWER_VAL_D3_PWRDWN);
    fail_second = 1;
    assert(!nvRmMuxWakeIntegratedSource(&panel) && wakes == 1);
    reset(NV_DPCD_SET_POWER_VAL_D3_PWRDWN);
    restored = NV_DPCD_SET_POWER_VAL_D3_PWRDWN;
    assert(!nvRmMuxWakeIntegratedSource(&panel) && wakes == 1);
    reset(0);
    assert(!nvRmMuxWakeIntegratedSource(&panel) && wakes == 0);
    reset(NV_DPCD_SET_POWER_VAL_D0_NORMAL);
    connector.muxAuxState = NVKMS_MUX_AUX_HELD;
    assert(!nvRmMuxWakeIntegratedSource(&panel) && wakes == 0 && reads == 0);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='optimus-source-power-') as directory:
    code = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    code.write_text(harness + helper + cases)
    subprocess.run([
        'cc', '-Wall', '-Wextra', '-Werror',
        '-I', str(root / 'src/common/sdk/nvidia/inc'),
        '-I', str(root / 'src/common/inc'),
        '-I', str(root / 'src/nvidia-modeset/include'),
        str(code), '-o', str(binary),
    ], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: extracted helper handles D0, D3, AUX wake after an unreadable source, failed restoration, blocked AUX and unknown power; hardware AUX is mocked')
