"""Nonblocking private RPC; validates cookie, enrolled source and caller image."""
import ctypes as C
import struct,time
import session as S
WIRE=struct.Struct('<IIIIQQ');MAGIC=0x53535043
open_process=S.api('OpenProcess',C.c_void_p,C.c_uint32,C.c_int,C.c_uint32)
image_name=S.api('QueryFullProcessImageNameW',C.c_int,C.c_void_p,C.c_uint32,C.c_wchar_p,C.POINTER(C.c_uint32))
class Server:
    def __init__(self,identifier,cookie,backend,allowed_images=(),test_pid=0):
        self.name='\\\\.\\pipe\\SnapshotPoc-'+identifier
        self.cookie,self.backend=cookie,backend
        self.allowed={str(p).casefold().replace('/','\\') for p in allowed_images};self.test_pid=test_pid
        self.handle=S.create_pipe(self.name,3|0x80000,0xf,1,128,128,100,None)
        if self.handle==C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
        self.connected=self.replied=False;self.deadline=0;self.records=[]
    def authorized(self,pid):
        if pid==self.test_pid and self.test_pid:return True
        h=open_process(0x1000,0,pid)
        if not h:return False
        try:
            path=C.create_unicode_buffer(32768);n=C.c_uint32(len(path))
            return bool(image_name(h,0,path,C.byref(n))) and path.value.casefold().replace('/','\\') in self.allowed
        finally:S.close(h)
    def poll(self):
        if self.replied:
            available=C.c_uint32();received=False
            connected=S.peek(self.handle,None,0,None,C.byref(available),None)
            if connected and available.value:
                ack=C.create_string_buffer(1);n=C.c_uint32()
                received=bool(S.read(self.handle,ack,1,C.byref(n),None)) and n.value==1 and ack.raw==b'\xa5'
            if received or not connected or time.monotonic()>=self.deadline:
                S.disconnect_pipe(self.handle);self.connected=self.replied=False
            return
        if not self.connected:
            ok=S.connect_pipe(self.handle,None);error=C.get_last_error()
            if ok or error==535:self.connected=True;self.deadline=time.monotonic()+0.15
            elif error==536:return
            elif error==232:S.disconnect_pipe(self.handle);return
            else:raise C.WinError(error)
        buf=C.create_string_buffer(WIRE.size);n=C.c_uint32()
        if not S.read(self.handle,buf,WIRE.size,C.byref(n),None):
            if C.get_last_error()==232 and time.monotonic()<self.deadline:return
            S.disconnect_pipe(self.handle);self.connected=False;return
        status,pid,identifier,duration=87,0,0,0;client=C.c_uint32();error=None
        if S.client_pid(self.handle,C.byref(client)) and n.value==WIRE.size:
            magic,version,op,source,token,cookie=WIRE.unpack(buf.raw)
            if magic!=MAGIC or version!=1 or source!=self.backend.source_pid:status=87
            elif cookie!=self.cookie or not self.authorized(client.value):status=5
            else:
                try:
                    if op==1:status,pid,identifier,duration=self.backend.capture()
                    elif op==2:status=self.backend.release(token)
                    else:status=50
                except Exception as exc:status=21;error=repr(exc)
            self.records.append({'client_pid':client.value,'operation':op,'status':status,'error':error,
                'monotonic':time.monotonic()})
            if len(self.records)>2048:del self.records[:1024]
        reply=WIRE.pack(MAGIC,status,pid,0,identifier,duration)
        S.write(self.handle,reply,len(reply),C.byref(n),None)
        self.replied=True;self.deadline=time.monotonic()+0.1
    def close(self):S.disconnect_pipe(self.handle);S.close(self.handle)
