"""Session-scoped standard Vulkan registration in the isolated Wine bottle."""
import hashlib,json,shutil,winreg
from pathlib import Path
class VulkanSession:
    def __init__(self,root,game,directory):
        self.changed=[];self.directory=directory
        source=root/'vulkan-runtime'/'mhgu_vulkan_loader.dll'
        expected='0419974f00e82a3d619077ba414da265a774f8db9d45ad93bc1843f44b2c2c1f'
        if hashlib.sha256(source.read_bytes()).hexdigest()!=expected:
            raise RuntimeError('Unexpected official Vulkan loader binary')
        target=game/'vulkan-1.dll'
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()!=expected:
            raise RuntimeError('Preserving an unexpected app-local Vulkan loader')
        shutil.copyfile(source,target)
        self.library=str(target)
        entries=[(r'SOFTWARE\Khronos\Vulkan\ExplicitLayers',str(game/'engine_modules'/'XianjueGP'/'depth'/'ridge.json')),
                 (r'SOFTWARE\Khronos\Vulkan\Drivers',r'C:\windows\system32\winevulkan.json')]
        try:
            for key,name in entries:
                try:
                    h=winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_ALL_ACCESS);created=False
                except FileNotFoundError:
                    h=winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE,key);created=True
                with h:
                    try:old=winreg.QueryValueEx(h,name)
                    except FileNotFoundError:old=None
                    self.changed.append((key,name,old,created))
                    self._record(False)
                    winreg.SetValueEx(h,name,0,winreg.REG_DWORD,0)
        except BaseException:
            self.close();raise
    def _record(self,restored):
        (self.directory/'vulkan-registration.json').write_text(json.dumps(
            {'entries':self.changed,'restored':restored,'scope':'private test bottle only'},indent=2),encoding='utf-8')
    def environment(self,env):
        env['WINEDLLOVERRIDES']=env.get('WINEDLLOVERRIDES','')+';vulkan-1=n,b'
        env['SDL_VULKAN_LIBRARY']=self.library
        env['VK_INSTANCE_LAYERS']='VK_LAYER_Xianjue_depth'
        env['VK_LOADER_DEBUG']='error,warn,layer'
    def close(self):
        for key,name,old,created in reversed(self.changed):
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,key,0,winreg.KEY_ALL_ACCESS) as h:
                if old is None:winreg.DeleteValue(h,name)
                else:winreg.SetValueEx(h,name,0,old[1],old[0])
            if created:winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE,key)
        self._record(True);self.changed=[]
