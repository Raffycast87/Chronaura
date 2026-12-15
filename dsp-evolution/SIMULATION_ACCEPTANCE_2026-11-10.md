# ChronAura 2.3.0 RC1 — verbale di accettazione software/virtuale

**Data delle prove aggiuntive:** 10 novembre 2026  
**Ambiente:** container Linux, compilatore g++ C++17, ALSA sostituita da backend fittizio, API Studio su loopback e rootfs temporanea per l'installer.  
**Obiettivo:** completare le verifiche riproducibili senza collegare VM42, X-Fi o DAC fisici.

## Esito sintetico

La validazione virtuale della RC è completata per i componenti coperti dai test disponibili: kernel DSP e modulatori, filtri CAF, framing DSD/DoP, API/GUI, backend ALSA fittizio, fault injection e installer isolato.

Questo non è un emulatore temporale del Celeron 2957U. I flag compilatore limitano le istruzioni al target x86-64/Haswell/SSE4.2 ma non riproducono frequenza, cache, latenza di memoria o scheduling del VM42. Le percentuali realtime e gli speedup qui sotto sono risultati dell'host virtuale e non vanno trasformati in specifiche del VM42.

## 1. Compilazione e test numerici

Compilazione dei test con:

```text
-march=x86-64 -mtune=haswell -msse4.2 -mno-avx -mno-avx2 -mno-fma
```

Esito PASS per: `vm42-isa-test`, build `fake`, ID profili/migrazione, riferimento DSD, streaming halfband, cinque modulatori x8/x16, confronto scalare/SSE2, regressione estesa, ring lookahead, pipeline DSD256, DoP256, precisione PCM S32, biquad stereo SSE2 e adapter ALSA fittizio.

Dettagli numerici principali:

- Halfband 31 tap: ripple passband 0,00000373 dB; massimo nella image band −133,10 dB.
- Halfband stereo SSE2: 320.000 coppie identiche al riferimento.
- Temporale 07 e Dinamico 05: 240.000 coppie stereo identiche ciascuno.
- Riferimento 05, Feedback 05 e Multistadio 32: 500.000 clock stereo identici ciascuno.
- Biquad SSE2 stereo: 2.000.000 coppie identiche, inclusi gli stati.
- Regressione estesa: 200.000 clock per ciascuno dei quattro candidati, x8/x16 e passaggio tra blocchi senza divergenze.
- Packing DoP256: marker alternati 0x05/0xFA, padding e payload verificati.

## 2. CAF x16 minimo-fase

`filters/x16_min_2048.caf` è stato verificato dal generatore e poi caricato nel DSP vero del ramo RC per un test a 1 kHz.

- 16 fasi × 128 tap = 2.048 coefficienti.
- Ripple calcolato 0–20 kHz: 0,00000 dB.
- Stopband da 24,1 kHz: picco −142,2 dB.
- Somme delle fasi: 0,999999993 … 1,000000009.
- Baricentro energetico: 0,160 ms.
- Test DSP: 1.048.576 campioni S32 prodotti; frequenza stimata 999,9481 Hz, uscita nominale 705.600 Hz, gain di test −6 dB.

Queste sono verifiche digitali sui coefficienti e sul renderer software; non sono misure analogiche all'uscita del DAC.

## 3. Motore fake ALSA: matrici complete

Il test end-to-end usa il binario reale `chronaura_fake` collegato all'header ALSA simulato, non una semplice funzione finta di conversione.

Matrice eseguita:

| Profilo | x8 lineare | x16 lineare | x16 minimo-fase |
|---|---:|---:|---:|
| Riferimento 05 | PASS | PASS | PASS |
| Temporale 07 | PASS | PASS | PASS |
| Dinamico 05 | PASS | PASS | PASS |
| Multistadio 32 | PASS | PASS | PASS |
| Feedback 05 | PASS | PASS | PASS |

La matrice è stata ripetuta con deriva simulata della cattura +100 ppm e del playback −100 ppm: 15/15 PASS anche in questo caso. Ogni esecuzione verifica l'uscita non vuota, payload non costante, marker/padding DoP validi, arresto pulito e zero xrun. I file di log riportano i frame effettivamente scritti.

## 4. Stress sintetico DSD256

Sono state eseguite 10 combinazioni (cinque profili × x8/x16) con una batteria comprendente: silenzio, DC positivo/negativo, toni a diversi livelli, 19/20 kHz, doppio tono, SMPTE, multitone 31 componenti, rumore bianco/rosa/marrone, triangolare, quadra, dente di sega, impulsi, burst e sweep logaritmico.

A −6 dB: 10/10 PASS, marker DoP validi e ampiezza fondamentale a 1 kHz entro ±0,001% secondo il report del laboratorio.

A 0 dB, la quadra full-scale porta intenzionalmente il quantizzatore oltre la soglia di sicurezza: la guardia di picco interviene in 10/10 casi. È un esito atteso della protezione, non un errore del test.

Endurance rumore: 10/10 combinazioni profilo × x8/x16 con rumore bianco, rosa e marrone; ritorno 0, marker DoP validi e nessun fault inatteso.

## 5. Fault injection del backend virtuale

I sottotest sono stati eseguiti separatamente, perché la singola esecuzione aggregata del runner ha superato il timeout disponibile durante la sequenza di riconnessione. I casi isolati sono passati:

- 6/6 enumerazioni schede: ID mancanti/generici, indici scambiati, webcam, scheda PCH e DAC assente.
- 5/5 controlli cambio porta USB e avvio sui percorsi riconosciuti.
- Hot-plug E30, replug con cambio indici, DAC occupato (`-EBUSY`), frequenza rifiutata, unplug (`-ENODEV`): PASS.
- Scritture parziali da 777 frame: PASS, zero xrun, SINAD 92,3 dB, salto massimo 1,0004× rispetto alla pendenza nominale.
- Overrun di cattura: 1 xrun contato e recuperato; stato finale running.
- Perdita lock simulata per 3,01 s: silenzio in uscita, zero xrun DAC, recupero con fade-in; salto massimo fuori dalla finestra muta 1,00×.

Il timeout del runner aggregato non viene etichettato come PASS: i test coinvolti sono stati eseguiti singolarmente e i risultati sono salvati nel log fault dedicato.

## 6. Benchmark SIMD host

I benchmark qui riportati sono microbenchmark comparativi sull'host, compilati con i flag Haswell senza AVX/FMA:

| Profilo | Scalare | SSE2 | Speedup |
|---|---:|---:|---:|
| Temporale 07 | 0,079883 s | 0,068951 s | 1,159× |
| Dinamico 05 | 0,075453 s | 0,065236 s | 1,157× |
| Feedback 05 | 0,003770 s | 0,002381 s | 1,583× |
| Multistadio 32 | 0,018420 s | 0,008270 s | 2,227× |

Microbenchmark isolato del modulatore: 52,03 ns/clock Temporale 07, 49,87 ns/clock Dinamico 05, 31,25 ns/clock Multistadio 32, 10,98 ns/clock Feedback 05.

La FIR manuale SSE2 è stata scartata: bit-identica ma più lenta di `dot8`, con rapporto candidato/riferimento 0,678× (1024 tap), 0,773× (2048) e 0,773× (4096). Il percorso FIR attivo resta `dot8`, già vettorizzato dal compilatore.

## 7. Studio, API e installazione isolata

- `studio/test_api.py`: PASS per health, versione, capability, stato offline, cinque profili, catalogo filtri, x16_min, staged config, migrazione alias, rifiuto profilo ritirato/sconosciuto, blocco apply live, HTML/CSS/JS e asset PWA.
- Installazione in rootfs temporanea con backend fake e comando `systemctl` sostituito da mock: PASS.
- `systemd-analyze verify` sulle due unità 2.3: exit 0.
- Installer colloca motore, cinque CAF, catalogo, profili e Studio sotto `/opt/chronaura-2.3` nella rootfs temporanea.
- Engine lasciato disabilitato; nessun servizio reale del container è stato avviato o modificato.
- API e test API eseguiti anche dalla copia installata: PASS.

## 8. Conclusione

**ChronAura 2.3.0 RC1 è accettata per la validazione software/virtuale.** Le installazioni preesistenti non sono state modificate. Non si dichiarano: prestazioni temporali garantite sul Celeron reale, lock USB/S/PDIF fisico, misure analogiche del DAC o risultato d'ascolto. Queste grandezze non sono deducibili da una simulazione software e non sono gate richiesti per chiudere questa fase virtuale.
