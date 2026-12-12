"""The installer: tools/pins.json and the pins in install.sh / install.ps1, the compiler
search, the trimmed unpacking of a toolchain archive, the checksum check, the launchers."""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from unittest import mock

import start_modmatrix as smm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import pin  # noqa: E402

POSIX = os.name == 'posix'


class TestPins(unittest.TestCase):
    def setUp(self):
        self.pins = smm.pins()

    def test_every_platform_pinned(self):
        for kind in ('toolchain', 'python'):
            plats = self.pins[kind]['platforms']
            self.assertEqual(set(plats), set(pin.PLATFORMS), kind)
            for p, d in plats.items():
                self.assertRegex(d['sha256'], r'^[0-9a-f]{64}$', f'{kind} {p}')
                self.assertTrue(d['url'].startswith('https://github.com/'), f'{kind} {p}')
                self.assertGreater(d['size'], 1 << 20, f'{kind} {p}')
        tc = self.pins['toolchain']
        for d in tc['platforms'].values():
            self.assertIn(f'/v{tc["version"]}/', d['url'])
        self.assertTrue(tc['version'].startswith(tc['gcc']))
        self.assertLessEqual(smm.version_tuple(self.pins['gcc_min']), smm.version_tuple(tc['gcc']))

    def test_installers_carry_the_python_pins(self):
        for name, block in (('install.sh', pin.sh_block), ('install.ps1', pin.ps1_block)):
            with open(os.path.join(ROOT, name)) as f:
                lines = f.read().splitlines()
            begin = next(i for i, l in enumerate(lines) if l.startswith('# pins: begin'))
            end = next(i for i, l in enumerate(lines) if l.startswith('# pins: end'))
            self.assertEqual(lines[begin + 1:end], block(self.pins['python']), f'{name}: run tools/pin.py')

    @unittest.skipUnless(shutil.which('sh'), 'no sh')
    def test_install_sh_parses(self):
        r = subprocess.run(['sh', '-n', os.path.join(ROOT, 'install.sh')], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestHelpers(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(smm.version_tuple('15.2.1'), (15, 2, 1))
        self.assertEqual(smm.version_tuple('13'), (13,))
        self.assertLess(smm.version_tuple('13.2.1'), smm.version_tuple('14.2'))
        self.assertGreaterEqual(smm.version_tuple('14.2.1'), smm.version_tuple('14.2'))

    def test_requirements(self):
        want = smm.requirements()
        self.assertEqual(set(want), {'capstone', 'unicorn'})
        for v in want.values():
            self.assertRegex(v, r'^\d+(\.\d+)*$')

    def test_no_terminal_no_download(self):
        with mock.patch.object(sys, 'stdin', io.StringIO('')), mock.patch.object(smm, 'say'):
            self.assertFalse(smm.ask('Download?', yes=False))
        self.assertTrue(smm.ask('Download?', yes=True))

    def test_platform_keys_are_pinned(self):
        plats = smm.pins()['toolchain']['platforms']
        for system, machine in (('Darwin', 'arm64'), ('Darwin', 'x86_64'), ('Linux', 'x86_64'), ('Linux', 'aarch64'),
                                ('Windows', 'AMD64'), ('Windows', 'ARM64')):
            with mock.patch('platform.system', return_value=system), mock.patch('platform.machine', return_value=machine):
                self.assertIn(smm.platform_key(), plats, (system, machine))

    def test_keep(self):
        g = '15.2.1'
        for rel in ('bin/arm-none-eabi-gcc', 'bin/arm-none-eabi-gcc.exe', 'bin/arm-none-eabi-objdump',
                    'arm-none-eabi/bin/as', 'arm-none-eabi/bin/ld.exe', f'libexec/gcc/arm-none-eabi/{g}/cc1',
                    f'libexec/gcc/arm-none-eabi/{g}/cc1.exe', f'libexec/gcc/arm-none-eabi/{g}/liblto_plugin.so',
                    f'libexec/gcc/arm-none-eabi/{g}/libgmp-10.dll', f'lib/gcc/arm-none-eabi/{g}/include/stdint.h',
                    f'lib/gcc/arm-none-eabi/{g}/include-fixed/README', 'libexec/libz.1.dylib',
                    'libexec/libmpfr.so.6', 'bin/libzstd.dll', 'arm-none-eabi/bin/libstdc++-6.dll'):
            self.assertTrue(smm.keep(rel, g), rel)
        for rel in ('bin/arm-none-eabi-gdb', 'bin/arm-none-eabi-g++', 'bin/DLLs/python313.dll',
                    f'libexec/gcc/arm-none-eabi/{g}/cc1plus', f'libexec/gcc/arm-none-eabi/{g}/lto1',
                    f'libexec/gcc/arm-none-eabi/{g}/plugin/gengtype', f'lib/gcc/arm-none-eabi/{g}/libgcc.a',
                    f'lib/gcc/arm-none-eabi/{g}/plugin/include/tree.h', 'arm-none-eabi/lib/libc.a',
                    'arm-none-eabi/include/string.h', 'share/doc/gcc/index.html', 'libexec/gcc/arm-none-eabi/14.2.1/cc1'):
            self.assertFalse(smm.keep(rel, g), rel)


def _tar(path, entries):
    """entries: (name, kind, data or link target), kind file|exe|sym|hard."""
    with tarfile.open(path, 'w:gz') as t:
        for name, kind, x in entries:
            info = tarfile.TarInfo(name)
            if kind in ('file', 'exe'):
                info.size, info.mode = len(x), 0o755 if kind == 'exe' else 0o644
                t.addfile(info, io.BytesIO(x))
            else:
                info.type = tarfile.SYMTYPE if kind == 'sym' else tarfile.LNKTYPE
                info.linkname = x
                t.addfile(info)


class TestUnpack(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pk-unpack-')
        self.archive = os.path.join(self.tmp, 'tc.tar.gz')
        self.dest = os.path.join(self.tmp, 'out')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def files(self):
        out = set()
        for d, _, names in os.walk(self.dest):
            for n in names:
                out.add(os.path.relpath(os.path.join(d, n), self.dest).replace(os.sep, '/'))
        return out

    @unittest.skipUnless(POSIX, 'symlinks')
    def test_tar_keeps_what_builds_use(self):
        top = 'xpack-arm-none-eabi-gcc-15.2.1-1.1/'
        _tar(self.archive, [
            (top + 'bin/arm-none-eabi-gcc-15.2.1', 'exe', b'gcc'),
            (top + 'bin/arm-none-eabi-gcc', 'sym', 'arm-none-eabi-gcc-15.2.1'),
            (top + 'bin/arm-none-eabi-gdb', 'exe', b'gdb'),
            (top + 'arm-none-eabi/bin/as', 'exe', b'as'),
            (top + 'arm-none-eabi/bin/ld.bfd', 'exe', b'ld'),
            (top + 'arm-none-eabi/bin/ld', 'hard', top + 'arm-none-eabi/bin/ld.bfd'),
            (top + 'libexec/libz.1.3.2.dylib', 'file', b'z'),
            (top + 'libexec/libz.1.dylib', 'sym', 'libz.1.3.2.dylib'),
            (top + 'lib/gcc/arm-none-eabi/15.2.1/include/stdint.h', 'file', b'h'),
            (top + 'arm-none-eabi/lib/libc.a', 'file', b'newlib'),
        ])
        smm.unpack(self.archive, self.dest, '15.2.1')
        self.assertEqual(self.files(), {
            'bin/arm-none-eabi-gcc', 'bin/arm-none-eabi-gcc-15.2.1', 'arm-none-eabi/bin/as', 'arm-none-eabi/bin/ld',
            'arm-none-eabi/bin/ld.bfd', 'libexec/libz.1.3.2.dylib', 'libexec/libz.1.dylib',
            'lib/gcc/arm-none-eabi/15.2.1/include/stdint.h'})
        gcc = os.path.join(self.dest, 'bin', 'arm-none-eabi-gcc')
        self.assertTrue(os.path.islink(gcc))
        with open(gcc, 'rb') as f:
            self.assertEqual(f.read(), b'gcc')
        self.assertTrue(os.access(gcc, os.X_OK))
        with open(os.path.join(self.dest, 'arm-none-eabi', 'bin', 'ld'), 'rb') as f:
            self.assertEqual(f.read(), b'ld')

    def test_tar_refuses_paths_outside(self):
        _tar(self.archive, [('top/lib/gcc/arm-none-eabi/15.2.1/include/../../../../../../x', 'file', b'x')])
        with self.assertRaises(smm.Stop):
            smm.unpack(self.archive, self.dest, '15.2.1')

    def test_tar_refuses_links_outside(self):
        _tar(self.archive, [('top/bin/arm-none-eabi-gcc', 'sym', '/usr/bin/evil')])
        with self.assertRaises(smm.Stop):
            smm.unpack(self.archive, self.dest, '15.2.1')
        shutil.rmtree(self.dest)
        _tar(self.archive, [('top/libexec/libz.1.dylib', 'sym', '../../../etc/passwd')])
        with self.assertRaises(smm.Stop):
            smm.unpack(self.archive, self.dest, '15.2.1')

    def test_zip(self):
        archive = os.path.join(self.tmp, 'tc.zip')
        top = 'xpack-arm-none-eabi-gcc-15.2.1-1.1/'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr(top + 'bin/arm-none-eabi-gcc.exe', b'gcc')
            z.writestr(top + 'bin/libzstd.dll', b'z')
            z.writestr(top + 'bin/DLLs/python313.dll', b'py')
            z.writestr(top + 'libexec/gcc/arm-none-eabi/15.2.1/cc1.exe', b'cc1')
            z.writestr(top + 'share/doc/x.html', b'doc')
        smm.unpack(archive, self.dest, '15.2.1')
        self.assertEqual(self.files(), {'bin/arm-none-eabi-gcc.exe', 'bin/libzstd.dll',
                                        'libexec/gcc/arm-none-eabi/15.2.1/cc1.exe'})
        shutil.rmtree(self.dest)
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('top/lib/gcc/arm-none-eabi/15.2.1/include/../../../../../../x', b'x')
        with self.assertRaises(smm.Stop):
            smm.unpack(archive, self.dest, '15.2.1')


@unittest.skipUnless(POSIX, 'shell-script stand-ins for the compiler')
class TestFindCompiler(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='pk-gcc-')
        self.bin = os.path.join(self.tmp, 'bin')
        os.makedirs(self.bin)
        self.env = mock.patch.dict(os.environ, {'PATH': self.bin, 'PERKONS_HOME': os.path.join(self.tmp, 'home')})
        self.env.start()
        os.environ.pop('ARM_GCC_PREFIX', None)
        self.installed = mock.patch.object(smm, 'INSTALLED', False)     # never a real install's folder
        self.installed.start()
        self.pins = {'gcc_min': '14.2', 'toolchain': {'version': '15.2.1-1.1', 'gcc': '15.2.1', 'platforms': {}}}

    def tearDown(self):
        self.installed.stop()
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake(self, folder, version, tools=smm.TOOLS):
        os.makedirs(folder, exist_ok=True)
        for t in tools:
            path = os.path.join(folder, 'arm-none-eabi-' + t)
            with open(path, 'w') as f:
                f.write(f'#!/bin/sh\necho {version}\n')
            os.chmod(path, 0o755)

    def test_none(self):
        self.assertEqual(smm.find_compiler(self.pins), (None, None, None))

    def test_new_enough_on_path(self):
        self.fake(self.bin, '16.2.0')
        prefix, gcc, version = smm.find_compiler(self.pins)
        self.assertEqual((prefix, gcc, version), ('arm-none-eabi-', os.path.join(self.bin, 'arm-none-eabi-gcc'), '16.2.0'))

    def test_too_old_on_path(self):
        self.fake(self.bin, '13.2.1')
        prefix, _, why = smm.find_compiler(self.pins)
        self.assertIsNone(prefix)
        self.assertIn('13.2.1', why)
        self.assertIn('older than 14.2', why)

    def test_binutils_missing(self):
        self.fake(self.bin, '15.2.1', tools=('gcc',))
        prefix, _, why = smm.find_compiler(self.pins)
        self.assertIsNone(prefix)
        self.assertIn('objcopy', why)

    def test_too_old_falls_back_to_own(self):
        self.fake(self.bin, '13.2.1')
        own = os.path.join(smm.own_toolchain(self.pins), 'bin')
        self.fake(own, '15.2.1')
        prefix, gcc, version = smm.find_compiler(self.pins)
        self.assertEqual(prefix, os.path.join(own, 'arm-none-eabi-'))
        self.assertEqual(version, '15.2.1')

    def test_prefix_wins(self):
        self.fake(self.bin, '16.2.0')
        other = os.path.join(self.tmp, 'other')
        self.fake(other, '14.2.1')
        with mock.patch.dict(os.environ, {'ARM_GCC_PREFIX': os.path.join(other, 'arm-none-eabi-')}):
            prefix, _, version = smm.find_compiler(self.pins)
        self.assertEqual((prefix, version), (os.path.join(other, 'arm-none-eabi-'), '14.2.1'))

    def test_download_refused_on_bad_checksum(self):
        key = smm.platform_key()
        self.pins['toolchain']['platforms'][key] = {'url': 'https://example.invalid/tc.tar.gz', 'sha256': '0' * 64,
                                                    'size': 300 << 20}

        def fake_download(url, dest):
            with open(dest, 'wb') as f:
                f.write(b'not the toolchain')

        with mock.patch.object(smm, 'download', fake_download), mock.patch.object(smm, 'say'):
            with self.assertRaises(smm.Stop) as e:
                smm.get_toolchain(self.pins, yes=True)
        self.assertIn('SHA-256', str(e.exception))
        self.assertFalse(os.path.exists(smm.own_toolchain(self.pins)))
        self.assertEqual(os.listdir(os.path.dirname(smm.own_toolchain(self.pins))), [])

    def test_declined_says_how_to_install(self):
        self.pins['toolchain']['platforms'][smm.platform_key()] = {'url': 'u/tc.tar.gz', 'sha256': '0' * 64, 'size': 1}
        with mock.patch.object(smm, 'ask', return_value=False):
            with self.assertRaises(smm.Stop) as e:
                smm.get_toolchain(self.pins, yes=False)
        self.assertIn('install it yourself', str(e.exception))


@unittest.skipUnless(POSIX, 'sh launchers')
class TestLaunchers(unittest.TestCase):
    def test_sh_launcher_quotes(self):
        tmp = tempfile.mkdtemp(prefix="pk-it's here-")
        try:
            py = os.path.join(tmp, 'py')
            with open(py, 'w') as f:
                f.write('#!/bin/sh\nprintf "%s|" "$@"\n')
            os.chmod(py, 0o755)
            launcher = os.path.join(tmp, 'modmatrix')
            with open(launcher, 'w') as f:
                f.write(smm.launcher_sh(py))
            os.chmod(launcher, 0o755)
            r = subprocess.run([launcher, '--port', '7000'], capture_output=True, text=True)
            self.assertEqual(r.stdout, f'{os.path.join(smm.ROOT, "start_modmatrix.py")}|--port|7000|')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_desktop_entry(self):
        text = smm.launcher_desktop('/home/me/.perkons/modmatrix')
        self.assertIn('Exec="/home/me/.perkons/modmatrix"', text)
        self.assertIn('Terminal=true', text)


class TestDesktopAppContract(unittest.TestCase):
    """remixed123's Mod Matrix Desktop downloads perkons-re and runs tools/modmatrix.py with its own
    Python and compiler (ARM_GCC_PREFIX): none of the installer may sit in that path."""

    def test_modmatrix_doesnt_use_the_installer(self):
        for f in ('tools/modmatrix.py', 'tools/build.py', 'tools/perkons/cbuild.py', 'tools/perkons/srchash.py'):
            with open(os.path.join(ROOT, f)) as fh:
                text = fh.read()
            self.assertNotIn('start_modmatrix', text, f)
            self.assertNotIn('pins.json', text, f)

    def test_prefix_reaches_the_builds(self):
        code = ('import os, sys; sys.path.insert(0, "tools"); from perkons import cbuild; '
                'print(cbuild.TOOLCHAIN)')
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=ROOT,
                           env=dict(os.environ, ARM_GCC_PREFIX='/x/bin/arm-none-eabi-'))
        self.assertEqual(r.stdout.strip(), '/x/bin/arm-none-eabi-', r.stderr)


if __name__ == '__main__':
    unittest.main()
