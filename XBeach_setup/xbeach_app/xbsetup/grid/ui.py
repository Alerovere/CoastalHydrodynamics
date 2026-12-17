"""Interactive grid & layers panel; no model generation or writes on import."""
from pathlib import Path
import os
import html,io,base64
import numpy as np
import ipywidgets as w
from IPython.display import display,clear_output,Image,HTML
from ipyleaflet import Map,GeoJSON,ImageOverlay,LayersControl,FullScreenControl,Marker,Icon,CircleMarker,DivIcon
from shapely.geometry import LineString,Polygon
from pyproj import Transformer
from .geometry import inspect_topobathy,domain_from_side,geojson_geometry
from .grid import generate_grid
from .figures import overview_figure,layers_figure
from .layers import interpolate_layers,ROLES
from .export import export_bundle
from .visual import raster_overlay
from .class_ui import ClassValueEditor,ERODIBILITY_STATES
from .vector_classes import VECTOR_SUFFIXES
from .project import read_topobathy_project


DEMO_DIR=Path(__file__).resolve().parents[2]/"examples"/"grid_demo"


def default_workspace():
    """Workspace folder: $XBSETUP_WORKSPACE, otherwise the current directory."""
    return Path(os.environ.get("XBSETUP_WORKSPACE") or Path.cwd())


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


class GridApp:
    def __init__(self,base_dir):
        self.base=Path(base_dir).resolve();self.info=None;self.grid=None;self.layers=[];self.last_export=None
        self._busy=False;self._map_layers=[];self._rows=[]
        self.path=w.Text(description="Topobathymetry",placeholder="Path to the GeoTIFF",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.project_path=w.Text(description="Topobathy project",placeholder="Output folder or grid_input.json",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.load_project=w.Button(description="Load project from Topobathymetry",layout=w.Layout(width="auto"))
        self.aoi_path=w.Text(description="Optional AOI",placeholder="Empty = raster footprint",layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.crs=w.Text(description="Metric CRS",placeholder="Empty = raster CRS",style={"description_width":"140px"})
        self.sign=w.Dropdown(description="Elevations",options=[("Positive up","positive_up"),("Positive depths","positive_down")])
        self.offset=w.FloatText(description="Offset Z (m)",value=0)
        self.load=w.Button(description="Load footprint",button_style="primary")
        self.demo=w.Button(description="Load synthetic example")
        self.side=w.Dropdown(description="Offshore side",options=[],disabled=True,style={"description_width":"140px"},layout=w.Layout(width="90%"))
        self.override=w.Checkbox(description="Override alfa manually",value=False)
        self.alfa=w.FloatText(description="alfa (°)",disabled=True)
        self.domain_text=w.HTML("Load a raster to determine origin and orientation.")
        self.map=Map(center=(45.4,12.4),zoom=11,scroll_wheel_zoom=True,layout=w.Layout(height="560px"))
        self.map.add(LayersControl());self.map.add(FullScreenControl())
        self.kind=w.Dropdown(description="Grid",options=[("Rotated rectilinear","rectilinear"),
            ("Curvilinear, gentle bend in the rectangle","curvilinear")],layout=w.Layout(width="420px"))
        self.fine=w.BoundedFloatText(description="Fine step (m)",value=30,min=.1,max=10000)
        self.deep=w.BoundedFloatText(description="Offshore step (m)",value=30,min=.1,max=10000)
        self.along=w.BoundedFloatText(description="Alongshore step (m)",value=10,min=.1,max=10000)
        self.limit_aspect=w.Checkbox(description="Limit cell elongation",value=True,indent=False)
        self.aspect=w.BoundedFloatText(description="Max aspect 1:",value=3,min=1,max=20,step=.5)
        self.level=w.FloatText(description="Z threshold (m)",value=-5)
        self.spacing=w.Dropdown(description="Cross-shore spacing",style={"description_width":"140px"},layout=w.Layout(width="90%"),
            options=[("Finer around the coast and islands (bed between two elevations)","coast"),
                     ("Fine from a Z threshold to the land side, growing offshore","threshold")])
        self.coast_step=w.BoundedFloatText(description="Minimum cell (m)",value=2,min=.1,max=10000)
        self.ratio=w.BoundedFloatText(description="Growth per cell",value=1.05,min=1.,max=1.1,step=.01)
        self.max_sea=w.BoundedFloatText(description="Maximum cell (m)",value=20,min=.1,max=10000)
        self.band_low=w.FloatText(description="Fine from Z (m)",value=-5)
        self.band_high=w.FloatText(description="to Z (m)",value=5)
        self.spacing_help=w.HTML()
        self.policy=w.Dropdown(description="NoData topo",options=[("Block export","block"),("Bounded nearest (explicit)","nearest")],style={"description_width":"140px"},layout=w.Layout(width="90%"))
        self.distance=w.BoundedFloatText(description="Max distance (m)",value=15,min=.1,max=10000,disabled=True,style={"description_width":"140px"})
        self.maxnodes=w.BoundedIntText(description="Node limit",value=400000,min=100,max=5000000)
        self.generate=w.Button(description="Generate grid and preview",button_style="primary",disabled=True)
        self.add_layer=w.Button(description="Add layer")
        self.layer_box=w.VBox([])
        self.process_layers=w.Button(description="Interpolate layers",disabled=True)
        self.name=w.Text(description="Run name",value="xbeach_grid",style={"description_width":"140px"})
        self.destination=w.Text(description="Output folder",value=str(self.base/"output_grid"),layout=w.Layout(width="95%"),style={"description_width":"140px"})
        self.export=w.Button(description="Export grid and layers",button_style="success",disabled=True)
        self.figure_format=w.Dropdown(description="Map format",value="png",style={"description_width":"140px"},
            options=[("PNG, 300 dpi","png"),("PDF, vector","pdf"),("SVG, vector","svg")])
        self.status=w.HTML();self.output=w.Output()
        self.load.on_click(self._load);self.demo.on_click(self._demo)
        self.load_project.on_click(self._load_project)
        self.side.observe(self._side_changed,names="value")
        self.override.observe(self._orientation_changed,names="value");self.alfa.observe(self._orientation_changed,names="value")
        self.generate.on_click(self._generate);self.add_layer.on_click(self._add_layer)
        self.process_layers.on_click(self._interpolate);self.export.on_click(self._export)
        for item in [self.path,self.crs,self.sign,self.offset,self.aoi_path]:item.observe(self._source_changed,names="value")
        for item in [self.kind,self.fine,self.deep,self.along,self.level,self.policy,self.distance,self.maxnodes,
                     self.spacing,self.coast_step,self.ratio,self.max_sea,self.band_low,self.band_high,
                     self.limit_aspect,self.aspect]:item.observe(self._grid_changed,names="value")
        self.threshold_box=controls([self.fine,self.deep,self.level])
        self.aspect_help=w.HTML()
        self.coast_box=w.VBox([controls([self.band_low,self.band_high]),controls([self.coast_step,self.max_sea,self.ratio])])
        self.widget=w.VBox([
            w.HTML("<h2>Step 2 · Grid</h2><p>The grid covers the valid data footprint; choose the offshore side on the map or from the menu.</p>"),
            self.project_path,self.load_project,self.path,self.aoi_path,controls([self.crs,self.sign,self.offset]),controls([self.load,self.demo]),
            self.map,self.side,controls([self.override,self.alfa]),self.domain_text,
            w.HTML("<h3>Grid</h3>"),
            controls([self.kind,self.along,self.maxnodes]),controls([self.limit_aspect,self.aspect]),self.aspect_help,
            self.spacing,self.spacing_help,
            self.threshold_box,self.coast_box,
            self.policy,self.distance,self.generate,
            w.HTML("<h3>Export</h3><p>The grid alone (x.grd, y.grd, bed.dep), its manifest and the maps. Bottom cover and other spatial layers are added in step 3, which exports the grid with its layers.</p>"),
            self.name,self.destination,self.figure_format,self.export,self.status,self.output])
        self.widget.layout.width="100%"
        for button in [self.generate,self.process_layers,self.add_layer,self.export]:button.layout.width="auto"
        self._spacing_visibility()

    def _spacing_visibility(self):
        limited=self.limit_aspect.value
        self.along.disabled=limited;self.aspect.disabled=not limited
        self.aspect_help.value=("<p style='color:#3d4b52;margin:2px 0 6px 0'>"+(
            f"No cell will be more than {self.aspect.value:g} times longer than wide. The alongshore step is set "
            "automatically (geometric mean of the smallest and largest cross-shore cells), and the largest cell is "
            f"reduced to at most smallest × {self.aspect.value:g}² if needed. Lower values give squarer cells and more nodes."
            if limited else "Alongshore step set by hand: cells can be elongated, e.g. 2 × 10 m near the coast.")+"</p>")
        coast=self.spacing.value=="coast"
        self.threshold_box.layout.display="none" if coast else ""
        self.coast_box.layout.display="" if coast else "none"
        self.spacing_help.value=("<p style='color:#3d4b52;margin:2px 0 6px 0'>"+(
            "The minimum cell is used wherever the bed lies between the two elevations (default −5 to +5 m), on the mainland "
            "shore and around islands and shoals. Away from these bands each cell is larger than the previous one by the "
            "growth per cell (1.05 = +5%, at most 1.10, so there are no jumps), up to the maximum cell, seaward and landward; "
            "between an island and the mainland the cells grow and shrink again. In a structured grid every cross-shore line "
            "shares the same spacing, so a band found anywhere alongshore is fine along the whole grid." if coast else
            "Equal fine and offshore steps give a nominal uniform resolution. Different steps keep the fine step from the "
            "Z threshold up to the landward side, high ground included, and grow gradually offshore.")+"</p>")

    def _message(self,text,error=False):
        self.status.value=f'<p style="color:{"#a52233" if error else "#245c48"}">{html.escape(text)}</p>'

    def _invalidate(self):
        self.grid=None;self.layers=[];self.export.disabled=True;self.process_layers.disabled=True

    def _source_changed(self,change):
        if self._busy:return
        self.info=None;self.generate.disabled=True;self.side.disabled=True;self._invalidate()
        self._clear_map();self._message("Source changed: press Load footprint.")

    def _grid_changed(self,change):
        self._spacing_visibility()
        self.distance.disabled=self.policy.value!="nearest"
        if self._busy:return
        self._invalidate();self._message("Settings changed: regenerate the grid.")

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
            self._add_map(ImageOverlay(url=url,bounds=bounds,name=f"Elevations {zrange[0]:.1f}–{zrange[1]:.1f} m",opacity=.8))
            features=[]
            for side in self.info["sides"]:
                features.append({"type":"Feature","properties":{"side_id":side["id"]},
                                 "geometry":geojson_geometry(LineString([side["start"],side["end"]]),self.info["crs"])})
            edges=GeoJSON(data={"type":"FeatureCollection","features":features},name="Selectable sides",style={"color":"#166b99","weight":6},hover_style={"color":"#ff9800","weight":9})
            edges.on_click(self._edge_clicked);self._add_map(edges)
            if self.info.get("aoi_geometry") is not None:
                self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(self.info["aoi_geometry"],self.info["crs"])},name="Topobathy AOI",style={"color":"#1a875a","weight":2,"fillOpacity":0,"interactive":False}))
            options=[]
            for s in self.info["sides"]:
                z=s["median_bed_level_m"];label="no samples" if z is None else f"median elevation {z:.1f} m"
                options.append((f"Side {s['id']+1} · {s['length_m']:.0f} m · {label}",s["id"]))
            self.side.options=options;self.side.value=self.info["suggested_side"];self.side.disabled=False
            self.override.value=False;self.generate.disabled=False
            self.map.fit_bounds(bounds)
            self._update_orientation()
            self._message("Footprint loaded. The suggested side is the deepest of the sampled ones: check the arrow direction.")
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
            if getattr(layer,"name","") in ["Actual domain","Offshore side","Origin and axis"]:
                self.map.remove(layer);self._map_layers.remove(layer)
        boundary=GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(Polygon(domain["boundary"]),self.info["crs"])},name="Actual domain",style={"color":"#d18424","weight":2,"fillOpacity":0,"interactive":False})
        self._add_map(boundary)
        side=self.info["sides"][self.side.value]
        self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":geojson_geometry(LineString([side["start"],side["end"]]),self.info["crs"])},name="Offshore side",style={"color":"#c93244","weight":7,"interactive":False}))
        start=domain["origin"]+domain["en"]*domain["W"]*.12
        tip=start+domain["es"]*min(domain["L"]*.3,domain["W"]*.3)
        tr=Transformer.from_crs(self.info["crs"],4326,always_xy=True)
        lon0,lat0=tr.transform(*start);lon,lat=tr.transform(*tip)
        olon,olat=tr.transform(*domain["origin"])
        self._add_map(CircleMarker(location=(olat,olon),radius=7,color="white",weight=2,fill_color="#b3203a",fill_opacity=1,name="Origin and axis"))
        # Grid point (1,1) and the directions of the XBeach indices i (cross-shore) and j (alongshore).
        reach=min(domain["L"],domain["W"])*.25
        for axis,label in [(domain["es"],"i"),(domain["en"],"j")]:
            end=domain["origin"]+axis*reach;elon,elat=tr.transform(*end)
            self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":[[olon,olat],[elon,elat]]}},
                                  name="Origin and axis",style={"color":"#b3203a","weight":3,"dashArray":"6 4"}))
            self._add_map(Marker(location=(elat,elon),name="Origin and axis",draggable=False,
                                 icon=DivIcon(html=f"<div class='xb-axis'>{label}</div>",icon_size=(16,16),icon_anchor=(8,8))))
        self._add_map(Marker(location=(olat,olon),name="Origin and axis",draggable=False,title="XBeach grid point (1,1)",
                             icon=DivIcon(html="<div class='xb-origin'>(1,1)</div>",icon_size=(48,22),icon_anchor=(-8,28))))
        self._add_map(GeoJSON(data={"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":[[lon0,lat0],[lon,lat]]}},name="Origin and axis",style={"color":"#bd2237","weight":4}))
        angle=domain["alfa_deg"]
        svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><path d="M5 16 H24 V8 L37 20 L24 32 V24 H5 Z" fill="#bd2237" stroke="white" transform="rotate({-angle:.2f} 20 20)"/></svg>'
        icon=Icon(icon_url="data:image/svg+xml;base64,"+base64.b64encode(svg.encode()).decode(),icon_size=(40,40),icon_anchor=(20,20))
        self._add_map(Marker(location=(lat,lon),name="Origin and axis",icon=icon,draggable=False))
        self.domain_text.value=(f"<b>Grid point (1,1):</b> X={domain['origin'][0]:.2f}, Y={domain['origin'][1]:.2f} m "
            "(offshore corner; i grows towards land, j along the coast) · "
            f"<b>alfa:</b> {angle:.2f}° counter-clockwise from East · <b>Size:</b> {domain['L']:.0f} × {domain['W']:.0f} m · "
            f"{html.escape(self.info['crs'])}<br>Arrow: <b>sea → land</b>. Exported coordinates will already be rotated.")

    def _demo(self,_=None):
        self.aoi_path.value=""
        self.path.value=str(DEMO_DIR/"topobathy_demo.tif")
        self.crs.value="";self.sign.value="positive_up";self.offset.value=0
        self._load()

    def _load_project(self,_=None):
        self._invalidate();self.info=None;self.generate.disabled=True;self.side.disabled=True;self._clear_map()
        try:
            path=Path(self.project_path.value).expanduser()
            if not path.is_absolute():path=self.base/path
            project=read_topobathy_project(path)
            self._busy=True
            self.path.value=project["topobathy"];self.aoi_path.value=project["aoi"];coastline=project.get("coastline")
            self.crs.value=project["crs"];self.sign.value=project.get("z_sign","positive_up");self.offset.value=project.get("z_offset",0.)
            self._busy=False;self._load()
            if self.info is not None:self.info["coastline_path"]=coastline
        except Exception as exc:self._busy=False;self._message(str(exc),True)

    def _generate(self,_=None):
        if self.info is None:return
        try:
            self._invalidate()
            self.grid=generate_grid(self.info,self.side.value,grid_kind=self.kind.value,
                fine_step_m=self.fine.value,deep_step_m=self.deep.value,along_step_m=self.along.value,
                fine_level_m=self.level.value,nodata_policy=self.policy.value,max_fill_distance_m=self.distance.value,
                max_nodes=self.maxnodes.value,alfa_override=self.alfa.value if self.override.value else None,
                spacing_mode=self.spacing.value,coast_step_m=self.coast_step.value,growth_ratio=self.ratio.value,
                max_sea_step_m=self.max_sea.value,max_land_step_m=self.max_sea.value,
                band_low_m=self.band_low.value,band_high_m=self.band_high.value,
                max_aspect_ratio=self.aspect.value if self.limit_aspect.value else None)
            self.process_layers.disabled=False
            self.export.disabled=bool((~np.isfinite(self.grid["z"])).any()) or bool(self._rows)
            self._preview()
            q=self.grid["quality"];missing=q["remaining_missing_nodes"]
            extra=f" Most elongated cell 1:{q['max_cell_aspect_ratio']:.1f}."
            limit=q.get("aspect_limit")
            if limit:
                self._busy=True;self.along.value=round(limit["alongshore_step_m"],2);self._busy=False
                extra+=f" Alongshore step {limit['alongshore_step_m']:.2f} m (automatic)."
                if limit["used_max_step_m"]<limit["requested_max_step_m"]-1e-9:
                    extra+=(f" Largest cell reduced from {limit['requested_max_step_m']:g} to {limit['used_max_step_m']:g} m "
                            "to respect the aspect limit.")
            if self.grid["config"].get("spacing_mode")=="coast":
                lo,hi=q["cross_shore_spacing_m"][0],q["cross_shore_spacing_m"][1]
                extra+=(f" Cross-shore cells {lo:.2f}–{hi:.2f} m, largest jump between neighbours "
                       f"×{q['max_adjacent_spacing_ratio']:.3f}.")
                if hi<.99*min(self.max_sea.value,(limit or {}).get("used_max_step_m",self.max_sea.value)):
                    extra+=" The maximum cell is not reached: the domain is too short for it at this growth."
            self._message(f"Grid: {q['nx']} × {q['ny']} cells; {q['nodes']:,} nodes. NoData: {missing}. "+
                          ("Export blocked: resolve the missing data." if missing else "Ready for layers/export.")+extra,
                          bool(missing))
        except Exception as exc:self._invalidate();self._message(str(exc),True)

    def _preview(self):
        with self.output:
            clear_output(wait=True)
            q=self.grid["quality"]
            labels=[("Nodes",f"{q['nodes']:,}"),("Cells",f"{q['nx']} × {q['ny']}"),
                    ("Max deviation from 90°",f"{q['max_angle_deviation_deg']:.3f}°"),
                    ("Actual cross-shore step",f"{q['cross_shore_spacing_m'][0]:.2f}–{q['cross_shore_spacing_m'][1]:.2f} m"),
                    ("Actual alongshore step",f"{q['alongshore_spacing_m'][0]:.2f}–{q['alongshore_spacing_m'][1]:.2f} m"),
                    ("Max adjacent step ratio",f"{q['max_adjacent_spacing_ratio']:.3f}"),
                    ("Nodes without topobathymetry",str(q['remaining_missing_nodes'])),
                    ("Explicitly filled nodes",str(q['source_topobathy']['filled_nodes']))]
            if "shoreline_trend_rmse_m" in q:
                labels.append(("Shoreline fit error (RMSE)",f"{q['shoreline_trend_rmse_m']:.2f} m"))
            display(HTML("<table>"+"".join(f"<tr><td>{label}</td><td>{value}</td></tr>" for label,value in labels)+"</table>"))
            import matplotlib.pyplot as plt
            from .figures import load_coastline
            coastline=load_coastline(self.grid)
            figures=[overview_figure(self.grid,self.name.value or "XBeach grid",coastline=coastline),
                     layers_figure(self.grid,self.layers,coastline=coastline)]
            for fig in figures:
                if fig is None:continue
                buf=io.BytesIO();fig.savefig(buf,format="png",dpi=130)
                display(Image(data=buf.getvalue(),width=1000));plt.close(fig)

    def _add_layer(self,_=None):
        role=w.Dropdown(options=[(r,r) for r in ROLES]+[("Grain size (D50 and D90)","granulometry")],description="Type",value="manning")
        name=w.Text(description="Name",value=f"layer_{len(self._rows)+1}")
        path=w.Text(description="File",layout=w.Layout(width="95%"))
        field=w.Text(description="Attribute",placeholder="For polygons; empty = value inside")
        polygon_mode=w.Dropdown(description="Polygon values",options=[("Assign by class","classes"),("Direct numeric attribute","field"),("Uniform value inside","constant")],
                                style={"description_width":"140px"},layout=w.Layout(width="95%"))
        units=w.Text(description="Input units",value="s m^-1/3")
        method=w.Dropdown(description="Method",options=["bilinear","nearest"])
        fallback=w.Checkbox(description="Value outside polygons / explicit NoData",value=False)
        default=w.FloatText(description="Value outside",value=.025)
        inside=w.FloatText(description="Value inside",value=0)
        outside_state=w.Dropdown(description="State outside",options=ERODIBILITY_STATES,value=200.)
        inside_state=w.Dropdown(description="State inside",options=ERODIBILITY_STATES,value=0.)
        outside_d50=w.Text(description="D50 outside",placeholder="Value required if enabled")
        outside_d90=w.Text(description="D90 outside",placeholder="Value required if enabled")
        overlap=w.Dropdown(description="Overlaps",options=[("Error","error"),("Last polygon wins","last_wins")],style={"description_width":"140px"})
        remove=w.Button(description="Remove",button_style="warning")
        def layer_changed():
            self.layers=[];self.export.disabled=True
            self._message("Layers changed: press Interpolate layers before exporting.")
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
                raise ValueError("For Grain size (D50 and D90) provide a polygon GeoJSON; for separate rasters use the D50 and D90 types.")
            if vector and mode=="field" and not row["field"].value.strip():
                raise ValueError("Enter the numeric attribute of the GeoJSON or choose another mode.")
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
                        except ValueError:raise ValueError("Enter D50 and D90 outside the polygons, or disable the outside value.") from None
                    if not np.isfinite(outside).all() or not (outside[1]>=outside[0]>0):
                        raise ValueError("Outside the polygons: D90 ≥ D50 > 0 required.")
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
            self._preview();self._message(f"{len(self.layers)} layers interpolated on the same grid.")
        except Exception as exc:self._message(str(exc),True)

    def _export(self,_=None):
        if self.grid is None:return
        try:
            # Always re-evaluate current layer controls; stale values cannot be exported.
            self.layers=interpolate_layers(self.grid,self._layer_specs())
            self.last_export=export_bundle(self.grid,self.layers,self.destination.value,self.name.value,self.figure_format.value)
            self._message(f"Grid and layers exported: {self.last_export}")
        except Exception as exc:self._message(str(exc),True)


def launch(base_dir=None):
    try:
        from google.colab import output
        output.enable_custom_widget_manager()
    except ImportError:
        pass
    app=GridApp(base_dir or default_workspace())
    display(app.widget)
    return app
