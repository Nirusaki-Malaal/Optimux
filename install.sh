#!/bin/sh
set -eu
repository=${OPTIMUX_REPOSITORY:-Nirusaki-Malaal/Optimux}
revision=${OPTIMUX_REF:-main}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
command -v python3 >/dev/null 2>&1 || { echo 'Optimux requires Python 3.' >&2; exit 1; }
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
        curl --fail --silent --show-error --location --connect-timeout 15 --max-time 60 \
            -H "Authorization: Bearer ${GH_TOKEN:-$GITHUB_TOKEN}" \
            -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/$1" -o "$2"
    else
        curl --fail --silent --show-error --location --connect-timeout 15 --max-time 60 \
            -H 'Accept: application/vnd.github.raw+json' "https://api.github.com/$1" -o "$2"
    fi
}
printf '\033[1;32mOptimux\033[0m  Downloading installer…\n'
api_get "repos/$repository/commits/$revision" "$work/commit.json"
commit=$(python3 -c 'import json,sys; value=json.load(open(sys.argv[1]))["sha"]; assert len(value)==40 and all(c in "0123456789abcdef" for c in value); print(value)' "$work/commit.json")
for path in installer/cli.py installer/backend.py installer/catalog.json \
            components/compositors/niri/install.py components/packaging/installer.py; do
    mkdir -p "$work/source/$(dirname "$path")"
    api_get "repos/$repository/contents/$path?ref=$commit" "$work/source/$path"
done
if [ -t 0 ]; then
    python3 "$work/source/installer/cli.py" "$@"
elif [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
    python3 "$work/source/installer/cli.py" "$@" </dev/tty
else
    if [ "$#" -eq 0 ]; then
        python3 "$work/source/installer/cli.py" --check
    else
        python3 "$work/source/installer/cli.py" "$@"
    fi
fi
