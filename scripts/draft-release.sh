#!/usr/bin/env bash
# Run with bash under Linux/WSL. Does not publish the release.
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: bash scripts/draft-release.sh VERSION [--previous TAG] [--dry-run | --build-only]

Tags HEAD, builds source assets, pushes the tag to origin, and creates a
GitHub draft release in markwal/OctoPrint-GPX. VERSION must be X.Y.Z (no v).
The default comparison is GitHub's latest published release.
--dry-run prints commit-based notes without changing tags or building/uploading.
--build-only creates or reuses a local tag and builds assets without publishing.
It cannot be combined with --previous or --dry-run.
Set PYTHON to a Python with build installed (default: env/bin/python,
if present, otherwise python3). Requires git and a C compiler; release creation
also requires gh and gh login.
EOF
}
die() { echo "Error: $*" >&2; exit 1; }
version=${1:-}
if [[ "$version" == --help || "$version" == -h ]]; then usage; exit 0; fi
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { usage >&2; exit 1; }
shift
previous=
dry_run=false
build_only=false
while (($#)); do
    case "$1" in
        --previous) (($# >= 2)) || die '--previous requires a tag'; previous=$2; shift 2 ;;
        --dry-run) dry_run=true; shift ;;
        --build-only) build_only=true; shift ;;
        *) die "Unknown argument: $1" ;;
    esac
done
if "$build_only" && { "$dry_run" || [[ -n "$previous" ]]; }; then
    die '--build-only cannot be combined with --dry-run or --previous.'
fi
cd "$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
repo=markwal/OctoPrint-GPX
commit=$(git rev-parse HEAD)
if ! "$build_only"; then
    command -v gh >/dev/null || die 'Install GitHub CLI (gh) in WSL first.'
    if [[ -z "$previous" ]]; then
        previous=$(gh api "repos/$repo/releases/latest" --jq .tag_name)
    fi
    git rev-parse --verify "refs/tags/$previous^{commit}" >/dev/null ||
        die "Previous release tag $previous is missing locally; run git fetch origin --tags."
    git merge-base --is-ancestor "refs/tags/$previous" "$commit" ||
        die "Previous release $previous is not an ancestor of HEAD."
    [[ $(git rev-parse "refs/tags/$previous^{commit}") != "$commit" ]] ||
        die 'No commits since the previous release.'
fi

notes() {
    printf '## Changes since %s\n\n' "$previous"
    # Include commit bodies as well as subjects; omit merge wrapper commits.
    git log --reverse --no-merges --format='- %s (%h)%n%w(0,2,2)%b%w(0,0,0)' \
        "refs/tags/$previous..$commit"
    printf '\nFull comparison: https://github.com/%s/compare/%s...%s\n' "$repo" "$previous" "$version"
}
if "$dry_run"; then
    printf 'Would release %s at %s\n\n' "$version" "$commit"
    notes
    exit 0
fi

[[ -z $(git status --porcelain --untracked-files=normal) ]] ||
    die 'Commit or stash local changes before releasing (including this script).'
if ! "$build_only"; then
    origin=$(git remote get-url --push origin)
    case "$origin" in
        https://github.com/markwal/OctoPrint-GPX|https://github.com/markwal/OctoPrint-GPX.git|git@github.com:markwal/OctoPrint-GPX|git@github.com:markwal/OctoPrint-GPX.git) ;;
        *) die "Unexpected origin push URL: $origin" ;;
    esac
    gh auth status >/dev/null
    if gh release view "$version" --repo "$repo" >/dev/null 2>&1; then
        die "Release $version already exists; inspect it before retrying."
    fi
fi
python=${PYTHON:-python3}
if [[ -z ${PYTHON:-} && -x env/bin/python ]]; then python=env/bin/python; fi
"$python" -c 'import importlib.util, sys; sys.exit(importlib.util.find_spec("build.__main__") is None)' 2>/dev/null ||
    die "Selected Python needs the build package; run: $python -m pip install build"
git submodule update --init --recursive
[[ -z $(git status --porcelain --untracked-files=normal) ]] || die 'Submodules are dirty.'
mkdir -p GPX/build
(cd GPX/build && ../configure)

# Existing tags may be reused after a failed build, but never moved.
if git show-ref --verify --quiet "refs/tags/$version"; then
    [[ $(git rev-parse "refs/tags/$version^{commit}") == "$commit" ]] ||
        die "Tag $version already points at another commit."
else
    git tag -a "$version" "$commit" -m "Release $version"
fi
out="dist/release-$version"
mkdir -p "$out"
if ! "$build_only"; then
    notes > "$out/release-notes.md"
fi
"$python" - "$out" "$version" <<'PY'
from pathlib import Path
import shutil, subprocess, sys, tarfile, tempfile

out, version = Path(sys.argv[1]), sys.argv[2]
with tempfile.TemporaryDirectory(prefix='gpx-release-') as directory:
    subprocess.run([sys.executable, '-m', 'build', '--sdist', '--outdir', directory], check=True)
    source = Path(directory) / ('octoprint_gpx-' + version + '.tar.gz')
    with tarfile.open(source) as archive:
        root = 'octoprint_gpx-' + version + '/'
        for path in ('PKG-INFO', 'setup.py', 'GPX/src/pymodule/gpxmodule.c',
                     'GPX/src/gpx/winsio.c', 'GPX/build/src/shared/config.h'):
            archive.getmember(root + path)
        metadata = archive.extractfile(root + 'PKG-INFO').read().decode()
        if 'Version: ' + version + '\n' not in metadata:
            raise SystemExit('Source distribution version does not match release tag ' + version)
    for name in (source.name, 'OctoPrint-GPX.tar.gz', 'OctoPrint-GPX.tgz'):
        shutil.copyfile(source, out / name)
PY
[[ $(git rev-parse HEAD) == "$commit" ]] || die 'HEAD changed during the build.'
if "$build_only"; then
    printf '\nRelease assets built in %s; tag %s was not pushed.\n' "$out" "$version"
    exit 0
fi
git push origin "refs/tags/$version:refs/tags/$version"
gh release create "$version" --repo "$repo" --draft --target "$commit" \
    --title "$version" --notes-file "$out/release-notes.md" \
    "$out/OctoPrint-GPX.tar.gz" "$out/OctoPrint-GPX.tgz"
printf '\nDraft created. Review its notes and assets on GitHub before publishing.\n'
