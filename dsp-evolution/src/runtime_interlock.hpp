#pragma once

// Cross-process exclusion between the real-time Engine and offline Virtual DAC Lab.
// Linux uses flock; Windows uses the same byte-range lock convention as Python's
// msvcrt.locking in studio/virtual_dac_lab/interlock.py.

#include <cerrno>
#include <cstring>
#include <string>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <filesystem>
#include <exception>
namespace ca {
class RuntimeInterlock {
public:
    RuntimeInterlock() = default;
    RuntimeInterlock(const RuntimeInterlock&) = delete;
    RuntimeInterlock& operator=(const RuntimeInterlock&) = delete;
    ~RuntimeInterlock() { release(); }

    bool acquire(const std::string& path, std::string& error) {
        if (handle_ != INVALID_HANDLE_VALUE) return true;
        try {
            const std::filesystem::path file = std::filesystem::u8path(path);
            if (!file.parent_path().empty()) std::filesystem::create_directories(file.parent_path());
            handle_ = CreateFileW(file.wstring().c_str(), GENERIC_READ | GENERIC_WRITE,
                                  FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS,
                                  FILE_ATTRIBUTE_NORMAL, nullptr);
        } catch (const std::exception& e) {
            error = std::string("percorso lock non valido: ") + e.what();
            return false;
        }
        if (handle_ == INVALID_HANDLE_VALUE) {
            error = "CreateFileW lock fallita (Win32 " + std::to_string(GetLastError()) + ")";
            return false;
        }
        lock_ = {};
        if (!LockFileEx(handle_, LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY,
                        0, 1, 0, &lock_)) {
            const DWORD code = GetLastError();
            CloseHandle(handle_); handle_ = INVALID_HANDLE_VALUE;
            error = "lock Engine/Lab occupato o non disponibile (Win32 " + std::to_string(code) + ")";
            return false;
        }
        held_ = true;
        return true;
    }

    void release() noexcept {
        if (handle_ == INVALID_HANDLE_VALUE) return;
        if (held_) (void)UnlockFileEx(handle_, 0, 1, 0, &lock_);
        CloseHandle(handle_);
        handle_ = INVALID_HANDLE_VALUE;
        held_ = false;
    }
    bool held() const noexcept { return held_; }
private:
    HANDLE handle_ = INVALID_HANDLE_VALUE;
    OVERLAPPED lock_{};
    bool held_ = false;
};
} // namespace ca
#else
#include <sys/file.h>
#include <fcntl.h>
#include <unistd.h>
namespace ca {
class RuntimeInterlock {
public:
    RuntimeInterlock() = default;
    RuntimeInterlock(const RuntimeInterlock&) = delete;
    RuntimeInterlock& operator=(const RuntimeInterlock&) = delete;
    ~RuntimeInterlock() { release(); }

    bool acquire(const std::string& path, std::string& error) {
        if (fd_ >= 0) return true;
        fd_ = ::open(path.c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0660);
        if (fd_ < 0) {
            error = "open(" + path + "): " + std::strerror(errno);
            return false;
        }
        if (::flock(fd_, LOCK_EX | LOCK_NB) != 0) {
            const int e = errno;
            ::close(fd_);
            fd_ = -1;
            error = "lock occupato (Engine/Lab): " + path + ": " + std::strerror(e);
            return false;
        }
        return true;
    }

    void release() noexcept {
        if (fd_ >= 0) {
            (void)::flock(fd_, LOCK_UN);
            (void)::close(fd_);
            fd_ = -1;
        }
    }
    bool held() const noexcept { return fd_ >= 0; }
private:
    int fd_ = -1;
};
} // namespace ca
#endif
