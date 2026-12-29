"""Independent Vulkan instance/layer probe; no game files/configuration changed."""
import ctypes as C,json,os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
class Layer(C.Structure):
    _fields_=[('name',C.c_char*256),('spec',C.c_uint32),('version',C.c_uint32),('description',C.c_char*256)]
class App(C.Structure):
    _fields_=[('type',C.c_uint32),('next',C.c_void_p),('name',C.c_char_p),('version',C.c_uint32),
        ('engine',C.c_char_p),('engine_version',C.c_uint32),('api',C.c_uint32)]
class Instance(C.Structure):
    _fields_=[('type',C.c_uint32),('next',C.c_void_p),('flags',C.c_uint32),('app',C.POINTER(App)),
        ('layer_count',C.c_uint32),('layers',C.POINTER(C.c_char_p)),('extension_count',C.c_uint32),
        ('extensions',C.POINTER(C.c_char_p))]
library=sys.argv[1] if len(sys.argv)>1 else 'vulkan-1.dll'
if '--configured' in sys.argv:
    os.environ['VK_LAYER_PATH']=str(ROOT/'game-copy'/'engine_modules'/'XianjueGP'/'depth')
    os.environ['VK_DRIVER_FILES']=r'C:\windows\system32\winevulkan.json'
    os.environ['VK_LOADER_DEBUG']='error,warn,layer'
    os.environ['MHGU_VK_PROBE_RESULT']='vulkan-configured-probe.json'
vk=C.WinDLL(library);enum=vk.vkEnumerateInstanceLayerProperties
enum.argtypes=[C.POINTER(C.c_uint32),C.c_void_p];enum.restype=C.c_int
n=C.c_uint32();status=enum(C.byref(n),None);rows=(Layer*n.value)()
if n.value:status=enum(C.byref(n),rows)
result={'library':library,'enumeration_status':status,'layers':[x.name.decode() for x in rows]}
result['layer_path']=os.environ.get('VK_LAYER_PATH');result['driver_files']=os.environ.get('VK_DRIVER_FILES')
version=C.c_uint32();get_version=vk.vkEnumerateInstanceVersion;get_version.argtypes=[C.POINTER(C.c_uint32)]
get_version(C.byref(version));result['loader_api_version']=hex(version.value)
app=App(0,None,b'Xianjue compatibility probe',1,b'None',0,(1<<22)|(3<<12))
layers=(C.c_char_p*1)(b'VK_LAYER_Xianjue_depth')
info=Instance(1,None,0,C.pointer(app),0 if os.environ.get('MHGU_VK_ENV_LAYER') else 1,layers,0,None);instance=C.c_void_p()
create=vk.vkCreateInstance;create.argtypes=[C.POINTER(Instance),C.c_void_p,C.POINTER(C.c_void_p)];create.restype=C.c_int
result['create_with_xianjue_layer']=create(C.byref(info),None,C.byref(instance))
if instance.value:
    devices=C.c_uint32()
    physical=vk.vkEnumeratePhysicalDevices
    physical.argtypes=[C.c_void_p,C.POINTER(C.c_uint32),C.c_void_p];physical.restype=C.c_int
    result['enumerate_devices']=physical(instance,C.byref(devices),None)
    result['physical_device_count']=devices.value
    handles=(C.c_void_p*devices.value)()
    if devices.value:
        physical(instance,C.byref(devices),handles)
        class FormatProperties(C.Structure):
            _fields_=[('linear',C.c_uint32),('optimal',C.c_uint32),('buffer',C.c_uint32)]
        formats=vk.vkGetPhysicalDeviceFormatProperties
        formats.argtypes=[C.c_void_p,C.c_int,C.POINTER(FormatProperties)]
        result['depth_formats']={}
        for label,value in [('D24_UNORM_S8_UINT',129),('D32_SFLOAT_S8_UINT',130),('D32_SFLOAT',126)]:
            props=FormatProperties();formats(handles[0],value,C.byref(props))
            result['depth_formats'][label]={'optimal_features':hex(props.optimal),
                'sampled':bool(props.optimal&1),'depth_attachment':bool(props.optimal&0x200)}
        class QueueProperties(C.Structure):
            _fields_=[('flags',C.c_uint32),('count',C.c_uint32),('timestamp',C.c_uint32),('granularity',C.c_uint32*3)]
        queues=vk.vkGetPhysicalDeviceQueueFamilyProperties
        queues.argtypes=[C.c_void_p,C.POINTER(C.c_uint32),C.c_void_p]
        count=C.c_uint32();queues(handles[0],C.byref(count),None)
        props=(QueueProperties*count.value)();queues(handles[0],C.byref(count),props)
        family=next(i for i,p in enumerate(props) if p.count and p.flags&1)
        class QueueInfo(C.Structure):
            _fields_=[('type',C.c_uint32),('next',C.c_void_p),('flags',C.c_uint32),('family',C.c_uint32),('count',C.c_uint32),('priorities',C.POINTER(C.c_float))]
        class DeviceInfo(C.Structure):
            _fields_=[('type',C.c_uint32),('next',C.c_void_p),('flags',C.c_uint32),('queue_count',C.c_uint32),('queues',C.POINTER(QueueInfo)),('layer_count',C.c_uint32),('layers',C.c_void_p),('extension_count',C.c_uint32),('extensions',C.c_void_p),('features',C.c_void_p)]
        priority=C.c_float(1);qinfo=QueueInfo(2,None,0,family,1,C.pointer(priority))
        dinfo=DeviceInfo(3,None,0,1,C.pointer(qinfo),0,None,0,None,None)
        device=C.c_void_p();make=vk.vkCreateDevice
        make.argtypes=[C.c_void_p,C.POINTER(DeviceInfo),C.c_void_p,C.POINTER(C.c_void_p)];make.restype=C.c_int
        result['create_device']=make(handles[0],C.byref(dinfo),None,C.byref(device))
        if device.value:
            wait=vk.vkDeviceWaitIdle;wait.argtypes=[C.c_void_p];wait.restype=C.c_int
            result['device_wait_idle']=wait(device)
            drop=vk.vkDestroyDevice;drop.argtypes=[C.c_void_p,C.c_void_p];drop(device,None)
    destroy=vk.vkDestroyInstance;destroy.argtypes=[C.c_void_p,C.c_void_p];destroy(instance,None)
name=os.environ.get('MHGU_VK_PROBE_RESULT','vulkan-probe.json')
(ROOT/name).write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result))
