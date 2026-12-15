#include "../src/dsp.hpp"
#include <array>
#include <cstdio>
#include <vector>

int main() {
    ca::Asrc asrc;
    constexpr int max_push = 128;
    asrc.init(max_push);
    const int capacity = asrc.capacity();
    const int initial_buffered = asrc.buffered();
    std::array<double, 256> left{}, right{};
    for (int i = 0; i < 64; ++i) { left[static_cast<std::size_t>(i)] = 0.1; right[static_cast<std::size_t>(i)] = -0.1; }
    if (!asrc.push(left.data(), right.data(), 64)) return 1;
    if (asrc.capacity() != capacity) return 2;
    // Exhaust the fixed buffer deliberately. The operation must fail without
    // changing the allocation/capacity and without accepting partial input.
    if (asrc.push(left.data(), right.data(), capacity)) return 3;
    if (asrc.capacity() != capacity) return 4;
    if (asrc.buffered() != initial_buffered + 64) return 5;
    std::puts("PASS ASRC fixed-capacity push: overflow rejected, no vector growth");
    return 0;
}
