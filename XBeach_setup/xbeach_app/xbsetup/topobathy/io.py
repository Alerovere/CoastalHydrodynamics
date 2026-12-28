"""CRS-aware AOI, raster, survey-point and contour readers."""
from pathlib import Path
import numpy as np
import pandas as pd
import geopandas as gpd
import pyogrio
import rasterio
from rasterio.warp import reproject,Resampling
from pyproj import CRS,Transformer
import shapely

RASTERS={'.tif','.tiff','.asc','.vrt','.img'}
VECTORS={'.geojson','.json','.gpkg','.shp','.kml'}
TABLES={'.csv','.xyz','.txt'}


def require(condition,message):
    if not condition:raise ValueError(message)


def table_frame(path,header=True):
    with Path(path).open(encoding='utf-8-sig',errors='replace') as stream:
        first=next((line for line in stream if line.strip() and not line.startswith('#')),'')
    if Path(path).suffix.lower()=='.xyz' or not any(c in first for c in [',',';','\t']):
        return pd.read_csv(path,sep=r'\s+',comment='#',header=0 if header else None)
    return pd.read_csv(path,sep=None,engine='python',comment='#',header=0 if header else None)


def inspect_source(path,layer=None,table_header=None):
    path=Path(path).expanduser().resolve();require(path.is_file(),f'File not found: {path}')
    if path.suffix.lower() in RASTERS:
        with rasterio.open(path) as src:
            a=src.read(1,out_shape=(min(200,src.height),min(200,src.width)),masked=True)
            finite=a.compressed();finite=finite[np.isfinite(finite)]
            return dict(path=str(path),kind='raster',crs=str(src.crs) if src.crs else None,
                        fields=[],layers=[],shape=list(src.shape),resolution=list(src.res),
                        bounds=list(src.bounds),bands=src.count,
                        z_range=[float(finite.min()),float(finite.max())] if len(finite) else None)
    if path.suffix.lower() in VECTORS:
        available=pyogrio.list_layers(path)[:,0].tolist()
        selected=layer or available[0]
        g=gpd.read_file(path,layer=selected)
        fields=[str(c) for c in g.columns if c!=g.geometry.name]
        return dict(path=str(path),kind='vector',crs=str(g.crs) if g.crs else None,
                    fields=fields,layers=available,layer=selected,features=len(g),
                    bounds=g.total_bounds.tolist(),
                    geometry_types=g.geom_type.drop_duplicates().tolist())
    require(path.suffix.lower() in TABLES,'Unsupported format: use a GDAL raster, GeoJSON/GPKG/SHP/KML, CSV or XYZ.')
    frame=table_frame(path,header=(path.suffix.lower()!='.xyz') if table_header is None else table_header)
    return dict(path=str(path),kind='table',crs=None,layers=[],fields=[str(c) for c in frame.columns],features=len(frame))


def read_vector(path,layer=None,crs_if_missing=None):
    g=gpd.read_file(path,layer=layer)
    if g.crs is None:
        require(bool(crs_if_missing),f'{Path(path).name}: CRS missing, specify the original CRS.')
        g=g.set_crs(crs_if_missing)
    require(len(g)>0 and g.geometry.notna().all() and not g.is_empty.any() and g.is_valid.all(),
            f'{Path(path).name}: empty or invalid geometries.')
    return g


def prepare_aoi(path,*,layer=None,crs_if_missing=None,work_crs=None):
    g=read_vector(path,layer,crs_if_missing)
    require(g.geom_type.isin(['Polygon','MultiPolygon']).all(),'The AOI must contain polygons.')
    geographic=g.to_crs(4326);bounds=geographic.total_bounds
    require(-80<=bounds[1]<=bounds[3]<=84,'Automatic UTM selection requires latitudes between 80°S and 84°N.')
    require(bounds[2]-bounds[0]<6,'AOI too large for this UTM coastal preprocessor (width ≥6°).')
    target=CRS.from_user_input(work_crs or geographic.estimate_utm_crs())
    require(target.is_projected and all(abs(a.unit_conversion_factor-1)<1e-10 for a in target.axis_info[:2]),'The working CRS must be projected and metric.')
    projected=g.to_crs(target);geometry=shapely.union_all(projected.geometry.to_numpy())
    return dict(path=str(Path(path).resolve()),source_crs=str(g.crs),crs=target.to_string(),
                geometry=geometry,wgs84=shapely.union_all(geographic.geometry.to_numpy()),
                utm_zone=target.utm_zone,area_m2=float(geometry.area),bounds=list(geometry.bounds))


def guess_role(path):
    """Suggest a source role from the file name; the user can always change it."""
    p=Path(path);name=p.stem.lower()
    if any(k in name for k in ['linea_costa','costa','coast','shoreline']):return 'coastline'
    if any(k in name for k in ['isobat','batim','bathy']):return 'bathymetry'
    return 'topography' if p.suffix.lower() in RASTERS else 'mixed'


def discover_example(folder):
    root=Path(folder).expanduser().resolve()
    aoi=next(iter(sorted(root.glob('*AOI*.geojson'))),None)
    top=root/'Topography' if (root/'Topography').is_dir() else root
    sources=[]
    for p in sorted(top.rglob('*')):
        if not p.is_file() or p.suffix.lower() not in RASTERS|VECTORS:continue
        if any(s.lower() in ['quadro_unione','area_selezionata'] for s in p.parts):continue
        name=p.stem.lower()
        if 'aoi' in name:continue
        sources.append(dict(path=str(p),role=guess_role(p)))
    return dict(aoi=str(aoi) if aoi else '',sources=sources)


def transformed_samples(spec,aoi,context,grid_x,grid_y,transform):
    """All XY transforms are horizontal; Z uses the explicitly selected sign/scale/offset."""
    path=Path(spec['path']).expanduser().resolve()
    require(path.is_file(),f'File not found: {path}')
    require(spec.get('offset_m') is not None,f'{path.name}: enter the vertical offset, even 0 m.')
    sign=spec.get('z_sign','positive_up');require(sign in ['positive_up','positive_down'],'Unrecognised elevation sign.')
    unit=spec.get('z_units','m');require(unit in ['m','cm','mm'],'Elevation units: m, cm or mm.')
    scale={'m':1.,'cm':.01,'mm':.001}[unit]*(1 if sign=='positive_up' else -1)
    offset=float(spec['offset_m']);require(np.isfinite(offset),'Vertical offset is not finite.')
    role=spec.get('role','mixed');require(role in ['topography','bathymetry','mixed','coastline'],'Unrecognised source role.')
    meta=dict(path=str(path),role=role,z_sign=sign,z_units=unit,offset_m=offset,
              priority=int(spec.get('priority',10)),target_crs=aoi['crs'])
    if path.suffix.lower() in RASTERS:
        require(role!='coastline','The coastline must be a line vector.')
        with rasterio.open(path) as src:
            source_crs=src.crs or spec.get('crs_if_missing')
            require(source_crs is not None,f'{path.name}: specify the missing original CRS.')
            band=int(spec.get('band',1));require(1<=band<=src.count,'Raster band does not exist.')
            data=np.full(grid_x.shape,np.nan,dtype='float32')
            reproject(rasterio.band(src,band),data,src_crs=source_crs,src_transform=src.transform,
                      src_nodata=src.nodata,dst_crs=aoi['crs'],dst_transform=transform,dst_nodata=np.nan,
                      resampling=Resampling.bilinear)
            data=data*src.scales[band-1]+src.offsets[band-1]
            mask=np.isfinite(data)
            x,y,z=grid_x[mask],grid_y[mask],data[mask]
            meta.update(source_crs=str(source_crs),source_resolution=list(src.res),band=band,
                        band_scale=float(src.scales[band-1]),band_offset=float(src.offsets[band-1]),
                        raster_resampling='bilinear to metric sampling grid')
    elif path.suffix.lower() in TABLES:
        require(role!='coastline','Use line geometries for the coastline.')
        source_crs=spec.get('crs_if_missing');require(bool(source_crs),f'{path.name}: specify the CRS of the table coordinates.')
        frame=table_frame(path,header=spec.get('header',path.suffix.lower()!='.xyz'))
        def column(name,default):
            key=spec.get(name,default)
            if isinstance(key,int):return pd.to_numeric(frame.iloc[:,key],errors='coerce').to_numpy(float)
            require(key in frame.columns,f'Column {key!r} missing in {path.name}.')
            return pd.to_numeric(frame[key].astype(str).str.replace(',','.',regex=False),errors='coerce').to_numpy(float)
        x,y,z=column('x_field',0),column('y_field',1),column('z_field',2)
        x,y=Transformer.from_crs(source_crs,aoi['crs'],always_xy=True).transform(x,y)
        meta.update(source_crs=str(source_crs),columns={k:spec.get(k,i) for i,k in enumerate(['x_field','y_field','z_field'])})
    else:
        g=read_vector(path,spec.get('layer'),spec.get('crs_if_missing'))
        meta.update(source_crs=str(g.crs),layer=spec.get('layer'))
        g=g.to_crs(aoi['crs']);g=g[g.intersects(context)].copy()
        field=spec.get('z_field') or None
        require(role=='coastline' or field is None or field in g.columns,f'Elevation field {field!r} missing in {path.name}.')
        mode=spec.get('z_mode','constant' if role=='coastline' else 'field' if field else 'geometry')
        require(mode in ['constant','field','geometry'],'Unrecognised elevation mode.')
        require(mode!='field' or field in g.columns,f'{path.name}: choose a valid elevation field.')
        step=float(spec.get('line_step_m',abs(transform.a)/2));require(step>0,'Invalid line sampling step.')
        samples=[];coast_lines=[];missing_features=0
        # Coastlines are clipped 1 m beyond the context so that they cross its boundary:
        # endpoints that only touch it up to rounding error do not split land from sea.
        # Samples outside the context are discarded below.
        clip=context.buffer(1.0) if role=='coastline' else context
        for _,feature in g.iterrows():
            geom=feature.geometry.intersection(clip)
            if geom.is_empty:continue
            def parts(geometry):
                if hasattr(geometry,'geoms'):
                    for part in geometry.geoms:yield from parts(part)
                else:yield geometry
            if mode=='field':
                require(field is not None,f'{path.name}: choose the elevation field.')
                base=float(feature[field])
            elif mode=='constant':base=float(spec.get('constant_z',spec.get('coast_level_m',0)))
            else:base=None
            if base is not None and not np.isfinite(base):missing_features+=1;continue
            for part in parts(geom):
                if role=='coastline':require(part.geom_type in ['LineString','LinearRing'],'The coastline must contain lines.')
                if part.geom_type in ['LineString','LinearRing']:
                    coords=np.asarray(part.coords)
                    require(base is not None or coords.shape[1]>=3,f'{path.name}: choose the elevation field or a geometry with Z.')
                    dist=np.r_[0,np.cumsum(np.linalg.norm(np.diff(coords[:,:2],axis=0),axis=1))]
                    if dist[-1]<=0:continue
                    at=np.linspace(0,dist[-1],max(1,int(np.ceil(dist[-1]/step)))+1)
                    xx,yy=[np.interp(at,dist,coords[:,k]) for k in [0,1]]
                    zz=np.full_like(at,base) if base is not None else np.interp(at,dist,coords[:,2])
                    samples.append(np.c_[xx,yy,zz])
                    if role=='coastline':coast_lines.append(part)
                elif part.geom_type=='Point':
                    coords=np.asarray(part.coords)[0]
                    require(base is not None or len(coords)>=3,f'{path.name}: choose an elevation field.')
                    samples.append(np.array([[coords[0],coords[1],base if base is not None else coords[2]]]))
                elif part.geom_type=='Polygon':
                    require(base is not None,'For uniform-elevation polygons choose the elevation field.')
                    inside=shapely.intersects(part,shapely.points(grid_x,grid_y))
                    samples.append(np.c_[grid_x[inside],grid_y[inside],np.full(inside.sum(),base)])
                else:raise ValueError(f'Unsupported elevation geometry: {part.geom_type}.')
        require(missing_features==0,f'{path.name}: {missing_features} features without elevation; fix the chosen field.')
        a=np.concatenate(samples) if samples else np.empty((0,3));x,y,z=a.T
        meta.update(z_field=field,z_mode=mode,constant_z=spec.get('constant_z',spec.get('coast_level_m',0)) if mode=='constant' else None,
                    line_step_m=step,features_in_context=len(g))
        if role=='coastline':meta['coast_geometry']=shapely.union_all(coast_lines)
    x,y,z=map(np.asarray,[x,y,z]);valid=np.isfinite(x)&np.isfinite(y)&np.isfinite(z)
    meta['discarded_invalid_samples']=int((~valid).sum())
    points=shapely.points(x[valid],y[valid]);inside=shapely.intersects(context,points)
    a=np.c_[x[valid][inside],y[valid][inside],z[valid][inside]*scale+offset]
    meta['sample_count']=len(a)
    require(len(a)>0,f'{path.name}: no valid elevation in the AOI and its context buffer.')
    meta['z_range_m']=[float(a[:,2].min()),float(a[:,2].max())]
    return a,meta
