import ctypes as C
import json,os,struct,subprocess,sys,time,uuid,threading,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import capture_runtime as R
import session as S
import pss_server
directory=ROOT/'runs'/('capture-fixture-'+time.strftime('%Y%m%d-%H%M%S'));directory.mkdir()
identifier=uuid.uuid4().hex;job=S.new_job();backend=None;child=None
stop=S.checked(S.create_event(None,1,0,'Local\\MHGUFixtureStop-'+identifier))
server=None;server_thread=None;server_stop=threading.Event();reply_delay=threading.Event();delay_duration=0.15
log=(directory/'source.log').open('wb');result={'passed':False,'checks':[]}
def check(name,value):
    result['checks'].append({'name':name,'passed':bool(value)});assert value,name
try:
    backend=R.Backend(directory,identifier,job)
    env=os.environ.copy();env.update({'MHGU_CAPTURE_SESSION':identifier,
        'MHGU_CAPTURE_REQUEST':str(directory/'source-request.bin'),
        'MHGU_CAPTURE_BRIDGE':str(ROOT/'unixcall-modules/x86_64-windows/capture_bridge.dll'),
        'MHGU_RUNTIME_DLL':str(ROOT/'engine_modules/SnapshotRuntime/SnapshotRuntime.dll'),
        'MHGU_FIXTURE_STOP':'Local\\MHGUFixtureStop-'+identifier})
    child=subprocess.Popen([str(ROOT/'capture_fixture.exe')],env=env,stdout=log,stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW);S.enroll_job(job,child)
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
        try:backend.enroll(child.pid);break
        except OSError:pass
        except RuntimeError:pass
        if child.poll() is not None:raise RuntimeError('Fixture exited '+str(child.returncode))
        time.sleep(0.01)
    check('cooperative_source_ready',bool(backend.source_handle))
    check('clone_self_report_valid',0<backend.helper_memory()<256*R.MIB)
    time.sleep(0.02)
    status,pid,token,ns=backend.capture();check('native_capture_succeeds',status==0 and token and pid!=child.pid)
    clone=S.checked(R.open_process(0x10|0x1000|1|0x100000,0,pid))
    try:
        before=R.read_owned(clone,R.GUEST,65536)
        source_before=R.read_owned(backend.source_handle,R.GUEST,65536)
        time.sleep(0.025)
        check('clone_bytes_stable',before==R.read_owned(clone,R.GUEST,65536))
        check('source_writers_resumed',source_before!=R.read_owned(backend.source_handle,R.GUEST,65536))
        check('source_diverges_from_clone',before!=R.read_owned(backend.source_handle,R.GUEST,65536))
        check('single_live_snapshot_enforced',backend.capture()[0]==170)
        terminate=S.api('TerminateProcess',C.c_int,C.c_void_p,C.c_uint32)
        check('owner_can_terminate_real_clone',terminate(clone,0) and S.wait(clone,1000)==0)
        check('terminated_clone_is_not_monitor_failure',0<backend.helper_memory()<256*R.MIB)
    finally:S.close(clone)
    check('free_succeeds',backend.release(token)==0)
    check('stale_token_rejected',backend.release(token)==6)
    status,pid2,token2,ns=backend.capture()
    check('immediate_next_capture_admitted',status==0 and pid2!=pid)
    check('immediate_next_capture_freed',backend.release(token2)==0)
    deadline=time.monotonic()+5
    while not backend.helper_ready():
        if time.monotonic()>deadline:raise TimeoutError('Replacement clone readiness')
        time.sleep(0.01)
    check('next_snapshot_uses_new_process',backend.process.pid!=pid)
    cookie=secrets.randbits(63) or 1
    server=pss_server.Server(identifier,cookie,backend,test_pid=os.getpid())
    def serve():
        while not server_stop.is_set():
            server.poll()
            if server.replied and delay_duration:
                reply_delay.set();time.sleep(delay_duration);reply_delay.clear()
            time.sleep(0.001)
    server_thread=threading.Thread(target=serve);server_thread.start()
    os.environ.update({'MHGU_PSS_SHIM':'backend','MHGU_PSS_PIPE':server.name,
        'MHGU_PSS_SOURCE_PID':str(child.pid),'MHGU_PSS_COOKIE':'%016x'%cookie,
        'MHGU_PSS_SHIM_LOG':str(directory/'pss.log')})
    set_dir=S.api('SetDllDirectoryW',C.c_int,C.c_wchar_p);S.checked(set_dir(str(ROOT/'lookup-stage')))
    real=C.WinDLL(str(ROOT/'lookup-stage/mhgu_version_real.dll'))
    shim=C.WinDLL(str(ROOT/'lookup-stage/version.dll'))
    kernel=C.WinDLL('kernel32')
    basic=(C.c_uint64*6)();nt=C.WinDLL('ntdll')
    nt.NtQueryInformationProcess.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.c_void_p]
    check('parent_query_native',nt.NtQueryInformationProcess(C.c_void_p(-1),0,basic,C.sizeof(basic),None)==0)
    check('cpython_getppid_works',os.getppid()==basic[5])
    capture=kernel.PssCaptureSnapshot;capture.restype=C.c_uint32
    capture.argtypes=[C.c_void_p,C.c_uint32,C.c_uint32,C.POINTER(C.c_void_p)]
    query=kernel.PssQuerySnapshot;query.restype=C.c_uint32
    query.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32]
    release=kernel.PssFreeSnapshot;release.restype=C.c_uint32;release.argtypes=[C.c_void_p,C.c_void_p]
    snapshot=C.c_void_p()
    check('pss_capture_success',capture(backend.source_handle,1,0,C.byref(snapshot))==0 and snapshot.value)
    borrowed=C.c_void_p()
    check('pss_query_returns_real_clone_handle',query(snapshot,1,C.byref(borrowed),8)==0 and borrowed.value)
    data=R.read_owned(borrowed.value,R.GUEST,65536);time.sleep(0.02)
    check('pss_clone_stable',data==R.read_owned(borrowed.value,R.GUEST,65536))
    check('busy_pipe_window_exercised',reply_delay.is_set())
    check('pss_free_success',release(C.c_void_p(-1),snapshot)==0)
    check('busy_pipe_free_reaches_broker',any(r['operation']==2 and r['status']==0 for r in server.records))
    check('pss_query_rejects_freed_snapshot',query(snapshot,1,C.byref(borrowed),8)==6)
    delay_duration=0
    burst_pids=[];get_pid=S.api('GetProcessId',C.c_uint32,C.c_void_p)
    for index in range(5):
        snapshot=C.c_void_p();borrowed=C.c_void_p()
        check('rapid_capture_%d'%index,capture(backend.source_handle,1,0,C.byref(snapshot))==0)
        check('rapid_query_%d'%index,query(snapshot,1,C.byref(borrowed),8)==0)
        burst_pids.append(get_pid(borrowed))
        check('rapid_clone_terminate_%d'%index,terminate(borrowed,0) and S.wait(borrowed,1000)==0)
        check('rapid_free_%d'%index,release(C.c_void_p(-1),snapshot)==0)
    check('rapid_snapshots_have_distinct_processes',len(set(burst_pids))==5)
    result['burst_clone_pids']=burst_pids
    deadline=time.monotonic()+5
    while not(backend.current.ready() and backend.spare.ready()):
        if time.monotonic()>deadline:raise TimeoutError('Idle relay readiness')
        time.sleep(0.01)
    memory=backend.helper_memory();native=R.Native();a=R.Args()
    a.magic=R.MAGIC;a.nonce[0]=1;a.windows_pid=os.getpid();a.service=b'local.mhgu.capture.budget'
    check('controller_self_measurement',native.invoke(4,a)==0)
    result['idle_auxiliary_bytes']={'controller':a.self_footprint,'helpers':memory,'total':a.self_footprint+memory}
    check('combined_auxiliary_budget',a.self_footprint+memory<=256*R.MIB)
    m=R.MBI();S.checked(R.query(backend.spare.read_handle,R.GUEST,C.byref(m),C.sizeof(m)))
    check('idle_relay_has_no_guest_snapshot',m.state!=0x1000 and m.size>=R.WINDOW)
    result['rpc']=server.records
    counter=R.read_owned(backend.source_handle,R.GUEST,65536)
    backend.disable('Injected telemetry failure')
    time.sleep(0.025)
    check('guard_failure_keeps_source_alive',child.poll() is None)
    check('guard_failure_keeps_source_running',counter!=R.read_owned(backend.source_handle,R.GUEST,65536))
    check('guard_failure_stops_only_clone',backend.process.poll()==0)
    check('guard_failure_rejects_capture',backend.capture()[0]==8)
    result['metrics']=backend.metrics
    S.signal(stop);check('source_clean_exit',child.wait(timeout=3)==0)
    result['passed']=True
except BaseException as error:result['error']=repr(error)
finally:
    server_stop.set()
    if server_thread:server_thread.join(timeout=2)
    if server:server.close()
    S.signal(stop)
    if child and child.poll() is None:
        try:child.wait(timeout=3)
        except subprocess.TimeoutExpired:child.terminate();child.wait(timeout=3)
    if backend:backend.close()
    S.close(job);S.close(stop);log.close()
    R.write_json(directory/'results.json',result);print(json.dumps(result),flush=True)
raise SystemExit(0 if result['passed'] else 1)
