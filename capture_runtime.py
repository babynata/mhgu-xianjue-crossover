"""Cooperative, single-clone guest-window backend. Windows controller/helper only."""
import ctypes as C
import json, os, secrets, struct, subprocess, sys, time, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import session as S
MAGIC=0x4d48475543415031
GUEST=0x10000000000;WINDOW=0x100000000;META=0x40100000000
MIB=1048576
class MappingChanged(RuntimeError):pass
class Region(C.Structure):
    _fields_=[('address',C.c_uint64),('size',C.c_uint64)]
class Args(C.Structure):
    _fields_=[('magic',C.c_uint64),('nonce',C.c_uint64*2),('windows_pid',C.c_uint64),
        ('expected_host_pid',C.c_uint64),('service',C.c_char*128),
        ('count',C.c_uint32),('ready',C.c_uint32),('reason',C.c_uint32),('mapped',C.c_uint32),
        ('host_pid',C.c_uint64),('peer_pid',C.c_uint64),('self_footprint',C.c_uint64),
        ('peer_footprint',C.c_uint64),('elapsed_ms',C.c_double),('regions',Region*128)]
class MBI(C.Structure):
    _fields_=[('base',C.c_void_p),('allocation_base',C.c_void_p),('allocation_protect',C.c_uint32),
        ('pad',C.c_uint32),('size',C.c_size_t),('state',C.c_uint32),('protect',C.c_uint32),('kind',C.c_uint32)]
alloc=S.api('VirtualAlloc',C.c_void_p,C.c_void_p,C.c_size_t,C.c_uint32,C.c_uint32)
free=S.api('VirtualFree',C.c_int,C.c_void_p,C.c_size_t,C.c_uint32)
query=S.api('VirtualQueryEx',C.c_size_t,C.c_void_p,C.c_void_p,C.POINTER(MBI),C.c_size_t)
open_process=S.api('OpenProcess',C.c_void_p,C.c_uint32,C.c_int,C.c_uint32)
rpm=S.api('ReadProcessMemory',C.c_int,C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t))
reset_event=S.api('ResetEvent',C.c_int,C.c_void_p)
ticks=S.api('GetTickCount64',C.c_uint64)
wait_many=S.api('WaitForMultipleObjects',C.c_uint32,C.c_uint32,C.POINTER(C.c_void_p),C.c_int,C.c_uint32)
def write_json(p,v):p.write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
def read_owned(h,address,size):
    b=C.create_string_buffer(size);n=C.c_size_t()
    S.checked(rpm(h,address,b,size,C.byref(n)))
    if n.value!=size:raise RuntimeError('Partial owned-region read')
    return b.raw
def trigger_registry(h):
    # Exact original 0.24.1 EXE is hash-checked by the caller; read-only symbols.
    basic=(C.c_uint64*6)();nt=C.WinDLL('ntdll')
    nt.NtQueryInformationProcess.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.c_void_p]
    if nt.NtQueryInformationProcess(h,0,basic,C.sizeof(basic),None):raise RuntimeError('PEB query failed')
    base=struct.unpack('<Q',read_owned(h,basic[1]+16,8))[0]
    expected=bytes.fromhex('448b3d0a96a7004c8d351396a700')
    if read_owned(h,base+0x14adf,len(expected))!=expected:raise RuntimeError('Registry code signature mismatch')
    count=struct.unpack('<I',read_owned(h,base+0xa8e0f0,4))[0]
    if count>8192:raise RuntimeError('Unexpected registry count')
    slots=read_owned(h,base+0xa8e100,count*16);rows=[]
    for i in range(count):
        name,fn=struct.unpack_from('<QQ',slots,i*16)
        try:text=read_owned(h,name,16).split(b'\0',1)[0].decode('ascii','replace')
        except OSError:continue
        if 'xianjue' in text.lower():rows.append({'name':text,'function':hex(fn),'hle_address':hex(0x3000000+16*i)})
    return {'hle_count':count,'xianjue_handlers':rows,'read_only':True}
def args_from(data):
    a=Args();a.magic=MAGIC;a.nonce[:]=data['nonce'];a.windows_pid=data['windows_pid']
    a.expected_host_pid=data['host_pid'];a.service=data['service'].encode('ascii')
    a.count=len(data['regions'])
    for i,r in enumerate(data['regions']):a.regions[i].address,a.regions[i].size=r
    return a
class Native:
    def __init__(self):
        self.dll=C.WinDLL(str(ROOT/'unixcall-modules/x86_64-windows/capture_bridge.dll'))
        nt=C.WinDLL('ntdll');q=nt.NtQueryVirtualMemory
        q.restype,q.argtypes=C.c_uint32,[C.c_void_p,C.c_void_p,C.c_int,C.c_void_p,C.c_size_t,C.c_void_p]
        h=C.c_uint64()
        status=q(C.c_void_p(-1),self.dll._handle,1000,C.byref(h),8,None)
        if status:raise RuntimeError('Capture native module unavailable: '+hex(status))
        self.handle=h.value;self.call=getattr(nt,'__wine_unix_call')
        self.call.restype,self.call.argtypes=C.c_uint32,[C.c_uint64,C.c_uint,C.c_void_p]
    def invoke(self,op,a):return self.call(self.handle,op,C.byref(a))
def events(identifier,names):
    return {n:S.checked(S.create_event(None,0,0,'Local\\MHGUCapture-'+identifier+'-'+n)) for n in names}
def helper(identifier,directory):
    e=events(identifier,('prepare','prepared','capture','captured','release','released','stop'))
    wake_handles=(C.c_void_p*4)(e['stop'],e['prepare'],e['capture'],e['release'])
    native=Native();a=Args();reserved=False;expires=0;live=False
    metadata=S.checked(alloc(META,65536,0x3000,4))
    if metadata!=META:raise RuntimeError('Helper metadata address collision')
    report=(C.c_uint64*8).from_address(META);serial=0;next_report=0
    def discard():
        nonlocal reserved,live,expires
        native.invoke(3,a)
        if reserved:S.checked(free(GUEST,0,0x8000));reserved=False
        live=False;expires=0
    try:
        identity=Args();identity.magic=MAGIC;identity.nonce[0]=1;identity.windows_pid=os.getpid()
        identity.service=b'local.mhgu.capture.identity'
        if native.invoke(4,identity):raise RuntimeError('Helper identity unavailable')
        def publish():
            nonlocal serial
            if native.invoke(4,identity):raise RuntimeError('Self footprint unavailable')
            serial+=2;report[3]=serial-1
            report[0]=MAGIC;report[1]=os.getpid();report[2]=identity.host_pid
            report[4]=identity.self_footprint;report[5]=ticks();report[6]=int(live)
            report[7]=serial;report[3]=serial
        publish()
        write_json(directory/'helper-ready.json',{'pid':os.getpid(),'host_pid':identity.host_pid})
        while True:
            if time.monotonic()>=next_report:
                publish();next_report=time.monotonic()+0.25
            until=min(next_report,expires) if live else next_report
            wake=wait_many(4,wake_handles,0,max(1,min(250,int((until-time.monotonic())*1000))))
            if wake==0:break
            if wake==0xffffffff:raise C.WinError(C.get_last_error())
            if live and time.monotonic()>=expires:discard()
            if wake==3:
                discard();S.signal(e['released'])
            if wake==1:
                result={'passed':False}
                try:
                    if live:raise RuntimeError('Single snapshot already live')
                    discard();data=json.loads((directory/'capture-request.json').read_text(encoding='utf-8'))
                    a=args_from(data)
                    if a.count>128 or sum(r[1] for r in data['regions'])>2048*MIB:raise ValueError('Logical budget')
                    address=alloc(GUEST,WINDOW,0x2000,1)
                    if address!=GUEST:raise RuntimeError('Guest-window reservation collision')
                    reserved=True
                    for start,size in data['regions']:
                        if alloc(start,size,0x1000,4)!=start:raise C.WinError(C.get_last_error())
                    status=native.invoke(0,a)
                    if status:raise RuntimeError('Capture receiver refused '+hex(status))
                    result={'passed':True,'host_pid':a.host_pid}
                except Exception as error:result['error']=repr(error);discard()
                write_json(directory/'helper-prepare.json',result);S.signal(e['prepared'])
            if wake==2:
                start=time.perf_counter();deadline=start+0.01
                while not a.ready and time.perf_counter()<deadline:
                    native.invoke(4,a)
                    if not a.ready:time.sleep(0.0005)
                status=native.invoke(2,a)
                result={'passed':status==0,'status':hex(status),'reason':a.reason,'mapped':a.mapped,
                    'diagnostic_start':hex(a.host_pid),'diagnostic_end':hex(a.peer_pid),
                    'native_ms':a.elapsed_ms,'self_footprint':a.self_footprint,'source_footprint':a.peer_footprint,
                    'elapsed_ms':(time.perf_counter()-start)*1000}
                if status:discard()
                else:live=True;expires=time.monotonic()+2
                write_json(directory/'helper-capture.json',result);S.signal(e['captured'])
    finally:
        discard()
        S.checked(free(metadata,0,0x8000))
        for h in e.values():S.close(h)
class Helper:
    def __init__(self,directory,job):
        self.directory=directory;directory.mkdir();self.identifier=uuid.uuid4().hex
        self.events=events(self.identifier,('prepare','prepared','capture','captured','release','released','stop'))
        self.log=(directory/'clone.log').open('wb');self.read_handle=None;self.host_pid=0
        self.process=subprocess.Popen([sys.executable,'-u',str(Path(__file__).resolve()),'_helper',self.identifier,str(directory)],
            stdout=self.log,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        S.enroll_job(job,self.process);self.started=time.monotonic()
    def ready(self):
        if self.process.poll() is not None:raise RuntimeError('Clone startup/process exited '+str(self.process.returncode))
        if self.read_handle:return True
        p=self.directory/'helper-ready.json'
        if not p.exists():
            if time.monotonic()-self.started>5:raise RuntimeError('Clone startup deadline exceeded')
            return False
        try:data=json.loads(p.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            if time.monotonic()-self.started>5:raise RuntimeError('Clone readiness record incomplete')
            return False
        if data['pid']!=self.process.pid:raise RuntimeError('Clone readiness identity mismatch')
        self.host_pid=data['host_pid']
        self.read_handle=S.checked(open_process(0x10|0x1000,0,self.process.pid));return True
    def memory(self):
        if not self.ready():return None
        for _ in range(3):
            q=struct.unpack('<8Q',read_owned(self.read_handle,META,64))
            if q[3]==q[7] and not q[3]&1:
                if q[0]!=MAGIC or q[1]!=self.process.pid or q[2]!=self.host_pid or not q[4]:
                    raise RuntimeError('Clone memory-report identity mismatch')
                age=ticks()-q[5]
                if not 0<=age<=1500:raise RuntimeError('Clone memory report expired')
                return q[4]
            time.sleep(0)
        raise RuntimeError('Clone memory report update did not settle')
    def exchange(self,request,response,timeout=0.5):
        S.checked(reset_event(self.events[response]));S.checked(S.signal(self.events[request]))
        if S.wait(self.events[response],int(timeout*1000))!=0:raise TimeoutError('Clone '+request+' timeout')
    def stop(self):
        if self.process.poll() is None:
            S.signal(self.events['stop'])
            try:self.process.wait(timeout=0.25)
            except subprocess.TimeoutExpired:self.process.terminate();self.process.wait(timeout=1)
        write_json(self.directory/'helper-exit.json',{'pid':self.process.pid,'exit_code':self.process.poll()})
    def dispose(self):
        if self.read_handle:S.close(self.read_handle);self.read_handle=None
        for h in self.events.values():S.close(h)
        self.events={}
        if self.log:self.log.close();self.log=None
class Backend:
    def __init__(self,directory,session,job):
        self.directory=directory;self.session=session;self.job=job
        self.events=events(session,('request','ready','done'))
        self.source_pid=0;self.source_handle=None;self.source_host_pid=0
        self.live=0;self.serial=0;self.last_capture=0;self.metrics=[]
        self.disabled_reason=None;self.helper_serial=0;self.current=None;self.spare=None
        self.current=self.new_helper();self.spare=self.new_helper()
        deadline=time.monotonic()+5
        while not(self.current.ready() and self.spare.ready()):
            if time.monotonic()>deadline:raise RuntimeError('Prewarm deadline exceeded')
            time.sleep(0.01)
    def new_helper(self):
        self.helper_serial+=1
        return Helper(self.directory/('clone-%03d'%self.helper_serial),self.job)
    @property
    def process(self):return self.current.process
    def helper_ready(self):return self.current.ready()
    def helper_memory(self):
        total=0
        for h in (self.current,self.spare):
            if not h:continue
            if h is self.current and self.live and h.process.poll() is not None:continue
            try:memory=h.memory()
            except OSError:
                if h is self.current and self.live:return None # owner may be terminating it now; no new capture is admitted
                raise
            if memory is None:return None
            total+=memory
        return total
    def enroll(self,pid):
        h=S.checked(open_process(0x10|0x1000|0x400,0,pid))
        try:
            host_pid,magic=struct.unpack('<QQ',read_owned(h,META+64,16))
            if magic!=MAGIC or not host_pid:raise RuntimeError('Source runtime not ready')
        except BaseException:S.close(h);raise
        self.source_pid,self.source_handle,self.source_host_pid=pid,h,host_pid
    def layout(self):
        regions=[];address=GUEST;total=0
        while address<GUEST+WINDOW:
            m=MBI();S.checked(query(self.source_handle,address,C.byref(m),C.sizeof(m)))
            start=m.base or 0;end=min(start+m.size,GUEST+WINDOW)
            if end<=address:raise RuntimeError('Invalid guest metadata')
            if m.state==0x1000 and m.protect&0xff not in (0,1) and not m.protect&0x100:
                if m.kind!=0x20000:raise RuntimeError('Guest mapping is not private')
                pos=max(start,GUEST)
                while pos<end:
                    size=min(64*MIB,end-pos);regions.append([pos,size]);total+=size;pos+=size
            address=end
        if not regions or len(regions)>128 or total>2048*MIB:raise RuntimeError('Guest mapping budget exceeded')
        return regions
    def exchange(self,request,response,timeout=0.5):
        self.current.exchange(request,response,timeout)
    def capture(self):
        if self.disabled_reason:return 8,0,0,0
        if self.live:return 170,0,0,0
        ready_deadline=time.monotonic()+1.2
        while not self.helper_ready():
            if time.monotonic()>=ready_deadline:raise TimeoutError('Replacement prewarm deadline')
            time.sleep(0.001)
        # A pre-freeze VirtualQueryEx walk may race a guest heap expansion.
        # Retry once only when a fresh walk proves the map actually changed.
        before=self.layout()
        try:return self._capture_once(before)
        except MappingChanged:
            after=self.layout()
            if after==before:raise
            return self._capture_once(after)
    def _capture_once(self,regions):
        if self.live:return 170,0,0,0
        # Wait for the previous cooperative I/O gate to acknowledge completion
        # before resetting its auto-reset events for a new capture.
        closed_deadline=time.monotonic()+0.15
        while struct.unpack('<Q',read_owned(self.source_handle,META+24,8))[0]:
            if time.monotonic()>=closed_deadline:raise TimeoutError('Previous I/O gate did not release')
            time.sleep(0.001)
        start=time.perf_counter_ns();data={'nonce':list(struct.unpack('<QQ',secrets.token_bytes(16))),
            'windows_pid':self.source_pid,'host_pid':self.source_host_pid,
            'service':'local.mhgu.capture.'+uuid.uuid4().hex,'regions':regions}
        write_json(self.current.directory/'capture-request.json',data)
        a=args_from(data);(self.directory/'source-request.bin').write_bytes(bytes(a))
        try:
            self.exchange('prepare','prepared')
            prep=json.loads((self.current.directory/'helper-prepare.json').read_text(encoding='utf-8'))
            if not prep['passed']:raise RuntimeError(prep)
            for n in ('ready','done'):S.checked(reset_event(self.events[n]))
            S.checked(S.signal(self.events['request']))
            if S.wait(self.events['ready'],100)!=0:raise TimeoutError('Guest I/O gate/port donation unavailable')
            self.exchange('capture','captured',0.1)
            result=json.loads((self.current.directory/'helper-capture.json').read_text(encoding='utf-8'))
            duration=time.perf_counter_ns()-start
            result['broker_ms']=duration/1e6;result['logical_bytes']=sum(r[1] for r in data['regions'])
            result['clone_pid']=self.process.pid
            self.metrics.append(result);write_json(self.directory/'capture-metrics.json',self.metrics)
            if not result['passed']:
                if result['reason']==8:raise MappingChanged(result)
                raise RuntimeError(result)
            self.serial+=1;self.live=self.serial;self.last_capture=time.monotonic()
            return 0,self.process.pid,self.live,duration
        except BaseException:
            try:self.exchange('release','released')
            except Exception:pass
            raise
        finally:S.signal(self.events['done'])
    def release(self,identifier):
        if identifier!=self.live or not self.live:return 6
        self.current.stop();self.current.dispose();self.live=0
        if not self.disabled_reason:
            self.current=self.spare;self.spare=self.new_helper()
        return 0
    def disable(self,reason):
        self.disabled_reason=reason
        if self.live:
            try:self.release(self.live)
            except Exception:self.live=0
        self.stop_helper()
    def stop_helper(self):
        for h in (self.current,self.spare):
            if h:h.stop()
    def dispose_helper(self):
        for h in (self.current,self.spare):
            if h:h.dispose()
    def close(self):
        self.stop_helper()
        if self.source_handle:S.close(self.source_handle)
        self.dispose_helper()
        for h in self.events.values():S.close(h)
if __name__=='__main__' and sys.argv[1:2]==['_helper']:
    helper(sys.argv[2],Path(sys.argv[3]))
