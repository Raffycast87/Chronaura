# ChronAura – stress test DSD256 con segnali standard

## Metodo

- Ingresso audio sintetico: 44,1 kHz S16_LE quantizzato; ogni segmento 0.050 s, guardia 0.005 s.
- Guadagni DSP applicati dopo il CAF e prima dell'encoder: -6.0 dB, +0.0 dB (il default ChronAura è -6 dB).
- Due catene effettive: CAF lineare x8 (352,8 kHz) + halfband x32; CAF lineare x16 (705,6 kHz) + halfband x16.
- Uscita effettiva: 11,2896 MHz, 1 bit per canale, DoP256 S32_LE (marker e padding verificati).
- Profili: temporale 07, dinamico 05, multistadio 32 e feedback 05 (ID canonici).
- Segnali: silenzio, DC ±0,1, sinusoidi a -60/-20/-6 dBFS, 19/20 kHz, CCIF 19+20 kHz, SMPTE 60 Hz+7 kHz, multitone 31 componenti, rumore bianco/rosa/marrone limitato a 20 kHz, triangolare/quadra/dente di sega band-limited, treno impulsi, burst 10 kHz, sweep logaritmico e prove di picco a 0 dBFS.
- Il file CAF è applicato in polyphase in float64; il motore DSD di ChronAura esegue poi il proprio halfband, modulatore e packing DoP.
- Non è stata usata ALSA né alcuna periferica fisica. Il tempo include process_block + scrittura del DoP su file; è un throughput software, non una misura Celeron.

## Risultati per combinazione

| Profilo | Upsampling | Esito | Tempo / audio | Fattore RT | max quantizer-v | Note |
|---|---:|---|---:|---:|---:|---|
| ca.ref.05 | 8x | -6.0 dB | PASS | 0.354 s / 1.205 s | 0.293x | 1.4142 | DoP marker OK |
| ca.temporal.07 | 8x | -6.0 dB | PASS | 0.856 s / 1.205 s | 0.711x | 1.6637 | DoP marker OK |
| ca.dynamic.05 | 8x | -6.0 dB | PASS | 0.821 s / 1.205 s | 0.682x | 1.5191 | DoP marker OK |
| ca.multistage.32 | 8x | -6.0 dB | PASS | 0.717 s / 1.205 s | 0.595x | 0.57963 | DoP marker OK |
| ca.feedback.05 | 8x | -6.0 dB | PASS | 0.321 s / 1.205 s | 0.266x | 0.32596 | DoP marker OK |
| ca.ref.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.343 s / 1.155 s | 0.297x | 1.60933 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.temporal.07 | 8x | +0.0 dB | GUARDIA PICCHI | 0.971 s / 1.155 s | 0.841x | 1.66364 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.dynamic.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.864 s / 1.155 s | 0.748x | 1.61968 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.multistage.32 | 8x | +0.0 dB | GUARDIA PICCHI | 0.697 s / 1.155 s | 0.603x | 0.653688 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.feedback.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.330 s / 1.155 s | 0.285x | 0.386228 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.ref.05 | 16x | -6.0 dB | PASS | 0.347 s / 1.205 s | 0.288x | 1.4145 | DoP marker OK |
| ca.temporal.07 | 16x | -6.0 dB | PASS | 1.000 s / 1.205 s | 0.830x | 1.6709 | DoP marker OK |
| ca.dynamic.05 | 16x | -6.0 dB | PASS | 0.845 s / 1.205 s | 0.702x | 1.5236 | DoP marker OK |
| ca.multistage.32 | 16x | -6.0 dB | PASS | 0.744 s / 1.205 s | 0.617x | 0.5785 | DoP marker OK |
| ca.feedback.05 | 16x | -6.0 dB | PASS | 0.339 s / 1.205 s | 0.281x | 0.3239 | DoP marker OK |
| ca.ref.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.344 s / 1.155 s | 0.298x | 1.6084 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.temporal.07 | 16x | +0.0 dB | GUARDIA PICCHI | 0.846 s / 1.155 s | 0.732x | 1.66796 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.dynamic.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.809 s / 1.155 s | 0.701x | 1.60026 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.multistage.32 | 16x | +0.0 dB | GUARDIA PICCHI | 0.638 s / 1.155 s | 0.553x | 0.654009 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.feedback.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.306 s / 1.155 s | 0.265x | 0.387044 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |

## Indicatori spettrali e di livello

| Profilo | Rate | Gain | DSD silence HF/IB | Errore ampiezza 1 kHz (-6 dBFS sorgente) | Errore DC +0,10 |
|---|---:|---:|---:|---:|---:|
| ca.ref.05 | 8x | -6.0 dB | 185.001 dB | 0.000% | 0.000 |
| ca.temporal.07 | 8x | -6.0 dB | 185.030 dB | -0.000% | 0.000 |
| ca.dynamic.05 | 8x | -6.0 dB | 185.030 dB | 0.000% | 0.000 |
| ca.multistage.32 | 8x | -6.0 dB | 146.169 dB | 0.000% | 0.000 |
| ca.feedback.05 | 8x | -6.0 dB | 175.212 dB | -0.000% | 0.000 |
| ca.ref.05 | 8x | +0.0 dB | 184.391 dB | -0.000% | 0.000 |
| ca.temporal.07 | 8x | +0.0 dB | 184.167 dB | -0.000% | 0.000 |
| ca.dynamic.05 | 8x | +0.0 dB | 184.167 dB | -0.000% | 0.000 |
| ca.multistage.32 | 8x | +0.0 dB | 145.085 dB | 0.000% | 0.000 |
| ca.feedback.05 | 8x | +0.0 dB | 174.832 dB | -0.000% | 0.000 |
| ca.ref.05 | 16x | -6.0 dB | 184.860 dB | 0.001% | 0.000 |
| ca.temporal.07 | 16x | -6.0 dB | 184.916 dB | 0.001% | 0.000 |
| ca.dynamic.05 | 16x | -6.0 dB | 184.916 dB | 0.001% | 0.000 |
| ca.multistage.32 | 16x | -6.0 dB | 144.904 dB | 0.001% | 0.000 |
| ca.feedback.05 | 16x | -6.0 dB | 175.763 dB | -0.001% | 0.000 |
| ca.ref.05 | 16x | +0.0 dB | 185.212 dB | -0.000% | 0.000 |
| ca.temporal.07 | 16x | +0.0 dB | 185.031 dB | 0.000% | 0.000 |
| ca.dynamic.05 | 16x | +0.0 dB | 185.031 dB | 0.000% | 0.000 |
| ca.multistage.32 | 16x | +0.0 dB | 147.708 dB | -0.000% | -0.000 |
| ca.feedback.05 | 16x | +0.0 dB | 174.403 dB | -0.000% | 0.000 |

## Limiti di interpretazione

1. I segnali testano i cinque modulatori candidati su entrambe le catene x8/x16. I profili non sono dichiarati equivalenti: i valori assoluti di rumore dipendono dalla rispettiva NTF e dalla sequenza 1-bit.
2. La colonna max quantizer-v è l'escursione massima osservata dell'ingresso del quantizzatore quando il profilo espone la diagnostica; per il profilo multistadio è raccolta con la macro diagnostica attiva solo in questo eseguibile di laboratorio.
3. Il test 0 dBFS quadra è deliberatamente una prova limite. Un arresto in quel tratto segnala il bisogno di headroom/true-peak prima dell'encoder, non necessariamente un difetto con segnale musicale correttamente attenuato.
4. I dati temporali di questo host non predicono direttamente il VM42. Per stimare la fattibilità reale servono i medesimi test compilati e misurati sul Celeron 2957U; fino ad allora si può soltanto fare una previsione basata su throughput e ISA.
5. La suite non è ancora una certificazione di rumore audio pesato, THD+N o IMD con filtro di ricostruzione analogico. Le metriche spettrali qui mostrate sono PSD del bitstream e servono soprattutto a individuare instabilità/idle tones e distribuzione del noise shaping.

## Combinazioni che hanno avuto fault non attesi

Nessun fault non atteso rilevato.
