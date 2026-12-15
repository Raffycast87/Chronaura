# Revisione calibrazione dCS Vivaldi Apex F1 — AURORA Lab patch 1.1.1

## Esito
La calibrazione temporale della figura dCS F1 nel digitizer generale è stata corretta. Il riquadro temporale di riferimento per il raster originale 600×428 è stato impostato ai centri visibili x=79 px (0 ms) e x=583 px (4 ms), con riquadro verticale manuale y=11..391 px.

La calibrazione precedente usava x=73..584 px e riportava il picco principale a circa 2434,44 µs. La revisione ricalibrata lo colloca a circa 2420,63 µs. È una correzione dell'asse tempo applicata ai punti estratti, non una misura nuova della risposta fisica e non una prova di emulazione del dCS.

## Artefatti inclusi
- `scripts/digitize_published_curves.py`: configurazione generale aggiornata.
- `scripts/digitize_dcs_f1_pilot.py`: pilota isolato, locale, riproducibile, con controlli su dimensioni raster, CSV, valori finiti e PNG.
- `data/reports/dcs_f1_review_v2/`: CSV e grafico di anteprima ricalibrati ottenuti dalla revisione precedente.

## Stato epistemico
I CSV e il PNG in `data/reports/dcs_f1_review_v2/` sono una **anteprima di revisione** costruita riutilizzando la traccia precedente con asse temporale corretto. Non sostituiscono l'audit finale da ripetere sull'immagine sorgente originale locale. Il round-trip PCHIP misura soltanto la ricampionatura dei punti già estratti, non l'accuratezza del tracciamento pixel e non la differenza dalla risposta hardware.

La figura Stereophile è una risposta impulsiva misurata all'uscita analogica dell'intero DAC. Non va promossa a coefficienti FIR interni dCS, né usata direttamente come filtro per pretendere una replica fisica attraverso il Topping E30.

## Riproduzione del pilota su Windows
1. Inserire l'immagine originale non modificata `dcs_vivaldi_f1_output.jpg` in `data_sources/pilot_dcs_f1_source/`.
2. Verificare che sia il raster originale 600×428 px; lo script rifiuta dimensioni diverse perché la calibrazione è specifica.
3. Eseguire `python scripts\digitize_dcs_f1_pilot.py` dalla cartella di progetto.
4. Ispezionare `*_pixel_audit.png` e `*_reference_vs_reconstruction.png` nella nuova directory `data_extracted/pilot_dcs_f1/<timestamp>/plots/`.
5. Accettare la traccia soltanto dopo controllo visivo di assi, picco e lobi; nessuna compensazione E30 viene attivata.

Il pilot non scarica la fonte da internet e non modifica i kernel esistenti. La mancanza dell'immagine produce un errore esplicito prima di creare una nuova directory di esecuzione.
