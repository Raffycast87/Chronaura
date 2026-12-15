# ChronAura 2.3 Richiede: g++ (C++17), libasound2-dev.  Nessun AVX: gira su Celeron Haswell.
CXX      ?= g++
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra -pthread
# Target VM42: baseline SSE2. SSE4.x/AVX non sono requisiti impliciti del binario.
# Le opzioni ISA sono aggiunte DOPO CXXFLAGS per neutralizzare -march=native/-mavx2 esterni.
VM42_ISA_FLAGS := -march=x86-64 -mtune=haswell -msse2 -mno-sse4.1 -mno-sse4.2 -mno-avx -mno-avx2 -mno-fma
override CXXFLAGS += $(VM42_ISA_FLAGS)
LDLIBS   := -lasound -lpthread -lcrypto

all: chronaura chronaura-cpu-bench chronaura_mc_engine

# MC-ENG-01: separate multichannel binary (dsp_mc.hpp core). Built by
# default so install-rc.sh never ships a unit pointing at a missing binary;
# mutually exclusive with the stereo engine via systemd Conflicts=.
chronaura_mc_engine: chronaura_mc_engine.cpp dsp_mc.hpp audio_backend.hpp audio_backend_alsa.hpp audio_backend_alsa.cpp audio_backend_factory.cpp
	$(CXX) $(CXXFLAGS) -o $@ chronaura_mc_engine.cpp audio_backend_alsa.cpp audio_backend_factory.cpp $(LDLIBS)

chronaura-cpu-bench: cpu_microbench.cpp
	$(CXX) $(CXXFLAGS) -o $@ cpu_microbench.cpp

chronaura: chronaura.cpp cpu_scheduler.hpp runtime_profile_verifier.hpp scope_tap.hpp clock_domain_guard.hpp audio_backend.hpp audio_backend_alsa.hpp audio_backend_alsa.cpp audio_backend_factory.cpp dsp.hpp runtime_interlock.hpp dsd_stream.hpp dsd_reference_modulator.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp mash32_core_reference.hpp dsd.hpp
	$(CXX) $(CXXFLAGS) -o $@ chronaura.cpp audio_backend_alsa.cpp audio_backend_factory.cpp $(LDLIBS)

# prova senza hardware: scheda audio simulata (vedi tests/fake_alsa)
fake: chronaura_fake

chronaura_fake: chronaura.cpp cpu_scheduler.hpp runtime_profile_verifier.hpp scope_tap.hpp clock_domain_guard.hpp runtime_interlock.hpp audio_backend.hpp audio_backend_alsa.hpp audio_backend_alsa.cpp audio_backend_factory.cpp dsp.hpp dsd_stream.hpp dsd_reference_modulator.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp mash32_core_reference.hpp dsd.hpp ../tests/fake_alsa/alsa/asoundlib.h
	$(CXX) $(CXXFLAGS) -I../tests/fake_alsa -o $@ chronaura.cpp audio_backend_alsa.cpp audio_backend_factory.cpp -lpthread -lcrypto


# Recovery regression: a reset DSP stream must match a fresh FIR/EQ/ASRC pipeline.
dsp-reset-stream-test: ../tests/test_dsp_reset_stream.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsp_reset_stream ../tests/test_dsp_reset_stream.cpp
	../tests/test_dsp_reset_stream ../filters/x8_lin_1024.caf


runtime-interlock-test: ../tests/test_runtime_interlock.cpp runtime_interlock.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_runtime_interlock ../tests/test_runtime_interlock.cpp
	../tests/test_runtime_interlock

clock-domain-guard-test: ../tests/test_clock_domain_guard.cpp clock_domain_guard.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_clock_domain_guard ../tests/test_clock_domain_guard.cpp
	../tests/test_clock_domain_guard

direct-path-test: ../tests/test_direct_path.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_direct_path ../tests/test_direct_path.cpp
	../tests/test_direct_path


scope-analyzer-fake-test: fake
	bash ../tests/test_scope_analyzer_fake.sh

scope-analyzer-modes-fake-test: fake
	bash ../tests/test_scope_analyzer_modes_fake.sh

direct-engine-fake-test: fake
	bash ../tests/test_direct_engine_fake.sh
	DIRECT_EQ=amir bash ../tests/test_direct_engine_fake.sh
	DIRECT_ASRC=on TEST_SECONDS=1.6 FAKE_CAP_PPM=500 FAKE_PLAY_PPM=-500 bash ../tests/test_direct_engine_fake.sh
	bash ../tests/test_direct_clock_monitor_fake.sh
	bash ../tests/test_direct_reject_mismatch_fake.sh
	bash ../tests/test_direct_strict_clock_block_fake.sh
	bash ../tests/test_config_strict_fake.sh

direct-path-bench: ../experiments/bench_direct_path.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../experiments/bench_direct_path ../experiments/bench_direct_path.cpp
	../experiments/bench_direct_path

test: ../tests/test_dsp.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsp ../tests/test_dsp.cpp

profile-ids-test: ../tests/test_profile_ids.cpp profile_ids.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_profile_ids ../tests/test_profile_ids.cpp
	../tests/test_profile_ids

scope-tap-test: ../tests/test_scope_tap.cpp scope_tap.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_scope_tap ../tests/test_scope_tap.cpp
	../tests/test_scope_tap

vm42-isa-test:
	bash ../tools/check_vm42_isa.sh

audio-backend-fake-test: ../tests/test_audio_backend_fake.cpp audio_backend.hpp audio_backend_alsa.hpp audio_backend_alsa.cpp audio_backend_factory.cpp
	$(CXX) $(CXXFLAGS) -I../tests/fake_alsa -o ../tests/test_audio_backend_fake ../tests/test_audio_backend_fake.cpp audio_backend_alsa.cpp audio_backend_factory.cpp -pthread
	../tests/test_audio_backend_fake

biquad-sse2-bench: ../experiments/bench_biquad_sse2.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_biquad_sse2 ../experiments/bench_biquad_sse2.cpp

biquad-sse2-test: ../tests/test_biquad_stereo_sse2.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_biquad_stereo_sse2 ../tests/test_biquad_stereo_sse2.cpp
	../tests/test_biquad_stereo_sse2

precision-test: ../tests/test_precision.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_precision ../tests/test_precision.cpp
	../tests/test_precision ../filters/x8_lin_1024.caf

dither-toggle-test: ../tests/test_dither_toggle.cpp dsp.hpp audio_backend.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_dither_toggle ../tests/test_dither_toggle.cpp
	../tests/test_dither_toggle ../filters/x8_lin_1024.caf

caeq-test: ../tests/test_caeq.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_caeq ../tests/test_caeq.cpp
	../tests/test_caeq

pcm-output-format-test: ../tests/test_pcm_output_format.cpp audio_backend.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_pcm_output_format ../tests/test_pcm_output_format.cpp
	../tests/test_pcm_output_format

clean:
	rm -f ../tests/test_drift_ctl ../tests/test_caeq ../tests/test_dither_toggle ../tests/test_pcm_output_format ../tests/test_dsp_reset_stream chronaura chronaura-cpu-bench chronaura_mc_engine chronaura_fake ../tests/test_runtime_interlock ../tests/test_clock_domain_guard ../tests/test_dsd_asrc_worstcase ../tests/test_scope_tap ../experiments/bench_dsd_block ../experiments/bench_caf_sse2 ../tests/test_dsd_modulators ../tests/test_direct_path ../tests/test_profile_ids ../tests/test_dsp ../tests/test_precision ../tests/test_biquad_stereo_sse2 ../tests/test_audio_backend_fake ../experiments/bench_biquad_sse2 ../experiments/bench_direct_path ../tests/test_dsd ../tests/test_dsd_stream ../tests/test_dsd_reference ../tests/test_dsd_pipeline ../tests/test_dsd_dop ../experiments/reference_profile_probe ../experiments/bench_dsd_stream ../experiments/dsd_signal_lab ../tests/test_cpu_step4 ../experiments/bench_halfband_compare ../experiments/bench_lookahead ../experiments/bench_dsd_pipeline_rt ../tests/test_modulator_regression_long ../tests/test_adaptive_stereo_sse2 ../experiments/bench_adaptive_stereo_sse2 ../tests/test_modulators_stereo_sse2 ../experiments/bench_modulators_stereo_sse2

# Motore DSD di riferimento offline: non richiede ALSA e non usa hardware.
dsd-test: ../tests/test_dsd.cpp dsd.hpp dsp.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd ../tests/test_dsd.cpp
	../tests/test_dsd ../filters/x8_lin_1024.caf

# Laboratorio NTF sperimentale: NON e' il modulatore DSD di produzione.
ntf-probe:
	$(CXX) -O3 -std=c++17 -Wall -Wextra -o ../experiments/dsd_ntf_probe ../experiments/dsd_ntf_probe.cpp

# ChronAura DSD-180 Lab: simulatore Look-Ahead/Pruned-Tree offline.
# Non fa parte del percorso audio e non e' collegato ad ALSA.
lookahead-lab:
	$(CXX) -O3 -std=c++17 -Wall -Wextra -o ../experiments/dsd_lookahead_lab ../experiments/dsd_lookahead_lab.cpp

dsd180-test:
	../tests/test_dsd_lookahead.sh

# FIR NTF sperimentale offline: non e' un encoder DSD di produzione.
fir-ntf-lab:
	$(CXX) -O3 -std=c++17 -Wall -Wextra -o ../experiments/dsd_fir_ntf_lab ../experiments/dsd_fir_ntf_lab.cpp

# Primitive DSD streaming: interpolatore a stato persistente + packing ALSA U32_BE.
dsd-stream-test: ../tests/test_dsd_stream.cpp dsd_stream.hpp dsd.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd_stream ../tests/test_dsd_stream.cpp
	../tests/test_dsd_stream

# Profilo di riferimento DSD256; attribuzione e licenza della derivazione sono in LICENSES/NOTICE.md.
dsd-reference-test: ../tests/test_dsd_reference.cpp dsd_reference_modulator.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd_reference ../tests/test_dsd_reference.cpp
	../tests/test_dsd_reference

reference-profile-probe: ../experiments/reference_profile_probe.cpp dsd_reference_modulator.hpp
	$(CXX) $(CXXFLAGS) -o ../experiments/reference_profile_probe ../experiments/reference_profile_probe.cpp

# Test end-to-end software della pipeline DSD256: interpolazione + profilo di riferimento + U32_BE.
dsd-pipeline-test: ../tests/test_dsd_pipeline.cpp dsd_stream.hpp dsd_reference_modulator.hpp dsd.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd_pipeline ../tests/test_dsd_pipeline.cpp
	../tests/test_dsd_pipeline

# Test DoP256 S32_LE (marker 0x05/0xFA) usato per il Topping E30 via USB.
dsd-dop-test: ../tests/test_dsd_dop.cpp dsd_stream.hpp dsd_reference_modulator.hpp dsd.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd_dop ../tests/test_dsd_dop.cpp
	../tests/test_dsd_dop

# Verifica DoP256 end-to-end software per profilo di riferimento e quattro candidati, x8/x16.
dsd-modulators-test: ../tests/test_dsd_modulators.cpp dsd_stream.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp mash32_core_reference.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_dsd_modulators ../tests/test_dsd_modulators.cpp
	../tests/test_dsd_modulators

# Benchmark del percorso DSD a blocchi VM42; nessun accesso ALSA.
DSD_BENCH_BLOCKS ?= 64
dsd-block-bench: ../experiments/bench_dsd_block.cpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp
	$(CXX) $(CXXFLAGS) -o ../experiments/bench_dsd_block ../experiments/bench_dsd_block.cpp
	../experiments/bench_dsd_block 4096 $(DSD_BENCH_BLOCKS)

# Bench confronto del dot8 CAF compilato dal compilatore vs kernel stereo SSE2.
bench-caf-sse2: ../experiments/bench_caf_sse2.cpp
	$(CXX) $(CXXFLAGS) -o ../experiments/bench_caf_sse2 ../experiments/bench_caf_sse2.cpp
	../experiments/bench_caf_sse2

# Suite prestazionale VM42: ISA, EQ stereo, CAF e modulatori DSD a blocchi lunghi.
vm42-dsp-bench: vm42-isa-test direct-path-bench biquad-sse2-bench bench-caf-sse2 dsd-block-bench dsd-pipeline-bench


# Banco segnali DSD256/DoP256 offline. Macro diagnostica solo per il laboratorio.
dsd-signal-lab: ../experiments/dsd_signal_lab.cpp dsd_stream.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp mash32_core_reference.hpp dsd.hpp
	$(CXX) $(CXXFLAGS) -DCHRONAURA_MASH32_ENABLE_DIAGNOSTICS -I. -o ../experiments/dsd_signal_lab ../experiments/dsd_signal_lab.cpp

# CPU Step 4: equivalenza bit-esatta lookahead, halfband stereo e bitstream DSD.
cpu-step4-test: ../tests/test_cpu_step4.cpp dsd_stream.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp mash32_core_reference.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_cpu_step4 ../tests/test_cpu_step4.cpp
	../tests/test_cpu_step4

# Benchmark integrato halfband + modulatore + packing DoP256 (include 5 profili; non include CAF/ASRC/ALSA).
dsd-pipeline-bench: ../experiments/bench_dsd_pipeline_rt.cpp dsd_stream.hpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp dsd_multistage32.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_dsd_pipeline_rt ../experiments/bench_dsd_pipeline_rt.cpp
	../experiments/bench_dsd_pipeline_rt

# Microbenchmark e verifica numerica del percorso halfband stereo SSE2.
halfband-stereo-bench: ../experiments/bench_halfband_compare.cpp dsd_stream.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_halfband_compare ../experiments/bench_halfband_compare.cpp
	../experiments/bench_halfband_compare

# Microbenchmark look-ahead peak ring.
lookahead-bench: ../experiments/bench_lookahead.cpp advanced_candidates_v1.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_lookahead ../experiments/bench_lookahead.cpp
	../experiments/bench_lookahead

# Extended block/scalar bitstream equivalence (200k stereo DSD clocks/profile).
dsd-modulators-extended-test: ../tests/test_modulator_regression_long.cpp dsd_modulator_profiles.hpp adaptive_stereo_sse2.hpp dsd_modulators_stereo_sse2.hpp profile_ids.hpp advanced_candidates_v1.hpp
	$(CXX) $(CXXFLAGS) -o ../tests/test_modulator_regression_long ../tests/test_modulator_regression_long.cpp
	../tests/test_modulator_regression_long

# Verifica bit-esatta e benchmark del percorso adattivo stereo SSE2 (lane L/R).
adaptive-stereo-sse2-test: ../tests/test_adaptive_stereo_sse2.cpp adaptive_stereo_sse2.hpp advanced_candidates_v1.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_adaptive_stereo_sse2 ../tests/test_adaptive_stereo_sse2.cpp
	../tests/test_adaptive_stereo_sse2

adaptive-stereo-sse2-bench: ../experiments/bench_adaptive_stereo_sse2.cpp adaptive_stereo_sse2.hpp advanced_candidates_v1.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_adaptive_stereo_sse2 ../experiments/bench_adaptive_stereo_sse2.cpp
	../experiments/bench_adaptive_stereo_sse2


# Verifica bit-esatta stereo SSE2 per profilo multistadio e feedback.
stereo-modulators-sse2-test: ../tests/test_modulators_stereo_sse2.cpp dsd_modulators_stereo_sse2.hpp dsd_modulator_profiles.hpp
	$(CXX) $(CXXFLAGS) -DCHRONAURA_MASH32_ENABLE_DIAGNOSTICS -I. -o ../tests/test_modulators_stereo_sse2 ../tests/test_modulators_stereo_sse2.cpp
	../tests/test_modulators_stereo_sse2

# Benchmark mediano scalare vs SSE2 stereo per i due candidati non adattivi.
stereo-modulators-sse2-bench: ../experiments/bench_modulators_stereo_sse2.cpp dsd_modulators_stereo_sse2.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../experiments/bench_modulators_stereo_sse2 ../experiments/bench_modulators_stereo_sse2.cpp
	../experiments/bench_modulators_stereo_sse2


# Regression: maximum DSP::max_out() block after ASRC drift, for all candidate modulators.
dsd-asrc-worstcase-test: ../tests/test_dsd_asrc_worstcase.cpp dsd_stream.hpp dsd_modulator_profiles.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_dsd_asrc_worstcase ../tests/test_dsd_asrc_worstcase.cpp
	../tests/test_dsd_asrc_worstcase

cpu-scheduler-test: ../tests/test_cpu_scheduler.cpp cpu_scheduler.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_cpu_scheduler ../tests/test_cpu_scheduler.cpp
	../tests/test_cpu_scheduler

# Slow clock-domain drift tracking vs high-frequency FIFO ripple (not physical jitter measurement).
drift-ctl-test: ../tests/test_drift_ctl.cpp dsp.hpp
	$(CXX) $(CXXFLAGS) -I. -o ../tests/test_drift_ctl ../tests/test_drift_ctl.cpp
	../tests/test_drift_ctl

.PHONY: all fake clean cpu-scheduler-test
