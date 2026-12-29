"""Local tool discovery. Paths and installed vendor files are never committed."""
import os,shutil,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def crossover_root():
    choices=[Path(os.environ['CX_ROOT'])] if os.environ.get('CX_ROOT') else [
        Path('/Applications/CrossOver.app/Contents/SharedSupport/CrossOver'),
        Path.home()/'Applications/CrossOver.app/Contents/SharedSupport/CrossOver']
    for choice in choices:
        if (choice/'bin/wine').is_file():return choice.resolve()
    raise RuntimeError('Set CX_ROOT to CrossOver.app/Contents/SharedSupport/CrossOver')
def linker():
    explicit=os.environ.get('LLD_LINK') or shutil.which('lld-link')
    if explicit:
        path=Path(explicit).expanduser()
        if path.is_file():return path.resolve()
        raise RuntimeError('LLD_LINK does not name a file')
    choices=sorted((Path.home()/'.rustup/toolchains').glob('*/lib/rustlib/*-apple-darwin/bin/gcc-ld/lld-link'))
    if choices:return choices[0].resolve()
    raise RuntimeError('Install LLVM lld-link or set LLD_LINK to its executable')
def local_settings():
    path=ROOT/'local.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
if __name__=='__main__':
    import sys
    config=local_settings();key=sys.argv[1]
    values={'cx-root':str(crossover_root()),'python-runtime':config.get('python_runtime',str(ROOT/'runtime/python.exe')),
        'bottle':config.get('bottle',str(ROOT/'private-bottle'))}
    print(values[key])
