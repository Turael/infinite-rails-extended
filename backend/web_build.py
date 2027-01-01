"""Publish a validated Nuxt output without touching the previous build on failure."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / 'webapp'
PUBLIC = APP / '.published'
STAMP = APP / '.build.json'


def digest(paths):
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.relative_to(APP).as_posix().encode())
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def build():
    os.chdir(APP)
    deps = [APP / k for k in ('package.json', 'pnpm-lock.yaml', '.npmrc')]
    sources = [p for p in APP.iterdir() if p.is_file() and p.suffix in ('.ts','.json','.mjs') and p != STAMP]
    for folder in ('app','public','server','shared','layers'):
        sources.extend(p for p in (APP / folder).rglob('*') if p.is_file())
    state = dict(deps=digest(deps), source=digest(set(sources + deps)))
    old = json.loads(STAMP.read_text()) if STAMP.exists() else {}
    suffix = '.cmd' if os.name == 'nt' else ''
    installed = (APP/'node_modules/.bin'/('nuxt'+suffix)).exists()
    if old == state and installed and (PUBLIC/'index.html').exists() and (PUBLIC/'_nuxt').is_dir() and (APP/'.output/public/index.html').exists():
        return
    local = APP/'.tools/node_modules'
    if os.name == 'nt':
        os.environ['PATH'] = os.pathsep.join([str(local/'node-win-x64/bin'),str(local/'.bin'),os.environ['PATH']])
    if not shutil.which('node') or subprocess.check_output(['node','-p','process.versions.node.split(".")[0]']).strip()!=b'24':
        raise RuntimeError('Node.js 24 erforderlich. Siehe webapp/README.md')
    pnpm = shutil.which('pnpm'+suffix)
    if not pnpm:
        raise RuntimeError('pnpm 10 erforderlich')
    deps_stamp=APP/'node_modules/.rails-deps'
    if not installed or not deps_stamp.exists() or deps_stamp.read_text()!=state['deps']:
        subprocess.run([pnpm,'install','--frozen-lockfile'],check=True)
        deps_stamp.write_text(state['deps'])
    subprocess.run([pnpm,'generate'],check=True)
    output = APP/'.output/public'
    if not (output/'index.html').stat().st_size or not list((output/'_nuxt').glob('*.js')):
        raise RuntimeError('Build unvollständig')
    with tempfile.TemporaryDirectory(dir=APP) as stage:
        backup = Path(stage)/'previous'
        ready = Path(stage)/'ready'
        shutil.copytree(output,ready)
        if PUBLIC.exists():
            PUBLIC.rename(backup)
        try:
            ready.rename(PUBLIC)
        except OSError:
            if backup.exists():
                backup.rename(PUBLIC)
            raise
    tmp = STAMP.with_suffix('.tmp')
    tmp.write_text(json.dumps(state))
    tmp.replace(STAMP)


if __name__ == '__main__':
    try:
        build()
    except Exception as error:
        print('Build fehlgeschlagen:',error,file=sys.stderr)
        sys.exit(1)
