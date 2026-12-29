"""Add one native CrossOver menu; the selected bottle only holds the icon."""
import argparse,shlex,subprocess
from settings import ROOT,crossover_root
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--menu-bottle',required=True,help='existing bottle shown in CrossOver; only its menu is changed')
args=parser.parse_args()
subprocess.run([str(crossover_root()/'bin/cxmenu'),'--bottle',args.menu_bottle,'--utf8',
    '--create','StartMenu/Xianjue CrossOver Compatibility','--type','raw',
    '--description','Xianjue CrossOver Compatibility (isolated bottle)',
    '--command',shlex.quote(str(ROOT/'run-live.command')),'--mode','install','--install'],check=True)
print('Created the menu icon. It invokes the full launcher, not the game EXE directly.')
