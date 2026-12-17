"""Small notebook form; all interpolation, CRS and export work lives in other modules."""
from pathlib import Path
import html,io,json
import numpy as np
import ipywidgets as w
from IPython.display import display,clear_output,Image
from ipyleaflet import Map,GeoJSON,LayersControl
from shapely.geometry import mapping
from .io import inspect_source,prepare_aoi,discover_example,RASTERS,VECTORS,TABLES,require
from .surface import build_surface,OverlapChoiceRequired
from .export import export_surface
from .plotting import preview,profile_figure,overlap_figure
from .uploads import save_uploads


def number(text,label):
    require(str(text).strip()!='',f'Indica {label}, anche 0 se non serve una correzione.')
    try:value=float(str(text).strip().replace(',','.'))
    except ValueError:raise ValueError(f'{label}: richiesto un numero.') from None
    require(np.isfinite(value),f'{label}: valore non finito.')
    return value


def row(*items):
    for item in items:
        if isinstance(item,w.Button):item.layout.width='auto'
        elif not item.layout.width:item.layout.width='330px';item.layout.max_width='100%'
        if hasattr(item,'style') and hasattr(item,'description') and not isinstance(item,w.Button):item.style.description_width='145px'
    return w.HBox(items,layout=w.Layout(flex_flow='row wrap',width='100%'))


class SourceRow:
    def __init__(self,app,path='',role='mixed'):
        self.app=app;self.meta=None;self.busy=False
        self.path=w.Text(value=str(path),description='File',layout=w.Layout(width='95%'))
        self.read=w.Button(description='Leggi metadati');self.remove=w.Button(description='Rimuovi',button_style='warning')
        self.role=w.Dropdown(description='Ruolo',options=[('Topografia / LiDAR','topography'),('Batimetria','bathymetry'),('Quote miste','mixed'),('Linea di costa','coastline')],value=role)
        self.layer=w.Dropdown(description='Layer vettoriale',options=[('',None)])
        self.zmode=w.Dropdown(description='Quota da',options=[('Campo attributo','field'),('Z geometria','geometry'),('Valore costante','constant')])
        self.zfield=w.Dropdown(description='Campo quota',options=[('Scegli un campo',None)])
        self.constant=w.FloatText(description='Quota costante',value=0)
        self.band=w.BoundedIntText(description='Banda raster',value=1,min=1,max=999)
        self.sign=w.Dropdown(description='Segno Z',options=[('Positive verso l’alto','positive_up'),('Profondità positive','positive_down')])
        self.units=w.Dropdown(description='Unità Z',options=['m','cm','mm'])
        self.offset=w.Text(description='Offset Z (m)',placeholder='Richiesto: 0 oppure correzione')
        self.crs=w.Text(description='CRS se assente',placeholder='es. EPSG:32632')
        self.priority=w.BoundedIntText(description='Priorità',value=10,min=-1000,max=10000)
        self.header=w.Checkbox(description='Tabella con intestazione',value=Path(str(path)).suffix.lower()!='.xyz')
        self.xfield=w.Dropdown(description='Colonna X',options=[('',None)])
        self.yfield=w.Dropdown(description='Colonna Y',options=[('',None)])
        self.info=w.HTML();self.controls=w.VBox([])
        self.widget=w.VBox([self.path,row(self.read,self.remove,self.role),self.info,
                            row(self.layer,self.band,self.zmode),row(self.zfield,self.constant,self.xfield,self.yfield,self.header),
                            row(self.sign,self.units,self.offset),row(self.crs,self.priority)],
                           layout=w.Layout(width='100%',border='1px solid #cbd9df',padding='8px'))
        self.read.on_click(self.load);self.remove.on_click(lambda _:app.remove_source(self))
        self.path.observe(self.path_changed,names='value');self.role.observe(self.role_changed,names='value')
        self.layer.observe(self.layer_changed,names='value')
        self.header.observe(self.header_changed,names='value')
        for item in [self.zmode,self.zfield,self.constant,self.band,self.sign,self.units,self.offset,self.crs,self.priority,self.header,self.xfield,self.yfield]:
            item.observe(self.changed,names='value')
        self.role_changed(None)
        if path:self.load()

    def resolved_path(self):
        p=Path(self.path.value).expanduser();return p if p.is_absolute() else self.app.base/p

    def changed(self,_):
        if not self.busy:self.app.invalidate()
        self.visibility()

    def path_changed(self,_):
        self.meta=None;self.header.value=self.resolved_path().suffix.lower()!='.xyz'
        self.app.invalidate();self.info.value='File cambiato: premi Leggi metadati.';self.visibility()

    def header_changed(self,_):
        if not self.busy and self.meta is not None and self.meta['kind']=='table':self.load()

    def role_changed(self,_):
        if self.role.value=='coastline':self.zmode.value='constant';self.constant.value=0.
        self.changed(None)

    def layer_changed(self,_):
        if not self.busy and self.meta is not None and self.meta['kind']=='vector':self.load()

    def visibility(self):
        kind=self.meta['kind'] if self.meta else None
        for control,visible in [(self.layer,kind=='vector'),(self.band,kind=='raster'),
                                (self.zmode,kind=='vector'),(self.zfield,kind=='table' or kind=='vector' and self.zmode.value=='field'),
                                (self.constant,kind=='vector' and self.zmode.value=='constant'),
                                (self.header,kind=='table'),(self.xfield,kind=='table'),(self.yfield,kind=='table')]:
            control.layout.display='' if visible else 'none'

    def load(self,_=None):
        try:
            self.busy=True
            previous=self.layer.value
            self.meta=inspect_source(self.resolved_path(),previous,table_header=self.header.value)
            kind=self.meta['kind'];fields=self.meta['fields']
            self.layer.options=[(s,s) for s in self.meta['layers']] or [('',None)]
            if self.meta.get('layer'):self.layer.value=self.meta['layer']
            self.zfield.options=[('Scegli un campo',None)]+[(s,s) for s in fields]
            known=next((f for f in fields if f.lower() in ['value','z','quota','elevation','elev','depth','profondita','profondità']),None)
            self.zfield.value=known
            self.crs.disabled=bool(self.meta.get('crs'))
            if kind=='raster':self.band.max=self.meta['bands'];self.band.value=1
            if kind=='table':
                self.xfield.options=self.yfield.options=[(f,f) for f in fields]
                if len(fields)>=3:
                    self.xfield.value=fields[0];self.yfield.value=fields[1];self.zfield.value=known or fields[2]
            self.info.value=html.escape(json.dumps(self.meta,ensure_ascii=False))
        except Exception as exc:self.meta=None;self.info.value=f'<span style="color:#a42635">{html.escape(str(exc))}</span>'
        finally:self.busy=False;self.visibility();self.app.invalidate()

    def specification(self):
        require(self.meta is not None,f'{self.path.value}: premi Leggi metadati.')
        spec=dict(path=str(self.resolved_path()),role=self.role.value,layer=self.layer.value,
                  z_mode=self.zmode.value,z_field=self.zfield.value,constant_z=self.constant.value,
                  z_sign=self.sign.value,z_units=self.units.value,offset_m=number(self.offset.value,'l’offset verticale'),
                  priority=self.priority.value,band=self.band.value,crs_if_missing=self.crs.value or None)
        if self.meta['kind']=='vector' and self.zmode.value=='field':require(self.zfield.value is not None,'Scegli il campo che contiene le quote.')
        if self.meta['kind']=='table':
            spec.update(x_field=self.xfield.value,y_field=self.yfield.value,z_field=self.zfield.value,header=self.header.value)
            if not self.header.value:
                for key in ['x_field','y_field','z_field']:spec[key]=int(spec[key])
        return spec


class TopobathyApp:
    def __init__(self,base_dir):
        self.base=Path(base_dir).resolve();self.sources=[];self.result=None;self.last_export=None
        self.folder=w.Text(description='Cartella dati',value=str(self.base/'Example'),layout=w.Layout(width='95%'))
        self.scan=w.Button(description='Leggi cartella di esempio',button_style='primary')
        self.aoi=w.Text(description='File AOI',layout=w.Layout(width='95%'))
        self.aoi_crs=w.Text(description='CRS AOI se assente',placeholder='Solo se manca nel file')
        self.aoi_layer=w.Text(description='Layer AOI',placeholder='Vuoto = primo layer')
        self.work_crs=w.Text(description='CRS lavoro',placeholder='Vuoto = UTM automatico da AOI')
        self.inspect_aoi=w.Button(description='Mostra AOI e UTM')
        self.aoi_info=w.HTML();self.map=Map(center=(44.1,8.25),zoom=12,scroll_wheel_zoom=True,layout=w.Layout(height='400px'))
        self.map.add(LayersControl());self.aoi_map=None
        self.files=w.Textarea(description='Percorsi dati',placeholder='Un percorso per riga; raster, GeoJSON, GPKG, SHP, CSV, XYZ',layout=w.Layout(width='95%',height='80px'))
        self.add_files=w.Button(description='Aggiungi i file elencati');self.empty=w.Button(description='Aggiungi sorgente vuota')
        self.upload=w.FileUpload(multiple=True,description='Carica file',accept='.tif,.tiff,.asc,.vrt,.img,.gpkg,.geojson,.json,.shp,.shx,.dbf,.prj,.cpg,.csv,.xyz,.txt,.zip')
        self.import_upload=w.Button(description='Importa i caricamenti')
        self.rows=w.VBox([]);self.zero_offsets=w.Button(description='Imposta esplicitamente tutti gli offset a 0 m')
        self.resolution=w.BoundedFloatText(description='Passo output (m)',value=5,min=.1,max=1000)
        self.buffer=w.BoundedFloatText(description='Contesto AOI (m)',value=100,min=0,max=10000)
        self.band=w.BoundedFloatText(description='Raccordo giunzione (m)',value=50,min=0,max=1000)
        self.method=w.Dropdown(description='Interpolazione',options=[('Lineare TIN continua','linear'),('Clough-Tocher smussata','smooth')])
        self.separate=w.Checkbox(description='Usa costa e batimetria per separare terra e mare',value=True)
        self.coast_constraint=w.Checkbox(description='Vincola la costa alla quota indicata e preserva le isole osservate nei DTM',value=True,
                                         layout=w.Layout(width='95%'),style={'description_width':'initial'})
        self.offshore=w.Checkbox(description='Estendi linearmente il bordo offshore fino alla AOI',value=True)
        self.overlap=w.Dropdown(description='Sovrapposizioni',options=[('Scegli quando presenti',None),('Interpola / raccorda','interpolate'),('Preferisci topografia onland','topography'),('Preferisci batimetria','bathymetry')],layout=w.Layout(width='95%'))
        self.max_edge=w.BoundedFloatText(description='Lato TIN max (m)',value=500,min=1,max=10000)
        self.max_distance=w.BoundedFloatText(description='Distanza dati (m)',value=300,min=1,max=10000)
        self.fill=w.BoundedFloatText(description='Altri vuoti nearest (m)',value=0,min=0,max=10000)
        self.max_cells=w.BoundedIntText(description='Limite celle',value=4000000,min=100,max=20000000)
        self.max_samples=w.BoundedIntText(description='Limite campioni',value=300000,min=100,max=2000000)
        self.run=w.Button(description='Crea superficie topobathy',button_style='primary')
        self.focus=w.Checkbox(description='Evidenzia la fascia −5 / +5 m nelle scale colore',value=True)
        self.name=w.Text(description='Nome progetto',value='topobathy_progetto')
        self.destination=w.Text(description='Cartella output',value=str(self.base/'output_modulo1'),layout=w.Layout(width='95%'))
        self.export=w.Button(description='Esporta per notebook 02',button_style='success',disabled=True)
        self.status=w.HTML();self.output=w.Output()
        self.widget=w.VBox([w.HTML('<h2>Modulo 1 · topobatimetria continua</h2><p>Carica AOI e sorgenti. Scegli per ogni file come leggere la quota e indica un offset verticale, anche 0 m.</p>'),
            self.folder,self.scan,self.aoi,row(self.aoi_crs,self.aoi_layer,self.work_crs),self.inspect_aoi,self.aoi_info,self.map,
            w.HTML('<h3>Sorgenti</h3><p>Per Shapefile carica insieme .shp/.shx/.dbf/.prj, oppure uno ZIP. Per file grandi usa i percorsi locali o Drive. I caricamenti vengono salvati in input_caricati.</p>'),
            self.files,row(self.add_files,self.empty),row(self.upload,self.import_upload),self.zero_offsets,self.rows,
            w.HTML('<h3>Superficie e raccordo</h3><p>Con il vincolo attivo la costa segue la quota indicata (0 m per la prova), la topografia prevale a terra e la batimetria in mare. I nuclei emersi separati sono riconosciuti solo dai campioni topografici positivi e conservano le quote rilevate, senza layer esterni. La sovrapposizione libera è disponibile disattivando il vincolo. Le quote richiedono gli offset indicati da te.</p>'),
            row(self.resolution,self.buffer,self.band),row(self.method,self.max_edge,self.max_distance),self.separate,self.coast_constraint,self.offshore,self.overlap,
            row(self.fill,self.max_cells,self.max_samples),self.run,self.focus,
            w.HTML('<h3>Export</h3><p>GeoTIFF, AOI, costa, profili e progetto caricabile dal notebook 02. Le aree estese oltre i dati sono indicate nella mappa di copertura.</p>'),
            row(self.name),self.destination,self.export,self.status,self.output],layout=w.Layout(width='100%'))
        self.scan.on_click(self.load_example);self.inspect_aoi.on_click(self.show_aoi)
        self.add_files.on_click(self.add_paths);self.empty.on_click(lambda _:self.add_source())
        self.import_upload.on_click(self.load_uploads);self.zero_offsets.on_click(self.set_zero_offsets)
        self.run.on_click(self.compute);self.export.on_click(self.save)
        self.focus.observe(self.update_display,names='value')
        for control in [self.aoi,self.aoi_crs,self.aoi_layer,self.work_crs,self.resolution,self.buffer,self.band,self.method,self.max_edge,self.max_distance,self.separate,self.coast_constraint,self.offshore,self.overlap,self.fill,self.max_cells,self.max_samples]:
            control.observe(lambda change:self.invalidate(),names='value')
        for button in [self.scan,self.inspect_aoi,self.zero_offsets,self.run,self.export]:button.layout.width='auto'

    def invalidate(self):
        self.result=None;self.export.disabled=True
        active=self.coast_constraint.value and any(s.role.value=='coastline' for s in self.sources)
        self.overlap.disabled=active
        self.band.description='Raccordo costa (m)' if active else 'Raccordo giunzione (m)'

    def message(self,text,error=False):
        self.status.value=f'<p style="color:{"#a42635" if error else "#245f49"}">{html.escape(text)}</p>'

    def resolve(self,path):
        p=Path(path).expanduser();return p if p.is_absolute() else self.base/p

    def add_source(self,path='',role='mixed'):
        source=SourceRow(self,path,role);self.sources.append(source);self.rows.children=tuple(s.widget for s in self.sources);self.invalidate();return source

    def remove_source(self,source):
        self.sources.remove(source);self.rows.children=tuple(s.widget for s in self.sources);self.invalidate()

    def add_paths(self,_=None):
        for path in self.files.value.splitlines():
            if path.strip():self.add_source(path.strip())
        self.files.value=''

    def load_example(self,_=None):
        try:
            config=discover_example(self.resolve(self.folder.value));self.sources=[];self.rows.children=()
            self.aoi.value=config['aoi']
            for spec in config['sources']:self.add_source(**spec)
            self.show_aoi();self.message(f'Caricate {len(self.sources)} sorgenti. Controlla ruolo e campo quota; indica gli offset verticali prima del calcolo.')
        except Exception as exc:self.message(str(exc),True)

    def show_aoi(self,_=None):
        try:
            info=prepare_aoi(self.resolve(self.aoi.value),layer=self.aoi_layer.value or None,crs_if_missing=self.aoi_crs.value or None,work_crs=self.work_crs.value or None)
            self.aoi_info.value=html.escape(f"CRS originale: {info['source_crs']} · UTM selezionato: {info['crs']} ({info['utm_zone']}) · area {info['area_m2']/1e6:.3f} km²")
            if self.aoi_map is not None:self.map.remove(self.aoi_map)
            self.aoi_map=GeoJSON(data={'type':'Feature','properties':{},'geometry':mapping(info['wgs84'])},name='AOI',style={'color':'#17769a','weight':3,'fillOpacity':.1})
            self.map.add(self.aoi_map);left,bottom,right,top=info['wgs84'].bounds;self.map.fit_bounds(((bottom,left),(top,right)))
        except Exception as exc:self.message(str(exc),True)

    def load_uploads(self,_=None):
        try:
            paths=save_uploads(self.upload.value,self.base/'input_caricati')
            for path in paths:
                if 'aoi' in path.stem.lower() and path.suffix.lower() in VECTORS:self.aoi.value=str(path)
                else:self.add_source(path)
            self.message(f'Salvati e importati {len(paths)} file. Scegli AOI, ruoli e quote dalle righe delle sorgenti.')
        except Exception as exc:self.message(str(exc),True)

    def set_zero_offsets(self,_=None):
        for source in self.sources:source.offset.value='0'
        self.message('Offset impostati esplicitamente a 0 m. Le quote originali non subiscono correzioni di datum verticale.')

    def compute(self,_=None):
        self.invalidate()
        try:
            specifications=[s.specification() for s in self.sources]
            with self.output:
                clear_output(wait=True)
            # Output.__exit__ suppresses exceptions in a live IPython kernel. Keep
            # computation outside it so a required user choice reaches this handler.
            self.result=build_surface(self.resolve(self.aoi.value),specifications,resolution_m=self.resolution.value,
                context_buffer_m=self.buffer.value,coastal_band_m=self.band.value,method=self.method.value,
                max_edge_m=self.max_edge.value,max_distance_m=self.max_distance.value,separate_land_sea=self.separate.value,
                offshore_linear=self.offshore.value,fill_distance_m=self.fill.value,max_cells=self.max_cells.value,
                overlap_policy=self.overlap.value,constrain_coast=self.coast_constraint.value,
                max_samples=self.max_samples.value,work_crs=self.work_crs.value or None,
                aoi_layer=self.aoi_layer.value or None,aoi_crs_if_missing=self.aoi_crs.value or None,
                progress=lambda text:self.output.append_stdout(str(text)+'\n'))
            self.export.disabled=False;self.display_result()
            q=self.result['quality'];self.message(f"Superficie creata: {q['valid_cells']:,}/{q['aoi_cells']:,} celle. Senza supporto: {q['missing_cells']}. Estese linearmente offshore: {q['offshore_linear_cells']:,}.",bool(q['missing_cells']))
        except OverlapChoiceRequired as exc:
            import matplotlib.pyplot as plt
            with self.output:
                fig=overlap_figure(exc.preview);buffer=io.BytesIO();fig.savefig(buffer,format='png',dpi=110);display(Image(data=buffer.getvalue(),width=1000));plt.close(fig)
            self.message(str(exc),True)
        except Exception as exc:self.message(str(exc),True)

    def display_result(self):
        if self.result is None:return
        import matplotlib.pyplot as plt
        with self.output:
            for fig in [preview(self.result,focus_range_m=5. if self.focus.value else None),profile_figure(self.result)]:
                if fig is None:continue
                buffer=io.BytesIO();fig.savefig(buffer,format='png',dpi=110);display(Image(data=buffer.getvalue(),width=1000));plt.close(fig)

    def update_display(self,_=None):
        if self.result is not None:
            with self.output:clear_output(wait=True)
            self.display_result()

    def save(self,_=None):
        if self.result is None:return
        try:
            self.last_export=export_surface(self.result,self.resolve(self.destination.value),self.name.value)
            self.message(f'Esportato: {self.last_export}'+(' · superficie incompleta: il notebook 02 richiede di risolvere i NoData.' if not self.result['quality']['ready_for_module2'] else ''))
        except Exception as exc:self.message(str(exc),True)


def launch(base_dir=None):
    try:
        from google.colab import output
        output.enable_custom_widget_manager()
    except ImportError:pass
    app=TopobathyApp(base_dir or Path(__file__).resolve().parents[1]);display(app.widget);return app
