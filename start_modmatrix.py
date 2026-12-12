#!/usr/bin/env python3
"""Start the Pērkons Mod Matrix: set up everything it needs, then open it in your browser.

    python3 start_modmatrix.py          (macOS / Linux)
    py start_modmatrix.py               (Windows)

What it does, each time:
  1. checks Python (3.9 or newer)
  2. creates a private Python environment and installs this project's Python packages
     into it (when they're missing or not the versions in requirements.txt; nothing is
     installed system-wide)
  3. finds the Arm GCC compiler (needed to build mods): ARM_GCC_PREFIX, else an
     arm-none-eabi-gcc on the PATH of the version in tools/pins.json (gcc_min) or newer,
     else the one this script downloaded before. If there is none it offers to download
     one (xPack, checked against its pinned SHA-256) into ~/.perkons/toolchain
     (Windows: %LOCALAPPDATA%\\perkons\\toolchain)
  4. starts the Mod Matrix at http://127.0.0.1:6464/ and opens it

The one-line installers (install.sh, install.ps1) put perkons-re in ~/.perkons/app and
run this with --install, which also adds a launcher; there the Python environment and
the caches live beside it, in ~/.perkons/venv and ~/.perkons/cache, so they outlast updates.

The Mod Matrix gets the mods from their repos on GitHub (the list is in
kiteless/perkons-re-mods: repos.json), and downloads only the ones you build. To work on
mods from a folder on this computer instead, set PERKONS_MODS (or local.mk) to it.

Options: --yes (download without asking); the rest go to the Mod Matrix: --port N,
--no-browser, --no-intro.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
WINDOWS = platform.system() == 'Windows'
EXE = '.exe' if WINDOWS else ''
PINS = os.path.join(ROOT, 'tools', 'pins.json')
INSTALLED = os.path.exists(os.path.join(ROOT, '.installed'))     # put here by install.sh / install.ps1
TOOLS = ('gcc', 'objcopy', 'nm', 'objdump')                     # what the builds run


class Stop(Exception):
    """Setup can't go on: the message says what to do."""


def say(msg):
    print(f'[mod matrix] {msg}', flush=True)


def home():
    """This project's own folder for what it downloads."""
    if INSTALLED:
        return os.path.dirname(ROOT)
    if os.environ.get('PERKONS_HOME'):
        return os.path.abspath(os.path.expanduser(os.environ['PERKONS_HOME']))
    if WINDOWS:
        return os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'perkons')
    return os.path.expanduser('~/.perkons')


def pins():
    with open(PINS) as f:
        return json.load(f)


def ask(question, yes):
    """True to go ahead: --yes, or the user didn't say no. No terminal to ask in: False."""
    if yes:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        say(f'{question} (no terminal to ask in: run with --yes to go ahead)')
        return False
    try:
        answer = input(f'[mod matrix] {question} [Y/n] ')
    except EOFError:
        return False
    return not answer.strip().lower().startswith('n')


# -- Python packages ----------------------------------------------------------------------------

def venv_dir():
    return os.path.join(home(), 'venv') if INSTALLED else os.path.join(ROOT, '.venv')


def venv_python():
    v = venv_dir()
    return os.path.join(v, 'Scripts', 'python.exe') if WINDOWS else os.path.join(v, 'bin', 'python')


def requirements():
    """{package: version} from requirements.txt (its name==version lines)."""
    out = {}
    with open(os.path.join(ROOT, 'requirements.txt')) as f:
        for line in f:
            name, sep, version = line.split('#')[0].strip().partition('==')
            if sep:
                out[name.strip().lower()] = version.strip()
    return out


CHECK_VERSIONS = r'''
import importlib.metadata as m, json, sys
out = {}
for name in sys.argv[1:]:
    try:
        out[name] = m.version(name)
    except Exception:
        out[name] = None
print(json.dumps(out))
'''


def installed_versions(py, names):
    """{package: version or None} in the environment of `py`; None if it won't run."""
    try:
        r = subprocess.run([py, '-c', CHECK_VERSIONS, *names], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None


def setup_python():
    if sys.version_info < (3, 9):
        raise Stop(f'Python 3.9 or newer is needed (this is {platform.python_version()}). '
                   'Get it from https://www.python.org/downloads/')
    want = requirements()
    py = venv_python()
    have = installed_versions(py, list(want)) if os.path.exists(py) else None
    if have is None:
        # none yet, or one whose Python has gone (an upgraded Homebrew Python, say)
        say(f'creating a private Python environment in {venv_dir()}')
        try:
            venv.create(venv_dir(), with_pip=True, clear=os.path.exists(venv_dir()))
        except (OSError, subprocess.CalledProcessError) as e:
            raise Stop(f'Creating the Python environment failed ({e}). On Debian/Ubuntu: '
                       'sudo apt install python3-venv, then run this again.')
        have = {}
    if any(have.get(n) != v for n, v in want.items()):
        say('installing ' + ', '.join(f'{n} {v}' for n, v in want.items()) + ' into it')
        pip = [py, '-m', 'pip', 'install', '-q', '--disable-pip-version-check']
        try:
            subprocess.run(pip + ['--upgrade', 'pip'], check=True)    # an old one may not find the wheels
            subprocess.run(pip + ['-r', os.path.join(ROOT, 'requirements.txt')], check=True)
        except subprocess.CalledProcessError:
            raise Stop('Installing the Python packages failed (see above): check the internet connection, '
                       'then run this again.')
    return py


# -- the Arm compiler ---------------------------------------------------------------------------

def version_tuple(text):
    return tuple(int(x) for x in re.findall(r'\d+', text)[:3])


def gcc_version(gcc):
    """'15.2.1' (or what the compiler says), None if it doesn't run."""
    for flag in ('-dumpfullversion', '-dumpversion'):
        try:
            r = subprocess.run([gcc, flag], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return None


def platform_key():
    """The pins' name for this computer, None if there is no download for it."""
    system, machine = platform.system(), platform.machine().lower()
    arm = machine in ('arm64', 'aarch64')
    if system == 'Darwin':
        return 'darwin-arm64' if arm else 'darwin-x64'
    if system == 'Linux':
        return 'linux-arm64' if arm else 'linux-x64' if machine in ('x86_64', 'amd64') else None
    if system == 'Windows':
        return 'win32-x64'          # Windows on Arm runs it too
    return None


def own_toolchain(p):
    """The folder this script unpacks the pinned compiler into."""
    return os.path.join(home(), 'toolchain', f'xpack-{p["toolchain"]["version"]}')


def find_compiler(p):
    """(ARM_GCC_PREFIX to use, its gcc's path, version) or (None, None, why not)."""
    if os.environ.get('ARM_GCC_PREFIX'):
        prefix = os.environ['ARM_GCC_PREFIX']
        gcc = shutil.which(prefix + 'gcc')
        if gcc:
            return prefix, gcc, gcc_version(gcc)
        return None, None, f'there is no {prefix}gcc (ARM_GCC_PREFIX)'
    why = None
    gcc = shutil.which('arm-none-eabi-gcc')
    if gcc:
        v = gcc_version(gcc)
        missing = [t for t in TOOLS if not shutil.which('arm-none-eabi-' + t)]
        if missing:
            why = f'{gcc} has no arm-none-eabi-{missing[0]} beside it'
        elif v and version_tuple(v) >= version_tuple(p['gcc_min']):
            return 'arm-none-eabi-', gcc, v
        else:
            why = f'Arm GCC {v or "(no version)"} at {gcc} is older than {p["gcc_min"]}'
    bin_dir = os.path.join(own_toolchain(p), 'bin')
    own = os.path.join(bin_dir, 'arm-none-eabi-gcc' + EXE)
    if os.path.exists(own):
        return os.path.join(bin_dir, 'arm-none-eabi-'), own, gcc_version(own)
    return None, None, why


def install_commands():
    system = platform.system()
    if system == 'Darwin':
        return 'brew install arm-none-eabi-gcc arm-none-eabi-binutils   (Homebrew: https://brew.sh)'
    if system == 'Linux':
        return ('sudo apt install gcc-arm-none-eabi binutils-arm-none-eabi   (Debian/Ubuntu; other distros have '
                'similar packages. Older distros have an older one: then get it from '
                'https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases)')
    return ('install the "arm-none-eabi" toolchain from '
            'https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads and tick '
            '"Add path to environment variable"; then open a new terminal')


def download(url, dest):
    """curl where there is one (Windows 10 and later have it too): it brings its own
    certificates and progress bar; else urllib."""
    curl = shutil.which('curl')
    if curl:
        r = subprocess.run([curl, '-fL', '--retry', '3', '--progress-bar', '-o', dest, url])
        if r.returncode:
            raise Stop(f'The download of {url} failed (curl exit {r.returncode}): run this again to retry.')
        return
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(dest, 'wb') as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except OSError as e:
        raise Stop(f'The download of {url} failed ({e}): run this again to retry.')


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def is_shared_lib(name):
    return name.endswith(('.dylib', '.dll')) or '.so' in name


def keep(rel, gcc):
    """The files of the toolchain the builds use, by their path inside it ('bin/...'):
    gcc and the binutils cbuild runs, the compiler passes gcc runs, GCC's own headers
    (the mods are freestanding: no newlib), and the shared libraries beside them."""
    r = rel[:-4] if rel.endswith('.exe') else rel
    if r in ('bin/arm-none-eabi-gcc', 'bin/arm-none-eabi-objcopy', 'bin/arm-none-eabi-nm',
             'bin/arm-none-eabi-objdump', 'arm-none-eabi/bin/as', 'arm-none-eabi/bin/ld'):
        return True
    passes = f'libexec/gcc/arm-none-eabi/{gcc}/'
    if r.startswith(passes):
        rest = r[len(passes):]
        return '/' not in rest and (rest in ('cc1', 'collect2', 'lto-wrapper') or is_shared_lib(rest))
    for inc in ('include/', 'include-fixed/'):
        if r.startswith(f'lib/gcc/arm-none-eabi/{gcc}/{inc}'):
            return True
    folder, _, name = r.rpartition('/')
    return folder in ('bin', 'libexec', 'arm-none-eabi/bin') and is_shared_lib(name)




def _rel(name):
    """A path inside the archive without its one top folder ('' for the folder itself)."""
    return name.split('/', 1)[1] if '/' in name else ''


def _inside(top, rel):
    path = os.path.normpath(os.path.join(top, rel))
    return path == top or path.startswith(top + os.sep)


def _out(top, rel):
    path = os.path.join(top, *rel.split('/'))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def unpack(archive, dest, gcc):
    """Unpack the kept files of a toolchain archive (.zip or .tar.gz, one top folder,
    dropped) into dest, a new folder. Refuses anything that would land outside it."""
    os.makedirs(dest)
    top = os.path.abspath(dest)

    def check(name, rel):
        if not rel or os.path.isabs(rel) or not _inside(top, rel):
            raise Stop(f'The compiler download has a bad path: {name!r}')

    if archive.endswith('.zip'):
        with zipfile.ZipFile(archive) as z:
            for info in z.infolist():
                rel = _rel(info.filename)
                if rel and not info.is_dir() and keep(rel, gcc):
                    check(info.filename, rel)
                    with z.open(info) as src, open(_out(top, rel), 'wb') as f:
                        shutil.copyfileobj(src, f, 1 << 20)
        return
    with tarfile.open(archive, 'r:gz') as t:
        members = {m.name: m for m in t.getmembers()}
        chosen = {n: m for n, m in members.items() if not m.isdir() and keep(_rel(n), gcc)}
        todo = list(chosen.values())
        while todo:                     # a link brings its target (a library's versioned name)
            m = todo.pop()
            if m.issym():
                target = os.path.normpath(os.path.join(os.path.dirname(m.name), m.linkname)).replace(os.sep, '/')
            elif m.islnk():
                target = m.linkname
            else:
                continue
            if target in members and target not in chosen:
                chosen[target] = members[target]
                todo.append(members[target])
        links = []
        for m in sorted(chosen.values(), key=lambda m: m.offset_data):    # one pass through the gzip stream
            rel = _rel(m.name)
            check(m.name, rel)
            if m.isfile():
                with t.extractfile(m) as src, open(_out(top, rel), 'wb') as f:
                    shutil.copyfileobj(src, f, 1 << 20)
                os.chmod(os.path.join(top, *rel.split('/')), 0o755 if m.mode & 0o111 else 0o644)
            elif m.issym():
                if os.path.isabs(m.linkname) or not _inside(top, os.path.join(os.path.dirname(rel), m.linkname)):
                    raise Stop(f'The compiler download has a bad link: {m.name!r} -> {m.linkname!r}')
                links.append(m)
            elif m.islnk():
                check(m.linkname, _rel(m.linkname))
                links.append(m)
            else:
                raise Stop(f'The compiler download has an unexpected entry: {m.name!r}')
        for m in links:                 # after the files they point at
            path = _out(top, _rel(m.name))
            if m.issym():
                os.symlink(m.linkname, path)
            else:
                shutil.copy2(os.path.join(top, *_rel(m.linkname).split('/')), path)


SMOKE_C = '#include <stdint.h>\nuint32_t pk_twice(uint32_t x) { return x * 2u; }\n'


def check_toolchain(prefix):
    """None if the compiler at `prefix` compiles, links and dumps; else what went wrong."""
    with tempfile.TemporaryDirectory(prefix='pk-gcc-') as d:
        src, elf = os.path.join(d, 't.c'), os.path.join(d, 't.elf')
        with open(src, 'w') as f:
            f.write(SMOKE_C)
        for cmd in ([prefix + 'gcc', '-mcpu=cortex-m7', '-mthumb', '-mfloat-abi=hard', '-mfpu=fpv5-d16', '-Os',
                     '-ffreestanding', '-nostdlib', '-Wl,-e,pk_twice', '-o', elf, src],
                    [prefix + 'objcopy', '-O', 'binary', elf, os.path.join(d, 't.bin')],
                    [prefix + 'nm', elf],
                    [prefix + 'objdump', '-d', elf]):
            try:
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            except (OSError, subprocess.SubprocessError) as e:
                return f'{os.path.basename(cmd[0])}: {e}'
            if r.returncode:
                return f'{os.path.basename(cmd[0])}: {(r.stderr or r.stdout).strip()[:800]}'
    return None


def get_toolchain(p, yes):
    """Download the pinned compiler, check it, unpack what the builds use; its prefix."""
    tc = p['toolchain']
    pin = tc['platforms'].get(platform_key())
    if not pin:
        raise Stop(f'There is no compiler download for this computer ({platform.system()} {platform.machine()}). '
                   f'Install arm-none-eabi-gcc {p["gcc_min"]} or newer, then run this again.')
    dest = own_toolchain(p)
    if not ask(f'No Arm GCC {p["gcc_min"]} or newer found. Download Arm GCC {tc["gcc"]} '
               f'(xPack, {pin["size"] // 2**20} MB) into {dest}?', yes):
        raise Stop('To install it yourself:\n\n    ' + install_commands() + '\n\nthen run this again.')
    base = os.path.dirname(dest)
    os.makedirs(base, exist_ok=True)
    archive = os.path.join(base, pin['url'].rsplit('/', 1)[1])
    say(f'downloading Arm GCC {tc["gcc"]}')
    download(pin['url'], archive)
    got = sha256(archive)
    if got != pin['sha256']:
        os.remove(archive)
        raise Stop(f"The compiler download doesn't match its pinned SHA-256 (got {got}): not installed.")
    say('unpacking the parts the builds use')
    new = dest + '.new'
    shutil.rmtree(new, ignore_errors=True)
    try:
        unpack(archive, new, tc['gcc'])
    finally:
        os.remove(archive)
    problem = check_toolchain(os.path.join(new, 'bin', 'arm-none-eabi-'))
    if problem:
        shutil.rmtree(new, ignore_errors=True)
        raise Stop(f"The downloaded compiler doesn't run here: {problem}")
    shutil.rmtree(dest, ignore_errors=True)
    os.replace(new, dest)
    for d in os.listdir(base):          # an older pinned version
        if d.startswith('xpack-') and os.path.join(base, d) != dest:
            shutil.rmtree(os.path.join(base, d), ignore_errors=True)
    return os.path.join(dest, 'bin', 'arm-none-eabi-')


def setup_compiler(yes):
    """The environment the builds need for the compiler found or downloaded."""
    p = pins()
    prefix, gcc, version = find_compiler(p)
    if prefix is None:
        if version:
            say(version)                # why the one there is passed over
        prefix = get_toolchain(p, yes)
        gcc = prefix + 'gcc' + EXE
        version = gcc_version(gcc)
    say(f'Arm GCC {version or "(no version)"}: {gcc}')
    if prefix == 'arm-none-eabi-':
        return {}
    return {'ARM_GCC_PREFIX': prefix, 'PATH': os.path.dirname(prefix) + os.pathsep + os.environ.get('PATH', '')}


# -- launchers ----------------------------------------------------------------------------------

def _sh_quote(s):
    return "'" + s.replace("'", "'\\''") + "'"


def launcher_sh(py):
    """A shell script that starts the Mod Matrix with this Python (or another, if it has gone)."""
    script = os.path.join(ROOT, 'start_modmatrix.py')
    pys = ' '.join(_sh_quote(x) for x in (py, os.path.join(home(), 'python', 'bin', 'python3'))) + ' python3'
    return ('#!/bin/sh\n'
            '# Pērkons Mod Matrix (written by start_modmatrix.py --install)\n'
            f'for py in {pys}; do\n'
            f'  command -v "$py" >/dev/null 2>&1 && exec "$py" {_sh_quote(script)} "$@"\n'
            'done\n'
            'echo "[mod matrix] no Python found: run the install line again" >&2\n'
            'exit 1\n')


def launcher_cmd(py):
    script = os.path.join(ROOT, 'start_modmatrix.py')
    return ('@echo off\r\n'
            'rem Perkons Mod Matrix (written by start_modmatrix.py --install)\r\n'
            f'if exist "{py}" ("{py}" "{script}" %*) else (py -3 "{script}" %*)\r\n'
            'if errorlevel 1 pause\r\n')


def launcher_desktop(target):
    return ('[Desktop Entry]\n'
            'Type=Application\n'
            'Name=Pērkons Mod Matrix\n'
            'Comment=Build modded Pērkons firmware\n'
            f'Exec="{target}"\n'
            'Terminal=true\n'
            'Categories=AudioVideo;Audio;\n')


def write_launchers(py):
    """A script in the home folder, plus a menu entry: macOS ~/Applications, Windows the
    Start menu, Linux the applications menu. [(what, where)]"""
    made = []
    os.makedirs(home(), exist_ok=True)
    if WINDOWS:
        cmd = os.path.join(home(), 'modmatrix.cmd')
        with open(cmd, 'w', newline='') as f:
            f.write(launcher_cmd(py))
        made.append(('script', cmd))
        programs = os.path.join(os.environ.get('APPDATA', ''), 'Microsoft', 'Windows', 'Start Menu', 'Programs')
        if os.path.isdir(programs):
            lnk = os.path.join(programs, 'Perkons Mod Matrix.lnk')
            q = lambda s: "'" + s.replace("'", "''") + "'"       # noqa: E731  PowerShell quoting
            ps = (f'$s = (New-Object -ComObject WScript.Shell).CreateShortcut({q(lnk)}); '
                  f'$s.TargetPath = {q(cmd)}; $s.WorkingDirectory = {q(home())}; $s.Save()')
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ps], capture_output=True)
            if r.returncode == 0:
                made.append(('Start menu', lnk))
        return made
    sh = os.path.join(home(), 'modmatrix')
    with open(sh, 'w') as f:
        f.write(launcher_sh(py))
    os.chmod(sh, 0o755)
    made.append(('script', sh))
    if platform.system() == 'Darwin':
        apps = os.path.expanduser('~/Applications')
        os.makedirs(apps, exist_ok=True)
        app = os.path.join(apps, 'Perkons Mod Matrix.command')
        with open(app, 'w') as f:
            f.write(launcher_sh(py))
        os.chmod(app, 0o755)
        made.append(('Applications', app))
    else:
        apps = os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'applications')
        os.makedirs(apps, exist_ok=True)
        desktop = os.path.join(apps, 'perkons-mod-matrix.desktop')
        with open(desktop, 'w') as f:
            f.write(launcher_desktop(sh))
        made.append(('applications menu', desktop))
    return made


# -- start --------------------------------------------------------------------------------------

def mods_dir():
    """Mods on this computer to offer instead of downloading them (a developer's clone):
    PERKONS_MODS, else local.mk's; None: the mods come from GitHub."""
    if os.environ.get('PERKONS_MODS'):
        return os.environ['PERKONS_MODS']
    local_mk = os.path.join(ROOT, 'local.mk')
    if os.path.exists(local_mk):
        with open(local_mk) as f:
            for line in f:
                key, _, value = line.partition('=')
                if key.strip() == 'PERKONS_MODS' and value.strip():
                    path = value.strip()
                    return path if os.path.isabs(path) else os.path.normpath(os.path.join(ROOT, path))
    return None


def main(argv):
    install = '--install' in argv
    yes = '--yes' in argv or bool(os.environ.get('PERKONS_YES'))
    passed = [a for a in argv if a not in ('--install', '--yes')]
    try:
        py = setup_python()
        env = dict(os.environ, **setup_compiler(yes))
        if install:
            # the Python as the installer found it (a stable /opt/homebrew/bin/python3, not
            # the versioned path it resolves to)
            made = write_launchers(os.environ.get('PERKONS_PYTHON') or sys.executable)
    except Stop as e:
        print(f'\n[mod matrix] {e}\n', file=sys.stderr, flush=True)
        return 1
    if INSTALLED:
        env.setdefault('PERKONS_CACHE', os.path.join(home(), 'cache'))
    if install:
        for what, where in made:
            say(f'{what}: {where}')
        say('next time, start it from there' + ('; to update, run the install line again' if INSTALLED else ''))
    mods = mods_dir()
    if mods:
        env['PERKONS_MODS'] = mods
    say(f'mods on this computer: {mods}' if mods else 'mods: from their repos on GitHub')
    if os.environ.get('PERKONS_NO_START'):
        return 0
    say('starting; press Ctrl-C in this window to stop')
    try:
        return subprocess.call([py, os.path.join(ROOT, 'tools', 'modmatrix.py'), *passed], env=env)
    except KeyboardInterrupt:
        return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
