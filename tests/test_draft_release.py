"""Exercise the release workflow without contacting GitHub or pushing tags.

Run under Linux/WSL: python3 -m unittest discover -s tests -v
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class DraftReleaseTest(unittest.TestCase):
    def test_draft_assets_notes_and_tag(self):
        script = Path(__file__).resolve().parents[1] / 'scripts/draft-release.sh'
        real_git = shutil.which('git')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = root / 'repo'
            repo.mkdir()

            def git(*args):
                return subprocess.check_output([real_git, *args], cwd=repo, text=True).strip()

            git('init', '-q')
            git('config', 'user.name', 'Release Test')
            git('config', 'user.email', 'test@example.com')
            git('remote', 'add', 'origin', 'git@github.com:markwal/OctoPrint-GPX')
            (repo / 'scripts').mkdir()
            shutil.copyfile(script, repo / 'scripts/draft-release.sh')
            (repo / '.gitignore').write_text('dist/\nbuild/\nGPX/build/\n')
            (repo / 'GPX').mkdir()
            configure = repo / 'GPX/configure'
            configure.write_text('#!/bin/sh\nmkdir -p src/shared\necho config > src/shared/config.h\n')
            configure.chmod(0o755)
            git('add', '.')
            git('commit', '-qm', 'Initial release')
            git('tag', '1.0.0')
            (repo / 'change.txt').write_text('new feature')
            git('add', '.')
            git('commit', '-qm', 'Support new printer', '-m', 'Explain the compatibility change.')
            tools = root / 'bin'
            tools.mkdir()
            build = tools / 'build'
            build.mkdir()
            (build / '__init__.py').write_text('')
            # Minimal build frontend fixture; actual project packaging is checked separately.
            (build / '__main__.py').write_text('''import io, os, pathlib, subprocess, sys, tarfile
version = subprocess.check_output(['git', 'describe', '--tags', '--exact-match'], text=True).strip()
out = pathlib.Path(sys.argv[sys.argv.index('--outdir') + 1])
filename_version = os.environ.get('RELEASE_TEST_FILENAME_VERSION') or version
with tarfile.open(out / ('octoprint_gpx-' + filename_version + '.tar.gz'), 'w:gz') as archive:
    for name in ['PKG-INFO', 'setup.py', 'GPX/src/pymodule/gpxmodule.c',
                 'GPX/src/gpx/winsio.c', 'GPX/build/src/shared/config.h']:
        if name == os.environ.get('RELEASE_TEST_MISSING'):
            continue
        data = ('Version: ' + (os.environ.get('RELEASE_TEST_VERSION') or version) + '\\n').encode()
        info = tarfile.TarInfo('octoprint_gpx-' + version + '/' + name)
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
''')
            log = root / 'commands'
            gh = tools / 'gh'
            gh.write_text('''#!/bin/bash
printf '%s\\n' "$*" >> "$RELEASE_TEST_LOG"
case "$1 $2" in
  'api repos/markwal/OctoPrint-GPX/releases/latest') echo 1.0.0 ;;
  'auth status') exit 0 ;;
  'release view') exit 1 ;;
  'release create') exit 0 ;;
  *) exit 9 ;;
esac
''')
            wrapper = tools / 'git'
            wrapper.write_text('''#!/bin/bash
if [[ "$1" == push ]]; then
    printf '%s\\n' "$*" >> "$RELEASE_TEST_LOG"
else
    exec "$RELEASE_TEST_GIT" "$@"
fi
''')
            gh.chmod(0o755)
            wrapper.chmod(0o755)
            env = dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH'],
                       PYTHON=sys.executable, PYTHONPATH=str(tools),
                       RELEASE_TEST_LOG=str(log), RELEASE_TEST_GIT=real_git)
            command = ['bash', 'scripts/draft-release.sh', '1.0.1']
            preview = subprocess.check_output(command + ['--dry-run'], cwd=repo, env=env, text=True)
            self.assertIn('Explain the compatibility change.', preview)
            self.assertNotIn('1.0.1', git('tag').splitlines())
            previous_commands = log.read_text()
            (repo / 'build').mkdir()
            python_without_build = tools / 'python-without-build'
            python_without_build.write_text('#!/bin/sh\nexec "$RELEASE_TEST_PYTHON" -S "$@"\n')
            python_without_build.chmod(0o755)
            missing_build = dict(env, PYTHON=str(python_without_build), PYTHONPATH='',
                                 RELEASE_TEST_PYTHON=sys.executable)
            failed = subprocess.run(command + ['--build-only'], cwd=repo, env=missing_build,
                                    capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('needs the build package', failed.stderr)
            self.assertNotIn('1.0.1', git('tag').splitlines())
            git('remote', 'remove', 'origin')
            local = subprocess.run(command + ['--build-only'], cwd=repo, env=env,
                                   check=True, capture_output=True, text=True)
            self.assertIn('was not pushed', local.stdout)
            self.assertEqual(log.read_text(), previous_commands)
            self.assertEqual(git('rev-parse', 'HEAD'), git('rev-parse', '1.0.1^{commit}'))
            out = repo / 'dist/release-1.0.1'
            self.assertEqual(hashlib.sha256((out / 'OctoPrint-GPX.tar.gz').read_bytes()).digest(),
                             hashlib.sha256((out / 'OctoPrint-GPX.tgz').read_bytes()).digest())
            self.assertFalse((out / 'release-notes.md').exists())
            subprocess.run(command + ['--build-only'], cwd=repo, env=env,
                           check=True, capture_output=True, text=True)
            self.assertEqual(log.read_text(), previous_commands)
            for args in (['--dry-run'], ['--previous', '1.0.0']):
                failed = subprocess.run(command + ['--build-only'] + args, cwd=repo, env=env,
                                        capture_output=True, text=True)
                self.assertNotEqual(failed.returncode, 0)
                self.assertIn('cannot be combined', failed.stderr)
            failed = subprocess.run(['bash', 'scripts/draft-release.sh', '1.0.0', '--build-only'],
                                    cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('already points at another commit', failed.stderr)
            git('remote', 'add', 'origin', 'git@github.com:markwal/OctoPrint-GPX')
            wrong_version = dict(env, RELEASE_TEST_VERSION='1.0.0')
            failed = subprocess.run(command, cwd=repo, env=wrong_version, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn('push origin', log.read_text())
            missing_source = dict(env, RELEASE_TEST_MISSING='GPX/src/gpx/winsio.c')
            failed = subprocess.run(command, cwd=repo, env=missing_source, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertNotIn('push origin', log.read_text())
            subprocess.run(command, cwd=repo, env=env, check=True, capture_output=True, text=True)
            self.assertEqual(git('rev-parse', 'HEAD'), git('rev-parse', '1.0.1^{commit}'))
            out = repo / 'dist/release-1.0.1'
            self.assertEqual(hashlib.sha256((out / 'OctoPrint-GPX.tar.gz').read_bytes()).digest(),
                             hashlib.sha256((out / 'OctoPrint-GPX.tgz').read_bytes()).digest())
            self.assertIn('Support new printer', (out / 'release-notes.md').read_text())
            commands = log.read_text()
            self.assertIn('push origin refs/tags/1.0.1:refs/tags/1.0.1', commands)
            self.assertIn('--draft', commands)
            self.assertIn('--notes-file', commands)
            wrong_filename = dict(env, RELEASE_TEST_FILENAME_VERSION='1.0.0')
            failed = subprocess.run(command, cwd=repo, env=wrong_filename, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertEqual(log.read_text().count('push origin'), 1)
            (repo / 'change.txt').write_text('uncommitted')
            failed = subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('Commit or stash', failed.stderr)
