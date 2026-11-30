#!/bin/sh
set -eu
repository=${OPTIMUX_REPOSITORY:-Nirusaki-Malaal/Optimux}
revision=${OPTIMUX_REF:-main}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
command -v python3 >/dev/null 2>&1 || { echo 'Optimux requires Python 3.' >&2; exit 1; }
printf '\033[1;32mOptimux\033[0m  Downloading installer…\n'
if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    gh api "repos/$repository/tarball/$revision" > "$work/source.tar.gz"
elif [ -n "${GH_TOKEN:-${GITHUB_TOKEN:-}}" ]; then
    curl --fail --silent --show-error --location \
        -H "Authorization: Bearer ${GH_TOKEN:-$GITHUB_TOKEN}" \
        "https://api.github.com/repos/$repository/tarball/$revision" -o "$work/source.tar.gz"
else
    curl --fail --silent --show-error --location \
        "https://api.github.com/repos/$repository/tarball/$revision" -o "$work/source.tar.gz"
fi
mkdir "$work/source"
tar -xzf "$work/source.tar.gz" --strip-components=1 -C "$work/source"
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
