# ChronAura – stress test DSD256 con segnali standard

## Metodo

- Ingresso audio sintetico: 44,1 kHz S16_LE quantizzato; ogni segmento 0.030 s, guardia 0.005 s.
- Guadagni DSP applicati dopo il CAF e prima dell'encoder: +0.0 dB (il default ChronAura è -6 dB).
- Due catene effettive: CAF lineare x8 (352,8 kHz) + halfband x32; CAF lineare x16 (705,6 kHz) + halfband x16.
- Uscita effettiva: 11,2896 MHz, 1 bit per canale, DoP256 S32_LE (marker e padding verificati).
- Profili: temporale 07, dinamico 05, multistadio 32 e feedback 05 (ID canonici).
- Segnali: silenzio, DC ±0,1, sinusoidi a -60/-20/-6 dBFS, 19/20 kHz, CCIF 19+20 kHz, SMPTE 60 Hz+7 kHz, multitone 31 componenti, rumore bianco/rosa/marrone limitato a 20 kHz, triangolare/quadra/dente di sega band-limited, treno impulsi, burst 10 kHz, sweep logaritmico e prove di picco a 0 dBFS.
- Il file CAF è applicato in polyphase in float64; il motore DSD di ChronAura esegue poi il proprio halfband, modulatore e packing DoP.
- Non è stata usata ALSA né alcuna periferica fisica. Il tempo include process_block + scrittura del DoP su file; è un throughput software, non una misura Celeron.

## Risultati per combinazione

| Profilo | Upsampling | Esito | Tempo / audio | Fattore RT | max quantizer-v | Note |
|---|---:|---|---:|---:|---:|---|
| ca.ref.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.209 s / 0.734 s | 0.285x | 1.60384 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.temporal.07 | 8x | +0.0 dB | GUARDIA PICCHI | 0.570 s / 0.734 s | 0.776x | 1.67995 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.dynamic.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.534 s / 0.734 s | 0.727x | 1.59885 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.multistage.32 | 8x | +0.0 dB | GUARDIA PICCHI | 0.399 s / 0.734 s | 0.543x | 0.654731 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.feedback.05 | 8x | +0.0 dB | GUARDIA PICCHI | 0.222 s / 0.734 s | 0.302x | 0.386025 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.ref.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.210 s / 0.736 s | 0.286x | 1.60883 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.temporal.07 | 16x | +0.0 dB | GUARDIA PICCHI | 0.576 s / 0.736 s | 0.783x | 1.65324 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.dynamic.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.552 s / 0.736 s | 0.751x | 1.60735 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.multistage.32 | 16x | +0.0 dB | GUARDIA PICCHI | 0.438 s / 0.736 s | 0.595x | 0.65599 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |
| ca.feedback.05 | 16x | +0.0 dB | GUARDIA PICCHI | 0.256 s / 0.736 s | 0.347x | 0.386483 | arresto previsto durante quadra 0 dBFS; dati precedenti analizzati |

## Indicatori spettrali e di livello

| Profilo | Rate | Gain | DSD silence HF/IB | Errore ampiezza 1 kHz (-6 dBFS sorgente) | Errore DC +0,10 |
|---|---:|---:|---:|---:|---:|
| ca.ref.05 | 8x | +0.0 dB | 185.314 dB | -0.000% | 0.000 |
| ca.temporal.07 | 8x | +0.0 dB | 184.857 dB | 0.000% | 0.000 |
| ca.dynamic.05 | 8x | +0.0 dB | 184.857 dB | 0.000% | 0.000 |
| ca.multistage.32 | 8x | +0.0 dB | 144.620 dB | 0.000% | 0.000 |
| ca.feedback.05 | 8x | +0.0 dB | 177.948 dB | -0.000% | 0.000 |
| ca.ref.05 | 16x | +0.0 dB | 185.309 dB | -0.001% | 0.000 |
| ca.temporal.07 | 16x | +0.0 dB | 184.470 dB | 0.001% | 0.000 |
| ca.dynamic.05 | 16x | +0.0 dB | 184.470 dB | -0.001% | 0.000 |
| ca.multistage.32 | 16x | +0.0 dB | 145.446 dB | -0.001% | 0.000 |
| ca.feedback.05 | 16x | +0.0 dB | 172.937 dB | -0.001% | 0.000 |

## Limiti di interpretazione

1. I segnali testano i cinque modulatori candidati su entrambe le catene x8/x16. I profili non sono dichiarati equivalenti: i valori assoluti di rumore dipendono dalla rispettiva NTF e dalla sequenza 1-bit.
2. La colonna max quantizer-v è l'escursione massima osservata dell'ingresso del quantizzatore quando il profilo espone la diagnostica; per il profilo multistadio è raccolta con la macro diagnostica attiva solo in questo eseguibile di laboratorio.
3. Il test 0 dBFS quadra è deliberatamente una prova limite. Un arresto in quel tratto segnala il bisogno di headroom/true-peak prima dell'encoder, non necessariamente un difetto con segnale musicale correttamente attenuato.
4. I dati temporali di questo host non predicono direttamente il VM42. Per stimare la fattibilità reale servono i medesimi test compilati e misurati sul Celeron 2957U; fino ad allora si può soltanto fare una previsione basata su throughput e ISA.
5. La suite non è ancora una certificazione di rumore audio pesato, THD+N o IMD con filtro di ricostruzione analogico. Le metriche spettrali qui mostrate sono PSD del bitstream e servono soprattutto a individuare instabilità/idle tones e distribuzione del noise shaping.

## Combinazioni che hanno avuto fault non attesi

Nessun fault non atteso rilevato.
