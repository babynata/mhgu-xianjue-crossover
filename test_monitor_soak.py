"""250-second own-process soak; three tiny captures and injected monitor failure."""
import json,os,subprocess,sys,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import capture_runtime as R
import session as S
directory=ROOT/'runs'/('monitor-soak-'+time.strftime('%Y%m%d-%H%M%S'));directory.mkdir()
identifier=uuid.uuid4().hex;job=S.new_job();backend=child=None
stop=S.checked(S.create_event(None,1,0,'Local\\MHGUFixtureStop-'+identifier))
log=(directory/'source.log').open('wb');result={'passed':False};samples=[]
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
        except (OSError,RuntimeError):pass
        if child.poll() is not None:raise RuntimeError('Source exited during enrollment')
        time.sleep(0.01)
    if not backend.source_handle:raise RuntimeError('Source enrollment failed')
    start=time.monotonic();stage=0;next_capture=(0,120,240)
    baseline=backend.helper_memory();peak=baseline
    while time.monotonic()-start<250:
        elapsed=time.monotonic()-start
        if child.poll() is not None:raise RuntimeError('Source stopped during soak')
        memory=backend.helper_memory();peak=max(peak,memory)
        if memory>256*R.MIB or memory-baseline>128*R.MIB:raise RuntimeError('Clone memory budget exceeded')
        if stage<len(next_capture) and elapsed>=next_capture[stage]:
            status,pid,token,ns=backend.capture()
            if status or backend.release(token):raise RuntimeError('Bounded capture failed')
            stage+=1
        samples.append({'seconds':elapsed,'clone_footprint':memory})
        R.write_json(directory/'progress.json',{'seconds':elapsed,'captures':stage,'clone_peak':peak,
            'source_running':child.poll() is None})
        time.sleep(1)
    before=R.read_owned(backend.source_handle,R.GUEST,8)
    backend.disable('Injected monitor failure after 250-second soak');time.sleep(0.05)
    result.update({'passed':child.poll() is None and before!=R.read_owned(backend.source_handle,R.GUEST,8)
        and backend.process.poll()==0 and backend.capture()[0]==8,
        'duration_seconds':time.monotonic()-start,'captures':stage,'clone_peak':peak,
        'source_alive_after_monitor_failure':child.poll() is None,'helper_exit_code':backend.process.poll(),
        'samples':samples,'metrics':backend.metrics})
    S.signal(stop);result['source_exit_code']=child.wait(timeout=3)
    result['passed']=result['passed'] and result['source_exit_code']==0
except BaseException as error:result['error']=repr(error)
finally:
    S.signal(stop)
    if child and child.poll() is None:
        try:child.wait(timeout=3)
        except subprocess.TimeoutExpired:child.terminate();child.wait(timeout=3)
    if backend:backend.close()
    S.close(job);S.close(stop);log.close()
    R.write_json(directory/'results.json',result)
    brief={k:v for k,v in result.items() if k not in ('samples','metrics')};print(json.dumps(brief))
raise SystemExit(0 if result['passed'] else 1)
