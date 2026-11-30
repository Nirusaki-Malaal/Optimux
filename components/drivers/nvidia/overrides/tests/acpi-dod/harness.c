/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "nvtypes.h"
#include "nvstatus.h"
#define CHECK(x) do{if(!(x)){fprintf(stderr,"line %d: %s\n",__LINE__,#x);exit(1);}}while(0)
#ifndef NV_API_CALL
#define NV_API_CALL
#endif
#define ACPI_ALLOCATE_BUFFER ((size_t)-1)
#define ACPI_TYPE_INTEGER 1
#define ACPI_TYPE_BUFFER 3
#define ACPI_TYPE_PACKAGE 4
#define ACPI_FAILURE(x) ((x)!=0)
typedef unsigned acpi_status;
typedef void *acpi_handle;
struct acpi_buffer{size_t length;void *pointer;};
union acpi_object{unsigned type;struct{unsigned type;uint64_t value;}integer;struct{unsigned type,count;union acpi_object *elements;}package;};
typedef struct{acpi_handle dev;}nv_linux_state_t;
typedef struct{nv_linux_state_t *nvl;}nv_state_t;
#define NV_GET_NVL_FROM_NV_STATE(nv) ((nv)->nvl)
#define ACPI_HANDLE(dev) (dev)
#define NV_MAY_SLEEP() may_sleep
static int parent,may_sleep,fail_call,null_object,null_elements;
static unsigned calls,allocations,frees,reply_type,reply_count,invalid_entry,high_entry;
static nv_linux_state_t linux_state;
static nv_state_t state;
static acpi_status acpi_evaluate_object(acpi_handle root,const char *name,void *args,struct acpi_buffer *output)
{
    union acpi_object *p;unsigned i;
    CHECK(root==&parent && strcmp(name,"_DOD")==0 && args==NULL);
    CHECK(output->length==ACPI_ALLOCATE_BUFFER && output->pointer==NULL);calls++;
    if(null_object) return fail_call?1:0;
    p=calloc(17,sizeof(*p));CHECK(p!=NULL);allocations++;
    p->type=reply_type;p->package.count=reply_count;p->package.elements=null_elements?NULL:p+1;
    for(i=0;i<16;i++){p[i+1].type=i==invalid_entry?ACPI_TYPE_BUFFER:ACPI_TYPE_INTEGER;p[i+1].integer.value=0x8000a450U+i;if(i==high_entry)p[i+1].integer.value|=0x100000000ULL;}
    output->pointer=p;return fail_call?1:0;
}
static void kfree(void *ptr){if(ptr){frees++;free(ptr);}}
/* IMPLEMENTATION */
static void reset(void)
{
    linux_state.dev=&parent;state.nvl=&linux_state;may_sleep=1;fail_call=null_object=null_elements=0;
    calls=allocations=frees=0;reply_type=ACPI_TYPE_PACKAGE;reply_count=2;invalid_entry=high_entry=99;
}
static void run(NvU32 size,NV_STATUS expected,unsigned expected_calls)
{
    NvU32 buffer[18],i;memset(buffer,0xa5,sizeof(buffer));
    CHECK(nv_acpi_dod_method(&state,buffer+1,&size)==expected);
    CHECK(calls==expected_calls && allocations==frees);CHECK(buffer[0]==0xa5a5a5a5 && buffer[17]==0xa5a5a5a5);
    if(expected==NV_OK){CHECK(size==4*reply_count);for(i=0;i<reply_count;i++)CHECK(buffer[i+1]==0x8000a450U+i);}
    else {CHECK(size==0);for(i=0;i<18;i++)CHECK(buffer[i]==0xa5a5a5a5);}
}
int main(void)
{
    NvU32 size=64;reset();
    CHECK(nv_acpi_dod_method(NULL,&size,&size)==NV_ERR_INVALID_ARGUMENT && size==0);
    size=64;CHECK(nv_acpi_dod_method(&state,NULL,&size)==NV_ERR_INVALID_ARGUMENT && size==0);
    CHECK(nv_acpi_dod_method(&state,&size,NULL)==NV_ERR_INVALID_ARGUMENT);
    reset();run(0,NV_ERR_INVALID_ARGUMENT,0);
    reset();linux_state.dev=NULL;run(64,NV_ERR_INVALID_ARGUMENT,0);
    reset();may_sleep=0;run(64,NV_ERR_NOT_SUPPORTED,0);
    reset();run(64,NV_OK,1);
    reset();reply_count=16;run(64,NV_OK,1);
    reset();reply_count=0;null_elements=1;run(64,NV_OK,1);
    reset();run(4,NV_ERR_BUFFER_TOO_SMALL,1);
    reset();reply_count=17;run(64,NV_ERR_BUFFER_TOO_SMALL,1);
    reset();fail_call=1;run(64,NV_ERR_GENERIC,1);
    reset();null_object=1;run(64,NV_ERR_INVALID_DATA,1);
    reset();reply_type=ACPI_TYPE_BUFFER;run(64,NV_ERR_INVALID_DATA,1);
    reset();null_elements=1;run(64,NV_ERR_INVALID_DATA,1);
    reset();invalid_entry=1;run(64,NV_ERR_INVALID_DATA,1);
    reset();high_entry=1;run(64,NV_ERR_INVALID_DATA,1);
    puts("PASS: bounded complete DOD validation, 64-bit rejection, no partial IDs, malformed/failed replies, cleanup and zero error lengths");return 0;
}
