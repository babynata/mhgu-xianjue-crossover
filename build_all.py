"""Build only this project's adapters, never a game or foresight implementation."""
import subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for script in ('make_bridge_stub.py','build_capture.py','build_lookup_shim.py','build_shader_names.py','build_render_observe.py'):
    subprocess.run([sys.executable,str(ROOT/script)],cwd=ROOT,check=True)
subprocess.run(['/usr/bin/clang','-O2','-Wall','-Wextra','-Werror',str(ROOT/'integration_exec.c'),'-o',str(ROOT/'integration_exec')],check=True)
print('Built adapters. Installed CrossOver version.dll was copied locally into ignored lookup-stage/.')
