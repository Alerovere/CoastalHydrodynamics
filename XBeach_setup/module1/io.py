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
    path=Path(path).expanduser().resolve();require(path.is_file(),f'File non trovato: {path}')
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
    require(path.suffix.lower() in TABLES,'Formato non supportato: usa raster GDAL, GeoJSON/GPKG/SHP/KML, CSV o XYZ.')
    frame=table_frame(path,header=(path.suffix.lower()!='.xyz') if table_header is None else table_header)
    return dict(path=str(path),kind='table',crs=None,layers=[],fields=[str(c) for c in frame.columns],features=len(frame))


def read_vector(path,layer=None,crs_if_missing=None):
    g=gpd.read_file(path,layer=layer)
    if g.crs is None:
        require(bool(crs_if_missing),f'{Path(path).name}: CRS assente, specifica il CRS originale.')
        g=g.set_crs(crs_if_missing)
    require(len(g)>0 and g.geometry.notna().all() and not g.is_empty.any() and g.is_valid.all(),
            f'{Path(path).name}: geometrie vuote o non valide.')
    return g


def prepare_aoi(path,*,layer=None,crs_if_missing=None,work_crs=None):
    g=read_vector(path,layer,crs_if_missing)
    require(g.geom_type.isin(['Polygon','MultiPolygon']).all(),'La AOI deve contenere poligoni.')
    geographic=g.to_crs(4326);bounds=geographic.total_bounds
    require(-80<=bounds[1]<=bounds[3]<=84,'La selezione automatica UTM richiede latitudini tra 80°S e 84°N.')
    require(bounds[2]-bounds[0]<6,'AOI troppo estesa per questo preprocessore costiero UTM (ampiezza ≥6°).')
    target=CRS.from_user_input(work_crs or geographic.estimate_utm_crs())
    require(target.is_projected and all(abs(a.unit_conversion_factor-1)<1e-10 for a in target.axis_info[:2]),'Il CRS di lavoro deve essere proiettato e metrico.')
    projected=g.to_crs(target);geometry=shapely.union_all(projected.geometry.to_numpy())
    return dict(path=str(Path(path).resolve()),source_crs=str(g.crs),crs=target.to_string(),
                geometry=geometry,wgs84=shapely.union_all(geographic.geometry.to_numpy()),
                utm_zone=target.utm_zone,area_m2=float(geometry.area),bounds=list(geometry.bounds))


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
        role='coastline' if any(k in name for k in ['linea_costa','coast','shoreline']) else 'bathymetry' if any(k in name for k in ['isobat','batim','bathy']) else 'topography' if p.suffix.lower() in RASTERS else 'mixed'
        sources.append(dict(path=str(p),role=role))
    return dict(aoi=str(aoi) if aoi else '',sources=sources)


def transformed_samples(spec,aoi,context,grid_x,grid_y,transform):
    """All XY transforms are horizontal; Z uses the explicitly selected sign/scale/offset."""
    path=Path(spec['path']).expanduser().resolve()
    require(path.is_file(),f'File non trovato: {path}')
    require(spec.get('offset_m') is not None,f'{path.name}: indica l’offset verticale, anche 0 m.')
    sign=spec.get('z_sign','positive_up');require(sign in ['positive_up','positive_down'],'Segno delle quote non riconosciuto.')
    unit=spec.get('z_units','m');require(unit in ['m','cm','mm'],'Unità delle quote: m, cm oppure mm.')
    scale={'m':1.,'cm':.01,'mm':.001}[unit]*(1 if sign=='positive_up' else -1)
    offset=float(spec['offset_m']);require(np.isfinite(offset),'Offset verticale non finito.')
    role=spec.get('role','mixed');require(role in ['topography','bathymetry','mixed','coastline'],'Ruolo sorgente non riconosciuto.')
    meta=dict(path=str(path),role=role,z_sign=sign,z_units=unit,offset_m=offset,
              priority=int(spec.get('priority',10)),target_crs=aoi['crs'])
    if path.suffix.lower() in RASTERS:
        require(role!='coastline','La linea di costa deve essere un vettore lineare.')
        with rasterio.open(path) as src:
            source_crs=src.crs or spec.get('crs_if_missing')
            require(source_crs is not None,f'{path.name}: specifica il CRS originale mancante.')
            band=int(spec.get('band',1));require(1<=band<=src.count,'Banda raster inesistente.')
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
        require(role!='coastline','Per la linea di costa usa geometrie lineari.')
        source_crs=spec.get('crs_if_missing');require(bool(source_crs),f'{path.name}: specifica il CRS delle coordinate della tabella.')
        frame=table_frame(path,header=spec.get('header',path.suffix.lower()!='.xyz'))
        def column(name,default):
            key=spec.get(name,default)
            if isinstance(key,int):return pd.to_numeric(frame.iloc[:,key],errors='coerce').to_numpy(float)
            require(key in frame.columns,f'Colonna {key!r} assente in {path.name}.')
            return pd.to_numeric(frame[key].astype(str).str.replace(',','.',regex=False),errors='coerce').to_numpy(float)
        x,y,z=column('x_field',0),column('y_field',1),column('z_field',2)
        x,y=Transformer.from_crs(source_crs,aoi['crs'],always_xy=True).transform(x,y)
        meta.update(source_crs=str(source_crs),columns={k:spec.get(k,i) for i,k in enumerate(['x_field','y_field','z_field'])})
    else:
        g=read_vector(path,spec.get('layer'),spec.get('crs_if_missing'))
        meta.update(source_crs=str(g.crs),layer=spec.get('layer'))
        g=g.to_crs(aoi['crs']);g=g[g.intersects(context)].copy()
        field=spec.get('z_field') or None
        require(role=='coastline' or field is None or field in g.columns,f'Campo quota {field!r} assente in {path.name}.')
        mode=spec.get('z_mode','constant' if role=='coastline' else 'field' if field else 'geometry')
        require(mode in ['constant','field','geometry'],'Modalità quota non riconosciuta.')
        require(mode!='field' or field in g.columns,f'{path.name}: scegli un campo quota valido.')
        step=float(spec.get('line_step_m',abs(transform.a)/2));require(step>0,'Passo di campionamento delle linee non valido.')
        samples=[];coast_lines=[];missing_features=0
        for _,feature in g.iterrows():
            geom=feature.geometry.intersection(context)
            if geom.is_empty:continue
            def parts(geometry):
                if hasattr(geometry,'geoms'):
                    for part in geometry.geoms:yield from parts(part)
                else:yield geometry
            if mode=='field':
                require(field is not None,f'{path.name}: scegli il campo quota.')
                base=float(feature[field])
            elif mode=='constant':base=float(spec.get('constant_z',spec.get('coast_level_m',0)))
            else:base=None
            if base is not None and not np.isfinite(base):missing_features+=1;continue
            for part in parts(geom):
                if role=='coastline':require(part.geom_type in ['LineString','LinearRing'],'La costa deve contenere linee.')
                if part.geom_type in ['LineString','LinearRing']:
                    coords=np.asarray(part.coords)
                    require(base is not None or coords.shape[1]>=3,f'{path.name}: scegli il campo quota o una geometria con Z.')
                    dist=np.r_[0,np.cumsum(np.linalg.norm(np.diff(coords[:,:2],axis=0),axis=1))]
                    if dist[-1]<=0:continue
                    at=np.linspace(0,dist[-1],max(1,int(np.ceil(dist[-1]/step)))+1)
                    xx,yy=[np.interp(at,dist,coords[:,k]) for k in [0,1]]
                    zz=np.full_like(at,base) if base is not None else np.interp(at,dist,coords[:,2])
                    samples.append(np.c_[xx,yy,zz])
                    if role=='coastline':coast_lines.append(part)
                elif part.geom_type=='Point':
                    coords=np.asarray(part.coords)[0]
                    require(base is not None or len(coords)>=3,f'{path.name}: scegli un campo quota.')
                    samples.append(np.array([[coords[0],coords[1],base if base is not None else coords[2]]]))
                elif part.geom_type=='Polygon':
                    require(base is not None,'Per poligoni a quota uniforme scegli il campo quota.')
                    inside=shapely.intersects(part,shapely.points(grid_x,grid_y))
                    samples.append(np.c_[grid_x[inside],grid_y[inside],np.full(inside.sum(),base)])
                else:raise ValueError(f'Geometria quota non supportata: {part.geom_type}.')
        require(missing_features==0,f'{path.name}: {missing_features} elementi senza quota; correggi il campo scelto.')
        a=np.concatenate(samples) if samples else np.empty((0,3));x,y,z=a.T
        meta.update(z_field=field,z_mode=mode,constant_z=spec.get('constant_z',spec.get('coast_level_m',0)) if mode=='constant' else None,
                    line_step_m=step,features_in_context=len(g))
        if role=='coastline':meta['coast_geometry']=shapely.union_all(coast_lines)
    x,y,z=map(np.asarray,[x,y,z]);valid=np.isfinite(x)&np.isfinite(y)&np.isfinite(z)
    meta['discarded_invalid_samples']=int((~valid).sum())
    points=shapely.points(x[valid],y[valid]);inside=shapely.intersects(context,points)
    a=np.c_[x[valid][inside],y[valid][inside],z[valid][inside]*scale+offset]
    meta['sample_count']=len(a)
    require(len(a)>0,f'{path.name}: nessuna quota valida nella AOI e nel buffer di contesto.')
    meta['z_range_m']=[float(a[:,2].min()),float(a[:,2].max())]
    return a,meta
