"""AOI-clipped metric surface and a portable project contract for the grid step."""
from pathlib import Path
from datetime import datetime,timezone
import csv,hashlib,json,re,uuid
import numpy as np
import rasterio
import geopandas as gpd
import xarray as xr
import matplotlib.pyplot as plt
from .io import require
from .plotting import preview,profile_figure,make_profiles,coastal_focus


def export_surface(result,output_root,name):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*',name or '') is not None,'Project name: letters, digits, hyphens and underscores only.')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=Path(output_root).expanduser()/f'{name}_{stamp}_{uuid.uuid4().hex[:6]}';out.mkdir(parents=True,exist_ok=False)
    def write_tif(filename,data,dtype='float32',nodata=-9999.):
        with rasterio.open(out/filename,'w',driver='GTiff',height=data.shape[0],width=data.shape[1],count=1,
                           dtype=dtype,crs=result['crs'],transform=result['transform'],nodata=nodata,compress='deflate') as dst:
            dst.write(np.where(np.isfinite(data),data,nodata).astype(dtype),1)
            dst.update_tags(AREA_OR_POINT='Area',module='1',vertical_convention='positive_up',units='m' if dtype=='float32' else 'class')
    write_tif('topobathy.tif',result['z'])
    write_tif('onland_interpolated.tif',result['topography']);write_tif('bathymetry_interpolated.tif',result['bathymetry'])
    write_tif('overlaps.tif',result['overlap'].astype('uint8'),'uint8',0)
    write_tif('distance_to_data.tif',result['distance']);write_tif('coverage.tif',result['flags'],'uint8',0)
    write_tif('emergent_features_DTM.tif',result.get('inferred_emergent_mask',np.zeros(result['z'].shape,bool)).astype('uint8'),'uint8',0)
    aoi=result['aoi']
    gpd.GeoDataFrame({'name':[name]},geometry=[aoi['geometry']],crs=result['crs']).to_file(out/'AOI.geojson',driver='GeoJSON')
    gpd.GeoDataFrame({'name':[name]},geometry=[aoi['wgs84']],crs=4326).to_file(out/'AOI_WGS84.geojson',driver='GeoJSON')
    if result['coast'] is not None:
        gpd.GeoDataFrame({'elevation_m':[result['quality']['coast_level_m']]},geometry=[result['coast'].intersection(aoi['geometry'])],crs=result['crs']).to_file(out/'coastline.geojson',driver='GeoJSON')
    inferred=result.get('inferred_emergent_areas')
    if inferred is not None and not inferred.is_empty:
        gpd.GeoDataFrame({'origin':['observed positive topographic samples'],'step_m':[result['config']['resolution_m']]},
                         geometry=[inferred.intersection(aoi['geometry'])],crs=result['crs']).to_file(out/'emergent_features_DTM.geojson',driver='GeoJSON')
    if result['config'].get('constrain_coast'):
        gpd.GeoDataFrame({'elevation_m':[result['quality']['coast_level_m']]},geometry=[result['constraint_coast'].intersection(aoi['geometry'])],
                         crs=result['crs']).to_file(out/'coastal_constraint.geojson',driver='GeoJSON')
    sources=[]
    for record in result['sources']:
        r=dict(record);r['sha256']=hashlib.sha256(Path(r['path']).read_bytes()).hexdigest();sources.append(r)
    manifest=dict(schema='xbsetup_topobathy/v1',name=name,created_utc=stamp,
                  status='complete' if result['quality']['ready_for_grid'] else 'incomplete_surface',
                  crs=result['crs'],utm_zone=aoi['utm_zone'],aoi_source=aoi['path'],aoi_source_crs=aoi['source_crs'],
                  aoi_area_m2=aoi['area_m2'],configuration=result['config'],quality=result['quality'],sources=sources,
                  vertical_transform='Per-source units/sign/offset only. No automatic geoid or vertical-datum conversion.',
                  files=dict(topobathy='topobathy.tif',aoi='AOI.geojson',coast='coastline.geojson' if result['coast'] is not None else None))
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    project=dict(schema='xbsetup_grid_input/v1',name=name,topobathy='topobathy.tif',aoi='AOI.geojson',
                 crs=result['crs'],z_sign='positive_up',z_offset=0.,source_manifest='manifest.json',
                 ready_for_grid=result['quality']['ready_for_grid'])
    (out/'grid_input.json').write_text(json.dumps(project,indent=2),encoding='utf-8')
    ds=xr.Dataset({'bed_elevation':(('y','x'),result['z'],{'units':'m','positive':'up'}),
                   'onland_surface':(('y','x'),result['topography'],{'units':'m'}),
                   'bathymetric_surface':(('y','x'),result['bathymetry'],{'units':'m'}),
                   'overlap':(('y','x'),result['overlap'].astype('int8')),
                   'coverage':(('y','x'),result['flags'].astype('int8')),
                   'observed_emergent_mask':(('y','x'),result.get('inferred_emergent_mask',np.zeros(result['z'].shape,bool)).astype('int8')),
                   'nearest_sample_distance':(('y','x'),result['distance'],{'units':'m'})},
                  coords={'x':result['x'][0],'y':result['y'][:,0]},attrs={'crs':result['crs'],'module':'1'})
    ds.to_netcdf(out/'topobathy.nc',engine='scipy')
    fig=preview(result);fig.savefig(out/'topobathy_and_coverage.png',dpi=160);plt.close(fig)
    fig=coastal_focus(result);fig.savefig(out/'topobathy_band_5m.png',dpi=160);plt.close(fig)
    profiles=make_profiles(result);fig=profile_figure(result,profiles)
    (out/'cross_shore_transects.json').write_text(json.dumps([{k:v for k,v in p.items() if k not in ['distance_m','x','y','z','transition']} for p in profiles],indent=2),encoding='utf-8')
    if fig is not None:fig.savefig(out/'intertidal_profiles.png',dpi=160);plt.close(fig)
    if profiles:
        with (out/'intertidal_profiles.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.writer(f);writer.writerow(['profile','distance_m','x','y','final_z_m'])
            for p in profiles:writer.writerows(zip([p['name']]*len(p['x']),p['distance_m'],p['x'],p['y'],p['z']))
    (out/'README.txt').write_text(
        'STEP 1: georeferenced topobathymetric surface and AOI.\n'
        'In the Grid step, load this folder or grid_input.json.\n'
        'AOI.geojson bounds the requested area; the grid step derives the structured grid envelope from it.\n'
        'topobathy.tif: metres, elevations positive up. No automatic vertical-datum conversion.\n'
        'Elevations depend on the field/band, sign, units and offset chosen for each source.\n'
        'Onland and bathymetry are interpolated separately; overlaps follow the choice recorded in the manifest.\n'+
        ('Coastal constraint active: assigned elevation on the coastline, topography on land and bathymetry at sea.\n'
         'Separate emergent features are inferred only from positive topographic samples; outlines at raster resolution.\n'
         'Sampled topographic elevations are preserved; no external layer defines the islands.\n' if result['config'].get('constrain_coast') else
         'The blending rebuilds gaps and fits the secondary surface to the primary one along the junction.\n')+
        'Onland peaks or structures are never removed automatically; the overlap choice stays explicit.\n'
        'Transects are cross-shore with respect to the local coastline trend over a 200 m window.\n'
        'Coverage: 1 interpolated, 2 coastal blending, 3 linear offshore extension, 4 unsupported, 5 explicit nearest.\n'
        'Any cells without data inside the AOI are listed in the manifest and block loading for the run.\n',encoding='utf-8')
    return out
