# Stato SIMD — ChronAura 2.3.0 RC1

## Target software e vincoli ISA

Il profilo di compilazione è costruito per il target Haswell del VM42, con due thread logici come vincolo di progetto. Le prove sono eseguite in un container Linux con ALSA simulata; il flag ISA limita il codice generato, ma non emula le latenze/cache o la frequenza del Celeron.

```text
-march=x86-64 -mtune=haswell -msse4.2 -mno-avx -mno-avx2 -mno-fma
```

Non sono usati AVX, AVX2, FMA o GPU.

## Percorsi SIMD e correttezza

| Stadio | Implementazione | Verifica virtuale |
|---|---|---|
| FIR CAF polifase | `dot8`, SSE2 generato dal compilatore | mantiene il kernel più rapido; candidato manuale bit-identico ma più lento |
| Halfband 2× stereo | due lane L/R SSE2 | 320.000 coppie bit-identiche |
| Riferimento 05 | percorso stereo SSE2 | 500.000 clock stereo bit-identici |
| Temporale 07 | adattivo ordine 7, due lane SSE2 | 240.000 coppie bit-identiche |
| Dinamico 05 | adattivo ordine 5, due lane SSE2 | 240.000 coppie bit-identiche |
| Multistadio 32 | stadi multistadio/ricostruzione/quantizzatore stereo SSE2 | 500.000 clock stereo bit-identici |
| Feedback 05 | error feedback stereo SSE2 | 500.000 clock stereo bit-identici |
| Biquad stereo | SSE2 | 2.000.000 coppie bit-identiche, inclusi gli stati |

Un precedente ordine aritmetico nel percorso stereo di riferimento divergeva dopo circa 222 mila clock. Il kernel corrente è stato riallineato al riferimento scalare e supera 500 mila clock stereo consecutivi.

## Microbenchmark SIMD host — ripetizione RC1

Compilazione Haswell/SSE4.2 senza AVX/FMA. I tempi sono quelli del container/host di sviluppo:

| Profilo | Scalare | SSE2 | Speedup |
|---|---:|---:|---:|
| Temporale 07 | 0,079883 s | 0,068951 s | 1,159× |
| Dinamico 05 | 0,075453 s | 0,065236 s | 1,157× |
| Feedback 05 | 0,003770 s | 0,002381 s | 1,583× |
| Multistadio 32 | 0,018420 s | 0,008270 s | 2,227× |

Microbenchmark DSD per clock, encoder/modulatore isolato: Temporale 07 52,03 ns; Dinamico 05 49,87 ns; Multistadio 32 31,25 ns; Feedback 05 10,98 ns. Questi numeri non comprendono l'intera pipeline audio.

## FIR: decisione misurata

La FIR polifase corrente `dot8` rimane il percorso runtime. Candidato manuale SSE2 stereo, bit-identico ma più lento:

| Tap per fase | `dot8` riferimento | SSE2 manuale | Rapporto candidato/riferimento |
|---:|---:|---:|---:|
| 1024 | 3,203 ms | 4,723 ms | 0,678× |
| 2048 | 7,045 ms | 9,119 ms | 0,773× |
| 4096 | 14,058 ms | 18,181 ms | 0,773× |

Un rapporto inferiore a 1 significa che il candidato è più lento. Il percorso manuale non viene integrato.

## Validazione virtuale completata

- Cinque profili DSD × tre CAF (x8 lineare, x16 lineare, x16 minimo-fase): 15 combinazioni end-to-end su ALSA fittizia; ripetute con deriva simulata +100 ppm in cattura e −100 ppm in uscita. Tutte con marker/padding DoP validi e zero xrun.
- Batteria segnali sintetici: 10 combinazioni profilo × x8/x16 a −6 dB, tutte PASS; guardia di picco a 0 dBFS attivata intenzionalmente su 10/10 prove full-scale.
- Rumore bianco/rosa/marrone: 10 combinazioni profilo × x8/x16, marker validi.
- Guasti simulati: enumerazione schede, cambio indici/porte USB, E30 assente/hot-plug/replug, busy, rate rifiutata, scollegamento, scritture parziali, overrun cattura, perdita lock/recupero. I casi sono stati eseguiti separatamente; l'esecuzione aggregata del runner ha superato il suo timeout, ma i casi rimanenti sono stati isolati e verificati singolarmente.
- Installazione simulata in rootfs temporanea, systemd mock e `systemd-analyze verify`: PASS. Nessun servizio o file del sistema host è stato modificato.
- API Studio e copia installata: PASS.

Il report completo è `SIMULATION_ACCEPTANCE_2026-11-10.md`; i JSON e i log riproducibili sono in `lab_results/2026-11-10_simulated_acceptance/`.

## Limite interpretativo

Questa RC è verificata a livello software/virtuale. L'host non è un'emulazione temporale fedele del Celeron 2957U: i fattori realtime e gli speedup sono comparativi sull'host, non una promessa di CPU o realtime sul dispositivo. Una simulazione non può misurare jitter elettrico S/PDIF, enumerazione USB fisica, analog output del DAC o percezione d'ascolto; tali misure non fanno parte dell'accettazione virtuale richiesta per questa fase.
