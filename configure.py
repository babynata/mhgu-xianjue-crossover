"""Stage user-supplied files into a NEW local copy; never download or modify originals."""
from pathlib import Path
import argparse,hashlib,json,re,shutil,subprocess
from settings import ROOT,crossover_root,linker
EXPECTED_EXE='f32db77cf94732c438ad0f04d41e242186039bb8dcc8de428e920a0c26ce1b1b'
LOADER_HASH='0419974f00e82a3d619077ba414da265a774f8db9d45ad93bc1843f44b2c2c1f'
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game',required=True,type=Path,help='closed original 0.24.1 folder with Xianjue 6.3.3 already installed')
    parser.add_argument('--python-runtime',required=True,type=Path,help='locally extracted Windows Python 3.12.10 python.exe')
    parser.add_argument('--vulkan-loader',required=True,type=Path,help='official Runtime 1.4.350.0 x64 vulkan-1.dll')
    args=parser.parse_args();source=args.game.expanduser().resolve();runtime=args.python_runtime.expanduser().resolve();loader=args.vulkan_loader.expanduser().resolve()
    if not runtime.is_file():parser.error('Windows Python not found')
    if not (source/'mhgurecomp.exe').is_file() or digest(source/'mhgurecomp.exe')!=EXPECTED_EXE:parser.error('Only the identified original 0.24.1 EXE is supported')
    for relative in ('libshaderc_shared.dll','engine_modules/XianjueGP/XianjueCoach.exe',
        'engine_modules/XianjueGP/depth/ridge.json','mods/XianjueGP/romfs/nativeNX/plugins/xianjue_gp.nro','mhgurecomp.ini'):
        if not (source/relative).is_file():parser.error('Missing supplied component: '+relative)
    if not loader.is_file() or digest(loader)!=LOADER_HASH:parser.error('Unexpected official Vulkan loader build')
    if ROOT==source or source in ROOT.parents:parser.error('Checkout must not be inside the supplied game folder')
    if any(p.is_symlink() for p in source.rglob('*')):parser.error('Supplied game contains symlinks; prepare a folder of regular files')
    cx=crossover_root();linker()
    targets=[ROOT/'game-copy',ROOT/'private-bottle',ROOT/'local.json',ROOT/'preservation-before.json',ROOT/'performance-profile.json',ROOT/'vulkan-runtime']
    if any(p.exists() for p in targets):parser.error('Local setup already exists; use a fresh checkout rather than overwriting it')
    baseline={str(p):{'sha256':digest(p)} for p in (source/'mhgurecomp.exe',source/'libshaderc_shared.dll')}
    saves=source/'save'
    if saves.is_dir():baseline.update({str(p):{'sha256':digest(p)} for p in saves.rglob('*') if p.is_file() and not p.is_symlink()})
    # Keep all file operations inside this checkout. Nothing is installed in the supplied game.
    shutil.copytree(source,ROOT/'game-copy',symlinks=True)
    ini=ROOT/'game-copy/mhgurecomp.ini';text=ini.read_text(encoding='utf-8-sig');changes={}
    backup=ROOT/'configuration-backups';backup.mkdir();shutil.copyfile(ini,backup/'before-low-load.ini')
    for key,value in {'FPS':'30','FXAA':'Off','FSR':'Off','MSAA':'Off','HDR':'Off'}.items():
        matches=re.findall(r'(?m)^'+key+r'\s*=\s*([^\r\n]+)',text)
        if len(matches)!=1:raise RuntimeError('Ambiguous setting: '+key)
        changes[key]={'before':matches[0],'after':value}
        text=re.sub(r'(?m)^('+key+r'\s*=\s*)[^\r\n]+',lambda m:m[1]+value,text)
    ini.write_text(text,encoding='utf-8')
    (ROOT/'vulkan-runtime').mkdir();shutil.copyfile(loader,ROOT/'vulkan-runtime/mhgu_vulkan_loader.dll')
    (ROOT/'preservation-before.json').write_text(json.dumps(baseline,indent=2),encoding='utf-8')
    profile={'changes':changes,'render_observe_enabled':True,'battle_verified':False,
        'purpose':'new machine, unverified low-load baseline','backup':str(backup/'before-low-load.ini')}
    (ROOT/'performance-profile.json').write_text(json.dumps(profile,indent=2),encoding='utf-8')
    subprocess.run([str(cx/'bin/cxbottle'),'--bottle',str(ROOT/'private-bottle'),'--create','--template','win10_64',
        '--param','EnvironmentVariables:WINEMSYNC=1','--param','EnvironmentVariables:CX_GRAPHICS_BACKEND=dxvk'],check=True)
    config={'python_runtime':str(runtime),'bottle':str(ROOT/'private-bottle')}
    (ROOT/'local.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    print('Staged a new isolated setup. Original save progress was not imported; see README before first launch.')
if __name__=='__main__':main()
