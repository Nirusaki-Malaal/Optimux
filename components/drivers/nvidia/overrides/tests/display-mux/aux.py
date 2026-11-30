#!/usr/bin/env python3
"""Exercise the NVKMS direct DPCD and DP-library RM boundaries with a fake RM."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
rm = (root / 'src/nvidia-modeset/src/nvkms-rm.c').read_text()
adapter = (root / 'src/nvidia-modeset/src/dp/nvdp-evo-interface.cpp').read_text()

def function(source, signature):
    start = source.index(signature)
    return source[start:source.index('\n}', start) + 2]

harness = r'''
#include <cassert>
#include "nvtypes.h"
#include "nvos.h"
#include "ctrl/ctrl0073/ctrl0073dp.h"
#include "nvkms-mux-aux.h"
struct device { NvU32 displayCommonHandle; };
typedef device *NVDevEvoPtr;
struct disp { device *pDevEvo; };
struct port { enum NvKmsMuxAuxState muxAuxState; NvU32 displayId; disp *pDispEvo; };
typedef port *NVConnectorEvoPtr;
static struct { NvU32 clientHandle; } nvEvoGlobal;
static unsigned calls;
static NvU32 nvDpyIdToNvU32(NvU32 id) { return id; }
#define TRUE NV_TRUE
#define FALSE NV_FALSE
#define nvEvoLogDev(...) ((void)0)
static NvU32 nvRmApiControl(NvU32, NvU32, NvU32 cmd, void *params, NvU32 size)
{
    ++calls;
    if (cmd == NV0073_CTRL_CMD_DP_AUXCH_CTRL) {
        assert(size == sizeof(NV0073_CTRL_DP_AUXCH_CTRL_PARAMS));
        auto *p = static_cast<NV0073_CTRL_DP_AUXCH_CTRL_PARAMS *>(params);
        p->size = 1;
        p->data[0] = 0x5a;
    }
    return NV_OK;
}
struct EvoInterface {
    port *pConnectorEvo;
    NvU32 rmControl0073(NvU32, void *, NvU32);
};
'''
cases = r'''
int main()
{
    device dev = {};
    disp display = { &dev };
    port panel = { NVKMS_MUX_AUX_UNMANAGED, 0x2000, &display };
    port other = { NVKMS_MUX_AUX_UNMANAGED, 0x4000, &display };
    EvoInterface dp = { &panel };
    NV0073_CTRL_DP_AUXCH_CTRL_PARAMS msg = {};
    const NvKmsMuxAuxState states[] = { NVKMS_MUX_AUX_UNMANAGED, NVKMS_MUX_AUX_HELD,
        NVKMS_MUX_AUX_AWAIT_DISCRETE, NVKMS_MUX_AUX_DISCRETE, NVKMS_MUX_AUX_UNCERTAIN };
    for (auto state : states) {
        panel.muxAuxState = state;
        const bool allowed = state == NVKMS_MUX_AUX_UNMANAGED || state == NVKMS_MUX_AUX_DISCRETE;
        NvU8 data = 0;
        unsigned before = calls;
        assert(!!ReadDPCDReg(&panel, 0, &data) == allowed);
        assert(data == (allowed ? 0x5a : 0));
        assert(!!nvWriteDPCDReg(&panel, 0, 7) == allowed);
        assert((dp.rmControl0073(NV0073_CTRL_CMD_DP_AUXCH_CTRL, &msg, sizeof(msg)) == NV_OK) == allowed);
        assert(calls == before + (allowed ? 3U : 0U));
        assert(ReadDPCDReg(&other, 0, &data));
    }
}
'''
with tempfile.TemporaryDirectory(prefix='nvkms-aux-') as directory:
    source = Path(directory) / 'aux.cpp'
    binary = source.with_suffix('')
    source.write_text(harness + function(rm, 'static NvBool ReadDPCDReg(') +
                      function(rm, 'NvBool nvWriteDPCDReg(') +
                      function(adapter, 'NvU32 EvoInterface::rmControl0073(') + cases)
    subprocess.run(['c++', '-Wall', '-Wextra', '-Werror', '-fsanitize=undefined',
                    '-I'+str(root/'src/common/sdk/nvidia/inc'), '-I'+str(root/'src/nvidia-modeset/include'),
                    str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('PASS: all three NVKMS raw AUX paths, five states, unaffected peer connector')
