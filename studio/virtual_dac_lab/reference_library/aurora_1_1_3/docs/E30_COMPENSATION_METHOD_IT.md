# AURORA v1.1 — Strategia di compensazione rispetto al Topping E30

## Obiettivo

Un profilo desiderato `H_target(f)` applicato prima dell'E30 produce, in prima approssimazione, `H_out(f) = H_target(f) × H_E30(f)` sulla banda d'interesse. Per ottenere il target sarebbe necessario `H_pre(f) = H_target(f) / H_E30(f)`. Un'inversa stabile richiede la risposta complessa o, almeno, una curva di ampiezza compatibile con la stessa configurazione di campionamento. Un'inversa esatta non è possibile da un'unica misura di modulo a una diversa frequenza di campionamento.

## Risultato chiave per il nostro flusso 44,1 → 705,6 kHz

L'E30 accetta PCM USB fino a 768 kHz. Il suo AK4493 usa uno fra sei filtri PCM. Le specifiche AKM indicano che passband/stopband scalano con la frequenza di campionamento. Esempi derivati dalle specifiche:

- Short Delay Sharp: banda passante dichiarata fino a 20 kHz a 44,1 kHz; scalata per 16, il bordo teorico è circa 320 kHz a 705,6 kHz.
- Slow Roll-Off: bordo di banda passante dichiarato a 35,2 kHz a 192 kHz; scalato a 705,6 kHz dà circa 129,36 kHz.

Queste sono estrapolazioni della sezione digitale, non misure dell'uscita analogica E30 a 705,6 kHz. Mostrano però che non si può applicare alla cieca la curva totale del DAC misurata a 192 kHz: il filtro PCM interno ha una risposta diversa a 705,6 kHz. La sezione analogica rimane e non è caratterizzata in modo completo da dati pubblici in ampiezza e fase per la condizione richiesta. Reference Audio Analyzer contiene sei rapporti di misure black-box dell’E30 (F1–F6), ma in questa release i grafici dinamici non sono stati estratti in dati numerici verificati; recuperare quei dati è il prossimo percorso prioritario.

## Stato di compensazione

- `E30_DIGITAL_FILTER`: descritto per caratteristiche pubbliche; coefficenti originali non disponibili, risposta passband scalata.
- `E30_ANALOG_PATH`: non identificato in modo completo; una misura pubblicata della risposta totale a 192 kHz è un vincolo qualitativo, non una curva analog-only.
- `E30_COMPLEX_TRANSFER_705K6`: non disponibile da fonti pubbliche verificate al momento.
- `AURORA_E30_COMPENSATION`: non applicata per impostazione predefinita. È una scelta deliberata per evitare una compensazione inventata.

## Tool aggiunto

`scripts/compensate_e30_magnitude.py` implementa l'inversa regolarizzata **solo sul modulo** quando in futuro sia disponibile una curva analog-only da fonte pubblica e digitalizzata. Richiede un CSV `frequency_hz,gain_db` e un JSON di metadati con `response_scope=analog_only_magnitude`, `target_chain_sample_rate_hz=705600`, `source_url`, `digitization_method` e `curve_reviewed_by_human=true`. Rifiuta curve del DAC completo non compatibili. Il filtro è limitato a ±1 dB di default e sfuma a 0 dB tra 18 e 22,05 kHz. La sua fase non compensa la fase E30.

## Come interpretare il risultato

Il rendering a 705,6 kHz attraversa l'E30, quindi l'analogica dell'E30 resta parte comune della catena. Poiché la sua risposta in ampiezza è dichiarata piatta nella banda audio dalle recensioni disponibili, l'ipotesi più prudente per la prima versione è non introdurre EQ correttive non dimostrate. Per i profili con risposta impulsiva analogica pubblicata, il modello AURORA è una pre-correzione digitale che mira alla curva, non una replica completa di modulatore, convertitore e stadio analogico originali.


## Nuova fonte individuata

Reference Audio Analyzer elenca un rapporto separato per ognuno dei sei filtri PCM dell’E30: `https://reference-audio-analyzer.pro/en/report/dac/topping-e30-f1.php` fino a `...-f6.php`. Le pagine hanno sezioni di risposta in frequenza e risposta impulsiva. Il contenuto rilevante viene disegnato con grafici dinamici e la pagina avverte che il pieno accesso può richiedere autenticazione/captcha; per questa versione non sono quindi stati inventati CSV a partire da essi. Quando i dati o le immagini originali saranno accessibili, si dovrà controllare la condizione del segnale di prova e digitalizzare le curve prima di usarle nel modello.
