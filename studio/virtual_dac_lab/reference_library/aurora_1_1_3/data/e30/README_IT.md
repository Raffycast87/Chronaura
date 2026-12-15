# Modello del Topping E30 nella catena AURORA

## Ciò che è documentato

- L'E30 originale accetta PCM USB fino a 768 kHz/32 bit e offre sei filtri PCM tramite il chip AK4493: Sharp Roll-Off, Slow Roll-Off, Short Delay Sharp, Short Delay Slow, Super Slow e Low Dispersion Short Delay.
- Le specifiche AK4493 descrivono i filtri come filtri digitali con bande passanti/di stop che scalano con `fs`. Con ingresso a 705,6 kHz, la banda audio 0–20 kHz ricade molto all'interno della regione di passaggio dei filtri documentati; i filtri interni dell'E30 non vanno quindi usati come sostituti del filtro virtuale AURORA.
- Una misura pubblicata di risposta complessiva E30 a 192 kHz indica circa -1 dB a 47 kHz. Questa misura comprende la configurazione a 192 kHz e non costituisce una curva analog-only riutilizzabile direttamente a 705,6 kHz. Reference Audio Analyzer pubblica inoltre rapporti separati per E30 F1–F6, con grafici di risposta in frequenza e impulso; in questa versione non sono stati estratti e validati i loro dati numerici grezzi.

## Ciò che non è documentato abbastanza

Non disponiamo di una curva pubblica completa e calibrata della sola sezione analogica dell'E30, né della sua risposta complessa (modulo + fase) a 705,6 kHz. Senza queste informazioni non è corretto dichiarare che sia stata ottenuta una compensazione esatta del singolo esemplare.

## Decisione di progetto

1. Bloccare lo stesso filtro PCM dell'E30 per tutti gli ascolti (come punto di partenza: F-3, Short Delay Sharp, impostazione predefinita riportata nel manuale). Annotarlo nel report di ogni test.
2. Non applicare un'inversa ricavata direttamente dalla risposta totale misurata a 192 kHz: confonderebbe il filtro digitale che cambia con `fs` con il percorso analogico.
3. Finché non troviamo una curva analog-only adatta, la compensazione E30 numerica resta **non applicata**. Il modello d'uscita provvisorio è identità in ampiezza nella banda utile, come ipotesi prudente, non come misura dell'unità.
4. Se viene recuperata una curva analog-only, il tool `scripts/compensate_e30_magnitude.py` crea un'equalizzazione inversa limitata a ±1 dB (configurabile), sfumata verso 0 dB prima di 22,05 kHz. Corregge il modulo soltanto, non la fase. È obbligatorio fornire un metadata JSON con fonte e conferma di controllo umano; il tool rifiuta deliberatamente una curva del DAC completo a 192 kHz.

## Fonti

- AK4493 datasheet / product brief: https://www.digikey.it/htmldatasheets/production/2904674/0/0/1/ak4493eq.pdf
- Topping E30 manual (six PCM filters and 768-kHz USB input): https://docs.picoreplayer.org/projects/add-topping-e30-usb-dac/topping-e30-manual/
- Hi-Fi World May 2021 E30 measured performance (full-DAC response at 192-kHz input, not an analog-only curve): https://www.worldradiohistory.com/UK/Hi-Fi-World/2021/Hi-Fi-World-2021-05.pdf
- Reference Audio Analyzer reports for E30 F1–F6 (physical-device black-box measurements, figures require numerical extraction and condition verification): https://reference-audio-analyzer.pro/en/report/dac/topping-e30-f1.php through https://reference-audio-analyzer.pro/en/report/dac/topping-e30-f6.php
- Review corroborating USB PCM 768-kHz support and six AK4493 filters: https://www.thephonograph.net/topping-e30-review/
