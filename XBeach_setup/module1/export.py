"""AOI-clipped metric surface and a portable project contract for notebook 02."""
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
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*',name or '') is not None,'Nome progetto: lettere, numeri, trattini e underscore.')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    out=Path(output_root).expanduser()/f'{name}_{stamp}_{uuid.uuid4().hex[:6]}';out.mkdir(parents=True,exist_ok=False)
    def write_tif(filename,data,dtype='float32',nodata=-9999.):
        with rasterio.open(out/filename,'w',driver='GTiff',height=data.shape[0],width=data.shape[1],count=1,
                           dtype=dtype,crs=result['crs'],transform=result['transform'],nodata=nodata,compress='deflate') as dst:
            dst.write(np.where(np.isfinite(data),data,nodata).astype(dtype),1)
            dst.update_tags(AREA_OR_POINT='Area',module='1',vertical_convention='positive_up',units='m' if dtype=='float32' else 'class')
    write_tif('topobathy.tif',result['z'])
    write_tif('onland_interpolata.tif',result['topography']);write_tif('batimetria_interpolata.tif',result['bathymetry'])
    write_tif('sovrapposizioni.tif',result['overlap'].astype('uint8'),'uint8',0)
    write_tif('distanza_dai_dati.tif',result['distance']);write_tif('copertura.tif',result['flags'],'uint8',0)
    write_tif('nuclei_emersi_DTM.tif',result.get('inferred_emergent_mask',np.zeros(result['z'].shape,bool)).astype('uint8'),'uint8',0)
    aoi=result['aoi']
    gpd.GeoDataFrame({'name':[name]},geometry=[aoi['geometry']],crs=result['crs']).to_file(out/'AOI.geojson',driver='GeoJSON')
    gpd.GeoDataFrame({'name':[name]},geometry=[aoi['wgs84']],crs=4326).to_file(out/'AOI_WGS84.geojson',driver='GeoJSON')
    if result['coast'] is not None:
        gpd.GeoDataFrame({'quota_m':[result['quality']['coast_level_m']]},geometry=[result['coast'].intersection(aoi['geometry'])],crs=result['crs']).to_file(out/'costa.geojson',driver='GeoJSON')
    inferred=result.get('inferred_emergent_areas')
    if inferred is not None and not inferred.is_empty:
        gpd.GeoDataFrame({'origine':['campioni topografici positivi osservati'],'passo_m':[result['config']['resolution_m']]},
                         geometry=[inferred.intersection(aoi['geometry'])],crs=result['crs']).to_file(out/'nuclei_emersi_DTM.geojson',driver='GeoJSON')
    if result['config'].get('constrain_coast'):
        gpd.GeoDataFrame({'quota_m':[result['quality']['coast_level_m']]},geometry=[result['constraint_coast'].intersection(aoi['geometry'])],
                         crs=result['crs']).to_file(out/'vincolo_costiero.geojson',driver='GeoJSON')
    sources=[]
    for record in result['sources']:
        r=dict(record);r['sha256']=hashlib.sha256(Path(r['path']).read_bytes()).hexdigest();sources.append(r)
    manifest=dict(schema='xbeach_module1/v1',name=name,created_utc=stamp,
                  status='complete' if result['quality']['ready_for_module2'] else 'incomplete_surface',
                  crs=result['crs'],utm_zone=aoi['utm_zone'],aoi_source=aoi['path'],aoi_source_crs=aoi['source_crs'],
                  aoi_area_m2=aoi['area_m2'],configuration=result['config'],quality=result['quality'],sources=sources,
                  vertical_transform='Per-source units/sign/offset only. No automatic geoid or vertical-datum conversion.',
                  files=dict(topobathy='topobathy.tif',aoi='AOI.geojson',coast='costa.geojson' if result['coast'] is not None else None))
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding='utf-8')
    project=dict(schema='xbeach_module2/input/v1',name=name,topobathy='topobathy.tif',aoi='AOI.geojson',
                 crs=result['crs'],z_sign='positive_up',z_offset=0.,source_manifest='manifest.json',
                 ready_for_module2=result['quality']['ready_for_module2'])
    (out/'module2_input.json').write_text(json.dumps(project,indent=2),encoding='utf-8')
    ds=xr.Dataset({'bed_elevation':(('y','x'),result['z'],{'units':'m','positive':'up'}),
                   'onland_surface':(('y','x'),result['topography'],{'units':'m'}),
                   'bathymetric_surface':(('y','x'),result['bathymetry'],{'units':'m'}),
                   'overlap':(('y','x'),result['overlap'].astype('int8')),
                   'coverage':(('y','x'),result['flags'].astype('int8')),
                   'observed_emergent_mask':(('y','x'),result.get('inferred_emergent_mask',np.zeros(result['z'].shape,bool)).astype('int8')),
                   'nearest_sample_distance':(('y','x'),result['distance'],{'units':'m'})},
                  coords={'x':result['x'][0],'y':result['y'][:,0]},attrs={'crs':result['crs'],'module':'1'})
    ds.to_netcdf(out/'topobathy.nc',engine='scipy')
    fig=preview(result);fig.savefig(out/'topobathy_e_copertura.png',dpi=160);plt.close(fig)
    fig=coastal_focus(result);fig.savefig(out/'topobathy_fascia_5m.png',dpi=160);plt.close(fig)
    profiles=make_profiles(result);fig=profile_figure(result,profiles)
    (out/'transetti_cross_shore.json').write_text(json.dumps([{k:v for k,v in p.items() if k not in ['distance_m','x','y','z','transition']} for p in profiles],indent=2),encoding='utf-8')
    if fig is not None:fig.savefig(out/'profili_intertidali.png',dpi=160);plt.close(fig)
    if profiles:
        with (out/'profili_intertidali.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.writer(f);writer.writerow(['profile','distance_m','x','y','final_z_m'])
            for p in profiles:writer.writerows(zip([p['name']]*len(p['x']),p['distance_m'],p['x'],p['y'],p['z']))
    (out/'LEGGIMI.txt').write_text(
        'MODULO 1: superficie topobatimetrica e AOI georeferenziate.\n'
        'Nel notebook 02 carica questa cartella oppure module2_input.json.\n'
        'AOI.geojson delimita l’area richiesta; il notebook 02 ne ricava il perimetro strutturato della griglia.\n'
        'topobathy.tif: metri, quote positive verso l’alto. Nessuna conversione automatica del datum verticale.\n'
        'Le quote dipendono da campo/banda, segno, unità e offset scelti per ogni sorgente.\n'
        'Onland e batimetria sono interpolati separatamente; la sovrapposizione segue la scelta registrata nel manifest.\n'+
        ('Vincolo costiero attivo: quota assegnata sulla costa, topografia a terra e batimetria in mare.\n'
         'I nuclei emersi separati sono dedotti solo dai campioni topografici positivi; contorni alla risoluzione del raster.\n'
         'Le quote topografiche campionate sono preservate; nessun layer esterno definisce le isole.\n' if result['config'].get('constrain_coast') else
         'Il raccordo ricostruisce i vuoti e adatta la superficie secondaria lungo la giunzione alla prioritaria.\n')+
        'Non vengono eliminati automaticamente picchi o strutture onland; la scelta di sovrapposizione resta esplicita.\n'
        'I transetti sono cross-shore rispetto alla tendenza locale della costa su una finestra di 200 m.\n'
        'Copertura: 1 interpolata, 2 raccordo costa, 3 estensione lineare offshore, 4 senza supporto, 5 nearest esplicito.\n'
        'Eventuali celle senza dati dentro AOI sono dichiarate nel manifest e bloccano il caricamento per il run.\n',encoding='utf-8')
    return out
