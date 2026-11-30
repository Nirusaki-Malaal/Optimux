/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nvkms-mux-discovery.h"
#define CHECK(x) do { if(!(x)) {fprintf(stderr,"line %d: %s\n",__LINE__,#x);exit(1);} } while(0)
static NV0073_CTRL_SYSTEM_GET_ACPI_ID_MAP_PARAMS native;
static NvU32 dod[16],count;
static NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS output;
static void reset(void)
{
    memset(&native,0,sizeof(native));memset(dod,0,sizeof(dod));count=1;
    native.acpiIdMap[0]=(NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS){0x2000,0x8000a450,0x80000001};dod[0]=0x8000a450;
}
static void reject(NvU32 target)
{
    NV0073_CTRL_SPECIFIC_SET_ACPI_ID_MAPPING_PARAMS zero={0};memset(&output,0xa5,sizeof(output));
    CHECK(!nvBuildMuxAcpiMapping(target,&native,dod,count,&output));CHECK(memcmp(&output,&zero,sizeof(output))==0);
}
int main(void)
{
    unsigned i;reset();
    CHECK(!nvBuildMuxAcpiMapping(0x2000,&native,dod,count,NULL));
    CHECK(!nvBuildMuxAcpiMapping(0x2000,NULL,dod,count,&output));
    CHECK(!nvBuildMuxAcpiMapping(0x2000,&native,NULL,count,&output));
    CHECK(nvBuildMuxAcpiMapping(0x2000,&native,dod,count,&output));
    CHECK(output.mapTable[0].displayId==0x2000 && output.mapTable[0].acpiId==0x8000a450 && output.mapTable[0].dodIndex==0);
    reset();dod[0]=0x80000300;dod[1]=0x8000a450;count=2;
    CHECK(nvBuildMuxAcpiMapping(0x2000,&native,dod,count,&output));CHECK(output.mapTable[0].dodIndex==1);
    reset();reject(0);reject(3);reject(0x1000);
    reset();native.subDeviceInstance=1;reject(0x2000);
    reset();count=0;reject(0x2000);
    reset();count=17;reject(0x2000);
    reset();dod[0]=0;reject(0x2000);
    reset();dod[1]=dod[0];count=2;reject(0x2000);
    reset();native.acpiIdMap[0].displayId=3;reject(0x2000);
    reset();native.acpiIdMap[0].acpiId=0;reject(0x2000);
    reset();native.acpiIdMap[0].acpiId=0x8001a420;reject(0x2000);
    reset();native.acpiIdMap[0].flags=0;reject(0x2000);
    reset();native.acpiIdMap[0].flags=2;reject(0x2000);
    reset();native.acpiIdMap[1]=native.acpiIdMap[0];native.acpiIdMap[1].acpiId=0x80000421;reject(0x2000);
    reset();native.acpiIdMap[1]=native.acpiIdMap[0];native.acpiIdMap[1].displayId=0x1000;reject(0x2000);
    reset();native.acpiIdMap[0].displayId=0x80000000U;
    CHECK(nvBuildMuxAcpiMapping(0x80000000U,&native,dod,count,&output));CHECK(output.mapTable[0].displayId==0x80000000U);
    reset();count=16;
    for(i=0;i<16;i++) {dod[i]=0x80000400U+i;native.acpiIdMap[15-i]=(NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS){1U<<i,dod[i],0x80000001};}
    CHECK(nvBuildMuxAcpiMapping(1U<<15,&native,dod,count,&output));
    for(i=0;i<16;i++) {CHECK(output.mapTable[i].displayId==1U<<(15-i));CHECK(output.mapTable[i].dodIndex==15-i);CHECK(output.mapTable[i].subDeviceInstance==0);}
    reset();native.acpiIdMap[1]=(NV0073_CTRL_SYSTEM_ACPI_ID_MAP_PARAMS){1,0x1234,0};
    CHECK(nvBuildMuxAcpiMapping(0x2000,&native,dod,count,&output));CHECK(output.mapTable[1].displayId==0);
    puts("PASS: live-map fixture, reordered DOD, full mapping, high bit, missing/ambiguous/stale/untrusted mappings and cleared failure output");
    return 0;
}
