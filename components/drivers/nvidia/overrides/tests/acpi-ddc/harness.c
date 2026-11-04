/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "nvtypes.h"
#include "nvstatus.h"

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr,"line %d: %s\n",__LINE__,#expr);exit(1); } } while (0)
#ifndef NV_API_CALL
#define NV_API_CALL
#endif
#define ACPI_TYPE_DEVICE 6
#define ACPI_TYPE_INTEGER 1
#define ACPI_TYPE_BUFFER 3
#define ACPI_ALLOCATE_BUFFER ((size_t)-1)
#define ACPI_VIDEO_DISPLAY_LCD 4
#define AE_OK 0
#define AE_NOT_FOUND 5
#define AE_ERROR 1
#define ACPI_FAILURE(status) ((status) != AE_OK)
typedef unsigned acpi_status;
struct node { uint64_t adr; int adr_ok, ddc_present; };
typedef struct node *acpi_handle;
struct acpi_buffer { size_t length; void *pointer; };
union acpi_object {
    unsigned type;
    struct { unsigned type; uint64_t value; } integer;
    struct { unsigned type; unsigned length; unsigned char *pointer; } buffer;
};
struct acpi_object_list { unsigned count; union acpi_object *pointer; };
typedef struct { acpi_handle dev; } nv_linux_state_t;
typedef struct { nv_linux_state_t *nvl; } nv_state_t;
#define NV_GET_NVL_FROM_NV_STATE(nv) ((nv)->nvl)
#define ACPI_HANDLE(dev) (dev)
#define NV_MAY_SLEEP() may_sleep

static struct node nodes[300], parent;
static nv_linux_state_t linux_state;
static nv_state_t state;
static unsigned node_count, enum_calls, reads, allocations, frees;
static unsigned enum_fail_at, enum_null_at, cycle;
static unsigned reply_type, reply_size, null_object, null_bytes, fail_reads, failed_allocates;
static unsigned requests[3];
static int may_sleep;
static struct node *expected_node;

static acpi_status acpi_get_next_object(unsigned type, acpi_handle root,
                                        acpi_handle previous, acpi_handle *next)
{
    unsigned i;
    CHECK(type==ACPI_TYPE_DEVICE && root==&parent);
    enum_calls++;
    if (enum_calls==enum_fail_at) return AE_ERROR;
    if (enum_calls==enum_null_at) { *next=NULL;return AE_OK; }
    if (cycle) { *next=&nodes[0];return AE_OK; }
    i=previous==NULL?0:(unsigned)(previous-nodes)+1;
    if (i==node_count) return AE_NOT_FOUND;
    CHECK(i<node_count);*next=&nodes[i];return AE_OK;
}
static acpi_status acpi_evaluate_integer(acpi_handle handle,const char *name,
                                         void *args,unsigned long long *value)
{
    CHECK(strcmp(name,"_ADR")==0 && args==NULL);
    CHECK(handle>=nodes && handle<nodes+node_count);
    if (!handle->adr_ok) return AE_ERROR;
    *value=handle->adr;return AE_OK;
}
static int acpi_has_method(acpi_handle handle,const char *name)
{
    CHECK(strcmp(name,"_DDC")==0);
    return handle->ddc_present;
}
static void *response(struct node *node)
{
    union acpi_object *obj;
    if (null_object) return NULL;
    obj=malloc(sizeof(*obj)+512);CHECK(obj!=NULL);allocations++;
    memset(obj,0,sizeof(*obj)+512);obj->type=reply_type;
    obj->buffer.length=reply_size;
    obj->buffer.pointer=null_bytes?NULL:(unsigned char *)(obj+1);
    if (!null_bytes) memset(obj+1,(int)(node-nodes)+1,512);
    return obj;
}
static acpi_status acpi_evaluate_object(acpi_handle handle,const char *name,
                                       struct acpi_object_list *input,struct acpi_buffer *output)
{
    CHECK(strcmp(name,"_DDC")==0); /* Never invoke MUX or mode setters. */
    CHECK(handle==expected_node);
    CHECK(input->count==1 && input->pointer->type==ACPI_TYPE_INTEGER);
    CHECK(output->length==ACPI_ALLOCATE_BUFFER && output->pointer==NULL);
    CHECK(reads<3);requests[reads++]=(unsigned)input->pointer->integer.value;
    if (reads<=fail_reads) {
        if (failed_allocates) output->pointer=response(handle);
        return AE_ERROR;
    }
    output->pointer=response(handle);return AE_OK;
}
static void kfree(void *ptr)
{
    if (ptr!=NULL) { frees++;free(ptr); }
}

/* IMPLEMENTATION */

static void reset(void)
{
    memset(nodes,0,sizeof(nodes));node_count=1;
    nodes[0]=(struct node){0x8000a450,1,1};expected_node=&nodes[0];
    state.nvl=&linux_state;linux_state.dev=&parent;may_sleep=1;
    enum_calls=reads=allocations=frees=0;enum_fail_at=enum_null_at=cycle=0;
    reply_type=ACPI_TYPE_BUFFER;reply_size=128;null_object=null_bytes=fail_reads=failed_allocates=0;
    memset(requests,0,sizeof(requests));
}
static void run(NvU32 id,NvU32 capacity,NvBool multi,NV_STATUS expected,unsigned expected_reads)
{
    unsigned char buffer[258];NvU32 size=capacity;unsigned i;
    CHECK(capacity<=256);memset(buffer,0xa5,sizeof(buffer));
    CHECK(nv_acpi_ddc_method(&state,id,buffer+1,&size,multi)==expected);
    CHECK(reads==expected_reads && allocations==frees);
    CHECK(buffer[0]==0xa5 && buffer[257]==0xa5);
    if (expected==NV_OK) {
        CHECK(size==reply_size);
        for (i=1;i<=size;i++) CHECK(buffer[i]==(unsigned char)(expected_node-nodes+1));
        for (;i<sizeof(buffer);i++) CHECK(buffer[i]==0xa5);
    } else {
        CHECK(size==0);
        for (i=0;i<sizeof(buffer);i++) CHECK(buffer[i]==0xa5);
    }
}
int main(void)
{
    unsigned i;NvU32 size;
    reset();size=256;
    CHECK(nv_acpi_ddc_method(NULL,1,nodes,&size,1)==NV_ERR_INVALID_ARGUMENT && size==0);
    CHECK(nv_acpi_ddc_method(&state,1,nodes,NULL,1)==NV_ERR_INVALID_ARGUMENT);
    size=256;CHECK(nv_acpi_ddc_method(&state,1,NULL,&size,1)==NV_ERR_INVALID_ARGUMENT && size==0);
    run(1,0,1,NV_ERR_INVALID_ARGUMENT,0);
    reset();linux_state.dev=NULL;run(1,256,1,NV_ERR_INVALID_ARGUMENT,0);
    reset();may_sleep=0;run(1,256,1,NV_ERR_NOT_SUPPORTED,0);
    reset();run(0x8000a450,256,1,NV_OK,1);CHECK(requests[0]==2);
    reset();run(0x8000a450,128,0,NV_OK,1);CHECK(requests[0]==1);
    reset();node_count=2;nodes[0].adr=0x8001a420;nodes[1]=(struct node){0x8000a450,1,1};expected_node=&nodes[1];run(0x8000a450,256,1,NV_OK,1);
    reset();run(0x8001a420,256,1,NV_ERR_OBJECT_NOT_FOUND,0);
    reset();run(0,256,1,NV_OK,1); /* Generic ACPI LCD type recognizes A450. */
    for (i=0;i<4;i++) {
        const NvU32 legacy[]={0x0110,0x0118,0x0400,0xA420};
        reset();nodes[0].adr=legacy[i];run(0,256,1,NV_OK,1);
    }
    reset();node_count=2;nodes[1]=nodes[0];run(0x8000a450,256,1,NV_ERR_INVALID_DATA,0);
    reset();node_count=2;nodes[1]=(struct node){0x8001a420,1,1};run(0,256,1,NV_ERR_INVALID_DATA,0);
    reset();nodes[0].ddc_present=0;run(0,256,1,NV_ERR_OBJECT_NOT_FOUND,0);
    reset();nodes[0].adr_ok=0;run(0x8000a450,256,1,NV_ERR_OBJECT_NOT_FOUND,0);
    reset();nodes[0].adr=0x100000000ULL|0x8000a450;run(0,256,1,NV_ERR_OBJECT_NOT_FOUND,0);
    reset();node_count=0;run(0,256,1,NV_ERR_OBJECT_NOT_FOUND,0);
    reset();enum_fail_at=2;run(0x8000a450,256,1,NV_ERR_GENERIC,0);
    reset();enum_null_at=2;run(0x8000a450,256,1,NV_ERR_GENERIC,0);
    reset();cycle=1;nodes[0].adr=0x80000300;run(0,256,1,NV_ERR_INVALID_DATA,0);CHECK(enum_calls==257);
    reset();fail_reads=1;failed_allocates=1;run(0x8000a450,256,1,NV_OK,2);CHECK(requests[0]==2 && requests[1]==1);
    reset();fail_reads=2;failed_allocates=1;run(0x8000a450,256,1,NV_ERR_GENERIC,2);
    reset();fail_reads=1;failed_allocates=1;run(0x8000a450,256,0,NV_ERR_GENERIC,1);
    reset();reply_size=256;run(0x8000a450,256,1,NV_OK,1);
    reset();run(0x8000a450,64,1,NV_ERR_BUFFER_TOO_SMALL,1);
    for (i=0;i<6;i++) {
        reset();
        if (i==0) reply_type=ACPI_TYPE_INTEGER;
        if (i==1) reply_size=0;
        if (i==2) reply_size=129;
        if (i==3) reply_size=512;
        if (i==4) null_object=1;
        if (i==5) null_bytes=1;
        run(0x8000a450,256,1,NV_ERR_INVALID_DATA,1);
    }
    puts("PASS: exact identity, unique legacy/ACPI LCD fallback, ambiguity, enumeration faults/bounds, reply validation, allocation cleanup, zero-length errors, guarded buffer copies");
    return 0;
}
