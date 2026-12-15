# CHRONAURA — RECOVERY & RESUME GUIDE
## Procedura ufficiale di recupero e ripresa del lavoro

**Documento:** CHRON AURA_RECOVERY_AND_RESUME_GUIDE.md  
**Progetto:** ChronAura  
**Workspace:** ChronAura_VSCode_Handover_2026-12-02  
**Destinazione:** Directory principale del progetto  
**Funzione:** Continuità operativa, recupero e ripresa dello sviluppo.

---

# 1. SCOPO DEL DOCUMENTO

Questo documento definisce la procedura obbligatoria da seguire quando:

- viene chiusa o interrotta una sessione VS Code;
- viene persa la cronologia della conversazione con un agente;
- viene cambiato agente AI;
- un agente non ricorda il lavoro precedente;
- il Ledger e i Phase Tracker risultano non aggiornati;
- si verifica un errore durante una modifica;
- un'attività rimane incompleta;
- vengono rilevate discrepanze tra documentazione e codice;
- è necessario riprendere ChronAura dopo giorni o settimane.

**PRINCIPIO FONDAMENTALE: non si ricomincia mai da zero se esistono progressi, codice, verifiche o decisioni già acquisiti.**

La priorità è recuperare lo stato reale e proseguire dal punto effettivamente raggiunto.

# 2. DOCUMENTI UFFICIALI DA CONSULTARE

Prima di qualsiasi intervento, leggere nell'ordine:

1. `CHRON AURA_RECOVERY_AND_RESUME_GUIDE.md`
2. `CHRON AURA_MASTER_EXECUTION_LEDGER.md`
3. `docs/execution/PHASE_INDEX.md`
4. Il documento Markdown della fase interessata.
5. Il Function Inventory & Migration Map.
6. I quattro file `.clinerules`.
7. Le specifiche tecniche attive pertinenti all'attività.

Non utilizzare la cronologia delle conversazioni come unica fonte dello stato del progetto.

I documenti e le evidenze presenti nel workspace costituiscono la memoria operativa persistente.

# 3. GERARCHIA DELLE INFORMAZIONI

Ogni agente deve rispettare questa gerarchia:

| Documento | Funzione |
|---|---|
| Decisioni strategiche approvate | Definiscono gli obiettivi e i vincoli del progetto. |
| Master Execution Ledger | Definisce lo stato ufficiale delle attività. |
| Phase Index | Mostra l'avanzamento generale delle fasi. |
| Phase Tracker | Identifica gli step e il punto di ripresa. |
| Function Inventory | Garantisce la completezza funzionale. |
| `.clinerules` | Definiscono responsabilità e vincoli degli agenti. |
| Specifiche tecniche attive | Definiscono i contratti tecnici. |
| Codice e test | Forniscono le evidenze effettive. |
| Documentazione storica | Serve esclusivamente come riferimento. |

In caso di conflitto, non sovrascrivere automaticamente le informazioni.

Il Project Controller deve verificare la discrepanza, individuare la fonte attendibile e registrare la decisione.

# 4. PROCEDURA DI RIPRESA

Quando si riprende il lavoro, eseguire questa sequenza.

## STEP 1 — Verifica del workspace

Controllare di operare nella corretta directory ChronAura.

Verificare:

- esistenza del repository;
- presenza del Ledger;
- presenza di `docs/execution/`;
- presenza dei Phase Tracker;
- presenza del Function Inventory;
- presenza dei quattro `.clinerules`;
- stato delle modifiche locali.

Non spostare o cancellare file durante questa verifica.

## STEP 2 — Verifica delle modifiche esistenti

Prima di intervenire sul codice:

- controllare le modifiche locali non ancora registrate;
- controllare eventuali file nuovi;
- controllare eventuali file eliminati;
- verificare eventuali modifiche non concluse;
- controllare gli ultimi commit, se il progetto utilizza Git.

Non eseguire automaticamente:

- `git reset --hard`;
- `git clean`;
- checkout distruttivi;
- ripristini indiscriminati;
- cancellazioni di file non riconosciuti.

Non sovrascrivere modifiche locali che potrebbero contenere lavoro utile.

## STEP 3 — Ricostruzione della posizione

Leggere `PHASE_INDEX.md`.

Individuare per ciascun filone:

- ultimo step completato;
- step in corso;
- prossimo step;
- attività bloccate;
- dipendenze;
- ultime verifiche;
- agenti responsabili.

Aprire quindi i relativi Phase Tracker.

## STEP 4 — Verifica incrociata

Confrontare:

- stato del Ledger;
- stato dei Phase Tracker;
- codice effettivamente presente;
- test ed evidenze;
- Function Inventory.

Se tutto è coerente, riprendere il lavoro.

Se ci sono discrepanze, non correggerle cancellando lo storico.

Ricostruire lo stato effettivo e registrare la riconciliazione.

## STEP 5 — Ripresa operativa

Individuare il primo step non completato e concretamente eseguibile.

Se lo step era già IN CORSO:

- verificare cosa è stato effettivamente realizzato;
- controllare i file interessati;
- recuperare le verifiche già eseguite;
- individuare ciò che manca;
- continuare dal punto raggiunto.

Non ripetere l'intero step se una parte è già stata completata e verificata.

# 5. GESTIONE DELLE INTERRUZIONI

Se un'attività viene interrotta:

1. Non dichiararla COMPLETATA.
2. Non cancellare le modifiche parziali.
3. Registrare lo stato IN CORSO o BLOCCATO.
4. Annotare i file interessati.
5. Descrivere il lavoro già realizzato.
6. Indicare cosa manca.
7. Registrare eventuali test eseguiti.
8. Indicare la prossima operazione concreta.

Ogni Phase Tracker deve mantenere aggiornata la sezione:

`## CURRENT EXECUTION POSITION`

Questa sezione deve essere sufficiente per permettere a un altro agente di proseguire senza interrogare quello precedente.

# 6. GESTIONE DEI FILE INCOMPLETI O DANNEGGIATI

Se un documento operativo risulta mancante, vuoto, corrotto o incoerente:

1. Non crearne immediatamente una nuova versione da zero.
2. Cercare eventuali copie, snapshot e versioni precedenti.
3. Controllare Git, se disponibile.
4. Verificare eventuali backup locali.
5. Recuperare le informazioni dalle evidenze effettivamente disponibili.
6. Ricostruire soltanto le parti mancanti.
7. Conservare le informazioni storiche recuperabili.
8. Registrare l'intervento nel Ledger.

Se il Ledger è danneggiato, non ricostruire gli stati sulla base di supposizioni.

Utilizzare le evidenze e le versioni recuperabili per ripristinarlo.

Se non è possibile stabilire con certezza lo stato di un'attività, marcarla come da verificare, senza invalidare automaticamente le verifiche precedenti.

# 7. GESTIONE DELLE MODIFICHE NON VERIFICATE

Una modifica presente nel codice non equivale a una funzione completata.

Durante il recupero distinguere:

- codice presente;
- implementazione incompleta;
- implementazione completa;
- integrazione completata;
- test eseguito;
- test superato;
- risultato verificato.

Non promuovere automaticamente un'attività a VERIFICATO.

Non declassare un'attività già verificata senza una motivazione tecnica.

# 8. CONTINUITÀ DEI DUE FILONI

Mantenere sempre due posizioni di avanzamento indipendenti.

## FILONE A — GUI & STUDIO

Documento:

`docs/execution/01_GUI_STUDIO.md`

Registrare:

- ultimo step completato;
- step corrente;
- prossimo step;
- componenti GUI interessati;
- API coinvolte;
- test e verifiche.

## FILONE B — ENGINE & AUDIO CHAIN

Documento:

`docs/execution/02_ENGINE_AUDIO_CHAIN.md`

Registrare:

- ultimo step completato;
- step corrente;
- prossimo step;
- componenti Engine interessati;
- stato della catena audio;
- test C++ e Python pertinenti;
- dipendenze.

## CPU RESOURCE MANAGER

Documento:

`docs/execution/03_CPU_RESOURCE_MANAGER.md`

Registrare separatamente:

- rilevamento hardware;
- topologia CPU;
- assegnazione thread/core;
