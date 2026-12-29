#!/bin/zsh
set -e
cd -- "${0:A:h}"
/usr/bin/python3 "$PWD/preflight.py"
cx_root=$(/usr/bin/python3 "$PWD/settings.py" cx-root)
runtime=$(/usr/bin/python3 "$PWD/settings.py" python-runtime)
bottle=$(/usr/bin/python3 "$PWD/settings.py" bottle)
[[ -f "$runtime" ]] || { print -u2 'Windows Python runtime missing; see README.md'; exit 2; }
[[ -f "$bottle/cxbottle.conf" ]] || { print -u2 'Private bottle missing; see README.md'; exit 2; }
mkdir -p runs
export WINEDEBUG=-all CX_DEBUGMSG=-all SNAP_POC_ROLE=controller SNAP_POC_DIRECTORY="$PWD/runs"
"$cx_root/bin/wine" --bottle "$bottle" --ux-app "$PWD/integration_exec" --unix-call "$PWD/unixcall-modules" "$cx_root/bin/wineloader" "$runtime" -u "$PWD/launch_live.py" "$@" > live-session.log 2>&1
print 'Session ended. Local results: runs/'
