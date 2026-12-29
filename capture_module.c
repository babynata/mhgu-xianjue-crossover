/* Public engine extension: explicit guest-I/O gate and cooperative task donation. */
#include "engine_module_api.h"
#include "capture_abi.h"
#include <stddef.h>
typedef void *HANDLE;
typedef unsigned long DWORD;
typedef int BOOL;
#define IMPORT __declspec(dllimport)
IMPORT DWORD __stdcall GetEnvironmentVariableA(const char *,char *,DWORD);
IMPORT BOOL __stdcall SetEnvironmentVariableA(const char *,const char *);
IMPORT DWORD __stdcall GetCurrentProcessId(void);
IMPORT HANDLE __stdcall GetModuleHandleW(const unsigned short *);
IMPORT void *__stdcall GetProcAddress(HANDLE,const char *);
IMPORT HANDLE __stdcall LoadLibraryA(const char *);
IMPORT BOOL __stdcall FreeLibrary(HANDLE);
IMPORT void *__stdcall VirtualAlloc(void *,size_t,DWORD,DWORD);
IMPORT BOOL __stdcall VirtualFree(void *,size_t,DWORD);
IMPORT BOOL __stdcall VirtualProtect(void *,size_t,DWORD,DWORD *);
IMPORT HANDLE __stdcall CreateThread(void *,size_t,DWORD (__stdcall *)(void *),void *,DWORD,DWORD *);
IMPORT HANDLE __stdcall CreateEventA(void *,BOOL,BOOL,const char *);
IMPORT DWORD __stdcall WaitForSingleObject(HANDLE,DWORD);
IMPORT BOOL __stdcall SetEvent(HANDLE);
IMPORT BOOL __stdcall CloseHandle(HANDLE);
IMPORT HANDLE __stdcall CreateFileA(const char *,DWORD,DWORD,void *,DWORD,DWORD,HANDLE);
IMPORT BOOL __stdcall ReadFile(HANDLE,void *,DWORD,DWORD *,void *);
IMPORT BOOL __stdcall TryAcquireSRWLockExclusive(void *);
IMPORT void __stdcall AcquireSRWLockShared(void *);
IMPORT void __stdcall ReleaseSRWLockShared(void *);
IMPORT void __stdcall ReleaseSRWLockExclusive(void *);
IMPORT unsigned long long __stdcall GetTickCount64(void);
IMPORT DWORD __stdcall GetLastError(void);
IMPORT void __stdcall SetLastError(DWORD);
IMPORT void __stdcall Sleep(DWORD);
typedef BOOL (__stdcall *Read)(HANDLE,void *,DWORD,DWORD *,void *);
typedef uint32_t (__stdcall *UnixCall)(uint64_t,unsigned,void *);
typedef long (__stdcall *Query)(HANDLE,const void *,int,void *,size_t,size_t *);
static Read original_read;
static uintptr_t *read_slot;
static uintptr_t io_lock;
static uint64_t inflight,unsafe_async;
static HANDLE worker,stop_event,request_event,ready_event,done_event,bridge;
static struct cap_certificate *cert;
static void *owned_base;
static char request_path[1024],bridge_path[1024],session[80];
static void (*logger)(const char *,...);
static UnixCall unix_call;
static uint64_t unix_handle;
MHGU_ENGINE_MODULE_EXPORT const uint32_t mhgu_engine_module_api=1;
static int same(const char *a,const char *b){while(*a&&*a==*b){++a;++b;}return *a==*b;}
static int env(const char *name,char *out,DWORD size){DWORD n=GetEnvironmentVariableA(name,out,size);return n&&n<size;}
static BOOL __stdcall guarded_read(HANDLE h,void *buffer,DWORD bytes,DWORD *got,void *ov) {
    uintptr_t p=(uintptr_t)buffer;
    int guest=bytes && p<CAP_GUEST+CAP_WINDOW && p+(uint64_t)bytes>CAP_GUEST;
    if(!guest)return original_read(h,buffer,bytes,got,ov);
    AcquireSRWLockShared(&io_lock);
    __atomic_add_fetch(&inflight,1,__ATOMIC_SEQ_CST);
    BOOL ok=original_read(h,buffer,bytes,got,ov);
    DWORD error=GetLastError();
    if(!ok && error==997)__atomic_store_n(&unsafe_async,1,__ATOMIC_SEQ_CST);
    __atomic_sub_fetch(&inflight,1,__ATOMIC_SEQ_CST);
    ReleaseSRWLockShared(&io_lock);SetLastError(error);return ok;
}
static int install_gate(void) {
    unsigned char *base=GetModuleHandleW(NULL);
    uint32_t pe=*(uint32_t *)(base+0x3c);
    uint32_t *imports=(uint32_t *)(base+*(uint32_t *)(base+pe+24+120));
    for(;imports[3];imports+=5) {
        if(!imports[0])continue;
        uint64_t *names=(void *)(base+imports[0]);uintptr_t *slots=(void *)(base+imports[4]);
        for(unsigned i=0;names[i];++i) {
            if(names[i]>>63)continue;
            if(!same((char *)(base+names[i]+2),"ReadFile"))continue;
            DWORD old=0,unused=0;
            if(!VirtualProtect(slots+i,sizeof(uintptr_t),4,&old))return 0;
            original_read=(Read)slots[i];read_slot=slots+i;
            __atomic_store_n(read_slot,(uintptr_t)guarded_read,__ATOMIC_SEQ_CST);
            VirtualProtect(read_slot,sizeof(uintptr_t),old,&unused);return 1;
        }
    }
    return 0;
}
static HANDLE event(const char *suffix) {
    char name[128];unsigned n=0;
    const char *p="Local\\MHGUCapture-";while(*p)name[n++]=*p++;
    p=session;while(*p&&n<110)name[n++]=*p++;
    name[n++]='-';p=suffix;while(*p&&n<127)name[n++]=*p++;
    name[n]=0;return CreateEventA(NULL,0,0,name);
}
static DWORD __stdcall run(void *unused) {
    (void)unused;
    while(WaitForSingleObject(stop_event,0)!=0) {
        if(WaitForSingleObject(request_event,100)!=0)continue;
        struct cap_args a;DWORD bytes=0;
        HANDLE file=CreateFileA(request_path,0x80000000,3,NULL,3,128,NULL);
        if(file==(HANDLE)(intptr_t)-1)continue;
        int valid=ReadFile(file,&a,sizeof(a),&bytes,NULL)&&bytes==sizeof(a);
        CloseHandle(file);
        if(!valid||a.magic!=CAP_MAGIC||a.windows_pid!=GetCurrentProcessId())continue;
        uint64_t deadline=GetTickCount64()+20;
        int locked=0;
        do {
            locked=TryAcquireSRWLockExclusive(&io_lock);
            if(locked)break;Sleep(0);
        }while(GetTickCount64()<deadline && WaitForSingleObject(stop_event,0)!=0);
        if(!locked)continue;
        cert->magic=CAP_MAGIC;cert->nonce[0]=a.nonce[0];cert->nonce[1]=a.nonce[1];
        cert->inflight=__atomic_load_n(&inflight,__ATOMIC_SEQ_CST);
        cert->unsafe_async=__atomic_load_n(&unsafe_async,__ATOMIC_SEQ_CST);
        __atomic_store_n(&cert->gate_closed,1,__ATOMIC_SEQ_CST);
        if(!cert->inflight&&!cert->unsafe_async&&!unix_call(unix_handle,1,&a)) {
            SetEvent(ready_event);
            WaitForSingleObject(done_event,100);
        }
        __atomic_store_n(&cert->gate_closed,0,__ATOMIC_SEQ_CST);
        ReleaseSRWLockExclusive(&io_lock);
    }
    return 0;
}
static void shutdown_module(void) {
    if(worker) {
        SetEvent(stop_event);SetEvent(done_event);SetEvent(request_event);
        if(WaitForSingleObject(worker,1500)!=0)return;
        CloseHandle(worker);worker=NULL;
    }
    if(read_slot) {
        DWORD old,unused;
        if(VirtualProtect(read_slot,sizeof(uintptr_t),4,&old)) {
            __atomic_store_n(read_slot,(uintptr_t)original_read,__ATOMIC_SEQ_CST);
            VirtualProtect(read_slot,sizeof(uintptr_t),old,&unused);
        }
        read_slot=NULL;
    }
    HANDLE handles[]={stop_event,request_event,ready_event,done_event};
    for(unsigned i=0;i<4;++i)if(handles[i])CloseHandle(handles[i]);
    if(cert)VirtualFree(cert,0,0x8000);
    if(owned_base)VirtualFree(owned_base,0,0x8000);
    if(bridge)FreeLibrary(bridge);
}
MHGU_ENGINE_MODULE_EXPORT bool mhgu_engine_module_entry(const MhguHost *host,MhguEngineModule *out) {
    if(!host||!out||host->api<1||!same(host->port_version,"0.24.1")||worker)return false;
    if(!env("MHGU_CAPTURE_SESSION",session,sizeof(session))||
       !env("MHGU_CAPTURE_REQUEST",request_path,sizeof(request_path))||
       !env("MHGU_CAPTURE_BRIDGE",bridge_path,sizeof(bridge_path)))return false;
    logger=host->log;
    bridge=LoadLibraryA(bridge_path);
    static const unsigned short ntname[]={'n','t','d','l','l','.','d','l','l',0};
    HANDLE nt=GetModuleHandleW(ntname);
    Query query=(Query)GetProcAddress(nt,"NtQueryVirtualMemory");
    unix_call=(UnixCall)GetProcAddress(nt,"__wine_unix_call");
    if(!bridge||!query||!unix_call||query((HANDLE)(intptr_t)-1,bridge,1000,&unix_handle,8,NULL))goto fail;
    owned_base=VirtualAlloc((void *)(uintptr_t)CAP_BASE,65536,0x3000,4);
    cert=VirtualAlloc((void *)(uintptr_t)CAP_META,65536,0x3000,4);
    if(owned_base!=(void *)(uintptr_t)CAP_BASE||cert!=(void *)(uintptr_t)CAP_META)goto fail;
    stop_event=CreateEventA(NULL,1,0,NULL);
    request_event=event("request");ready_event=event("ready");done_event=event("done");
    if(!stop_event||!request_event||!ready_event||!done_event||!install_gate())goto fail;
    struct cap_args identity;
    identity.magic=CAP_MAGIC;identity.nonce[0]=1;identity.nonce[1]=0;
    identity.windows_pid=GetCurrentProcessId();
    const char *prefix="local.mhgu.capture.";unsigned pos=0;
    while(*prefix)identity.service[pos++]=*prefix++;
    identity.service[pos]=0;
    if(unix_call(unix_handle,4,&identity))goto fail;
    ((uint64_t *)cert)[8]=identity.host_pid;
    ((uint64_t *)cert)[9]=CAP_MAGIC;
    char number[16];unsigned n=0;DWORD pid=GetCurrentProcessId();
    do{number[n++]=(char)('0'+pid%10);pid/=10;}while(pid);
    for(unsigned i=0;i<n/2;++i){char c=number[i];number[i]=number[n-1-i];number[n-1-i]=c;}number[n]=0;
    SetEnvironmentVariableA("MHGU_PSS_SOURCE_PID",number);
    worker=CreateThread(NULL,0,run,NULL,0,NULL);
    if(!worker)goto fail;
    out->name="Cooperative snapshot runtime";out->shutdown=shutdown_module;
    if(logger)logger("[SnapshotRuntime] guest ReadFile gate installed; capture requires fresh certificate\n");
    return true;
fail:
    shutdown_module();return false;
}
