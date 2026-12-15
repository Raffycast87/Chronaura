# ChronAura Studio — architettura RC3

## Separazione dei piani

**Control Plane:** GUI Base/Advanced, API versionata, configurazione staged, profili, inventario ALSA/USB read-only e telemetria. In questa candidata RC3 il servizio locale usa loopback; un eventuale accesso LAN richiede configurazione TLS/autenticazione e non è qualificato. Le API non aprono endpoint PCM.

**Audio Data Plane:** ALSA, acquisizione/uscita, clock manager, ring buffer, FIR, ASRC, modulazione e packing. Il loop realtime non deve effettuare allocazione/deallocazione dinamica, I/O di file/rete, lock del Control Plane o analisi grafica.

## Pipeline DSP RC3

La catena PCM DSP implementata è `Capture → ring buffer SPSC → EQ → FIR/CAF → ASRC opzionale → gain/headroom → dither PCM opzionale → quantizzatore PCM → packing PCM → playback`. L'EQ lavora al sample rate d'ingresso e precede il FIR. Il dither agisce una sola volta, nel quantizzatore PCM finale, quando il percorso riduce la precisione; Direct Strict e PCM→DSD non attraversano questo quantizzatore.

Il percorso PCM→DSD è `Capture → ring buffer SPSC → EQ → FIR/CAF → ASRC opzionale → gain/headroom → interpolazione half-band → modulatore 1-bit → packing DoP → playback`. Il percorso DSD non usa il dither PCM. Direct Bypass conserva il ring buffer per il trasferimento ma copia i campioni senza EQ/FIR/ASRC/gain/quantizzazione/dither/modulazione.

Le modalità PCM sono `off`, `tpdf`, `hp_tpdf`, `tpdf_ns1`, `tpdf_ns2`, `hp_tpdf_ns1` e `hp_tpdf_ns2`. TPDF è il riferimento flat: somma di due variabili uniformi indipendenti per canale, supporto ±1 LSB. HP-TPDF è la prima differenza tra due campioni TPDF consecutivi, normalizzata per mantenere la varianza della reference. NS1 e NS2 sono error-feedback di primo e secondo ordine; tutte le combinazioni HP/NS sono **sperimentali**. Il quantizzatore stereo usa conversione SSE2 `CVTPD2DQ` con rounding nearest-even imposto per blocco; SSE2 è il baseline, senza dipendenza SSE4.1/AVX. I test offline usano seed espliciti; il runtime genera seed locali. Nessun profilo Shibata è incluso perché non è stato qualificato un set di coefficienti stabile.

Il denoiser Ephraim-Malah log-MMSE con STFT 2048/75% overlap è implementato soltanto nel modulo `studio/virtual_dsp_sandbox.py`: usa un profilo di rumore noise-only esplicito, decision-directed a-priori SNR, smoothing tempo/frequenza e protezione transitori. È un prototipo offline, con latenza teorica di una finestra (46.44 ms a 44.1 kHz), e non è integrato nel thread realtime C++. Nessuna NR viene attivata automaticamente nel runtime.

Nel runtime Engine la Noise Reduction indipendente resta `NOT_IMPLEMENTED`. Il prototipo log-MMSE è esclusivamente offline Sandbox e non altera la catena runtime. TPDF e Noise Shaping non sono Noise Reduction. CAEQ1 supporta fino a 12 sezioni biquad dei tipi Peaking, High-pass e High-shelf; l'editor manuale opera offline nel Virtual DAC Lab e produce candidati `runtime_eligible=false`. La selezione/importazione/qualifica resta separata: nessun candidato Lab diventa automaticamente eseguibile nel runtime.

La Sandbox simula configurazione e stato senza aprire ALSA o produrre un flusso audio fisico. Un endpoint virtuale, una curva analitica o un test fake non attestano clock, latenza, jitter o risposta analogica.

## Diagnostica e dati

Ogni campo distingue configurato, negoziato, misurato, stimato e non disponibile. Il benchmark CPU diagnostico gira in processo separato a priorità minima; non apre ALSA e non certifica XRUN, IRQ o riproduzione prolungata.

L'Analyzer copia snapshot soltanto quando richiesto; analisi e rendering restano fuori dal thread audio. Il residual resta non disponibile finché non è implementato l'allineamento per contatori di campioni, FIFO, conversione di rate e latenza FIR.

## Thread placement

Il motore pianifica all'avvio i thread Capture, DSP e Control in base alle CPU consentite e alla topologia rilevabile. Su due core fisici, Capture e l'intera pipeline DSP/output restano insieme sul secondo core; Control è pianificato sul primo. Il DSP stateful rimane seriale e i kernel SIMD stereo non sono thread L/R.

Lo status runtime separa CPU pianificata, affinity effettiva e policy/priorità osservabile. L'affinità è una preferenza per i thread del processo: non equivale a `isolcpus`, cpuset/cgroup, isolamento IRQ, RCU o routing del controller USB. L'Engine non sposta Studio, servizi, kernel worker o IRQ e non modifica parametri persistenti di boot. La distribuzione effettiva del sistema va verificata sul kernel del dispositivo durante il collaudo.

## Stato di qualifica

I test software verificano logica UI/API/broker; non sostituiscono la build nativa ALSA, la prova browser su Windows, il reboot sul VM42, la prova con periferiche reali, il monitoraggio XRUN e la sessione prolungata sul dispositivo.
