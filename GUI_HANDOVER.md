# ChronAura Studio — Handover Specifico per la Riprogettazione GUI

**Data:** 2026-12-03  
**Ambito:** Riprogettazione grafica e consolidamento strutturale dell'interfaccia web di **ChronAura Studio** (`studio/index.html`, `studio/assets/css/`, `studio/assets/js/`).  
**Target di esecuzione:** Linux (Control Plane separato dall'Engine audio realtime C++). Sviluppo e preview Sandbox su Windows tramite Python WinPython portabile (`D:\RAFFAELE\STRUMENTI SVILUPPO\WPy64\python-3.12.4.amd64\python.exe`).

---

## 1. Mappa delle Sottocartelle e dei File GUI

### Struttura principale del repository
- `.clinerules/` — Regole architetturali per gli agenti (`03-control-plane.md`, `04-orchestratore.md`).
- `studio/` — Control Plane Python, server HTTP/HTTPS (`server.py`), controller (`studio/controllers/`), Virtual DAC Lab (`studio/virtual_dac_lab/`), workspace (`studio/workspace/`), test (`studio/tests/`) e frontend web:
  - `studio/index.html` — Shell principale e markup dei pannelli (attualmente 392 ID univoci, 12 pannelli DOM).
  - `studio/assets/js/studio.js` — Logica frontend, polling, binding controlli, gestione Sandbox, navigazione `renderWorkspaceTabs()`.
  - `studio/assets/js/physical_patchbay.js` — Logica UI per la Patchbay fisica/virtuale.
  - `studio/assets/css/` — Fogli di stile attuali.
  - `studio/assets/images/` — Icone e asset grafici.
  - `studio/manifest.webmanifest`, `studio/sw.js`, `studio/icon.svg` — PWA manifest, service worker e icona.
- `docs/` e `docs/virtual-dac-lab/` — Documentazione tecnica e specifiche Virtual DAC Lab.
- `dsp-evolution/` — Engine C++ realtime, filtri, profili, script e test CMake/CTest (fuori dal perimetro di modifica GUI).
- `tests/` — Test di integrazione, piattaforma e Virtual DAC Lab.

---

## 2. Documenti `.md` Analizzati e Riferimenti

I requisiti e lo stato attuale della GUI derivano dai seguenti documenti del progetto:
- **Contratti e Architettura Control Plane:**
  - `studio/CONTROL_API.md` — Contratto completo API v1 (`/api/v1/*`), semantica periferiche, persistenza staged/simulation, sicurezza LAN, Sandbox Engine.
  - `studio/ARCHITECTURE.md` — Separazione Control Plane vs Audio Data Plane, pipeline DSP RC3, diagnostica, thread placement e stato di qualifica.
  - `studio/README_STUDIO.md` — Guida operativa Studio.
  - `.clinerules/03-control-plane.md` — Vincoli su `studio/server.py`, protocollo pipe PCM worker, conservazione contratti API.
  - `.clinerules/04-orchestratore.md` — Vincolo interprete WinPython, test incrementali, divieto di codice Windows nei sorgenti di produzione (`studio/*.py`, `dsp-evolution/**`).
- **Consolidamento e Audit GUI:**
  - `GUI_CONSOLIDATION_PROGRESS_2026-12-02_IT.md` — Stato dell'ultima tranche: introduzione dei 4 ambienti (`Rack`, `Config`, `AudioLab`, `System`), barra contestuale filtrata per Base/Advanced, 12 pannelli ancora separati nel DOM.
  - `GUI_CONSOLIDATION_STATUS_2026-12-01_IT.md` — Checkpoint precedente e lista delle integrazioni strutturali ancora aperte.
  - `GUI_CONSOLIDATION_COORDINATION_2026-12-01_IT.md` — Coordinamento consolidamento GUI.
  - `AUDIT_GUI_REV_T.md` e `CHRON AURA_GUI_AUDIT.md` — Audit dettagliato di schermate, controlli, stati (`SIMULATO`, `STAGED`, `APPLICATO`, `RUNTIME/NEGOZIATO`, `NON DISPONIBILE`, `NON IMPLEMENTATO`, `ERRORE`), navigazione mobile (< 700 px) e checklist P0/P1/P2.
- **Piani e Guide Sandbox:**
  - `PLAN_P5_UI_VDL.md` — Piano UI per Virtual DAC Lab.
  - `RC3_ALPHA_SANDBOX_GUIDE_IT.md`, `SANDBOX_QUICKSTART_IT.md` — Uso della modalità Sandbox.

---

## 3. Stato Attuale della GUI (Punto di Partenza)

- **Navigazione:** 4 pulsanti laterali principali:
  1. **Rack** (panoramica, ingresso, uscita, periferiche, patchbay Advanced)
  2. **Config** (DSP, profili, componenti)
  3. **AudioLab** (Audio Lab, Virtual DAC Lab, test/qualifica)
  4. **System** (sistema, Hardware Advisor)
- **Limite attuale:** I 4 ambienti sono una navigazione di livello superiore sopra i **12 pannelli legacy** rimasti nel DOM di `studio/index.html`. La migrazione grafica non ha ancora fuso fisicamente i pannelli in 4 schermate coerenti e moderne.
- **Modalità Base vs Advanced:** `renderWorkspaceTabs()` filtra i pannelli non disponibili in Base e nasconde la barra contestuale se resta una sola destinazione.

---

## 4. Vincoli Architetturali e Contratti da Preservare

1. **Contratti API (`studio/CONTROL_API.md`):** Non modificare endpoint, payload JSON o codici di stato HTTP di `/api/v1/*` (`health`, `simulation`, `capabilities`, `devices`, `status`, `telemetry`, `config`, `advisor`, `safety`, `profiles`, `config/staged`, `control`, `analyzer/mode`, `config/apply`, `engine/start|stop`, `simulation/engine/*`).
2. **Stati e Veridicità dei Dati:**
   - Distinguere sempre visivamente `SIMULATO`, `STAGED`, `APPLICATO`, `RUNTIME/NEGOZIATO`, `NON DISPONIBILE (N/D)`, `NON IMPLEMENTATO` ed `ERRORE`.
   - Non mostrare mai valori sintetici o dedotti (es. rate/lock/CPU per core) se non pubblicati dal runtime.
   - In Sandbox, `/api/v1/config/apply`, `/api/v1/engine/*`, `/api/v1/control` e `/api/v1/analyzer/mode` rispondono `409`: i relativi controlli devono risultare disabilitati/marcati.
3. **Polling & Dirty State:** Il refresh periodico non deve sovrascrivere campi modificati dall'utente (dirty) o menu aperti.
4. **Separazione Offline/Runtime:** Virtual DAC Lab e il denoiser log-MMSE sono strumenti offline in quarantena (`runtime_eligible=false`); non devono apparire come controlli DSP realtime.
5. **Responsive & Mobile:** Preservare il drawer mobile (< 700 px), chiusura via backdrop/Esc, selettore Base/Advanced accessibile e zero overflow orizzontale.

---

## 5. Obiettivi e Visione della Riprogettazione Grafica

- **Stile Grafico (Ispirazione DarkOne — foobar2000):**
  - Estetica **dark minimalista ad alto contrasto** ispirata alla skin *DarkOne* di foobar2000: superfici nero/antracite opache, bordi sottili e netti, tipografia tecnica leggibile (monospace per valori numerici, rate, bit, dB e stati) e accenti cromatici calibrati solo per gli elementi attivi, i meter e gli stati critici.
  - Zero decorazioni superflue, ombre pesanti o card ridondanti: look da console audio/strumento di misura pulito e moderno.
- **Principio guida (Anti-affollamento):** La GUI attuale espone troppe informazioni contemporaneamente. La nuova interfaccia deve essere **essenziale e leggibile**: pannelli principali semplici e operativi, senza muri di testo o tabelle dense sempre visibili.
- **Architettura a Maschere e Sottomaschere:** Ogni ambiente (`Rack`, `Config`, `AudioLab`, `System`) presenta solo i controlli primari; i dettagli tecnici, i parametri avanzati e le configurazioni secondarie vivono in **sottomaschere** (modali, drawer laterali o pannelli espandibili su richiesta).
- **HUD in Sovraimpressione:** Un **HUD (Heads-Up Display) in sovraimpressione** non invasivo ma sempre accessibile segnala in tempo reale errori, check di preflight/Safety Interlock e stati globali (`SIMULATO`, `STAGED`, `APPLICATO`, `RUNTIME`, `N/D`, `ERRORE`), evitando di duplicare banner e box di stato dentro ogni singolo pannello.
- **Design System Unificato:** Riprogettare CSS/layout (`studio/assets/css/`) con gerarchia visiva chiara, badge di stato uniformi e distinzione netta tra hard block, warning e info.
- **Fusione Strutturale nei 4 Ambienti:** Consolidare progressivamente i 12 pannelli legacy nelle 4 viste pulite, mantenendo intatti i binding JS o aggiornando in sincrono `studio.js` e i test DOM.
- **Flusso di Recovery Esplicito:** Rendere chiaro il recupero da configurazioni staged non valide o bloccate dal Safety Interlock.

---

## 6. Verifiche Richieste Dopo Ogni Modifica GUI

- Sintassi JS: `node --check studio/assets/js/studio.js` e `node --check studio/assets/js/physical_patchbay.js`
- Audit DOM: zero ID duplicati in `studio/index.html`
- Test Python mirati (con WinPython): `pytest studio/tests/ -q`
- Avvio Sandbox locale su Windows: `CHRONAURA_STUDIO_HOST=127.0.0.1`, `CHRONAURA_STUDIO_PORT=8080`, verifica `GET /api/v1/health` → `200 OK` e QA visiva desktop/mobile nel browser.
