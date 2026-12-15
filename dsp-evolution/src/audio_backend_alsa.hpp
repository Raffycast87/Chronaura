#pragma once
#include "audio_backend.hpp"

namespace ca::audio {
class AlsaAudioBackend final : public AudioBackend {
public:
    const char* name() const noexcept override;
    std::unique_ptr<PcmStream> open(const OpenRequest& request, Negotiated& negotiated,
                                    int& error_code, std::string& error) override;
};
} // namespace ca::audio
