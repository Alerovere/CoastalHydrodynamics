# Verifica del vincolo costiero e delle isole

Verifica locale del 14 dicembre 2026. Non è stato eseguito XBeach.

## Dati e impostazioni

Sono stati usati soltanto `Example/AOI.geojson` e i sette file di `Example/Topography`: cinque DTM LiDAR, le isobate con campo `VALUE` e la linea di costa 2022. Nessun layer delle opere di difesa o di copertura del fondale è stato usato per definire le isole. I CRS originali EPSG:4326/EPSG:7791 sono stati trasformati automaticamente in EPSG:32632 (UTM 32N).

Offset espliciti 0 m per la prova, quota costiera uniforme 0 m, interpolazione lineare, contesto 100 m, transizione costiera 50 m, lato TIN massimo 500 m, distanza di supporto 300 m. Il nearest è disattivato; l'estensione lineare offshore è attiva. Gli offset della prova non attestano un datum verticale comune dei rilievi.

Sono state preparate due superfici, a 5 m e a 2 m. La prova a 2 m usa un limite di 1.200.000 campioni per rappresentare meglio porto e isole; tale limite si può impostare nel pannello del notebook.

## Risultati

| Controllo | Passo 5 m | Passo 2 m |
|---|---:|---:|
| Celle AOI valide / totali | 113445 / 113445 | 709031 / 709031 |
| Celle mancanti nella AOI | 0 | 0 |
| Nuclei emersi separati identificati nei DTM | 2 | 2 |
| Celle osservate nei nuclei emersi | 110 | 698 |
| Nodi topografici osservati confrontati nella AOI | 13866 | 86636 |
| Massima modifica a questi nodi | 7.11e-15 m | 2.22e-16 m |
| Celle positive in mare fuori dai nuclei emersi | 0 | 0 |
| Distanza costa caricata → isolinea 0: mediana | 0.859 m | 0.366 m |
| Distanza costa caricata → isolinea 0: 95° percentile | 2.603 m | 1.141 m |
| Distanza costa caricata → isolinea 0: massimo | 11.302 m | 3.292 m |

Il vincolo è esatto sulla superficie continua; il raster campiona questa superficie. Alla risoluzione di 2 m, le quote interpolate bilinearmente lungo la linea originale hanno scarto assoluto mediano 0.021 m e massimo 1.952 m: i bordi ripidi e più stretti di una cella non sono rappresentabili esattamente da una griglia di questa risoluzione. Per questo la diagnostica include sia quote sia distanze effettive dell'isolinea sul raster.

Le quote conservate sono quelle dopo il ricampionamento del DTM al passo scelto. Nelle aree prive di misure le quote sono stimate mediante interpolazione e vincolo costiero.

## Profili e strutture

La posizione del primo attraversamento dello zero vicino alla costa nei tre profili della prova a 2 m è:

| Profilo | Scostamento dalla costa del file |
|---|---:|
| P1 | -0.466 m |
| P2 | -0.217 m |
| P3 | -1.457 m |

I profili mostrano la superficie finale alla risoluzione scelta. In P1 il secondo rilievo positivo al largo appartiene all'isola I1, che resta separata dalla spiaggia da un canale sotto quota 0.

Le due isole sono definite dalla copertura dei campioni topografici positivi separati dalla terraferma, senza soglie minime di area o altezza. I contorni sono quindi dedotti dal DTM alla risoluzione della griglia, non da un rilievo indipendente della costa. Nessuna altezza mancante è stata assegnata da altri file.

## Verifiche del software e dell'export

**36 test superati**, inclusi due casi specifici per isole separate, conservazione di un molo alto, canali marini aperti, traslazione del datum costiero e maschere esportate. La modalità di sovrapposizione libera conserva i test di priorità.

Le quattro celle del notebook sono state eseguite e il pannello ha caricato le sette sorgenti: vincolo attivo, scelta libera di sovrapposizione disabilitata, offset ancora da inserire esplicitamente dall'utente. Il notebook è distribuito senza output salvati. Il percorso Colab non è stato eseguito in un runtime Colab.

Per entrambe le risoluzioni sono stati verificati l'export GeoTIFF/NetCDF, la corrispondenza delle quote, la maschera delle isole e il caricamento del progetto con AOI dal modulo 2. Gli output comprendono la costa originale, il vincolo completo, i nuclei emersi da DTM, le mappe e i profili.

Il notebook e gli export mostrano i risultati finali: i profili PNG/CSV e il NetCDF non includono curve o quote di confronto con altre versioni.
