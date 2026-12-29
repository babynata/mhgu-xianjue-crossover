import ctypes as C
import json
import os
from pathlib import Path
import time
import sys
ROOT=Path(__file__).resolve().parent
stage=ROOT/'lookup-stage'
log=ROOT/('lookup-%d.log'%os.getpid())
os.environ['MHGU_PSS_SHIM']='probe';os.environ['MHGU_PSS_SHIM_LOG']=str(log)
os.environ['MHGU_PSS_PROFILE']='1'
k=C.WinDLL('kernel32',use_last_error=True)
def read_behavior(fn):
    fn.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t)];fn.restype=C.c_int
    value=C.c_uint64(0x1020304050607080);out=C.c_uint64();n=C.c_size_t()
    C.set_last_error(1234)
    ok=fn(C.c_void_p(-1),C.byref(value),C.byref(out),8,C.byref(n))
    success=[ok,n.value,out.value,C.get_last_error()]
    C.set_last_error(1234);n.value=0
    ok=fn(C.c_void_p(-1),C.c_void_p(1),C.byref(out),8,C.byref(n))
    return [success,[ok,n.value,C.get_last_error()]]
read_before=read_behavior(k.ReadProcessMemory)
try:k.PssCaptureSnapshot;before=True
except AttributeError:before=False
k.SetDllDirectoryW.argtypes=[C.c_wchar_p];k.SetDllDirectoryW.restype=C.c_int
if not k.SetDllDirectoryW(str(stage)):raise C.WinError(C.get_last_error())
real=C.WinDLL(str(stage/'mhgu_version_real.dll'))
proxy=C.WinDLL(str(stage/'version.dll'))
capture=k.PssCaptureSnapshot;capture.restype=C.c_uint32
capture.argtypes=[C.c_void_p,C.c_uint32,C.c_uint32,C.POINTER(C.c_void_p)]
handle=C.c_void_p(0x1234)
status=capture(C.c_void_p(-1),1,0,C.byref(handle))
getpid=k.GetCurrentProcessId;getpid.restype=C.c_uint32
if '--profile-only' in sys.argv:
    read_after=read_behavior(C.WinDLL('kernel32',use_last_error=True).ReadProcessMemory)
    report={'read_result_bytes_and_error_preserved':read_before==read_after,
        'profile_lookup_observed':'resolve:profiled_ReadProcessMemory' in log.read_text(),
        'scope':'dynamic ReadProcessMemory only; no forwarding assertion'}
    report['passed']=all(report[k] for k in ('read_result_bytes_and_error_preserved','profile_lookup_observed'))
    (ROOT/'read-profile-test.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report));raise SystemExit(0 if report['passed'] else 1)
proxy.GetFileVersionInfoSizeW.argtypes=[C.c_wchar_p,C.POINTER(C.c_uint32)];proxy.GetFileVersionInfoSizeW.restype=C.c_uint32
unused=C.c_uint32();forward_status=proxy.GetFileVersionInfoSizeW(r'C:\windows\system32\kernel32.dll',C.byref(unused))
report={'before_export_present':before,'capture_status':status,'output_cleared':handle.value is None,
        'normal_getpid_unchanged':getpid()==os.getpid(),'forward_status':forward_status,
        'shim_log':str(log),'passed':status==21 and handle.value is None and getpid()==os.getpid() and forward_status>0}
read_after=read_behavior(C.WinDLL('kernel32',use_last_error=True).ReadProcessMemory)
report['profile_read_behavior_preserved']=read_before==read_after
report['profile_lookup_observed']='resolve:profiled_ReadProcessMemory' in log.read_text()
report['passed']=report['passed'] and report['profile_read_behavior_preserved'] and report['profile_lookup_observed']
(ROOT/'lookup-test.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
raise SystemExit(0 if report['passed'] else 1)
