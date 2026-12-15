# DSD nonlinear endurance soak – 17/11/2026

| Profilo | Rate input | Durata | RT factor | Max v | Max stato | Esito |
|---|---:|---:|---:|---:|---:|---|
| ca.ref.05 | 352800 Hz | 120 s | 0.279x | 1.3892 | 3625.55 | PASS |
| ca.temporal.07 | 352800 Hz | 30 s | 0.775x | 1.6448 | 13.03 | PASS |
| ca.dynamic.05 | 352800 Hz | 30 s | 0.730x | 1.5153 | 3.94 | PASS |
| ca.multistage.32 | 352800 Hz | 30 s | 0.598x | 0.5654 | 1.40 | PASS |
| ca.feedback.05 | 352800 Hz | 30 s | 0.293x | 0.3177 | 0.97 | PASS |
| ca.ref.05 | 705600 Hz | 120 s | 0.278x | 1.3917 | 3447.60 | PASS |
| ca.temporal.07 | 705600 Hz | 30 s | 0.791x | 1.6369 | 15.15 | PASS |
| ca.dynamic.05 | 705600 Hz | 30 s | 0.742x | 1.5143 | 3.89 | PASS |
| ca.multistage.32 | 705600 Hz | 30 s | 0.579x | 0.5634 | 1.50 | PASS |
| ca.feedback.05 | 705600 Hz | 30 s | 0.295x | 0.3183 | 1.11 | PASS |

## Interpretazione

- Tutte le 10 combinazioni hanno completato il percorso stereo halfband → modulatore → DoP256 senza fault e con marker/padding corretti.
- `ca.ref.05` presenta stati interni molto maggiori degli altri profili: 3.626e3 a x8 e 3.448e3 a x16, con limite di fault corrente 1e4. Il valore è finito e non mostra crescita monotona in questi soak, ma richiede ancora analisi strutturale dedicata.
- `ca.temporal.07` è il profilo più costoso nel benchmark di throughput; sul host di laboratorio rimane sotto 0.80x in questo soak, ma non è una misura VM42.
- Questi risultati non dimostrano stabilità non lineare globale né endurance multi-ora. Stato: `ADVANCED_SOAK_PASS`, non `GO_PRODUCTION`.

## Limiti

- Stimolo deterministico limitato, nessuna prova casuale illimitata o full-scale sostenuta.
- `ca.ref.05`: 120 s per rate; altri profili: 30 s per rate.
- Host AMD EPYC virtualizzato; nessuna inferenza diretta sul Celeron 2957U.
- Necessario soak multi-ora e prova su VM42/ALSA reale.
