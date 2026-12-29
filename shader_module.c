#include "engine_module_api.h"
#include <stdint.h>
typedef void *HANDLE;typedef unsigned long DWORD;
#define IMPORT __declspec(dllimport)
IMPORT HANDLE __stdcall GetModuleHandleW(const unsigned short *);
IMPORT HANDLE __stdcall LoadLibraryW(const unsigned short *);
IMPORT void *__stdcall GetProcAddress(HANDLE,const char *);
IMPORT int __stdcall VirtualProtect(void *,size_t,DWORD,DWORD *);
extern void *__cdecl shaderc_compile_into_spv(void *,const char *,size_t,int,const char *,const char *,void *);
static uintptr_t *slot,previous;
static void (*logger)(const char *,...);
static unsigned compiles;
MHGU_ENGINE_MODULE_EXPORT const uint32_t mhgu_engine_module_api=1;
static int same(const char *a,const char *b){while(*a&&*a==*b){++a;++b;}return *a==*b;}
void shader_names_note(unsigned changes) {
    if(__atomic_fetch_add(&compiles,1,__ATOMIC_RELAXED)<4 && logger)
        logger("[ShaderNames] compiled shader; helper identifiers renamed=%u\n",changes);
}
static void shutdown_module(void) {
    DWORD old=0,unused=0;
    if(slot && *slot==(uintptr_t)shaderc_compile_into_spv && VirtualProtect(slot,sizeof(*slot),4,&old)) {
        __atomic_store_n(slot,previous,__ATOMIC_SEQ_CST);
        VirtualProtect(slot,sizeof(*slot),old,&unused);
    }
}
MHGU_ENGINE_MODULE_EXPORT bool mhgu_engine_module_entry(const MhguHost *host,MhguEngineModule *out) {
    if(!host||!out||host->api<1||!same(host->port_version,"0.24.1")||slot)return false;
    static const unsigned short name[]=L"libshaderc_shared.dll";
    HANDLE compiler=GetModuleHandleW(name);if(!compiler)compiler=LoadLibraryW(name);
    if(!compiler)return false;
    uintptr_t expected=(uintptr_t)GetProcAddress(compiler,"shaderc_compile_into_spv");
    unsigned char *base=GetModuleHandleW(NULL);uint32_t pe=*(uint32_t *)(base+0x3c);
    uint32_t *d=(void *)(base+*(uint32_t *)(base+pe+24+120));
    for(;d[3];d+=5) {
        if(!d[0])continue;
        uint64_t *names=(void *)(base+d[0]);uintptr_t *addresses=(void *)(base+d[4]);
        for(unsigned i=0;names[i];++i) {
            if(names[i]>>63||!same((char *)(base+names[i]+2),"shaderc_compile_into_spv"))continue;
            if(addresses[i]!=expected)return false;
            DWORD old,unused;
            if(!VirtualProtect(addresses+i,sizeof(uintptr_t),4,&old))return false;
            logger=host->log;slot=addresses+i;previous=*slot;
            __atomic_store_n(slot,(uintptr_t)shaderc_compile_into_spv,__ATOMIC_SEQ_CST);
            VirtualProtect(slot,sizeof(uintptr_t),old,&unused);
            out->name="Shader helper-name compatibility";out->shutdown=shutdown_module;
            if(logger)logger("[ShaderNames] original compiler preserved; direct compiler import adapted\n");
            return true;
        }
    }
    return false;
}
