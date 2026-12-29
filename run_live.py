"""Isolated real-game session. Original binaries/checks preserved; bounded COW subset."""
import ctypes as C
import hashlib,json,os,secrets,shutil,subprocess,sys,time,uuid,re
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import capture_runtime as R
import session as S
from pss_server import Server
from inspect_windows import collect as collect_windows
from vulkan_support import VulkanSession
GAME=ROOT/'game-copy';SMOKE='--smoke' in sys.argv
profile_path=ROOT/'performance-profile.json'
profile=json.loads(profile_path.read_text()) if profile_path.exists() else {}
OBSERVE='--observe-render' in sys.argv or profile.get('render_observe_enabled') is True
create_mutex=S.api('CreateMutexW',C.c_void_p,C.c_void_p,C.c_int,C.c_wchar_p)
singleton=S.checked(create_mutex(None,0,'Local\\MHGUXianjueCompatSingleSession'))
if C.get_last_error()==183:
    S.close(singleton);print('A compatibility test session is already running.');raise SystemExit(0)
directory=ROOT/'runs'/('live-'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]);directory.mkdir()
identifier=uuid.uuid4().hex;cookie=secrets.randbits(63) or 1
job=S.new_job();backend=server=child=vulkan=None;log=(directory/'game.log').open('wb')
result={'passed':False,'mode':'smoke' if SMOKE else 'interactive','full_mod_effect_verified':False}
before=json.loads((ROOT/'preservation-before.json').read_text())
def close_window(pid):
    user=C.WinDLL('user32');cb=C.WINFUNCTYPE(C.c_int,C.c_void_p,C.c_ssize_t)
    user.EnumWindows.argtypes=[cb,C.c_ssize_t]
    user.GetWindowThreadProcessId.argtypes=[C.c_void_p,C.POINTER(C.c_uint32)]
    user.PostMessageW.argtypes=[C.c_void_p,C.c_uint32,C.c_size_t,C.c_ssize_t]
    @cb
    def visit(w,unused):
        p=C.c_uint32();user.GetWindowThreadProcessId(w,C.byref(p))
        if p.value==pid:user.PostMessageW(w,0x10,0,0)
        return 1
    user.EnumWindows(visit,0)
try:
    if hashlib.sha256((GAME/'mhgurecomp.exe').read_bytes()).hexdigest()!='f32db77cf94732c438ad0f04d41e242186039bb8dcc8de428e920a0c26ce1b1b':raise RuntimeError('Unexpected game binary')
    ini=GAME/'mhgurecomp.ini';text=ini.read_text(encoding='utf-8-sig')
    text,count=re.subn(r'(?m)^ConfirmExit\s*=.*$', 'ConfirmExit = '+('Off' if SMOKE else 'On'),text)
    if count!=1:raise RuntimeError('Unexpected exit-confirmation setting')
    ini.write_text(text,encoding='utf-8')
    target=GAME/'engine_modules/SnapshotRuntime';target.mkdir(exist_ok=True)
    shutil.copyfile(ROOT/'engine_modules/SnapshotRuntime/SnapshotRuntime.dll',target/'SnapshotRuntime.dll')
    shader_target=GAME/'engine_modules/ShaderNames';shader_target.mkdir(exist_ok=True)
    shutil.copyfile(ROOT/'engine_modules/ShaderNames/ShaderNames.dll',shader_target/'ShaderNames.dll')
    if OBSERVE:
        observe_target=GAME/'engine_modules/RenderObserve';observe_target.mkdir(exist_ok=True)
        shutil.copyfile(ROOT/'engine_modules/RenderObserve/RenderObserve.dll',observe_target/'RenderObserve.dll')
    (GAME/'engine_modules/enabled.txt').write_text('SnapshotRuntime\nShaderNames\n'+('RenderObserve\n' if OBSERVE else '')+'XianjueGP\n')
    gp=GAME/'engine_modules/XianjueGP'
    if (gp/'run').exists():shutil.move(str(gp/'run'),str(directory/'previous-coach-run'))
    (gp/'run').mkdir()
    if (directory/'previous-coach-run').exists():
        for p in (directory/'previous-coach-run').glob('*.cfg'):shutil.copyfile(p,gp/'run'/p.name)
    for folder in (gp,gp/'_internal'):
        for name in ('version.dll','mhgu_version_real.dll'):shutil.copyfile(ROOT/'lookup-stage'/name,folder/name)
    backend=R.Backend(directory,identifier,job)
    server=Server(identifier,cookie,backend,allowed_images=[gp/'XianjueCoach.exe'])
    env=os.environ.copy()
    for key in ('MHGU_SAVE_DIR','MHGU_BACKUP_DIR','MHGU_DATA_DIR','MHGU_GAME_DIR','MHGU_HOME',
                'MHGU_MODS_DIR','MHGU_ENGINE_MODULES_DIR'):
        env.pop(key,None)
    env.update({'MHGU_CAPTURE_SESSION':identifier,
        'MHGU_CAPTURE_REQUEST':str(directory/'source-request.bin'),
        'MHGU_CAPTURE_BRIDGE':str(ROOT/'unixcall-modules/x86_64-windows/capture_bridge.dll'),
        'MHGU_PSS_SHIM':'backend','MHGU_PSS_PIPE':server.name,'MHGU_PSS_COOKIE':'%016x'%cookie,
        'MHGU_PSS_SHIM_LOG':str(directory/'pss.log'),'MHGU_PSS_PROFILE':'1','SDL_GAMECONTROLLERTYPE':'0x057e/0x2009=Xbox360',
        'MVK_CONFIG_LOG_LEVEL':'2','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1',
        'MKL_NUM_THREADS':'1','NUMEXPR_MAX_THREADS':'1','MHGU_SHADER_NAMES':'1'})
    vulkan=VulkanSession(ROOT,GAME,directory);vulkan.environment(env)
    child=subprocess.Popen([str(GAME/'mhgurecomp.exe')],cwd=str(GAME),env=env,stdout=log,stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW);S.enroll_job(job,child)
    start=time.monotonic();deadline=start+25 if SMOKE else float('inf');enrolled=False;smoked=False
    next_stats=0;next_windows=0;native=R.Native();samples=[];clone_baseline=0
    (ROOT/'active-session.json').write_text(json.dumps({'directory':str(directory),'game_pid':child.pid,'mode':result['mode']}))
    while child.poll() is None and time.monotonic()<deadline:
        now=time.monotonic()
        if not enrolled:
            try:
                backend.enroll(child.pid);enrolled=True
                adv=C.WinDLL('advapi32',use_last_error=True)
                adv.OpenProcessToken.argtypes=[C.c_void_p,C.c_uint32,C.POINTER(C.c_void_p)]
                adv.GetTokenInformation.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.POINTER(C.c_uint32)]
                token=C.c_void_p();S.checked(adv.OpenProcessToken(backend.source_handle,8,C.byref(token)))
                try:
                    elevation={}
                    for key,kind in [('elevated',20),('elevation_type',18)]:
                        value=C.c_uint32();n=C.c_uint32()
                        S.checked(adv.GetTokenInformation(token,kind,C.byref(value),4,C.byref(n)))
                        elevation[key]=value.value
                    R.write_json(directory/'game-token.json',elevation)
                finally:S.close(token)
            except (OSError,RuntimeError):
                if now-start>8:raise RuntimeError('Game snapshot runtime unavailable')
        if enrolled and now>=next_stats:
            a=R.Args();a.magic=R.MAGIC;a.nonce[0]=1;a.windows_pid=child.pid
            a.expected_host_pid=backend.source_host_pid;a.service=b'local.mhgu.capture.resources'
            if native.invoke(4,a):raise RuntimeError('Controller self measurement unavailable')
            own_footprint=a.self_footprint
            status=native.invoke(5,a)
            sample={'seconds':now-start,'controller':own_footprint,
                    'game':a.peer_footprint if not status else None}
            if status:sample['game_measurement_reason']=a.reason
            # The primary game's rendering cache is not snapshot allocation.
            # Bound guest logical bytes and incremental COW cost separately.
            exceeded=own_footprint>256*R.MIB
            try:clone_memory=backend.helper_memory() if not backend.disabled_reason else None
            except Exception as error:
                backend.disable('Clone self-report unavailable: '+repr(error));clone_memory=None
                R.write_json(directory/'resource-monitor-error.json',{'error':backend.disabled_reason,
                    'action':'captures disabled, helper stopped, game kept running'})
            sample['clone']=clone_memory;samples.append(sample)
            if len(samples)>2400:del samples[:1200]
            if clone_memory is not None:
                if not clone_baseline:clone_baseline=clone_memory
                exceeded=exceeded or own_footprint+clone_memory>256*R.MIB or clone_memory-clone_baseline>128*R.MIB
            if exceeded:
                backend.disable('Memory budget exceeded; captures disabled, game continues')
                R.write_json(directory/'resource-block.json',sample)
            R.write_json(directory/'status.json',dict(sample,live_snapshot=bool(backend.live),
                capture_count=len(backend.metrics),rpc_count=len(server.records),disabled_reason=backend.disabled_reason))
            next_stats=now+0.5
        if enrolled and SMOKE and not smoked and now-start>8:
            R.write_json(directory/'trigger-registry.json',R.trigger_registry(backend.source_handle))
            status,pid,token,ns=backend.capture();result['smoke_capture_status']=status
            if status:raise RuntimeError('Smoke capture declined')
            if backend.release(token):raise RuntimeError('Smoke free failed')
            smoked=True
        server.poll()
        if backend.live and now-backend.last_capture>2.1:backend.release(backend.live)
        backend_ready=(gp/'run/xj.status').exists() and (gp/'run/env.live').exists()
        if enrolled and (gp/'run/origin.ready').exists() and backend_ready and not (directory/'ready.json').exists():
            R.write_json(directory/'ready.json',{'game_pid':child.pid,'runtime_enrolled':True,'coach_origin_ready':True,
                'coach_backend_status_present':True,
                'note':'PSS backend available; battle effect still requires actual quest validation'})
        if SMOKE and now-start>6 and now>=next_windows:
            next_windows=now+0.5
            inventory=collect_windows(child.pid)
            failed=[w for w in inventory['windows'] if '启动失败' in w['title']]
            if failed:
                R.write_json(directory/'startup-popup.json',failed);raise RuntimeError('Coach startup dialog reports failure')
        if SMOKE and smoked and backend_ready:close_window(child.pid)
        time.sleep(0.002)
    if child.poll() is None:close_window(child.pid)
    try:code=child.wait(timeout=5)
    except subprocess.TimeoutExpired:child.terminate();code=child.wait(timeout=3);result['forced_game_cleanup']=True
    result.update({'game_exit_code':code,'runtime_enrolled':enrolled,'smoke_capture_completed':smoked,
        'rpc':server.records,'metrics':backend.metrics,'resource_samples':samples,
        'coach_origin_ready':(gp/'run/origin.ready').exists(),'coach_backend_status_present':backend_ready,
        'passed':enrolled and code==0 and (smoked and backend_ready if SMOKE else True)})
except Exception as error:
    detail=(type(error).__name__+': '+error.reason) if isinstance(error,UnicodeError) else repr(error)
    result['error']=detail
    if child and child.poll() is None and not SMOKE and backend:
        backend.disable('Controller error: '+detail)
        R.write_json(directory/'controller-error.json',{'error':detail,
            'action':'captures disabled, helper stopped; waiting for normal game exit'})
        while child.poll() is None:
            if server:
                try:server.poll()
                except Exception:pass
            time.sleep(0.05)
        result['game_exit_code']=child.returncode
finally:
    if child and child.poll() is None:
        close_window(child.pid)
        try:child.wait(timeout=5)
        except subprocess.TimeoutExpired:child.terminate();child.wait(timeout=3)
    if server:server.close()
    if backend:backend.close()
    if vulkan:vulkan.close()
    S.close(job);S.close(singleton);log.close()
    unchanged=[]
    for path,record in before.items():
        p=Path('Z:'+path);unchanged.append(p.exists() and hashlib.sha256(p.read_bytes()).hexdigest()==record['sha256'])
    result['original_files_unchanged']=all(unchanged)
    if not all(unchanged):result['passed']=False
    if 'samples' in locals():result['resource_samples']=samples
    if backend:result['capture_disabled_reason']=backend.disabled_reason
    if (GAME/'log.txt').exists():shutil.copyfile(GAME/'log.txt',directory/'port-log.txt')
    R.write_json(directory/'results.json',result);print(json.dumps(result,ensure_ascii=True),flush=True)
raise SystemExit(0 if result['passed'] else 1)
