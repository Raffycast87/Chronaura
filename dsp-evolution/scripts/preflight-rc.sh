#!/usr/bin/env bash
# Non-destructive ChronAura RC preflight for the real VM42.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
printf '%s\n' 'ChronAura 2.3 RC — VM42 preflight' '================================='
printf 'Date: '; date -Is 2>/dev/null || date
printf 'Kernel: '; uname -srmo 2>/dev/null || uname -a
printf 'Architecture: '; uname -m
printf '\n[CPU]\n'
if [[ -r /proc/cpuinfo ]]; then
  grep -m1 -E '^model name|^Hardware' /proc/cpuinfo || true
  grep -m1 '^flags' /proc/cpuinfo | tr ' ' '\n' | grep -E '^(sse2|ssse3|sse4_1|sse4_2|avx|avx2|fma)$' | sort -u | tr '\n' ' '
  printf '\n'
fi
printf 'Online CPUs: '; getconf _NPROCESSORS_ONLN 2>/dev/null || echo unknown
printf '\n[ALSA]\n'
if command -v aplay >/dev/null 2>&1; then aplay -l 2>&1 || true; else echo 'aplay: not installed'; fi
if command -v arecord >/dev/null 2>&1; then arecord -l 2>&1 || true; else echo 'arecord: not installed'; fi
if [[ -r /proc/asound/cards ]]; then cat /proc/asound/cards; else echo '/proc/asound/cards unavailable'; fi
printf '\n[DEPENDENCIES]\n'
command -v g++ || true
g++ --version 2>/dev/null | head -1 || true
if [[ -r /usr/include/alsa/asoundlib.h ]]; then echo 'ALSA development headers: present'; else echo 'ALSA development headers: MISSING (libasound2-dev)'; fi
python3 --version 2>&1 || true
python3 -c 'import numpy; print("NumPy:", numpy.__version__)' 2>&1 || echo 'NumPy: not installed (Virtual DAC Lab service will not be started)'
command -v systemctl || true
printf '\n[CHRONAURA SERVICES]\n'
for u in chronaura-engine.service chronaura-2.3-engine.service chronaura-2.3-studio.service chronaura-2.3-lab.service mpd.service; do
  if command -v systemctl >/dev/null 2>&1; then
    printf '%-34s ' "$u"; systemctl is-active "$u" 2>/dev/null || true
  fi
done
printf '\n[DEVICES]\n'
ls -l /dev/snd 2>&1 || true
printf '\n[DIGITAL TRANSPORT INVENTORY — READ ONLY]\n'
if [[ -x "$ROOT/tools/hardware_transport_inventory.py" ]]; then
  "$ROOT/tools/hardware_transport_inventory.py" 2>/dev/null || python3 "$ROOT/tools/hardware_transport_inventory.py" 2>/dev/null || true
else
  echo 'hardware_transport_inventory.py non trovato'
fi
printf '\nNota: questo preflight non modifica priorita, governor, servizi, bus I2C o dispositivi audio.\n'
