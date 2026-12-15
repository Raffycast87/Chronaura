# ChronAura 2.3.0 RC3

ChronAura è un motore audio Linux-first progettato come **datapath DSP software deterministico** su CPU x86. Il progetto adotta una filosofia “virtual hardware”: pipeline esplicita, buffer prevedibili, elaborazione numerica verificabile e un Control Plane separato dal thread audio.

> **Release candidate software.** I risultati di validazione software/virtuale riportati negli allegati appartengono alla workspace precedente alla RC3; la riconciliazione dell’identità non li ri-certifica. Le prove ISA storiche sono limitate a Haswell/SSE4.2; i benchmark sono riferiti all’host e non emulano i tempi del Celeron 2957U. Build nativa e qualifica hardware RC3 restano da eseguire.

## Architettura attuale

```text
Ingresso PCM / S/PDIF capture
        ↓
Ring buffer e gestione clock
        ↓
DSP PCM → FIR polifase CAF (×8 / ×16)
        ↓
Percorso PCM oppure interpolazione DSD
        ↓
Modulatore stereo 1-bit (SSE2)
        ↓
DoP / packing ALSA → DAC USB
```

Il thread audio non dipende dalla GUI. Studio usa un processo Python separato e una API locale per leggere capability, stato e telemetria e per salvare configurazioni in area *staged*.

## Profili DSD 2.3

| ID canonico | Etichetta Studio | Architettura |
|---|---|---|
| `ca.ref.05` | NoiseLoop-5 | noise shaper derivato CLANS, riferimento causale ordine 5 |
| `ca.temporal.07` | AccuMath | adattivo ordine 7, look-ahead |
| `ca.dynamic.05` | Kinetic Chaos | adattivo ordine 5, controllo dinamico |
| `ca.multistage.32` | Cascade Matrix | cascata multistadio + ricostruzione + quantizzatore 1-bit |
| `ca.feedback.05` | Velvet Analog | error feedback ordine 5 |

Tutti e cinque i percorsi runtime usano elaborazione stereo a due lane SSE2. I profili adattivi, multistadio e feedback sono stati confrontati con i rispettivi riferimenti scalari sui test indicati in `VALIDATION_2.3.0_RC1.md`. Il riferimento mantiene l'attribuzione LGPL richiesta in `LICENSES/NOTICE.md`; le etichette umane inviate da Studio/API vengono normalizzate verso gli ID interni, come specificato in `PROFILE_ID_COMPATIBILITY.md`.

Il precedente candidato adattivo d'ordine 5 è stato ritirato. Non è stato fuso arbitrariamente nel profilo temporale d'ordine 7.

## FIR CAF

Il catalogo è in `filters/catalog.json`. Per 44,1 kHz sono disponibili:

- `x16_lin_2048.caf` — 16×, 2048 tap, fase lineare.
- `x16_min_2048.caf` — 16×, 2048 tap, fase minima.
- `x8_lin_1024.caf`, `x8_lin_4096.caf`, `x8_min_1024.caf`.

`x16_min_2048.caf` è stato aggiunto in questo ramo e verificato dal generatore: ripple 0–20 kHz 0,00000 dB, stopband −142,2 dB a partire da 24,1 kHz, somma delle fasi fra 0,999999993 e 1,000000009. Ritardo energetico calcolato dal catalogo: 0,160 ms. Le misure sono digitali/sintetiche, non misure analogiche al DAC.

La FIR polifase centrale mantiene il kernel `dot8` già vettorizzato dal compilatore. Un kernel stereo SSE2 scritto manualmente è stato misurato più lento (circa 0,64–0,76× rispetto al kernel attuale) e non viene promosso.

## SIMD e target CPU

Target VM42: Celeron 2957U Haswell, 2 core / 2 thread, 1,40 GHz. Compilazione conservativa:

```text
-march=x86-64 -mtune=haswell -msse4.2 -mno-avx -mno-avx2 -mno-fma
```

Nessuna dipendenza da AVX/AVX2/FMA o GPU. Gli esiti benchmark sono ottenuti sull’host di sviluppo. Consultare `SIMD_ROADMAP.md`, `SIMULATION_ACCEPTANCE_2026-11-10.md` e `lab_results/2026-11-10_simulated_acceptance/` per la batteria sintetica x8/x16.

## Build e test software

Dipendenze build live: C++17, `g++` e header di sviluppo ALSA (`alsa/asoundlib.h`).

```bash
cd src
make vm42-isa-test
make fake
make dsd-reference-test dsd-stream-test dsd-modulators-test
make adaptive-stereo-sse2-test stereo-modulators-sse2-test
make dsd-modulators-extended-test cpu-step4-test
make dsd-pipeline-test dsd-dop-test precision-test biquad-sse2-test
```

La build live `make all` richiede `libasound2-dev`; per l’accettazione virtuale è stato compilato ed eseguito `make fake` contro l’header ALSA simulato e sono stati verificati adapter, negoziazione, trasferimenti e guasti.

## ChronAura Studio 2.3

La nuova GUI è in `../studio/`. È un'applicazione web locale modulare (HTML, CSS e JavaScript separati), installabile come PWA e già collegata a una Control API locale. L'installazione della PWA non equivale al deployment del prodotto su Volumio: la candidata RC3 è **NO-GO**, e `scripts/install-rc.sh` è intenzionalmente disabilitato. Per i gate e la sequenza necessaria a produrre una build installabile, vedere `../docs/virtual-dac-lab/TEST_MATRIX_AND_RELEASE_GATES_IT.md`.

```bash
cd ../studio
./run_studio.sh
```

Aprire `http://127.0.0.1:8073`. La GUI legge stato/telemetria/capability reali quando il motore pubblica il file JSON 2.3; altrimenti mostra chiaramente engine non collegato e dati non disponibili. Le modifiche staged non sono applicate automaticamente. `apply`, `start` e `stop` sono esposti tramite API e richiedono il control helper root autorizzato; l'avvio è inoltre soggetto ai safety interlock e i comandi Engine sono rifiutati mentre Sandbox o Virtual DAC Lab Worker sono attivi. I controlli live supportati dal motore vengono applicati al confine del blocco; modifiche che richiedono una riapertura del backend richiedono invece arresto/applicazione/riavvio.

Il servizio è vincolato a loopback. Per accesso remoto usare un tunnel SSH; non esporre la API direttamente in LAN senza autenticazione e TLS.

Studio è la base dell'interfaccia desktop futura, non un desktop environment completo: shell nativa, window manager, launcher e gestione sessione sono fasi successive.

## Virtual DAC Lab

Il Virtual DAC Lab è ora in `../studio/virtual_dac_lab/`: servizio autonomo loopback-only, consigliato sulla workstation di controllo e non sul VM42. Progetta candidati CAF ×4/×8/×16, specifiche NTF e stimoli RAW TPDF/rectangular; esporta CAF verificati con report e SHA-256. I candidati non modificano i cataloghi runtime; la promozione resta manuale. Le specifiche modulatori JSON non sono codice eseguibile.

## Integrità e provenienza

- `PROFILE_ID_COMPATIBILITY.md`: contratto degli ID canonici e delle etichette/alias accettati da Studio/API.
- `LICENSES/NOTICE.md`: attribuzione e licenze di componenti derivati.
- `PACKAGE_VERSION.json` nella root: identità unificata della release RC3 e provenienza delle linee sorgente.

## Direct Path — sviluppo precedente

Il percorso Direct PCM S16_LE stereo è implementato nel DSP come bypass sample-preserving, ma il runtime lo avvia solo con evidenza attendibile di clock condiviso. L'adapter ALSA corrente non fornisce tale qualifica e quindi il percorso reale termina in fail-closed (exit 78); i campi `direct_eq` e `direct_asrc` vengono conservati ma ignorati. Il kernel ASRC è verificato separatamente come primitiva, non è integrato nel percorso Direct runtime. Il monitor FIFO è passivo e non dimostra sincronizzazione fisica. Vedere `../studio/README_STUDIO.md` e `../docs/ALSA_NATIVE_QUALIFICATION_IT.md`.


### Signal Path Analyzer
- Abilitare soltanto su richiesta: `analyzer_mode = off` (default) oppure `scope`.
- In `scope` il tap copia ogni 32 blocchi i campioni S16_LE dopo il ring buffer/pre-DSP e i campioni post-DSP/pre-ALSA.
- Coda SPSC di quattro snapshot; in caso di saturazione si scarta la diagnostica, mai il blocco audio.
- Analisi/serializzazione/file I/O avvengono nel worker SCHED_OTHER sul CPU configurato (`cpu_control`, default 0).
- DoP256 non viene reso come PCM. Il residual resta non disponibile finché non è implementato l'allineamento temporale.
- Il pinning CPU è configurazione per thread, non isolamento IRQ/kernel; va misurato sul VM42.


## Separazione ricerca / produzione e controlli A/B

Il runtime carica coefficienti CAF prevalidati e kernel C++ compilati; non esegue la progettazione FIR o la ricerca NTF nel thread real-time. Studio offre A/B live per EQ, gain, TPDF e filtri con stesso oversampling. ×4 è al momento supportato solo nel Virtual DAC Lab: non è qualificato nel catalogo runtime/negoziazione ALSA. Il TPDF runtime è generato per campione dal PRNG del DSP ed è applicato una sola volta nella quantizzazione PCM finale dopo EQ, FIR/CAF, ASRC e gain. Supporta precisioni valide di 16/24/32 bit e contenitori S16_LE, S24_3LE packed o S32_LE compatibili; S24_3LE dipende dalla negoziazione del dispositivo. È escluso da Direct e PCM→DSD: non è un denoiser e non modifica il ramo DSD. I `.raw` Lab sono stimoli offline separati.


## Perimetro candidato RC3

La candidata RC3 corrente è limitata allo stereo. Decodifica multicanale, Channel Matrix, Digital Crossover, LFE/Bass Management e routing multi-dispositivo sono rinviati alle fasi successive del piano RC3. See `../docs/virtual-dac-lab/TEST_MATRIX_AND_RELEASE_GATES_IT.md` for clock-domain, buffering, ASRC, reconstruction and dither release gates.


## Livello di sviluppo clock-domain

This source tree includes the Revision L fail-closed clock-domain interlock and stricter numeric configuration validation. It is a development candidate only; see `REV_L_IMPLEMENTATION_STATUS_IT.md`.


### Runtime profile trust gate (Revision Q)

The Engine accepts factory CAF files only from `trusted_filter_root`. Imported CAF components outside that read-only factory directory require a `runtime-approval/` bundle containing a canonical manifest, Ed25519 signature and publisher-key fingerprint. The Engine verifies the signature, artifact SHA-256 and size, runtime qualification state, Hardware Target fingerprint and required ISA before loading the CAF (startup and control-thread hot-swap). The callback thread never performs cryptography or filesystem access.

Build dependency: OpenSSL Crypto development files (`libssl-dev` on Debian/Volumio). Configure `component_public_key` to a root-owned pinned Ed25519 public key. Studio stages `component_target_fingerprint` only after local hardware qualification. Missing key/fingerprint or any mismatch fails closed for imported profiles.
