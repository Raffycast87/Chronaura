#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MANIFEST="$ROOT/PACKAGE_FILES.sha256"
if [[ ! -r "$MANIFEST" ]]; then
  echo "Manifest non trovato: $MANIFEST" >&2
  exit 2
fi
cd "$ROOT"
sha256sum --check --strict "$MANIFEST"
echo "PASS: manifest ChronAura verificato."
