#!/bin/bash
# Local installation only. No shell startup files or global packages are changed.
set -euo pipefail
HB_ROOT="$(cd -- "$(dirname -- "$0")/.." && pwd -P)"
cd "$HB_ROOT"
HB_UV_VERSION=0.13.10
HB_PYTHON_VERSION=3.12.13
HB_DRY_RUN=false
HB_PREPARE_ONLY=false
for HB_ARGUMENT in "$@"; do
  case "$HB_ARGUMENT" in
    --dry-run) HB_DRY_RUN=true ;;
    --prepare-only) HB_PREPARE_ONLY=true ;;
    *) echo "Unknown setup option: $HB_ARGUMENT" >&2; exit 2 ;;
  esac
done
if [ "$(uname -s)" != Darwin ]; then
  echo 'This launcher is for macOS. Use Start-Windows.bat on Windows.' >&2
  exit 1
fi
HB_MACHINE="$(uname -m)"
if [ "$(/usr/sbin/sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ]; then HB_MACHINE=arm64; fi
case "$HB_MACHINE" in
  arm64) HB_TARGET=aarch64 ;;
  x86_64) HB_TARGET=x86_64 ;;
  *) echo 'Unsupported CPU architecture.' >&2; exit 1 ;;
esac
HB_ASSET="uv-$HB_TARGET-apple-darwin.tar.gz"
HB_EXPECTED="$(awk -v file="$HB_ASSET" '$2 == file {print $1}' tools/uv-checksums.txt)"
[ "${#HB_EXPECTED}" = 64 ] || { echo 'Missing installer checksum.' >&2; exit 1; }
HB_REQUEST="cpython-$HB_PYTHON_VERSION-macos-$HB_TARGET-none"
if [ "$HB_DRY_RUN" = true ]; then
  echo "Platform: macOS $HB_TARGET"
  echo "Verified installer: $HB_ASSET"
  echo "Python: $HB_REQUEST"
  echo 'Environment: .venv; runtime/cache: .tools; next: local graphical setup'
  exit 0
fi
umask 077
mkdir -p .tools
HB_LOCK=.tools/bootstrap.lock
if ! mkdir "$HB_LOCK" 2>/dev/null; then
  HB_OWNER="$(cat "$HB_LOCK/pid" 2>/dev/null || true)"
  if [[ "$HB_OWNER" =~ ^[0-9]+$ ]] && kill -0 "$HB_OWNER" 2>/dev/null; then
    echo 'Setup is already running. Please wait for that window.' >&2; exit 1
  fi
  rm -f "$HB_LOCK/pid"
  rmdir "$HB_LOCK"
  mkdir "$HB_LOCK"
fi
printf '%s\n' "$$" > "$HB_LOCK/pid"
trap 'rm -f "$HB_LOCK/pid"; rmdir "$HB_LOCK" 2>/dev/null || true' EXIT
HB_UV_DIR="$HB_ROOT/.tools/uv-$HB_UV_VERSION"
HB_UV="$HB_UV_DIR/uv"
if [ ! -x "$HB_UV" ]; then
  echo 'Human Browser: downloading a verified local setup tool...'
  HB_TEMP="$(mktemp -d "$HB_ROOT/.tools/download.XXXXXX")"
  if ! curl --proto '=https' --tlsv1.2 --fail --location --retry 2 --output "$HB_TEMP/$HB_ASSET" "https://github.com/astral-sh/uv/releases/download/$HB_UV_VERSION/$HB_ASSET"; then
    rm -rf "$HB_TEMP"; exit 1
  fi
  HB_ACTUAL="$(LC_ALL=C /usr/bin/shasum -a 256 "$HB_TEMP/$HB_ASSET" | awk '{print $1}')"
  if [ "$HB_ACTUAL" != "$HB_EXPECTED" ]; then
    rm -rf "$HB_TEMP"; echo 'Checksum mismatch. Download was not executed.' >&2; exit 1
  fi
  mkdir -p "$HB_TEMP/unpacked"
  tar -xzf "$HB_TEMP/$HB_ASSET" -C "$HB_TEMP/unpacked"
  HB_FOUND="$(find "$HB_TEMP/unpacked" -type f -name uv -print -quit)"
  [ -n "$HB_FOUND" ] || { rm -rf "$HB_TEMP"; echo 'Setup tool missing from archive.' >&2; exit 1; }
  mkdir -p "$HB_UV_DIR"
  cp "$HB_FOUND" "$HB_UV_DIR/uv.pending"
  chmod 700 "$HB_UV_DIR/uv.pending"
  mv "$HB_UV_DIR/uv.pending" "$HB_UV"
  rm -rf "$HB_TEMP"
fi
export UV_CACHE_DIR="$HB_ROOT/.tools/cache"
export UV_PYTHON_INSTALL_DIR="$HB_ROOT/.tools/python"
export UV_PROJECT_ENVIRONMENT="$HB_ROOT/.venv"
export UV_NO_MODIFY_PATH=1
echo 'Human Browser: preparing a private Python and project environment...'
"$HB_UV" sync --locked --python "$HB_REQUEST" --managed-python --no-dev --no-default-groups
HB_PYTHON="$HB_ROOT/.venv/bin/python"
"$HB_PYTHON" -m human_browser mcp-config > "$HB_ROOT/.tools/mcp-config.json"
if [ "$HB_PREPARE_ONLY" = true ]; then echo 'Environment ready.'; exit 0; fi
echo 'Human Browser: opening the setup window...'
nohup "$HB_PYTHON" -m human_browser gui > "$HB_ROOT/.tools/onboarding.log" 2>&1 < /dev/null &
HB_GUI_PID=$!
sleep 1
if ! kill -0 "$HB_GUI_PID" 2>/dev/null; then
  # A repeated launch exits after opening the existing local setup window.
  if wait "$HB_GUI_PID"; then exit 0; fi
  echo 'Could not open setup. See .tools/onboarding.log.' >&2; exit 1
fi
echo 'The setup window is open. You can close this terminal window.'
