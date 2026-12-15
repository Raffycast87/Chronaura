#include "../src/runtime_interlock.hpp"
#include <cstdio>
#include <cstdlib>
#include <string>
#include <unistd.h>

int main() {
    char dir_template[] = "/tmp/chronaura-lock-test-XXXXXX";
    char* dir = ::mkdtemp(dir_template);
    if (!dir) return 2;
    const std::string path = std::string(dir) + "/engine-lab.lock";
    std::string error;
    ca::RuntimeInterlock engine, lab, lab_after;
    if (!engine.acquire(path, error)) { std::fprintf(stderr, "first lock failed: %s\n", error.c_str()); return 3; }
    if (lab.acquire(path, error)) { std::fprintf(stderr, "second lock unexpectedly acquired\n"); return 4; }
    engine.release();
    if (!lab_after.acquire(path, error)) { std::fprintf(stderr, "lock not released: %s\n", error.c_str()); return 5; }
    lab_after.release();
    ::unlink(path.c_str());
    ::rmdir(dir);
    std::puts("PASS C++ Engine/Lab exclusive runtime interlock");
    return 0;
}
