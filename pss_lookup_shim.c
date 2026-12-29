/* Process-local missing-symbol adapter. Probe mode never returns a snapshot. */
#include <stdint.h>
#include <stddef.h>
#include "pss_backend.c"
#include "pss_metadata.c"
typedef void *HANDLE;
typedef unsigned long DWORD;
#define IMPORT __declspec(dllimport)
IMPORT HANDLE __stdcall GetModuleHandleW(const unsigned short *);
IMPORT void *__stdcall GetProcAddress(HANDLE,const char *);
IMPORT DWORD __stdcall GetEnvironmentVariableA(const char *,char *,DWORD);
IMPORT int __stdcall VirtualProtect(void *,size_t,DWORD,DWORD *);
IMPORT HANDLE __stdcall CreateFileA(const char *,DWORD,DWORD,void *,DWORD,DWORD,HANDLE);
IMPORT int __stdcall WriteFile(HANDLE,const void *,DWORD,DWORD *,void *);
IMPORT int __stdcall CloseHandle(HANDLE);
IMPORT void __stdcall SetLastError(DWORD);
struct ansi { unsigned short length,capacity; char *text; };
typedef long (__stdcall *Lookup)(HANDLE,struct ansi *,DWORD,void **);
static Lookup original;
static uintptr_t *slots[8],previous[8];
static unsigned slot_count;
static HANDLE kernel32, kernelbase, logfile;
static unsigned lines;
static char mode[16],path[1024];
static int configured;
static int profile_enabled;
static uint64_t read_calls,read_bytes,read_ms,read_max_ms,snapshot_start;
static int __stdcall profiled_read(HANDLE process,const void *address,void *buffer,SIZE_T size,SIZE_T *received){
    uint64_t start=GetTickCount64();
    int result=ReadProcessMemory(process,address,buffer,size,received);
    DWORD error=GetLastError();uint64_t elapsed=GetTickCount64()-start;
    __atomic_fetch_add(&read_calls,1,__ATOMIC_RELAXED);
    if(result)__atomic_fetch_add(&read_bytes,received?*received:size,__ATOMIC_RELAXED);
    __atomic_fetch_add(&read_ms,elapsed,__ATOMIC_RELAXED);
    uint64_t prior=__atomic_load_n(&read_max_ms,__ATOMIC_RELAXED);
    while(prior<elapsed&&!__atomic_compare_exchange_n(&read_max_ms,&prior,elapsed,0,__ATOMIC_RELAXED,__ATOMIC_RELAXED)){}
    SetLastError(error);return result;
}
static size_t length(const char *s){size_t n=0;while(s[n])++n;return n;}
static int same(const char *a,const char *b){while(*a&&*a==*b){++a;++b;}return *a==*b;}
static void logline(const char *s){
    if(logfile && logfile!=(HANDLE)(intptr_t)-1 && lines++<256){DWORD n=0;WriteFile(logfile,s,(DWORD)length(s),&n,NULL);}
}
static int configure(void) {
    char p[256],pid[16],cookie[17];WCHAR wide[256];
    DWORD n=GetEnvironmentVariableA("MHGU_PSS_PIPE",p,sizeof(p));
    if(!n||n>=sizeof(p)||!GetEnvironmentVariableA("MHGU_PSS_SOURCE_PID",pid,sizeof(pid))||
        !GetEnvironmentVariableA("MHGU_PSS_COOKIE",cookie,sizeof(cookie)))return 0;
    for(unsigned i=0;i<=n;++i)wide[i]=(unsigned char)p[i];
    DWORD source=0;uint64_t value=0;
    for(unsigned i=0;pid[i];++i){if(i>=10||pid[i]<'0'||pid[i]>'9')return 0;source=source*10+pid[i]-'0';}
    for(unsigned i=0;i<16;++i){
        unsigned digit=(unsigned char)cookie[i];
        if(digit>='0'&&digit<='9')digit-='0';else if(digit>='a'&&digit<='f')digit-=('a'-10);else return 0;
        value=(value<<4)|digit;
    }
    if(cookie[16])return 0;
    return PssTestConfigureBrokerW(wide,source,value)==0;
}
static void logstatus(const char *prefix,uint64_t status) {
    char b[80],digits[24];unsigned n=0,count=0;
    while(*prefix&&n<40)b[n++]=*prefix++;
    do{digits[count++]=(char)('0'+status%10);status/=10;}while(status);
    while(count)b[n++]=digits[--count];b[n++]='\n';b[n]=0;logline(b);
}
static DWORD __stdcall capture(HANDLE process,DWORD flags,DWORD context,HANDLE *out){
    if(!out)return 87;*out=NULL;
    if(!flags&&!context){DWORD result=capture_metadata(process,out);logstatus("metadata:",result);return result;}
    if(same(mode,"backend")){
        if(!configured)configured=configure();
        DWORD result=configured?PssCaptureSnapshot(process,flags,context,out):21;
        if(!result&&profile_enabled){
            __atomic_store_n(&read_calls,0,__ATOMIC_RELAXED);__atomic_store_n(&read_bytes,0,__ATOMIC_RELAXED);
            __atomic_store_n(&read_ms,0,__ATOMIC_RELAXED);__atomic_store_n(&read_max_ms,0,__ATOMIC_RELAXED);
            snapshot_start=GetTickCount64();
        }
        logstatus("capture:",result);return result;
    }
    logline("capture:not_ready\n");return flags==1&&!context?21:50;
}
static DWORD __stdcall query(HANDLE snapshot,DWORD kind,void *buffer,DWORD size){
    DWORD meta=query_metadata(snapshot,kind,buffer,size);
    if(meta!=ERROR_INVALID_HANDLE){logstatus("metadata_query:",meta);return meta;}
    DWORD status=configured?PssQuerySnapshot(snapshot,kind,buffer,size):6;logstatus("query:",status);return status;
}
static DWORD __stdcall release(HANDLE process,HANDLE snapshot){
    DWORD meta=free_metadata(process,snapshot);
    if(meta!=ERROR_INVALID_HANDLE){logstatus("metadata_free:",meta);return meta;}
    if(profile_enabled&&snapshot_start){
        logstatus("profile:snapshot_lifetime_ms:",GetTickCount64()-snapshot_start);
        logstatus("profile:dynamic_read_calls:",__atomic_load_n(&read_calls,__ATOMIC_RELAXED));
        logstatus("profile:dynamic_read_bytes:",__atomic_load_n(&read_bytes,__ATOMIC_RELAXED));
        logstatus("profile:dynamic_read_total_ms:",__atomic_load_n(&read_ms,__ATOMIC_RELAXED));
        logstatus("profile:dynamic_read_max_ms:",__atomic_load_n(&read_max_ms,__ATOMIC_RELAXED));snapshot_start=0;
    }
    DWORD status=configured?PssFreeSnapshot(process,snapshot):6;logstatus("free:",status);return status;
}
static int named(struct ansi *name,const char *s){
    if(!name || !name->text || name->length!=length(s))return 0;
    for(unsigned i=0;i<name->length;++i)if(name->text[i]!=s[i])return 0;
    return 1;
}
static long __stdcall resolve(HANDLE module,struct ansi *name,DWORD ordinal,void **out){
    if((module==kernel32 || module==kernelbase) && name && out){
        if(named(name,"PssCaptureSnapshot")){*out=(void *)capture;logline("resolve:PssCaptureSnapshot\n");return 0;}
        if(named(name,"PssQuerySnapshot")){*out=(void *)query;logline("resolve:PssQuerySnapshot\n");return 0;}
        if(named(name,"PssFreeSnapshot")){*out=(void *)release;logline("resolve:PssFreeSnapshot\n");return 0;}
        if(profile_enabled&&named(name,"ReadProcessMemory")){*out=(void *)profiled_read;logline("resolve:profiled_ReadProcessMemory\n");return 0;}
    }
    return original(module,name,ordinal,out);
}
static int install(void){
    static const unsigned short k32[]={'k','e','r','n','e','l','3','2','.','d','l','l',0};
    static const unsigned short kb[]={'k','e','r','n','e','l','b','a','s','e','.','d','l','l',0};
    static const unsigned short nt[]={'n','t','d','l','l','.','d','l','l',0};
    kernel32=GetModuleHandleW(k32);
    kernelbase=GetModuleHandleW(kb);
    Lookup expected=(Lookup)GetProcAddress(GetModuleHandleW(nt),"LdrGetProcedureAddress");
    if(!kernel32 || !kernelbase || !expected)return 0;
    HANDLE modules[2]={kernel32,kernelbase};
    for(unsigned module_index=0;module_index<2;++module_index){
    unsigned char *base=modules[module_index];
    uint32_t pe=*(uint32_t *)(base+0x3c);
    uint32_t *descriptor=(uint32_t *)(base+*(uint32_t *)(base+pe+24+120));
    for(;descriptor[3];descriptor+=5){
        if(!descriptor[0])continue;
        uint64_t *names=(uint64_t *)(base+descriptor[0]);
        uintptr_t *addresses=(uintptr_t *)(base+descriptor[4]);
        for(unsigned i=0;names[i];++i){
            if(names[i]>>63)continue;
            const char *name=(const char *)(base+names[i]+2);
            if(same(name,"LdrGetProcedureAddress") && addresses[i]==(uintptr_t)expected){
                DWORD old=0,unused=0;
                if(!VirtualProtect(addresses+i,sizeof(uintptr_t),4,&old))return 0;
                original=expected;uintptr_t *slot=addresses+i;
                slots[slot_count]=slot;previous[slot_count++]=*slot;
                __atomic_store_n(slot,(uintptr_t)resolve,__ATOMIC_SEQ_CST);
                VirtualProtect(slot,sizeof(uintptr_t),old,&unused);
                break;
            }
        }
    }
    }
    /* The bundled Python runtime also has static PSS imports. Wine creates
     * unimplemented thunks for these; dynamic-lookup adaptation alone misses them. */
    static const unsigned short pyname[]={'p','y','t','h','o','n','3','1','2','.','d','l','l',0};
    unsigned char *py=GetModuleHandleW(pyname);
    if(py){
        uint32_t pe=*(uint32_t *)(py+0x3c);
        uint32_t *d=(void *)(py+*(uint32_t *)(py+pe+24+120));
        for(;d[3];d+=5){
            const char *dll=(char *)(py+d[3]);
            if(!same(dll,"KERNEL32.dll")&&!same(dll,"kernel32.dll")&&!same(dll,"KERNELBASE.dll"))continue;
            if(!d[0])continue;
            uint64_t *names=(void *)(py+d[0]);uintptr_t *addresses=(void *)(py+d[4]);
            for(unsigned i=0;names[i];++i){
                if(names[i]>>63)continue;
                const char *name=(char *)(py+names[i]+2);uintptr_t replacement=0;
                if(same(name,"PssCaptureSnapshot"))replacement=(uintptr_t)capture;
                if(same(name,"PssQuerySnapshot"))replacement=(uintptr_t)query;
                if(same(name,"PssFreeSnapshot"))replacement=(uintptr_t)release;
                if(!replacement||slot_count>=8)continue;
                DWORD old=0,unused=0;uintptr_t *slot=addresses+i;
                if(!VirtualProtect(slot,sizeof(uintptr_t),4,&old))return 0;
                slots[slot_count]=slot;previous[slot_count++]=*slot;
                __atomic_store_n(slot,replacement,__ATOMIC_SEQ_CST);
                VirtualProtect(slot,sizeof(uintptr_t),old,&unused);logline("static:PSS adapted\n");
            }
        }
    }
    return slot_count>0;
}
int __stdcall DllMain(HANDLE self,DWORD reason,void *reserved){
    (void)self;
    if(reason==1){
        char profile[4];profile_enabled=GetEnvironmentVariableA("MHGU_PSS_PROFILE",profile,sizeof(profile))==1&&profile[0]=='1';
        if(!GetEnvironmentVariableA("MHGU_PSS_SHIM",mode,sizeof(mode)) || (!same(mode,"probe")&&!same(mode,"backend")))return 1;
        DWORD n=GetEnvironmentVariableA("MHGU_PSS_SHIM_LOG",path,sizeof(path));
        if(n>3 && n<sizeof(path) && path[1]==':')logfile=CreateFileA(path,0x40000000,3,NULL,2,128,NULL);
        logline(install()?"shim:installed\n":"shim:not_installed\n");
    }else if(reason==0){
        for(unsigned i=0;!reserved && i<slot_count;++i){
        uintptr_t *slot=slots[i];
        if(slot){
            DWORD old=0,unused=0;
            if(VirtualProtect(slot,sizeof(uintptr_t),4,&old)){
                __atomic_store_n(slot,previous[i],__ATOMIC_SEQ_CST);
                VirtualProtect(slot,sizeof(uintptr_t),old,&unused);
            }
        }
        }
        if(logfile && logfile!=(HANDLE)(intptr_t)-1)CloseHandle(logfile);
    }
    return 1;
}
