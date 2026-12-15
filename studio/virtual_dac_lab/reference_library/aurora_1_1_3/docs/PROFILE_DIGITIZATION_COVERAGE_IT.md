# AURORA — copertura della digitalizzazione delle curve pubblicate

**Release di lavoro:** 1.1.2 — estensione del digitizer multi-profilo  
**Stato:** configurazioni e test automatici pronti; estrazione pixel delle fonti remote richiede il download locale e l'audit visivo dei PNG generati.

## Principio di validazione

Il digitizer estrae una traccia da un'immagine raster pubblicata e la interpola su una griglia temporale più fitta. Questo non ricrea i pixel mancanti e non prova che la curva corrisponda al dispositivo fisico. La metrica round-trip confronta l'interpolazione con i punti appena estratti, non la curva AURORA con il DAC misurato.

- Le immagini Chord, dCS e MSB incluse qui rappresentano la **risposta analogica misurata all'uscita del DAC completo**. Non sono dump dei coefficienti FIR interni.
- Le immagini CS43198 sono risposte combinate del filtro digitale riportate nel datasheet del chip. Non sono una tabella dei coefficienti factory e non separano automaticamente tutti gli stadi della catena interna.
- Curve di risposta in frequenza non vanno processate dal digitizer d'impulso. Per ricostruire una risposta impulsiva da una magnitudine senza fase manca informazione: non si può inventare la fase.
- Tutti i PNG `*_pixel_audit.png` devono essere rivisti a vista prima di accettare una curva. Le calibrazioni marcate provvisorie sono solo candidati.

## Curve d'impulso configurate in questa release

| Profilo | Fonte / figura | Dominio | Stato configurazione |
|---|---|---|---|
| Chord DAVE | Stereophile, Fig. 1 | Uscita analogica, 44,1 kHz | Configurato; x/y da verificare in audit |
| dCS Vivaldi Apex F1 | Stereophile, Fig. 1 | Uscita analogica, 44,1 kHz | Calibrazione x rivista su raster 600×428; nuova estrazione richiede immagine sorgente |
| dCS Vivaldi Apex F5 | Stereophile, Fig. 2 | Uscita analogica, 44,1 kHz | Configurato; audit necessario |
| MSB Diamond F1 | Stereophile, Fig. 1 | Uscita analogica, 44,1 kHz | Forma normalizzata; riquadro x provvisorio |
| MSB Diamond F3 / Lanczos 3 | Stereophile, Fig. 2 | Uscita analogica, 44,1 kHz | Forma normalizzata; riquadro x provvisorio |
| MSB Diamond F4 / Minimum Phase | Stereophile, Fig. 3 | Uscita analogica, 44,1 kHz | Forma normalizzata; riquadro x provvisorio |
| CS43198 single-speed Fast / linear | Datasheet, p. 125, Fig. 9-21 | Risposta combinata filtro digitale | Configurato; audit necessario |
| CS43198 single-speed Fast / minimum phase | Datasheet, p. 125, Fig. 9-22 | Risposta combinata filtro digitale | Configurato; audit necessario |
| CS43198 single-speed Slow / linear | Datasheet, p. 124, Fig. 9-15 | Risposta combinata filtro digitale | Configurato; audit necessario |
| CS43198 single-speed Slow / minimum phase | Datasheet, p. 124, Fig. 9-16 | Risposta combinata filtro digitale | Configurato; audit necessario |
| CS43198 double-speed Slow / linear | Datasheet, p. 126, Fig. 9-27 | Risposta combinata filtro digitale | Configurato; calibrazione indicata come candidata da verificare |
| CS43198 double-speed Slow / minimum phase | Datasheet, p. 126, Fig. 9-28 | Risposta combinata filtro digitale | Configurato; calibrazione indicata come candidata da verificare |

Le fonti bibliografiche principali sono le misure Chord DAVE, dCS Vivaldi Apex e MSB Diamond DAC IV di Stereophile e il datasheet Cirrus Logic CS43198 DS1156F2. La digitalizzazione non equivale all'acquisizione di un segnale analogico originale, né alla disponibilità dei coefficienti proprietari.

## Profili che richiedono una procedura diversa o dati aggiuntivi

| Profilo | Perché non è incluso nel digitizer d'impulso in questa versione | Prossima azione corretta |
|---|---|---|
| dCS Vivaldi Apex F2/F3/F4 | Non c'è una figura impulsiva separata nelle fonti esaminate; l'articolo descrive soprattutto le differenze qualitative e le risposte in frequenza | Implementare il digitizer di risposta in frequenza e tracciare le figure effettivamente pubblicate, senza sintetizzare un impulso dai soli valori in dB |
| dCS Vivaldi Apex F6 | La fonte descrive F6 come impulsivamente identico a F1 | Registrare alias/provenienza di F1, niente duplicazione artificiale dei dati pixel |
| MSB Diamond F2 | La fonte dice che è molto simile a F1 ma non presenta una figura impulsiva distinta | Tenere separata la descrizione testuale; nessuna curva pixel inventata |
| ROHM BD34301EKV Sharp / Slow | Il datasheet presenta risposta in frequenza, non una curva impulsiva nei grafici identificati | Digitizer separato per asse frequenza, con frequenza di prova e scala dB esplicite |
| Philips SAA7220 + TDA1541A | La documentazione reperita descrive oversampling 4× e struttura FIR equivalente a circa 120 tap, ma non sono stati verificati coefficienti factory completi né una figura digitale sufficientemente calibrata | Conservare il proxy storico come architettura ispirata; non etichettarlo come filtro originale |
| Topping E30, F1–F6 | Le pagine di misura esterna hanno grafici dinamici e i dati numerici/condizioni non sono ancora estratti e confrontati | Acquisire i dati delle misure del dispositivo, verificare sample rate e dominio; non usare una curva misurata a 192 kHz come inversa per 705,6 kHz |

## Esito della prova d’esecuzione nel pacchetto

La prova eseguita in ambiente di preparazione il 29 ottobre 2026 è stata bloccata dalla risoluzione DNS per tutte le 12 fonti configurate: 0 nuovi tracciamenti pixel sono stati prodotti in quella sessione. La configurazione, la gestione dei fallimenti, il test end-to-end su un impulso sintetico e la validazione dei 16 kernel sono passati. Questo significa che l’infrastruttura è pronta, non che le figure remote siano già state digitalizzate e approvate. I dettagli sono in `data/reports/pixel_digitization_run_20261029.json` e `data/reports/patch_1_1_2_validation.json`.

## Esecuzione

```powershell
python -m pip install -r requirements.txt
python scripts\digitize_published_curves.py
```

Lo script scarica le immagini/JPG e il PDF Cirrus quando non sono già nella cache locale. Registra il risultato per ciascun profilo: un download o una calibrazione non validi blocca quel profilo, ma non interrompe l'intero lotto. Gli output sono generati in `runs/<run_id>/` e includono sorgenti estratte, tracce ricampionate, riepilogo JSON/CSV, errori e grafici di audit.

Non importare automaticamente le tracce risultanti nel catalogo FIR o in ChronAura: molte sono risposte analogiche complete o curve del filtro combinato, non coefficienti di interpolazione. Nessuna modifica viene applicata a ChronAura 2.1.


## Nota sulle dimensioni dei raster

Le figure JPEG Stereophile sono calibrate tramite coordinate pixel esplicite del riquadro del grafico. L'altezza complessiva del JPEG può cambiare perché la pagina aggiunge spazio/canvas sotto la figura; non si deve scalare verticalmente il riquadro in base all'altezza totale. Una variazione della larghezza o un riquadro fuori immagine blocca ancora il profilo. Le pagine PDF Cirrus restano calibrate con coordinate normalizzate sulla pagina renderizzata.
