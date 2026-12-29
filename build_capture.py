from settings import crossover_root, linker
from pathlib import Path
import re, struct, subprocess
ROOT=Path(__file__).resolve().parent
BUILD=ROOT/'capture-build';BUILD.mkdir(exist_ok=True)
MODULE=ROOT/'engine_modules/SnapshotRuntime';MODULE.mkdir(parents=True,exist_ok=True)
LLD=linker()
source=(ROOT/'capture_module.c').read_text()
names=re.findall(r'IMPORT\s+[^;]*?__stdcall\s+(\w+)\(',source)
d=BUILD/'kernel32.def';d.write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(names)+'\n')
subprocess.run([str(LLD),'/lib','/def:'+str(d),'/machine:x64','/out:'+str(BUILD/'kernel32.lib')],check=True)
subprocess.run(['/usr/bin/clang','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-stack-protector','-O2','-Wall','-Wextra','-Werror','-c',str(ROOT/'capture_module.c'),'-o',str(BUILD/'module.obj')],check=True)
subprocess.run([str(LLD),'/dll','/noentry','/nodefaultlib','/machine:x64','/out:'+str(MODULE/'SnapshotRuntime.dll'),str(BUILD/'module.obj'),str(BUILD/'kernel32.lib')],check=True)
pe=bytearray((ROOT/'unixcall-modules/x86_64-windows/snapshot_bridge.dll').read_bytes())
struct.pack_into('<Q',pe,0x98+24,0x61000000000)
(ROOT/'unixcall-modules/x86_64-windows/capture_bridge.dll').write_bytes(pe)
subprocess.run(['/usr/bin/clang','-arch','x86_64','-dynamiclib','-O2','-Wall','-Wextra','-Werror',str(ROOT/'capture_unix.c'),'-lbsm','-o',str(ROOT/'unixcall-modules/x86_64-unix/capture_bridge.so')],check=True)
print('Built cooperative capture module and native backend.')
source=(ROOT/'capture_fixture.c').read_text()
names=re.findall(r'IMPORT\s+[^;]*?__stdcall\s+(\w+)\(',source)
d=BUILD/'fixture-kernel32.def';d.write_text('LIBRARY kernel32.dll\nEXPORTS\n'+'\n'.join(names)+'\n')
subprocess.run([str(LLD),'/lib','/def:'+str(d),'/machine:x64','/out:'+str(BUILD/'fixture-kernel32.lib')],check=True)
subprocess.run(['/usr/bin/clang','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-stack-protector','-O2','-Wall','-Wextra','-Werror','-c',str(ROOT/'capture_fixture.c'),'-o',str(BUILD/'fixture.obj')],check=True)
subprocess.run([str(LLD),'/entry:main_entry','/subsystem:console','/nodefaultlib','/machine:x64','/out:'+str(ROOT/'capture_fixture.exe'),str(BUILD/'fixture.obj'),str(BUILD/'fixture-kernel32.lib')],check=True)
