#include "audio_backend_alsa.hpp"
#include <alsa/asoundlib.h>
#include <cerrno>
#include <memory>
#include <string>

namespace ca::audio {
namespace {
class AlsaPcmStream final : public PcmStream {
public:
    explicit AlsaPcmStream(snd_pcm_t* handle) noexcept : handle_(handle) {}
    ~AlsaPcmStream() override { if (handle_) snd_pcm_close(handle_); }
    int prepare() noexcept override { return snd_pcm_prepare(handle_); }
    int start() noexcept override { return snd_pcm_start(handle_); }
    int wait(int timeout_ms) noexcept override { return snd_pcm_wait(handle_, timeout_ms); }
    long read_s16(std::int16_t* dst, std::uint64_t frames) noexcept override {
        return static_cast<long>(snd_pcm_readi(handle_, dst, static_cast<snd_pcm_uframes_t>(frames)));
    }
    long write_frames(const void* src, std::uint64_t frames) noexcept override {
        return static_cast<long>(snd_pcm_writei(handle_, src, static_cast<snd_pcm_uframes_t>(frames)));
    }
    int recover(int error, int silent) noexcept override { return snd_pcm_recover(handle_, error, silent); }
    int state() const noexcept override { return static_cast<int>(snd_pcm_state(handle_)); }
    const char* state_name(int state) const noexcept override {
        const char* value = snd_pcm_state_name(static_cast<snd_pcm_state_t>(state));
        return value ? value : "?";
    }
    int delay(long& frames) noexcept override {
        snd_pcm_sframes_t value = 0;
        const int rc = snd_pcm_delay(handle_, &value);
        frames = rc == 0 ? static_cast<long>(value) : -1L;
        return rc;
    }
    int drain() noexcept override { return snd_pcm_drain(handle_); }
private:
    snd_pcm_t* handle_ = nullptr;
};

std::unique_ptr<PcmStream> fail(const OpenRequest& request, int code, const char* what,
                                int& error_code, std::string& error) {
    error_code = code;
    error = std::string(what) + " (" + request.device + "): " + snd_strerror(code);
    return {};
}
} // namespace

const char* AlsaAudioBackend::name() const noexcept { return "alsa"; }

std::unique_ptr<PcmStream> AlsaAudioBackend::open(const OpenRequest& request, Negotiated& negotiated,
                                                  int& error_code, std::string& error) {
    error_code = 0;
    if (!valid_pcm_precision(request.valid_bits, request.format)) {
        error_code = -EINVAL;
        error = "precisione PCM valida incompatibile con il contenitore richiesto";
        return {};
    }
    snd_pcm_t* handle = nullptr;
    const snd_pcm_stream_t stream = request.direction == Direction::Capture
        ? SND_PCM_STREAM_CAPTURE : SND_PCM_STREAM_PLAYBACK;
    int rc = snd_pcm_open(&handle, request.device.c_str(), stream, 0);
    if (rc < 0) return fail(request, rc, "apertura", error_code, error);
    auto close_on_error = [&](const char* what, int code) -> std::unique_ptr<PcmStream> {
        snd_pcm_close(handle);
        return fail(request, code, what, error_code, error);
    };

    snd_pcm_hw_params_t* hw;
    snd_pcm_hw_params_alloca(&hw);
    if ((rc = snd_pcm_hw_params_any(handle, hw)) < 0) return close_on_error("hw_params_any", rc);
    if ((rc = snd_pcm_hw_params_set_rate_resample(handle, hw, request.disable_resampling ? 0U : 1U)) < 0)
        return close_on_error("set_rate_resample", rc);
    if ((rc = snd_pcm_hw_params_set_access(handle, hw, SND_PCM_ACCESS_RW_INTERLEAVED)) < 0)
        return close_on_error("accesso interleaved", rc);
    const snd_pcm_format_t format = request.format == SampleFormat::S16_LE ? SND_PCM_FORMAT_S16_LE :
        request.format == SampleFormat::S24_3LE ? SND_PCM_FORMAT_S24_3LE : SND_PCM_FORMAT_S32_LE;
    if ((rc = snd_pcm_hw_params_set_format(handle, hw, format)) < 0) return close_on_error("formato", rc);
    if ((rc = snd_pcm_hw_params_set_channels(handle, hw, request.channels)) < 0) return close_on_error("canali", rc);
    if ((rc = snd_pcm_hw_params_set_rate(handle, hw, request.rate, 0)) < 0)
        return close_on_error(("frequenza " + std::to_string(request.rate) + " Hz non supportata esattamente").c_str(), rc);

    snd_pcm_uframes_t buffer = static_cast<snd_pcm_uframes_t>(request.buffer_frames);
    snd_pcm_uframes_t period = static_cast<snd_pcm_uframes_t>(request.period_frames);
    int dir = 0;
    if ((rc = snd_pcm_hw_params_set_buffer_size_near(handle, hw, &buffer)) < 0) return close_on_error("buffer", rc);
    if ((rc = snd_pcm_hw_params_set_period_size_near(handle, hw, &period, &dir)) < 0) return close_on_error("periodo", rc);
    if ((rc = snd_pcm_hw_params(handle, hw)) < 0) return close_on_error("hw_params", rc);

    // Read back every hardware parameter after snd_pcm_hw_params(). A successful
    // setter is not enough for Direct/strict operation: fail closed if ALSA's
    // committed configuration cannot be read back or differs from the request.
    unsigned rate = 0, channels = 0;
    int rate_dir = 0;
    snd_pcm_format_t negotiated_format = static_cast<snd_pcm_format_t>(0);
    if ((rc = snd_pcm_hw_params_get_buffer_size(hw, &buffer)) < 0)
        return close_on_error("lettura buffer negoziato", rc);
    if ((rc = snd_pcm_hw_params_get_period_size(hw, &period, &dir)) < 0)
        return close_on_error("lettura periodo negoziato", rc);
    if ((rc = snd_pcm_hw_params_get_rate(hw, &rate, &rate_dir)) < 0)
        return close_on_error("lettura frequenza negoziata", rc);
    if ((rc = snd_pcm_hw_params_get_channels(hw, &channels)) < 0)
        return close_on_error("lettura canali negoziati", rc);
    if ((rc = snd_pcm_hw_params_get_format(hw, &negotiated_format)) < 0)
        return close_on_error("lettura formato negoziato", rc);
    const char* format_name = snd_pcm_format_name(negotiated_format);
    const snd_pcm_format_t expected_format = request.format == SampleFormat::S16_LE ? SND_PCM_FORMAT_S16_LE :
        request.format == SampleFormat::S24_3LE ? SND_PCM_FORMAT_S24_3LE : SND_PCM_FORMAT_S32_LE;

    if (rate != request.rate || rate_dir != 0) {
        return close_on_error(("ALSA ha negoziato " + std::to_string(rate) +
                               " Hz invece dei " + std::to_string(request.rate) + " Hz richiesti").c_str(), -EINVAL);
    }
    if (channels != request.channels) {
        return close_on_error(("ALSA ha negoziato " + std::to_string(channels) +
                               " canali invece dei " + std::to_string(request.channels) + " richiesti").c_str(), -EINVAL);
    }
    if (negotiated_format != expected_format) {
        return close_on_error(("ALSA ha negoziato il formato " + std::string(format_name ? format_name : "?") +
                               " invece del formato richiesto").c_str(), -EINVAL);
    }
    if (period == 0 || buffer == 0 || period > buffer) {
        return close_on_error("ALSA ha negoziato dimensioni periodo/buffer incoerenti", -EINVAL);
    }

    negotiated.rate = rate;
    negotiated.channels = channels;
    negotiated.period_frames = static_cast<std::uint64_t>(period);
    negotiated.buffer_frames = static_cast<std::uint64_t>(buffer);
    negotiated.format = format_name ? format_name : "?";
    negotiated.shared_mixer_bypassed = request.device.rfind("hw:", 0) == 0;
    negotiated.clock_domain = "alsa-endpoint-clock-not-physically-qualified";

    if (request.direction == Direction::Playback) {
        snd_pcm_sw_params_t* sw;
        snd_pcm_sw_params_alloca(&sw);
        if ((rc = snd_pcm_sw_params_current(handle, sw)) < 0) return close_on_error("sw_params_current", rc);
        if ((rc = snd_pcm_sw_params_set_start_threshold(handle, sw, period)) < 0) return close_on_error("start_threshold", rc);
        if ((rc = snd_pcm_sw_params_set_avail_min(handle, sw, period)) < 0) return close_on_error("avail_min", rc);
        if ((rc = snd_pcm_sw_params(handle, sw)) < 0) return close_on_error("sw_params", rc);
    }
    error.clear();
    return std::unique_ptr<PcmStream>(new AlsaPcmStream(handle));
}
} // namespace ca::audio
