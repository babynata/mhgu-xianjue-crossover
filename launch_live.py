"""Use Wine's real runas token elevation; never patch token/security queries."""
import ctypes as C,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import session as S
adv=C.WinDLL('advapi32',use_last_error=True)
adv.OpenProcessToken.argtypes=[C.c_void_p,C.c_uint32,C.POINTER(C.c_void_p)]
adv.GetTokenInformation.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.POINTER(C.c_uint32)]
token=C.c_void_p();S.checked(adv.OpenProcessToken(C.c_void_p(-1),8,C.byref(token)))
elevated=C.c_uint32();kind=C.c_uint32();n=C.c_uint32()
try:
    S.checked(adv.GetTokenInformation(token,20,C.byref(elevated),4,C.byref(n)))
    S.checked(adv.GetTokenInformation(token,18,C.byref(kind),4,C.byref(n)))
finally:S.close(token)
if elevated.value and kind.value==2:
    import runpy
    sys.argv=[str(ROOT/'run_live.py')]+sys.argv[1:]
    runpy.run_path(str(ROOT/'run_live.py'),run_name='__main__');raise SystemExit(0)
class Execute(C.Structure):
    _fields_=[('size',C.c_uint32),('mask',C.c_uint32),('window',C.c_void_p),
        ('verb',C.c_wchar_p),('file',C.c_wchar_p),('parameters',C.c_wchar_p),('directory',C.c_wchar_p),
        ('show',C.c_int),('instance',C.c_void_p),('idlist',C.c_void_p),('class_name',C.c_wchar_p),
        ('key',C.c_void_p),('hotkey',C.c_uint32),('icon',C.c_void_p),('process',C.c_void_p)]
e=Execute();e.size=C.sizeof(e);e.mask=0x140;e.verb='runas';e.file=sys.executable
e.parameters=subprocess.list2cmdline(['-u',str(Path(__file__).resolve())]+sys.argv[1:])
e.directory=str(ROOT);shell=C.WinDLL('shell32',use_last_error=True)
shell.ShellExecuteExW.argtypes=[C.POINTER(Execute)];shell.ShellExecuteExW.restype=C.c_int
S.checked(shell.ShellExecuteExW(C.byref(e)))
try:
    while S.wait(e.process,1000)==258:pass
    code=C.c_uint32();get_code=S.api('GetExitCodeProcess',C.c_int,C.c_void_p,C.POINTER(C.c_uint32))
    S.checked(get_code(e.process,C.byref(code)))
finally:S.close(e.process)
raise SystemExit(code.value)
