#include "audio_backend.hpp"
#include <algorithm>
#include <cctype>

#if defined(_WIN32)
#include "audio_backend_wasapi.hpp"
#else
#include "audio_backend_alsa.hpp"
#endif

namespace ca::audio {
std::unique_ptr<AudioBackend> make_audio_backend(const std::string& requested, std::string& error) {
    std::string name = requested;
    std::transform(name.begin(), name.end(), name.begin(), [](unsigned char c) {
        return static_cast<char>(std::tolower(c));
    });
#if defined(_WIN32)
    if (name.empty() || name == "wasapi") {
        error.clear();
        return std::unique_ptr<AudioBackend>(new WasapiAudioBackend());
    }
    if (name == "asio") {
        error = "backend ASIO non abilitato: richiede adapter separato, Steinberg ASIO SDK e driver ASIO compatibile";
        return {};
    }
    error = "backend audio non disponibile: " + requested + " (adapter implementato: wasapi)";
#else
    if (name.empty() || name == "alsa") {
        error.clear();
        return std::unique_ptr<AudioBackend>(new AlsaAudioBackend());
    }
    if (name == "wasapi") {
        error = "WASAPI e' disponibile solo nel build Windows nativo";
        return {};
    }
    if (name == "asio") {
        error = "ASIO e' disponibile solo tramite adapter Windows separato";
        return {};
    }
    error = "backend audio non disponibile: " + requested + " (adapter implementato: alsa)";
#endif
    return {};
}
} // namespace ca::audio
