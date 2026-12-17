# GUI-06 — Audit iniziale dei workflow e viste UX
**Data:** 17 dicembre 2026  
**Stato:** baseline statica iniziale — non è ancora la matrice finale di feature parity  
**Fonte di controllo:** `MASTER_EXECUTION_LEDGER.md`, GUI-06.  
**Prototipo:** Figma `ChronAura — GUI-06 Rack Base Prototype` (file aperto nel progetto).

## 1. Perimetro e metodo
Questa ricognizione deriva dalla lettura dei sorgenti e dei contratti GitHub. Non è un test d'uso e non dimostra che ogni funzione sia operativa su Engine/hardware. Le classi descrivono il ruolo UX proposto, non lo stato tecnico:
- **ESSENZIALE** — necessario al percorso Base.
- **SICUREZZA/VALIDAZIONE** — protezione o verifica che resta obbligatoria.
- **AUTOMATIZZABILE** — il sistema può precompilare/proporre solo con capability attendibili.
- **ACCORPABILE** — presentabile in un unico passaggio senza cambiare contratti.
- **AVANZATO/OPZIONALE** — resta disponibile in Advanced.
- **BLOCCATO DA DIPENDENZA** — richiede capability, runtime, dati o qualifica non disponibili.

Nessun elemento viene classificato come RIDONDANTE in questa baseline: occorre dimostrare che non aggiunge una protezione, uno stato o una funzione.

## 2. Struttura attuale accertata
La GUI usa quattro workspace principali, con pagine secondarie generate dinamicamente:
- **Rack:** `overview`, `devices` (inventario I/O, selezione, cavi, routing ALSA e routing Sandbox).
- **Config:** `dsp`, `profiles`, `components`.
- **AudioLab:** `lab`, `virtual`, `tests`.
- **System:** `system`, `advisor`.

Le pagine `profiles`, `components`, `advisor`, `virtual` sono filtrate dalla modalità Advanced quando marcate `advanced-only`. Il passaggio Base/Advanced è persistito in `localStorage`; se si torna a Base mentre è aperta una pagina Advanced-only, la GUI torna a Rack. Le schede secondarie vengono ricostruite in base alla workspace e alla modalità.

### Inventario per workspace

| Workspace | Contenuti attuali rilevati | Collocazione UX proposta |
|---|---|---|
| Rack / overview | Intento Musica/Film-TV; Start/Stop Engine; Stereo/Multicanale; preset DSP; DSP ON/OFF; personalizzazione; profilo attivo; checklist prossimo passo; catena segnale. | Base: obiettivo, stato veritiero, catena Input→DSP→Output e una sola azione primaria contestuale. Advanced: stato dettagliato e scorciatoie tecniche. |
| Rack / devices | Inventario capture/playback, selezione periferiche, capacità/formati, board dispositivi, collegamenti cavi, routing ALSA reale, routing DSP interno Sandbox, Patchbay fisica e staging/apply. | Base: rileva e propone input/output compatibili, mostra differenze e richiede conferma quando cambia il routing. Advanced: Patchbay, porte, assegnazioni, dettagli ALSA/Sandbox. |
| Config / dsp | Percorsi Direct PCM, Direct 1:1→DSD256, PCM DSP, PCM→DSD e PCM Direct solo Sandbox; EQ, FIR/CAF, modulatore, gain, ASRC, headroom, formato/precisione PCM, dither, clock monitor e frequenza Direct attesa; A/B live; master mute/volume/panic; scena multicanale e DSP per zona. | Base: percorso consigliato, profilo, sintesi di applicabilità e azione Seleziona e Applica. Advanced: tutti i parametri, controlli live e dettagli. Le funzioni non applicabili al percorso restano conservate ma non vengono presentate come attive. |
| Config / profiles | Cataloghi FIR/CAF, EQ e modulatori, profili e categorie. | Advanced e scelta contestuale dal percorso Base; non duplicare il catalogo in più schermate. |
| Config / components | Import/upload, quarantena, componenti importati, Developer Mode, cattura target, qualifica e promozione ufficiale. | Advanced; separare chiaramente candidato, quarantena, qualifica e promozione. |
| Rack / multicanale (in Config DSP) | Scena, rilevamento sorgente, percorso Standard, One-Touch & Go, modalità wizard guidata/libera, layout, matrice, decoder e formati compressi predisposti, patchbay per canale/funzione, assegnazione automatica/distribuita, DSP per zona e room stage. | Base: un percorso guidato coerente che riutilizza le capability rilevate e prepara la proposta. Advanced: matrice, mapping, assegnazioni, zone, scena e dettagli stanza. Non presentare funzioni predisposte/mock come runtime attivo. |
| AudioLab / lab | VU meter input/output, Signal Path Analyzer, Fase 5 DSP Sandbox, misure runtime, configurazione condivisa, strumenti offline e sessione WAV Sandbox. | Base: monitor runtime se Engine connesso e prova file offline chiaramente separata. Advanced: analyzer, canali, zoom, campagne e parametri. |
| AudioLab / virtual | Virtual DAC Lab avanzato: FIR Designer, EQ Designer/manuale, specifiche modulatori, Stimulus/Dither, renderer Python/C++, validation bench, registro fonti, curve digitizer, E30 audit/compensazione, job queue e candidati in quarantena. | Advanced; mantenere offline, provenance, quarantena e separazione dal runtime. Accesso contestuale dal Component Manager senza doppiare il workflow. |
| AudioLab / tests | Test observer, esecuzioni attive/recenti, catalogo e report/evidenze. | Base: esito leggibile e prossimo passo; Advanced: ID test, log, report, scope, NOT RUN e dettagli di qualifica. |
| System / system | Configurazione corrente, stadi DSP, telemetria, clock/buffer, stato workspace, piattaforma, ISA CPU, CPU & Scheduler, roadmap desktop e configurazione Engine. | Base: stato sintetico e azione Verifica compatibilità. Advanced: diagnostica e configurazioni granulari. |
| System / advisor | Hardware Advisor, verifiche compatibilità, Safety Interlock, benchmark CPU, dispositivi e interfacce digitali. | Base: prerequisiti e motivi dei blocchi. Advanced: dettagli tecnici e benchmark. Interlock invariati. |

## 3. Flussi utente — sequenza attuale ricostruita

### F0 — Primo avvio / readiness
1. Aprire Studio e raggiungere API — **ESSENZIALE**.
2. Se richiesto, gestire il certificato CA LAN — **SICUREZZA/VALIDAZIONE**.
3. Leggere health, capabilities, status e inventario dispositivi — **AUTOMATIZZABILE** (read-only).
4. Leggere Advisor e Safety, distinguendo API raggiungibile da Engine connesso — **SICUREZZA/VALIDAZIONE**.
5. Mostrare checklist e prossimo passo; non avviare se il preflight blocca — **ESSENZIALE / SICUREZZA**.
6. Start Engine esplicito quando autorizzato — **ESSENZIALE / SICUREZZA**.

**Proposta Base:** un preflight iniziale unico che riutilizza health/capabilities/devices/advisor/safety già caricati; presentare un riepilogo e un solo prossimo passo. Il certificato resta un prerequisito separato quando serve; Start resta esplicito e protetto.

### F1 — Ascolto Musica / Stereo
1. Selezionare Musica in Rack — **ESSENZIALE**.
2. Verificare/sele­zionare modalità Stereo — **ESSENZIALE**, automatizzabile solo se la preferenza è già nota e la sorgente/capability non impongono altro.
3. Rilevare o scegliere input/output da Rack → Devices — **AUTOMATIZZABILE + CONFERMA** se c'è una sola proposta valida; altrimenti scelta utente.
4. Scegliere preset / DSP ON-OFF — **ESSENZIALE** (semplificabile con proposta predefinita).
5. Personalizzare parametri in Config solo se necessario — **AVANZATO/OPZIONALE**.
6. Validare e Seleziona e Applica — **SICUREZZA/VALIDAZIONE**.
7. Avviare Engine esplicitamente se fermo e consentito — **SICUREZZA/VALIDAZIONE**.

**Proposta Base:** obiettivo → dispositivi/capability → profilo suggerito → riepilogo → conferma/apply → stato Engine. Evitare di chiedere due volte la stessa periferica o modalità.

### F2 — Film/TV / Multicanale
1. Selezionare Film/TV — **ESSENZIALE**.
2. Rilevare sorgente e uscite/canali dichiarati — **AUTOMATIZZABILE** solo su dati presenti.
3. Scegliere percorso Standard oppure One-Touch & Go — **ACCORPABILE** in un unico comando contestuale; mantenere entrambi gli intenti funzionali finché la parità non è provata.
4. Preparare layout compatibile e assegnare canali — **AUTOMATIZZABILE** entro le capacità dichiarate.
5. Se la proposta non basta, aprire Advanced con motivo e valori conservati — **BLOCCATO DA DIPENDENZA / AVANZATO**.
6. Usare wizard guidato o modalità libera, matrice, destinazioni e Patchbay per canale — **AVANZATO/OPZIONALE**.
7. Validare e salvare/applicare con azione esplicita — **SICUREZZA/VALIDAZIONE**.
8. Distinguere configurazione preparata da runtime multicanale realmente applicato — **SICUREZZA/VALIDAZIONE / BLOCCATO DA DIPENDENZA**.

**Nota:** i controlli Standard e One-Touch attuali dichiarano che preparano la configurazione ma richiedono un successivo salvataggio; non vanno descritti come applicazione runtime automatica. Parte della scena/mapping è UI/model locale o predisposizione e non equivale a runtime multicanale qualificato.

### F3 — Cambiare configurazione / Apply / Rollback
1. Modificare i campi DSP; i valori non applicabili possono restare conservati — **ESSENZIALE**.
2. Seleziona e Applica (PUT staged → eventuale STOP → POST apply → eventuale START se era attivo/richiesto) — **SICUREZZA/VALIDAZIONE**.
3. In alternativa usare Solo staged in Advanced — **AVANZATO/OPZIONALE**.
4. Per il Control Plane Engine esiste anche Apply staged dedicato — **AVANZATO/OPZIONALE**.
5. Controllare messaggi e stato dopo esito positivo/errore — **ESSENZIALE**.
6. CPU Scheduler ha un ciclo separato validate → save → apply → rollback — **SICUREZZA/VALIDAZIONE**.

**Ipotesi di semplificazione:** esporre in Base un solo percorso “Rivedi e applica” con riepilogo e conferma; mantenere staged-only, apply Engine dedicato e rollback CPU in Advanced. Prima di accorpare le azioni va provata la loro differenza di scope e payload; non dichiararle ridondanti.

### F4 — AudioLab / prova offline
1. Aprire AudioLab e scegliere il percorso Sandbox — **ESSENZIALE**.
2. Selezionare WAV e candidato FIR/CAF, parametri render — **ESSENZIALE**.
3. Avviare sessione virtuale, load, play/pause/stop/restart e route Sandbox — **ESSENZIALE per il test offline**.
4. Leggere risultato, render WAV, job e validazione — **ESSENZIALE**.
5. Aprire Virtual DAC Lab per generazione/analisi candidati — **AVANZATO/OPZIONALE**.

**Proposta Base:** “Prova un file” con sorgente, percorso suggerito e un riepilogo prima del render; trasporto e dettagli job in un pannello di risultato. Mantenere visibile l'etichetta Sandbox e la separazione da dispositivi reali.

### F5 — Diagnostica / recupero
1. Leggere health/status e Advisor/Safety — **ESSENZIALE / SICUREZZA**.
2. Aggiornare inventario periferiche — **AUTOMATIZZABILE**.
3. Se problema CPU, aprire benchmark e CPU Scheduler — **AVANZATO/OPZIONALE**.
4. Validare/salvare/applicare o rollback CPU con Engine fermo e broker — **SICUREZZA/VALIDAZIONE**.
5. Consultare test, log ed evidenze — **AVANZATO/OPZIONALE**.

**Proposta Base:** un unico centro “Cosa non va / cosa fare ora” che aggrega cause già note e link alla diagnostica corretta. Nessuna azione automatica su CPU, routing o Engine senza le conferme e i gate esistenti.

## 4. Candidati di semplificazione (non approvati come rimozioni)
| Area | Candidato | Classe | Salvaguardia richiesta |
|---|---|---|---|
| Rack | Unificare intent, formato e proposta in un riepilogo contestuale | ACCORPABILE | Conservare valori, toggle, stati e API; confronto Stereo/MC. |
| Rack / MC | Presentare Standard e One-Touch come un solo ingresso guidato, mantenendo la logica equivalente | ACCORPABILE | Testare capacità insufficiente, assegnazione su una/multiple schede, fallback Advanced e stato staged. |
| Rack / Devices | Riutilizzare inventario e selezioni tra wizard e Patchbay | AUTOMATIZZABILE | Non confondere inventario, selezione, staged, apertura ALSA e routing Sandbox. |
| Config | Base mostra solo proposta, percorso e stato; Advanced contiene parametri | AVANZATO/OPZIONALE | Tutti gli ID e payload restano raggiungibili; stored ≠ processed. |
| Config | Riunire messaggi staged/apply e prossimo passo | ACCORPABILE | Non fondere apply DSP, apply Engine e apply CPU se i contratti differiscono. |
| AudioLab | Unificare accesso a test WAV, risultato e anteprima | ACCORPABILE | Offline/renderer C++/Sandbox restano esplicitamente separati dal runtime. |
| AudioLab | Portare strumenti VDL dietro un unico ingresso Advanced | AVANZATO/OPZIONALE | Nessun job, candidate, provenance, export o quarantena perso. |
| System | Sintetizzare Advisor, Safety e stato readiness in un riepilogo | ACCORPABILE | Blocchi e cause originali restano leggibili; nessun bypass. |
| Tutte | Ridurre ripetizione di rilevamento e richieste già soddisfatte | AUTOMATIZZABILE | Cache/stato fresco, invalidazione su cambio device e refresh esplicito; non riusare dati scaduti. |

## 5. Matrice di parità — baseline per famiglia
La matrice puntuale ID/controllo → nuova posizione → binding/payload/API/storage → stati/errori → test è ancora da completare. Questa baseline fissa i gruppi da non perdere:
- Rack: `player-home`, intent, engine start/stop, processing-mode toggle, preset/DSP toggle, chain, HUD/next steps, endpoint model, capture/playback, physical patchbay, ALSA routing, Sandbox routing.
- Config: `dsp-form`, `path-mode`, EQ/FIR/modulator/gain/ASRC/headroom/quantizer/dither/Direct monitor, live controls, master bar, multichannel scene, channel mapper, room stage, profiles, components, import/qualify/promote.
- AudioLab: VU input/output, Analyzer, Phase 5, runtime metrics, shared config, offline tools, Sandbox engine transport, Virtual DAC Lab designer/bench/reference/DAC/jobs/candidates, test observer.
- System: overview telemetry, platform/ISA, CPU Scheduler validate/save/apply/rollback, Engine config, Hardware Advisor, Safety Interlock, benchmark, devices/interfaces, tests/evidence.

## 6. Nuove viste Figma GUI-06
Aggiunte tre tavole editabili native, coerenti con il prototipo Rack Base:
- `ChronAura Config — Base + Advanced` — node `8:2`
- `ChronAura AudioLab — Base + Advanced` — node `8:79`
- `ChronAura System — Base + Advanced` — node `8:143`

File Figma: `ChronAura — GUI-06 Rack Base Prototype`, key `5I3vvSOMNIsB7MlG4pTTAl`. Le tavole sono concept statici e non sono collegate ai binding o ai flussi interattivi del software. I testi di stato sono placeholder esplicitamente N/D/da verificare, non telemetria reale.

## 7. Limiti e prossime attività
- Ricognizione statica, non audit osservato con Operatore Simulato.
- Non è stata eseguita una nuova suite di test per questo audit.
- Non è stato modificato codice GUI operativo, backend, API, payload o hardware.
- La matrice puntuale di parità deve essere completata con i singoli ID DOM, handler, endpoint, payload, storage, condizioni di errore e test.
- Prossimo gate: review Contract Guardian + Operatore Simulato; poi completare flussi/step parity e ottenere approvazione prima di qualsiasi refactor operativo.
