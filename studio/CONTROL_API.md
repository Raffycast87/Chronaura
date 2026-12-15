# ChronAura Studio Control API v1 — ChronAura 2.3.0 RC3

Studio è il Control Plane separato dal processo audio; la sua integrazione RC3 deriva dalla linea sorgente Revision T. L’esposizione LAN e l’installazione hardware non sono qualificate. In test locali si avvia in loopback. Non eseguire mai operazioni di I/O PCM dalle route HTTP.

| Metodo | Endpoint | Comportamento |
|---|---|---|
| GET | `/api/v1/health` | Versione e salute API, indipendente dallo stato Engine |
| GET | `/api/v1/simulation` | Stato Sandbox virtuale, numero endpoint virtuali e percorso stato separato |
| PUT | `/api/v1/simulation` | Attiva/disattiva il Sandbox; `enabled` obbligatorio, `reset` opzionale |
| GET | `/api/v1/capabilities` | Sistema, CPU ISA e sorgenti ALSA host |
| GET | `/api/v1/devices` | Inventario ALSA/USB read-only; `pcm_opened=false` |
| GET | `/api/v1/status` | Stato servizio e status JSON runtime, se presente |
| GET | `/api/v1/telemetry` | CPU host e metriche effettivamente pubblicate dall'Engine; per-core e per-thread da contatori Linux |
| GET | `/api/v1/config` | Configurazione su disco e configurazione staged separate |
| GET | `/api/v1/advisor` | Preflight con `evaluation.configuration_source/state` e provenienza della configurazione valutata |
| GET | `/api/v1/safety` | Safety Interlock con la stessa provenienza del preflight; non sostituisce la verifica runtime |
| GET | `/api/v1/profiles` | Cataloghi filtri CAF e modulatori ammessi |
| PUT | `/api/v1/config/staged` | Valida e salva solo le chiavi staged richieste; include `capture_endpoint` / `playback_endpoint` |
| POST | `/api/v1/cpu-scheduler/validate` | Valida assegnazioni/priorità staged rispetto alla topologia dell'ultimo status Engine; non applica impostazioni |
| POST | `/api/v1/cpu-scheduler/apply` | Apply CPU-only tramite broker root, con Engine fermo e snapshot per rollback |
| POST | `/api/v1/cpu-scheduler/rollback` | Ripristina lo snapshot CPU precedente tramite broker root, con Engine fermo |
| POST | `/api/v1/control` | Controlli live consentiti al boundary; attende ACK motore |
| POST | `/api/v1/analyzer/mode` | OFF/SCOPE via control file |
| POST | `/api/v1/config/apply` | Broker root; applica solo a Engine fermo |
| POST | `/api/v1/engine/start`, `/engine/stop` | Comandi systemd espliciti dalla GUI; non usati dall'installer di aggiornamento |
| GET | `/studio-ca.crt` | Certificato CA pubblico, autenticato |

## Semantica periferiche

`/api/v1/devices` legge `/proc/asound/cards`, `/proc/asound/pcm` e `/sys/class/sound`. Non apre PCM, non esegue `aplay`/`arecord`, non tenta formati o frequenze e non interrompe un Engine in riproduzione. `cards[].index` è l'indice ALSA corrente; `cards[].id` identifica la scheda logica; `endpoints[].id` usa `hw:CARD=<ID>,DEV=<n>`.

La configurazione staged conserva `capture_match`, `capture_dev`, `playback_match`, `playback_dev`. Il broker verifica nuovamente l'esistenza della scheda, del device e della direzione prima di aggiornare il file attivo. Nessun cambio di periferica è applicato a caldo.

## Persistenza e modalità DSP

La GUI separa Base e Advanced. Il polling periodico non sostituisce campi dirty o menu in uso. Direct Bypass non invia impostazioni FIR/modulatore e rifiuta DSD; FIR include filtro, profilo, EQ, precisione valida PCM (16/24/32 bit), contenitore (S16_LE/S24_3LE/S32_LE), modalità `dither_mode` (`off`, `tpdf`, `hp_tpdf`, `tpdf_ns1`, `tpdf_ns2`, `hp_tpdf_ns1`, `hp_tpdf_ns2`) e ASRC. È disponibile anche `eq_auto_headroom` booleano. La coppia precisione/contenitore è validata; le modifiche strutturali vengono salvate staged e richiedono Engine fermo prima del commit. Il dither è limitato alla quantizzazione PCM finale e non si applica a Direct o PCM→DSD. TPDF è il riferimento; HP-TPDF, NS1, NS2 e le combinazioni restano sperimentali e richiedono qualifica spettrale. La NR log-MMSE esiste come prototipo offline Sandbox con riferimento noise-only, ma non è collegata al runtime Engine.

Le metriche distinguono configurato, staged, negoziato, misurato e non disponibile. I valori mancanti restano null/N/D; Studio non inventa rate, formato o lock.

## CPU Resource Manager / Scheduler

La scheda **System → CPU & Scheduler** espone in modalità Advanced le assegnazioni `Capture`, `DSP + Playback` (un thread Engine) e `Control / Analyzer` solo quando questo thread effettivamente esiste, oltre alle priorità separate per Capture e DSP. `auto` delega il placement all'Engine; `-1` richiede nessuna affinità; un ID numerico seleziona una CPU logica permessa dalla topologia pubblicata dall'Engine. Priorità `0` mantiene la policy non-RT; valori RT sono soggetti a range e permessi verificati dall'Engine durante l'avvio. Control/Analyzer rimane SCHED_OTHER.

Salva staged non applica nulla. Validate controlla i campi e, se presente, l'ultima topologia verificata nell'Engine status; senza topologia live le assegnazioni manuali restano non applicabili. Apply e Rollback modificano soltanto le chiavi CPU e richiedono Engine fermo; nessuna route avvia il servizio. Il rollback è disponibile solo dopo una snapshot CPU salvata dal broker. L'installazione aggiornata deve installare il helper e la relativa allowlist sudoers prima di poter usare Apply/Rollback.

La telemetria per-core legge delta dei contatori Linux `/proc/stat` (esclude guest/guest_nice, già inclusi nei contatori user/nice); quella per-thread usa `/proc/<pid>/task/<tid>/stat` e i TID pubblicati dall'Engine. Richiede almeno due campioni e accesso ai file di processo. In Windows e Sandbox i valori sono esplicitamente non supportati/non misurati; non vengono simulati. Queste letture avvengono nel Control Plane, mai nel callback audio. I test parser/API non qualificano l'applicazione reale dell'affinità, latenza, XRUN o comportamento su hardware Linux.

Con Sandbox attivo, la configurazione CPU staged e le route CPU validate/apply/rollback sono rifiutate; non vengono scritte né la configurazione staged reale né quella runtime. Il Sandbox può mostrare soltanto `not-measured`, non assegnazioni o carichi CPU simulati.

## Sicurezza LAN

La modalità LAN è fail-closed: con `CHRONAURA_STUDIO_LAN_MODE=1` richiede autenticazione PBKDF2-SHA256, certificato/chiave TLS (minimo 1.2) e limita gli indirizzi client a reti private/loopback. Richieste mutative cross-origin/cross-site vengono rifiutate. Non esporre la porta via port-forwarding WAN.

Modalità **LAN chiusa fidata** (`CHRONAURA_STUDIO_LAN_TRUSTED=1`, opt-in esplicito dell'operatore): consente bind `0.0.0.0` in HTTP senza login e senza TLS, **soltanto da indirizzi privati/loopback**; i client pubblici sono sempre rifiutati (403) e restano i controlli Origin same-host + `Sec-Fetch-Site` sulle mutazioni. Se è impostato anche `CHRONAURA_STUDIO_LAN_MODE=1`, prevale sempre la modalità completa con TLS+autenticazione. Questa modalità non protegge da dispositivi ostili già presenti nella LAN: usarla solo su reti locali chiuse e fidate, mai esporla su WAN/port-forwarding.

## Developer Mode / Component Manager

Le operazioni privilegiate di qualifica/promozione continuano a richiedere `X-ChronAura-Developer-Token`. I componenti importati non diventano runtime-eligible per il solo fatto di essere caricati. Le specifiche NTF/topologia dei modulatori sono dati di ricerca, non kernel eseguibili.

## Sandbox virtuale integrata in Studio RC3

Il Sandbox è un ambiente di prova del control plane, non un driver audio virtuale del sistema operativo. Quando attivo, `/api/v1/devices` restituisce sette endpoint simulati con identificativi stabili `sim:`; ogni endpoint dichiara `simulated=true`, `pcm_opened=false` e `capabilities_verified=false`. Nessuna chiamata ALSA/WASAPI viene effettuata per popolare l'inventario simulato.

`PUT /api/v1/config/staged` accetta gli stessi campi DSP staged usati dalla GUI e gli ID `capture_endpoint`/`playback_endpoint`; in Sandbox le modifiche vengono salvate in `studio-simulation.json`, separato dalla configurazione staged reale. Gli update parziali sono uniti sotto lock, così l'aggiornamento dell'ingresso non cancella l'uscita e viceversa. Il file è scritto atomicamente e la configurazione sopravvive al riavvio del processo Studio. La variabile `CHRONAURA_SIMULATION_STATE` permette di scegliere un percorso dedicato per test automatizzati. Il campo staged `dither_mode` accetta `off`, `tpdf`, `hp_tpdf`, `tpdf_ns1`, `tpdf_ns2`, `hp_tpdf_ns1` o `hp_tpdf_ns2`; il vecchio boolean `dither` resta compatibile ma non può essere inviato nello stesso update di `dither_mode`. `eq_auto_headroom` è un boolean staged; il live control usa `cmd=eq_auto` e `value=on|off`.

`/api/v1/advisor` e `/api/v1/safety` dichiarano la configurazione valutata (`simulation`, `staged`, `applied`, `configured` o `unavailable`) e il relativo stato. In Sandbox il preflight usa esclusivamente la configurazione virtuale e non carica lo status Engine reale; CPU e capacità dell’host restano fatti reali, non simulati. Fuori dal Sandbox il preflight combina la configurazione installata con l’eventuale patch staged. Un valore `applied` indica che il broker ha scritto la configurazione, non che l’Engine sia avviato o stia usando quei parametri; la verifica runtime resta separata. Se il file staged non può essere letto o validato, la Safety Interlock blocca l’avvio e mostra la causa.

I file JSON letti dal Control Plane sono aperti in modalità binaria prima della validazione della dimensione e del parsing stretto. Questo preserva l’integrità delle letture su Windows, dove l’apertura in modalità testo può tradurre CRLF e falsare il confronto delle dimensioni.

`path_mode=pcm_direct` è disponibile solo nel Sandbox e `GET /api/v1/config` restituisce `pcm_direct` con due informazioni distinte: bit validi del segnale S/PDIF simulato e formato PCM/contenitore esposto dal driver simulato. Il formato richiesto in uscita è confrontato con rate, formato, bit validi e canali supportati dal profilo USB virtuale. L'eventuale `effective_output` è marcato `simulato · non aperto`; in caso d'incompatibilità resta nullo. Fuori dal Sandbox il server rifiuta questa modalità perché l'Engine nativo non implementa ancora la negoziazione PCM Direct. Non vengono eseguiti SRC/DSP e non viene dichiarato bit-perfect.

Con Sandbox attivo, `/api/v1/config/apply`, `/api/v1/engine/start`, `/api/v1/engine/stop`, `/api/v1/engine/restart`, `/api/v1/control` e `/api/v1/analyzer/mode` rispondono `409` e non inviano comandi al motore. Il file staged reale e il control file reale restano invariati. Uscendo dal Sandbox, Studio rilegge la configurazione reale.

La Dashboard serializza i refresh periodici e non sostituisce valori DSP o periferiche non ancora salvati quando il form è dirty o il menu è aperto. Virtual DAC Lab conserva localmente nel browser i parametri dei form e la scheda selezionata; i file input non sono ripristinati. Il Lab mantiene il proprio worker offline separato e non utilizza il Sandbox per aprire audio.

I test del Sandbox verificano API, persistenza dopo riavvio del processo e interazioni DOM con backend mock. Non simulano flussi PCM, latenza, clock, XRUN o misure analogiche.

## Engine Sandbox: sessione WAV e trasporto simulato

Il Sandbox dispone ora di un namespace separato dal control plane nativo:

| Metodo | Endpoint | Comportamento |
|---|---|---|
| GET | `/api/v1/simulation/engine` | Stato persistente della sessione Sandbox, trasporto, render C++ e routing virtuale |
| POST | `/api/v1/simulation/engine/start` | Avvia la sessione simulata; non invoca systemd né il control helper |
| POST | `/api/v1/simulation/engine/load` | Valida WAV e candidato FIR/CAF e richiama il renderer offline C++ |
| POST | `/api/v1/simulation/engine/play` | Porta il trasporto simulato in `playing`; la GUI avvia anche l'anteprima browser del WAV renderizzato |
| POST | `/api/v1/simulation/engine/pause` | Sospende lo stato del trasporto e l'anteprima browser |
| POST | `/api/v1/simulation/engine/stop` | Ferma la sessione simulata e azzera la posizione logica |
| POST | `/api/v1/simulation/engine/restart` | Riavvia la sessione e riporta il trasporto a `ready` se esiste un render |
| POST | `/api/v1/simulation/engine/route` | Collega/scollega la sessione al grafo Patchbay virtuale già applicato (`{"apply":true|false}`) |

`load` accetta `input_relative_path`, `candidate_id` e, facoltativamente, `headroom_db`, `eq`, `bits`, `dither`. Il percorso WAV deve essere relativo alla workspace Virtual DAC Lab e il candidato deve contenere un CAF con hash verificato. Il risultato viene prodotto dal medesimo `chronaura_wav_renderer` C++ usato dal Lab, quindi è un render file offline, non il callback realtime. La GUI può ascoltare il file con il normale elemento audio del browser; questa anteprima non è un flusso ALSA/WASAPI aperto dall'Engine ChronAura.

La sessione e i riferimenti agli artefatti sono salvati atomicamente in `simulation-engine-session.json` accanto allo stato Sandbox (oppure nel percorso `CHRONAURA_SIM_ENGINE_STATE`). Disattivare il Sandbox arresta la sessione e scollega il routing. Fermare la Patchbay azzera anche il collegamento di routing della sessione. Ogni risposta espone `native_engine_touched=false` e `audio_device_opened=false`. Gli endpoint nativi `/api/v1/engine/start|stop|restart` e `/config/apply` continuano a rispondere `409` quando il Sandbox è attivo.

La sessione non simula clock, scheduling realtime, buffer DMA, capture, XRUN o latenza. Il trasporto è una macchina a stati di controllo associata a un WAV già elaborato; la riproduzione udibile avviene nel browser, non nel motore audio nativo.
