#!/usr/bin/env bash
# Differentially tests PCM output from the frozen 2.1 DSP and the 2.2 DSP.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
CXX="${CXX:-g++}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
CXXFLAGS=(-O3 -std=c++17 -march=x86-64 -mtune=haswell -msse4.2 -mno-avx -mno-avx2 -mno-fma -Wall -Wextra)
"$CXX" "${CXXFLAGS[@]}" -I tests/reference/2.1 tests/pcm_compat.cpp -o "$TMP/pcm21"
"$CXX" "${CXXFLAGS[@]}" -I src tests/pcm_compat.cpp -o "$TMP/pcm22"

cases=(
  "filters/x8_lin_1024.caf 24 off off"
  "filters/x8_lin_1024.caf 24 on off"
  "filters/x8_lin_1024.caf 32 off amir"
  "filters/x16_lin_2048.caf 32 on amir"
  "filters/x8_min_1024.caf 24 off amir"
)
for spec in "${cases[@]}"; do
  read -r filter bits drift eq <<<"$spec"
  tag="$(basename "$filter" .caf)-b${bits}-${drift}-${eq}"
  "$TMP/pcm21" "$filter" "$bits" "$drift" "$eq" > "$TMP/${tag}.21.raw"
  "$TMP/pcm22" "$filter" "$bits" "$drift" "$eq" > "$TMP/${tag}.22.raw"
  if ! cmp -s "$TMP/${tag}.21.raw" "$TMP/${tag}.22.raw"; then
    echo "FAIL: PCM 2.1 != 2.2: $tag" >&2
    exit 1
  fi
  bytes="$(stat -c %s "$TMP/${tag}.21.raw")"
  sha="$(sha256sum "$TMP/${tag}.21.raw" | awk '{print $1}')"
  echo "PASS: $tag — $bytes byte identici — SHA256 $sha"
done
echo "PASS: tutti i casi PCM 2.1/2.2 sono byte-identici"
