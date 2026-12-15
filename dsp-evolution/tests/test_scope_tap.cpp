#include <cassert>
#include <cstdint>
#include <iostream>
#include "../src/scope_tap.hpp"

int main() {
    ca::SpscScopeQueue<2> q;
    auto* a = q.producer_acquire();
    assert(a);
    a->sequence = 11; a->input_frames = 3; a->input[0] = -32768; a->input[1] = 32767;
    q.producer_publish();
    auto* b = q.producer_acquire();
    assert(b);
    b->sequence = 12; b->input_frames = 2; b->input[0] = 123; b->input[1] = -456;
    q.producer_publish();
    assert(q.pending() == 2);
    assert(q.producer_acquire() == nullptr);
    assert(q.dropped() == 1);
    const auto* r1 = q.consumer_acquire();
    assert(r1 && r1->sequence == 11 && r1->input[0] == -32768 && r1->input[1] == 32767);
    q.consumer_release();
    const auto* r2 = q.consumer_acquire();
    assert(r2 && r2->sequence == 12 && r2->input[0] == 123 && r2->input[1] == -456);
    q.consumer_release();
    assert(q.pending() == 0);
    auto* c = q.producer_acquire();
    assert(c);
    c->sequence = 13; q.producer_publish();
    const auto* r3 = q.consumer_acquire();
    assert(r3 && r3->sequence == 13);
    q.consumer_release();
    std::cout << "PASS scope SPSC queue: bounded, ordered, non-blocking producer, overflow counted\n";
}
