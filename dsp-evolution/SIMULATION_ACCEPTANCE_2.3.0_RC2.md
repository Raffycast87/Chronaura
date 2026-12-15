# Report storico di validazione software — workspace precedente alla RC3

Data: 10 novembre 2026.

> Report storico della candidata precedente alla RC3. I risultati qui registrati non costituiscono qualifica della release RC3.


## Modifiche RC2

- Implementato Direct PCM S16_LE stereo nel motore, bypass reale e verifica del formato/clock negoziato.
- Aggiunte opzioni Direct EQ, ASRC e monitor passivo clock-domain.
- ASRC Direct precalcola la tabella a init; il rapporto si aggiorna senza generazione coefficienti nel thread real-time.
- Studio espone stato sample-integrity/clock-integrity e ppm stimati.
- Aggiunti benchmark PGO+LTO sperimentale con digest bit-identici e strumenti ABX per preparazione manifest cieco e analisi Holm-Bonferroni.
- Corretto il testo della capacità del buffer ALSA, che non va confusa con la latenza effettiva della coda DAC.
- Aggiunti protocollo ABX e procedura benchmark fisica VM42.

## Test finali osservati

| Area | Esito |
|---|---|
| ISA x86-64/SSE2/SSE4.2, AVX/AVX2/FMA disabilitati | PASS |
| IDs profili e migrazione legacy | PASS |
| Backend ALSA simulato / RAII e negoziazione | PASS |
| Biquad stereo SSE2, 2 milioni di coppie, stato e output bit-identici | PASS |
| Precisione PCM e CAF x8 | PASS |
| Half-band 31 tap, ripple 0,00000373 dB, immagini max −133,10 dB | PASS |
| Smoke DSD64/128/256/512, pipeline, DoP marker/padding | PASS |
| 5 profili × x8/x16, block invariance | PASS |
| Regressione DSD lunga 200.000 clock e test SSE2/scalare 240k/500k | PASS |
| Direct unit: S16 byte-exact, EQ, ASRC 128 tap, monitor drift +100 ppm | PASS |
| Direct fake ALSA: bypass, EQ, ASRC ±500 ppm | PASS |
| Direct fake ALSA clock monitor, telemetria e stop pulito | PASS (test isolato) |
| Direct mismatch negoziato 44.101 vs 44.100 Hz rifiutato prima dell’audio | PASS |
| Studio JS syntax, Python compile e API tests | PASS |
| PGO+LTO pilot, profilo GCC consumato e digest DSD identici 10/10 | PASS (host-local, breve) |
| ABX preparer: marker DoP, manifest anonimo e key separata; analyzer binomiale/Holm | PASS (preparazione/analisi soltanto) |

Una prima esecuzione aggregata era stata interrotta dal timeout durante il sottotest monitor. Dopo l’isolamento del problema di durata, la suite aggregata `make direct-engine-fake-test` è stata rilanciata integralmente ed è terminata con PASS per bypass, EQ, ASRC, monitor e rifiuto del mismatch. Il run interrotto resta escluso dal conteggio.

## Limiti aperti

- `make all` contro ALSA reale non è stato completato: nell'ambiente manca `alsa/asoundlib.h` (`libasound2-dev`). Il target `fake` è compilato e testato.
- Nessuna temporizzazione sul Celeron 2957U fisico; il benchmark corrente è su AMD EPYC 9V74 cloud.
- Nessun test fisico SB X-Fi HD/SB1240 → USB Topping E30, nessuna misura analogica, nessun ABX ascoltato.
- Direct bit-perfect attuale copre S16_LE stereo, non ogni formato PCM.
- DoP256 deve essere verificato sul DAC fisico prima dell'ABX.

## Perimetro installazione

Durante questo report non è stato eseguito alcun installer sul target VM42.


## Revision B — Analyzer e core (test aggiuntivi)

| Area | Esito |
|---|---|
| SPSC scope queue, overflow/drop e producer non bloccante | PASS |
| Analyzer Direct S16: input/output bit-identici, 256 frame | PASS |
| Analyzer FIR ×8: input S16 256 frame, output S32 2048 frame | PASS |
| Analyzer DoP256: metadato trasporto, nessuna waveform PCM inventata | PASS |
| Studio API Analyzer (OFF/SCOPE, controllo e snapshot) | PASS |
| Python bytecode, JS syntax e cataloghi JSON | PASS |
| Studio systemd service unit syntax (`systemd-analyze verify`) | PASS |

La telemetria CPU descrive le affinità configurate (`configured_not_runtime_verified`), non certifica l'affinità effettiva. Il motore assegna per default capture a CPU0, DSP a CPU1 e control a CPU0; l'Analyzer gira nel worker SCHED_OTHER. La unit Studio include `CPUAffinity=0`. IRQ, RCU e kernel worker non sono isolati.

### Caveat prestazionale aggiornato

Un fresh retest della matrice DSD fake-ALSA con drift sintetico +100/−100 ppm ha superato 11 combinazioni; `ca.temporal.07` + `x16_min_2048.caf` ha poi generato uno stallo di circa 39,5 ms e un xrun, interrompendo il batch. La ripetizione isolata di 2,2 s dello stesso caso ha prodotto 8 xruns. In un controllo senza drift iniettato sono emersi altri stalli sporadici non riproducibili in modo deterministico. Il container è cgroup-limited a 2 CPU equivalenti e throttled: questi risultati non possono essere convertiti in una previsione per il Celeron, ma impediscono di dichiarare chiusa la qualifica real-time DSD.

La build RC2 Revision B è un pacchetto di laboratorio software: nessuna build ALSA reale (`alsa/asoundlib.h` assente), nessun test fisico VM42, nessun test hardware X-Fi HD → E30.

## Revision C — controlli aggiuntivi e timing

| Area | Esito |
|---|---|
| Reset diretto ramo IIR fast quando entrambe le lane sono inattive | PASS bit-identico |
| Look-ahead indice 16-bit / wrap e finestra 16.934 | PASS, 1,5M campioni rispetto al riferimento modulo |
| `push_prevalidated` dopo `valid_pair` | PASS nella regressione adattiva lunga |
| DoP pre-sizing, scrittura contigua e buffer pre-riservato | PASS: marker, padding, digest e continuità |
| Timing JSON per DSP / DSD+DoP / ALSA write | PASS schema e campi testati in fake ALSA |
| Studio labels modulatori, alias legacy e filtri FIR | PASS test catalogo/API e rendering hooks |
| Studio JS syntax / API | PASS |

La misura `compute_deadline_misses` considera il solo calcolo DSP PCM + encoder DSD/DoP contro la durata del blocco PCM in ingresso. Il tempo `alsa_write` viene misurato a parte perché in ALSA blocking-mode può includere attesa normale per la coda/periodo hardware: non va sommato ingenuamente al costo CPU del calcolo.

I confronti temporali A/B sul container non sono riproducibili abbastanza da certificare un guadagno: il cgroup è limitato a due CPU equivalenti e il tempo per il medesimo binario varia sensibilmente tra esecuzioni. La revisione non attribuisce quindi una percentuale di speedup affidabile e non dichiara risolti gli XRUN. Il test non è stato effettuato sul Celeron VM42.


## Revision C — verifica finale nomenclatura e hot path

La mappatura ID→nome umano è ora comune a status JSON e log del motore; Studio mantiene la risoluzione dal catalogo con fallback al nome runtime. Test C++ e test API coprono i nomi canonici NoiseLoop-5, AccuMath, Kinetic Chaos, Cascade Matrix, Velvet Analog e la normalizzazione degli alias. Gli ID interni restano invariati.

Le ottimizzazioni conservate sono: reset del ramo fast adattivo quando entrambe le lane sono inattive; indici `uint16_t` nella deque look-ahead con finestra vincolata a meno di 2^15; ingresso `push_prevalidated` dopo validazione esplicita; packing DoP per blocco con dimensionamento anticipato e buffer riservato. Il tentativo di vettorializzare envelope/peak e la sostituzione divisione/reciproco sono stati scartati: il primo non ha dato vantaggio robusto, la seconda ha rotto l'equivalenza bitstream.

Tutte le equivalenze numeriche coperte dai test citati restano PASS. Il benchmark host comparativo rimane INCONCLUSIVE per throttling/variabilità del container; nessun guadagno temporale percentuale è dichiarato e il comportamento XRUN resta da qualificare su hardware reale.
