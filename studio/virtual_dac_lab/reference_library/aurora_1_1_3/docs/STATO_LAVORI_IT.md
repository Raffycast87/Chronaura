# AURORA Virtual DAC Lab — stato lavori patch 1.1.1

## Base e protezioni
- Base: pacchetto AURORA Virtual DAC Lab v1.1.
- ChronAura 2.1 e configurazione live non modificati.
- Nessun filtro attivo sostituito e nessuna compensazione E30 abilitata.
- I 16 kernel FIR rimangono invariati rispetto alla base.

## Lavoro completato in questa patch
- Corretto il riquadro del tempo per la figura dCS Vivaldi Apex F1: raster previsto 600×428; x=79..583 per 0..4 ms; y=11..391.
- Aggiunto messaggio di calibrazione esplicito nei metadati della pipeline generale.
- Integrato un pilota indipendente che lavora esclusivamente sull'immagine locale e rifiuta immagini con dimensioni diverse.
- Conservata una preview ricalibrata in `data/reports/dcs_f1_review_v2/`, con stato dichiarato di preview e non validazione hardware.
- Aggiunti test di regressione sulla calibrazione, sui CSV e sull'assenza della sorgente.
- Aggiunti rapporto di revisione, manifest e record di validazione.

## Verifiche eseguite nell'ambiente di build
- `python -m unittest discover -s tests -v`: 10 test PASS.
- `python -m compileall -q scripts tests`: PASS.
- `python scripts/verify_profiles.py`: 16 profili, 0 errori per finitezza, guadagno d'interpolazione e continuità polifase.
- Integrità del pacchetto ZIP: PASS.

Queste verifiche non sono una validazione fisica del DAC e non provano che i profili emulino dispositivi commerciali.

## Blocco residuo per l'end-to-end F1
L'immagine sorgente originale non è inclusa nell'archivio di progetto e il tentativo di acquisirla nell'ambiente di build è fallito. La preview inclusa deriva da punti già estratti e ricalibrati; non è presentata come nuova estrazione indipendente.

### Prossimo passo
1. Mettere il JPEG originale Stereophile `dcs_vivaldi_f1_output.jpg` in `data_sources/pilot_dcs_f1_source/`.
2. Eseguire `run_dcs_f1_pilot.bat` oppure `python scripts/digitize_dcs_f1_pilot.py`.
3. Ispezionare `*_pixel_audit.png` per la traccia sui pixel originali e `*_reference_vs_reconstruction.png` per la curva ricalcolata.
4. Solo se il tracciamento è plausibile, aggiornare i risultati canonici; mantenere la provenienza come misura analogica d'uscita e non convertirla in FIR interno dCS.

## Roadmap dopo F1
1. Audit visivo e calibrazione di ogni fonte, poi estensione controllata agli altri grafici.
2. Distinzione formale fra `source trace`, interpolazione della traccia, curva modello e kernel FIR eseguibile.
3. Completamento Curve Lab e relative metriche di fitting con incertezza esplicita.
4. Sample Bench con ground truth sintetico e misure di errore sub-campione.
5. Solo successivamente, prototipo multiscala/frattale per la filosofia Chronos + Aurora, confrontato contro sinc/FIR di riferimento.
