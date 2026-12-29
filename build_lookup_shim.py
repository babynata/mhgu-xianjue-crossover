from settings import crossover_root, linker
from pathlib import Path
import hashlib,json,shutil,subprocess
from pe import PE
root=Path(__file__).resolve().parent
stage=root/'lookup-stage';build=root/'lookup-build'
stage.mkdir(exist_ok=True);build.mkdir(exist_ok=True)
vendor=crossover_root()/'lib/wine/x86_64-windows/version.dll'
shutil.copyfile(vendor,stage/'mhgu_version_real.dll')
exports=PE(vendor).exports();definition=build/'version.def'
lines=['LIBRARY version.dll','EXPORTS']
for e in exports:
    if e['names']:
        for name in e['names']:lines.append('%s=mhgu_version_real.%s @%d'%(name,name,e['ordinal']))
    else:lines.append('shim_ordinal_%d="mhgu_version_real.#%d" @%d NONAME'%(e['ordinal'],e['ordinal'],e['ordinal']))
definition.write_text('\n'.join(lines)+'\n')
lld=linker()
names=['GetModuleHandleW','GetProcAddress','GetEnvironmentVariableA','VirtualProtect','CreateFileA','WriteFile','CloseHandle',
    'GetLastError','SetLastError','GetProcessId','GetCurrentProcessId','GetExitCodeProcess','OpenProcess','ReadProcessMemory',
    'AcquireSRWLockExclusive','ReleaseSRWLockExclusive','AcquireSRWLockShared','ReleaseSRWLockShared',
    'CreateFileW','SetNamedPipeHandleState','ReadFile','GetTickCount64','Sleep',
    'GetProcessTimes','GetPriorityClass','QueryFullProcessImageNameW']
kdef=build/'kernel32.def';kdef.write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(names)+'\n')
subprocess.run([str(lld),'/lib','/def:'+str(kdef),'/machine:x64','/out:'+str(build/'kernel32.lib')],check=True)
mdef=build/'msvcrt.def';mdef.write_text('LIBRARY msvcrt.dll\nEXPORTS\nmemcpy\nmemset\nmemcmp\n')
subprocess.run([str(lld),'/lib','/def:'+str(mdef),'/machine:x64','/out:'+str(build/'msvcrt.lib')],check=True)
subprocess.run(['/usr/bin/clang','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-stack-protector','-O2','-Wall','-Wextra','-Werror','-c',str(root/'pss_lookup_shim.c'),'-o',str(build/'shim.obj')],check=True)
subprocess.run([str(lld),'/dll','/entry:DllMain','/nodefaultlib','/machine:x64','/def:'+str(definition),'/out:'+str(stage/'version.dll'),str(build/'shim.obj'),str(build/'kernel32.lib'),str(build/'msvcrt.lib')],check=True)
(root/'lookup-build.json').write_text(json.dumps({'forwarded_exports':len(exports),'original_vendor_sha256':hashlib.sha256(vendor.read_bytes()).hexdigest(),'modes':['probe: guest capture returns ERROR_NOT_READY','backend: explicitly enrolled guest-window COW'],'metadata':'current Wine x64 process, real native queries','scope':'application-specific subset; not full Windows PSS'},indent=2)+'\n')
print('Built process-local lookup adapter; exports forwarded:',len(exports))
