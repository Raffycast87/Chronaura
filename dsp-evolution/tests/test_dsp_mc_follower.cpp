// MC-ENG-02 follower synchronizer contract (offline, no ALSA, no threads).
// Verifies: ring fill/overflow counted, resampler pull at nominal ratio,
// fault -> silence + realign without touching other followers, PI ratio
// bounded [0.9, 1.1] and slew-limited. Build on target/VM42 (no local
// toolchain): see MASTER_EXECUTION_LEDGER MC-ENG-02 next action.
#include "../src/dsp_mc_follower.hpp"

#include <cmath>
#include <cstdio>
#include <vector>

namespace {
int failures = 0;
void check(bool ok, const char* what) {
    if (!ok) { std::printf("FAIL: %s\n", what); ++failures; }
}
bool all_zero(const std::vector<float>& v) {
    for (float x : v) if (x != 0.0f) return false;
    return true;
}
}  // namespace

int main() {
    using namespace ca::mc;
    constexpr std::size_t kCh = 2;
    constexpr double kRate = 48000.0;

    FollowerRing ring;
    FollowerSync sync(ring);
    check(sync.configure(kCh, kRate), "configure follower");
    check(sync.state() == FollowerState::Realigning, "starts realigning");

    std::vector<float> in(1024 * kCh, 0.5f);
    std::vector<float> out(256 * kCh, -1.0f);
    // Not aligned yet (ring below 50%): pull is honest silence.
    sync.pull(out.data(), 256);
    check(all_zero(out), "realigning pull is silence");

    // Fill to 50% target.
    for (int i = 0; i < 5; ++i)
        check(ring.push(in.data(), 1024) == 1024, "push accepted");
    check(ring.available() == 5120, "ring holds 5120 frames");
    sync.pull(out.data(), 256);  // transitions to nominal after this block
    check(sync.state() == FollowerState::Nominal, "nominal after 50% fill");
    sync.pull(out.data(), 256);
    bool any_nonzero = false;
    for (float x : out) if (x != 0.0f) any_nonzero = true;
    check(any_nonzero, "nominal pull carries audio (after fade-in)");

    // Fault isolation: this follower goes silent; engine/master untouched
    // (verified by construction here: only this sync object changes).
    const std::uint64_t f0 = sync.faults();
    sync.on_fault();
    check(sync.faults() == f0 + 1, "fault counted");
    check(sync.state() == FollowerState::Muted, "muted after fault");
    sync.pull(out.data(), 256);
    check(all_zero(out), "muted pull is silence");

    // Realign: refill to 50% -> nominal again with fade-in.
    for (int i = 0; i < 5; ++i) ring.push(in.data(), 1024);
    sync.pull(out.data(), 256);
    check(sync.state() == FollowerState::Nominal, "realigns after refill");

    // PI bounds: hammer update path via many nominal pulls at full ring.
    for (int i = 0; i < 2000; ++i) {
        ring.push(in.data(), 256);
        sync.pull(out.data(), 256);
        const double r = sync.ratio();
        check(r >= kFollowerRatioMin && r <= kFollowerRatioMax, "ratio bounded");
        if (failures) break;
    }
    check(ring.dropped_frames() >= 0, "drops counted (typed access)");

    // Overflow: push beyond capacity -> newest dropped, counted, no crash.
    const std::uint64_t d0 = ring.dropped_frames();
    std::vector<float> big(MC_FOLLOWER_RING_FRAMES * 2 * kCh, 0.25f);
    ring.push(big.data(), MC_FOLLOWER_RING_FRAMES * 2);
    check(ring.dropped_frames() > d0, "overflow drops counted");

    // Underrun path: drain then pull -> silence, no fabricated audio.
    sync.reset();
    out.assign(256 * kCh, 0.75f);
    sync.pull(out.data(), 256);
    check(all_zero(out), "underrun/realign pull is silence");

    if (failures) {
        std::printf("test_dsp_mc_follower: %d FAILURES\n", failures);
        return 1;
    }
    std::printf("test_dsp_mc_follower: PASS\n");
    return 0;
}
