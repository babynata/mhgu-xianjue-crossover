/* PSS_CAPTURE_NONE for the calling x64 Wine process. No VA clone is created.
 * Required by CPython os.getppid(); fields come from actual process queries. */
IMPORT BOOL WINAPI GetProcessTimes(HANDLE,void *,void *,void *,void *);
IMPORT DWORD WINAPI GetPriorityClass(HANDLE);
IMPORT BOOL WINAPI QueryFullProcessImageNameW(HANDLE,DWORD,WCHAR *,DWORD *);
IMPORT HANDLE WINAPI GetModuleHandleW(const WCHAR *);
IMPORT void *WINAPI GetProcAddress(HANDLE,const char *);
struct basic_info {
    DWORD status;void *peb;uintptr_t affinity;long priority;uintptr_t pid,parent;
};
struct process_info {
    DWORD status;void *peb;uintptr_t affinity;long priority;DWORD pid,parent,flags;
    uint64_t created,exited,kernel,user;DWORD priority_class;
    uintptr_t peak_virtual,virtual_size;DWORD faults;
    uintptr_t peak_ws,ws,peak_paged,paged,peak_nonpaged,nonpaged,pagefile,peak_pagefile,private_usage;
    DWORD execute_flags;WCHAR image[260];
};
_Static_assert(sizeof(struct process_info)==704,"PSS_PROCESS_INFORMATION x64 layout");
_Static_assert(offsetof(struct process_info,parent)==32,"CPython parent PID offset");
_Static_assert(offsetof(struct process_info,execute_flags)==176,"VM counters layout");
static SRWLOCK metadata_lock=SRWLOCK_INIT;
static struct process_info metadata_info;
static uintptr_t metadata_live,metadata_serial=UINT64_C(0x5053534d00000001);
static DWORD capture_metadata(HANDLE process,HANDLE *out) {
    if(GetProcessId(process)!=GetCurrentProcessId())return ERROR_NOT_SUPPORTED;
    static const WCHAR ntname[]={'n','t','d','l','l','.','d','l','l',0};
    typedef long (WINAPI *NtQuery)(HANDLE,DWORD,void *,DWORD,DWORD *);
    NtQuery q=(NtQuery)GetProcAddress(GetModuleHandleW(ntname),"NtQueryInformationProcess");
    if(!q)return ERROR_NOT_SUPPORTED;
    struct basic_info basic;struct process_info info;memset(&info,0,sizeof(info));
    /* Native VM_COUNTERS_EX has exactly the layout of these 96 output bytes. */
    if(q(process,0,&basic,sizeof(basic),NULL) ||
       q(process,3,&info.peak_virtual,96,NULL) ||
       q(process,34,&info.execute_flags,4,NULL))return ERROR_NOT_SUPPORTED;
    info.status=basic.status;info.peb=basic.peb;info.affinity=basic.affinity;
    info.priority=basic.priority;info.pid=(DWORD)basic.pid;info.parent=(DWORD)basic.parent;
    if(!GetProcessTimes(process,&info.created,&info.exited,&info.kernel,&info.user))return GetLastError();
    info.priority_class=GetPriorityClass(process);if(!info.priority_class)return GetLastError();
    WCHAR path[1024];DWORD size=1024;
    if(!QueryFullProcessImageNameW(process,0,path,&size))return GetLastError();
    for(unsigned i=0;i<size&&i<259;++i)info.image[i]=path[i];
    /* This subset only accepts the executing, ordinary x64 Wine caller:
     * it is neither a protected Windows process, WOW64 nor a frozen task. */
    AcquireSRWLockExclusive(&metadata_lock);
    if(metadata_live){ReleaseSRWLockExclusive(&metadata_lock);return ERROR_BUSY;}
    metadata_info=info;metadata_live=metadata_serial++;*out=(HANDLE)metadata_live;
    ReleaseSRWLockExclusive(&metadata_lock);return ERROR_SUCCESS;
}
static DWORD query_metadata(HANDLE token,DWORD kind,void *buffer,DWORD size) {
    AcquireSRWLockShared(&metadata_lock);
    DWORD status=ERROR_INVALID_HANDLE;
    if(metadata_live==(uintptr_t)token && metadata_live) {
        status=kind?ERROR_NOT_FOUND:!buffer?ERROR_INVALID_PARAMETER:
            size<sizeof(metadata_info)?ERROR_BAD_LENGTH:ERROR_SUCCESS;
        if(!status)memcpy(buffer,&metadata_info,sizeof(metadata_info));
    }
    ReleaseSRWLockShared(&metadata_lock);return status;
}
static DWORD free_metadata(HANDLE owner,HANDLE token) {
    if(GetProcessId(owner)!=GetCurrentProcessId())return ERROR_NOT_SUPPORTED;
    AcquireSRWLockExclusive(&metadata_lock);
    DWORD status=ERROR_INVALID_HANDLE;
    if(metadata_live==(uintptr_t)token && metadata_live){metadata_live=0;status=0;}
    ReleaseSRWLockExclusive(&metadata_lock);return status;
}
