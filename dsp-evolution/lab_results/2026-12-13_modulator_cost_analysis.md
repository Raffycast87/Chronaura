# Costo di calcolo dei 5 modulatori DSD256 candidati — analisi 13-12-2026

Ambito: **solo i 5 profili già previsti** (`ca.ref.05`, `ca.feedback.05`,
`ca.dynamic.05`, `ca.temporal.07`, `ca.multistage.32`). Nessun nuovo profilo.
Costo espresso come (a) conteggio analitico operazioni/clock modulatore
(11.2896 MHz, stereo) dal sorgente C++; (b) fattore realtime misurato su VM42
(Celeron 2957U SSE2, 12-12-2026, `vm42_dsd_cpu_qualification_latest.json`,
include halfband+modulatore+packing DoP, **non** FIR/EQ/ASRC/ALSA); (c)
traduzione in ms/blocco 256 frame @44.1 kHz (budget 5.805 ms) e quota di core.
Runtime: `ca.ref.05` scalare per canale (`DsdReferenceModulator`, SoX sdm.c);
gli altri 4 stereo SSE2. Nessun toolchain C++ locale (verificato: niente
g++/clang++/cl/WSL) → nessun micro-benchmark locale possibile in questo blocco.

## 1. Conteggio analitico per clock (per canale, scalare)

| Profilo | Struttura per clock | M | A | C/guardie | Totale ~ | Costo dominante |
|---|---|---|---|---|---|---|
| `ca.ref.05` | ordine 5 state-space: 1×(1M+2A)+3×(1M+2A)+1×(2A)+somma v (5M+4A) | 9 | 13 | ~6 (finite/|v|, scan stato 5) | **~28** | swap array stati + scan diagnostico di stato a ogni campione |
| `ca.feedback.05` | `IirErrorFeedback<5>` DF2T: 5 stadi × (2M+2A) + v=x+w | 10 | 11 | ~4 (validazione vettoriale fusa) | **~25** | ricorrenza pura, nessun lookahead/blend |
| `ca.dynamic.05` | 2 rami EFB5 (fast+safe) 2×21 + blend (2M+2A) + envelope cascade 4 stadi + peak cascade 4 stadi + 3 smoothstep con **divisioni vere** | ~38 | ~40 | ~10 | **~88** | **3 divisioni double/clock** (~15-30 cicli cad. su Haswell) + doppia ricorrenza + 8 stadi smoothing |
| `ca.temporal.07` | come dynamic, fast ordine 7: rami (7+5 stadi) ~54 flop + blend/cascade/smoothstep/divisioni identici | ~48 | ~48 | ~10 | **~106** | divisioni + ordine superiore |
| `ca.multistage.32` | MASH A (3M+5A) + B (2M+3A) + cancellazione (6M+5A) + 3 biquad (15M+12A) + finale 6 sezioni (6M+13A) + riduzione max (~25 max/cmp) | ~46 | ~38 | ~25 | **~109** | 3 quantizzatori + 3 biquad + riduzione di guardia su 25 valori/clock; nessuna divisione |

Stereo SSE2: L/R in un vettore `__m128d` → costo vettoriale/clock stereo ≈
metà del costo scalare per canale, tranne residuo scalare degli adattivi
(λ, hold, statistiche) e scan diagnostico del ref scalare.


## 2. Fattori realtime misurati VM42 (Celeron 2957U @1.40 GHz)

Fonte: `vm42_dsd_cpu_qualification_latest.json` (status `VM42_CPU_BUDGET_FAIL`,
budget ≤0.85× di un core). Fattore = tempo calcolo / durata audio; >1 = non realtime.

| Profilo | @352800 Hz | @705600 Hz | Quota 1 core @705600 | ms/blocco 256f@44.1k* |
|---|---|---|---|---|
| `ca.feedback.05` | 1.0186× | **0.7842×** | **78.4%** | ≈ **4.55 ms** (offline; in-stream misurato 6.45 ms ⇒ overhead loop/packing ~+1.9 ms) |
| `ca.ref.05` | 1.0518× | 0.8960× | 89.6% | ≈ **5.20 ms** |
| `ca.multistage.32` | 1.9262× | 1.6894× | 168.9% **>core** | ≈ **9.81 ms** |
| `ca.dynamic.05` | 2.7499× | 2.5041× | 250.4% **>core** | ≈ **14.54 ms** |
| `ca.temporal.07` | 2.9667× | 2.7344× | 273.4% **>core** | ≈ **15.87 ms** |

\* ms/blocco = 5.805 ms × fattore (sezione DSD/DoP: halfband+modulatore+packing).
Bench isolato VM42 (250k frame stereo, mediana 5, solo modulatore): feedback
scalare 0.011944 s vs SSE2 0.010756 s (**1.11×**); multistage scalare 0.056805 s
vs SSE2 0.029168 s (**1.95×**).

## 3. Perché il conteggio non basta: catena seriale + divisioni

1. **Dipendenza seriale:** la ricorrenza per clock è una catena (latenza
   ≈2M+2A per stadio × ordine); non è parallelizzabile. A 11.2896 MHz stereo
   il budget è ~118 ns/clock (~165 cicli @1.40 GHz): conta la profondità della
   catena, non il totale flop.
2. **Divisioni degli adattivi:** dynamic/temporal fanno 3 divisioni double/
   clock (normalizzazioni λ/peak/hard), **non** sostituite da reciproci per
   scelta documentata nel sorgente (romperebbero l'uguaglianza ±1 ulp delle
   regressioni). Costano 2.5-2.7× il feedback pur avendo solo ~3.5-4× i flop.
3. **Lookahead 16934 clock** (dynamic/temporal): deque monotono O(1)
   ammortizzato (~10 op/clock/canale) + 1.5 ms di latenza compensata.

## 4. Conclusione operativa (nessun nuovo modulatore)

- `ca.feedback.05`: unico profilo entro budget sul target a 705600 Hz
  (0.784× < 0.85×), ma in-stream 6.45 ms > 5.805 ms ⇒ il deficit DSP-02 sta
  nell'overhead loop/packing della sezione encode, non nella scelta del profilo.
- `ca.ref.05` (0.896×): vicino, ma scalare e con stati interni grandi
  (max ~3.6e3 nei soak, trip 1e4) → riferimento offline.
- `ca.multistage.32` (1.689×), `ca.dynamic.05` (2.504×), `ca.temporal.07`
  (2.734×): **non realtime-sostenibili su Celeron 2957U** a nessun rate
  misurato (a 352800 Hz i fattori sono peggiori). Candidati di laboratorio.
- Path Direct 1:1 @44100/88200/176400 Hz: costo per clock modulatore
  **identico** (output sempre 11.2896 MHz); cambia solo la cascata halfband
  a monte, da misurare separatamente.

## Evidenze e limiti

Sorgenti: `dsp-evolution/src/{dsd_modulator_profiles.hpp,
dsd_modulators_stereo_sse2.hpp, adaptive_stereo_sse2.hpp,
advanced_candidates_v1.hpp, dsd_multistage32.hpp, mash32_core_reference.hpp,
dsd_reference_modulator.hpp, profile_ids.hpp}`. Misure: `vm42_dsd_cpu_`
`qualification_latest.json`. Nessun benchmark eseguito in questo blocco
(nessun toolchain locale); conteggio riproducibile dal sorgente, calibrazione
sui fattori VM42 registrati. Stato Ledger invariato (`IMPLEMENTATO`); nessuna
modifica a codice runtime.

## 5. SSE4.1/SSE4.2 — cosa può e cosa non può abbassare (13-12-2026, sessione successiva)

Sì, in parte. La VM42 (Celeron 2957U) ha SSE4.2 confermato nel report, ma vedi
il vincolo ISA: oggi il target è compilato **SSE2 baseline** (`-mno-sse4.1` in
`chronaura_dsp_core`). SSE4.1 accelera solo le sezioni **non ricorsive** o a
lanes indipendenti; le ricorrenze seriali dei modulatori e le 3 divisioni
`double` degli adattivi non possono beneficiare di SSE4.x senza cambiare i
numeri (e rompere le regressioni bit-identiche ±1 ulp).

### 5.1 Interventi a equivalenza numerica garantita (implementati, SSE4.1-gated)

1. **Halfband stereo** (`Halfband2xStereoStream::process`, `dsd_stream.hpp`):
   coefficienti pre-broadcast in vettori allineati (`CoeffVec` statico per tap:
   una load invece di `_mm_set1_pd` ricostruito per campione) e modulo
   `HISTORY=16` sostituito da maschera `& 15` (potenza di due,
   `static_assert`). Stesso ordine di accumulo (coppie j=0..7, left-to-right),
   nessuna FMA: **bit-identico** allo scalare, verificabile con
   `test_cpu_step4.cpp` (halfband stereo vs due cascate scalari, 320k coppie;
   ora collegato come `cpu_step4_sse41_bit_exact` solo con
   `-DCHRONAURA_ENABLE_SSE41_DSD=ON`). Costo halfband già misurato su VM42:
   2.9 ms → 1.55 ms/blocco (DSP-05, versione breadth-first); l'SSE4.1 aggiunge
   broadcast/maschera sul percorso breadth-first esistente.
2. **Packing DoP dei candidati** (`pack_candidate_block`, `dsd_stream.hpp`):
   una passata vettoriale `_mm_max_epu8` valida l'intero blocco (max bit ≤ 1),
   poi le parole da 16 bit sono assemblate in registri e scritte direttamente
   con `append_le_sample`, invece di un `push_pair_into` per clock con branch
   per-bit e guardia scalare ripetuta. Stesso stream di byte, stessa condizione
   di fault (`bit DSD non binario` / `buffer DoP sottodimensionato`). Guardia
   al call-site: percorso vettoriale solo se `bits_==0` (nessuna parola parziale
   residua); altrimenti fallback scalare invariato.
3. **Build opt-in** (`CMakeLists.txt`): `CHRONAURA_ENABLE_SSE41_DSD=OFF` di
   default. ON → `-msse4.1` su `chronaura_bench_dsd_pipeline_rt`, sul test di
   equivalenza SSE4.1 e su `chronaura_engine`; il core portabile resta
   `-march=x86-64 -msse2 -mno-sse4.1`. Alzare il floor ISA del binario Engine
   è una decisione di policy separata: il binario spedito resta SSE2-safe
   finché il bench VM42 con flag ON non misura il guadagno e la sincronia
   locale↔remoto non è registrata nel Ledger.

### 5.2 Cosa SSE4.1/4.2 NON può fare (limiti strutturali)

- **Ricorrenza seriale del modulatore**: ogni clock dipende dallo stato
  precedente (`cur/next`, `prev_y_`); non esiste parallelismo intra-clock da
  vettorizzare tranne le 2 lane L/R già usate in SSE2. Il guadagno possibile è
  solo sulle guardie (già vettoriali) e sulla gestione segno — marginale.
- **3 divisioni `double`/clock degli adattivi** (`dynamic`, `temporal`):
  sostituirle con reciproci o moltiplicazioni rompe l'uguaglianza ±1 ulp delle
  regressioni (digest canonici in `test_cpu_step4`, `test_modulator_regression_long`).
  SSE4.2 non offre una divisione vettoriale più veloce per `double`. **Non
  implementato** in questo blocco: richiederebbe una riscrittura lane-stereo
  degli adattivi con prova di equivalenza bit-a-bit su VM42 prima di qualsiasi
  promozione.
- **Lookahead 16934 clock** degli adattivi: costo di memoria/latenza, non
  riducibile con SIMD.

### 5.3 Atteso (da misurare su VM42, non dichiarato verificato)

Su `ca.feedback.05` @705600 Hz (0.7842× offline, 6.45 ms in-stream vs budget
5.805 ms): il recupero plausibile sta in halfband + packing + validazione
(gap ~1.9 ms/blocco), **non** nel costo del modulatore stesso. Le quote dei
profili pesanti (1.69×–2.73×) restano dominate da ricorrenza + divisioni:
SSE4.1 non le riporta entro budget. Misura richiesta: rieseguire
`bench_dsd_pipeline_rt` con `CHRONAURA_ENABLE_SSE41_DSD=ON` vs OFF su VM42;
i digest dei 5 profili devono coincidere tra le due build (prova di
equivalenza) e i fattori RT devono scendere solo sulle componenti non
ricorsive.

## 6. Revisione SSE2 fabric (13-12-2026, direttiva utente)

Direttiva: SSE2 è il floor obbligatorio (`check_vm42_isa.sh` vieta SSE4.x/AVX/FMA
nel binario spedito) e il core va trattato come un **FPGA dedicato**: stato fisso
preallocato, pipeline clock-by-clock, niente copie/branch nel loop caldo,
coefficienti come costanti. Tutte le ottimizzazioni della sezione DSD sono ora
**SSE2 pure e sempre attive** (i percorsi prima gated SSE4.1 non ne avevano
bisogno: maschera potenza-di-due, load pre-broadcast, `pmaxub` e `movemaskpd`
sono istruzioni SSE2):

1. **Halfband**: shift-register circolare con maschera `& 15` + tabella tap
   pre-broadcast nel costruttore (niente `_mm_set1_pd` per campione, niente `%`).
2. **Uscita split cascata** (`process_any_split`): i clock atterrano direttamente
   nei buffer deinterleave L/R dei modulatori; eliminata la copia intermedia
   `hi_buf_` + deinterleave per campione nel path candidati.
3. **Packing a parole** (`pack_candidate_block`): guardia vettoriale su tutto il
   blocco + scrittura diretta frame completi; fallback scalare solo con parola
   residua.
4. **Guardia ingresso** (`validate_input_block`): test fuso finite+range per
   frame stereo via maschere SSE2; stessa condizione/messaggio di fault.
5. **Gate permanente**: `cpu_step4_sse2_bit_exact` sempre attivo (halfband vs
   scalare, split vs interleaved @8 stadi, guardie encoder, digest canonici).
   `CHRONAURA_ENABLE_SSE41_DSD` resta solo esperimento codegen bench/test e
   **non** va applicato a `chronaura_engine` (WARNING in CMake; conflitto con
   `check_vm42_isa.sh`).

Resta fuori portata SIMD (limiti strutturali, invariati): ricorrenza seriale
per-clock, 3 divisioni `double` degli adattivi, lookahead 16934 clock. La
misura resta VM42-only: rieseguire `bench_dsd_pipeline_rt` nella baseline
SSE2 e confrontare RT/digest con le quote storiche della sezione 2.
