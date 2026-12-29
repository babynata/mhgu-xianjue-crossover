"""Cheap host-memory admission check; fail closed if measurement is unavailable."""
import json
from pathlib import Path
import re
import subprocess
import time

root = Path(__file__).resolve().parent
result = {'minimum_reported_free_percent': 20, 'allowed': False, 'unix_time': time.time()}
try:
    command = subprocess.run(['/usr/bin/memory_pressure', '-Q'], capture_output=True,
                             text=True, timeout=3, check=True)
    match = re.search(r'System-wide memory free percentage:\s*(\d+)%', command.stdout)
    if not match:
        raise RuntimeError('Memory-pressure report format unavailable')
    result['reported_free_percent'] = int(match.group(1))
    result['allowed'] = result['reported_free_percent'] >= 20
except Exception as error:
    result['error'] = repr(error)
(root / 'host-preflight.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
raise SystemExit(0 if result['allowed'] else 1)
