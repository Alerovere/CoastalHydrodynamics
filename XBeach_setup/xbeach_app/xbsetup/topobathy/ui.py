"""Topobathymetry panel; all interpolation, CRS and export work lives in other modules."""
from pathlib import Path
import html,io,json
import numpy as np
import ipywidgets as w
from IPython.display import display,clear_output,Image
from ipyleaflet import Map,GeoJSON,LayersControl
from shapely.geometry import mapping
from .io import inspect_source,prepare_aoi,discover_example,guess_role,RASTERS,VECTORS,TABLES,require
from .surface import build_surface,OverlapChoiceRequired
from .export import export_surface
from .plotting import preview,profile_figure,overlap_figure
from .uploads import save_uploads
from .describe import source_summary


def number(text,label):
    require(str(text).strip()!='',f'Enter {label}, even 0 if no correction is needed.')
    try:value=float(str(text).strip().replace(',','.'))
    except ValueError:raise ValueError(f'{label}: a number is required.') from None
    require(np.isfinite(value),f'{label}: value is not finite.')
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
        self.read=w.Button(description='Read metadata');self.remove=w.Button(description='Remove',button_style='warning')
        self.role=w.Dropdown(description='Role',options=[('Topography / LiDAR','topography'),('Bathymetry','bathymetry'),('Mixed elevations','mixed'),('Coastline','coastline')],value=role)
        self.layer=w.Dropdown(description='Vector layer',options=[('',None)])
        self.zmode=w.Dropdown(description='Elevation from',options=[('Attribute field','field'),('Geometry Z','geometry'),('Constant value','constant')])
        self.zfield=w.Dropdown(description='Elevation field',options=[('Choose a field',None)])
        self.constant=w.FloatText(description='Constant elevation',value=0)
        self.band=w.BoundedIntText(description='Raster band',value=1,min=1,max=999)
        self.sign=w.Dropdown(description='Z sign',options=[('Positive up','positive_up'),('Positive depths','positive_down')])
        self.units=w.Dropdown(description='Z units',options=['m','cm','mm'])
        self.offset=w.Text(description='Offset Z (m)',placeholder='Required: 0 or a correction')
        self.crs=w.Text(description='CRS if missing',placeholder='e.g. EPSG:32632')
        self.priority=w.BoundedIntText(description='Priority',value=10,min=-1000,max=10000)
        self.header=w.Checkbox(description='Table has header',value=Path(str(path)).suffix.lower()!='.xyz')
        self.xfield=w.Dropdown(description='X column',options=[('',None)])
        self.yfield=w.Dropdown(description='Y column',options=[('',None)])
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
        self.app.invalidate();self.info.value='File changed: press Read metadata.';self.visibility()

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
            self.zfield.options=[('Choose a field',None)]+[(s,s) for s in fields]
            known=next((f for f in fields if f.lower() in ['value','z','quota','elevation','elev','depth','profondita','profondità']),None)
            self.zfield.value=known
            self.crs.disabled=bool(self.meta.get('crs'))
            if kind=='raster':self.band.max=self.meta['bands'];self.band.value=1
            if kind=='table':
                self.xfield.options=self.yfield.options=[(f,f) for f in fields]
                if len(fields)>=3:
                    self.xfield.value=fields[0];self.yfield.value=fields[1];self.zfield.value=known or fields[2]
            self.info.value=source_summary(self.meta)
        except Exception as exc:self.meta=None;self.info.value=f'<span style="color:#a42635">{html.escape(str(exc))}</span>'
        finally:self.busy=False;self.visibility();self.app.invalidate()

    def specification(self):
        require(self.meta is not None,f'{self.path.value}: press Read metadata.')
        spec=dict(path=str(self.resolved_path()),role=self.role.value,layer=self.layer.value,
                  z_mode=self.zmode.value,z_field=self.zfield.value,constant_z=self.constant.value,
                  z_sign=self.sign.value,z_units=self.units.value,offset_m=number(self.offset.value,'the vertical offset'),
                  priority=self.priority.value,band=self.band.value,crs_if_missing=self.crs.value or None)
        if self.meta['kind']=='vector' and self.zmode.value=='field':require(self.zfield.value is not None,'Choose the field that contains the elevations.')
        if self.meta['kind']=='table':
            spec.update(x_field=self.xfield.value,y_field=self.yfield.value,z_field=self.zfield.value,header=self.header.value)
            if not self.header.value:
                for key in ['x_field','y_field','z_field']:spec[key]=int(spec[key])
        return spec


class TopobathyApp:
    def __init__(self,base_dir):
        self.base=Path(base_dir).resolve();self.sources=[];self.result=None;self.last_export=None
        self.folder=w.Text(description='Data folder',value=str(self.base/'Example'),layout=w.Layout(width='95%'))
        self.scan=w.Button(description='Read example folder',button_style='primary')
        self.aoi=w.Text(description='AOI file',layout=w.Layout(width='95%'))
        self.aoi_crs=w.Text(description='AOI CRS if missing',placeholder='Only if missing in the file')
        self.aoi_layer=w.Text(description='AOI layer',placeholder='Empty = first layer')
        self.work_crs=w.Text(description='Working CRS',placeholder='Empty = automatic UTM from AOI')
        self.inspect_aoi=w.Button(description='Show AOI and UTM')
        self.aoi_info=w.HTML();self.map=Map(center=(44.1,8.25),zoom=12,scroll_wheel_zoom=True,layout=w.Layout(height='400px'))
        self.map.add(LayersControl());self.aoi_map=None
        self.files=w.Textarea(description='Data paths',placeholder='One path per line; raster, GeoJSON, GPKG, SHP, CSV, XYZ',layout=w.Layout(width='95%',height='80px'))
        self.add_files=w.Button(description='Add listed files');self.empty=w.Button(description='Add empty source')
        self.upload=w.FileUpload(multiple=True,description='Upload files',accept='.tif,.tiff,.asc,.vrt,.img,.gpkg,.geojson,.json,.shp,.shx,.dbf,.prj,.cpg,.csv,.xyz,.txt,.zip')
        self.import_upload=w.Button(description='Import uploads')
        self.rows=w.VBox([]);self.zero_offsets=w.Button(description='Explicitly set all offsets to 0 m')
        self.resolution=w.BoundedFloatText(description='Output step (m)',value=5,min=.1,max=1000)
        self.buffer=w.BoundedFloatText(description='AOI context (m)',value=100,min=0,max=10000)
        self.band=w.BoundedFloatText(description='Junction blending (m)',value=50,min=0,max=1000)
        self.method=w.Dropdown(description='Interpolation',options=[('Continuous linear TIN','linear'),('Smooth Clough-Tocher','smooth')])
        self.separate=w.Checkbox(description='Use coastline and bathymetry to separate land and sea',value=True)
        self.coast_constraint=w.Checkbox(description='Constrain the coastline to the given elevation and preserve islands observed in the DTMs',value=True,
                                         layout=w.Layout(width='95%'),style={'description_width':'initial'})
        self.offshore=w.Checkbox(description='Extend the offshore edge linearly to the AOI',value=True)
        self.overlap=w.Dropdown(description='Overlaps',options=[('Choose when present',None),('Interpolate / blend','interpolate'),('Prefer onland topography','topography'),('Prefer bathymetry','bathymetry')],layout=w.Layout(width='95%'))
        self.max_edge=w.BoundedFloatText(description='Max TIN edge (m)',value=500,min=1,max=10000)
        self.max_distance=w.BoundedFloatText(description='Data distance (m)',value=300,min=1,max=10000)
        self.fill=w.BoundedFloatText(description='Other gaps, nearest (m)',value=0,min=0,max=10000)
        self.max_cells=w.BoundedIntText(description='Cell limit',value=4000000,min=100,max=20000000)
        self.max_samples=w.BoundedIntText(description='Sample limit',value=300000,min=100,max=2000000)
        self.run=w.Button(description='Build topobathy surface',button_style='primary')
        self.focus=w.Checkbox(description='Highlight the −5 / +5 m band in the colour scales',value=True)
        self.name=w.Text(description='Project name',value='topobathy_project')
        self.destination=w.Text(description='Output folder',value=str(self.base/'output_topobathy'),layout=w.Layout(width='95%'))
        self.export=w.Button(description='Export for the grid step',button_style='success',disabled=True)
        self.status=w.HTML();self.upload_status=w.HTML();self.overlap_note=w.HTML();self.output=w.Output()
        self.widget=w.VBox([w.HTML('<h2>Step 1 · Continuous topobathymetry</h2><p>Load the AOI and the sources. For each file choose how to read the elevation and enter a vertical offset, even 0 m.</p>'),
            self.folder,self.scan,self.aoi,row(self.aoi_crs,self.aoi_layer,self.work_crs),self.inspect_aoi,self.aoi_info,self.map,
            w.HTML('<h3>Sources</h3><p>For Shapefiles upload .shp/.shx/.dbf/.prj together, or a ZIP. For large files use paths inside the workspace folder. Uploads are saved in uploads/.</p>'),
            self.files,row(self.add_files,self.empty),row(self.upload,self.import_upload),self.upload_status,self.zero_offsets,self.rows,
            w.HTML('<h3>Surface and blending</h3><p>With the constraint active the coastline follows the given elevation (0 m in the example), topography prevails on land and bathymetry at sea. Separate emergent features are recognised only from positive topographic samples and keep their surveyed elevations, without external layers. Free overlap handling is available when the constraint is disabled. Elevations use the offsets you enter.</p>'),
            row(self.resolution,self.buffer,self.band),row(self.method,self.max_edge,self.max_distance),self.separate,self.coast_constraint,self.offshore,self.overlap,self.overlap_note,
            row(self.fill,self.max_cells,self.max_samples),self.run,self.focus,
            w.HTML('<h3>Export</h3><p>GeoTIFF, AOI, coastline, profiles and a project that the Grid step can load. Areas extended beyond the data are shown on the coverage map.</p>'),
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
        self.overlap_note.value=('<p style="color:#5b6b73;margin:0 0 6px 0">Overlaps are not needed while the coastal constraint is active: '
            'topography is used on the land side and bathymetry on the sea side of the coastline. '
            'Untick the constraint to choose how overlapping surfaces are merged.</p>') if active else ''
        self.band.description='Coastal blending (m)' if active else 'Junction blending (m)'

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
            if path.strip():self.add_source(path.strip(),guess_role(path.strip()))
        self.files.value=''

    def load_example(self,_=None):
        try:
            config=discover_example(self.resolve(self.folder.value));self.sources=[];self.rows.children=()
            self.aoi.value=config['aoi']
            for spec in config['sources']:self.add_source(**spec)
            self.show_aoi();self.message(f'Loaded {len(self.sources)} sources. Check role and elevation field; enter the vertical offsets before computing.')
        except Exception as exc:self.message(str(exc),True)

    def show_aoi(self,_=None):
        try:
            info=prepare_aoi(self.resolve(self.aoi.value),layer=self.aoi_layer.value or None,crs_if_missing=self.aoi_crs.value or None,work_crs=self.work_crs.value or None)
            self.aoi_info.value=html.escape(f"Original CRS: {info['source_crs']} · selected UTM: {info['crs']} ({info['utm_zone']}) · area {info['area_m2']/1e6:.3f} km²")
            if self.aoi_map is not None:self.map.remove(self.aoi_map)
            self.aoi_map=GeoJSON(data={'type':'Feature','properties':{},'geometry':mapping(info['wgs84'])},name='AOI',style={'color':'#17769a','weight':3,'fillOpacity':.1})
            self.map.add(self.aoi_map);left,bottom,right,top=info['wgs84'].bounds;self.map.fit_bounds(((bottom,left),(top,right)))
        except Exception as exc:self.message(str(exc),True)

    def load_uploads(self,_=None):
        try:
            paths=save_uploads(self.upload.value,self.base/'uploads')
            for path in paths:
                if 'aoi' in path.stem.lower() and path.suffix.lower() in VECTORS:self.aoi.value=str(path)
                else:self.add_source(path,guess_role(path))
            self.message(f'Saved and imported {len(paths)} files. Choose AOI, roles and elevations in the source rows.')
            self.upload.value=()
        except Exception as exc:self.message(f'Upload failed: {exc}',True)
        self.upload_status.value=self.status.value

    def set_zero_offsets(self,_=None):
        for source in self.sources:source.offset.value='0'
        self.message('Offsets explicitly set to 0 m. Original elevations receive no vertical-datum correction.')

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
            q=self.result['quality'];self.message(f"Surface built: {q['valid_cells']:,}/{q['aoi_cells']:,} cells. Unsupported: {q['missing_cells']}. Linearly extended offshore: {q['offshore_linear_cells']:,}.",bool(q['missing_cells']))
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
            self.message(f'Exported: {self.last_export}'+(' · incomplete surface: the grid step requires the NoData to be resolved.' if not self.result['quality']['ready_for_grid'] else ''))
        except Exception as exc:self.message(str(exc),True)


def launch(base_dir=None):
    try:
        from google.colab import output
        output.enable_custom_widget_manager()
    except ImportError:pass
    from ..grid.ui import default_workspace
    app=TopobathyApp(base_dir or default_workspace());display(app.widget);return app
