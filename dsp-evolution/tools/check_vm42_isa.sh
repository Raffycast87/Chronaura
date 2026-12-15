#!/usr/bin/env bash
set -Eeuo pipefail
CXX="${CXX:-g++}"
FLAGS=(-O3 -std=c++17 -march=x86-64 -mtune=haswell -msse2 -mno-sse4.1 -mno-sse4.2 -mno-avx -mno-avx2 -mno-fma -Wall -Wextra -Werror)
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

MACROS="$($CXX "${FLAGS[@]}" -dM -E -x c++ /dev/null)"
for required in __SSE2__; do
  grep -q "#define ${required} " <<<"$MACROS" || { echo "FAIL: macro $required assente" >&2; exit 1; }
done
for forbidden in __SSE4_1__ __SSE4_2__ __AVX__ __AVX2__ __FMA__ __AVX512F__; do
  if grep -q "#define ${forbidden} " <<<"$MACROS"; then
    echo "FAIL: macro ISA non supportata sul VM42: $forbidden" >&2
    exit 1
  fi
done

cat > "$TMP/isa.cpp" <<'CPP'
#include <emmintrin.h>
__attribute__((noinline)) double sse2_probe(const double* a, const double* b) {
    const __m128d x = _mm_loadu_pd(a);
    const __m128d y = _mm_loadu_pd(b);
    const __m128d z = _mm_add_pd(_mm_mul_pd(x, y), x);
    double out[2];
    _mm_storeu_pd(out, z);
    return out[0] + out[1];
}
int main() { const double a[2]={1.0,2.0}, b[2]={3.0,4.0}; return sse2_probe(a,b)==14.0 ? 0 : 1; }
CPP
"$CXX" "${FLAGS[@]}" "$TMP/isa.cpp" -o "$TMP/isa_probe"
"$TMP/isa_probe"
DIS="$(objdump -d -M intel "$TMP/isa_probe")"
if grep -Eiq '\b(ymm|zmm)[0-9]+\b|\bvzeroupper\b|\b(v(add|sub|mul|div|mov|fm|blend|perm|broadcast|shuf|sqrt|and|or|xor|cmp|round|insert|extract)[a-z0-9]*)\b' <<<"$DIS"; then
  echo "FAIL: istruzioni AVX/VEX rilevate nel binario VM42" >&2
  exit 1
fi
grep -q 'mulpd' <<<"$DIS" || { echo "FAIL: kernel SSE2 atteso non trovato" >&2; exit 1; }
echo "PASS VM42 ISA baseline: x86-64 + SSE2; SSE4.x non richiesti; AVX/AVX2/FMA disabilitati; binario SSE2 verificato"

# When supplied, inspect the actual ChronAura binary too (not only the probe).
if [[ -n "${CHRONAURA_CHECK_BINARY:-}" ]]; then
  [[ -x "$CHRONAURA_CHECK_BINARY" ]] || { echo "FAIL: binario non eseguibile: $CHRONAURA_CHECK_BINARY" >&2; exit 1; }
  BIN_DIS="$(objdump -d -M intel "$CHRONAURA_CHECK_BINARY")"
  if grep -Eiq '\b(ymm|zmm)[0-9]+\b|\bvzeroupper\b|\b(v(add|sub|mul|div|mov|fm|blend|perm|broadcast|shuf|sqrt|and|or|xor|cmp|round|insert|extract)[a-z0-9]*)\b' <<<"$BIN_DIS"; then
    echo "FAIL: istruzioni AVX/VEX rilevate nel binario ChronAura: $CHRONAURA_CHECK_BINARY" >&2
    exit 1
  fi
  echo "PASS ChronAura binary ISA: nessuna istruzione AVX/VEX nel binario controllato"
fi
