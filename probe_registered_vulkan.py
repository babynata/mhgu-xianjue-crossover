"""Temporarily register original explicit layer/ICD in the isolated test bottle.

Restore every changed value on exit. No game DLL, manifest or original bottle is changed.
"""
import os,runpy,sys,winreg
from pathlib import Path
root=Path(__file__).resolve().parent
entries=[(r'SOFTWARE\Khronos\Vulkan\ExplicitLayers',str(root/'game-copy'/'engine_modules'/'XianjueGP'/'depth'/'ridge.json')),
         (r'SOFTWARE\Khronos\Vulkan\Drivers',r'C:\windows\system32\winevulkan.json')]
changed=[]
try:
    for key,name in entries:
        try:
            h=winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_ALL_ACCESS)
            created=False
        except FileNotFoundError:
            h=winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE,key);created=True
        try:
            old=winreg.QueryValueEx(h,name)
        except FileNotFoundError:
            old=None
        changed.append((key,name,old,created))
        winreg.SetValueEx(h,name,0,winreg.REG_DWORD,0);h.Close()
    os.environ['VK_LOADER_DEBUG']='error,warn,layer,driver'
    os.environ['VK_INSTANCE_LAYERS']='VK_LAYER_Xianjue_depth'
    os.environ['MHGU_VK_ENV_LAYER']='1'
    os.environ['MHGU_VK_PROBE_RESULT']='vulkan-registered-probe.json'
    sys.argv=[str(root/'probe_vulkan.py'),str(root/'vulkan-runtime'/'mhgu_vulkan_loader.dll')]
    runpy.run_path(sys.argv[0],run_name='__main__')
finally:
    for key,name,old,created in reversed(changed):
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_ALL_ACCESS) as h:
            if old is None:winreg.DeleteValue(h,name)
            else:winreg.SetValueEx(h,name,0,old[1],old[0])
        if created:winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE,key)
    print('Temporary registration restored',flush=True)
