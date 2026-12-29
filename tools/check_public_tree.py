"""Fail publication if the actual Git file list contains local/private artifacts."""
from pathlib import Path
import re,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
def main():
    result=subprocess.run(['git','ls-files','-z'],cwd=ROOT,check=True,capture_output=True)
    names=[n.decode() for n in result.stdout.split(b'\0') if n]
    if not names:raise SystemExit('Stage reviewed source files before running the publication check')
    blocked={'game-copy','private-bottle','runtime','vulkan-runtime','runs','lookup-stage','engine_modules',
        'unixcall-modules','configuration-backups','spirv-name-backups','__pycache__'}
    extensions={'.exe','.dll','.so','.dylib','.obj','.lib','.exp','.spv','.zip','.log','.sav'}
    local_names={'local.json','preservation-before.json','performance-profile.json','active-session.json','host-preflight.json'}
    findings=[]
    for name in names:
        path=ROOT/name
        if path.is_symlink() or path.name in local_names or set(Path(name).parts)&blocked or path.suffix.lower() in extensions:
            findings.append((name,'excluded artifact'));continue
        data=path.read_bytes()
        if b'\0' in data:findings.append((name,'binary data'));continue
        text=data.decode('utf-8')
        for pattern in (r'/Users/[A-Za-z][^/\s]*/',r'gh[pousr]_[A-Za-z0-9]{20,}',
            r'github_pat_[A-Za-z0-9_]{30,}',r'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----',
            r'(?im)^\s*(?:password|token|secret|cookie)\s*=\s*[\"\'][A-Za-z0-9_/-]{12,}[\"\']'):
            if re.search(pattern,text):findings.append((name,'personal path or possible credential'))
    if findings:
        print('\n'.join(name+': '+reason for name,reason in findings));return 1
    print('Reviewed tracked tree:',len(names),'text source/documentation files; no blocked artifacts or matched credentials.')
    return 0
if __name__=='__main__':raise SystemExit(main())
