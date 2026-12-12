#!/usr/bin/env python3
"""Pin the downloads the installer may fetch: writes tools/pins.json and the Python pins
in install.sh and install.ps1 (between their "pins: begin" / "pins: end" lines).

  pin.py [--xpack 15.2.1-1.1] [--python 3.12.16+20261026] [--gcc-min 14.2]

Leaving one out keeps what pins.json has. For each platform it reads the release's size
and SHA-256 from GitHub (xPack's .sha files, python-build-standalone's SHA256SUMS);
the installer then refuses any download that doesn't match.

  toolchain  xPack GNU Arm Embedded GCC, only when no arm-none-eabi-gcc of gcc_min or
             newer is installed
  python     python-build-standalone (install_only_stripped), only when no Python 3.9 or
             newer with venv is installed
"""
import argparse
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINS = os.path.join(ROOT, 'tools', 'pins.json')
PLATFORMS = ('darwin-arm64', 'darwin-x64', 'linux-x64', 'linux-arm64', 'win32-x64')

XPACK = 'xpack-dev-tools/arm-none-eabi-gcc-xpack'
XPACK_FILE = 'xpack-arm-none-eabi-gcc-{v}-{p}.{ext}'
PBS = 'astral-sh/python-build-standalone'
PBS_TRIPLE = {'darwin-arm64': 'aarch64-apple-darwin', 'darwin-x64': 'x86_64-apple-darwin',
              'linux-x64': 'x86_64-unknown-linux-gnu', 'linux-arm64': 'aarch64-unknown-linux-gnu',
              'win32-x64': 'x86_64-pc-windows-msvc'}
PBS_FILE = 'cpython-{v}+{r}-{t}-install_only_stripped.tar.gz'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'perkons-re-pin'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def assets(repo, tag):
    rel = json.loads(get(f'https://api.github.com/repos/{repo}/releases/tags/{tag}'))
    return {a['name']: (a['browser_download_url'], a['size']) for a in rel['assets']}


def pin(files, name, sha):
    if name not in files:
        sys.exit(f'{name}: not in the release')
    url, size = files[name]
    if not re.fullmatch(r'[0-9a-f]{64}', sha):
        sys.exit(f'{name}: bad SHA-256 {sha!r}')
    return {'url': url, 'sha256': sha, 'size': size}


def pin_xpack(version):
    files = assets(XPACK, f'v{version}')
    out = {}
    for p in PLATFORMS:
        name = XPACK_FILE.format(v=version, p=p, ext='zip' if p.startswith('win') else 'tar.gz')
        out[p] = pin(files, name, get(files[name + '.sha'][0]).decode().split()[0])
    return {'name': 'xPack GNU Arm Embedded GCC', 'version': version, 'gcc': version.split('-')[0],
            'platforms': out}


def pin_python(spec):
    version, release = spec.split('+')
    files = assets(PBS, release)
    sums = {}
    for line in get(files['SHA256SUMS'][0]).decode().splitlines():
        sha, _, name = line.partition('  ')
        sums[name.strip()] = sha
    out = {}
    for p in PLATFORMS:
        name = PBS_FILE.format(v=version, r=release, t=PBS_TRIPLE[p])
        out[p] = pin(files, name, sums.get(name, ''))
    return {'version': version, 'release': release, 'platforms': out}


def sh_block(py):
    lines = [f'PY_VERSION={py["version"]}', 'py_pin() {', '  case "$1" in']
    for p, d in py['platforms'].items():
        if not p.startswith('win'):
            lines.append(f'    {p}) echo "{d["url"]} {d["sha256"]} {d["size"]}" ;;')
    lines += ['  esac', '}']
    return lines


def ps1_block(py):
    d = py['platforms']['win32-x64']
    return [f"$PyVersion = '{py['version']}'",
            f"$PyPin = @{{ Url = '{d['url']}'; Sha256 = '{d['sha256']}'; Size = {d['size']} }}"]


def rewrite(path, block):
    """Replace the lines between '# pins: begin' and '# pins: end' in an installer."""
    with open(path, newline='') as f:
        text = f.read()
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.split(nl)
    begin = next(i for i, l in enumerate(lines) if l.startswith('# pins: begin'))
    end = next(i for i, l in enumerate(lines) if l.startswith('# pins: end'))
    lines[begin + 1:end] = block
    with open(path, 'w', newline='') as f:
        f.write(nl.join(lines))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--xpack', help='xPack release, e.g. 15.2.1-1.1')
    ap.add_argument('--python', help='python-build-standalone build, e.g. 3.12.16+20261026')
    ap.add_argument('--gcc-min', help='oldest installed arm-none-eabi-gcc to use, e.g. 14.2')
    a = ap.parse_args()
    old = {}
    if os.path.exists(PINS):
        with open(PINS) as f:
            old = json.load(f)
    # a version already pinned keeps its hashes: a release whose files changed since is
    # exactly what pinning is there to catch
    tc, py = old.get('toolchain'), old.get('python')
    if a.xpack and (not tc or tc['version'] != a.xpack):
        tc = pin_xpack(a.xpack)
    if a.python and (not py or f'{py["version"]}+{py["release"]}' != a.python):
        py = pin_python(a.python)
    if not tc or not py:
        sys.exit('nothing pinned yet: give --xpack and --python')
    pins = {
        '_comment': 'Written by tools/pin.py: what the installer may download, each checked against its '
                    'SHA-256. gcc_min: the oldest arm-none-eabi-gcc already installed that is used instead.',
        'gcc_min': a.gcc_min or old.get('gcc_min', '14.2'),
        'toolchain': tc,
        'python': py,
    }
    with open(PINS, 'w') as f:
        json.dump(pins, f, indent=1)
        f.write('\n')
    rewrite(os.path.join(ROOT, 'install.sh'), sh_block(pins['python']))
    rewrite(os.path.join(ROOT, 'install.ps1'), ps1_block(pins['python']))
    print(f'pinned xPack {pins["toolchain"]["version"]}, Python {pins["python"]["version"]}'
          f'+{pins["python"]["release"]}, gcc_min {pins["gcc_min"]}')


if __name__ == '__main__':
    main()
