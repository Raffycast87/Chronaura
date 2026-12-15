# Report storico — linea sorgente Engine Revision L (pre-RC3)

**Classificazione: DEVELOPMENT CANDIDATE — NO-GO per installazione e per qualifica fisica.**

Baseline: archivio Revision K verificato (SHA-256 `8c6b80c13d8980d4e3cd0fbb2417a355a85efa3eeee10a17137f6fa49839b979`, 409 file, 2.898.220 byte non compressi). La directory di riferimento separata non è stata modificata intenzionalmente.

## Modifiche effettivamente applicate in questa overlay

1. Aggiunto `src/clock_domain_guard.hpp`: stati `shared_proven`, `independent`, `unknown`; unknown è fail-closed. La sola stringa di configurazione non costituisce prova di clock condiviso.
2. Integrato l'interlock nel motore dopo la negoziazione ALSA: il Direct strict è rifiutato perché l'adapter ALSA attuale non espone una prova trusted di clock condiviso. L'engine propone esplicitamente `direct_asrc=on`. Questo evita di scambiare l'uguaglianza del sample rate nominale per sincronizzazione.
3. Configurazione numerica: rifiuto di chiavi duplicate, parsing numerico con consumo completo del valore, rifiuto di NaN/Inf e range per i parametri numerici principali; validazione stretta dei booleani principali.
4. Aggiunti test fake per interlock Direct strict e rifiuto di NaN/chiavi duplicate.
5. Aggiornato il runner `direct-engine-fake-test` per includere i nuovi test.

## Matrice delle 14 disposizioni

| # | Stato | Evidenza / limite residuo |
|---|---|---|
| 1 | PARZIALE | Modello enum presente; il backend non produce ancora evidenza trusted e telemetria persistente dei tre stati. |
| 2 | PARZIALE | Hard interlock operativo per unknown/independent; non esiste ancora un percorso trusted per provare shared-proven. |
| 3 | PARZIALE | Avvio strict bloccato e proposta ASRC; transizioni runtime senza transitori non implementate. |
| 4 | PARZIALE | Guard separato; interfaccia ASRC/clock/FIR non ancora unificata end-to-end. |
| 5 | MANCANTE | Non esiste ancora gate universale per risposta completa, L1, step overshoot, headroom, import/export/runtime. |
| 6 | MANCANTE | Non è stato aggiunto un qualificatore formale completo di tutti i modulatori. |
| 7 | MANCANTE | Nessun benchmark target valido per ogni tuple completa e nessun enforcement equivalente in systemd. |
| 8 | MANCANTE | Il motore C++ non verifica manifest firmato/hash su ogni load/hot-swap. La verifica lato Studio non sostituisce quella runtime. |
| 9 | MANCANTE | Import staging immutabile e protocollo anti-TOCTOU non ancora completati. |
| 10 | NON CONFORME | Restano riferimenti specifici in cataloghi, profili, UI, documentazione e storico. Le note/licenze obbligatorie non vanno cancellate: le attribuzioni legalmente richieste devono essere conservate. |
| 11 | MANCANTE | Il percorso FIR/ASRC contiene ancora possibilità di resize; i rilasci di oggetti complessi non sono tutti differiti al control thread. |
| 12 | PARZIALE | Parser più rigoroso sui parametri principali; manca schema completo, limiti di tutte le chiavi, core ID validato contro cpuset reale, ppm/periodi e policy per chiavi sconosciute. |
| 13 | PARZIALE | Aggiunti test unknown clock / strict block / NaN / duplicate key; restano drift bidirezionale, timestamp stale, FIFO bounds, hot-swap, manifest alterati e overflow numerici. |
| 14 | MANCANTE | Header ALSA reale non presente nell'ambiente di build (`/usr/include/alsa/asoundlib.h` assente); nessuna build reale ALSA né prova hardware o rollback sul target. |

## Test eseguiti in questo ambiente

- `clock-domain-guard-test`: PASS.
- `make fake`: PASS (motore con backend simulato compilato).
- `direct-path-test`: PASS (test DSP unitario preesistente).
- `test_direct_engine_fake.sh`: PASS con ASRC attivo.
- `test_direct_reject_mismatch_fake.sh`: PASS.
- `test_direct_strict_clock_block_fake.sh`: PASS: stesso sample rate nominale, clock unknown, zero frame scritti, exit 78.
- `test_config_strict_fake.sh`: PASS: NaN e chiavi duplicate rifiutate.
- `bash -n` sugli script installer/preflight: PASS.

Questi risultati sono test software/fake ALSA. **Non** sono test fisici, non misurano jitter in secondi, non dimostrano il comportamento di clock reali e non qualificano il budget realtime del target.

## Nota di stato successiva — Revision T audit

Le descrizioni in questo report di una proposta `direct_asrc=on` e del test fake Direct con ASRC attivo sono uno snapshot storico, superato dal codice corrente. L'adapter ALSA non fornisce evidenza attendibile di clock condiviso; il runtime rifiuta quindi il Direct strict e non integra la primitiva ASRC nel percorso Direct. Il messaggio fuorviante è stato rimosso e il test fake aggiornato per verificare il fail-closed e l'assenza di output. La nuova versione del test **non è stata eseguita** in questo workspace Windows; non riutilizzare i vecchi PASS come evidenza del comportamento corrente.

## Vincoli di neutralità e licenze

La neutralizzazione deve rimuovere marchi e tuning nominativi dai componenti di prodotto e dai default. Non si devono cancellare copyright notice, licenze o attribuzioni obbligatorie di codice terzo: la conformità legale richiede conservarle. La neutralizzazione completa del repository non è ancora stata eseguita.

## Decisione

**NO-GO. Non installare. Non sostituire la versione stabile.** Questa overlay è una prima correzione di sicurezza, non la consegna finale richiesta. Le disposizioni 5–11 e 14 restano bloccanti; anche le parti parziali devono essere completate e qualificate prima di una release candidate installabile.


## Runner

Eseguire `bash tests/run_revision_l_candidate.sh` per le suite software integrate. Anche un eventuale PASS complessivo del runner non equivale al superamento delle 14 disposizioni: la matrice sopra resta la fonte di verità per i gate ancora mancanti.
