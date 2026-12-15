#pragma once

#include <algorithm>
#include <cctype>
#include <string>

namespace ca {

// Canonical, namespaced IDs for ChronAura 2.3. This boundary also normalizes
// the human-readable labels sent by Studio/API. Historical aliases are kept
// only where an explicit compatibility test still covers their use.
inline std::string canonical_dsd_profile(std::string s) {
    for (char& c : s) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    for (char& c : s) if (c == '_' || c == ' ') c = '-';

    if (s == "ca.ref.05" || s == "reference" || s == "reference-05" ||
        s == "clans-5" || s == "noiseloop-5" || s == "noise-loop-5")
        return "ca.ref.05";
    if (s == "ca.temporal.07" || s == "temporal" || s == "temporal-07" ||
        s == "accumath" || s == "accumath-7" || s == "accumath-7ad")
        return "ca.temporal.07";
    if (s == "ca.dynamic.05" || s == "dynamic" || s == "dynamic-05" ||
        s == "kinetic" || s == "kinetic-chaos" || s == "kinetic-chaos-5")
        return "ca.dynamic.05";
    if (s == "ca.multistage.32" || s == "multistage" || s == "multistage-32" ||
        s == "cascade" || s == "cascade-matrix" || s == "mash32" || s == "cascade-matrix-3+2")
        return "ca.multistage.32";
    if (s == "ca.feedback.05" || s == "feedback" || s == "feedback-05" ||
        s == "velvet" || s == "velvet-analog" || s == "velvet-analog-5")
        return "ca.feedback.05";
    if (s == "purelinear" || s == "purelinear-5") return "retired.legacy-adaptive-order5";
    return s;
}

// Human-readable identity used by status JSON and logs. The runtime ID stays
// namespaced and stable; display labels are not used as internal dispatch keys.
inline std::string dsd_profile_display_name(const std::string& requested) {
    const std::string id = canonical_dsd_profile(requested);
    if (id == "ca.ref.05") return "NoiseLoop-5";
    if (id == "ca.temporal.07") return "AccuMath";
    if (id == "ca.dynamic.05") return "Kinetic Chaos";
    if (id == "ca.multistage.32") return "Cascade Matrix";
    if (id == "ca.feedback.05") return "Velvet Analog";
    return "Unknown profile";
}

} // namespace ca
