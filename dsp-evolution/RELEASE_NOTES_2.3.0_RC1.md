# ChronAura 2.3.0 RC1 — Release Notes

## DSP

- Consolidati cinque profili runtime con ID canonici `ca.*` e nomenclatura descrittiva neutra.
- Rimosso il profilo adattivo ordine 5 dalla selezione; la configurazione ordine 7 rimane il solo profilo temporale adattivo.
- Aggiunto percorso stereo SSE2 per feedback e multistadio; verificato e integrato solo dopo confronto bit-identico con le istanze scalari.
- Riallineato l'ordine aritmetico del percorso stereo del profilo di riferimento al riferimento scalare; il test dedicato copre 500.000 clock stereo.
- Ottimizzate le verifiche di finitezza/stato nei kernel SSE2 con confronti vettoriali, senza cambiare le decisioni 1-bit nei test.
- Aggiunto `x16_min_2048.caf`, 16 fasi ×128 tap, al catalogo e al selettore Studio.
- Mantenuto il kernel FIR `dot8` attuale: il candidato manuale SSE2 ha perso nei benchmark.

## Studio

- Prima GUI ChronAura Studio con navigazione Workspace/Research e tre densità Simple/Audiophile/Technical.
- Separati HTML, CSS e JavaScript in asset dedicati; service worker/PWA shell predisposta.
- Implementata Control API locale v1 per health, capability discovery, status, telemetry, config e cataloghi.
- Implementato salvataggio configurazione staged; applicazione live e start/stop engine restano disabilitati per sicurezza.

## Stato della validazione virtuale

- La matrice DSP, i test di fault injection e l’installer sono stati verificati in container Linux con ALSA fittizia e rootfs temporanea. Il report è `SIMULATION_ACCEPTANCE_2026-11-10.md`.
- I benchmark sono comparativi sull’host; i flag Haswell/SSE4.2 non emulano la temporizzazione del Celeron 2957U.
- Le proprietà elettriche/analogiche di una catena fisica (lock S/PDIF/USB, jitter, uscita DAC e ascolto) non sono misurabili da questa simulazione.
- Studio è una base web/PWA per il futuro desktop environment, non una shell desktop completa. La configurazione rimane staged e l’applicazione live è protetta finché non esiste un handoff atomico al confine del blocco.
