#pragma once
#include <string>

namespace ca {
enum class ClockDomainState { shared_proven, independent, unknown };
inline const char* clock_domain_name(ClockDomainState s) noexcept {
    switch (s) {
        case ClockDomainState::shared_proven: return "shared-proven";
        case ClockDomainState::independent: return "independent";
        default: return "unknown";
    }
}
struct ClockDomainEvidence {
    ClockDomainState state = ClockDomainState::unknown;
    // Set only by a backend after validating a trusted hardware qualification record.
    // Configuration text alone is deliberately not accepted as evidence.
    bool trusted_qualification = false;
    std::string qualification_id;
};
struct DirectStartDecision {
    bool allowed = false;
    bool suggest_asrc = false;
    std::string reason;
};
inline DirectStartDecision authorize_direct_strict(const ClockDomainEvidence& e) {
    if (e.state == ClockDomainState::shared_proven && e.trusted_qualification && !e.qualification_id.empty())
        return {true, false, "clock domain positively qualified as shared"};
    if (e.state == ClockDomainState::independent)
        return {false, false, "independent clock domains: strict bit-perfect mode is unsafe; Direct ASRC is not implemented in the runtime"};
    return {false, false, "clock-domain relationship is unknown: fail-closed; Direct ASRC is not implemented in the runtime"};
}
} // namespace ca
