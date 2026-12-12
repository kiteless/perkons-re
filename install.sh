#!/bin/sh
# Pērkons Mod Matrix installer for macOS and Linux:
#
#   curl -fsSL https://raw.githubusercontent.com/kiteless/perkons-re/main/install.sh | sh
#
# Everything goes into ~/.perkons; running it again updates perkons-re. It uses a Python
# 3.9 or newer that is already installed, else downloads one (python-build-standalone,
# checked against its SHA-256 below). Then start_modmatrix.py --install sets up the rest
# (the Python packages, the Arm compiler if none is installed, a launcher) and starts the
# Mod Matrix. It asks before each large download; --yes (sh -s -- --yes) doesn't ask.
#
# Settings: PERKONS_HOME (the folder), PERKONS_REPO (owner/name) and PERKONS_REF (branch,
# tag or commit) of perkons-re, PERKONS_YES=1 (--yes), PERKONS_NO_START=1 (set up only),
# PERKONS_PRIVATE_PYTHON=1 (download Python even if one is installed).
set -eu

# pins: begin (tools/pin.py writes this block)
PY_VERSION=3.12.16
py_pin() {
  case "$1" in
    darwin-arm64) echo "https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-aarch64-apple-darwin-install_only_stripped.tar.gz 353d5f1b4fd2715e7053f12f068435d5bbad16b91e057006b5d01e0925709a7e 25035343" ;;
    darwin-x64) echo "https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-x86_64-apple-darwin-install_only_stripped.tar.gz 37c38fda76fec1fbf310adcbafb7f0d96af13b5511bf8ea954c3aa8eec185734 24757272" ;;
    linux-x64) echo "https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz ce4f6d0a6cfdb3bed6e44c2f9affd85943c76a42e25ad3a259002f31d6fb8a20 34505639" ;;
    linux-arm64) echo "https://github.com/astral-sh/python-build-standalone/releases/download/20261026/cpython-3.12.16%2B20261026-aarch64-unknown-linux-gnu-install_only_stripped.tar.gz bb4b6392670c5d3f93876996fcaa19858a4a413a0c7720144c18b0d6f1f0db2d 29234064" ;;
  esac
}
# pins: end

REPO=${PERKONS_REPO:-kiteless/perkons-re}
REF=${PERKONS_REF:-main}
DIR=${PERKONS_HOME:-$HOME/.perkons}
YES=${PERKONS_YES:-}
TTY=

say() { printf '[mod matrix] %s\n' "$*"; }
stop() { printf '\n[mod matrix] %s\n\n' "$*" >&2; exit 1; }

ask() {  # ask "question": true unless answered no
  [ -n "$YES" ] && return 0
  [ -n "$TTY" ] || stop "$1 There is no terminal to ask in: run it with --yes (sh -s -- --yes)."
  printf '[mod matrix] %s [Y/n] ' "$1"
  read -r answer <"$TTY" || answer=n
  case $answer in [nN]*) return 1 ;; esac
  return 0
}

fetch() {  # fetch URL FILE
  if command -v curl >/dev/null 2>&1; then curl -fsSL --retry 3 -o "$2" "$1"
  else wget -q -O "$2" "$1"; fi
}

sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1
  else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

python_problem() {  # python_problem PATH: empty if PATH is a Python 3.9+ with venv
  "$1" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1 \
    || { echo "older than 3.9"; return; }
  "$1" -c 'import venv, ensurepip' >/dev/null 2>&1 \
    || echo "no venv module (sudo apt install python3-venv adds it)"
}

find_python() {  # prints the Python to use, or nothing; says why one was passed over
  [ -n "${PERKONS_PRIVATE_PYTHON:-}" ] && return 0
  for c in python3 python; do
    p=$(command -v "$c" 2>/dev/null) || continue
    # without the Command Line Tools, macOS's python3 is a stub that opens an install dialog
    if [ "$p" = /usr/bin/python3 ] && [ "$(uname -s)" = Darwin ] && ! xcode-select -p >/dev/null 2>&1; then
      continue
    fi
    problem=$(python_problem "$p")
    if [ -z "$problem" ]; then echo "$p"; return 0; fi
    say "Python at $p: $problem" >&2
  done
}

private_python() {  # download python-build-standalone into $DIR/python
  case $(uname -s) in Darwin) os=darwin ;; *) os=linux ;; esac
  case $(uname -m) in arm64 | aarch64) arch=arm64 ;; x86_64 | amd64) arch=x64 ;;
    *) stop "No Python 3.9 or newer is installed, and there is no Python download for $(uname -m): install Python 3.9 or newer, then run this again." ;;
  esac
  pin=$(py_pin "$os-$arch")
  url=${pin%% *}; rest=${pin#* }; want=${rest%% *}; size=${rest#* }
  ask "No Python 3.9 or newer found. Download Python $PY_VERSION ($((size / 1048576)) MB) into $DIR/python?" \
    || stop "Install Python 3.9 or newer (macOS: xcode-select --install; Debian/Ubuntu: sudo apt install python3 python3-venv), then run this again."
  say "downloading Python $PY_VERSION"
  fetch "$url" "$DIR/python.tar.gz"
  got=$(sha256 "$DIR/python.tar.gz")
  if [ "$got" != "$want" ]; then
    rm -f "$DIR/python.tar.gz"
    stop "The Python download doesn't match its pinned SHA-256 (got $got): not installed."
  fi
  rm -rf "$DIR/python" "$DIR/python.new"
  mkdir -p "$DIR/python.new"
  tar -xzf "$DIR/python.tar.gz" -C "$DIR/python.new"
  mv "$DIR/python.new/python" "$DIR/python"
  rm -rf "$DIR/python.new" "$DIR/python.tar.gz"
}

get_perkons() {  # perkons-re at $REF into $DIR/app (replacing an older one)
  commit=$( (curl -fsSL -H 'Accept: application/vnd.github.sha' "https://api.github.com/repos/$REPO/commits/$REF" \
             || wget -q -O - --header='Accept: application/vnd.github.sha' "https://api.github.com/repos/$REPO/commits/$REF") 2>/dev/null ) \
    || commit=$REF
  say "perkons-re: $REPO $REF ($(printf %.10s "$commit"))"
  fetch "https://codeload.github.com/$REPO/tar.gz/$commit" "$DIR/app.tar.gz" \
    || stop "Couldn't download perkons-re ($REPO $REF) from GitHub."
  rm -rf "$DIR/app.new"
  mkdir -p "$DIR/app.new"
  tar -xzf "$DIR/app.tar.gz" -C "$DIR/app.new" --strip-components=1
  rm -f "$DIR/app.tar.gz"
  [ -f "$DIR/app.new/tools/modmatrix.py" ] || stop "The perkons-re download has no tools/modmatrix.py."
  printf '%s %s %s\n' "$REPO" "$REF" "$commit" >"$DIR/app.new/.installed"
  rm -rf "$DIR/app.old"
  [ -d "$DIR/app" ] && mv "$DIR/app" "$DIR/app.old"
  mv "$DIR/app.new" "$DIR/app"
  rm -rf "$DIR/app.old"
}

main() {
  for a in "$@"; do case $a in --yes | -y) YES=1 ;; esac; done
  case $(uname -s) in Darwin | Linux) ;;
    *) stop "This installer is for macOS and Linux. On Windows, use install.ps1 (see the README)." ;;
  esac
  if (: <>/dev/tty) 2>/dev/null; then TTY=/dev/tty; fi
  mkdir -p "$DIR"
  say "installing into $DIR"
  get_perkons

  py=$(find_python)
  if [ -z "$py" ] && [ -x "$DIR/python/bin/python3" ] && [ -z "$(python_problem "$DIR/python/bin/python3")" ]; then
    py=$DIR/python/bin/python3
  fi
  if [ -z "$py" ]; then
    private_python
    py=$DIR/python/bin/python3
  fi
  say "Python $("$py" -c 'import platform; print(platform.python_version())'): $py"

  set -- --install
  [ -n "$YES" ] && set -- "$@" --yes
  export PERKONS_HOME="$DIR" PERKONS_PYTHON="$py"
  if [ -n "$TTY" ]; then exec "$py" "$DIR/app/start_modmatrix.py" "$@" <"$TTY"
  else exec "$py" "$DIR/app/start_modmatrix.py" "$@" </dev/null; fi
}

main "$@"   # last, so a cut-off download of this script runs nothing
