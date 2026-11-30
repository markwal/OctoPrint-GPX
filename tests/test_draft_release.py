"""Exercise the release workflow without contacting GitHub or pushing tags.

Run under Linux/WSL: python3 -m unittest discover -s tests -v
"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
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
            git('remote', 'add', 'origin', 'https://github.com/markwal/OctoPrint-GPX.git')
            (repo / 'scripts').mkdir()
            shutil.copyfile(script, repo / 'scripts/draft-release.sh')
            (repo / '.gitignore').write_text('dist/\nGPX/build/\n')
            (repo / 'GPX').mkdir()
            configure = repo / 'GPX/configure'
            configure.write_text('#!/bin/sh\nmkdir -p src/shared\necho config > src/shared/config.h\n')
            configure.chmod(0o755)
            # Minimal packaging fixture; actual project packaging is checked separately.
            (repo / 'setup.py').write_text('''import io, pathlib, subprocess, sys, tarfile
version = subprocess.check_output(['git', 'describe', '--tags', '--exact-match'], text=True).strip()
if '--version' in sys.argv:
    print(version)
else:
    out = pathlib.Path(sys.argv[sys.argv.index('--dist-dir') + 1])
    with tarfile.open(out / ('OctoPrint-GPX-' + version + '.tar.gz'), 'w:gz') as archive:
        for name in ['PKG-INFO', 'setup.py', 'GPX/src/pymodule/gpxmodule.c', 'GPX/build/src/shared/config.h']:
            data = ('Version: ' + version + '\\n').encode()
            info = tarfile.TarInfo('OctoPrint-GPX-' + version + '/' + name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
''')
            git('add', '.')
            git('commit', '-qm', 'Initial release')
            git('tag', '1.0.0')
            (repo / 'change.txt').write_text('new feature')
            git('add', '.')
            git('commit', '-qm', 'Support new printer', '-m', 'Explain the compatibility change.')
            tools = root / 'bin'
            tools.mkdir()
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
                       RELEASE_TEST_LOG=str(log), RELEASE_TEST_GIT=real_git)
            command = ['bash', 'scripts/draft-release.sh', '1.0.1']
            preview = subprocess.check_output(command + ['--dry-run'], cwd=repo, env=env, text=True)
            self.assertIn('Explain the compatibility change.', preview)
            self.assertNotIn('1.0.1', git('tag').splitlines())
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
            (repo / 'change.txt').write_text('uncommitted')
            failed = subprocess.run(command, cwd=repo, env=env, capture_output=True, text=True)
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('Commit or stash', failed.stderr)
