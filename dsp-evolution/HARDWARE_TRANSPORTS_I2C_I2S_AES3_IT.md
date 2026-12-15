# ChronAura – supporto interfacce I²C / I²S / AES3 (AES/EBU)

## Modello corretto

- **I²C è un bus di controllo**, non trasporta PCM/DSD. Può configurare codec, PLL, clock mux e DAC solo tramite un profilo hardware verificato oppure il driver kernel del dispositivo.
- **I²S è un bus audio PCM** a livello di scheda. Su Linux deve essere esposto da un driver SoC/ASoC come dispositivo ALSA. Non basta aggiungere un'opzione nella GUI: servono controller, pinmux, cablaggio, codec, clock MCLK/BCLK/LRCLK e driver.
- **AES3 (AES/EBU) è un trasporto audio digitale bilanciato**, spesso XLR 110 ohm. Sul PC deve esistere un'interfaccia AES3 compatibile e un endpoint/driver ALSA. Il trasporto non è un sample format PCM; sono importanti status bits/channel status, rate, clock recovery e isolamento elettrico.

## Stato del runtime Revision G

Il backend effettivamente implementato è ALSA PCM interleaved con formati S16_LE e S32_LE. Non esistono ancora backend I²S raw, controllo I²C generico né configurazione AES3 channel-status indipendente dal driver. Se una scheda I²S o AES3 compare come dispositivo ALSA compatibile, ChronAura può valutare il PCM esposto; questo non equivale a certificare la modalità elettrica o professionale AES3.

## Nuovo inventario read-only

Eseguire sul VM42:

```bash
python3 tools/hardware_transport_inventory.py > hardware_transports.json
```

Il probe raccoglie `/proc/asound`, `aplay`, `arecord`, controlli ALSA, nodi `/dev/i2c-*`, adapter e driver I²C/ASoC. Non esegue `i2cdetect`, non scansiona indirizzi e non scrive registri.

## Policy di sicurezza

1. Nessuna scrittura I²C senza modello esatto di scheda, datasheet, indirizzo, revisione PCB, clock tree e sequenza di reset verificata.
2. Nessun tentativo di pilotare I²S direttamente da GPIO in user space nel thread realtime.
3. AES3 va negoziato tramite il driver dell'interfaccia; non si deve inferire AES3 da un semplice endpoint S/PDIF o da un nome commerciale.
4. Hardware Advisor deve distinguere `present`, `driver_exposed`, `negotiated` ed `electrically_verified`.
5. Se una periferica non è enumerata o negoziata, il percorso resta `unknown` e l'avvio viene bloccato quando il profilo richiede quella modalità.

## Roadmap di integrazione

- Fase 1: inventario e capability report (inclusi in questa revisione).
- Fase 2: backend ALSA per endpoint PCM esposti da driver I²S/AES3, con verifica di formato/rate/channels.
- Fase 3: supporto IEC958/AES3 channel status solo per interfacce e driver identificati e testati.
- Fase 4: profili I²C specifici per board/codec, preferibilmente tramite driver kernel/ASoC; accesso diretto solo in modalità diagnostica autorizzata.
- Fase 5: loopback elettrico, lock/clock, misure e test di durata sul dispositivo reale.

**Non dichiarare supporto hardware I²S/AES3/I²C finché il dispositivo specifico non supera le fasi applicabili.**
