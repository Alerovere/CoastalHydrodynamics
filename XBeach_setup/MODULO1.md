# Modulo 1 — superficie topobatimetrica e AOI

Aprire `01_Topobatimetria.ipynb`. Il notebook contiene solo cartella di lavoro e avvio del pannello; lettura, trasformazioni, interpolazione e salvataggio sono in `module1/*.py`.

## Installazione

Da `XBeach_setup`, in un ambiente Python 3.10 o successivo:

```bash
python -m pip install -r requirements-module1.txt
python -m jupyter lab 01_Topobatimetria.ipynb
```

Installare e avviare Jupyter nello stesso ambiente. In Colab il notebook legge i `.py` direttamente dalla directory del runtime in cui sono caricati: lasciare **DIRECTORY_PY** vuoto per usare la directory corrente (normalmente `/content`), oppure indicare la cartella esatta. Sono supportati sia i file sfusi sia `module1/`. Servono `ui.py`, `io.py`, `surface.py`, `coastal.py`, `export.py`, `plotting.py` e `uploads.py`. Per i file sfusi, il notebook configura il pacchetto Python sulla cartella esistente senza spostarli.

La cella delle dipendenze installa direttamente le librerie nel runtime: non richiede file `requirements`, Drive o ZIP in Colab. Il widget manager viene attivato automaticamente all'apertura del pannello. Il caricamento dei moduli nelle due disposizioni è verificato localmente; il flusso completo non è stato eseguito in un runtime Colab.

## Dati caricabili e selezione delle quote

Si possono indicare percorsi locali/Drive, aggiungere più file oppure caricarli dal pannello. I caricamenti vengono salvati in sottocartelle univoche `input_caricati/`. Per file grandi usare percorsi; il caricamento dal browser è limitato a 512 MB per operazione. Gli Shapefile richiedono almeno `.shp`, `.shx`, `.dbf` e `.prj` insieme, oppure uno ZIP con i componenti.

| Sorgente | Selezioni disponibili |
|---|---|
| Raster GeoTIFF/TIFF, ASC, VRT, IMG | banda, unità delle quote, segno, offset verticale |
| GeoJSON, GPKG, Shapefile, KML | layer, campo quota **oppure** Z geometria **oppure** valore costante |
| Punti / multipunti | quota nell'attributo scelto o coordinata Z |
| Linee / multilinee / isobate | quota nell'attributo scelto, Z interpolata lungo la linea o costante |
| Poligoni a quota uniforme | campo numerico o costante, campionato nell'interno del poligono |
| CSV, XYZ, TXT | intestazione, colonne X/Y/Z e CRS originale delle coordinate |

I DTM LiDAR raster sono supportati. Le nuvole di punti LAS/LAZ devono essere prima convertite in un DTM o in punti quotati georeferenziati; non vengono lette come raster. Le linee di costa devono essere vettoriali lineari.

Il ruolo di ogni sorgente è **topografia/onland**, **batimetria**, **quote miste** o **linea di costa**. Per quote miste, i campioni sopra/sotto la quota di riferimento costiera alimentano rispettivamente la superficie topografica/batimetrica. Il ruolo non sostituisce la selezione del campo quota. I campi vengono letti dal file effettivo: nessun nome come `VALUE` è obbligatorio. Un campo noto può essere proposto e resta modificabile.

Ogni sorgente richiede un **offset verticale esplicito**. Scrivere 0 per mantenere le quote; il pulsante dedicato imposta esplicitamente 0 m a tutte le righe. Le quote vengono elaborate come:

`quota finale [m] = quota letta × conversione unità × segno + offset [m]`.

Le unità ammesse sono m/cm/mm; le profondità positive vengono invertite se si sceglie quel segno. Per la costa si può indicare una quota costante (inizialmente 0 m), un attributo o Z geometrica. Il programma non presume che datum verticali diversi siano equivalenti e non applica una conversione geoide/ellissoide automatica.

## CRS e AOI

La AOI deve essere un Polygon/MultiPolygon valido e dichiarare il CRS. Il programma ne ricava automaticamente una zona **UTM WGS84** e trasforma le coordinate di ogni sorgente da quel sorgente CRS, senza riassegnare arbitrariamente il codice EPSG. È possibile indicare un CRS di lavoro metrico alternativo. Nei dati forniti viene selezionato EPSG:32632, UTM 32N.

Se un CRS originale è assente, va inserito nella relativa riga: non è possibile dedurlo in modo affidabile dai soli numeri delle coordinate. Per le tabelle X/Y/Z è richiesto esplicitamente. La selezione automatica UTM è destinata a domini costieri locali fra 80°S e 84°N, con ampiezza in longitudine inferiore a 6°.

La superficie esportata è mascherata **all'interno della AOI**, compresi eventuali fori. Un buffer di contesto esterno (inizialmente 100 m) permette di usare rilievi vicini ai margini; non estende l'area finale del modello.

## Interpolazione, vincolo costiero e isole

Con una linea di costa caricata, il pannello attiva inizialmente **Vincola la costa alla quota indicata e preserva le isole osservate nei DTM**. Per la prova si usa una quota costante di **0 m**. La costa deve separare terra e mare; tutte le linee devono avere la stessa quota dopo segno, unità e offset. Il programma segnala eventuali geometrie o quote incompatibili.

1. I raster vengono ricampionati in coordinate metriche al passo scelto. Punti, isobate e linee vengono trasformati e campionati in metri. La priorità fra sorgenti dello stesso tipo risolve i campioni nello stesso bin: la più alta prevale; a pari priorità viene calcolata la media.
2. Le superfici topografica e batimetrica vengono interpolate separatamente. Con il vincolo attivo la priorità è **spaziale**: topografia sul lato terra, batimetria sul lato mare. La scelta libera di sovrapposizione è disabilitata nel pannello e non può riportare topografia interpolata in mare.
3. I **nuclei emersi separati** vengono individuati nei campioni topografici osservati sopra la quota costiera. Le componenti connesse che non toccano la terraferma vengono conservate come aree emerse, senza soglie minime di area o altezza. Non si usano quote interpolate nei vuoti né layer delle opere di difesa per riconoscere queste aree. Nel caso fornito questo identifica le due isole barriera presenti nei DTM.
4. Sul lato terra il TIN usa tutti i campioni topografici compatibili; una transizione continua lo porta alla quota imposta sulla costa, mantenendo i valori misurati ai nodi campionati, comprese le strutture portuali. Le isole aggiungono i propri contorni alla transizione; questi contorni sono ricavati dalle celle osservate e non sono una nuova linea di costa rilevata.
5. Sul lato mare si interpola la batimetria, raccordandola alla quota costiera con una funzione continua basata sulle distanze da costa e campioni batimetrici. Il raccordo sui due lati mantiene le quote nei punti osservati usati e si esaurisce nella larghezza impostata (inizialmente 50 m). Tra isole e terraferma la superficie resta sotto il livello costiero: non vengono creati collegamenti artificiali a quota zero. La modalità smussata è limitata all'intervallo delle quote dei campioni per evitare nuovi estremi.
6. Le aree mancanti al bordo offshore vengono completate **linearmente fino alla AOI**, usando la superficie marina e le pendenze dei dati batimetrici vicini. L'estensione è marcata nella copertura. Il nearest degli altri vuoti resta separato, inizialmente disattivato; con il vincolo usa solo campioni dello stesso lato terra/mare.

Il vincolo è esatto sulla superficie continua; il GeoTIFF e il NetCDF la campionano alla risoluzione scelta. Il manifest misura anche lo scostamento effettivo fra costa caricata e isolinea costiera del raster. Banchine, pontili, canali o isole più stretti di una cella richiedono un passo più fine per essere rappresentati. Le quote conservate si riferiscono ai campioni dopo il ricampionamento, non a tutti i pixel originari del LiDAR.

Impostare il raccordo a 0 riduce la transizione alla scala di una cella; il vincolo resta attivo.

### Sovrapposizione libera, senza vincolo costiero

Senza vincolo, quando topografia e batimetria sono valide nelle stesse celle, il programma chiede una scelta se non è già stata indicata: **Interpola/raccorda**, **Preferisci topografia onland** oppure **Preferisci batimetria**. La superficie secondaria viene raccordata alla prioritaria nella distanza impostata. In questa modalità la costa è usata soltanto nei vuoti e l'isolinea costiera può quindi discostarsi dal file.

La separazione terra/mare può essere disattivata soltanto insieme al vincolo. Senza una partizione, l'estensione marina usa come criterio il campione più vicino sotto il livello costiero. Il riempimento nearest degli altri vuoti resta esplicito.

## Controlli visuali

- Topobatimetria con **scale distinte onland e bathy**. Inizialmente i colori sono concentrati su **−5 → 0 m** per la batimetria e **0 → +5 m** per la terra, con isolinee evidenziate a −5, 0 e +5 m. Le quote esterne usano i colori estremi senza modificare i dati. Disattivare **Evidenzia la fascia −5 / +5 m** per vedere la scala estesa; l'export include anche una mappa di dettaglio della fascia costiera.
- Legenda distinta per costa del file (magenta tratteggiato), quota 0 della superficie (nero) e nuclei emersi da DTM (verde puntinato).
- Mappa di copertura: interpolazione, vincolo o raccordo, estensione lineare offshore, eventuali vuoti e nearest esplicito.
- Tre transetti **cross-shore**, ortogonali alla tendenza locale della costa calcolata su una finestra di 200 m. Sono distribuiti lungo costa; il verso positivo punta verso mare. Si evita di usare l'orientamento di un singolo lato di pontile come direzione della costa.
- Profili della superficie finale, con indicazione della zona costiera vincolata e delle isole attraversate. I transetti sono diagnostici e non determinano l'interpolazione 2D.

## Output e collegamento al notebook 02

Ogni export crea una nuova cartella con nome, data UTC e identificatore, senza sovrascrivere i precedenti:

- `topobathy.tif`: superficie finale in UTM, metri, quote positive verso l'alto, NoData fuori AOI.
- `onland_interpolata.tif`, `batimetria_interpolata.tif`, `sovrapposizioni.tif`: superfici separate e sovrapposizione.
- `copertura.tif`, `distanza_dai_dati.tif` e `topobathy.nc`: controlli e dati numerici.
- `AOI.geojson` in UTM e `AOI_WGS84.geojson`; `costa.geojson` se caricata.
- `vincolo_costiero.geojson`, quando attivo; `nuclei_emersi_DTM.geojson` e `nuclei_emersi_DTM.tif` per le aree osservate separate. La maschera è inclusa anche nel NetCDF.
- Mappe PNG, profili CSV e definizione dei transetti cross-shore JSON.
- `manifest.json`: sorgenti, hash, campi/bande, segni, unità, offset, priorità, metodo e qualità.
- `module2_input.json`: contratto per il notebook 02.

Nel notebook 02 indicare la cartella oppure `module2_input.json` e premere **Carica progetto dal notebook 01**: carica superficie, CRS e AOI insieme. La AOI definisce l'inviluppo orientato della griglia strutturata. Una AOI non rettangolare può includere spazi esterni nel rettangolo del reticolo; il numero dei nodi esterni è registrato. Nodi di bordo fra i centri dei pixel e il contorno AOI possono richiedere il riempimento limitato esplicito del notebook 02. Non viene applicato un ritaglio arbitrario di celle della griglia strutturata.

Se restano NoData **dentro** la AOI, l'export contiene la diagnostica e il progetto è marcato incompleto: il notebook 02 ne blocca il caricamento finché la copertura non viene risolta. Date e forzanti del run appartengono ai moduli successivi.

## Esempio fornito e verifica

**Leggi cartella di esempio** usa `Example/AOI.geojson` e i soli dati di `Example/Topography`: cinque DTM, isobate e costa. Il quadro d'unione dei tile e i layer di copertura del fondale/opere non vengono interpretati automaticamente come quote. Restano disponibili per altri passaggi del setup.

Per il campione: ruolo topografia per i DTM, batimetria con campo `VALUE` (quote già negative), costa con quota scelta. Gli offset vanno inseriti dall'utente. La validazione tecnica usa offset 0 m e vincolo costiero a 0 m, con priorità topografica limitata al lato terra, per verificare la conservazione dei rilievi; questa scelta non rappresenta una verifica dei datum verticali dei dati.

```bash
python -m unittest discover -s tests -v
```

La suite verifica CRS differenti, UTM nord/sud, quote Z/campo/costanti, raster batimetrico, offset, priorità e raccordo, sovrapposizioni obbligatorie, conservazione di strutture portuali e due isole, canali marini aperti, vincolo costiero, estensione lineare di un piano, transetti, AOI e contratto 01→02. Non viene eseguito XBeach.
