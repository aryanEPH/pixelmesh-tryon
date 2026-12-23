#!/usr/bin/env bash
set -euo pipefail

NO_SERVE=0
PORT=8000

while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-serve)
      NO_SERVE=1
      shift
      ;;
    --port)
      PORT="$2"
      shift 2
      ;;
    *)
      echo "Unknown option: $1" >&2
      echo "Usage: $0 [--no-serve] [--port 8000]" >&2
      exit 1
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "$REPO_ROOT"

echo "==> PixelMesh Try-On setup (root: ${REPO_ROOT})"

VENV_DIR="${REPO_ROOT}/.venv"
VENV_PY="${VENV_DIR}/bin/python"

if [[ ! -x "$VENV_PY" ]]; then
  if command -v uv >/dev/null 2>&1; then
    echo "==> Creating .venv with uv"
    uv venv --python 3.12 "$VENV_DIR"
  else
    echo "==> Creating .venv with python3 -m venv"
    python3 -m venv "$VENV_DIR"
  fi
fi

if command -v uv >/dev/null 2>&1; then
  echo "==> Installing pinned requirements via uv"
  uv pip install --python "$VENV_PY" -r "${REPO_ROOT}/prototype/requirements.txt"
else
  echo "==> Installing pinned requirements via pip"
  "$VENV_PY" -m pip install -r "${REPO_ROOT}/prototype/requirements.txt"
fi

# Build core-c shared library + test binary.
BUILD_DIR="${REPO_ROOT}/build"
mkdir -p "$BUILD_DIR"

UNAME_S="$(uname -s)"
if [[ "$UNAME_S" == "Darwin" ]]; then
  LIB_NAME="libgarment_core.dylib"
else
  LIB_NAME="libgarment_core.so"
fi

CORE_SRC="${REPO_ROOT}/core-c/src/garment_core.c"
CORE_TEST="${REPO_ROOT}/core-c/tests/test_core.c"
CORE_INC="${REPO_ROOT}/core-c/include"
LIB_OUT="${BUILD_DIR}/${LIB_NAME}"
TEST_OUT="${BUILD_DIR}/test_core"

if command -v cmake >/dev/null 2>&1 && [[ -f "${REPO_ROOT}/core-c/CMakeLists.txt" ]]; then
  echo "==> Building core-c via CMake"
  cmake -S "${REPO_ROOT}/core-c" -B "${BUILD_DIR}/cmake" -DCMAKE_BUILD_TYPE=Release
  cmake --build "${BUILD_DIR}/cmake" --config Release
  FOUND_LIB="$(find "${BUILD_DIR}/cmake" -name "$LIB_NAME" | head -n 1 || true)"
  FOUND_TEST="$(find "${BUILD_DIR}/cmake" -name "test_core" -type f | head -n 1 || true)"
  [[ -n "$FOUND_LIB" ]] && cp "$FOUND_LIB" "$LIB_OUT"
  [[ -n "$FOUND_TEST" ]] && cp "$FOUND_TEST" "$TEST_OUT"
elif command -v cc >/dev/null 2>&1 && [[ -f "$CORE_SRC" ]]; then
  echo "==> Compiling core-c with system cc"
  if [[ "$UNAME_S" == "Darwin" ]]; then
    cc -std=c99 -O2 -fPIC -dynamiclib -I "$CORE_INC" "$CORE_SRC" -o "$LIB_OUT" -lm
  else
    cc -std=c99 -O2 -fPIC -shared -I "$CORE_INC" "$CORE_SRC" -o "$LIB_OUT" -lm
  fi
  if [[ -f "$CORE_TEST" ]]; then
    cc -std=c99 -O2 -DGC_STATIC -I "$CORE_INC" "$CORE_SRC" "$CORE_TEST" -o "$TEST_OUT" -lm
  fi
elif "$VENV_PY" -m ziglang version >/dev/null 2>&1 && [[ -f "$CORE_SRC" ]]; then
  echo "==> Compiling core-c with ziglang cc"
  export ZIG_GLOBAL_CACHE_DIR="${BUILD_DIR}/.zig-global-cache"
  export ZIG_LOCAL_CACHE_DIR="${BUILD_DIR}/.zig-local-cache"
  mkdir -p "$ZIG_GLOBAL_CACHE_DIR" "$ZIG_LOCAL_CACHE_DIR"
  "$VENV_PY" -m ziglang cc -std=c99 -Wall -Wextra -Wpedantic -O2 -fPIC -shared -I "$CORE_INC" "$CORE_SRC" -o "$LIB_OUT" -lm
  if [[ -f "$CORE_TEST" ]]; then
    "$VENV_PY" -m ziglang cc -std=c99 -Wall -Wextra -Wpedantic -g -O1 -fsanitize=undefined -fno-omit-frame-pointer -DGC_STATIC -I "$CORE_INC" "$CORE_SRC" "$CORE_TEST" -o "$TEST_OUT" -lm
  fi
else
  echo "WARNING: No C compiler/CMake/ziglang found; Python fallback adapter will be used." >&2
fi

if [[ -x "$TEST_OUT" ]]; then
  echo "==> Running core-c unit tests"
  "$TEST_OUT"
fi

# Verify vendored Three.js 0.170.0 ESM files (4 files; no three.core.js in 0.170.0).
VENDOR_DIR="${REPO_ROOT}/prototype/web/vendor"
ensure_vendor() {
  local rel="$1"
  local url="$2"
  local dest="${VENDOR_DIR}/${rel}"
  if [[ ! -s "$dest" ]]; then
    echo "==> Fetching missing vendor file: ${rel}"
    mkdir -p "$(dirname "$dest")"
    curl -fsSL "$url" -o "$dest"
  fi
}

ensure_vendor "three.module.js"              "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js"
ensure_vendor "controls/OrbitControls.js"    "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/controls/OrbitControls.js"
ensure_vendor "loaders/GLTFLoader.js"        "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/loaders/GLTFLoader.js"
ensure_vendor "utils/BufferGeometryUtils.js" "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/utils/BufferGeometryUtils.js"

echo "==> Ensuring sample garment assets exist"
"$VENV_PY" -c "from prototype.garment_engine.sample_assets import ensure_sample_assets; ensure_sample_assets()"

echo "==> Running pytest suite"
"$VENV_PY" -m pytest prototype/tests -v

if [[ "$NO_SERVE" -eq 0 ]]; then
  echo "==> Serving PixelMesh Try-On at http://127.0.0.1:${PORT}/"
  exec "${VENV_DIR}/bin/uvicorn" prototype.server.app:app --host 127.0.0.1 --port "$PORT"
else
  echo "==> Setup and tests complete (--no-serve specified)."
fi
