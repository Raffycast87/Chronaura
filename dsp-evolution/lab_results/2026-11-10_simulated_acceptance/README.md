# Risultati virtuali — 10 novembre 2026

Questa directory contiene i report JSON e i log riproducibili dell'accettazione software/virtuale.

- `DSD256_signal_stress_minus6dB.*`: 10 combinazioni profilo × oversampling con batteria di segnali sintetici.
- `DSD256_fullscale_guard.*`: 10 prove full-scale dove la protezione di picco è attesa.
- `DSD256_noise_endurance.json`: 10 combinazioni con rumore bianco, rosa e marrone.
- `fake_ALSA_15_profiles_filters*.log`: 15 combinazioni profilo × CAF, con e senza drift artificiale opposto.
- `SIMD_microbenchmarks.log`, `DSD_block_benchmark.log`: confronti sull'host, non misure Celeron.
- `fault_scenarios_individual.log`: fault injection per scenari separati. La suite aggregata ha superato il timeout del runner; gli scenari sono stati completati e passati singolarmente.
- `installation_rootfs_simulation.log`: installazione in rootfs temporanea e validazione systemd mock.

Non sono inclusi dump PCM grezzi temporanei né file di grandi dimensioni non necessari alla riproducibilità.
