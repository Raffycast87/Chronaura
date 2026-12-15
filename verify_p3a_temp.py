# -*- coding: utf-8 -*-
"""Verifica statica rapida del mattoncino P3a (nessun compilatore invocato).

Controlla che engine_context.hpp sia C++17 puro, non-owning, privo di
allocazioni dinamiche e header OS, che il test unitario e la registrazione
CMake siano coerenti e che la checklist PLAN_P3.md abbia P3a completata.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HEADER = ROOT / "dsp-evolution" / "src" / "engine_context.hpp"
TEST = ROOT / "dsp-evolution" / "tests" / "test_engine_context.cpp"
CMAKE = ROOT / "CMakeLists.txt"
PLAN = ROOT / "PLAN_P3.md"

failures = []


def check(name, condition, detail=""):
    if condition:
        print("PASS: " + name)
    else:
        failures.append(name + (" :: " + detail if detail else ""))
        print("FAIL: " + name + (" :: " + detail if detail else ""))


header_text = HEADER.read_text(encoding="utf-8")
test_text = TEST.read_text(encoding="utf-8")
cmake_text = CMAKE.read_text(encoding="utf-8")
plan_text = PLAN.read_text(encoding="utf-8")

# 1. Header: solo include standard minimali, nessun header OS/driver.
includes = re.findall(r"#include\s+[<\"]([^>\"]+)[>\"]", header_text)
check("header include whitelist (cstddef/cstdint)", set(includes) <= {"cstddef", "cstdint"},
      "found=" + str(sorted(includes)))

# 2. Header: pattern vietati nel percorso realtime / dipendenze OS.
forbidden_header = [
    "new ", "delete", "malloc", "calloc", "realloc", "free(",
    "std::vector", "std::string", "std::mutex", "std::unique_ptr", "std::shared_ptr",
    "<memory>", "<vector>", "<string>", "<mutex>", "<new>",
    "windows.h", "avrt", "pthread", "sched.h", "unistd.h", "alsa/",
    "iostream", "fstream", "cstdio",
    "throw", "try {", "catch", "virtual", "= delete", "thread_local",
]
for token in forbidden_header:
    check("header privo di " + repr(token), token not in header_text)

# 3. Header: bilanciamento parentesi/graffe e struttura contratto.
check("header '#pragma once' presente", "#pragma once" in header_text)
check("header graffe bilanciate", header_text.count("{") == header_text.count("}"))
check("header parentesi bilanciate", header_text.count("(") == header_text.count(")"))
check("header namespace ca::engine", "namespace ca::engine" in header_text)
check("header chiuso con commento namespace",
      header_text.rstrip().endswith("} // namespace ca::engine"))
check("header struct WorkerContext", "struct WorkerContext" in header_text)
check("header puntatori non-owning const capture",
      "const double* capture_frames_f64" in header_text)
check("header puntatori non-owning playback", "double* playback_frames_f64" in header_text)
check("header BlockState enum", "enum class BlockState" in header_text)
check("header is_valid() const noexcept", "constexpr bool is_valid() const noexcept" in header_text)

# 4. Test unitario: coerenza con il contratto.
check("test include engine_context.hpp", '#include "engine_context.hpp"' in test_text)
check("test main presente", "int main(" in test_text)
check("test esito PASSED", "PASSED" in test_text)
check("test return 0", "return 0;" in test_text)
check("test graffe bilanciate", test_text.count("{") == test_text.count("}"))
check("test parentesi bilanciate", test_text.count("(") == test_text.count(")"))
for token in ["new ", "malloc", "std::vector", "std::mutex", "windows.h", "pthread"]:
    check("test privo di " + repr(token), token not in test_text)
check("test valida is_valid() negativo", "!ctx.is_valid()" in test_text)
check("test valida is_valid() positivo", "ctx.is_valid()" in test_text)

# 5. CMake: registrazione target/test.
check("CMake target chronaura_test_engine_context", "chronaura_test_engine_context" in cmake_text)
check("CMake sorgente test registrato",
      "dsp-evolution/tests/test_engine_context.cpp" in cmake_text)
check("CMake add_test engine_context_contract", "engine_context_contract" in cmake_text)
check("CMake link chronaura_dsp_core",
      re.search(r"target_link_libraries\(chronaura_test_engine_context\s+PRIVATE\s+chronaura_dsp_core\)",
                cmake_text) is not None)

# 6. Checklist PLAN_P3.md: sezione P3a interamente spuntata.
p3a_section = plan_text.split("## P3b")[0]
check("PLAN_P3 sezione P3a presente", "## P3a" in p3a_section)
check("PLAN_P3 P3a tre voci spuntate", p3a_section.count("- [x]") == 3,
      "spuntate=" + str(p3a_section.count("- [x]")))

print()
if failures:
    print("RESULT: FAIL (" + str(len(failures)) + " problemi)")
    for item in failures:
        print("  - " + item)
    sys.exit(1)
print("RESULT: PASS (P3a contratto statico verificato senza compilatori)")
sys.exit(0)
