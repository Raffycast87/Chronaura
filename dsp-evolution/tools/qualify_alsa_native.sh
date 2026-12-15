#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BUILD_DIR="${CHRONAURA_ALSA_BUILD_DIR:-$ROOT/build/alsa-native}"
MODE="${1:---preflight}"

failures=0
note() { printf '[INFO] %s\n' "$*"; }
pass() { printf '[PASS] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*"; }
fail() { printf '[FAIL] %s\n' "$*"; failures=$((failures + 1)); }

if [[ "$(uname -s)" != Linux ]]; then
  fail "qualifica ALSA nativa eseguibile solo su Linux"
  exit 2
fi
pass "host Linux: $(uname -srmo)"

for tool in cmake c++ pkg-config; do
  if command -v "$tool" >/dev/null 2>&1; then pass "$tool: $(command -v "$tool")"; else fail "$tool non trovato"; fi
done

if [[ "$MODE" == "--fake" ]]; then
  note "modalità fake: non richiede header/libasound, pkg-config ALSA, /proc/asound o /dev/snd"
  if pkg-config --exists openssl; then pass "OpenSSL development metadata presente"; else warn "OpenSSL metadata assente; il target fake può comunque essere bloccato dal linker"; fi
else
  if pkg-config --exists alsa; then
    pass "libasound development metadata: $(pkg-config --modversion alsa)"
  else
    fail "pkg-config ALSA assente: installare libasound2-dev (header e linker development)"
  fi
  if [[ -r /usr/include/alsa/asoundlib.h ]]; then pass "header /usr/include/alsa/asoundlib.h presente"; else fail "header ALSA non presente"; fi
  if ldconfig -p 2>/dev/null | grep -q 'libasound\.so'; then pass "libasound runtime/linker library presente"; else fail "libasound non trovata dal dynamic linker"; fi
  if pkg-config --exists openssl; then pass "OpenSSL development metadata presente"; else warn "pkg-config OpenSSL non disponibile; CMake eseguirà la propria ricerca"; fi

  if [[ -r /proc/asound/cards ]]; then
    pass "/proc/asound/cards leggibile"
    sed 's/^/  /' /proc/asound/cards
  else
    warn "nessuna inventory ALSA in /proc/asound/cards (container o host senza schede)"
  fi
  if [[ -r /proc/asound/pcm ]]; then
    pass "/proc/asound/pcm leggibile"
    sed 's/^/  /' /proc/asound/pcm
  else
    warn "nessuna inventory PCM in /proc/asound/pcm"
  fi
  if [[ -d /dev/snd ]]; then
    pass "/dev/snd presente"
    find /dev/snd -maxdepth 2 -type c -printf '  %p %m %u:%g\n' 2>/dev/null | sort || true
  else
    warn "/dev/snd assente: non è possibile qualificare hardware in questo host"
  fi
fi

cat <<'NOTICE'
[INFO] Questo script NON apre stream PCM e NON esegue aplay/arecord.
[INFO] L'enumerazione kernel non dimostra negoziazione di formato, clock o continuità audio.
[INFO] Il test hardware effettivo deve essere eseguito sul VM42 con configurazione 2.3 isolata.
NOTICE

if [[ "$MODE" == "--preflight" ]]; then
  if (( failures > 0 )); then
    printf '[BLOCKED] preflight ALSA nativo: %d prerequisiti mancanti\n' "$failures"
    exit 2
  fi
  pass "preflight dipendenze ALSA completato"
  exit 0
fi

if [[ "$MODE" == "--build" ]]; then
  if (( failures > 0 )); then
    printf '[BLOCKED] build nativa non avviata: %d prerequisiti mancanti\n' "$failures"
    exit 2
  fi
  cmake -S "$ROOT" -B "$BUILD_DIR" \
    -DCHRONAURA_BUILD_OFFLINE_TESTS=ON \
    -DCHRONAURA_BUILD_ALSA_ENGINE=ON \
    -DCHRONAURA_BUILD_WASAPI_BACKEND=OFF
  cmake --build "$BUILD_DIR" --parallel
  ctest --test-dir "$BUILD_DIR" --output-on-failure
  pass "build Engine ALSA nativa e test CMake completati"
  exit 0
fi

if [[ "$MODE" == "--fake" ]]; then
  make -C "$ROOT/dsp-evolution/src" audio-backend-fake-test
  make -C "$ROOT/dsp-evolution/src" direct-engine-fake-test
  make -C "$ROOT/dsp-evolution/src" dsd-test dsd-stream-test dsd-dop-test dsd-modulators-test
  pass "suite software fake ALSA completata; non equivale a qualifica hardware"
  exit 0
fi

printf 'Uso: %s [--preflight|--build|--fake]\n' "$0" >&2
exit 64
