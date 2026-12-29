"""Change only OpName debug identifiers in own cached SPIR-V; keep instructions."""
from pathlib import Path
import json,struct,shutil
ROOT=Path(__file__).resolve().parent;backup=ROOT/'spirv-name-backups'
changed=[]
for path in (ROOT/'game-copy/cache/spirv').glob('*.spv'):
    old=path.read_bytes()
    if len(old)<20 or len(old)%4 or struct.unpack_from('<I',old)[0]!=0x07230203:continue
    data=bytearray(old);i=20;count=0
    while i<len(data):
        word=struct.unpack_from('<I',data,i)[0];size=(word>>16)*4;opcode=word&0xffff
        if size<4 or i+size>len(data):raise ValueError('Invalid own cache SPIR-V: '+path.name)
        if opcode==5 and size>=12:
            text=bytes(data[i+8:i+size]).split(b'\0',1)[0]
            if text in (b'fmin',b'fmax') or text.startswith((b'fmin(',b'fmax(')):
                data[i+8]=ord('x');count+=1
        i+=size
    if count:
        backup.mkdir(exist_ok=True);target=backup/path.name
        if not target.exists():shutil.copyfile(path,target)
        path.write_bytes(data);changed.append({'file':path.name,'names':count})
(ROOT/'spirv-name-repair.json').write_text(json.dumps({'changed':changed,'scope':'OpName only; instruction words unchanged'},indent=2)+'\n')
print('Repaired cached shader names in',len(changed),'files')
