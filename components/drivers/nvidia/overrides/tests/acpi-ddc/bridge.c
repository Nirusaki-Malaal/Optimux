/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nvtypes.h"
#include "nvstatus.h"
#define CHECK(x) do{if(!(x)){fprintf(stderr,"line %d: %s\n",__LINE__,#x);exit(1);}}while(0)
typedef struct {int token;}nv_state_t;
typedef struct {nv_state_t *state;}OBJGPU;
#define NV_GET_NV_STATE(gpu) ((gpu)->state)
#define portMemSet memset
static nv_state_t state;
static unsigned calls;
static NvU32 expected;
static NV_STATUS nv_acpi_ddc_method(nv_state_t *nv,NvU32 id,void *buffer,NvU32 *size,NvBool multi)
{
    unsigned i;CHECK(nv==&state && id==expected && *size==16 && multi);
    for(i=0;i<16;i++)CHECK(((unsigned char *)buffer)[i]==0);
    calls++;*size=0;return NV_ERR_INVALID_DATA;
}
/* IMPLEMENTATION */
int main(void)
{
    OBJGPU gpu={&state};const NvU32 ids[]={0,0x8000a450,0x8001a420,0xffffffffU};unsigned i;unsigned char buffer[18];NvU32 size;
    for(i=0;i<4;i++){
        expected=ids[i];memset(buffer,0xa5,sizeof(buffer));size=16;
        CHECK(osCallACPI_DDC(&gpu,expected,buffer+1,&size,NV_TRUE)==NV_ERR_INVALID_DATA);
        CHECK(size==0 && calls==i+1 && buffer[0]==0xa5 && buffer[17]==0xa5);
    }
    size=16;CHECK(osCallACPI_DDC(&gpu,0,NULL,&size,NV_TRUE)==NV_ERR_INVALID_POINTER);
    CHECK(osCallACPI_DDC(&gpu,0,buffer,NULL,NV_TRUE)==NV_ERR_INVALID_POINTER && calls==4);
    puts("PASS: actual OS bridge preserves every ACPI identity and propagates errors without invoking lookup for invalid pointers");return 0;
}
