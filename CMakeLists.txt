# Product version is 2.3.0; the prerelease identifier is centralized in PACKAGE_VERSION.json and dsp-evolution/VERSION.
cmake_minimum_required(VERSION 3.20)
project(ChronAuraDSPCore VERSION 2.3.0 LANGUAGES CXX)

option(CHRONAURA_BUILD_OFFLINE_TESTS "Build hardware-independent DSP regression tests" ON)
option(CHRONAURA_BUILD_ALSA_ENGINE "Build Linux ALSA real-time engine" OFF)
# CPU-06 (2026-12-13, revised same day): the DSD fabric (halfband cascade +
# DoP packing + input guard) is pure SSE2 and now part of the baseline -- the
# power-of-two-history mask, pre-broadcast tap loads, pmaxub guard and
# movemask fault tests need no SSE4.x. The equivalence gate
# (cpu_step4_sse2_bit_exact) is therefore built unconditionally.
# This option remains only as a per-target codegen experiment (-msse4.1 on the
# bench/test TUs). WARNING: applying it to chronaura_engine conflicts with
# dsp-evolution/tools/check_vm42_isa.sh, which forbids __SSE4_1__/__SSE4_2__
# in the shipped build; do not enable it for the deployment binary.
option(CHRONAURA_ENABLE_SSE41_DSD "Codegen experiment: -msse4.1 on DSD bench/test TUs (NOT for the shipped engine; see check_vm42_isa.sh)" OFF)
if(WIN32)
    set(_wasapi_default ON)
else()
    set(_wasapi_default OFF)
endif()
option(CHRONAURA_BUILD_WASAPI_BACKEND "Build the native Windows WASAPI backend and read-only endpoint probe" ${_wasapi_default})
option(CHRONAURA_BUILD_WINDOWS_ENGINE "Build complete Windows real-time Engine with native WASAPI backend" OFF)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_library(chronaura_dsp_core INTERFACE)
target_include_directories(chronaura_dsp_core INTERFACE
    "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/src")
if(MSVC)
    target_compile_options(chronaura_dsp_core INTERFACE /W4 /permissive-)
    # x64 MSVC guarantees SSE2; no AVX flags are enabled by this project.
elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    # VM42-safe baseline: x86-64/SSE2 only. Haswell is a tuning target, not
    # permission to emit SSE4.x/AVX instructions into the portable baseline.
    # With CHRONAURA_ENABLE_SSE41_DSD=ON the -mno-sse4.1 mask is dropped from
    # the interface so the per-target -msse4.1 below is not overridden by flag
    # ordering; non-opted targets still get no SSE4.1 from -march=x86-64.
    # SSE41 experiment: drop the -mno-sse4.1 mask from the interface so the
    # per-target -msse4.1 below is not overridden by flag ordering; non-opted
    # targets still get no SSE4.1 from -march=x86-64.
    if(CHRONAURA_ENABLE_SSE41_DSD)
        target_compile_options(chronaura_dsp_core INTERFACE
            -Wall -Wextra -march=x86-64 -mtune=haswell -msse2
            -mno-sse4.2 -mno-avx -mno-avx2 -mno-fma)
    else()
        target_compile_options(chronaura_dsp_core INTERFACE
            -Wall -Wextra -march=x86-64 -mtune=haswell -msse2
            -mno-sse4.1 -mno-sse4.2 -mno-avx -mno-avx2 -mno-fma)
    endif()
endif()

if(CHRONAURA_BUILD_OFFLINE_TESTS)
    include(CTest)
    find_package(Threads REQUIRED)
    add_executable(chronaura_test_cpu_scheduler dsp-evolution/tests/test_cpu_scheduler.cpp)
    target_link_libraries(chronaura_test_cpu_scheduler PRIVATE chronaura_dsp_core Threads::Threads)
    if(WIN32)
        target_link_libraries(chronaura_test_cpu_scheduler PRIVATE avrt)
    endif()
    add_test(NAME cpu_scheduler_policy COMMAND chronaura_test_cpu_scheduler)

    add_executable(chronaura_test_engine_context dsp-evolution/tests/test_engine_context.cpp)
    target_link_libraries(chronaura_test_engine_context PRIVATE chronaura_dsp_core)
    add_test(NAME engine_context_contract COMMAND chronaura_test_engine_context)

    add_executable(chronaura_test_engine_pipeline_e2e
        dsp-evolution/tests/test_engine_pipeline_e2e.cpp
        dsp-evolution/src/engine_runtime.cpp)
    target_link_libraries(chronaura_test_engine_pipeline_e2e PRIVATE chronaura_dsp_core)
    add_test(NAME engine_pipeline_e2e COMMAND chronaura_test_engine_pipeline_e2e)

    add_executable(chronaura_test_engine_dsd_dop_e2e
        dsp-evolution/tests/test_engine_dsd_dop_e2e.cpp
        dsp-evolution/src/engine_runtime.cpp)
    target_link_libraries(chronaura_test_engine_dsd_dop_e2e PRIVATE chronaura_dsp_core)
    add_test(NAME engine_dsd_dop_e2e COMMAND chronaura_test_engine_dsd_dop_e2e)

    add_executable(chronaura_test_caf_runtime_impulse dsp-evolution/tests/test_caf_runtime_impulse.cpp)
    target_link_libraries(chronaura_test_caf_runtime_impulse PRIVATE chronaura_dsp_core)
    add_test(NAME caf_runtime_impulse_all_profiles COMMAND chronaura_test_caf_runtime_impulse
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_min_1024.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_4096.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x16_lin_2048.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x16_min_2048.caf")

    add_executable(chronaura_test_profile_ids dsp-evolution/tests/test_profile_ids.cpp)
    target_link_libraries(chronaura_test_profile_ids PRIVATE chronaura_dsp_core)
    add_test(NAME profile_ids COMMAND chronaura_test_profile_ids)

    add_executable(chronaura_test_dsd dsp-evolution/tests/test_dsd.cpp)
    target_link_libraries(chronaura_test_dsd PRIVATE chronaura_dsp_core)
    add_test(NAME offline_dsd_pipeline COMMAND chronaura_test_dsd
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf")

    add_executable(chronaura_test_biquad_sse2 dsp-evolution/tests/test_biquad_stereo_sse2.cpp)
    target_link_libraries(chronaura_test_biquad_sse2 PRIVATE chronaura_dsp_core)
    add_test(NAME biquad_stereo_sse2_bit_exact COMMAND chronaura_test_biquad_sse2)

    add_executable(chronaura_test_dither_toggle dsp-evolution/tests/test_dither_toggle.cpp)
    target_link_libraries(chronaura_test_dither_toggle PRIVATE chronaura_dsp_core)
    add_test(NAME pcm_tpdf_precision_16_24_32 COMMAND chronaura_test_dither_toggle
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf")

    add_executable(chronaura_test_caeq dsp-evolution/tests/test_caeq.cpp)
    target_link_libraries(chronaura_test_caeq PRIVATE chronaura_dsp_core)
    add_test(NAME caeq_parser_and_biquad_response COMMAND chronaura_test_caeq)
    add_executable(chronaura_test_eq_bypass_fastpath dsp-evolution/tests/test_eq_bypass_fastpath.cpp)
    target_link_libraries(chronaura_test_eq_bypass_fastpath PRIVATE chronaura_dsp_core)
    add_test(NAME eq_off_fastpath_bit_exact COMMAND chronaura_test_eq_bypass_fastpath
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf")

    add_executable(chronaura_test_pcm_output_format dsp-evolution/tests/test_pcm_output_format.cpp)
    target_link_libraries(chronaura_test_pcm_output_format PRIVATE chronaura_dsp_core)
    add_test(NAME pcm_output_container_packing COMMAND chronaura_test_pcm_output_format)

    add_executable(chronaura_test_dsp_reclamation dsp-evolution/tests/test_dsp_reclamation.cpp)
    target_link_libraries(chronaura_test_dsp_reclamation PRIVATE chronaura_dsp_core)
    add_test(NAME dsp_hot_swap_nonrt_reclamation COMMAND chronaura_test_dsp_reclamation)
    if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
        add_executable(chronaura_test_runtime_interlock dsp-evolution/tests/test_runtime_interlock.cpp)
        target_link_libraries(chronaura_test_runtime_interlock PRIVATE chronaura_dsp_core)
        add_test(NAME engine_lab_runtime_interlock COMMAND chronaura_test_runtime_interlock)
    endif()
    find_package(OpenSSL QUIET COMPONENTS Crypto)
    find_package(Python3 QUIET COMPONENTS Interpreter)
    if(OpenSSL_FOUND AND Python3_Interpreter_FOUND)
        add_executable(chronaura_test_runtime_profile_verifier dsp-evolution/tests/test_runtime_profile_verifier_cli.cpp)
        target_link_libraries(chronaura_test_runtime_profile_verifier PRIVATE OpenSSL::Crypto)
        add_test(NAME runtime_profile_signature_gate
            COMMAND ${Python3_EXECUTABLE} ${CMAKE_CURRENT_SOURCE_DIR}/tests/test_runtime_profile_verifier.py
                    $<TARGET_FILE:chronaura_test_runtime_profile_verifier>)
    else()
        message(STATUS "OpenSSL Crypto/Python3 unavailable: runtime profile signature test not built")
    endif()
    add_executable(chronaura_test_dsp_limiter_integration dsp-evolution/tests/test_dsp_limiter_integration.cpp)
    target_link_libraries(chronaura_test_dsp_limiter_integration PRIVATE chronaura_dsp_core)
    add_test(NAME dsp_realtime_peak_limiter_integration COMMAND chronaura_test_dsp_limiter_integration
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf")
    add_executable(chronaura_test_realtime_peak_limiter dsp-evolution/tests/test_realtime_peak_limiter.cpp)
    target_link_libraries(chronaura_test_realtime_peak_limiter PRIVATE chronaura_dsp_core)
    add_test(NAME realtime_peak_limiter_ceiling_release_faults COMMAND chronaura_test_realtime_peak_limiter)
    # MC-DSP-01: multichannel DSP core, hardware-independent numeric gate.
    add_executable(chronaura_test_dsp_mc dsp-evolution/tests/test_dsp_mc.cpp)
    target_link_libraries(chronaura_test_dsp_mc PRIVATE chronaura_dsp_core)
    add_test(NAME multichannel_dsp_core COMMAND chronaura_test_dsp_mc)

    add_executable(chronaura_test_asrc_rt_capacity dsp-evolution/tests/test_asrc_rt_capacity.cpp)
    target_link_libraries(chronaura_test_asrc_rt_capacity PRIVATE chronaura_dsp_core)
    add_test(NAME asrc_realtime_fixed_capacity COMMAND chronaura_test_asrc_rt_capacity)
    add_executable(chronaura_test_dsd_rt_profiles dsp-evolution/tests/test_dsd_rt_profiles.cpp)
    target_link_libraries(chronaura_test_dsd_rt_profiles PRIVATE chronaura_dsp_core)
    add_test(NAME dsd_five_profiles_rt_allocations_and_state_metrics COMMAND chronaura_test_dsd_rt_profiles
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x16_lin_2048.caf")
    add_executable(chronaura_bench_dsd_pipeline_rt dsp-evolution/experiments/bench_dsd_pipeline_rt.cpp)
    target_link_libraries(chronaura_bench_dsd_pipeline_rt PRIVATE chronaura_dsp_core)
    # Permanent SSE2-baseline equivalence gate for the DSD fabric: halfband
    # stereo bit-identical vs two scalar cascades + canonical profile digests
    # (200k clocks/profile). The SSE4.1 flag below is a bench-only codegen
    # experiment and changes no arithmetic.
    add_executable(chronaura_test_cpu_step4 dsp-evolution/tests/test_cpu_step4.cpp)
    target_link_libraries(chronaura_test_cpu_step4 PRIVATE chronaura_dsp_core)
    add_test(NAME cpu_step4_sse2_bit_exact COMMAND chronaura_test_cpu_step4)
    if(CHRONAURA_ENABLE_SSE41_DSD AND CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(chronaura_bench_dsd_pipeline_rt PRIVATE -msse4.1)
        target_compile_options(chronaura_test_cpu_step4 PRIVATE -msse4.1)
    endif()
    add_executable(chronaura_dsd_endurance_soak dsp-evolution/experiments/dsd_endurance_soak.cpp)
    target_link_libraries(chronaura_dsd_endurance_soak PRIVATE chronaura_dsp_core)
    target_compile_definitions(chronaura_dsd_endurance_soak PRIVATE CHRONAURA_DSD_FULL_STATE_DIAGNOSTICS=1)
    add_executable(chronaura_phase5_resource_bench dsp-evolution/experiments/bench_phase5_resources.cpp)
    target_link_libraries(chronaura_phase5_resource_bench PRIVATE chronaura_dsp_core)
    add_executable(chronaura_phase5_cpp_sandbox dsp-evolution/tests/phase5_cpp_sandbox.cpp)
    target_link_libraries(chronaura_phase5_cpp_sandbox PRIVATE chronaura_dsp_core)
    add_executable(chronaura_wav_renderer dsp-evolution/tools/playback_wav_renderer.cpp)
    target_link_libraries(chronaura_wav_renderer PRIVATE chronaura_dsp_core Threads::Threads)
    add_executable(chronaura_pcm_stream_worker dsp-evolution/tools/pcm_stream_worker.cpp)
    target_link_libraries(chronaura_pcm_stream_worker PRIVATE chronaura_dsp_core)
    add_executable(chronaura_wav_renderer_scalar dsp-evolution/tools/playback_wav_renderer.cpp)
    target_link_libraries(chronaura_wav_renderer_scalar PRIVATE chronaura_dsp_core Threads::Threads)
    target_compile_definitions(chronaura_wav_renderer_scalar PRIVATE CHRONAURA_FORCE_SCALAR_DOT8=1)
    add_executable(chronaura_bench_playback_eq_bypass dsp-evolution/experiments/bench_playback_eq_bypass.cpp)
    target_link_libraries(chronaura_bench_playback_eq_bypass PRIVATE chronaura_dsp_core)
    add_executable(chronaura_bench_dot8_sse2 dsp-evolution/experiments/bench_dot8_sse2.cpp)
    target_link_libraries(chronaura_bench_dot8_sse2 PRIVATE chronaura_dsp_core)
    if(Python3_Interpreter_FOUND)
        add_test(NAME pcm_continuous_stream_worker_bit_exact COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/tests/run_pcm_stream_worker_equivalence.py
            $<TARGET_FILE:chronaura_pcm_stream_worker> $<TARGET_FILE:chronaura_wav_renderer> ${CMAKE_CURRENT_SOURCE_DIR})
        add_test(NAME playback_wav_file_to_cpp_dsp_sandbox COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/tests/run_playback_wav_renderer_smoke.py
            $<TARGET_FILE:chronaura_wav_renderer> ${CMAKE_CURRENT_SOURCE_DIR})
        add_test(NAME fir_dot8_sse2_scalar_bit_exact COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/tests/run_dot8_scalar_sse2_equivalence.py
            $<TARGET_FILE:chronaura_wav_renderer> $<TARGET_FILE:chronaura_wav_renderer_scalar>
            ${CMAKE_CURRENT_SOURCE_DIR})
        find_program(CHRONAURA_FLAC_EXECUTABLE flac)
        if(CHRONAURA_FLAC_EXECUTABLE)
            add_test(NAME flac_pcm24_offline_adapter_bit_exact COMMAND ${Python3_EXECUTABLE}
                ${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/tests/run_flac_sandbox_adapter.py
                $<TARGET_FILE:chronaura_wav_renderer> ${CMAKE_CURRENT_SOURCE_DIR})
        endif()
    endif()
    if(Python3_Interpreter_FOUND)
        add_test(NAME dsd_linear_recursive_section_stability COMMAND ${Python3_EXECUTABLE}
            ${CMAKE_CURRENT_SOURCE_DIR}/scripts/qualify_dsd_linear_sections.py
            --output ${CMAKE_CURRENT_BINARY_DIR}/dsd_linear_stability_test.json)
    endif()
    add_executable(chronaura_dsd_signal_lab dsp-evolution/experiments/dsd_signal_lab.cpp)
    target_link_libraries(chronaura_dsd_signal_lab PRIVATE chronaura_dsp_core)
    target_compile_definitions(chronaura_dsd_signal_lab PRIVATE CHRONAURA_MASH32_ENABLE_DIAGNOSTICS=1)
    add_test(NAME phase5_cpp_runtime_sandbox_stimuli COMMAND chronaura_phase5_cpp_sandbox
        "${CMAKE_CURRENT_BINARY_DIR}/phase5_cpp_sandbox_test.json"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_1024.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_min_1024.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x8_lin_4096.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x16_lin_2048.caf"
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/filters/x16_min_2048.caf")
endif()

if(CHRONAURA_BUILD_ALSA_ENGINE)
    if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
        message(FATAL_ERROR "The current real-time Engine target is Linux/ALSA only. Windows WASAPI/ASIO backends are not implemented.")
    endif()
    find_path(ALSA_INCLUDE_DIR alsa/asoundlib.h REQUIRED)
    find_library(ALSA_LIBRARY asound REQUIRED)
    find_package(OpenSSL REQUIRED COMPONENTS Crypto)
    add_executable(chronaura_engine
        dsp-evolution/src/chronaura.cpp
        dsp-evolution/src/engine_runtime.cpp
        dsp-evolution/src/audio_backend_alsa.cpp
        dsp-evolution/src/audio_backend_factory.cpp)
    target_include_directories(chronaura_engine PRIVATE "${ALSA_INCLUDE_DIR}")
    target_link_libraries(chronaura_engine PRIVATE chronaura_dsp_core "${ALSA_LIBRARY}" OpenSSL::Crypto)
    find_package(Threads REQUIRED)
    target_link_libraries(chronaura_engine PRIVATE Threads::Threads)
    target_compile_options(chronaura_engine PRIVATE -pthread)
    # MC-ENG-01: separate multichannel binary. Shares the unmodified backend
    # contract and factory; the stereo engine above is untouched. The two
    # binaries are mutually exclusive (systemd Conflicts=).
    add_executable(chronaura_mc_engine
        dsp-evolution/src/chronaura_mc_engine.cpp
        dsp-evolution/src/audio_backend_alsa.cpp
        dsp-evolution/src/audio_backend_factory.cpp)
    target_include_directories(chronaura_mc_engine PRIVATE "${ALSA_INCLUDE_DIR}")
    target_link_libraries(chronaura_mc_engine PRIVATE chronaura_dsp_core "${ALSA_LIBRARY}" Threads::Threads)
    target_compile_options(chronaura_mc_engine PRIVATE -pthread)
    # NOTE: the shipped engine is SSE2-baseline (check_vm42_isa.sh forbids
    # SSE4.x macros). The SSE41 codegen experiment must NOT be applied here
    # for deployment builds; see the option documentation above.
    if(CHRONAURA_ENABLE_SSE41_DSD AND CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        message(WARNING "CHRONAURA_ENABLE_SSE41_DSD=ON: not applied to chronaura_engine (check_vm42_isa.sh forbids SSE4.x in the shipped build)")
    endif()
endif()

if(CHRONAURA_BUILD_WASAPI_BACKEND OR CHRONAURA_BUILD_WINDOWS_ENGINE)
    if(NOT WIN32)
        message(FATAL_ERROR "WASAPI/Windows Engine richiedono un host Windows nativo")
    endif()
    add_library(chronaura_audio_backend_wasapi STATIC
        dsp-evolution/src/audio_backend_factory.cpp
        dsp-evolution/src/audio_backend_wasapi.cpp)
    target_include_directories(chronaura_audio_backend_wasapi PUBLIC
        "${CMAKE_CURRENT_SOURCE_DIR}/dsp-evolution/src")
    target_compile_definitions(chronaura_audio_backend_wasapi PRIVATE
        WIN32_LEAN_AND_MEAN NOMINMAX _WIN32_WINNT=0x0A00 WINVER=0x0A00)
    if(MSVC)
        target_compile_options(chronaura_audio_backend_wasapi PRIVATE /W4 /permissive-)
    elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(chronaura_audio_backend_wasapi PRIVATE -Wall -Wextra -Wpedantic)
    endif()
    target_link_libraries(chronaura_audio_backend_wasapi PUBLIC ole32 uuid propsys)

    if(CHRONAURA_BUILD_WASAPI_BACKEND)
        add_executable(chronaura_wasapi_probe dsp-evolution/tools/wasapi_probe.cpp)
        target_link_libraries(chronaura_wasapi_probe PRIVATE chronaura_audio_backend_wasapi)
        target_compile_definitions(chronaura_wasapi_probe PRIVATE
            WIN32_LEAN_AND_MEAN NOMINMAX _WIN32_WINNT=0x0A00 WINVER=0x0A00)
    endif()
endif()

if(CHRONAURA_BUILD_WINDOWS_ENGINE)
    if(NOT CHRONAURA_BUILD_WASAPI_BACKEND)
        message(FATAL_ERROR "CHRONAURA_BUILD_WINDOWS_ENGINE richiede CHRONAURA_BUILD_WASAPI_BACKEND=ON")
    endif()
    find_package(OpenSSL REQUIRED COMPONENTS Crypto)
    find_package(Threads REQUIRED)
    add_executable(chronaura_engine_windows
        dsp-evolution/src/chronaura.cpp
        dsp-evolution/src/engine_runtime.cpp)
    target_link_libraries(chronaura_engine_windows PRIVATE
        chronaura_dsp_core chronaura_audio_backend_wasapi OpenSSL::Crypto Threads::Threads avrt)
    target_compile_definitions(chronaura_engine_windows PRIVATE
        WIN32_LEAN_AND_MEAN NOMINMAX _WIN32_WINNT=0x0A00 WINVER=0x0A00)
    if(MSVC)
        target_compile_options(chronaura_engine_windows PRIVATE /W4 /permissive-)
        set_target_properties(chronaura_engine_windows PROPERTIES OUTPUT_NAME "chronaura")
    elseif(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(chronaura_engine_windows PRIVATE -Wall -Wextra -Wpedantic)
    endif()
endif()
