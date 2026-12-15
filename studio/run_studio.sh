#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export CHRONAURA_STUDIO_HOST="${CHRONAURA_STUDIO_HOST:-127.0.0.1}"
export CHRONAURA_STUDIO_PORT="${CHRONAURA_STUDIO_PORT:-8073}"
# This launcher is for an isolated developer workstation, not for the Volumio target.
export CHRONAURA_LAB_DEVELOPMENT_MODE="${CHRONAURA_LAB_DEVELOPMENT_MODE:-1}"
export CHRONAURA_DATA_DIR="${CHRONAURA_DATA_DIR:-$HERE/../.dev-state}"
export CHRONAURA_LAB_WORKSPACE="${CHRONAURA_LAB_WORKSPACE:-$CHRONAURA_DATA_DIR/lab}"
export CHRONAURA_ENGINE_LAB_LOCK="${CHRONAURA_ENGINE_LAB_LOCK:-$CHRONAURA_DATA_DIR/runtime/engine-lab.lock}"
mkdir -p "$CHRONAURA_DATA_DIR/runtime" "$CHRONAURA_LAB_WORKSPACE"
exec python3 "$HERE/server.py"
