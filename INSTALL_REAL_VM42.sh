#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ${EUID:-$(id -u)} -ne 0 ]]; then echo "Uso: sudo bash INSTALL_REAL_VM42.sh" >&2; exit 1; fi
if ! command -v apt-get >/dev/null 2>&1; then echo "Questo installer automatico richiede apt-get (Debian/Volumio)." >&2; exit 2; fi
export DEBIAN_FRONTEND=noninteractive
PACKAGES=(build-essential g++ make pkg-config libasound2-dev libssl-dev python3 python3-numpy python3-venv)
MISSING=()
for package in "${PACKAGES[@]}"; do
  if ! dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q 'install ok installed'; then
    MISSING+=("$package")
  fi
done
if ((${#MISSING[@]})); then
  apt-get update
  apt-get install -y --no-install-recommends "${MISSING[@]}"
fi
bash "$ROOT/dsp-evolution/scripts/preflight-rc.sh"
bash "$ROOT/dsp-evolution/scripts/install-rc.sh" "$@"
