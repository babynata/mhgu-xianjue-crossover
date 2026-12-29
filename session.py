"""Local IPC and process cleanup, without game payload-access APIs."""
import ctypes as C
import os
from pathlib import Path
import struct
import time

ROOT = Path(__file__).resolve().parent
MAGIC = 0x4d484755454e524c
K = C.WinDLL('kernel32', use_last_error=True)
def api(name, result, *types):
    f = getattr(K, name); f.restype, f.argtypes = result, list(types); return f
def checked(value):
    if not value:raise C.WinError(C.get_last_error())
    return value
close = api('CloseHandle', C.c_int, C.c_void_p)
create_event = api('CreateEventW', C.c_void_p, C.c_void_p, C.c_int, C.c_int, C.c_wchar_p)
open_event = api('OpenEventW', C.c_void_p, C.c_uint32, C.c_int, C.c_wchar_p)
signal = api('SetEvent', C.c_int, C.c_void_p)
wait = api('WaitForSingleObject', C.c_uint32, C.c_void_p, C.c_uint32)
create_pipe = api('CreateNamedPipeW', C.c_void_p, C.c_wchar_p, C.c_uint32, C.c_uint32,
    C.c_uint32, C.c_uint32, C.c_uint32, C.c_uint32, C.c_void_p)
connect_pipe = api('ConnectNamedPipe', C.c_int, C.c_void_p, C.c_void_p)
disconnect_pipe = api('DisconnectNamedPipe', C.c_int, C.c_void_p)
client_pid = api('GetNamedPipeClientProcessId', C.c_int, C.c_void_p, C.POINTER(C.c_uint32))
read = api('ReadFile', C.c_int, C.c_void_p, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32), C.c_void_p)
write = api('WriteFile', C.c_int, C.c_void_p, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32), C.c_void_p)
peek = api('PeekNamedPipe', C.c_int, C.c_void_p, C.c_void_p, C.c_uint32, C.c_void_p, C.c_void_p, C.c_void_p)
create_file = api('CreateFileW', C.c_void_p, C.c_wchar_p, C.c_uint32, C.c_uint32, C.c_void_p,
    C.c_uint32, C.c_uint32, C.c_void_p)
pipe_mode = api('SetNamedPipeHandleState', C.c_int, C.c_void_p, C.POINTER(C.c_uint32), C.c_void_p, C.c_void_p)

class Args(C.Structure):
    _fields_ = [('magic', C.c_uint64), ('nonce', C.c_uint64 * 2), ('service', C.c_char * 128),
        ('windows_pid', C.c_uint32), ('ttl_ms', C.c_uint32), ('host_pid', C.c_uint64),
        ('expected_host_pid', C.c_uint64), ('self_footprint', C.c_uint64),
        ('peer_footprint', C.c_uint64), ('peer_rss', C.c_uint64), ('held_ms', C.c_double),
        ('state', C.c_uint32), ('rejects', C.c_uint32), ('invalid_rights_disposed', C.c_uint32),
        ('accepted', C.c_uint32), ('released', C.c_uint32), ('reason', C.c_uint32), ('resource_valid', C.c_uint32)]

class Backend:
    def __init__(self, identifier, nonce):
        self.identifier, self.nonce = identifier, nonce
        self.library = C.WinDLL(str(ROOT / 'unixcall-modules/x86_64-windows/snapshot_bridge.dll'))
        nt = C.WinDLL('ntdll')
        q = nt.NtQueryVirtualMemory
        q.restype, q.argtypes = C.c_uint32, [C.c_void_p, C.c_void_p, C.c_int, C.c_void_p, C.c_size_t, C.c_void_p]
        self.handle = C.c_uint64()
        if q(C.c_void_p(-1), self.library._handle, 1000, C.byref(self.handle), 8, None):
            raise RuntimeError('Native enrollment library unavailable')
        self.function = getattr(nt, '__wine_unix_call')
        self.function.restype, self.function.argtypes = C.c_uint32, [C.c_uint64, C.c_uint, C.c_void_p]
    def invoke(self, operation, nonce=None, windows_pid=0, expected_host_pid=0):
        a = Args(); a.magic = MAGIC
        a.nonce[:] = struct.unpack('<QQ', self.nonce if nonce is None else nonce)
        a.service = ('local.mhgu.enroll.' + self.identifier).encode('ascii')
        a.ttl_ms, a.windows_pid, a.expected_host_pid = 2000, windows_pid, expected_host_pid
        status = self.function(self.handle.value, operation, C.byref(a))
        return status, a
    def report(self):
        status, a = self.invoke(2)
        if status:raise RuntimeError('Enrollment status unavailable')
        return {name: getattr(a, name) for name in ('state', 'rejects', 'invalid_rights_disposed',
            'accepted', 'released', 'reason', 'host_pid', 'expected_host_pid', 'held_ms',
            'self_footprint', 'peer_footprint', 'peer_rss', 'resource_valid')}

class Server:
    def __init__(self, identifier, nonce, backend):
        self.name = '\\\\.\\pipe\\MHGUEnroll-' + identifier
        self.nonce, self.backend, self.expected_pid = nonce, backend, 0
        self.handle = create_pipe(self.name, 3 | 0x80000, 0xf, 1, 256, 256, 200, None)
        if self.handle == C.c_void_p(-1).value:raise C.WinError(C.get_last_error())
        self.connected = self.replied = False
        self.deadline = 0
        self.records = []
        self.registered = False
    def poll(self):
        if self.replied:
            if not peek(self.handle, None, 0, None, None, None) or time.monotonic() >= self.deadline:
                disconnect_pipe(self.handle); self.connected = self.replied = False
            return
        if not self.connected:
            ok = connect_pipe(self.handle, None)
            error = C.get_last_error()
            if ok or error == 535:
                self.connected = True; self.deadline = time.monotonic() + 0.3
            elif error == 536:return
            elif error == 232:
                disconnect_pipe(self.handle); return
            else:raise C.WinError(error)
        buf, count = C.create_string_buffer(64), C.c_uint32()
        if not read(self.handle, buf, 64, C.byref(count), None):
            error = C.get_last_error()
            if error == 232 and time.monotonic() < self.deadline:return
            disconnect_pipe(self.handle); self.connected = False
            return
        pid = C.c_uint32()
        checked(client_pid(self.handle, C.byref(pid)))
        status, native_pid = 87, 0
        if count.value == 40:
            magic, nonce, claimed_pid, version, native_pid = struct.unpack('<Q16sIIQ', buf.raw[:40])
            if magic != MAGIC or version != 1 or nonce != self.nonce:status = 5
            elif not self.expected_pid or pid.value != self.expected_pid or claimed_pid != pid.value:status = 5
            elif self.registered:status = 170
            elif not native_pid:status = 87
            else:
                native_status, _ = self.backend.invoke(1, windows_pid=pid.value, expected_host_pid=native_pid)
                status = 0 if not native_status else 13
                self.registered = status == 0
        self.records.append({'client_pid': pid.value, 'status': status,
                             'native_pid': native_pid if not status else None})
        response = struct.pack('<QII', MAGIC, status, 2000)
        n = C.c_uint32()
        checked(write(self.handle, response, len(response), C.byref(n), None))
        if n.value != len(response):raise RuntimeError('Partial local registration reply')
        self.replied = True; self.deadline = time.monotonic() + 0.3
    def close(self):
        disconnect_pipe(self.handle); checked(close(self.handle))

def client_probe(name, packet):
    available_deadline = time.monotonic() + 0.2
    while True:
        h = create_file(name, 0xc0000000, 0, None, 3, 0, None)
        if h != C.c_void_p(-1).value:break
        error = C.get_last_error()
        if error != 231 or time.monotonic() >= available_deadline:raise C.WinError(error)
        time.sleep(0.005)
    try:
        mode, n = C.c_uint32(3), C.c_uint32()
        checked(pipe_mode(h, C.byref(mode), None, None))
        checked(write(h, packet, len(packet), C.byref(n), None))
        deadline = time.monotonic() + 0.25
        while time.monotonic() < deadline:
            b = C.create_string_buffer(16)
            if read(h, b, 16, C.byref(n), None):return struct.unpack('<QII', b.raw)[1]
            if C.get_last_error() != 232:raise C.WinError(C.get_last_error())
            time.sleep(0.005)
        raise TimeoutError('Probe response timeout')
    finally:close(h)

class BasicLimit(C.Structure):
    _fields_ = [('process_time', C.c_int64), ('job_time', C.c_int64), ('flags', C.c_uint32),
        ('min_ws', C.c_size_t), ('max_ws', C.c_size_t), ('active', C.c_uint32),
        ('affinity', C.c_size_t), ('priority', C.c_uint32), ('scheduling', C.c_uint32)]
class JobLimit(C.Structure):
    _fields_ = [('basic', BasicLimit), ('io', C.c_uint64 * 6), ('rest', C.c_size_t * 4)]
create_job = api('CreateJobObjectW', C.c_void_p, C.c_void_p, C.c_wchar_p)
set_job = api('SetInformationJobObject', C.c_int, C.c_void_p, C.c_int, C.c_void_p, C.c_uint32)
assign_job = api('AssignProcessToJobObject', C.c_int, C.c_void_p, C.c_void_p)
def new_job():
    h = checked(create_job(None, None)); limits = JobLimit(); limits.basic.flags = 0x2000
    try:checked(set_job(h, 9, C.byref(limits), C.sizeof(limits)))
    except BaseException:close(h); raise
    return h
def enroll_job(job, child):
    checked(assign_job(job, int(child._handle)))

def environment(identifier, nonce, directory):
    e = os.environ.copy()
    e.update({'MHGU_ENROLL_SERVICE': 'local.mhgu.enroll.' + identifier,
        'MHGU_ENROLL_PIPE': '\\\\.\\pipe\\MHGUEnroll-' + identifier,
        'MHGU_ENROLL_GATE': 'Local\\MHGUEnroll-' + identifier,
        'MHGU_ENROLL_NONCE': nonce.hex(),
        'MHGU_ENROLL_BRIDGE': str(ROOT / 'unixcall-modules/x86_64-windows/snapshot_bridge.dll'),
        'MHGU_HOST_STOP': 'Local\\MHGUEnrollStop-' + identifier,
        'MHGU_ENROLL_OUTPUT': str(directory),
        'MHGU_ENGINE_MODULES_DIR': str(ROOT / 'engine_modules')})
    return e
