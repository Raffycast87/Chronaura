
add_library(chronaura_engine_runtime STATIC src/engine_runtime.cpp)
target_link_libraries(chronaura_engine_runtime PUBLIC chronaura_dsp)

add_executable(chronaura_test_asrc_rt_capacity tests/test_asrc_rt_capacity.cpp)
target_link_libraries(chronaura_test_asrc_rt_capacity PRIVATE chronaura_dsp)
add_test(NAME asrc_realtime_fixed_capacity COMMAND chronaura_test_asrc_rt_capacity)

add_executable(chronaura_test_engine_context tests/test_engine_context.cpp)
target_link_libraries(chronaura_test_engine_context PRIVATE chronaura_dsp)
add_test(NAME engine_context_contract COMMAND chronaura_test_engine_context)

find_package(Threads REQUIRED)
add_executable(chronaura_test_cpu_scheduler tests/test_cpu_scheduler.cpp)
target_link_libraries(chronaura_test_cpu_scheduler PRIVATE chronaura_dsp Threads::Threads)
if(WIN32)
    target_link_libraries(chronaura_test_cpu_scheduler PRIVATE avrt)
endif()
add_test(NAME cpu_scheduler_policy COMMAND chronaura_test_cpu_scheduler)

add_executable(chronaura_test_engine_pipeline_e2e tests/test_engine_pipeline_e2e.cpp)
target_link_libraries(chronaura_test_engine_pipeline_e2e PRIVATE chronaura_engine_runtime)
add_test(NAME engine_pipeline_e2e COMMAND chronaura_test_engine_pipeline_e2e)

add_executable(chronaura_test_engine_dsd_dop_e2e tests/test_engine_dsd_dop_e2e.cpp)
target_link_libraries(chronaura_test_engine_dsd_dop_e2e PRIVATE chronaura_engine_runtime)
add_test(NAME engine_dsd_dop_e2e COMMAND chronaura_test_engine_dsd_dop_e2e)

# MC-ENG-02 follower synchronizer (header-only core in src/dsp_mc_follower.hpp):
# offline ring/resampler/fault-isolation contract, no ALSA, no threads.
add_executable(chronaura_test_dsp_mc_follower tests/test_dsp_mc_follower.cpp)
target_link_libraries(chronaura_test_dsp_mc_follower PRIVATE chronaura_dsp)
add_test(NAME dsp_mc_follower COMMAND chronaura_test_dsp_mc_follower)

# MC-ASRC-01 polyphase ASRC (header-only core in src/dsp_mc_asrc.hpp):
# windowed-sinc reconstruction, fail-closed underrun, drift estimator,
# PI anti-windup. Offline, no ALSA, no threads.
add_executable(chronaura_test_dsp_mc_asrc tests/test_dsp_mc_asrc.cpp)
target_link_libraries(chronaura_test_dsp_mc_asrc PRIVATE chronaura_dsp)
add_test(NAME dsp_mc_asrc COMMAND chronaura_test_dsp_mc_asrc)
