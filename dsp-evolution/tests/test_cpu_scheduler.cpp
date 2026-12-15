#include "../src/cpu_scheduler.hpp"

#include <cstdio>
#include <string>
#include <vector>

namespace {

ca::scheduler::SystemTopology topology_for(const std::vector<int>& cpu_ids) {
    ca::scheduler::SystemTopology topology;
    topology.online_logical_cpus = static_cast<int>(cpu_ids.size());
    topology.allowed_cpus = cpu_ids;
    topology.allowed_state = "verified";
    topology.topology_state = "verified";
    topology.kernel_isolation_state = "readable";
    for (std::size_t i = 0; i < cpu_ids.size(); ++i) {
        topology.processors.push_back({cpu_ids[i], -1, 0, static_cast<int>(i)});
    }
    topology.allowed_physical_cores = static_cast<int>(cpu_ids.size());
    return topology;
}

bool check(bool condition, const char* message) {
    if (!condition) std::fprintf(stderr, "FAIL %s\n", message);
    return condition;
}

bool test_single_core_is_not_claimed_isolated() {
    const auto topology = topology_for({0});
    const auto plan = ca::scheduler::make_placement_plan(topology);
    return check(plan.profile == "single_physical_core_shared", "single-core profile") &&
        check(plan.capture.selected_cpu == 0 && plan.dsp.selected_cpu == 0,
              "single-core capture and DSP share one CPU") &&
        check(plan.control.selected_cpu == 0, "single-core control shares the available CPU");
}

bool test_dual_core_keeps_audio_pipeline_together() {
    const auto topology = topology_for({0, 1});
    const auto plan = ca::scheduler::make_placement_plan(topology);
    return check(plan.profile == "dual_physical_core_audio_pipeline", "dual-core profile") &&
        check(plan.control.selected_cpu == 0, "service role uses first core") &&
        check(plan.capture.selected_cpu == 1 && plan.dsp.selected_cpu == 1,
              "capture and the complete DSP/output loop use the second core");
}

bool test_three_or_more_cores_separate_capture_and_dsp() {
    const auto topology = topology_for({4, 6, 8, 10});
    const auto plan = ca::scheduler::make_placement_plan(topology);
    return check(plan.profile == "multi_core_capture_dsp_separated", "multi-core profile") &&
        check(plan.control.selected_cpu == 4 && plan.capture.selected_cpu == 6 &&
              plan.dsp.selected_cpu == 8, "service, capture and DSP mappings") &&
        check(plan.unused_physical_cores == 1, "unused cores remain available for future measured work");
}

bool test_unknown_topology_uses_conservative_mapping() {
    ca::scheduler::SystemTopology topology;
    topology.allowed_cpus = {2, 3, 4};
    topology.allowed_state = "verified";
    topology.topology_state = "unknown";
    const auto plan = ca::scheduler::make_placement_plan(topology);
    return check(plan.profile == "unknown_topology_conservative", "unknown topology profile") &&
        check(plan.capture.selected_cpu == 2 && plan.dsp.selected_cpu == 2,
              "unknown topology does not imply separate physical cores");
}

bool test_manual_no_affinity_remains_available() {
    const auto topology = topology_for({0, 1});
    const auto plan = ca::scheduler::make_placement_plan(topology, -1, 1, 0);
    return check(plan.profile == "manual_overrides", "manual profile") &&
        check(plan.capture.selected_cpu == -1 && plan.dsp.selected_cpu == 1 &&
              plan.control.selected_cpu == 0, "manual values are preserved");
}

bool test_realtime_priority_guard() {
    return check(ca::scheduler::realtime_priority_request_allowed(0, 1, 99, false),
                 "normal scheduling does not require RT permission") &&
        check(ca::scheduler::realtime_priority_request_allowed(70, 1, 99, true),
              "in-range RT priority requires verified permission") &&
        check(!ca::scheduler::realtime_priority_request_allowed(70, 1, 99, false),
              "RT priority is denied without verified permission") &&
        check(!ca::scheduler::realtime_priority_request_allowed(100, 1, 99, true),
              "RT priority outside OS range is rejected");
}

bool test_cpu_list_parser() {
    std::vector<int> cpus;
    if (!check(ca::scheduler::parse_cpu_list("0-2,5,7-8", cpus), "CPU list parses")) return false;
    if (!check(cpus == std::vector<int>({0, 1, 2, 5, 7, 8}), "CPU list expands in order")) return false;
    if (!check(!ca::scheduler::parse_cpu_list("2-1", cpus), "reversed CPU range is rejected")) return false;
    if (!check(!ca::scheduler::parse_cpu_list("0,", cpus), "trailing separator is rejected")) return false;
    return check(!ca::scheduler::parse_cpu_list("0,,2", cpus), "empty CPU entry is rejected");
}

bool test_runtime_scheduler_snapshot_and_fail_closed_validation() {
    const auto topology = topology_for({0, 1, 2});
    const auto plan = ca::scheduler::make_placement_plan(topology);
    ca::scheduler::RuntimeScheduler scheduler(topology, plan);
    const auto status = scheduler.apply_current_thread(ca::scheduler::ThreadRole::Control, 0);
    const auto snap = scheduler.snapshot();

    ca::scheduler::ThreadStatus denied_rt;
    denied_rt.planned_cpu = 1;
    denied_rt.requested_priority = 70;
    denied_rt.affinity_state = "verified";
    denied_rt.scheduler_state = "failed";

    ca::scheduler::ThreadStatus denied_affinity;
    denied_affinity.planned_cpu = 1;
    denied_affinity.requested_priority = 0;
    denied_affinity.affinity_state = "failed";
    denied_affinity.scheduler_state = "observed";

    ca::scheduler::ThreadStatus ok_rt;
    ok_rt.planned_cpu = 1;
    ok_rt.requested_priority = 70;
    ok_rt.affinity_state = "verified";
    ok_rt.scheduler_state = "verified";

    return check(snap.plan.control.selected_cpu == 0, "control mapped to core 0") &&
        check(status.thread_id > 0, "runtime scheduler publishes the current OS thread id") &&
        check(snap.threads[static_cast<std::size_t>(ca::scheduler::ThreadRole::Control)].planned_cpu ==
                  status.planned_cpu,
              "snapshot records control thread status") &&
        check(!ca::scheduler::is_thread_placement_ok(denied_rt), "failed RT scheduler is fail-closed") &&
        check(!ca::scheduler::is_thread_placement_ok(denied_affinity), "failed affinity is fail-closed") &&
        check(ca::scheduler::is_thread_placement_ok(ok_rt), "verified affinity and RT scheduler pass");
}

} // namespace

int main() {
    const bool ok =
        test_single_core_is_not_claimed_isolated() &&
        test_dual_core_keeps_audio_pipeline_together() &&
        test_three_or_more_cores_separate_capture_and_dsp() &&
        test_unknown_topology_uses_conservative_mapping() &&
        test_manual_no_affinity_remains_available() &&
        test_realtime_priority_guard() &&
        test_cpu_list_parser() &&
        test_runtime_scheduler_snapshot_and_fail_closed_validation();
    if (ok) std::puts("PASS CPU scheduler policy: 8 cases");
    return ok ? 0 : 1;
}
