"""Notebook interface; no model generation or writes on import."""
from pathlib import Path
import html,io,base64
import numpy as np
import ipywidgets as w
from IPython.display import display,clear_output,Image,HTML
from ipyleaflet import Map,GeoJSON,ImageOverlay,LayersControl,FullScreenControl,Marker,Icon,CircleMarker
from shapely.geometry import LineString,Polygon
from pyproj import Transformer
from .geometry import inspect_topobathy,domain_from_side,geojson_geometry
from .grid import generate_grid,preview_figure
from .layers import interpolate_layers,ROLES
from .export import export_bundle
from .visual import raster_overlay
from .class_ui import ClassValueEditor,ERODIBILITY_STATES
from .vector_classes import VECTOR_SUFFIXES
from .project import read_module1_project


def controls(items):
    for item in items:
        if isinstance(item,w.Button):
            item.layout.width="auto"
        elif not item.layout.width:
            item.layout.width="320px"
            item.layout.max_width="100%"
        if hasattr(item,"description") and hasattr(item,"style") and not isinstance(item,w.Button):
            item.style.description_width="140px"
    return w.HBox(items,layout=w.Layout(flex_flow="row wrap",width="100%"))


class Module2App:
    def __init__(self,base_dir):
        self.base=Path(base_dir).resolve();self.info=None;self.grid=None;self.layers=[];self.last_export=None
        self._busy=False;self._map_layers=[];self._rows=[]
        self.path=w.Text(description="Topobatimetria",placeholder="Percorso del GeoTIFF",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.project_path=w.Text(description="Progetto modulo 1",placeholder="Cartella output oppure module2_input.json",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.load_project=w.Button(description="Carica progetto dal notebook 01",layout=w.Layout(width="auto"))
        self.aoi_path=w.Text(description="AOI facoltativa",placeholder="Vuoto = impronta del raster",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.crs=w.Text(description="CRS metrico",placeholder="Vuoto = CRS del raster",style={"description_width":"140px"})
        self.sign=w.Dropdown(description="Quote",options=[("Positive verso l'alto","positive_up"),("Profondita positive","positive_down")])
        self.offset=w.FloatText(description="Offset Z (m)",value=0)
        self.load=w.Button(description="Carica impronta",button_style="primary")
        self.demo=w.Button(description="Carica esempio sintetico")
        self.side=w.Dropdown(description="Bordo offshore",options=[],disabled=True,style={"description_width":"140px"},layout=w.Layout(width="90%"))
        self.override=w.Checkbox(description="Correggi alfa manualmente",value=False)
        self.alfa=w.FloatText(description="alfa (°)",disabled=True)
        self.domain_text=w.HTML("Carica un raster per determinare origine e orientamento.")
        self.map=Map(center=(45.4,12.4),zoom=11,scroll_wheel_zoom=True,layout=w.Layout(height="560px"))
        self.map.add(LayersControl());self.map.add(FullScreenControl())
        self.kind=w.Dropdown(description="Griglia",options=[("Rettilinea orientata","rectilinear"),("Curvilinea smussata","curvilinear")])
        self.fine=w.BoundedFloatText(description="Passo fine (m)",value=30,min=.1,max=10000)
        self.deep=w.BoundedFloatText(description="Al largo (m)",value=30,min=.1,max=10000)
        self.along=w.BoundedFloatText(description="Lungo bordo (m)",value=30,min=.1,max=10000)
        self.level=w.FloatText(description="Soglia Z (m)",value=-5)
        self.policy=w.Dropdown(description="NoData topo",options=[("Blocca export","block"),("Nearest limitato (esplicito)","nearest")],style={"description_width":"140px"},layout=w.Layout(width="90%"))
        self.distance=w.BoundedFloatText(description="Distanza max (m)",value=15,min=.1,max=10000,disabled=True,style={"description_width":"140px"})
        self.maxnodes=w.BoundedIntText(description="Limite nodi",value=400000,min=100,max=5000000)
        self.generate=w.Button(description="Genera griglia e anteprima",button_style="primary",disabled=True)
        self.add_layer=w.Button(description="Aggiungi layer")
        self.layer_box=w.VBox([])
        self.process_layers=w.Button(description="Interpola i layer",disabled=True)
        self.name=w.Text(description="Nome elaborazione",value="griglia_xbeach",style={"description_width":"140px"})
        self.destination=w.Text(description="Cartella output",value=str(self.base/"output_modulo2"),layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.export=w.Button(description="Esporta modulo 2",button_style="success",disabled=True)
        self.status=w.HTML();self.output=w.Output()
        self.load.on_click(self._load);self.demo.on_click(self._demo)
        self.load_project.on_click(self._load_project)
        self.side.observe(self._side_changed,names="value")
        self.override.observe(self._orientation_changed,names="value");self.alfa.observe(self._orientation_changed,names="value")
        self.generate.on_click(self._generate);self.add_layer.on_click(self._add_layer)
        self.process_layers.on_click(self._interpolate);self.export.on_click(self._export)
        for item in [self.path,self.crs,self.sign,self.offset,self.aoi_path]:item.observe(self._source_changed,names="value")
        for item in [self.kind,self.fine,self.deep,self.along,self.level,self.policy,self.distance,self.maxnodes]:item.observe(self._grid_changed,names="value")
        self.widget=w.VBox([
            w.HTML("<h2>Modulo 2 · griglia e layer</h2><p>Copertura dell'impronta valida; scegli il lato offshore sulla mappa o dal menu.</p>"),
            self.project_path,self.load_project,self.path,self.aoi_path,controls([self.crs,self.sign,self.offset]),controls([self.load,self.demo]),
            self.map,self.side,controls([self.override,self.alfa]),self.domain_text,
            w.HTML("<h3>Griglia</h3><p>Passi uguali = risoluzione uniforme nominale. Passi diversi = raccordo graduale e fascia fine per Z ≥ soglia, anche sul terreno alto.</p>"),
            controls([self.kind,self.fine,self.deep]),controls([self.along,self.level,self.maxnodes]),
            self.policy,self.distance,self.generate,
            w.HTML("<h3>Layer facoltativi</h3><p>Raster o poligoni georeferenziati. Manning: classi lette dal tuo GeoJSON e valori scelti da te. Per non_erodible: <b>spessore erodibile</b>, erodibile = 200 m, non erodibile = 0 m.</p>"),
            self.add_layer,self.layer_box,self.process_layers,
            w.HTML("<h3>Export</h3><p>File spaziali e metadati per i moduli 3/4. Nessuna forzante, data di simulazione o esecuzione del modello viene inventata.</p>"),
            self.name,self.destination,self.export,self.status,self.output])
        self.widget.layout.width="100%"
        for button in [self.generate,self.process_layers,self.add_layer,self.export]:button.layout.width="auto"

    def _message(self,text,error=False):
        self.status.value=f'<p style="color:{"#a52233" if error else "#245c48"}">{html.escape(text)}</p>'

    def _invalidate(self):
        self.grid=None;self.layers=[];self.export.disabled=True;self.process_layers.disabled=True

    def _source_changed(self,change):
        if self._busy:return
        self.info=None;self.generate.disabled=True;self.side.disabled=True;self._invalidate()
        self._clear_map();self._message("Sorgente modificata: premi Carica impronta.")

    def _grid_changed(self,change):
        self.distance.disabled=self.policy.value!="nearest"
        if self._busy:return
        self._invalidate();self._message("Impostazioni cambiate: rigenera la griglia.")

    def _clear_map(self):
        for layer in self._map_layers:
            if layer in self.map.layers:self.map.remove(layer)
        self._map_layers=[]

    def _add_map(self,layer):
        self.map.add(layer);self._map_layers.append(layer)

    def _load(self,_=None):
        try:
            self._busy=True;self._invalidate();self._clear_map()
            path=Path(self.path.value).expanduser()
            if not path.is_absolute():path=self.base/path
            aoi=Path(self.aoi_path.value).expanduser() if self.aoi_path.value.strip() else None
            if aoi is not None and not aoi.is_absolute():aoi=self.base/aoi
            self.info=inspect_topobathy(path,self.crs.value or None,z_sign=self.sign.value,z_offset=self.offset.value,aoi_path=aoi)
            url,bounds,zrange=raster_overlay(path,self.sign.value,self.offset.value)
            self._add_map(ImageOverlay(url=url,bounds=bounds,name=f"Quote {zrange[0]:.1f}–{zrange[1]:.1f} m",opacity=.8))
            features=[]
            for side in self.info["sides"]:
                features.append({"type":"Feature","properties":{"side_id":side["id"]},
                                 "geometry":geojson_geometry(LineString([side["start"],side["end"]]),self.info["crs"])})
            edges=GeoJSON(data={"type":"FeatureCollection","features":features},name="Bordi selezionabili",style={"color":"#166b99","weight":6},hover_style={"color":"#ff9800","weight":9})
            edges.on_click(self._edge_clicked);self._add_map(edges)
            if self.info.get("aoi_geometry") is not None:
                self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(self.info["aoi_geometry"],self.info["crs"])},name="AOI modulo 1",style={"color":"#1a875a","weight":2,"fillOpacity":0,"interactive":False}))
            options=[]
            for s in self.info["sides"]:
                z=s["median_bed_level_m"];label="senza campioni" if z is None else f"quota mediana {z:.1f} m"
                options.append((f"Bordo {s['id']+1} · {s['length_m']:.0f} m · {label}",s["id"]))
            self.side.options=options;self.side.value=self.info["suggested_side"];self.side.disabled=False
            self.override.value=False;self.generate.disabled=False
            self.map.fit_bounds(bounds)
            self._update_orientation()
            self._message("Impronta caricata. Il lato proposto e il piu profondo tra quelli campionati: controlla il verso della freccia.")
        except Exception as exc:
            self.info=None;self.generate.disabled=True;self.side.disabled=True;self._message(str(exc),True)
        finally:self._busy=False

    def _edge_clicked(self,**event):
        feature=event.get("feature",{})
        props=feature.get("properties",event.get("properties",{}))
        if "side_id" in props:self.side.value=int(props["side_id"])

    def _side_changed(self,change):
        if self._busy or self.info is None:return
        self._busy=True;self.override.value=False;self._busy=False
        self._invalidate();self._update_orientation()

    def _orientation_changed(self,change):
        if self._busy or self.info is None:return
        self._invalidate();self._update_orientation()

    def _update_orientation(self):
        if self.info is None:return
        if not self.override.value:
            self._busy=True;self.alfa.value=self.info["sides"][self.side.value]["alfa_deg"];self._busy=False
        self.alfa.disabled=not self.override.value
        domain=domain_from_side(self.info,self.side.value,self.alfa.value if self.override.value else None)
        for layer in list(self._map_layers):
            if getattr(layer,"name","") in ["Dominio effettivo","Bordo offshore","Origine e asse"]:
                self.map.remove(layer);self._map_layers.remove(layer)
        boundary=GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(Polygon(domain["boundary"]),self.info["crs"])},name="Dominio effettivo",style={"color":"#d18424","weight":2,"fillOpacity":0,"interactive":False})
        self._add_map(boundary)
        side=self.info["sides"][self.side.value]
        self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(LineString([side["start"],side["end"]]),self.info["crs"])},name="Bordo offshore",style={"color":"#c93244","weight":7,"interactive":False}))
        start=domain["origin"]+domain["en"]*domain["W"]*.12
        tip=start+domain["es"]*min(domain["L"]*.3,domain["W"]*.3)
        tr=Transformer.from_crs(self.info["crs"],4326,always_xy=True)
        lon0,lat0=tr.transform(*start);lon,lat=tr.transform(*tip)
        olon,olat=tr.transform(*domain["origin"])
        self._add_map(CircleMarker(location=(olat,olon),radius=6,color="#bd2237",fill_opacity=1,name="Origine e asse"))
        self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":[[lon0,lat0],[lon,lat]]}},name="Origine e asse",style={"color":"#bd2237","weight":4}))
        angle=domain["alfa_deg"]
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><path d="M5 16 H24 V8 L37 20 L24 32 V24 H5 Z" fill="#bd2237" stroke="white" transform="rotate({-angle:.2f} 20 20)"/></svg>'
        icon=Icon(icon_url="data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode(),icon_size=(40,40),icon_anchor=(20,20))
        self._add_map(Marker(location=(lat,lon),name="Origine e asse",icon=icon))
        self.domain_text.value=(f"<b>Origine geometrica:</b> X={domain['origin'][0]:.2f}, Y={domain['origin'][1]:.2f} m · "
            f"<b>alfa:</b> {angle:.2f}° antiorario da Est · <b>Dimensioni:</b> {domain['L']:.0f} × {domain['W']:.0f} m · "
            f"{html.escape(self.info['crs'])}<br>Freccia: <b>mare → terra</b>. Le coordinate esportate saranno gia ruotate.")

    def _demo(self,_=None):
        self.aoi_path.value=""
        self.path.value=str(self.base/"examples/module2/topobaty_demo.tif")
        self.crs.value="";self.sign.value="positive_up";self.offset.value=0
        self._load()

    def _load_project(self,_=None):
        self._invalidate();self.info=None;self.generate.disabled=True;self.side.disabled=True;self._clear_map()
        try:
            path=Path(self.project_path.value).expanduser()
            if not path.is_absolute():path=self.base/path
            project=read_module1_project(path)
            self._busy=True
            self.path.value=project["topobathy"];self.aoi_path.value=project["aoi"]
            self.crs.value=project["crs"];self.sign.value=project.get("z_sign","positive_up");self.offset.value=project.get("z_offset",0.)
            self._busy=False;self._load()
        except Exception as exc:self._busy=False;self._message(str(exc),True)

    def _generate(self,_=None):
        if self.info is None:return
        try:
            self._invalidate()
            self.grid=generate_grid(self.info,self.side.value,grid_kind=self.kind.value,
                fine_step_m=self.fine.value,deep_step_m=self.deep.value,along_step_m=self.along.value,
                fine_level_m=self.level.value,nodata_policy=self.policy.value,max_fill_distance_m=self.distance.value,
                max_nodes=self.maxnodes.value,alfa_override=self.alfa.value if self.override.value else None)
            self.process_layers.disabled=False
            self.export.disabled=bool((~np.isfinite(self.grid["z"])).any()) or bool(self._rows)
            self._preview()
            q=self.grid["quality"];missing=q["remaining_missing_nodes"]
            self._message(f"Griglia: {q['nx']} × {q['ny']} celle; {q['nodes']:,} nodi. NoData: {missing}. "+
                          ("Export bloccato: risolvi i dati mancanti." if missing else "Pronta per layer/export."),bool(missing))
        except Exception as exc:self._invalidate();self._message(str(exc),True)

    def _preview(self):
        with self.output:
            clear_output(wait=True)
            q=self.grid["quality"]
            labels=[("Nodi",f"{q['nodes']:,}"),("Celle",f"{q['nx']} × {q['ny']}"),
                    ("Scostamento massimo da 90°",f"{q['max_angle_deviation_deg']:.3f}°"),
                    ("Passo trasversale effettivo",f"{q['cross_shore_spacing_m'][0]:.2f}–{q['cross_shore_spacing_m'][1]:.2f} m"),
                    ("Passo lungo bordo effettivo",f"{q['alongshore_spacing_m'][0]:.2f}–{q['alongshore_spacing_m'][1]:.2f} m"),
                    ("Rapporto massimo passi adiacenti",f"{q['max_adjacent_spacing_ratio']:.3f}"),
                    ("Nodi senza topobatimetria",str(q['remaining_missing_nodes'])),
                    ("Nodi riempiti esplicitamente",str(q['source_topobathy']['filled_nodes']))]
            if "shoreline_trend_rmse_m" in q:
                labels.append(("Errore del fit costiero (RMSE)",f"{q['shoreline_trend_rmse_m']:.2f} m"))
            display(HTML("<table>"+"".join(f"<tr><td>{label}</td><td>{value}</td></tr>" for label,value in labels)+"</table>"))
            fig=preview_figure(self.grid,self.layers)
            buf=io.BytesIO();fig.savefig(buf,format="png",dpi=110,bbox_inches="tight")
            display(Image(data=buf.getvalue(),width=1000))
            import matplotlib.pyplot as plt
            plt.close(fig)

    def _add_layer(self,_=None):
        role=w.Dropdown(options=[(r,r) for r in ROLES]+[("Granulometria (D50 e D90)","granulometry")],description="Tipo",value="manning")
        name=w.Text(description="Nome",value=f"layer_{len(self._rows)+1}")
        path=w.Text(description="File",layout=w.Layout(width="95%"))
        field=w.Text(description="Attributo",placeholder="Per poligoni; vuoto = valore dentro")
        polygon_mode=w.Dropdown(description="Valori poligoni",options=[("Assegna per classe","classes"),("Attributo numerico diretto","field"),("Valore uniforme dentro","constant")],
                                style={"description_width":"140px"},layout=w.Layout(width="95%"))
        units=w.Text(description="Unita input",value="s m^-1/3")
        method=w.Dropdown(description="Metodo",options=["bilinear","nearest"])
        fallback=w.Checkbox(description="Valore fuori poligoni / NoData esplicito",value=False)
        default=w.FloatText(description="Valore fuori",value=.025)
        inside=w.FloatText(description="Valore dentro",value=0)
        outside_state=w.Dropdown(description="Stato fuori",options=ERODIBILITY_STATES,value=200.)
        inside_state=w.Dropdown(description="Stato dentro",options=ERODIBILITY_STATES,value=0.)
        outside_d50=w.Text(description="D50 fuori",placeholder="Valore richiesto se abilitato")
        outside_d90=w.Text(description="D90 fuori",placeholder="Valore richiesto se abilitato")
        overlap=w.Dropdown(description="Sovrapposizioni",options=[("Errore","error"),("Ultimo poligono prevale","last_wins")],style={"description_width":"140px"})
        remove=w.Button(description="Rimuovi",button_style="warning")
        def layer_changed():
            self.layers=[];self.export.disabled=True
            self._message("Layer cambiati: premi Interpola i layer prima di esportare.")
        def resolved_path():
            p=Path(path.value).expanduser()
            return p if p.is_absolute() else self.base/p
        editor=ClassValueEditor(resolved_path,layer_changed)
        row=dict(role=role,name=name,path=path,field=field,units=units,method=method,
                 fallback=fallback,default=default,inside=inside,overlap=overlap,
                 polygon_mode=polygon_mode,class_editor=editor,outside_state=outside_state,inside_state=inside_state,
                 outside_d50=outside_d50,outside_d90=outside_d90)
        def show_controls():
            vector=Path(path.value).suffix.lower() in VECTOR_SUFFIXES
            polygon_mode.layout.display="" if vector else "none"
            editor.layout.display="" if vector and polygon_mode.value=="classes" else "none"
            field.layout.display="" if vector and polygon_mode.value=="field" else "none"
            binary=role.value=="non_erodible"
            grain=role.value=="granulometry"
            polygon_mode.disabled=grain
            default.layout.display="none" if binary or grain else ""
            outside_d50.layout.display="" if grain else "none"
            outside_d90.layout.display="" if grain else "none"
            outside_state.layout.display="" if binary else "none"
            inside_state.layout.display="" if binary and vector and polygon_mode.value=="constant" else "none"
            inside.layout.display="" if not binary and vector and polygon_mode.value=="constant" else "none"
            method.layout.display="none" if vector else ""
        fallback.layout.width="95%";fallback.style.description_width="initial"
        row["box"]=w.VBox([controls([role,name,remove]),path,controls([units,method]),polygon_mode,
                           editor,field,fallback,controls([default,inside,outside_state,inside_state,outside_d50,outside_d90]),overlap],layout=w.Layout(border="1px solid #ccd8df",padding="10px",width="100%"))
        def changed(change):
            layer_changed()
            if change["owner"] is path:editor.invalidate()
            if change["owner"] is role:
                editor.set_role(role.value)
                units.value="mm" if role.value=="granulometry" else ROLES[role.value][0]
                units.disabled=role.value=="non_erodible"
                if role.value=="granulometry":polygon_mode.value="classes"
                if role.value=="categorical":method.value="nearest"
                method.disabled=role.value=="categorical"
            if change["owner"] in [role,units]:
                editor.clear_values();outside_d50.value="";outside_d90.value=""
            show_controls()
        for item in list(row.values()):
            if isinstance(item,w.ValueWidget):item.observe(changed,names="value")
        def removed(_):
            self._rows.remove(row);self.layer_box.children=tuple(r["box"] for r in self._rows)
            self.layers=[];self.export.disabled=True
        remove.on_click(removed)
        self._rows.append(row);self.layer_box.children=tuple(r["box"] for r in self._rows)
        self.export.disabled=True;show_controls()

    def _layer_specs(self):
        specs=[]
        for row in self._rows:
            path=Path(row["path"].value).expanduser()
            if not path.is_absolute():path=self.base/path
            vector=path.suffix.lower() in VECTOR_SUFFIXES
            mode=row["polygon_mode"].value
            binary=row["role"].value=="non_erodible"
            grain=row["role"].value=="granulometry"
            if grain and not vector:
                raise ValueError("Per Granulometria (D50 e D90) indica un GeoJSON di poligoni; per raster separati usa i tipi D50 e D90.")
            if vector and mode=="field" and not row["field"].value.strip():
                raise ValueError("Indica l'attributo numerico del GeoJSON oppure scegli un'altra modalità.")
            spec=dict(role=row["role"].value,name=row["name"].value,path=str(path),
                field=(row["field"].value.strip() or None) if vector and mode=="field" else None,
                input_units="m" if binary else row["units"].value,method=row["method"].value,
                default_value=(row["outside_state"].value if binary else row["default"].value) if row["fallback"].value else None,
                inside_value=row["inside_state"].value if binary else row["inside"].value,
                overlap_policy=row["overlap"].value)
            if vector and mode=="classes":spec.update(row["class_editor"].specification())
            if grain:
                outside=[None,None]
                if row["fallback"].value:
                    for i,key in enumerate(["outside_d50","outside_d90"]):
                        text=row[key].value.strip()
                        try:outside[i]=float(text.replace(",","."))
                        except ValueError:raise ValueError("Indica D50 e D90 fuori dai poligoni, oppure disabilita il valore esterno.") from None
                    if not np.isfinite(outside).all() or not (outside[1]>=outside[0]>0):
                        raise ValueError("Fuori dai poligoni: richiesto D90 ≥ D50 > 0.")
                other=spec.pop("class_values_d90")
                specs.extend([dict(spec,role="D50",name=spec["name"]+"_D50",default_value=outside[0]),
                              dict(spec,role="D90",name=spec["name"]+"_D90",class_values=other,default_value=outside[1])])
                continue
            specs.append(spec)
        return specs

    def _interpolate(self,_=None):
        if self.grid is None:return
        self.layers=[];self.export.disabled=True
        try:
            self.layers=interpolate_layers(self.grid,self._layer_specs())
            self.export.disabled=not np.isfinite(self.grid["z"]).all()
            self._preview();self._message(f"{len(self.layers)} layer interpolati sulla medesima griglia.")
        except Exception as exc:self._message(str(exc),True)

    def _export(self,_=None):
        if self.grid is None:return
        try:
            # Always re-evaluate current layer controls; stale values cannot be exported.
            self.layers=interpolate_layers(self.grid,self._layer_specs())
            self.last_export=export_bundle(self.grid,self.layers,self.destination.value,self.name.value)
            self._message(f"Modulo 2 esportato: {self.last_export}")
        except Exception as exc:self._message(str(exc),True)


def launch(base_dir=None):
    try:
        from google.colab import output
        output.enable_custom_widget_manager()
    except ImportError:
        pass
    app=Module2App(base_dir or Path(__file__).resolve().parents[1])
    display(app.widget)
    return app
