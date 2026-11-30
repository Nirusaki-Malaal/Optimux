/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nvtypes.h"
#include "nvos.h"
#include "nvkms-mux-discovery.h"
#define CHECK(x) do {if(!(x)) {fprintf(stderr,"line %d: %s\n",__LINE__,#x);exit(1);}} while(0)
#define FALSE NV_FALSE
#define TRUE NV_TRUE
#define EVO_LOG_INFO 0
#define nvEvoLogDisp(...) ((void)0)
struct device { unsigned numSubDevices; NvU32 displayCommonHandle; };
struct display { struct device *pDevEvo; };
typedef struct device *NVDevEvoPtr;
typedef struct { struct display *pDispEvo; } NVDpyEvoRec;
static struct {NvU32 clientHandle;} nvEvoGlobal={19};
static NvU32 target=0x2000,stage_failure,method_status,reported_size;
static unsigned calls,set_calls;
static struct device device;
static struct display display;
static NVDpyEvoRec dpy;
static NvU32 nvDpyEvoGetConnectorId(const NVDpyEvoRec *p) {CHECK(p==&dpy);return target;}
static NvU32 nvRmApiControl(NvU32 client,NvU32 object,NvU32 cmd,void *ptr,NvU32 size)
{
    CHECK(client==19 && object==device.displayCommonHandle);calls++;
    if(cmd==NV0073_CTRL_CMD_SYSTEM_GET_ACPI_ID_MAP) {
        NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS *p=ptr;
        CHECK(calls==1 && size==sizeof(*p));
        p->acpiIdMap[0]=(NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS){0x2000,0x8000a450,0x80000001};
    } else if(cmd==NV0073_CTRL_CMD_SYSTEM_EXECUTE_ACPI_METHOD) {
        NV0073_CTRL_SYSTEM_EXECUTE_ACPI_METHOD_PARAMS *p=ptr;NvU32 *out=NvP64_VALUE(p->outData);
        CHECK(calls==2 && size==sizeof(*p));CHECK(p->method==NV0073_CTRL_SYSTEM_EXECUTE_ACPI_METHOD_DOD);
        CHECK(p->inData==p->outData && p->inDataSize==0 && p->outDataSize==16*sizeof(NvU32));
        CHECK(p->outStatus==NV_OK);out[0]=0x8000a450;
        /* Match the real handler: success leaves outStatus untouched. */
        if(method_status!=NV_OK)p->outStatus=method_status;
        p->outDataSize=(NvU16)reported_size;
    } else {
        NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS *p=ptr;
        CHECK(cmd==NV0073_CTRL_CMD_SPECIFIC_SET_ACPI_ID_MAPPING); /* No physical MUX setter permitted. */
        CHECK(calls==3 && size==sizeof(*p));set_calls++;
        CHECK(p->mapTable[0].acpiId==0x8000a450 && p->mapTable[0].displayId==0x2000 && p->mapTable[0].dodIndex==0);
        CHECK(p->mapTable[1].displayId==0);
    }
    return calls==stage_failure?NV_ERR_GENERIC:NV_OK;
}
/* IMPLEMENTATION */
static void reset(void)
{
    device=(struct device){1,23};display.pDevEvo=&device;dpy.pDispEvo=&display;
    target=0x2000;stage_failure=0;method_status=NV_OK;reported_size=4;calls=set_calls=0;
}
int main(void)
{
    unsigned i;const unsigned bad_sizes[]={0,3,65};
    reset();CHECK(InitMuxAcpiMapping(&dpy)==0x8000a450);CHECK(calls==3 && set_calls==1);
    for(i=1;i<=3;i++) {reset();stage_failure=i;CHECK(!InitMuxAcpiMapping(&dpy));CHECK(calls==i && set_calls==(i==3));}
    reset();device.numSubDevices=2;CHECK(!InitMuxAcpiMapping(&dpy));CHECK(calls==0);
    reset();method_status=NV_ERR_INVALID_DATA;CHECK(!InitMuxAcpiMapping(&dpy));CHECK(calls==2 && set_calls==0);
    for(i=0;i<3;i++) {reset();reported_size=bad_sizes[i];CHECK(!InitMuxAcpiMapping(&dpy));CHECK(calls==2 && set_calls==0);}
    reset();target=0x1000;CHECK(!InitMuxAcpiMapping(&dpy));CHECK(calls==2 && set_calls==0);
    puts("PASS: actual initialization transport validates both status layers and sizes before map install; no physical MUX calls or retries");
    return 0;
}
