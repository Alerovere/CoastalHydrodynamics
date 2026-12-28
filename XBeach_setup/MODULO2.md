# Modulo 2 — griglia e layer

Aprire `02_Griglia_e_layer.ipynb` in JupyterLab. Le funzioni sono nei file `module2/*.py`; il notebook contiene solo configurazione e avvio. Il prototipo `XBeach_preprocessing.ipynb` rimane indipendente.

## Installazione e avvio

Da un terminale nella cartella `XBeach_setup`, con Python 3.10 o successivo:

```bash
python -m pip install -r requirements-module2.txt
python -m jupyter lab 02_Griglia_e_layer.ipynb
```

Usare lo stesso ambiente Python per installazione e kernel del notebook. Per Colab copiare **tutta** `XBeach_setup` su Drive, montare Drive nella prima cella opzionale e impostare `CARTELLA_SETUP` nella cella successiva. Installare le dipendenze con la cella dedicata; se Colab richiede un riavvio del runtime, riavviarlo e ripartire dall'impostazione della cartella. Il widget manager viene attivato automaticamente. La mappa richiede il supporto ai widget del frontend; le basemap richiedono Internet, i dati e i calcoli rimangono nel runtime. Il percorso Colab è previsto ma non verificato in un runtime Colab.

## Flusso

1. **Carica esempio sintetico**, oppure indica un GeoTIFF e premi **Carica impronta**. Servono CRS dichiarato e quote coerenti in metri. Per un raster geografico specificare un CRS di lavoro proiettato metrico. È possibile invertire profondità positive e applicare un offset verticale, senza trasformazioni automatiche del datum verticale.
2. Scegli il bordo offshore cliccando uno dei quattro bordi blu o dal menu. Viene proposto il bordo con quota mediana più bassa tra i campioni disponibili: è un suggerimento da controllare. Rosso = lato selezionato; punto rosso = origine; freccia = direzione mare → terra. `alfa` è l'angolo antiorario da Est dell'asse entrante, **non** la direzione nautica delle onde. Si può correggere numericamente: il rettangolo viene ricalcolato per contenere tutti i dati.
3. Scegli griglia rettilinea orientata o curvilinea smussata e i passi. Con passi fine/al largo uguali si ottiene un passo nominale uniforme; con passi diversi si impiega la risoluzione fine da `Z ≥ soglia` fino al bordo a terra, con raccordo graduale. Anche le quote alte restano fini, scelta conservativa per l'inondazione. Il passo lungo il bordo è indipendente; i passi della curvilinea sono nominali e le distanze effettive appaiono nel rapporto.
4. Genera e controlla anteprima, numero di nodi, angoli, distanze e NoData. Di default i nodi mancanti bloccano l'export. Per esempio, con il demo a 5 m impostare esplicitamente **Nearest limitato**, distanza massima **5 m**, per riempire il solo bordo esterno tra centri e spigoli dei pixel. Con dati reali verificare la copertura; il rettangolo può includere aree prive di dati anche estese. Il riempimento non sostituisce una topobatimetria mancante.
5. Aggiungi i layer facoltativi. Per un raster continuo: bilinear; per classi raster: nearest. Per un **GeoJSON** scegli **Assegna per classe**, premi **Leggi GeoJSON e classi**, scegli l'attributo delle classi e inserisci un valore per ciascuna riga della tabella. Puoi anche usare un attributo numerico già contenente i valori fisici o un valore uniforme dentro i poligoni. Abilita esplicitamente un eventuale valore fuori dai poligoni. Interpola e controlla l'anteprima. I bordi dei poligoni sono inclusi; sovrapposizioni con valori differenti danno errore, salvo scelta esplicita dell'ultimo poligono.
6. Dai un nome all'elaborazione e scegli la cartella di destinazione. Ogni export crea una sottocartella univoca, senza sovrascrivere elaborazioni precedenti.

### Esempio layer

I dati in `examples/module2/` sono **interamente sintetici** e ricreabili con `create_demo.py`:

| Tipo | File | Impostazioni |
|---|---|---|
| Manning | `examples/module2/manning_demo.tif` | unità `s m^-1/3`, bilinear, valore NoData esplicito 0.025 se necessario al bordo |
| non_erodible | `examples/module2/non_erodible_demo.geojson` | scegli non erodibile (0 m) dentro, erodibile (200 m) fuori; abilita esplicitamente il valore fuori |
| Classi di poligoni | `examples/module2/classi_demo.geojson` | scegli `classe` (testo) o `codice` (numero); assegna i valori di Manning o spessore erodibile nella tabella |

`non_erodible` indica lo **spessore erodibile**. Nel pannello per classi o valori uniformi si scelgono due stati: **erodibile = 200 m**, **non erodibile = 0 m**. La stessa scelta vale per l'eventuale valore esterno ai poligoni; le unità del pannello non erodibile sono fissate in metri. Il valore 200 m è lo spessore disponibile definito per questa configurazione; non è una profondità misurata del substrato. Per D50/D90 e Nikuradse sono ammesse unità `m` o `mm`, convertite in metri. D90 deve essere almeno D50. Si può attivare un solo tipo di attrito (Manning/Chezy/cf/Nikuradse).

### Valori per classe GeoJSON

Ogni layer ha una propria tabella: lo stesso GeoJSON può quindi essere aggiunto più volte, con assegnazioni indipendenti. **Per Manning non esiste una lista predefinita di classi:** nomi e numero delle righe vengono letti dall'attributo scelto nel GeoJSON effettivamente caricato. Le classi possono essere testuali o numeriche; per ogni classe viene mostrato il numero di elementi del file. I campi numerici partono **vuoti**, e i menu dello spessore erodibile richiedono una scelta esplicita: il programma richiede tutte le assegnazioni prima di interpolare. Sono accettati punto o virgola decimale. Anche un attributo mancante/null compare come classe da assegnare esplicitamente. Manning deve essere positivo. Per il non erodibile si associa ciascuna classe del file a **erodibile (200 m)** oppure **non erodibile (0 m)**, indipendentemente da come quella classe si chiama nel file.

La tabella si riferisce ai valori nelle **unità input** del layer. Cambiando tipo di layer o unità, i valori vengono svuotati per richiedere nuove assegnazioni. Cambiando file o attributo vengono rilette le classi; se il GeoJSON viene modificato sul disco bisogna ricaricarlo. Le classi senza valore, nuove classi o assegnazioni non finite bloccano l'elaborazione. Il valore fuori dai poligoni è una scelta separata e non sostituisce le assegnazioni mancanti alle classi.

Se il GeoJSON non ha attributi, il pannello propone di scegliere **Valore uniforme dentro**; in alternativa si può aggiungere un attributo delle classi al file. Se contiene già i coefficienti fisici, scegliere **Attributo numerico diretto** e indicare quel campo.

I valori delle classi sono assegnati ai nodi contenuti nei poligoni senza smussare i confini. Il menu bilinear/nearest riguarda solo i raster. Le tabelle vengono conservate nel manifest e in `layers/<nome>_classi.json`, insieme a unità, conversioni e valore esterno esplicito.

### Granulometria da GeoJSON

Scegli il tipo **Granulometria (D50 e D90)**, indica un GeoJSON di poligoni, premi **Leggi GeoJSON e classi** e scegli l'attributo classificante. Ogni classe ha due campi obbligatori, D50 e D90. L'unità iniziale è `mm`, modificabile in `m`; in export entrambi vengono convertiti in metri. Servono `D90 ≥ D50 > 0` per ogni classe. Se abiliti il valore fuori dai poligoni, inserisci anche una coppia D50/D90 esterna valida.

Una voce del pannello produce due layer allineati: `<nome>_D50.grd` e `<nome>_D90.grd`, con relative tabelle per classe e variabili NetCDF. Non si può aggiungere un secondo D50 o D90 nello stesso modello. Per raster separati rimangono disponibili i tipi singoli D50 e D90. Il modulo 4 tradurrà i diametri spaziali in una configurazione coerente delle classi e distribuzioni sedimentarie di XBeach: il modulo 2 conserva le proprietà senza inventare parametri `D50file`/`D90file`.

La vegetazione non è inclusa in questo modulo e sarà gestita separatamente.

## Geometria e limiti

L'impronta è l'inviluppo convesso dei pixel validi, considerati fino agli spigoli, senza eliminare piccole porzioni isolate. Il rettangolo orientato minimo propone quattro lati; scelto il lato offshore, tutta l'impronta rimane compresa nella griglia. Non viene ritagliato un dominio sulla linea di costa. Buchi e rientranze del raster possono quindi generare NoData nel rettangolo: vengono evidenziati e l'export viene bloccato. L'interpolazione bilineare può produrre nodi mancanti anche vicino a pixel NoData. Il riempimento nearest è volontario, limitato in metri e registrato nel manifest.

La curvilinea descrive un **fronte mare-terra semplice**, con deformazione smussata e bordi rettangolari fissi. Non è un generatore multiblocco per arcipelaghi: richiede un attraversamento mare-terra su almeno il 70% dei profili e controlla celle convesse, aree positive, angoli entro 3° da 90° e raccordo del passo. Può ridurre la curvatura per rispettare questi vincoli; il rapporto riporta ampiezza, errore rispetto al profilo costiero e attraversamenti multipli. Per geometrie complesse scegliere la rettilinea o rivedere il dominio.

Raster e poligoni vengono campionati sulle **vere coordinate 2D dei nodi**, trasformando i CRS quando necessario. La griglia curvilinea non viene trattata come un raster affine. Le prestazioni dipendono da dimensione del raster, nodi e numero di poligoni; il limite dei nodi evita generazioni accidentali troppo grandi. La curvilinea usa un fit a bassa frequenza, non riproduce ogni dettaglio costiero.

## Output e interfaccia verso i moduli 3/4

- `x.grd`, `y.grd`, `bed.dep` e `layers/*.grd`: matrici `ny+1` righe per `nx+1` colonne; quote positive verso l'alto.
- `griglia_e_layers.nc`: coordinate 2D e layer allineati; `griglia.geojson` e `anteprima.png` per controllo.
- `manifest.json`: sorgenti, CRS, scelte, origine/angolo di generazione, qualità e riempimenti.
- `layers/<nome>_classi.json`: attributo delle classi e tabella delle assegnazioni, se utilizzata.
- `params_spaziali.json`: contratto per il futuro assemblatore di `params.txt`, inclusi suggerimenti per attrito e `ne_layer`.

Le coordinate esportate sono già nel CRS proiettato e già orientate: usare `xori=0`, `yori=0`, `alfa=0` nei parametri XBeach, evitando una seconda rotazione. L'origine e l'angolo geometrici reali restano nel manifest. Il bundle è solo spaziale: **non è ancora un run completo**. Date iniziali/finali e forzanti verranno dai dati del modulo 3; `params.txt` completo e comandi Docker/Windows saranno prodotti dal modulo 4. D50/D90 spaziali sono conservati come layer; la loro traduzione in classi e distribuzioni sedimentarie dipende dalla configurazione del modulo 4.

## Verifica

```bash
python -m unittest discover -s tests -v
```

Riferimenti: [coordinate XBeach](https://xbeach.readthedocs.io/en/latest/xbeach_manual.html#coordinate-system), [manuale e parametri](https://xbeach.readthedocs.io/en/latest/xbeach_manual.html).


## Import dal notebook 01

Il campo Progetto modulo 1 accetta la cartella esportata dal notebook 01 oppure il file module2_input.json. Carica insieme topobathy.tif, AOI.geojson e CRS. La AOI determina l'inviluppo orientato della griglia strutturata; i nodi eventualmente esterni alla AOI vengono contati nel rapporto. La AOI viene salvata anche nel bundle del modulo 2. Un progetto con quote mancanti dentro la AOI è bloccato. Per i nodi sul bordo raster/AOI rimane disponibile il riempimento nearest limitato ed esplicito del pannello.
