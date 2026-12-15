#include "../src/audio_backend_wasapi.hpp"

#include <iostream>
#include <string>
#include <vector>

namespace {
std::string json_string(const std::string& value) {
    std::string out = "\"";
    for (const unsigned char c : value) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    static const char hex[] = "0123456789abcdef";
                    out += "\\u00"; out += hex[c >> 4]; out += hex[c & 0x0f];
                } else out += static_cast<char>(c);
        }
    }
    out += '"';
    return out;
}

bool enumerate(ca::audio::Direction direction,
               std::vector<ca::audio::WasapiEndpointInfo>& devices) {
    std::string error;
    if (!ca::audio::enumerate_wasapi_endpoints(direction, devices, error)) {
        std::cerr << "ERROR " << (direction == ca::audio::Direction::Capture ? "capture" : "playback")
                  << ": " << error << '\n';
        return false;
    }
    return true;
}

void emit_json(const char* key, const std::vector<ca::audio::WasapiEndpointInfo>& devices) {
    std::cout << json_string(key) << ":[";
    for (std::size_t i = 0; i < devices.size(); ++i) {
        if (i) std::cout << ',';
        std::cout << "{\"id\":" << json_string(devices[i].id)
                  << ",\"name\":" << json_string(devices[i].name)
                  << ",\"is_default\":" << (devices[i].is_default ? "true" : "false") << '}';
    }
    std::cout << ']';
}
}

int main(int argc, char** argv) {
    const bool json = argc == 2 && std::string(argv[1]) == "--json";
    if (argc > 2 || (argc == 2 && !json)) {
        std::cerr << "Usage: chronaura_wasapi_probe [--json]\n";
        return 64;
    }

    std::vector<ca::audio::WasapiEndpointInfo> capture, playback;
    if (!enumerate(ca::audio::Direction::Capture, capture) ||
        !enumerate(ca::audio::Direction::Playback, playback)) return 2;

    if (json) {
        std::cout << "{\"schema\":\"chronaura-wasapi-endpoints/1\",";
        emit_json("capture", capture);
        std::cout << ',';
        emit_json("playback", playback);
        std::cout << ",\"pcm_opened\":false,\"capabilities_verified\":false}\n";
        return 0;
    }

    for (const auto* group : {&capture, &playback}) {
        const char* label = group == &capture ? "CAPTURE" : "PLAYBACK";
        std::cout << label << " endpoints=" << group->size() << '\n';
        for (const auto& device : *group) {
            std::cout << (device.is_default ? "* " : "  ") << device.name
                      << "\n    id=" << device.id << '\n';
        }
    }
    std::cout << "NOTE: read-only enumeration only; no audio stream was opened.\n";
    return 0;
}
