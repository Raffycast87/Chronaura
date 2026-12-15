# Changes — ChronAura 2.3.0 RC3

## RC2
- Direct PCM S16_LE stereo byte-preserving integrato nel motore, con validazione della negoziazione ALSA.
- Direct EQ, ASRC a coefficienti precalcolati e monitor passivo drift FIFO con ppm in telemetria.
- Studio aggiornata per sample integrity e clock integrity.
- Benchmark Direct/DSD, protocollo ABX e guida di calibrazione fisica VM42.
- Latenza effettiva distinta dalla capacità massima del buffer ALSA.

## RC2 Revision B
- Signal Path Analyzer SCOPE con tap PCM pre-DSP/post-DSP, coda SPSC statica e worker non-RT.
- DoP256 etichettato come trasporto: nessuna waveform PCM inventata; residual ancora disabilitato finché non esiste un allineamento campione corretto.
- Thread placement configurato cattura CPU0 / DSP CPU1 / control CPU0; Studio service CPU0. Stato pubblicato come configurato, non certificato su hardware.
- UI Audio Lab per campioni reali e pagina Sistema con affinità configurate.
- Regressione fake ALSA Direct, FIR S32 e DoP256 + API Analyzer.

## RC1

- Nuova nomenclatura runtime `ca.*` e migrazione legacy isolata.
- Cinque profili DSD con percorso stereo SSE2; test bit-esatti estesi.
- Ottimizzazione SSE2 dei controlli numerici e della gestione degli stati.
- Nuovo FIR CAF `x16_min_2048.caf` e catalogo aggiornato.
- Conservato il kernel FIR `dot8` che batte il candidato manuale.
- Studio 2.3: GUI modulare, PWA shell, API locale e configurazioni staged.
- Build live ALSA e certificazione fisica VM42 restano gate aperti.


## RC2 Revision E DEBUG
- Installer isolato con preflight VM42, build ALSA obbligatoria, opzioni engine/Lab e backup della precedente directory 2.3.
- Corretto ownership/gruppo della configurazione per consentire a Studio non privilegiato di leggerla.
- Incluso il Virtual DAC Lab nel prefisso installato e aggiunta unità offline loopback opzionale a CPUAffinity 0 / Nice 10.
- Disinstallazione estesa; configurazioni e workspace persistenti conservati.
- Nessuna modifica al datapath DSP della Revision D; nessuna qualifica hardware implicita.


## RC2 Revision F Integrated DEBUG

- Collegato EQ Designer Lab al formato CAEQ e al caricamento runtime via `EqChain::load_caeq`.
- Aggiunto Component Manager CAF/CAEQ con verifica di contenuto, hash, percorsi, identità e symlink.
- Aggiunto bridge ZIP workstation→Studio senza esecuzione di codice caricato; selezione staged FIR/EQ.
- Aggiunto Hardware Advisor e Safety preflight basati su dati host e rate runtime effettivamente negoziati.
- Aggiunto broker root-owned a comandi fissi per start/stop/apply-staged e guard engine-active/Direct+DSD.
- Studio UI ora propone i CAEQ importati anche nel Direct EQ e dichiara che la modalità non è bit-perfect.
- Corretto il sandbox systemd per directory persistenti e commit atomico protetto della configurazione.
- Rafforzato il parsing C++ CAEQ (versione/sample-rate obbligatori, numeri senza trailing text).
- Aggiunti test upload CAF/CAEQ, test broker, test CAEQ C++ e regression runner Revision F.
- Conservati i limiti aperti: Direct S16 stereo only, no DSD Native, modulator specs-only nel Lab, no hardware qualification.


## RC2 Revision G HARDENED DEBUG

- Corretto il limite di preallocazione DoP256 per i blocchi massimi prodotti dall'ASRC (`B_MAX*L+64`), con test worst-case su tutti e cinque i profili a x8/x16.
- Ring overflow: stop controllato anziché proseguire dopo perdita campioni.
- ALSA write zero-progress: attesa limitata e fault esplicito per PCM S16/S32 e DoP.
- Inventario read-only I2C/I2S/ASoC/AES3/IEC958 in preflight e Hardware Advisor; nessuna scansione I2C né scrittura registri.
- GUI Hardware Advisor mostra evidenze dei trasporti; installer include il probe.


## 2.3.0 RC2 Revision H — XRUN recovery hardening

- Do not replay partially submitted PCM/DoP blocks after playback XRUN.
- Reset complete FIR/EQ/ASRC/DSD stream state and re-enter silent prebuffer.
- Capture XRUN publishes a discontinuity epoch; stale ring frames are discarded before DSP resumes.
- Fake ALSA fault-injection tests cover PCM playback, DoP256 playback and capture recovery.


## Revision L development overlay

This source tree includes the Revision L fail-closed clock-domain interlock and stricter numeric configuration validation. It is a development candidate only; see `REV_L_IMPLEMENTATION_STATUS_IT.md`.


## ChronAura 2.3.0 RC3 — riconciliazione pacchetto

Questa release candidate consolida le linee di sviluppo precedenti sotto un'unica identità di pacchetto `2.3.0-rc3`. Le intestazioni RC1/RC2 e le lettere di revisione che precedono questa sezione sono cronologia tecnica, non identificativi della release corrente. La riconciliazione dell'identità non costituisce una nuova qualifica della build nativa o dell'hardware target.
