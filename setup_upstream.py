"""Fetch exact source revision; never silently modify a user's dirty clone."""
from pathlib import Path
import subprocess
from engine import UPSTREAM, UPSTREAM_SHA

def git(*args):
    return subprocess.check_output(['git',*map(str,args)],text=True).strip()

if not UPSTREAM.exists():
    subprocess.run(['git','clone','--filter=blob:none','--no-checkout','https://github.com/z2911902/ROItemSearchApp.git',str(UPSTREAM)],check=True)
    subprocess.run(['git','-C',str(UPSTREAM),'checkout','--detach',UPSTREAM_SHA],check=True)
else:
    if git('-C',UPSTREAM,'status','--porcelain'):
        raise SystemExit('Existing upstream directory is dirty; refusing checkout.')
    if git('-C',UPSTREAM,'rev-parse','HEAD')!=UPSTREAM_SHA:
        raise SystemExit(f'Existing upstream revision differs; use a fresh directory or explicitly checkout {UPSTREAM_SHA}.')
if git('-C',UPSTREAM,'rev-parse','HEAD')!=UPSTREAM_SHA:
    raise SystemExit('Upstream commit mismatch')
print('Pinned upstream source and license:',UPSTREAM,UPSTREAM_SHA)
