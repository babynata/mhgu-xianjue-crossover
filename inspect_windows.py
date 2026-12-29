import ctypes as C,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT));import session as S
def collect(game):
    class Entry(C.Structure):
        _fields_=[('size',C.c_uint32),('usage',C.c_uint32),('pid',C.c_uint32),('heap',C.c_size_t),
            ('module',C.c_uint32),('threads',C.c_uint32),('parent',C.c_uint32),('priority',C.c_long),
            ('flags',C.c_uint32),('name',C.c_wchar*260)]
    snap=S.api('CreateToolhelp32Snapshot',C.c_void_p,C.c_uint32,C.c_uint32)(2,0)
    first=S.api('Process32FirstW',C.c_int,C.c_void_p,C.POINTER(Entry));nxt=S.api('Process32NextW',C.c_int,C.c_void_p,C.POINTER(Entry))
    rows=[];e=Entry();e.size=C.sizeof(e)
    try:
        ok=first(snap,C.byref(e))
        while ok:
            rows.append({'pid':e.pid,'parent':e.parent,'name':e.name,'threads':e.threads});ok=nxt(snap,C.byref(e))
    finally:S.close(snap)
    owned={game}
    for _ in range(8):
        old=len(owned);owned.update(r['pid'] for r in rows if r['parent'] in owned)
        if len(owned)==old:break
    rows=[r for r in rows if r['pid'] in owned]
    open_process=S.api('OpenProcess',C.c_void_p,C.c_uint32,C.c_int,C.c_uint32)
    image_name=S.api('QueryFullProcessImageNameW',C.c_int,C.c_void_p,C.c_uint32,C.c_wchar_p,C.POINTER(C.c_uint32))
    for row in rows:
        h=open_process(0x1000,0,row['pid'])
        if h:
            try:
                path=C.create_unicode_buffer(32768);n=C.c_uint32(len(path))
                if image_name(h,0,path,C.byref(n)):row['image']=path.value
            finally:S.close(h)
    user=C.WinDLL('user32');callback=C.WINFUNCTYPE(C.c_int,C.c_void_p,C.c_ssize_t)
    user.EnumWindows.argtypes=[callback,C.c_ssize_t];user.EnumChildWindows.argtypes=[C.c_void_p,callback,C.c_ssize_t]
    user.GetWindowThreadProcessId.argtypes=[C.c_void_p,C.POINTER(C.c_uint32)]
    user.GetWindowTextW.argtypes=[C.c_void_p,C.c_wchar_p,C.c_int]
    windows=[]
    def text(w):
        b=C.create_unicode_buffer(1024);user.GetWindowTextW(w,b,len(b));return b.value
    @callback
    def visit(w,unused):
        pid=C.c_uint32();user.GetWindowThreadProcessId(w,C.byref(pid))
        if pid.value in owned:
            children=[]
            @callback
            def child(c,u):
                value=text(c)
                if value:children.append(value)
                return 1
            user.EnumChildWindows(w,child,0);windows.append({'pid':pid.value,'title':text(w),'children':children[:30]})
        return 1
    user.EnumWindows(visit,0)
    return {'processes':rows,'windows':windows,'read_only':True}

if __name__=='__main__':
    active=json.loads((ROOT/'active-session.json').read_text());out=collect(active['game_pid'])
    Path(active['directory'],'window-state.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(out,ensure_ascii=True))
