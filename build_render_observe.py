from settings import crossover_root, linker
from pathlib import Path
import re,subprocess
root=Path(__file__).resolve().parent;build=root/'render-observe-build';build.mkdir(exist_ok=True)
lld=str(linker())
source=root/'render_observe.c'
names=re.findall(r'IMPORT\s+[^;]*?__stdcall\s+(\w+)\(',source.read_text())
definition=build/'kernel32.def';definition.write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(names)+'\n')
subprocess.run([lld,'/lib','/def:'+str(definition),'/machine:x64','/out:'+str(build/'kernel32.lib')],check=True)
subprocess.run(['/usr/bin/clang','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-stack-protector','-O2','-Wall','-Wextra','-Werror','-c',str(source),'-o',str(build/'module.obj')],check=True)
target=root/'engine_modules/RenderObserve';target.mkdir(exist_ok=True)
subprocess.run([lld,'/dll','/noentry','/nodefaultlib','/machine:x64','/out:'+str(target/'RenderObserve.dll'),str(build/'module.obj'),str(build/'kernel32.lib')],check=True)
print('Built bounded render metadata observer')
