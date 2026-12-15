#if !defined(_WIN32)
#error "audio_backend_wasapi.cpp must be built only on Windows"
#endif

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <functiondiscoverykeys_devpkey.h>
#include <propvarutil.h>
#include <ksmedia.h>

#include "audio_backend_wasapi.hpp"

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstdint>
#include <chrono>
#include <cmath>
#include <cstring>
#include <limits>
#include <memory>
#include <string>
#include <thread>
#include <vector>

namespace ca::audio {
namespace {

class ComApartment {
public:
    ComApartment() noexcept : hr_(CoInitializeEx(nullptr, COINIT_MULTITHREADED)),
                              initialized_(SUCCEEDED(hr_)) {}
    ~ComApartment() { if (initialized_) CoUninitialize(); }
    bool ok() const noexcept { return SUCCEEDED(hr_); }
    HRESULT result() const noexcept { return hr_; }
private:
    HRESULT hr_ = E_FAIL;
    bool initialized_ = false;
};

template <typename T> class ComPtr {
public:
    ComPtr() = default;
    explicit ComPtr(T* p) noexcept : p_(p) {}
    ~ComPtr() { reset(); }
    ComPtr(const ComPtr&) = delete;
    ComPtr& operator=(const ComPtr&) = delete;
    ComPtr(ComPtr&& other) noexcept : p_(other.p_) { other.p_ = nullptr; }
    ComPtr& operator=(ComPtr&& other) noexcept {
        if (this != &other) { reset(); p_ = other.p_; other.p_ = nullptr; }
        return *this;
    }
    T* get() const noexcept { return p_; }
    T** put() noexcept { reset(); return &p_; }
    T* operator->() const noexcept { return p_; }
    explicit operator bool() const noexcept { return p_ != nullptr; }
    void reset(T* p = nullptr) noexcept { if (p_) p_->Release(); p_ = p; }
private:
    T* p_ = nullptr;
};

std::string utf8(const wchar_t* value) {
    if (!value || !*value) return {};
    const int needed = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value, -1,
                                           nullptr, 0, nullptr, nullptr);
    if (needed <= 1) return {};
    std::string out(static_cast<size_t>(needed), '\0');
    if (WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value, -1,
                            out.data(), needed, nullptr, nullptr) <= 0) return {};
    out.pop_back();
    return out;
}

std::wstring widen(const std::string& value) {
    if (value.empty()) return {};
    const int needed = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS,
                                           value.data(), static_cast<int>(value.size()),
                                           nullptr, 0);
    if (needed <= 0) return {};
    std::wstring out(static_cast<size_t>(needed), L'\0');
    if (MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.data(),
                            static_cast<int>(value.size()), out.data(), needed) <= 0) return {};
    return out;
}

int map_hresult(HRESULT hr) noexcept {
    if (SUCCEEDED(hr)) return 0;
    if (hr == AUDCLNT_E_DEVICE_INVALIDATED || hr == AUDCLNT_E_ENDPOINT_CREATE_FAILED ||
        hr == AUDCLNT_E_RESOURCES_INVALIDATED)
        return -ENODEV;
    if (hr == AUDCLNT_E_DEVICE_IN_USE || hr == AUDCLNT_E_EXCLUSIVE_MODE_NOT_ALLOWED)
        return -EBUSY;
    if (hr == AUDCLNT_E_UNSUPPORTED_FORMAT || hr == AUDCLNT_E_INVALID_DEVICE_PERIOD ||
        hr == AUDCLNT_E_BUFFER_SIZE_ERROR || hr == E_INVALIDARG)
        return -EINVAL;
    if (hr == AUDCLNT_E_BUFFER_ERROR || hr == AUDCLNT_E_OUT_OF_ORDER)
        return -EPIPE;
    if (hr == AUDCLNT_E_SERVICE_NOT_RUNNING)
        return -ENODEV;
    if (hr == HRESULT_FROM_WIN32(ERROR_TIMEOUT))
        return -ETIMEDOUT;
    return -EIO;
}

std::string hr_text(HRESULT hr) {
    char buffer[32]{};
    std::snprintf(buffer, sizeof(buffer), "HRESULT 0x%08lx",
                  static_cast<unsigned long>(hr));
    return buffer;
}

bool is_default_id(const std::string& id) {
    return id.empty() || id == "default" || id == "default:console" || id == "@default";
}

REFERENCE_TIME frames_to_hns(uint64_t frames, unsigned rate) noexcept {
    if (rate == 0) return 0;
    const long double value = static_cast<long double>(frames) * 10000000.0L /
                              static_cast<long double>(rate);
    if (value < 1.0L || value > static_cast<long double>(std::numeric_limits<REFERENCE_TIME>::max()))
        return 0;
    return static_cast<REFERENCE_TIME>(std::llround(value));
}

WAVEFORMATEXTENSIBLE make_pcm_format(const OpenRequest& request) {
    WAVEFORMATEXTENSIBLE format{};
    const WORD bits = static_cast<WORD>(sample_format_container_bits(request.format));
    format.Format.wFormatTag = WAVE_FORMAT_EXTENSIBLE;
    format.Format.nChannels = static_cast<WORD>(request.channels);
    format.Format.nSamplesPerSec = request.rate;
    format.Format.wBitsPerSample = bits;
    format.Format.nBlockAlign = static_cast<WORD>((request.channels * bits) / 8U);
    format.Format.nAvgBytesPerSec = request.rate * format.Format.nBlockAlign;
    format.Format.cbSize = sizeof(WAVEFORMATEXTENSIBLE) - sizeof(WAVEFORMATEX);
    format.Samples.wValidBitsPerSample = static_cast<WORD>(request.valid_bits);
    format.dwChannelMask = request.channels == 2 ? (SPEAKER_FRONT_LEFT | SPEAKER_FRONT_RIGHT) : 0;
    format.SubFormat = KSDATAFORMAT_SUBTYPE_PCM;
    return format;
}

HRESULT get_endpoint(IMMDeviceEnumerator* enumerator, Direction direction,
                     const std::string& requested, IMMDevice** endpoint) {
    if (!enumerator || !endpoint) return E_POINTER;
    *endpoint = nullptr;
    const EDataFlow flow = direction == Direction::Capture ? eCapture : eRender;
    if (is_default_id(requested))
        return enumerator->GetDefaultAudioEndpoint(flow, eMultimedia, endpoint);
    const std::wstring id = widen(requested);
    if (id.empty()) return E_INVALIDARG;
    return enumerator->GetDevice(id.c_str(), endpoint);
}

class WasapiPcmStream final : public PcmStream {
public:
    WasapiPcmStream(ComPtr<IAudioClient> client, ComPtr<IAudioCaptureClient> capture,
                    ComPtr<IAudioRenderClient> render, HANDLE event_handle,
                    Direction direction, SampleFormat format, AccessMode access_mode,
                    unsigned channels, unsigned rate, UINT32 buffer_frames)
        : client_(std::move(client)), capture_(std::move(capture)), render_(std::move(render)),
          event_(event_handle), direction_(direction), format_(format), access_mode_(access_mode),
          channels_(channels), rate_(rate), buffer_frames_(buffer_frames) {
        if (direction_ == Direction::Capture) {
            const uint64_t sample_count = static_cast<uint64_t>(buffer_frames_) * channels_;
            if (sample_count <= (64ULL * 1024ULL * 1024ULL)) pending_.resize(static_cast<size_t>(sample_count));
        }
    }

    ~WasapiPcmStream() override {
        // Stop and release every COM interface before the apartment guard
        // calls CoUninitialize on this thread.
        ComApartment apartment;
        if (apartment.ok() && client_) (void)client_->Stop();
        capture_.reset();
        render_.reset();
        client_.reset();
        if (event_) { CloseHandle(event_); event_ = nullptr; }
    }

    int prepare() noexcept override {
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        if (!client_) return -ENODEV;
        if (started_.load(std::memory_order_acquire)) (void)client_->Stop();
        const HRESULT hr = client_->Reset();
        if (FAILED(hr)) return map_hresult(hr);
        started_.store(false, std::memory_order_release);
        pending_frames_ = pending_offset_ = 0;
        pending_discontinuity_ = false;
        return 0;
    }

    int start() noexcept override {
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        if (!client_) return -ENODEV;
        if (started_.load(std::memory_order_acquire)) return 0;
        const HRESULT hr = client_->Start();
        if (FAILED(hr)) return map_hresult(hr);
        started_.store(true, std::memory_order_release);
        return 0;
    }

    int wait(int timeout_ms) noexcept override {
        if (timeout_ms < 0) timeout_ms = INFINITE;
        if (access_mode_ == AccessMode::Shared && event_) {
            const DWORD wait_ms = timeout_ms == INFINITE ? INFINITE : static_cast<DWORD>(timeout_ms);
            const DWORD result = WaitForSingleObject(event_, wait_ms);
            if (result == WAIT_OBJECT_0) return 1;
            if (result == WAIT_TIMEOUT) return 0;
            return -EIO;
        }
        // Exclusive push-mode uses bounded 1 ms polling. It permits arbitrary
        // frame counts per GetBuffer call, unlike exclusive event mode where
        // the client must process the complete endpoint packet each wakeup.
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        const auto deadline = timeout_ms == INFINITE
            ? std::chrono::steady_clock::time_point::max()
            : std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms);
        for (;;) {
            if (direction_ == Direction::Capture) {
                UINT32 packet = 0;
                const HRESULT hr = capture_->GetNextPacketSize(&packet);
                if (FAILED(hr)) return map_hresult(hr);
                if (packet > 0) return 1;
            } else {
                UINT32 padding = 0;
                const HRESULT hr = client_->GetCurrentPadding(&padding);
                if (FAILED(hr)) return map_hresult(hr);
                if (padding < buffer_frames_) return 1;
            }
            if (std::chrono::steady_clock::now() >= deadline) return 0;
            Sleep(1);
        }
    }

    long read_s16(std::int16_t* dst, std::uint64_t frames) noexcept override {
        if (direction_ != Direction::Capture || format_ != SampleFormat::S16_LE || !dst || frames == 0)
            return -EINVAL;
        // Surface a capture discontinuity to the Engine instead of silently
        // concatenating samples across a gap. The Engine's existing XRUN path
        // discards the ring, resets stream DSP state and prebuffers again.
        if (pending_discontinuity_) {
            pending_discontinuity_ = false;
            return -EPIPE;
        }
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        uint64_t copied = 0;
        while (copied < frames) {
            if (pending_offset_ < pending_frames_) {
                const UINT32 available = pending_frames_ - pending_offset_;
                const UINT32 take = static_cast<UINT32>(std::min<uint64_t>(frames - copied, available));
                const size_t samples = static_cast<size_t>(take) * channels_;
                std::memcpy(dst + static_cast<size_t>(copied) * channels_,
                            pending_.data() + static_cast<size_t>(pending_offset_) * channels_,
                            samples * sizeof(std::int16_t));
                pending_offset_ += take;
                copied += take;
                continue;
            }

            UINT32 packet_frames = 0;
            HRESULT hr = capture_->GetNextPacketSize(&packet_frames);
            if (FAILED(hr)) return copied ? static_cast<long>(copied) : map_hresult(hr);
            if (packet_frames == 0) break;
            const uint64_t needed_samples = static_cast<uint64_t>(packet_frames) * channels_;
            if (needed_samples > pending_.size()) return copied ? static_cast<long>(copied) : -EOVERFLOW;
            BYTE* data = nullptr;
            DWORD flags = 0;
            UINT64 device_position = 0, qpc_position = 0;
            hr = capture_->GetBuffer(&data, &packet_frames, &flags, &device_position, &qpc_position);
            if (FAILED(hr)) return copied ? static_cast<long>(copied) : map_hresult(hr);
            const size_t sample_count = static_cast<size_t>(packet_frames) * channels_;
            if ((flags & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY) != 0) {
                // Release the packet but do not publish it: a known gap must
                // not be hidden inside an otherwise contiguous PCM read.
                hr = capture_->ReleaseBuffer(packet_frames);
                if (FAILED(hr)) return copied ? static_cast<long>(copied) : map_hresult(hr);
                pending_frames_ = pending_offset_ = 0;
                pending_discontinuity_ = true;
                return copied ? static_cast<long>(copied) : -EPIPE;
            }
            if ((flags & AUDCLNT_BUFFERFLAGS_SILENT) != 0) {
                std::fill(pending_.begin(), pending_.begin() + static_cast<std::ptrdiff_t>(sample_count), 0);
            } else if (data) {
                std::memcpy(pending_.data(), data, sample_count * sizeof(std::int16_t));
            } else {
                // A successful GetBuffer must always be paired with the same
                // packet frame count, even when the payload is unexpectedly null.
                const HRESULT release_hr = capture_->ReleaseBuffer(packet_frames);
                if (FAILED(release_hr)) return copied ? static_cast<long>(copied) : map_hresult(release_hr);
                return copied ? static_cast<long>(copied) : -EIO;
            }
            hr = capture_->ReleaseBuffer(packet_frames);
            if (FAILED(hr)) return copied ? static_cast<long>(copied) : map_hresult(hr);
            pending_frames_ = packet_frames;
            pending_offset_ = 0;
        }
        return static_cast<long>(copied);
    }

    long write_frames(const void* src, std::uint64_t frames) noexcept override {
        if (direction_ != Direction::Playback || !src || frames == 0) return -EINVAL;
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        if (!started_.load(std::memory_order_acquire)) {
            const int start_rc = start();
            if (start_rc < 0) return start_rc;
        }
        UINT32 padding = 0;
        HRESULT hr = client_->GetCurrentPadding(&padding);
        if (FAILED(hr)) return map_hresult(hr);
        if (padding >= buffer_frames_) return -EAGAIN;
        const UINT32 available = buffer_frames_ - padding;
        const UINT32 count = static_cast<UINT32>(std::min<uint64_t>(frames, available));
        if (count == 0) return -EAGAIN;
        BYTE* destination = nullptr;
        hr = render_->GetBuffer(count, &destination);
        if (FAILED(hr)) return map_hresult(hr);
        if (!destination) {
            (void)render_->ReleaseBuffer(count, AUDCLNT_BUFFERFLAGS_SILENT);
            return -EIO;
        }
        const size_t bytes_per_sample = sample_format_bytes(format_);
        const size_t byte_count = static_cast<size_t>(count) * channels_ * bytes_per_sample;
        std::memcpy(destination, src, byte_count);
        hr = render_->ReleaseBuffer(count, 0);
        if (FAILED(hr)) return map_hresult(hr);
        return static_cast<long>(count);
    }

    int recover(int error, int /*silent*/) noexcept override {
        if (error == -ENODEV) return error;
        ComApartment apartment;
        if (!apartment.ok() || !client_) return -EIO;
        if (started_.load(std::memory_order_acquire)) (void)client_->Stop();
        const HRESULT hr = client_->Reset();
        if (FAILED(hr)) return map_hresult(hr);
        started_.store(false, std::memory_order_release);
        pending_frames_ = pending_offset_ = 0;
        pending_discontinuity_ = false;
        return 0;
    }

    int state() const noexcept override {
        return !client_ ? -1 : (started_.load(std::memory_order_acquire) ? 1 : 0);
    }
    const char* state_name(int value) const noexcept override {
        switch (value) { case 1: return "RUNNING"; case 0: return "STOPPED"; default: return "INVALID"; }
    }

    int delay(long& frames) noexcept override {
        if (direction_ != Direction::Playback) { frames = -1; return -EINVAL; }
        ComApartment apartment;
        if (!apartment.ok()) { frames = -1; return -EIO; }
        UINT32 padding = 0;
        const HRESULT hr = client_->GetCurrentPadding(&padding);
        frames = SUCCEEDED(hr) ? static_cast<long>(padding) : -1L;
        return map_hresult(hr);
    }

    int drain() noexcept override {
        if (direction_ != Direction::Playback) return 0;
        ComApartment apartment;
        if (!apartment.ok()) return -EIO;
        const auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
        for (;;) {
            UINT32 padding = 0;
            const HRESULT hr = client_->GetCurrentPadding(&padding);
            if (FAILED(hr)) return map_hresult(hr);
            if (padding == 0) break;
            if (std::chrono::steady_clock::now() >= deadline) return -ETIMEDOUT;
            if (event_) (void)WaitForSingleObject(event_, 20);
            else Sleep(1);
        }
        const HRESULT stop_hr = client_->Stop();
        if (SUCCEEDED(stop_hr)) started_.store(false, std::memory_order_release);
        return map_hresult(stop_hr);
    }

private:
    // Keep the creating thread's MTA alive until the COM stream interfaces are
    // released. The stream is owned/destroyed by the Engine control thread.
    ComApartment lifetime_apartment_;
    ComPtr<IAudioClient> client_;
    ComPtr<IAudioCaptureClient> capture_;
    ComPtr<IAudioRenderClient> render_;
    HANDLE event_ = nullptr;
    Direction direction_;
    SampleFormat format_;
    AccessMode access_mode_;
    unsigned channels_ = 0;
    unsigned rate_ = 0;
    UINT32 buffer_frames_ = 0;
    std::atomic<bool> started_{false};
    std::vector<std::int16_t> pending_;
    UINT32 pending_frames_ = 0;
    UINT32 pending_offset_ = 0;
    bool pending_discontinuity_ = false;
};

bool make_enumerator(ComPtr<IMMDeviceEnumerator>& enumerator, std::string& error) {
    const HRESULT hr = CoCreateInstance(__uuidof(MMDeviceEnumerator), nullptr, CLSCTX_ALL,
                                        __uuidof(IMMDeviceEnumerator),
                                        reinterpret_cast<void**>(enumerator.put()));
    if (FAILED(hr)) { error = "MMDeviceEnumerator: " + hr_text(hr); return false; }
    return true;
}

} // namespace

bool enumerate_wasapi_endpoints(Direction direction,
                                std::vector<WasapiEndpointInfo>& endpoints,
                                std::string& error) {
    endpoints.clear(); error.clear();
    ComApartment apartment;
    if (!apartment.ok()) { error = "inizializzazione COM MTA: " + hr_text(apartment.result()); return false; }
    ComPtr<IMMDeviceEnumerator> enumerator;
    if (!make_enumerator(enumerator, error)) return false;
    const EDataFlow flow = direction == Direction::Capture ? eCapture : eRender;
    ComPtr<IMMDeviceCollection> collection;
    HRESULT hr = enumerator->EnumAudioEndpoints(flow, DEVICE_STATE_ACTIVE, collection.put());
    if (FAILED(hr)) { error = "EnumAudioEndpoints: " + hr_text(hr); return false; }
    ComPtr<IMMDevice> default_device;
    std::wstring default_id;
    if (SUCCEEDED(enumerator->GetDefaultAudioEndpoint(flow, eMultimedia, default_device.put()))) {
        LPWSTR id = nullptr;
        if (SUCCEEDED(default_device->GetId(&id)) && id) { default_id = id; CoTaskMemFree(id); }
    }
    UINT count = 0;
    hr = collection->GetCount(&count);
    if (FAILED(hr)) { error = "IMMDeviceCollection::GetCount: " + hr_text(hr); return false; }
    endpoints.reserve(count);
    for (UINT index = 0; index < count; ++index) {
        ComPtr<IMMDevice> device;
        hr = collection->Item(index, device.put());
        if (FAILED(hr)) continue;
        LPWSTR wide_id = nullptr;
        if (FAILED(device->GetId(&wide_id)) || !wide_id) continue;
        const std::wstring id_copy(wide_id);
        const std::string id = utf8(wide_id);
        CoTaskMemFree(wide_id);
        std::string name;
        ComPtr<IPropertyStore> properties;
        if (SUCCEEDED(device->OpenPropertyStore(STGM_READ, properties.put()))) {
            PROPVARIANT value; PropVariantInit(&value);
            if (SUCCEEDED(properties->GetValue(PKEY_Device_FriendlyName, &value)) && value.vt == VT_LPWSTR)
                name = utf8(value.pwszVal);
            PropVariantClear(&value);
        }
        if (!id.empty()) endpoints.push_back({id, name, direction, id_copy == default_id});
    }
    return true;
}

const char* WasapiAudioBackend::name() const noexcept { return "wasapi"; }

std::unique_ptr<PcmStream> WasapiAudioBackend::open(const OpenRequest& request,
                                                    Negotiated& negotiated,
                                                    int& error_code,
                                                    std::string& error) {
    error_code = 0; error.clear(); negotiated = {};
    if (request.rate < 8000 || request.rate > 768000 || request.channels != 2 ||
        request.period_frames == 0 || request.buffer_frames == 0 ||
        request.period_frames > request.buffer_frames) {
        error_code = -EINVAL; error = "parametri WASAPI fuori limite o stereo non specificato"; return {};
    }
    if (request.direction == Direction::Capture && request.format != SampleFormat::S16_LE) {
        error_code = -EINVAL; error = "WASAPI capture supporta in questa versione solo S16_LE"; return {};
    }
    if (!valid_pcm_precision(request.valid_bits, request.format)) {
        error_code = -EINVAL; error = "precisione PCM valida incompatibile con il contenitore richiesto"; return {};
    }
    if (request.buffer_frames > 1'048'576 || request.period_frames > 1'048'576) {
        error_code = -EINVAL; error = "buffer WASAPI oltre il limite ChronAura"; return {};
    }
    ComApartment apartment;
    if (!apartment.ok()) { error_code = -EIO; error = "inizializzazione COM MTA: " + hr_text(apartment.result()); return {}; }
    ComPtr<IMMDeviceEnumerator> enumerator;
    if (!make_enumerator(enumerator, error)) { error_code = -EIO; return {}; }
    ComPtr<IMMDevice> endpoint;
    HRESULT hr = get_endpoint(enumerator.get(), request.direction, request.device, endpoint.put());
    if (FAILED(hr)) { error_code = map_hresult(hr); error = "endpoint WASAPI non disponibile: " + hr_text(hr); return {}; }
    DWORD endpoint_state = 0;
    hr = endpoint->GetState(&endpoint_state);
    if (FAILED(hr) || (endpoint_state & DEVICE_STATE_ACTIVE) == 0) {
        error_code = -ENODEV; error = "endpoint WASAPI non attivo"; return {};
    }
    ComPtr<IAudioClient> client;
    hr = endpoint->Activate(__uuidof(IAudioClient), CLSCTX_ALL, nullptr,
                            reinterpret_cast<void**>(client.put()));
    if (FAILED(hr)) { error_code = map_hresult(hr); error = "attivazione IAudioClient: " + hr_text(hr); return {}; }

    WAVEFORMATEXTENSIBLE format = make_pcm_format(request);
    WAVEFORMATEX* closest = nullptr;
    const AUDCLNT_SHAREMODE share_mode = request.access_mode == AccessMode::Exclusive
        ? AUDCLNT_SHAREMODE_EXCLUSIVE : AUDCLNT_SHAREMODE_SHARED;
    hr = client->IsFormatSupported(share_mode, &format.Format,
                                   share_mode == AUDCLNT_SHAREMODE_SHARED ? &closest : nullptr);
    if (closest) CoTaskMemFree(closest);
    if (hr != S_OK) {
        error_code = map_hresult(hr == S_FALSE ? AUDCLNT_E_UNSUPPORTED_FORMAT : hr);
        error = "formato WASAPI non supportato esattamente (" + std::to_string(request.rate) +
                " Hz, " + std::to_string(request.channels) + " canali): " + hr_text(hr);
        return {};
    }

    DWORD flags = AUDCLNT_STREAMFLAGS_NOPERSIST;
    HANDLE event_handle = nullptr;
    REFERENCE_TIME duration = 0, periodicity = 0;
    if (request.access_mode == AccessMode::Shared) {
        flags |= AUDCLNT_STREAMFLAGS_EVENTCALLBACK;
    } else {
        // Exclusive push mode keeps GetBuffer frame counts flexible for the
        // existing block-oriented DSP engine. The bounded wait() polls at 1 ms.
        duration = frames_to_hns(request.buffer_frames, request.rate);
        if (duration <= 0 || duration > 20'000'000) {
            error_code = -EINVAL; error = "durata buffer Exclusive non valida (limite 2 s)"; return {};
        }
    }
    hr = client->Initialize(share_mode, flags, duration, periodicity,
                            &format.Format, nullptr);
    if (FAILED(hr)) {
        error_code = map_hresult(hr);
        error = "IAudioClient::Initialize " + std::string(request.access_mode == AccessMode::Shared ? "Shared" : "Exclusive") +
                ": " + hr_text(hr);
        return {};
    }
    if (request.access_mode == AccessMode::Shared) {
        event_handle = CreateEventW(nullptr, FALSE, FALSE, nullptr);
        if (!event_handle) { error_code = -EIO; error = "CreateEventW fallita"; return {}; }
        hr = client->SetEventHandle(event_handle);
        if (FAILED(hr)) { CloseHandle(event_handle); error_code = map_hresult(hr); error = "SetEventHandle: " + hr_text(hr); return {}; }
    }
    UINT32 actual_buffer_frames = 0;
    hr = client->GetBufferSize(&actual_buffer_frames);
    if (FAILED(hr) || actual_buffer_frames == 0) {
        if (event_handle) CloseHandle(event_handle);
        error_code = FAILED(hr) ? map_hresult(hr) : -EIO;
        error = "GetBufferSize WASAPI: " + hr_text(hr); return {};
    }
    REFERENCE_TIME default_period_hns = 0, minimum_period_hns = 0;
    hr = client->GetDevicePeriod(&default_period_hns, &minimum_period_hns);
    if (FAILED(hr) || default_period_hns <= 0) {
        if (event_handle) CloseHandle(event_handle);
        error_code = FAILED(hr) ? map_hresult(hr) : -EIO;
        error = "GetDevicePeriod WASAPI: " + hr_text(hr); return {};
    }
    const long double default_period_frames_ld =
        static_cast<long double>(default_period_hns) * request.rate / 10000000.0L;
    if (default_period_frames_ld < 1.0L || default_period_frames_ld > actual_buffer_frames) {
        if (event_handle) CloseHandle(event_handle);
        error_code = -EINVAL;
        error = "periodo WASAPI non coerente con il buffer negoziato";
        return {};
    }
    const UINT32 actual_period_frames = static_cast<UINT32>(std::llround(default_period_frames_ld));
    ComPtr<IAudioCaptureClient> capture;
    ComPtr<IAudioRenderClient> render;
    if (request.direction == Direction::Capture) {
        hr = client->GetService(__uuidof(IAudioCaptureClient), reinterpret_cast<void**>(capture.put()));
    } else {
        hr = client->GetService(__uuidof(IAudioRenderClient), reinterpret_cast<void**>(render.put()));
    }
    if (FAILED(hr)) {
        if (event_handle) CloseHandle(event_handle);
        error_code = map_hresult(hr); error = "GetService WASAPI: " + hr_text(hr); return {};
    }

    negotiated.rate = request.rate;
    negotiated.channels = request.channels;
    negotiated.buffer_frames = actual_buffer_frames;
    negotiated.period_frames = actual_period_frames;
    negotiated.format = sample_format_name(request.format);
    negotiated.shared_mixer_bypassed = request.access_mode == AccessMode::Exclusive;
    negotiated.clock_domain = request.access_mode == AccessMode::Exclusive
        ? "wasapi-exclusive-endpoint-unqualified" : "windows-audio-engine-shared-unqualified";

    error.clear();
    return std::unique_ptr<PcmStream>(new WasapiPcmStream(
        std::move(client), std::move(capture), std::move(render), event_handle,
        request.direction, request.format, request.access_mode,
        request.channels, request.rate, actual_buffer_frames));
}

} // namespace ca::audio
