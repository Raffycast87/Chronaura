# Control API — draft 0.1

Questa è una bozza di contratto, non un server implementato.

- `GET /api/v1/capabilities`: capacità rilevate (CPU ISA, backend, device, formati realmente supportati).
- `GET /api/v1/status`: stato engine, stato stream, timestamp e provenienza.
- `GET /api/v1/telemetry`: metriche CPU/thread, xrun, buffer, clock, tempi di elaborazione.
- `GET /api/v1/config`: configurazione attiva e configurazione richiesta, tenute distinte.
- `PUT /api/v1/config/staged`: prepara una configurazione senza applicarla immediatamente.
- `POST /api/v1/config/apply`: applica in modo controllato al confine di blocco audio.
- `POST /api/v1/engine/start` e `/stop`: supervisione del servizio, non controllo dal thread DSP.

Ogni valore deve contenere almeno: `value`, `unit`, `source`, `state`, `timestamp`. Stati ammessi: `measured`, `kernel`, `negotiated`, `configured`, `estimated`, `unavailable`.

Sicurezza: bind localhost per default, autenticazione token, validazione stretta, niente shell command costruiti dalla GUI. Il Data Plane non deve mai effettuare chiamate HTTP.
