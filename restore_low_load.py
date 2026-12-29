"""Restore only recorded comparison settings, after normal game exit."""
from pathlib import Path
import json,re
root=Path(__file__).resolve().parent
if (root/'active-session.json').exists():
    active=json.loads((root/'active-session.json').read_text())
    run_name=active['directory'].replace('\\','/').rsplit('/',1)[-1]
    if not (root/'runs'/run_name/'results.json').exists():
        raise SystemExit('Save and exit the test game normally before restoring settings.')
profile=json.loads((root/'performance-profile.json').read_text())
ini=root/'game-copy/mhgurecomp.ini';text=ini.read_bytes().decode('utf-8-sig')
for key,values in profile['changes'].items():
    current=re.findall(r'(?m)^'+re.escape(key)+r'\s*=\s*([^\r\n]+)',text)
    if current not in ([values['before']],[values['after']]):
        raise SystemExit('Preserving unexpected user change: '+key)
for key,values in profile['changes'].items():
    text=re.sub(r'(?m)^('+re.escape(key)+r'\s*=\s*)[^\r\n]+',lambda m:m[1]+values['before'],text)
ini.write_bytes(text.encode('utf-8'))
print('Restored recorded comparison settings; other configuration preserved.')
