/* Own Windows executable: no game/mod access. Two synthetic writer threads. */
#include "engine_module_api.h"
#include "capture_abi.h"
typedef void *HANDLE;
typedef unsigned long DWORD;
#define IMPORT __declspec(dllimport)
IMPORT DWORD __stdcall GetEnvironmentVariableA(const char *,char *,DWORD);
IMPORT HANDLE __stdcall LoadLibraryA(const char *);
IMPORT void *__stdcall GetProcAddress(HANDLE,const char *);
IMPORT void *__stdcall VirtualAlloc(void *,size_t,DWORD,DWORD);
IMPORT HANDLE __stdcall CreateEventA(void *,int,int,const char *);
IMPORT HANDLE __stdcall CreateThread(void *,size_t,DWORD (__stdcall *)(void *),void *,DWORD,DWORD *);
IMPORT DWORD __stdcall WaitForSingleObject(HANDLE,DWORD);
IMPORT int __stdcall SetEvent(HANDLE);
IMPORT int __stdcall CloseHandle(HANDLE);
IMPORT HANDLE __stdcall CreateFileA(const char *,DWORD,DWORD,void *,DWORD,DWORD,HANDLE);
IMPORT int __stdcall ReadFile(HANDLE,void *,DWORD,DWORD *,void *);
IMPORT void __stdcall Sleep(DWORD);
IMPORT void __stdcall ExitProcess(DWORD);
static HANDLE stop;
static DWORD __stdcall writer(void *argument) {
    volatile uint64_t *p=(void *)(uintptr_t)(CAP_GUEST+(uintptr_t)argument*4096);
    while(WaitForSingleObject(stop,0)!=0){__atomic_add_fetch(p,1,__ATOMIC_SEQ_CST);Sleep(1);}
    return 0;
}
void __stdcall main_entry(void) {
    char path[1024],name[128];
    if(!GetEnvironmentVariableA("MHGU_CAPTURE_REQUEST",path,sizeof(path)))ExitProcess(2);
    HANDLE file=CreateFileA(path,0x80000000,3,NULL,3,128,NULL);
    if(file!=(HANDLE)(intptr_t)-1){char b;DWORD n;ReadFile(file,&b,1,&n,NULL);CloseHandle(file);}
    if(VirtualAlloc((void *)(uintptr_t)CAP_GUEST,CAP_WINDOW,0x2000,1)!=(void *)(uintptr_t)CAP_GUEST)ExitProcess(3);
    if(VirtualAlloc((void *)(uintptr_t)CAP_GUEST,65536,0x1000,4)!=(void *)(uintptr_t)CAP_GUEST)ExitProcess(4);
    if(!GetEnvironmentVariableA("MHGU_FIXTURE_STOP",name,sizeof(name)))ExitProcess(5);
    stop=CreateEventA(NULL,1,0,name);if(!stop)ExitProcess(6);
    if(!GetEnvironmentVariableA("MHGU_RUNTIME_DLL",path,sizeof(path)))ExitProcess(7);
    HANDLE dll=LoadLibraryA(path);if(!dll)ExitProcess(8);
    MhguEngineModuleEntry entry=(MhguEngineModuleEntry)GetProcAddress(dll,"mhgu_engine_module_entry");
    MhguHost host={1,NULL,NULL,NULL,"0.24.1"};MhguEngineModule module={0};
    if(!entry||!entry(&host,&module))ExitProcess(9);
    HANDLE threads[2]={CreateThread(NULL,0,writer,(void *)0,0,NULL),CreateThread(NULL,0,writer,(void *)1,0,NULL)};
    HANDLE end=CreateEventA(NULL,1,0,"Local\\MHGUFixtureNeverSignalled");
    for(unsigned i=0;i<3000 && WaitForSingleObject(stop,0)!=0;++i)WaitForSingleObject(end,100);
    SetEvent(stop);
    for(unsigned i=0;i<2;++i){WaitForSingleObject(threads[i],500);CloseHandle(threads[i]);}
    module.shutdown();CloseHandle(end);CloseHandle(stop);ExitProcess(0);
}
