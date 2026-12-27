"""Rebuild support libraries from signed-index-locked Debian sources on trixie."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import urllib.request

HERE = Path(__file__).resolve().parent
OUT = Path('/os-security')
ROOT = Path('/tmp/sonovect-support-build')


def build(name, spec):
    for item in spec['files']:
        path = ROOT / item['name']
        with urllib.request.urlopen(item['url'], timeout=180) as response, path.open('xb') as target:
            shutil.copyfileobj(response, target)
        if path.stat().st_size != item['size'] or hashlib.sha256(path.read_bytes()).hexdigest() != item['sha256']:
            raise RuntimeError('Support source integrity mismatch: ' + path.name)
    descriptor, = [item['name'] for item in spec['files'] if item['name'].endswith('.dsc')]
    subprocess.run(['dpkg-source', '-x', descriptor], cwd=ROOT, check=True)
    directory = ROOT / spec['directory']
    if name == 'xz-utils':
        control = directory / 'debian/control'
        text = control.read_text()
        if text.count('debhelper-compat (= 14)') != 1:
            raise RuntimeError('Unexpected debhelper requirement')
        control.write_text(text.replace('debhelper-compat (= 14)', 'debhelper-compat (= 13)'))
    log = directory / 'debian/changelog'
    log.write_text(f"{name} ({spec['version']}) trixie; urgency=high\n\n"
                   '  * Rebuild for Debian 13 with stable debhelper and no Python bindings.\n\n'
                   ' -- Sonovect contributors <noreply@example.invalid>  Sun, 27 Dec 2026 11:00:00 +0000\n\n'
                   + log.read_text())
    subprocess.run(['dpkg-source', '-b', spec['directory']], cwd=ROOT, check=True)
    env = dict(os.environ, DEB_BUILD_OPTIONS='parallel=3 nocheck nodoc',
               DEB_BUILD_PROFILES='nocheck nodoc noudeb nopython')
    subprocess.run(['dpkg-buildpackage', '-B', '-uc', '-us', '-d', '-j3'], cwd=directory, env=env, check=True)


def main():
    ROOT.mkdir()
    for name, spec in json.loads((HERE / 'support-lock.json').read_text()).items():
        build(name, spec)
    records = json.loads((OUT / 'packages.json').read_text())
    for name in ('liblzma5', 'libseccomp2'):
        path, = ROOT.glob(name + '_*_amd64.deb')
        shutil.copyfile(path, OUT / 'runtime' / path.name)
        records.append(dict(package=name, file=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    for path in ROOT.iterdir():
        if path.is_file() and ('.orig.' in path.name or ('sonovect13.' in path.name and
                (path.name.endswith('.dsc') or '.debian.tar.' in path.name))):
            shutil.copyfile(path, OUT / 'source' / path.name)
    for name in ('support.py', 'support-lock.json'):
        shutil.copyfile(HERE / name, OUT / 'source/recipe' / name)
    (OUT / 'packages.json').write_text(json.dumps(records, indent=2) + '\n')


if __name__ == '__main__':
    main()
