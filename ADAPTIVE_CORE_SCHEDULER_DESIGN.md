# Adaptive Core Scheduler — design e stato

## Obiettivo

Scegliere in modo deterministico la collocazione dei tre thread già presenti (Capture, DSP e Control) in base alle CPU consentite e alla topologia rilevabile. La pianificazione avviene all'avvio; non cambia affinity durante i blocchi audio.

## Profili automatici

Le CPU indicate sono identificatori logici di sistema, non core numerati universalmente.

| Risorse fisiche rilevate | Core servizio | Capture | DSP + uscita | Interpretazione |
|---:|---|---|---|---|
| 1 | stesso core disponibile | stesso core | stesso core | Modalità condivisa e conservativa; nessun isolamento dichiarato. |
| 2 — target VM42 | primo core rappresentativo | secondo core rappresentativo | secondo core rappresentativo | L'intera catena audio resta unita; Control resta sul core di servizio. |
| 3 o più | primo core rappresentativo | secondo core rappresentativo | terzo core rappresentativo | Capture e DSP sono separati; i core ulteriori restano non assegnati dal motore. |
| Topologia incompleta | prima CPU consentita | prima CPU consentita | prima CPU consentita | Fallback conservativo: non si presume che CPU diverse siano core fisici diversi. |
| Nessuna CPU consentita rilevata | non selezionabile | non selezionabile | non selezionabile | Affinity non disponibile; errore/stato visibile, senza fallback di successo. |

Il motore non riserva il core di servizio al sistema operativo o alla GUI: pianifica soltanto i propri thread. La topologia `3+` non implica una riserva kernel.

## Scelta di parallelismo

Il scheduler non crea thread per ogni stadio. `Dsp::process_impl` mantiene EQ/FIR/ASRC in sequenza; modulazione/packing e write restano nel thread DSP. La pipeline è stateful e non esiste una coda di stadi con benchmark di latenza/continuità. I kernel SIMD stereo esistenti sono distinti dal parallelismo thread L/R.

Per VM42, Capture e DSP sono collocati insieme sul secondo core fisico; Control sul primo. Non si dividono FIR e modulatore tra i due core.

## Configurazione

Le chiavi `cpu_capture`, `cpu_dsp` e `cpu_control` accettano:

- `auto`: usa il profilo sopra, ed è il valore raccomandato negli esempi;
- `-1`: non richiede affinity; il thread mantiene la maschera ereditata;
- `0..1023`: override esplicito di CPU logica, comunque soggetto ai permessi e alle CPU consentite.

Un valore numerico non valido viene rifiutato in validazione della configurazione. Gli override sono diagnostici e possono rendere il mapping incoerente con il profilo automatico.

## Applicazione e osservabilità

`RuntimeScheduler` applica le richieste ai thread Capture, DSP e Control e conserva l'esito letto dal sistema. `status.json` pubblica topologia, profilo, CPU pianificata, CPU effettive, stato affinity, policy/priorità richiesta ed effettiva quando leggibile, oltre allo stato separato di isolamento/IRQ.

- Linux: `pthread_setaffinity_np` + `pthread_getaffinity_np`; `SCHED_FIFO` richiesto per priorità non zero e verificato con `pthread_getschedparam`.
- Windows: `SetThreadAffinityMask` + `GetThreadGroupAffinity`; MMCSS Pro Audio viene richiesto, ma la priorità MMCSS non viene presentata come letta indietro.
- Il motore non cambia policy kernel persistenti, cpuset o IRQ.
- Nessuna riconfigurazione live è introdotta.

## Criterio per estensioni future

Pipeline parallelism o L/R threaded può essere valutato solo dopo un benchmark comparativo sullo stesso segnale e configurazione, con tempo per blocco, p99/max, jitter, latenza, underrun/overrun e stabilità. Se il guadagno non supera il costo di sincronizzazione senza peggiorare la continuità, mantenere il flusso seriale.
