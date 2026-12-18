# ChronAura — Specifica funzionale e UX consolidata GUI-06

**Data:** 18 dicembre 2026  
**Stato:** SPECIFICA BASELINE — pronta per review e traduzione in criteri di accettazione; non equivale a implementazione o qualifica runtime.  
**Branch:** `gui-06/functional-ux-spec`  
**Fonte di controllo:** `MASTER_EXECUTION_LEDGER.md`.  
**Scopo:** fissare in un unico documento i comportamenti utente, i confini funzionali, le regole di automazione, la parità Base/Advanced e i criteri di verifica necessari prima del refactor operativo della GUI.

---

## 0. Regole di lettura e maturità

Ogni elemento è classificato in modo esplicito:

- **BASELINE ESISTENTE** — risulta già presente in codice/contratti o documentazione ispezionata; non implica che sia completo.
- **SPECIFICATO** — il comportamento atteso è definito qui; l'implementazione e i test possono ancora mancare.
- **DA VERIFICARE** — esistono codice o predisposizioni ma non una prova sufficiente del comportamento/runtime.
- **FUORI PERIMETRO / NON APPROVATO** — non va esposto come capacità disponibile né implementato implicitamente.
- **GATE HARDWARE** — richiede build, dispositivo o misura reale; una simulazione non può sostituirla.

La presenza di un controllo non prova che la funzione sia attiva. Le etichette UI devono distinguere almeno: **rilevato**, **compatibile**, **proposto**, **modificato**, **validato**, **salvato/staged**, **applicato**, **runtime attivo**, **simulato**, **offline**, **non disponibile**.

### Invarianti non negoziabili

1. Nessuna funzione, parametro, endpoint, payload, storage, validazione, interlock, errore, rollback o capacità già presente può essere eliminata o resa irraggiungibile.
2. Ogni funzione ha una sola collocazione primaria Base o Advanced; l'accesso contestuale può essere aggiunto senza creare copie divergenti.
3. Base riduce decisioni e gergo, non la sicurezza né la capacità tecnica.
4. Advanced espone il controllo granulare senza duplicare motori, modelli o endpoint.
5. Le operazioni staged, DSP Apply, Engine Apply, CPU Apply/Rollback e controlli live restano semanticamente distinte.
6. Routing fisico, ALSA endpoint routing e routing DSP Sandbox restano domini separati.
7. Le capacità ignote non vengono inferite o inventate; si usa fail-closed e si spiega il motivo.
8. Ogni proposta automatica è reversibile prima dell'applicazione; nessun apply runtime implicito.
9. Nessun dato simulato è presentato come misura o stato hardware reale.
10. Nessun refactor di produzione precede matrice di parità completa, regressioni e gate QA richiesti.

---

## 1. Modello prodotto e navigazione

### 1.1 Quattro ambienti principali (decisione fissata)

| Ambiente | Responsabilità primaria | Non deve diventare |
|---|---|---|
| **Rack** | Ingresso utente, sorgente, dispositivi, catena audio, routing e stato operativo | Un pannello tecnico con ogni parametro DSP |
| **Config** | Profili, componenti, parametri, validazione, staged, Apply/Rollback | Un secondo pannello runtime o un duplicato dello Scheduler |
| **AudioLab** | Analisi, test offline, misure, Virtual DAC Lab, esperimenti e report | Il percorso obbligatorio per ascoltare musica o film |
| **System** | Hardware, HAL, CPU/Scheduler, runtime, sicurezza, diagnostica e recovery | Un contenitore di controlli DSP di ascolto |

Le dieci pagine esistenti vengono ricondotte a questi ambienti senza eliminarle per il solo fatto che oggi siano sottopagine: Rack `overview/devices`; Config `dsp/profiles/components`; AudioLab `lab/virtual/tests`; System `system/advisor`. Patchbay e routing restano nel Rack Advanced.

### 1.2 Modalità

- **Base** è il percorso predefinito. Mostra soltanto scelte necessarie per raggiungere il risultato, stato comprensibile, proposta automatica e conferma appropriata.
- **Advanced** è un livello di controllo aggiuntivo, non una seconda applicazione. Conserva tutti i controlli specialistici, i dettagli di segnale, routing, componenti e diagnostica.
- Il cambio Base/Advanced non deve perdere valori, selezioni, stato dirty, endpoint, tab o job.
- Se una pagina è Advanced-only e l'utente passa a Base, il fallback di navigazione è esplicito e non modifica la configurazione.

### 1.3 Gerarchia globale

1. Barra superiore: identità ChronAura, indicatore sintetico di stato e accesso agli avvisi.
2. Navigazione primaria: Rack / Config / AudioLab / System.
3. Selettore Base / Advanced persistente.
4. Contenuto della workspace corrente.
5. Helper HUD condiviso per errori, incompatibilità, prerequisiti e azioni di recupero.

Direzione visiva approvata: grafite/antracite, accenti ciano/blu contenuti, testi ad alto contrasto, spaziatura leggibile, controlli touch con area adeguata. Evitare dashboard sovraccariche, badge decorativi, duplicazione di stato e pannelli sempre aperti.

---

## 2. Profili utente e intenti

### 2.1 Audiofilo — Musica

**Risultato atteso:** avviare una riproduzione musicale stabile e di alta qualità, con la possibilità di scegliere un profilo automatico o intervenire consapevolmente sulla catena.

Base:
1. Seleziona Musica (o entra dal player).
2. ChronAura rileva sorgente e uscite effettivamente disponibili.
3. Propone il percorso compatibile più semplice, indicando eventuali limiti di formato.
4. Mostra la catena Input → DSP → Output e il profilo selezionato.
5. L'utente conferma l'eventuale configurazione che richiede Apply.
6. Mostra separatamente configurazione applicata e stato reale dell'Engine.

Advanced conserva: formato e precisione PCM/container, sample rate, PCM Direct e relativi limiti, DSD/DoP, conversioni PCM→DSD, EQ, FIR/CAF, modulatore, dither, gain, ASRC, headroom, parametri e dettagli della catena.

Regole:
- Non convertire o ricampionare senza una policy/profilo esplicito e compatibile.
- Direct/BYPASS deve essere chiaramente distinto da DSP attivo.
- Il preset è una proposta/configurazione, non prova che il segnale stia attraversando il DSP.
- I controlli live mostrano ACK o errore runtime; non vengono confusi con staged/apply.
- Confronto A/B solo se il percorso di commutazione è supportato e sicuro; altrimenti offrire confronto offline.

### 2.2 Cinefilo — Film/TV

**Risultato atteso:** riprodurre la sorgente sulla topologia realmente disponibile, senza configurare manualmente ogni canale.

Base:
1. Seleziona Film/TV.
2. ChronAura rileva sorgente, decoder/bed disponibile, endpoint, DAC e capacità dichiarate.
3. Mostra la topologia fisica disponibile e la topologia sorgente.
4. Propone layout e assegnazioni soltanto se verificabili.
5. Se la sorgente ha più canali dell'uscita, propone un downmix supportato e lo dichiara.
6. Se le capacità sono insufficienti o ignote, spiega il limite e non inventa canali.
7. Riepilogo, conferma, Apply protetto e stato runtime.

Advanced conserva matrice, layout, assegnazioni per endpoint/slot, multi-DAC, output format forzato, bass management, downmix, Room Stage, livelli/ritardi locali e parametri specialistici.

Regole:
- Il wizard multicanale è disponibile soltanto quando il contesto è Multicanale; in Stereo non deve comparire come passaggio obbligatorio.
- One-Touch/Standard sono metodi di proposta/staging, non prova di applicazione Engine.
- Una destinazione forzata (es. 2.1/2.2) non può essere silenziosamente azzerata. L'esito One-Touch deve preservarla o dichiarare la modifica e consentire annullamento; testare successo, rifiuto e annullamento prima di correggere il codice.
- Multi-DAC: usare solo endpoint e slot dichiarati dall'inventory; nessun endpoint/slot duplicato e nessuna assegnazione parziale inviata come completa.
- Downmix: mostrare sorgente, destinazione e policy applicata; un rifiuto deve essere comprensibile.

### 2.3 Utente comune / primo avvio

**Risultato atteso:** ottenere un sistema pronto con poche decisioni, senza conoscere PCM, FIR, bus o routing.

Percorso:
1. “Cosa vuoi ascoltare?” Musica / Film e TV.
2. Rilevamento automatico e preflight.
3. Una sola proposta principale con spiegazione breve.
4. Se c'è una scelta realmente necessaria, presentare una domanda singola e contestuale.
5. Riepilogo prima delle azioni non reversibili o che fermano l'Engine.
6. Conferma solo quando necessaria.
7. Risultato: pronto, non pronto con causa, oppure simulazione/offline dichiarata.

L'utente comune non deve essere costretto a scegliere sample rate, matrici, bus, slope, endpoint ALSA o affinità CPU.

---

## 3. Flussi end-to-end canonici

| ID | Flusso | Sequenza Base | Esito osservabile |
|---|---|---|---|
| F0 | Primo avvio | Intento → scan → preflight → proposta → riepilogo → conferma | Pronto/non pronto con motivazione |
| F1 | Musica stereo | Sorgente → uscita → profilo → stato → ascolto | Engine/uscita e profilo dichiarati correttamente |
| F2 | Film/TV multicanale | Sorgente → inventory → topologia → mapping → validazione → apply | Canali assegnati solo a capacità note |
| F3 | Modifica configurazione | Profilo → modifica → validazione → staged → riepilogo → apply/rollback | Distinzione fra salvato e applicato |
| F4 | AudioLab offline | Test → sorgente/job → esecuzione → report → export/quarantena | Risultato offline con provenienza |
| F5 | Diagnostica/recovery | Errore → causa → azione sicura → verifica → ripristino | Stato recuperato o limite dichiarato |
| F6 | Cambio device/layout | Nuovo inventory → diff → impatto → proposta → conferma → apply | Nessuna perdita silenziosa di mapping o staged |
| F7 | Aggiornamento/riavvio Studio | Persistenza UI → reload → riconciliazione API → stato runtime | Configurazione e runtime non confusi |

### Regole di semplificazione

- Una scansione/inventory condivisa per sessione; refresh esplicito quando necessario e mai distruttivo per lo staged.
- Un riepilogo di readiness riutilizzato nei punti pertinenti; non replicare lo stesso pannello in ogni workspace.
- Un solo ingresso Base per ogni intento; metodi Standard/One-Touch e configurazione manuale vivono dietro la stessa proposta.
- Le conferme vengono accorpate solo quando non cambia il confine di sicurezza, il dominio di apply o la reversibilità.
- Nessuno step viene classificato RIDONDANTE senza evidenza osservata e test di regressione.
- La riduzione degli step si misura: numero di click/decisioni, ripetizioni, errori, recuperi e tempo; non basta ridurre le schermate.

---

## 4. Definizione funzionale per workspace

### 4.1 Rack

**Base**
- Intento Musica / Film-TV.
- Sorgente e uscita correnti.
- Catena Input → DSP → Output.
- Profilo attivo/proposto e descrizione comprensibile.
- Riepilogo compatibilità e readiness.
- Start/Stop solo nel contesto autorizzato e con Safety Interlock.
- Stato distinto: API raggiungibile, Engine online/offline, simulazione attiva, configurazione applicata.

**Advanced**
- Inventory dettagliato, capture/playback endpoints, Patchbay fisica, routing ALSA, routing Sandbox separati.
- Channel Mapper, assegnazione canali, multi-DAC, matrice, Room Stage e diagnostica routing.
- Dettagli tecnici della catena e stato dei binding.

**Accettazione:** nessuna selezione/staged viene cancellata da refresh; i tre domini routing non vengono confusi; Base non espone controlli stereo incompatibili nel contesto MC e viceversa.

### 4.2 Config

**Base**
- Profili e componenti compatibili.
- Modifica guidata dei pochi parametri pertinenti al caso d'uso.
- Validazione e riepilogo delle differenze.
- Salva/staged e Apply/rollback chiaramente separati.

**Advanced**
- Tutti i campi DSP/PCM/DSD/DoP/ASRC/EQ/FIR/CAF/modulatore/dither/gain.
- Component Manager, package/import, dettagli di validazione.
- Configurazioni MC e parametri per-canale solo secondo stato di supporto dichiarato.

**Accettazione:** validazione prima della persistenza/apply secondo contratto; nessun apply implicito; rollback ripristina lo snapshot del dominio corretto.

### 4.3 AudioLab

**Base**
- Ingresso rapido a misure e test consigliati.
- Distinzione chiara tra analisi live e test offline.
- Report con sorgente, data, configurazione e stato della prova.

**Advanced**
- VU input/output, Analyzer, curve, Phase 5, Sandbox WAV engine.
- Virtual DAC Lab completo: form, sorgenti, upload, job, worker, log, render, export, candidates, quarantena e provenance.
- Test Observer e catalogo evidenze.

**Accettazione:** ogni job ha lifecycle esplicito (queued/running/completed/failed/cancelled secondo API); candidati non diventano automaticamente componenti runtime; nessuna simulazione è chiamata misura hardware. Le curve e finestre temporali sono mostrate solo se il backend fornisce timestamp/campioni coerenti.

### 4.4 System

**Base**
- Indicatore sintetico di salute e prerequisiti.
- Spiegazione leggibile di problemi che impediscono l'avvio.
- Azioni di recupero sicure e guidate.

**Advanced**
- Hardware Advisor, HAL/periferiche, CPU Manager/Scheduler, benchmark, runtime, Safety Interlock, log e diagnostica.
- Operazioni CPU validate/salvate/applicate/rollback separate da DSP e Engine Apply.

**Accettazione:** API healthy non equivale a Engine online; capacità host non equivale a qualifica hardware; CPU Apply è rifiutato in Sandbox; ogni azione riporta il proprio stato e il proprio dominio.

---

## 5. Funzioni multicanale da specificare e verificare

### 5.1 Perimetro topologico

Baseline corrente dai contratti/documenti: bus canonico e mapper fino a 8 canali; layout di riferimento annotati nel Ledger includono 2.0, 2.2, 3.0, 5.1 e 5.2. La configurazione 11.2 (13 canali) è fuori dal range corrente e **non è approvata**. Qualsiasi estensione oltre 8 canali richiede nuova decisione architetturale, nuovi ID, bus/matrici e test; non si deve mostrarla come opzione selezionabile.

Il sistema deve distinguere:
- numero canali sorgente;
- layout logico di destinazione;
- numero di canali fisici dichiarati;
- numero di endpoint/DAC;
- canali assegnati, muted o non disponibili;
- mapping staged e mapping applicato.

### 5.2 MC-XOVER-01 — crossover per canale

**Comportamento specificato:** per ogni uscita/canale supportato definire ruolo (full-range, high-pass, low-pass, sub/LFE secondo topologia), frequenza, pendenza, tipo di filtro e stato bypass. Validare limiti rispetto a sample rate, Nyquist e vincoli DSP; mostrare la curva teorica solo se derivata dai parametri realmente applicati.

**UI:** Base mostra soltanto bass management preset compatibile e riepilogo; Advanced espone filtri per canale, frequenze, slope, fase e bypass. Configurazione per layout/profilo, non globale se cambia la topologia.

**Stato attuale:** DA VERIFICARE; Room Stage non dimostra crossover live. Nessun controllo deve essere etichettato attivo finché backend/Engine non forniscono apply e readback.

**Criteri:** validazione range e coerenza; nessuna uscita non dichiarata; staged/apply/rollback; readback; test di risposta/coefficenti offline; test Engine qualificato separato.

### 5.3 MC-CAL-01 — calibrazione e correzione ambientale

**Comportamento specificato:** sessioni di misura associate a stanza, layout, posizione microfono/ascolto, endpoint, sample rate, livelli e timestamp. Conservare file grezzi, metadati, versione algoritmo e provenienza. Calcolare target/PEQ/FIR per canale soltanto quando misure e pipeline sono disponibili. Nessuna calibrazione viene trasferita automaticamente a un altro layout o posizione.

**UI:** Base offre “Calibra sistema” soltanto se hardware/percorso di misura sono supportati, con procedura guidata e stato microfono. Advanced mostra sweep, curve misurate, target, filtri per canale, confronto prima/dopo, export e storico. Se non supportato, mostra spiegazione e non un pulsante fittizio.

**Stato attuale:** DA VERIFICARE; Room Stage è modello locale/staged e non prova misura ambientale o PEQ/FIR runtime.

**Criteri:** tracciabilità dataset; validazione canali e posizione; nessun dato sintetico spacciato per misura; confronto offline riproducibile; apply controllato e rollback; verifica acustica hardware distinta.

### 5.4 MC-BUS-01 — bus e gestione topologie

**Comportamento specificato:** il bus rappresenta canali logici e binding verso endpoint/slot fisici, con capacità dichiarata, clock domain, stato e mute/fault. Deve validare copertura, unicità endpoint/slot, numero massimo supportato, compatibilità sample rate e policy fail-closed. Il bus non è un semplice disegno UI.

**UI:** Base mostra layout riconosciuto e numero di canali disponibili/assegnati. Advanced mostra bus, slot, endpoint, gruppi e diagnostica. Nessun canale fittizio.

**Stato attuale:** DA VERIFICARE oltre i contratti correnti; limite corrente di progetto 8 canali. Multi-DAC e assegnazioni hanno già strutture di contratto ma non sono per questo qualificati su hardware.

**Criteri:** validatore unico backend; round-trip staged/readback; test duplicati, slot mancanti, device rimosso, capacità insufficiente, clock incompatibile; nessuna applicazione parziale.

### 5.5 MC-DRIFT-01 — clock drift e sincronizzazione

**Comportamento specificato:** identificare clock master/follower per endpoint; acquisire drift stimato in ppm, stato lock/unlock, campioni validi, underrun/overrun e correzione ASRC. Esprimere la latenza solo se misurata; distinguere stima, target e misura. Perdita di lock o input non valido deve produrre stato degradato/fail-closed secondo policy.

**UI:** Base mostra sincronizzazione stabile/instabile e azione consigliata. Advanced mostra master, follower, ppm, andamento, stato ASRC, buffer e log. Nessun numero inventato.

**Stato attuale:** codice ASRC/follower e modelli locali sono documentati nel Ledger, ma build/runtime Linux e misure hardware sono gate separati; Room Stage non fornisce drift live.

**Criteri:** test numerici offline; test di invalid span/underrun/limiti; build C++; telemetria runtime; prova multi-device/clock su hardware; misurazione latenza indipendente.

---

## 6. Formati, decoder e limiti di compatibilità

- Distinguere codec/bitstream ricevuto, decoder disponibile, bed decodificato, metadati oggetto e renderer.
- Per il perimetro FFmpeg descritto nel Ledger, TrueHD/E-AC-3/DTS-HD possono essere trattati come decode del bed fino a 7.1; ciò **non** equivale a rendering Atmos/DTS:X degli oggetti.
- Atmos/DTS:X object rendering resta fase separata e soggetta a licenze/decisioni; non etichettare bed-only come Atmos completo.
- Sorgenti non decodificabili, canali oltre il limite o formati non negoziati devono produrre un esito esplicito: supportato, bed-only, downmix, bypass, non supportato.
- Nessuna decriptazione di dischi commerciali o aggiramento DRM rientra in questa specifica.

---

## 7. Profili, persistenza e ripristino

Ogni profilo deve contenere almeno: ID/versione, intento, topologia, sorgente/uscita compatibile, parametri DSP, mapping, dipendenze hardware, stato di validazione, provenienza e timestamp. Separare profilo utente, configurazione staged, configurazione applicata, configurazione runtime e stato UI.

Operazioni richieste:
- salva come nuovo profilo;
- duplica;
- rinomina;
- confronta differenze;
- esporta/importa con validazione e versione schema;
- ripristina versione precedente;
- avvisa se un device o componente non è più disponibile.

Storage UI esistente da preservare almeno: `chronaura-ui-mode`, `chronaura-vu-enabled`, chiavi VDL UI/tab, `chronaura_external_devices_v1`, stato dirty/selezione endpoint. Le chiavi esistenti non vengono rinominate durante il refactor senza migrazione versionata e test.

---

## 8. Modello di stato e linguaggio UI

Usare stati distinti, mai un generico “attivo”:
- **Rilevato**: inventory API ha restituito il dispositivo.
- **Compatibile**: capability e vincoli verificati.
- **Proposto**: piano suggerito, non persistito.
- **Modificato**: differisce dal valore staged/applicato.
- **Validato**: controllo schema e policy superato.
- **Salvato**: configurazione staged persistita.
- **Applicato**: operazione apply confermata dal backend.
- **Runtime attivo**: Engine/servizio ha readback positivo.
- **Simulato**: operazione confinata al Sandbox.
- **Offline/non disponibile**: non raggiungibile o non supportato.
- **Degradato**: parte del sistema non soddisfa la policy, con dettaglio.

Ogni errore deve indicare: cosa è successo, cosa non è stato modificato, causa nota/ignota, azione sicura successiva e se serve intervento Advanced. Le notifiche non devono sostituire il messaggio persistente per un errore che blocca l'obiettivo.

---

## 9. Automazione, consenso e sicurezza

| Classe operazione | Automazione consentita | Conferma |
|---|---|---|
| Inventory/read-only/preflight | Automatica, con refresh esplicito quando necessario | No |
| Proposta di profilo/layout | Automatica e reversibile | No, finché resta proposta |
| Staging di una proposta | Solo se il flusso lo dichiara e mostra il riepilogo | Conferma leggera se cambia configurazione utente |
| Apply DSP/Engine | Mai implicito; rispettare Engine fermo e broker | Sì |
| CPU Scheduler Apply/Rollback | Solo System Advanced e policy native | Sì, con riepilogo |
| Start/Stop Engine | Solo dopo Safety Interlock e prerequisiti | Sì secondo contratto |
| Routing fisico/ALSA | Solo con conferma e validazione del dominio | Sì |
| Sandbox offline | Automatica entro ambiente isolato e chiaramente etichettato | Conferma per operazioni distruttive/export |
| Import componenti/candidati VDL | Quarantena, provenance e validazione | Mai promozione automatica |

La GUI può nascondere la complessità delle protezioni, non rimuoverle. Ogni azione deve essere idempotente o dichiarare chiaramente se può produrre effetti ripetuti.

---

## 10. Matrice di parità Base / Advanced

| Famiglia funzione | Base | Advanced | Contratto da preservare |
|---|---|---|---|
| Intento Musica/Film-TV | Scelta iniziale | Modifica e dettagli | `setProcessingMode`, sync stato |
| Inventory dispositivi | Riepilogo | Elenco/capability/refresh | snapshot canonico; refresh non distruttivo |
| Catena audio | Input→DSP→Output | Moduli e parametri | binding/handler esistenti |
| Profilo DSP | Scelta guidata | Tutti i parametri | staged, validazione, apply |
| PCM/DSD/DoP | Preset compatibili | Formati/precisione/conversioni | limiti codec e runtime |
| Patchbay fisica | Stato essenziale | Patchbay completa | controller e persistenza fisica |
| ALSA endpoint | Selezione guidata | capture/playback e apply | inventory + staging + apply |
| Routing Sandbox | Non obbligatorio | Grafo/test offline | dominio virtuale separato |
| Channel Mapper | Layout proposto | Matrice/assegnazioni | capacità dichiarate, fail-closed |
| Multi-DAC | Proposta se supportata | endpoint/slot/bus | nessun duplicato, binding completo |
| Room Stage | Riepilogo topologia | inspector e parametri | modello locale ≠ runtime |
| Crossover/calibrazione/drift | Solo se supportati | pannelli specialistici | MC-XOVER/CAL/DRIFT |
| VU/Analyzer | Stato/visualizzazione essenziale | controlli completi | metriche reali e timestamp |
| Sandbox WAV | Avvio test semplice | trasporto/routing/headroom | file-based offline |
| Virtual DAC Lab | Risultato guidato | job, worker, quarantena, export | lifecycle/provenance |
| Test Observer | Ultimo esito | catalogo/report/evidenze | fonti e run reali |
| Hardware Advisor | Readiness e spiegazione | dettagli e benchmark | capability ≠ qualifica |
| CPU Scheduler | Stato/avviso | validate/apply/rollback | broker CPU separato |
| Engine/runtime | Pronto/offline | lifecycle/log/diagnostica | API ≠ Engine connected |
| Recovery | Azione consigliata | log e strumenti completi | Safety Interlock |

**Regola di parità:** se una funzione non ha ancora una vista Base sensata, può restare Advanced-only; non è obbligatorio comprimere tutto in Base. Ogni controllo Advanced deve restare accessibile e testato.

---

## 11. Criteri di accettazione GUI-06

GUI-06 non è chiusa finché non sono soddisfatti tutti i gate seguenti:

### G1 — Inventario e parità
- Ogni controllo statico e dinamico censito con ID DOM, handler, binding, endpoint, payload, storage, errore e test.
- Ogni famiglia ha una collocazione Base/Advanced e un criterio di parità.
- Nessuna rimozione senza decisione tracciata e approvazione.

### G2 — Percorsi utente
- F0–F7 eseguiti con profili audiofilo, cinefilo e utente comune.
- J1–J6 e U14–U25 (più eventuali casi aggiunti dal simulatore) hanno risultati osservabili e report.
- Test browser end-to-end con API mockate in Sandbox; nessun Engine reale/ALSA/hardware in questa fase.
- Misure: click/step, decisioni, errori, recovery, perdita stato e comprensione degli stati.

### G3 — Contratti e sicurezza
- Contract Guardian rivede ogni modifica ai confini API, payload, staged/apply/rollback, storage e Safety Interlock.
- DSP Apply, Engine Apply, CPU Apply/Rollback e live controls restano distinti.
- I tre routing restano distinti.
- Fail-closed su capability sconosciuta, device rimosso, mapping incompleto e API fault.

### G4 — Accessibilità e responsive
- Desktop, touch e viewport stretti.
- Navigazione tastiera/focus/aria per controlli interattivi.
- Target touch adeguati, testo leggibile, contrasto e stati non affidati solo al colore.
- Nessun pannello essenziale tagliato o nascosto senza accesso alternativo.

### G5 — Regressione e prova runtime
- Contratti statici, test JS/Python e browser eseguiti sul commit candidato.
- Per ogni feature, distinguere PASS mock/offline, PASS software locale e PASS hardware.
- Hardware qualification resta gate separato e non è richiesta per il solo completamento del concept UX.

### G6 — Review e rilascio
- Review Operatore Simulato con report allegato.
- Review Contract Guardian senza blocker aperti.
- Figma concept aggiornato ai comportamenti approvati, ma il PASS deve riguardare anche la GUI runtime.
- Pull request reviewabile; nessun merge automatico.

---

## 12. Casi di test minimi richiesti

| ID | Persona | Caso | PASS osservabile |
|---|---|---|---|
| J1 | Cinefilo | HDMI/uscita multicanale singola | Proposta entro capability, staged distinto da runtime |
| J2 | Cinefilo | Più DAC stereo | Binding endpoint/slot univoci e completi |
| J3 | Cinefilo | Capacità insufficiente/ignota | Rifiuto leggibile, nessun canale inventato |
| J4 | Cinefilo | Destinazione forzata 2.1/2.2 | Destinazione preservata o modifica esplicita/annullabile |
| J5 | Audiofilo | Musica/Stereo, preset e live controls | Percorso stereo invariato, sandbox isolato |
| J6 | Comune | API fault, refresh, cambio device, reload | Messaggio chiaro, staged/dirty non perso |
| U-APPLY | Comune | Staged, DSP/Engine/CPU apply | L'utente distingue salvato/applicato/live |
| U-VDL | Audiofilo | Job VDL success/fail/cancel/export | Lifecycle, provenance e quarantena |
| U-RECOVERY | Comune | Engine offline improvviso | HUD spiega stato e recovery senza fingere online |
| U-MC-WIZARD | Cinefilo | Wizard in Stereo vs Multicanale | Disponibile solo nel contesto MC |
| U-TOUCH | Comune | Viewport touch/stretta | Nessun controllo o azione essenziale irraggiungibile |

---

## 13. Registro decisioni consolidate

| Decisione | Valore fissato | Motivazione |
|---|---|---|
| Ambienti | Rack, Config, AudioLab, System | Una sola IA di navigazione |
| Modalità | Base guidata / Advanced progressiva | Semplicità senza perdita di controllo |
| Intenti | Musica / Film-TV | Percorsi utente distinti |
| Direzione visiva | Grafite/antracite + ciano/blu sobri | Direzione approvata |
| Patchbay | Rack Advanced | Routing contestuale, niente quinta workspace |
| CPU/Scheduler | System Advanced | Responsabilità di sistema |
| Apply | Domini separati e mai impliciti | Sicurezza e semantica dei contratti |
| MC massimo corrente | 8 canali nel bus corrente | Non inventare supporto 11.2 |
| 11.2 | Fuori perimetro/non approvato | Richiede revisione architetturale |
| Atmos/DTS:X | Bed-only non equivale a object rendering | Limiti decoder/licenze |
| Room Stage | Modello locale finché non c'è backend/readback | Veridicità stato |
| Rimozione controlli | Vietata senza parity + test + approvazione | Nessuna perdita funzionale |
| Refactor runtime | Dopo G1–G3 e QA-OP-01 | Evitare regressioni |

---

## 14. Residui espliciti — non nascondere le incertezze

Il censimento DOM/API è approfondito in `docs/execution/GUI-06_CONTROL_INVENTORY_2026-12-18.md`: 574 ID statici (553 distribuiti in 10 sezioni pagina e 21 globali), classificati per tag/tipo; 212 controlli interattivi statici e 50 path API letterali nel dispatcher server. È una baseline statica: G1 resta aperto per call graph/handler, schema payload, precondizioni, errori, test e snapshot dei controlli dinamici.

1. La matrice DOM→handler→endpoint/payload/storage/test del 17 dicembre è una baseline sulle famiglie principali, non ancora esaustiva per ogni campo dinamico VDL e MC. Va estesa durante G1.
2. MC-XOVER-01, MC-CAL-01, MC-BUS-01 e MC-DRIFT-01 hanno ora comportamento e criteri specificati, ma restano DA VERIFICARE sul codice/runtime.
3. Il comportamento One-Touch con destinazione forzata 2.1/2.2 deve essere verificato sui tre esiti prima di modificare la funzione.
4. I concept Figma Base/Advanced sono editabili ma statici; non sono binding runtime né test di usabilità.
5. Il recovery QA-OP-01 è tracciato su una PR separata. Il run GitHub Actions `50248988044` ha conclusione `success` (43 test automatizzati sul branch recovery); questo non chiude da solo i gate mancanti J1–J6 end-to-end browser, osservazione completa e review indipendente.
6. Nessuna funzione MC segnata DA VERIFICARE viene promossa a operativa solo perché la specifica è completa.

---

## 15. Sequenza esecutiva obbligatoria

1. **G1:** completare censimento puntuale di controlli dinamici e parity; collegare ogni riga al presente documento e alla matrice audit.
2. **G2:** completare browser journeys J1–J6/U* su API mockate; aggiornare QA-OP-01 e report.
3. **G3:** Contract Guardian review e chiusura rischi One-Touch, storage, routing, apply e safety.
4. **G4:** verifica responsive/accessibilità e aggiornamento Figma.
5. **G5:** regressioni sul branch candidato; distinguere mock/offline, software e hardware.
6. Solo dopo G1–G5, aprire refactor runtime GUI-06 in piccoli commit reversibili, con feature parity testata a ogni spostamento.
7. Aggiornare Ledger e Phase Tracker a ogni checkpoint. Non fare merge su main senza review e autorizzazione esplicita.

**Esito di questo documento:** le principali aspettative utente, i confini di prodotto, le regole Base/Advanced e i criteri funzionali sono definiti come baseline. La chiusura della specifica non certifica l'implementazione, non chiude QA-OP-01 e non autorizza a rimuovere o rifattorizzare controlli prima dei gate.
