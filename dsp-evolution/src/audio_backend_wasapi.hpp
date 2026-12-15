#pragma once

#include "audio_backend.hpp"

#include <vector>

namespace ca::audio {

struct WasapiEndpointInfo {
    std::string id;          // IMMDevice endpoint ID (UTF-8)
    std::string name;        // PKEY_Device_FriendlyName (UTF-8)
    Direction direction = Direction::Playback;
    bool is_default = false;
};

// Read-only endpoint inventory. It does not activate IAudioClient and does not
// reserve/open an audio stream.
bool enumerate_wasapi_endpoints(Direction direction,
                                std::vector<WasapiEndpointInfo>& endpoints,
                                std::string& error);

class WasapiAudioBackend final : public AudioBackend {
public:
    const char* name() const noexcept override;
    std::unique_ptr<PcmStream> open(const OpenRequest& request,
                                    Negotiated& negotiated,
                                    int& error_code,
                                    std::string& error) override;
};

} // namespace ca::audio
