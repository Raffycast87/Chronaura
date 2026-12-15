# ChronAura Studio — RC3 ALPHA · Virtual Studio Sandbox

## Avvio workstation

Avviare Studio con `studio/run_studio.ps1` su Windows oppure `studio/run_studio.sh` su Linux. Il server si lega a `127.0.0.1:8073` per impostazione predefinita. Studio e Virtual DAC Lab sono strumenti workstation offline; l'inventario virtuale non è un driver audio OS-level e non apre flussi PCM.

Su Windows il launcher Windows integrato rileva WinPython portable in `D:\RAFFAELE\STRUMENTI SVILUPPO\WPy64\python-3.12.4.amd64` e non richiede `.venv`. Per un percorso differente usare `studio/run_studio.ps1 -PythonPath "D:\percorso\python.exe"` oppure impostare `CHRONAURA_PYTHON`.

## Test virtuale della dashboard

1. Aprire Studio e premere **Attiva test virtuale** nella barra superiore.
2. Nelle pagine **Ingresso** e **Uscita** selezionare gli endpoint con ID `sim:` e premere Salva.
3. In **DSP Engine** provare Direct Bypass/PCM, PCM Direct Auto e FIR con PCM o DSD256, cambiare filtro, modulatore, EQ e gain, quindi salvare la configurazione staged virtuale.
4. Spostarsi tra le pagine e attendere i refresh automatici: le modifiche locali non salvate non vengono sovrascritte dal polling; le modifiche salvate persistono anche dopo il riavvio del processo Studio.
5. In Advanced → **Virtual DAC Lab** usare le schede Progettazione, Banco test, Sorgenti e misure, E30 e DAC. Valori dei form e scheda selezionata vengono ricordati nel browser; i file input non vengono ripristinati automaticamente.
6. Per tornare al control plane reale premere **Esci dai test virtuali**.

Nel Virtual DAC Lab → EQ Designer è disponibile anche l'editor parametrico manuale CAEQ1: fino a 12 bande, tipi Peaking/High-pass/High-shelf, con limiti identici al validatore Engine. Il job genera un candidato offline con curva digitale analitica e manifest/checksum; `runtime_eligible=false`, non carica il profilo nel motore e non costituisce una misura acustica.

Lo stato del sandbox è salvato in un file separato `studio-simulation.json` nella directory dati utente (oppure nel percorso definito da `CHRONAURA_SIMULATION_STATE`). Non scrive il file di configurazione staged reale. Durante il sandbox sono bloccati start/stop/restart/apply Engine, controlli live e modalità Analyzer.

### PCM Direct Auto nel Sandbox

La modalità simulata copre 44,1, 48 e 96 kHz e bit validi S/PDIF simulati a 16/24/32. Mostra separatamente i bit validi S/PDIF e il formato/contenitore PCM del driver; l'uscita richiesta viene confrontata con il profilo capacità dell'endpoint virtuale. Un esito compatibile è solo simulato: il PCM non viene aperto né riprodotto e non è una verifica bit-perfect. Il backend Engine nativo rifiuta `path_mode=pcm_direct` finché non è disponibile la negoziazione runtime dedicata; Direct Bypass resta una modalità separata e invariata.

## Periferiche e pipeline

L'inventario virtuale contiene sette endpoint riproducibili: X-Fi HD ottica, USB capture, ALSA loopback capture/playback, Topping E30 USB, DAC USB generico e HDMI. Sono modelli per testare selezione, persistenza e flussi UI; non sono periferiche reali, non attestano formati o clock negoziati e non acquisiscono/riproducono audio. L'architettura di prodotto continua a rappresentare una pipeline logica ingresso → DSP → uscita, ma il sandbox non esegue la pipeline PCM.

Fuori dal sandbox, l'inventario fisico resta read-only; un endpoint enumerato non equivale a un dispositivo aperto. Le selezioni hardware sono staged e la loro applicazione richiede le guardie del control broker con Engine fermo. Nessun hot-swap PCM viene introdotto da Studio.

### Panoramica DSP e limiti di sincronizzazione

La catena PCM DSP è `Ingresso audio → ring buffer SPSC → EQ → FIR/CAF → ASRC opzionale → gain/headroom → dither PCM opzionale → quantizzatore PCM → uscita`. Il quantizzatore espone OFF, TPDF (riferimento), HP-TPDF, TPDF+NS1, TPDF+NS2, HP-TPDF+NS1 e HP-TPDF+NS2. HP-TPDF e tutte le varianti Noise Shaping sono sperimentali e non completamente qualificate; il dither/NS agisce una sola volta alla quantizzazione PCM finale e non viene usato da Direct o PCM→DSD. La Noise Reduction indipendente nel runtime Engine resta `NOT IMPLEMENTED`: il prototipo Ephraim-Malah log-MMSE è disponibile soltanto nella Sandbox offline, richiede un riferimento noise-only esplicito e non è collegato al thread realtime. Nel percorso PCM→DSD la catena prosegue con interpolazione half-band → modulatore 1-bit → packing DoP; non passa dal quantizzatore PCM. L'EQ opera al sample rate d'ingresso, prima del FIR. Le etichette generiche non certificano un collegamento fisico ottico/USB: il dettaglio endpoint proviene dall'inventario e il formato effettivo dallo status Engine. Nomi e stati EQ/FIR/modulatore sono risolti dai cataloghi e dal Component Manager; la configurazione staged è distinta dallo stato runtime.

Direct Bypass è strict nel runtime 2.3: non applica EQ, FIR, NR, gain, dither, modulazione DSD o ASRC. Le eventuali selezioni `direct_eq`/`direct_asrc` rimangono nel file di configurazione ma vengono ignorate nel percorso, con avviso nel log. L'adapter ALSA corrente non espone una qualifica attendibile di clock condiviso: il runtime rifiuta quindi l'avvio Direct in fail-closed (exit 78). La primitiva ASRC è verificata separatamente ma non è integrata nel percorso Direct runtime; abilitarne il campo configurazione non aggira il blocco. Il runtime non certifica il clock fisico o il bit-perfect end-to-end.

PCM Direct Auto è disponibile soltanto come modello nel Sandbox Windows: formati e compatibilità sono simulati, nessuno stream PCM viene aperto e nessun clock viene misurato. Il runtime nativo rifiuta `path_mode=pcm_direct`. PCM Direct Strict e Clock Compensation/ASRC adattivo sono quindi **Non implementati**. La telemetria di FIFO e drift esistente è una stima del motore, non feedback USB fisico e non prova la sincronizzazione fra gli endpoint ALSA.

Stati automatici della Panoramica: **Non configurato**, **Configurato**, **Validato**, **Caricato**, **Attivo**, **Bypassato**, **Simulato** e **Non implementato** sono distinti; Direct Bypass mostra i profili configurati come bypassati senza cancellarli. Test di ordine e contratto API sono in `studio/tests/test_pipeline_overview.py`; l'integrazione API completa è `studio/test_api.py`.

## Base / Advanced

Il layout mobile si attiva solo su viewport stretti con input primario touch senza hover; una finestra desktop stretta mantiene la navigazione e il layout desktop.

- **Base:** stato catena, selezione ingresso/uscita, Direct/FIR e controlli essenziali.
- **Advanced:** parametri DSP, inventario hardware, Component Manager, Advisor, Analyzer e Virtual DAC Lab.

L'Analyzer mostra INPUT e OUTPUT PCM in un unico grafico sovrapposto: il colore distingue la sorgente e linea piena/tratteggiata distingue i canali sinistro/destro. È un confronto visivo di snapshot indipendenti, non un allineamento temporale né una misura di latenza o residual. Formati non PCM come DoP256 non vengono convertiti in waveform.

## Virtual DAC Lab — regola offline

Il Lab genera, importa, valuta e valida candidati offline. Ogni job usa un worker separato e il lock OS condiviso con l'Engine; se il lock è occupato o non disponibile, il job viene rifiutato. I candidati restano in quarantena. Il motore esegue soltanto componenti statici verificati, approvati, compatibili e precaricati prima della riproduzione.

## Stato piattaforme

- Linux: backend ALSA fake/software testato; build nativa ancora bloccata dai prerequisiti libasound del container e qualifica VM42 non eseguita.
- Windows: Studio e sandbox virtuale disponibili come workstation; sorgente WASAPI ereditata da R, build MSVC e prove con periferiche reali non eseguite.
- ASIO: non implementato; richiede adapter dedicato, SDK Steinberg e driver compatibile.

## Restrizioni

ChronAura RC3 è una candidata di sviluppo **NO-GO per installazione su Volumio/VM42**. `dsp-evolution/scripts/install-rc.sh` termina intenzionalmente con codice 64 prima di apportare modifiche: non rimuovere questa guardia e non usare guide d'installazione di revisioni archiviate.

### Cosa dovrà contenere una futura installazione

- Il pacchetto di test previsto include il motore ALSA e Studio. La Sandbox è una modalità del Control Plane Studio: può essere presente nell'interfaccia, ma i suoi endpoint `sim:` sono solo modelli software, non periferiche ALSA né un percorso audio virtuale.
- Il Virtual DAC Lab è uno strumento offline separato. Il suo codice può essere distribuito, ma il servizio sul VM42 deve restare opzionale e disabilitato per default; per le attività di ricerca è preferibile una workstation.
- Sandbox e Lab non sostituiscono le funzioni reali dell'Engine e non devono riportare dati simulati come capacità, misure o test hardware.

Prima di riattivare un installer servono almeno: build pulita C++17 con ALSA e OpenSSL, test C++ e API passati, preflight delle dipendenze runtime, verifica dei permessi e dei servizi systemd, installazione isolata con Engine non avviato di default, prova di upgrade/rollback e verifica di non interferenza con eventuali installazioni preesistenti. Questi gate rendono una build installabile per collaudo; la qualifica d'uso richiede inoltre prove fisiche VM42 + X-Fi HD + E30, continuità audio, clock, XRUN/recovery ed endurance. Fake/mock/virtual tests non dimostrano latenza, bit-perfect, drift, XRUN fisici o qualità analogica.


### Virtual Audio Patchbay — Sandbox

In modalità **Attiva test virtuale**, aprire **Advanced → Periferiche**. La Patchbay espone `Valida e salva`, `Applica nel Sandbox` e `Arresta grafo virtuale`. Il grafo è vincolato a una capture stereo, un blocco DSP e una playback stereo; rate/formati devono coincidere e non sono consentite conversioni implicite. Lo stato virtuale è persistente e viene cancellato all'uscita dalla modalità Sandbox. Le API corrispondenti sono `GET /api/v1/patchbay`, `PUT /api/v1/patchbay/staged`, `POST /api/v1/patchbay/apply` e `POST /api/v1/patchbay/stop`. Nessun endpoint `sim:` apre ALSA/WASAPI o trasporta campioni.

## Fase 5 · Qualifica DSP Sandbox

In Audio Lab è disponibile il pannello **Fase 5 · Qualifica DSP Sandbox**. Con il Sandbox virtuale attivo, il pulsante **Esegui campagna completa** avvia in background `scripts/run_phase5_sandbox_campaign.py`; il pulsante Aggiorna risultati legge i report correnti. Le API sono `GET /api/v1/phase5` e `POST /api/v1/phase5/run` (il POST rifiuta l'esecuzione se la modalità Sandbox non è attiva o se il body non è vuoto).

La campagna compila e testa solo software locale: C++ realtime static audit, syntax-only Engine SSE2, ISA gate, CTest, stimoli reali `ca::Dsp`, quantizzatore/dither, DSD, CAF e benchmark risorse. Non apre ALSA/WASAPI, non avvia l'Engine e non modifica la configurazione reale. I report sono salvati in `dsp-evolution/lab_results/`.

Gli stati sono distinti: PASS per test finiti superati; EXPERIMENTAL per modelli o profili senza prova globale; NOT_QUALIFIED per gate non soddisfatti; FAIL per una campagna che non supera un controllo. Il riepilogo corrente resta `NOT_QUALIFIED` finché headroom assoluto, stabilità globale DSD e budget sul target non sono risolti.

### Patchbay fisico audio · disegno e cablaggio persistente

In **Advanced → Periferiche → Patchbay fisico audio** puoi passare dalla Modalità semplice alla Modalità avanzata. La vista avanzata mostra i pannelli illustrati della X-Fi HD SB1240 (fronte/retro) e del Topping E30 AK4493 (retro). Le prese sono punti indipendenti: fai clic per aprire il Port Inspector, oppure trascina una presa **OUT** su una presa **IN**. Solo i collegamenti compatibili vengono accettati. I cavi sono disegnati con tracciato ortogonale e colore per tipo di segnale; fai clic sul cavo per rimuoverlo o usa **Rimuovi tutti i cavi**.

Il cablaggio viene salvato dal server in modo atomico e ripristinato quando riapri Studio. Il file predefinito è `physical-audio-patchbay.json` nella directory dati utente; per spostarlo imposta `CHRONAURA_PHYSICAL_PATCHBAY_STATE`. Le porte USB, DC 5 V e di servizio non sono incluse. Questa funzione documenta il cablaggio fisico: non commuta hardware, non apre PCM e non cambia il routing ALSA/USB.

Per i dettagli di schema, API, regole e limiti vedere `PATCHBAY_PHYSICAL_IMPLEMENTATION_IT.md`.


## Percorsi Patchbay distinti — build operativa VM42

- **Patchbay fisica**: rappresenta i connettori e il cablaggio fisico; non commuta prese o cavi.
- **Patchbay ALSA reale**: enumera Capture/Playback del kernel, salva la selezione staged, applica i selettori nella sola configurazione `/etc/chronaura-2.3/chronaura.conf` tramite broker root allowlist e riavvia l'Engine ALSA. Lo stato ACTIVE è mostrato solo quando lo status Engine conferma l'apertura.
- **Routing DSP Sandbox**: grafo simulato `sim:` isolato; non apre PCM, non trasporta audio e non modifica la configurazione reale.
- **Benchmark GUI**: compila/usa il kernel FIR SSE2 di screening. Un risultato corrispondente al target e sotto il budget prudenziale consente l'avvio operatore, ma non certifica l'intera pipeline, XRUN, clock o playback prolungato.
- **Configurazione**: Studio e broker scrivono `/etc/chronaura-2.3/chronaura.conf`; `/etc/chronaura/runtime.conf` resta legacy e non viene letto né aggiornato da RC3.
