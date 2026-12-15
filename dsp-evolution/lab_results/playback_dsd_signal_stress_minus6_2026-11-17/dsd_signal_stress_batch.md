# ChronAura – stress test DSD256 con segnali standard

## Metodo

- Ingresso audio sintetico: 44,1 kHz S16_LE quantizzato; ogni segmento 0.120 s, guardia 0.010 s.
- Guadagni DSP applicati dopo il CAF e prima dell'encoder: -6.0 dB (il default ChronAura è -6 dB).
- Due catene effettive: CAF lineare x8 (352,8 kHz) + halfband x32; CAF lineare x16 (705,6 kHz) + halfband x16.
- Uscita effettiva: 11,2896 MHz, 1 bit per canale, DoP256 S32_LE (marker e padding verificati).
- Profili: temporale 07, dinamico 05, multistadio 32 e feedback 05 (ID canonici).
- Segnali: silenzio, DC ±0,1, sinusoidi a -60/-20/-6 dBFS, 19/20 kHz, CCIF 19+20 kHz, SMPTE 60 Hz+7 kHz, multitone 31 componenti, rumore bianco/rosa/marrone limitato a 20 kHz, triangolare/quadra/dente di sega band-limited, treno impulsi, burst 10 kHz, sweep logaritmico e prove di picco a 0 dBFS.
- Il file CAF è applicato in polyphase in float64; il motore DSD di ChronAura esegue poi il proprio halfband, modulatore e packing DoP.
- Non è stata usata ALSA né alcuna periferica fisica. Il tempo include process_block + scrittura del DoP su file; è un throughput software, non una misura Celeron.

## Risultati per combinazione

| Profilo | Upsampling | Esito | Tempo / audio | Fattore RT | max quantizer-v | Note |
|---|---:|---|---:|---:|---:|---|
| ca.ref.05 | 8x | -6.0 dB | PASS | 0.873 s / 2.850 s | 0.306x | 1.4216 | DoP marker OK |
| ca.temporal.07 | 8x | -6.0 dB | PASS | 2.162 s / 2.850 s | 0.759x | 1.6814 | DoP marker OK |
| ca.dynamic.05 | 8x | -6.0 dB | PASS | 2.010 s / 2.850 s | 0.705x | 1.5201 | DoP marker OK |
| ca.multistage.32 | 8x | -6.0 dB | PASS | 1.598 s / 2.850 s | 0.561x | 0.57881 | DoP marker OK |
| ca.feedback.05 | 8x | -6.0 dB | PASS | 0.789 s / 2.850 s | 0.277x | 0.32394 | DoP marker OK |
| ca.ref.05 | 16x | -6.0 dB | PASS | 0.761 s / 2.850 s | 0.267x | 1.4186 | DoP marker OK |
| ca.temporal.07 | 16x | -6.0 dB | PASS | 2.086 s / 2.850 s | 0.732x | 1.6587 | DoP marker OK |
| ca.dynamic.05 | 16x | -6.0 dB | PASS | 2.057 s / 2.850 s | 0.722x | 1.521 | DoP marker OK |
| ca.multistage.32 | 16x | -6.0 dB | PASS | 1.601 s / 2.850 s | 0.562x | 0.58138 | DoP marker OK |
| ca.feedback.05 | 16x | -6.0 dB | PASS | 0.785 s / 2.850 s | 0.275x | 0.32391 | DoP marker OK |

## Indicatori spettrali e di livello

| Profilo | Rate | Gain | DSD silence HF/IB | Errore ampiezza 1 kHz (-6 dBFS sorgente) | Errore DC +0,10 |
|---|---:|---:|---:|---:|---:|
| ca.ref.05 | 8x | -6.0 dB | 182.699 dB | 0.000% | 0.000 |
| ca.temporal.07 | 8x | -6.0 dB | 181.586 dB | 0.000% | 0.000 |
| ca.dynamic.05 | 8x | -6.0 dB | 181.586 dB | 0.000% | 0.000 |
| ca.multistage.32 | 8x | -6.0 dB | 144.340 dB | 0.000% | 0.000 |
| ca.feedback.05 | 8x | -6.0 dB | 176.036 dB | 0.000% | 0.000 |
| ca.ref.05 | 16x | -6.0 dB | 183.076 dB | 0.000% | 0.000 |
| ca.temporal.07 | 16x | -6.0 dB | 181.456 dB | -0.001% | 0.000 |
| ca.dynamic.05 | 16x | -6.0 dB | 181.456 dB | 0.000% | 0.000 |
| ca.multistage.32 | 16x | -6.0 dB | 144.663 dB | 0.000% | 0.000 |
| ca.feedback.05 | 16x | -6.0 dB | 178.930 dB | -0.000% | 0.000 |

## Limiti di interpretazione

1. I segnali testano i cinque modulatori candidati su entrambe le catene x8/x16. I profili non sono dichiarati equivalenti: i valori assoluti di rumore dipendono dalla rispettiva NTF e dalla sequenza 1-bit.
2. La colonna max quantizer-v è l'escursione massima osservata dell'ingresso del quantizzatore quando il profilo espone la diagnostica; per il profilo multistadio è raccolta con la macro diagnostica attiva solo in questo eseguibile di laboratorio.
3. Il test 0 dBFS quadra è deliberatamente una prova limite. Un arresto in quel tratto segnala il bisogno di headroom/true-peak prima dell'encoder, non necessariamente un difetto con segnale musicale correttamente attenuato.
4. I dati temporali di questo host non predicono direttamente il VM42. Per stimare la fattibilità reale servono i medesimi test compilati e misurati sul Celeron 2957U; fino ad allora si può soltanto fare una previsione basata su throughput e ISA.
5. La suite non è ancora una certificazione di rumore audio pesato, THD+N o IMD con filtro di ricostruzione analogico. Le metriche spettrali qui mostrate sono PSD del bitstream e servono soprattutto a individuare instabilità/idle tones e distribuzione del noise shaping.

## Combinazioni che hanno avuto fault non attesi

Nessun fault non atteso rilevato.
