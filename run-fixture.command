#!/bin/zsh
set -e
cd -- "${0:A:h}"
cx_root=$(/usr/bin/python3 "$PWD/settings.py" cx-root)
runtime=$(/usr/bin/python3 "$PWD/settings.py" python-runtime)
bottle=$(/usr/bin/python3 "$PWD/settings.py" bottle)
mkdir -p runs
export WINEDEBUG=-all CX_DEBUGMSG=-all SNAP_POC_ROLE=fixture SNAP_POC_DIRECTORY="$PWD/runs"
exec "$cx_root/bin/wine" --bottle "$bottle" --ux-app "$PWD/integration_exec" --unix-call "$PWD/unixcall-modules" "$cx_root/bin/wineloader" "$runtime" -u "$PWD/test_capture.py"
