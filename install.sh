#!/bin/sh
set -eu
repository=${OPTIMUX_REPOSITORY:-Nirusaki-Malaal/Optimux}
revision=${OPTIMUX_REF:-main}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 130' HUP INT TERM
command -v python3 >/dev/null 2>&1 || { echo 'Optimux requires Python 3.11 or newer.' >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo 'Optimux requires Python 3.11 or newer.' >&2; exit 1; }
authenticated=false
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    authenticated=true
else
    command -v curl >/dev/null 2>&1 || { echo 'Install curl or GitHub CLI.' >&2; exit 1; }
fi
api_get() {
    if [ "$authenticated" = true ]; then
        gh api -H 'Accept: application/vnd.github.raw+json' "$1" > "$2"
    elif [ -n "${GH_TOKEN:-${GITHUB_TOKEN:-}}" ]; then
        curl --fail --silent --show-error --location --connect-timeout 15 --max-time 60 --retry 3 --retry-delay 1 --retry-connrefused \
            -H "Authorization: Bearer ${GH_TOKEN:-$GITHUB_TOKEN}" \
            -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/$1" -o "$2"
    else
        curl --fail --silent --show-error --location --connect-timeout 15 --max-time 60 --retry 3 --retry-delay 1 --retry-connrefused \
            -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/$1" -o "$2"
    fi
}
printf 'Optimux  Downloading installer...\n'
api_get "repos/$repository/commits/$revision" "$work/commit.json"
commit=$(python3 -c 'import json,sys; value=json.load(open(sys.argv[1]))["sha"]; assert len(value)==40 and all(c in "0123456789abcdef" for c in value); print(value)' "$work/commit.json")
source_mode=false
for argument in "$@"; do
    [ "$argument" != --source ] || source_mode=true
done
if [ "$source_mode" = true ]; then
    printf 'Optimux  Downloading source %s...\n' "$commit"
    api_get "repos/$repository/tarball/$commit" "$work/source.tar.gz"
    python3 - "$work/source.tar.gz" "$work/source" "$commit" <<'PY_ARCHIVE'
import json, pathlib, sys, tarfile
archive, destination, commit = sys.argv[1:]
destination = pathlib.Path(destination)
with tarfile.open(archive, 'r:gz') as tar:
    members = tar.getmembers()
    if sum(m.size for m in members) > 1024**3:
        raise SystemExit('Source archive exceeds size limit')
    roots = set()
    for item in members:
        path = pathlib.PurePosixPath(item.name)
        if path.is_absolute() or '..' in path.parts or not (item.isdir() or item.isfile()):
            raise SystemExit('Unsafe source archive member')
        roots.add(path.parts[0])
    if len(roots) != 1:
        raise SystemExit('Expected one source snapshot')
    tar.extractall(destination, members=members, filter='data')
    root = destination/roots.pop()
    (root/'.optimux-source.json').write_text(json.dumps({'revision': commit})+'\n')
    (destination/'checkout').symlink_to(root.name, target_is_directory=True)
PY_ARCHIVE
    cli="$work/source/checkout/installer/cli.py"
else
    for path in installer/cli.py installer/backend.py installer/catalog.json \
                components/compositors/niri/install.py components/packaging/installer.py; do
        mkdir -p "$work/source/$(dirname "$path")"
        api_get "repos/$repository/contents/$path?ref=$commit" "$work/source/$path"
    done
    cli="$work/source/installer/cli.py"
fi
if [ -t 0 ]; then
    python3 "$cli" "$@"
elif [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
    python3 "$cli" "$@" </dev/tty
else
    if [ "$#" -eq 0 ]; then
        python3 "$cli" --check
    else
        python3 "$cli" "$@"
    fi
fi
