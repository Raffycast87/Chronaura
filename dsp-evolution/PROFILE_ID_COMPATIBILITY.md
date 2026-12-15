# Profile ID compatibility — ChronAura 2.3.0 RC3

Il runtime usa identificatori interni namespaced `ca.*`. Studio e API possono inviare anche le etichette umane mostrate nell'interfaccia; il motore le normalizza verso gli ID canonici prima del dispatch.

| Etichetta / alias ricevuto | ID canonico / esito | Nota |
|---|---|---|
| `NoiseLoop-5`, `reference-05`, `clans-5` | `ca.ref.05` | `clans-5` è un alias storico; l'ID canonico resta `ca.ref.05`. |
| `AccuMath`, `accumath-7` | `ca.temporal.07` | Etichetta Studio risolta in ID interno. |
| `Kinetic Chaos`, `kinetic-chaos-5` | `ca.dynamic.05` | Etichetta Studio risolta in ID interno. |
| `Cascade Matrix`, `mash32` | `ca.multistage.32` | Etichetta Studio risolta in ID interno. |
| `Velvet Analog`, `velvet-analog-5` | `ca.feedback.05` | Etichetta Studio risolta in ID interno. |
| `PureLinear`, `purelinear-5` | `retired.legacy-adaptive-order5` | Profilo ritirato; non selezionabile e non fuso nell'ordine 7. |

Questa normalizzazione è ancora parte del contratto corrente Studio/API/Engine: i test API inviano etichette visuali e il parser C++ deve convertirle negli ID canonici. Non rimuovere gli alias usati dall'interfaccia senza aggiornare contestualmente Studio, parser, catalogo e test. Gli alias esclusivamente storici potranno essere rimossi in una fase dedicata dopo una verifica di compatibilità.

## Nomenclatura CAF

I nomi dei file CAF descrivono fattore di oversampling, fase e numero di tap; non identificano prodotti DAC o algoritmi commerciali. I candidati del Virtual DAC Lab restano offline e non entrano automaticamente nel catalogo runtime.
