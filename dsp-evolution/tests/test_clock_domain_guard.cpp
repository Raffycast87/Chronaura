#include "../src/clock_domain_guard.hpp"
#include <cassert>
#include <iostream>
int main() {
    using namespace ca;
    ClockDomainEvidence e;
    auto d = authorize_direct_strict(e);
    assert(!d.allowed && !d.suggest_asrc); // unknown fails closed; runtime ASRC is unavailable
    assert(d.reason.find("Direct ASRC is not implemented") != std::string::npos);
    e.state = ClockDomainState::independent;
    d = authorize_direct_strict(e);
    assert(!d.allowed && !d.suggest_asrc); // same nominal sample rate does not alter this state
    e.state = ClockDomainState::shared_proven;
    e.trusted_qualification = false;
    e.qualification_id = "untrusted-config-string";
    d = authorize_direct_strict(e);
    assert(!d.allowed); // a config string is not proof
    e.trusted_qualification = true;
    d = authorize_direct_strict(e);
    assert(d.allowed && !d.suggest_asrc);
    std::cout << "PASS clock-domain strict interlock\n";
}
