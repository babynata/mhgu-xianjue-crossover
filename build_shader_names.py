from settings import crossover_root, linker
"""Build an additional engine module; preserve the verified compiler DLL."""
from pathlib import Path
import re,subprocess,shutil,json,hashlib
ROOT=Path(__file__).resolve().parent;BUILD=ROOT/'shader-build';BUILD.mkdir(exist_ok=True)
GAME=ROOT/'game-copy';original=GAME/'libshaderc_shared.dll'
LLD=linker()
sources=[ROOT/'shader_names.c',ROOT/'shader_module.c'];names=set()
for p in sources:names.update(re.findall(r'IMPORT\s+[^;]*?__stdcall\s+(\w+)\(',p.read_text()))
k=BUILD/'kernel32.def';k.write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(sorted(names))+'\n')
subprocess.run([str(LLD),'/lib','/def:'+str(k),'/machine:x64','/out:'+str(BUILD/'kernel32.lib')],check=True)
objects=[]
for p in sources:
    obj=BUILD/(p.stem+'.obj');objects.append(str(obj))
    subprocess.run(['/usr/bin/clang','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-stack-protector','-O2','-Wall','-Wextra','-Werror','-c',str(p),'-o',str(obj)],check=True)
target=ROOT/'engine_modules/ShaderNames';target.mkdir(exist_ok=True)
subprocess.run([str(LLD),'/dll','/noentry','/nodefaultlib','/machine:x64','/out:'+str(target/'ShaderNames.dll')]+objects+[str(BUILD/'kernel32.lib')],check=True)
(BUILD/'build.json').write_text(json.dumps({'original_compiler_sha256':hashlib.sha256(original.read_bytes()).hexdigest(),
    'original_compiler_modified':False,'method':'additional engine module; process-local GetProcAddress adaptation'},indent=2)+'\n')
print('Built ShaderNames engine module; supplied compiler DLL was not modified.')
