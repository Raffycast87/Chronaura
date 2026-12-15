#include "../src/audio_backend_alsa.hpp"
#include <array>
#include <cstdio>
#include <cstdint>

int main() {
    std::string factory_error;
    auto unknown = ca::audio::make_audio_backend("pipewire", factory_error);
    if (unknown || factory_error.empty()) {
        std::fprintf(stderr, "FAIL unknown backend should be rejected explicitly\n"); return 1;
    }
    auto backend = ca::audio::make_audio_backend("ALSA", factory_error);
    if (!backend || !factory_error.empty() || std::string(backend->name()) != "alsa") {
        std::fprintf(stderr, "FAIL ALSA backend factory: %s\n", factory_error.c_str()); return 1;
    }
    ca::audio::OpenRequest cap_req;
    cap_req.device = "hw:CARD=FAKE,DEV=0";
    cap_req.direction = ca::audio::Direction::Capture;
    cap_req.format = ca::audio::SampleFormat::S16_LE;
    cap_req.valid_bits = 16;
    cap_req.rate = 44100;
    cap_req.channels = 2;
    cap_req.period_frames = 32;
    cap_req.buffer_frames = 256;
    ca::audio::Negotiated cap_neg;
    int error = 0; std::string message;
    auto cap = backend->open(cap_req, cap_neg, error, message);
    if (!cap || cap_neg.rate != 44100 || cap_neg.channels != 2 ||
        cap_neg.period_frames != 32 || cap_neg.buffer_frames != 256) {
        std::fprintf(stderr, "FAIL capture backend: %s (rate=%u period=%llu buffer=%llu)\n",
                     message.c_str(), cap_neg.rate,
                     (unsigned long long)cap_neg.period_frames,
                     (unsigned long long)cap_neg.buffer_frames);
        return 1;
    }
    if (cap->prepare() < 0 || cap->start() < 0 || cap->wait(100) <= 0) {
        std::fprintf(stderr, "FAIL capture stream state/wait\n"); return 1;
    }
    std::array<std::int16_t, 64> input{};
    const long got = cap->read_s16(input.data(), 32);
    if (got != 32 || cap->state() < 0 || !cap->state_name(cap->state())) {
        std::fprintf(stderr, "FAIL capture frame transfer\n"); return 1;
    }

    ca::audio::OpenRequest play_req = cap_req;
    play_req.direction = ca::audio::Direction::Playback;
    play_req.format = ca::audio::SampleFormat::S32_LE;
    play_req.valid_bits = 16;
    ca::audio::Negotiated play_neg;
    auto play = backend->open(play_req, play_neg, error, message);
    if (!play || play_neg.rate != 44100 || play_neg.channels != 2) {
        std::fprintf(stderr, "FAIL playback backend: %s\n", message.c_str()); return 1;
    }
    std::array<std::int32_t, 64> output{};
    if (play->prepare() < 0 || play->start() < 0 || play->write_frames(output.data(), 32) != 32) {
        std::fprintf(stderr, "FAIL playback frame transfer\n"); return 1;
    }
    long delay = -1;
    if (play->delay(delay) < 0 || play->drain() < 0) {
        std::fprintf(stderr, "FAIL playback delay/drain\n"); return 1;
    }

    ca::audio::OpenRequest packed_req = play_req;
    packed_req.format = ca::audio::SampleFormat::S24_3LE;
    ca::audio::Negotiated packed_neg;
    auto packed = backend->open(packed_req, packed_neg, error, message);
    std::array<std::uint8_t, 32U * 2U * 3U> packed_output{};
    if (!packed || packed_neg.format != "S24_3LE" ||
        packed->write_frames(packed_output.data(), 32) != 32) {
        std::fprintf(stderr, "FAIL packed S24 playback: %s\n", message.c_str()); return 1;
    }

    ca::audio::OpenRequest invalid_req = packed_req;
    invalid_req.format = ca::audio::SampleFormat::S16_LE;
    invalid_req.valid_bits = 24;
    ca::audio::Negotiated invalid_neg;
    auto invalid = backend->open(invalid_req, invalid_neg, error, message);
    if (invalid || error >= 0 || message.empty()) {
        std::fprintf(stderr, "FAIL invalid precision/container pair must be rejected\n"); return 1;
    }

    // Negative read-back tests: ALSA must fail closed if the committed
    // parameters differ from the requested format/channel contract, or if a
    // post-commit getter fails. These are fake-driver injections, not hardware.
    auto expect_readback_rejection = [&](const char* variable) {
        setenv(variable, "1", 1);
        ca::audio::Negotiated rejected_neg;
        int rejected_error = 0; std::string rejected_message;
        auto rejected = backend->open(cap_req, rejected_neg, rejected_error, rejected_message);
        unsetenv(variable);
        if (rejected || rejected_error >= 0 || rejected_message.empty()) {
            std::fprintf(stderr, "FAIL ALSA read-back guard did not reject %s\n", variable);
            return false;
        }
        return true;
    };
    if (!expect_readback_rejection("FAKE_NEG_FORMAT") ||
        !expect_readback_rejection("FAKE_NEG_CHANNELS") ||
        !expect_readback_rejection("FAKE_GET_BUFFER_FAIL") ||
        !expect_readback_rejection("FAKE_GET_PERIOD_FAIL") ||
        !expect_readback_rejection("FAKE_GET_RATE_FAIL")) return 1;

    std::puts("PASS AudioBackend abstraction: ALSA adapter negotiation/read-back, transfer, failure guards and RAII");
    return 0;
}
