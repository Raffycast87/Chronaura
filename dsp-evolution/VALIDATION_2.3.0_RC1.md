# Validazione ChronAura 2.3.0 RC1

**Esito:** validazione software/virtuale completata. Nessuna scheda audio fisica o DAC è stata utilizzata.

La matrice dei test, i benchmark, i fault simulati, i limiti della simulazione e i log riproducibili sono documentati in `SIMULATION_ACCEPTANCE_2026-11-10.md` e `lab_results/2026-11-10_simulated_acceptance/`.

## Risultati principali

- Build C++17 con target Haswell/SSE4.2, AVX/AVX2/FMA disabilitati; engine compilato contro ALSA fittizia.
- Test DSP, DSD, DoP256, precisione, buffer, profili e SSE2 bit-identici superati.
- Cinque profili × tre filtri CAF = 15 combinazioni end-to-end su ALSA simulata; ripetizione con drift +100/−100 ppm: tutte PASS.
- Stress sintetico DSD256: 10/10 combinazioni a −6 dB; guardia picchi full-scale attivata come previsto in 10/10; rumore endurance 10/10.
- Fault injection (19 sottoprove) passata quando eseguita per scenario; test aggregato lungo superava il timeout del runner, quindi non è dichiarato PASS aggregato.
- Studio API, asset PWA e copia installata: PASS.
- Installer provato in rootfs temporanea con systemd mock; `systemd-analyze verify` exit 0.
- L’archivio di riferimento separato è stato verificato file per file e mantenuto immutato.

## Limite della prova virtuale

I flag ISA limitano le istruzioni generate ma non emulano la microarchitettura, le cache o la temporizzazione del Celeron 2957U. Gli speedup sono comparativi sull'host. La simulazione verifica logica, aritmetica, framing, fault handling e packaging; non misura jitter elettrico, lock fisico USB/S/PDIF, uscita analogica o percezione d'ascolto.

L'engine viene installato ma lasciato disabilitato dal setup. Studio è una base web/PWA per l'evoluzione desktop, non ancora una shell desktop completa. L'applicazione live della configurazione resta protetta (API 409) finché non sarà definito l'handoff atomico al confine del blocco.
