#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${CHRONAURA_SANDBOX_BUILD_DIR:-$ROOT/.sandbox-build}"
PYTHON="${PYTHON:-python3}"
command -v cmake >/dev/null 2>&1 || { echo "Errore: CMake non installato" >&2; exit 2; }
command -v c++ >/dev/null 2>&1 || command -v g++ >/dev/null 2>&1 || { echo "Errore: compilatore C++ non installato" >&2; exit 2; }
"$PYTHON" -c 'import numpy, scipy, soundfile' 2>/dev/null || { echo "Dipendenze Python mancanti. Eseguire: python3 -m pip install -r requirements-virtual-dac-lab.txt" >&2; exit 2; }
cmake -S "$ROOT" -B "$BUILD_DIR" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=ON
cmake --build "$BUILD_DIR" --target chronaura_wav_renderer chronaura_pcm_stream_worker -j"${CHRONAURA_BUILD_JOBS:-2}"
export CHRONAURA_CPP_WAV_RENDERER="$BUILD_DIR/chronaura_wav_renderer"
export CHRONAURA_CPP_PCM_STREAM_WORKER="$BUILD_DIR/chronaura_pcm_stream_worker"
export CHRONAURA_LAB_DEVELOPMENT_MODE="${CHRONAURA_LAB_DEVELOPMENT_MODE:-1}"
export CHRONAURA_LAB_WORKSPACE="${CHRONAURA_LAB_WORKSPACE:-$ROOT/studio/workspace}"
export CHRONAURA_STUDIO_HOST="${CHRONAURA_STUDIO_HOST:-127.0.0.1}"
export CHRONAURA_STUDIO_PORT="${CHRONAURA_STUDIO_PORT:-8074}"
cd "$ROOT/studio"
echo "ChronAura Studio Sandbox: http://${CHRONAURA_STUDIO_HOST}:${CHRONAURA_STUDIO_PORT}"
echo "Renderer DSP C++ (reference/headroom): $CHRONAURA_CPP_WAV_RENDERER"
echo "Worker PCM C++ (block stream): $CHRONAURA_CPP_PCM_STREAM_WORKER"
exec "$PYTHON" server.py
