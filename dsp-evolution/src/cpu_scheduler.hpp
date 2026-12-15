#pragma once

#include <algorithm>
#include <array>
#include <cerrno>
#include <climits>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <string>
#include <utility>
#include <vector>

#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <avrt.h>
#else
#include <pthread.h>
#include <sched.h>
#include <sys/resource.h>
#if defined(__linux__)
#include <sys/syscall.h>
#endif
#include <unistd.h>
#endif

namespace ca::scheduler {

constexpr int kAutoCpu = -2;

struct Processor {
    int id = -1;
    int group = -1;
    int package = -1;
    int core = -1;
};

struct SystemTopology {
    int online_logical_cpus = 0;
    int allowed_physical_cores = -1;
    int processor_group = 0;
    int processor_group_count = 1;
    std::string allowed_state = "unknown";
    std::string topology_state = "unknown";
    std::string kernel_isolation_state = "not_applicable";
    std::vector<int> allowed_cpus;
    std::vector<int> kernel_isolated_cpus;
    std::vector<Processor> processors;
};

struct RolePlan {
    int requested_cpu = kAutoCpu;
    int selected_cpu = -1;
    bool automatic = true;
};

struct PlacementPlan {
    std::string profile = "unavailable";
    int available_physical_cores = -1;
    int unused_physical_cores = 0;
    RolePlan capture;
    RolePlan dsp;
    RolePlan control;
};

enum class ThreadRole : std::size_t {
    Capture = 0,
    Dsp = 1,
    Control = 2,
};

inline const char* role_name(ThreadRole role) noexcept {
    switch (role) {
    case ThreadRole::Capture: return "capture";
    case ThreadRole::Dsp: return "dsp";
    case ThreadRole::Control: return "control";
    }
    return "unknown";
}

struct ThreadStatus {
    std::uint64_t thread_id = 0;
    int planned_cpu = -1;
    int processor_group = -1;
    int requested_priority = 0;
    int effective_priority = -1;
    std::string requested_scheduler = "current";
    std::string affinity_state = "not_started";
    std::string scheduler_state = "not_started";
    std::string effective_scheduler = "unknown";
    std::string error;
    std::vector<int> effective_cpus;
};

inline std::uint64_t current_thread_id() noexcept {
#if defined(_WIN32)
    return static_cast<std::uint64_t>(GetCurrentThreadId());
#elif defined(__linux__)
    return static_cast<std::uint64_t>(::syscall(SYS_gettid));
#else
    return 0;
#endif
}

inline bool is_thread_placement_ok(
    const ThreadStatus& status,
    bool require_affinity = true,
    bool require_rt_scheduler = true) noexcept {
    if (require_affinity && status.planned_cpu >= 0 && status.affinity_state != "verified") {
        return false;
    }
    if (require_rt_scheduler && status.requested_priority > 0 &&
        status.scheduler_state != "verified" &&
        status.scheduler_state != "applied_not_readback") {
        return false;
    }
    return true;
}

inline bool realtime_priority_request_allowed(
    int requested_priority,
    int minimum_priority,
    int maximum_priority,
    bool permission_verified) noexcept {
    return requested_priority == 0 ||
        (minimum_priority > 0 && maximum_priority >= minimum_priority &&
         requested_priority >= minimum_priority && requested_priority <= maximum_priority &&
         permission_verified);
}

struct RuntimeSnapshot {
    SystemTopology topology;
    PlacementPlan plan;
    std::array<ThreadStatus, 3> threads;
};

inline bool read_integer_file(const std::string& path, int& value) {
    std::ifstream input(path);
    if (!input) return false;
    long parsed = 0;
    input >> parsed;
    if (!input || parsed < INT_MIN || parsed > INT_MAX) return false;
    value = static_cast<int>(parsed);
    return true;
}

inline bool parse_cpu_list(const std::string& text, std::vector<int>& cpus) {
    cpus.clear();
    if (text.empty()) return true;
    std::set<int> unique;
    std::size_t pos = 0;
    while (pos < text.size()) {
        const std::size_t comma = text.find(',', pos);
        const std::size_t end = comma == std::string::npos ? text.size() : comma;
        const std::string token = text.substr(pos, end - pos);
        if (token.empty()) return false;
        const std::size_t dash = token.find('-');
        char* parsed_end = nullptr;
        errno = 0;
        const long first = std::strtol(token.c_str(), &parsed_end, 10);
        if (errno || parsed_end == token.c_str() ||
            parsed_end != token.c_str() + (dash == std::string::npos ? token.size() : dash) ||
            first < 0 || first > 65535) return false;
        long last = first;
        if (dash != std::string::npos) {
            const char* last_text = token.c_str() + dash + 1;
            errno = 0;
            last = std::strtol(last_text, &parsed_end, 10);
            if (errno || parsed_end == last_text || *parsed_end != '\0' ||
                last < first || last > 65535 || last - first > 4096) return false;
        }
        for (long cpu = first; cpu <= last; ++cpu) unique.insert(static_cast<int>(cpu));
        if (comma == std::string::npos) break;
        pos = comma + 1;
        if (pos == text.size()) return false;
    }
    cpus.assign(unique.begin(), unique.end());
    return true;
}

inline SystemTopology detect_system_topology() {
    SystemTopology topology;
#if defined(_WIN32)
    topology.online_logical_cpus = static_cast<int>(GetActiveProcessorCount(ALL_PROCESSOR_GROUPS));
    topology.processor_group_count = static_cast<int>(GetActiveProcessorGroupCount());
    GROUP_AFFINITY current{};
    if (!GetThreadGroupAffinity(GetCurrentThread(), &current)) {
        topology.allowed_state = "unavailable";
        topology.topology_state = "unknown";
        topology.kernel_isolation_state = "not_supported_or_unverified";
        return topology;
    }
    topology.processor_group = static_cast<int>(current.Group);
    for (unsigned int cpu = 0; cpu < sizeof(KAFFINITY) * CHAR_BIT; ++cpu) {
        const KAFFINITY bit = static_cast<KAFFINITY>(1) << cpu;
        if ((current.Mask & bit) != 0) topology.allowed_cpus.push_back(static_cast<int>(cpu));
    }
    topology.allowed_state = topology.allowed_cpus.empty() ? "unavailable" : "verified_current_thread_group";

    DWORD bytes = 0;
    (void)GetLogicalProcessorInformationEx(RelationProcessorCore, nullptr, &bytes);
    if (GetLastError() == ERROR_INSUFFICIENT_BUFFER && bytes > 0) {
        std::vector<unsigned char> storage(bytes);
        if (GetLogicalProcessorInformationEx(
                RelationProcessorCore,
                reinterpret_cast<PSYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX>(storage.data()),
                &bytes)) {
            std::set<int> allowed(topology.allowed_cpus.begin(), topology.allowed_cpus.end());
            std::set<int> physical;
            DWORD offset = 0;
            int core_index = 0;
            while (offset + sizeof(SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX) <= bytes) {
                const auto* info = reinterpret_cast<const SYSTEM_LOGICAL_PROCESSOR_INFORMATION_EX*>(
                    storage.data() + offset);
                if (info->Size == 0 || offset + info->Size > bytes) break;
                if (info->Relationship == RelationProcessorCore) {
                    for (WORD group_index = 0; group_index < info->Processor.GroupCount; ++group_index) {
                        const GROUP_AFFINITY& group = info->Processor.GroupMask[group_index];
                        if (static_cast<int>(group.Group) != topology.processor_group) continue;
                        bool intersects = false;
                        for (unsigned int cpu = 0; cpu < sizeof(KAFFINITY) * CHAR_BIT; ++cpu) {
                            const KAFFINITY bit = static_cast<KAFFINITY>(1) << cpu;
                            if ((group.Mask & bit) == 0) continue;
                            const int id = static_cast<int>(cpu);
                            if (allowed.find(id) == allowed.end()) continue;
                            topology.processors.push_back({id, topology.processor_group, 0, core_index});
                            intersects = true;
                        }
                        if (intersects) physical.insert(core_index);
                    }
                    ++core_index;
                }
                offset += info->Size;
            }
            if (!physical.empty()) {
                topology.allowed_physical_cores = static_cast<int>(physical.size());
                topology.topology_state = "verified_current_thread_group";
            }
        }
    }
    if (topology.kernel_isolation_state == "not_applicable")
        topology.kernel_isolation_state = "not_supported_or_unverified";
#else
    const long online = sysconf(_SC_NPROCESSORS_ONLN);
    if (online > 0 && online <= INT_MAX) topology.online_logical_cpus = static_cast<int>(online);

    cpu_set_t process_mask;
    CPU_ZERO(&process_mask);
    if (sched_getaffinity(0, sizeof(process_mask), &process_mask) == 0) {
        for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
            if (CPU_ISSET(cpu, &process_mask)) topology.allowed_cpus.push_back(cpu);
        }
        topology.allowed_state = topology.allowed_cpus.empty() ? "empty" : "verified";
    } else {
        topology.allowed_state = "unavailable";
    }

    std::set<std::pair<int, int>> physical;
    bool complete_topology = !topology.allowed_cpus.empty();
    for (int cpu : topology.allowed_cpus) {
        int package = -1;
        int core = -1;
        const std::string base = "/sys/devices/system/cpu/cpu" + std::to_string(cpu) + "/topology/";
        if (!read_integer_file(base + "physical_package_id", package) ||
            !read_integer_file(base + "core_id", core)) {
            complete_topology = false;
            continue;
        }
        topology.processors.push_back({cpu, -1, package, core});
        physical.insert({package, core});
    }
    if (complete_topology && !physical.empty()) {
        topology.allowed_physical_cores = static_cast<int>(physical.size());
        topology.topology_state = "verified";
    }

    std::ifstream isolated_file("/sys/devices/system/cpu/isolated");
    if (isolated_file) {
        std::string isolated;
        std::getline(isolated_file, isolated);
        topology.kernel_isolation_state =
            parse_cpu_list(isolated, topology.kernel_isolated_cpus) ? "readable" : "invalid";
    } else {
        topology.kernel_isolation_state = "unavailable";
    }
#endif
    return topology;
}

inline std::vector<int> physical_core_representatives(const SystemTopology& topology) {
    std::map<std::pair<int, int>, int> representatives;
    for (int cpu : topology.allowed_cpus) {
        const auto found = std::find_if(topology.processors.begin(), topology.processors.end(),
            [cpu](const Processor& processor) { return processor.id == cpu; });
        if (found == topology.processors.end() || found->package < 0 || found->core < 0) return {};
        const auto key = std::make_pair(found->package, found->core);
        const auto it = representatives.find(key);
        if (it == representatives.end() || cpu < it->second) representatives[key] = cpu;
    }
    std::vector<int> result;
    for (const auto& entry : representatives) result.push_back(entry.second);
    std::sort(result.begin(), result.end());
    return result;
}

inline PlacementPlan make_placement_plan(
    const SystemTopology& topology,
    int capture_request = kAutoCpu,
    int dsp_request = kAutoCpu,
    int control_request = kAutoCpu) {
    PlacementPlan plan;
    const std::vector<int> representatives =
        topology.topology_state == "verified" ||
        topology.topology_state == "verified_current_thread_group"
            ? physical_core_representatives(topology)
            : std::vector<int>{};
    plan.available_physical_cores = representatives.empty()
        ? topology.allowed_physical_cores
        : static_cast<int>(representatives.size());

    int service_cpu = -1;
    int capture_cpu = -1;
    int dsp_cpu = -1;
    if (topology.allowed_cpus.empty()) {
        plan.profile = "affinity_unavailable";
    } else if (representatives.empty()) {
        service_cpu = topology.allowed_cpus.front();
        capture_cpu = service_cpu;
        dsp_cpu = service_cpu;
        plan.profile = "unknown_topology_conservative";
    } else if (representatives.size() == 1) {
        service_cpu = representatives[0];
        capture_cpu = service_cpu;
        dsp_cpu = service_cpu;
        plan.profile = "single_physical_core_shared";
    } else if (representatives.size() == 2) {
        service_cpu = representatives[0];
        capture_cpu = representatives[1];
        dsp_cpu = representatives[1];
        plan.profile = "dual_physical_core_audio_pipeline";
    } else {
        service_cpu = representatives[0];
        capture_cpu = representatives[1];
        dsp_cpu = representatives[2];
        plan.profile = "multi_core_capture_dsp_separated";
        plan.unused_physical_cores = static_cast<int>(representatives.size()) - 3;
    }

    const auto make_role = [](int request, int automatic_cpu) {
        RolePlan role;
        role.requested_cpu = request;
        role.automatic = request == kAutoCpu;
        role.selected_cpu = role.automatic ? automatic_cpu : request;
        return role;
    };
    plan.capture = make_role(capture_request, capture_cpu);
    plan.dsp = make_role(dsp_request, dsp_cpu);
    plan.control = make_role(control_request, service_cpu);
    if (capture_request != kAutoCpu || dsp_request != kAutoCpu || control_request != kAutoCpu)
        plan.profile = "manual_overrides";
    return plan;
}

inline const char* scheduler_policy_name(int policy) noexcept {
#if !defined(_WIN32)
    if (policy == SCHED_FIFO) return "SCHED_FIFO";
    if (policy == SCHED_RR) return "SCHED_RR";
    if (policy == SCHED_OTHER) return "SCHED_OTHER";
#ifdef SCHED_BATCH
    if (policy == SCHED_BATCH) return "SCHED_BATCH";
#endif
#ifdef SCHED_IDLE
    if (policy == SCHED_IDLE) return "SCHED_IDLE";
#endif
#endif
    return "unknown";
}

#if defined(_WIN32)
struct MmcssRegistration {
    HANDLE handle = nullptr;
    ~MmcssRegistration() {
        if (handle) (void)AvRevertMmThreadCharacteristics(handle);
    }
};
inline thread_local MmcssRegistration g_mmcss_registration;
#endif

class RuntimeScheduler {
public:
    RuntimeScheduler(SystemTopology topology, PlacementPlan plan)
        : topology_(std::move(topology)), plan_(std::move(plan)) {}

    ThreadStatus apply_current_thread(ThreadRole role, int requested_priority) {
        const RolePlan& role_plan = role_plan_for(role);
        ThreadStatus status;
        status.thread_id = current_thread_id();
        status.planned_cpu = role_plan.selected_cpu;
        status.requested_priority = requested_priority;
#if defined(_WIN32)
        apply_windows(role_plan, requested_priority, status);
#else
        apply_posix(role_plan, requested_priority, status);
#endif
        {
            std::lock_guard<std::mutex> lock(mutex_);
            threads_[static_cast<std::size_t>(role)] = status;
        }
        return status;
    }

    RuntimeSnapshot snapshot() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return {topology_, plan_, threads_};
    }

private:
    const RolePlan& role_plan_for(ThreadRole role) const noexcept {
        switch (role) {
        case ThreadRole::Capture: return plan_.capture;
        case ThreadRole::Dsp: return plan_.dsp;
        case ThreadRole::Control: return plan_.control;
        }
        return plan_.dsp;
    }

#if defined(_WIN32)
    void apply_windows(const RolePlan& role_plan, int requested_priority, ThreadStatus& status) const {
        status.requested_scheduler = requested_priority > 0 ? "MMCSS Pro Audio" : "Windows default";
        GROUP_AFFINITY current{};
        const bool current_known = GetThreadGroupAffinity(GetCurrentThread(), &current) != 0;
        if (current_known) {
            status.processor_group = static_cast<int>(current.Group);
            for (unsigned int cpu = 0; cpu < sizeof(KAFFINITY) * CHAR_BIT; ++cpu) {
                const KAFFINITY bit = static_cast<KAFFINITY>(1) << cpu;
                if ((current.Mask & bit) != 0) status.effective_cpus.push_back(static_cast<int>(cpu));
            }
        }

        if (role_plan.selected_cpu < 0) {
            status.affinity_state = role_plan.requested_cpu == -1 ? "not_requested" : "unavailable";
        } else if (role_plan.selected_cpu >= static_cast<int>(sizeof(DWORD_PTR) * CHAR_BIT)) {
            status.affinity_state = "failed";
            status.error = "CPU fuori dal gruppo di processori supportato da SetThreadAffinityMask";
        } else {
            const DWORD_PTR mask = static_cast<DWORD_PTR>(1) << role_plan.selected_cpu;
            if (SetThreadAffinityMask(GetCurrentThread(), mask) == 0) {
                status.affinity_state = "failed";
                status.error = "SetThreadAffinityMask Win32 " + std::to_string(GetLastError());
            } else {
                GROUP_AFFINITY effective{};
                status.effective_cpus.clear();
                if (!GetThreadGroupAffinity(GetCurrentThread(), &effective)) {
                    status.affinity_state = "unverified";
                    status.error = "GetThreadGroupAffinity Win32 " + std::to_string(GetLastError());
                } else {
                    status.processor_group = static_cast<int>(effective.Group);
                    for (unsigned int cpu = 0; cpu < sizeof(KAFFINITY) * CHAR_BIT; ++cpu) {
                        const KAFFINITY bit = static_cast<KAFFINITY>(1) << cpu;
                        if ((effective.Mask & bit) != 0) status.effective_cpus.push_back(static_cast<int>(cpu));
                    }
                    status.affinity_state =
                        effective.Group == static_cast<WORD>(topology_.processor_group) &&
                        effective.Mask == static_cast<KAFFINITY>(mask)
                            ? "verified"
                            : "mismatch";
                }
            }
        }

        if (requested_priority > 0) {
            if (!g_mmcss_registration.handle) {
                DWORD task_index = 0;
                g_mmcss_registration.handle =
                    AvSetMmThreadCharacteristicsW(L"Pro Audio", &task_index);
            }
            if (!g_mmcss_registration.handle) {
                status.scheduler_state = "failed";
                status.error += (status.error.empty() ? "" : "; ");
                status.error += "AvSetMmThreadCharacteristicsW Win32 " + std::to_string(GetLastError());
            } else {
                const AVRT_PRIORITY requested = requested_priority >= 70
                    ? AVRT_PRIORITY_HIGH
                    : AVRT_PRIORITY_NORMAL;
                if (!AvSetMmThreadPriority(g_mmcss_registration.handle, requested)) {
                    status.scheduler_state = "failed";
                    status.error += (status.error.empty() ? "" : "; ");
                    status.error += "AvSetMmThreadPriority Win32 " + std::to_string(GetLastError());
                } else {
                    status.scheduler_state = "applied_not_readback";
                    status.effective_scheduler = "MMCSS Pro Audio";
                }
            }
        } else {
            status.scheduler_state = "observed";
            status.effective_scheduler = "Windows default";
            status.effective_priority = GetThreadPriority(GetCurrentThread());
            if (status.effective_priority == THREAD_PRIORITY_ERROR_RETURN) {
                status.scheduler_state = "unverified";
                status.error += (status.error.empty() ? "" : "; ");
                status.error += "GetThreadPriority Win32 " + std::to_string(GetLastError());
            }
        }
    }
#else
    bool has_realtime_priority_permission(int requested_priority) const {
        if (requested_priority <= 0) return true;

#if defined(__linux__) && defined(RLIMIT_RTPRIO)
        struct rlimit limit {};
        if (::getrlimit(RLIMIT_RTPRIO, &limit) == 0 &&
            (limit.rlim_cur == RLIM_INFINITY ||
             limit.rlim_cur >= static_cast<rlim_t>(requested_priority))) {
            return true;
        }

        std::ifstream status_file("/proc/self/status");
        std::string line;
        while (std::getline(status_file, line)) {
            if (line.compare(0, 7, "CapEff:") != 0) continue;
            const std::string value = line.substr(7);
            char* end = nullptr;
            errno = 0;
            const unsigned long long effective_caps = std::strtoull(value.c_str(), &end, 16);
            return errno == 0 && end != value.c_str() &&
                (effective_caps & (1ULL << 23U)) != 0;
        }
#endif
        return false;
    }

    void apply_posix(const RolePlan& role_plan, int requested_priority, ThreadStatus& status) const {
        status.requested_scheduler = requested_priority > 0 ? "SCHED_FIFO" : "current";
        if (role_plan.selected_cpu < 0) {
            status.affinity_state = role_plan.requested_cpu == -1 ? "not_requested" : "unavailable";
        } else if (role_plan.selected_cpu >= CPU_SETSIZE) {
            status.affinity_state = "failed";
            status.error = "CPU fuori dal limite CPU_SETSIZE";
        } else {
            cpu_set_t requested;
            CPU_ZERO(&requested);
            CPU_SET(role_plan.selected_cpu, &requested);
            const int result = pthread_setaffinity_np(pthread_self(), sizeof(requested), &requested);
            if (result != 0) {
                status.affinity_state = "failed";
                status.error = "pthread_setaffinity_np: " + std::string(std::strerror(result));
            } else {
                status.affinity_state = "unverified";
            }
        }

        cpu_set_t effective_cpu_set;
        CPU_ZERO(&effective_cpu_set);
        const int affinity_result = pthread_getaffinity_np(pthread_self(), sizeof(effective_cpu_set), &effective_cpu_set);
        if (affinity_result == 0) {
            status.effective_cpus.clear();
            for (int cpu = 0; cpu < CPU_SETSIZE; ++cpu) {
                if (CPU_ISSET(cpu, &effective_cpu_set)) status.effective_cpus.push_back(cpu);
            }
            if (role_plan.selected_cpu >= 0 && status.affinity_state != "failed") {
                status.affinity_state = status.effective_cpus.size() == 1 &&
                    status.effective_cpus.front() == role_plan.selected_cpu
                        ? "verified"
                        : "mismatch";
            } else if (role_plan.selected_cpu < 0 && role_plan.requested_cpu != -1) {
                status.affinity_state = "unavailable";
            }
        } else {
            status.affinity_state = "unverified";
            status.error += (status.error.empty() ? "" : "; ");
            status.error += "pthread_getaffinity_np: " + std::string(std::strerror(affinity_result));
        }

        if (requested_priority > 0) {
            const int min_priority = sched_get_priority_min(SCHED_FIFO);
            const int max_priority = sched_get_priority_max(SCHED_FIFO);
            if (min_priority < 0 || max_priority < 0) {
                status.scheduler_state = "unverified";
                status.error += (status.error.empty() ? "" : "; ");
                status.error += "impossibile verificare il range SCHED_FIFO";
            } else if (!realtime_priority_request_allowed(
                           requested_priority, min_priority, max_priority, true)) {
                status.scheduler_state = "rejected";
                status.error += (status.error.empty() ? "" : "; ");
                status.error += "priorità SCHED_FIFO fuori dal range supportato";
            } else if (!realtime_priority_request_allowed(
                           requested_priority, min_priority, max_priority,
                           has_realtime_priority_permission(requested_priority))) {
                status.scheduler_state = "permission_denied";
                status.error += (status.error.empty() ? "" : "; ");
                status.error += "permessi SCHED_FIFO non verificati: controllare CAP_SYS_NICE o RLIMIT_RTPRIO";
            } else {
                sched_param requested{};
                requested.sched_priority = requested_priority;
                const int result = pthread_setschedparam(pthread_self(), SCHED_FIFO, &requested);
                if (result != 0) {
                    status.scheduler_state = "failed";
                    status.error += (status.error.empty() ? "" : "; ");
                    status.error += "pthread_setschedparam: " + std::string(std::strerror(result));
                }
            }
        }
        int effective_policy = 0;
        sched_param effective_sched{};
        const int policy_result = pthread_getschedparam(pthread_self(), &effective_policy, &effective_sched);
        if (policy_result != 0) {
            status.scheduler_state = "unverified";
            status.error += (status.error.empty() ? "" : "; ");
            status.error += "pthread_getschedparam: " + std::string(std::strerror(policy_result));
        } else {
            status.effective_scheduler = scheduler_policy_name(effective_policy);
            status.effective_priority = effective_sched.sched_priority;
            if (requested_priority > 0 && status.scheduler_state != "failed" &&
                status.scheduler_state != "permission_denied" &&
                status.scheduler_state != "rejected" &&
                status.scheduler_state != "unverified") {
                status.scheduler_state =
                    effective_policy == SCHED_FIFO && effective_sched.sched_priority == requested_priority
                        ? "verified"
                        : "mismatch";
            } else if (requested_priority == 0) {
                status.scheduler_state = "observed";
            }
        }
    }
#endif

    SystemTopology topology_;
    PlacementPlan plan_;
    mutable std::mutex mutex_;
    std::array<ThreadStatus, 3> threads_{};
};

} // namespace ca::scheduler
