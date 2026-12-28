"""Meaningful spatial checks for mixed CRS, preservation, overlap and the 01→02 contract."""
from pathlib import Path
import io,json,sys,tempfile,unittest,zipfile
from unittest.mock import patch
import numpy as np
import geopandas as gpd
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box,LineString,Point
import shapely
import xarray as xr

BASE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(BASE))
from xbsetup.topobathy.io import prepare_aoi,transformed_samples,inspect_source
from xbsetup.topobathy.surface import build_surface,offshore_linear_extension,OverlapChoiceRequired,coastal_regions
from xbsetup.topobathy.export import export_surface
from xbsetup.topobathy.plotting import make_profiles
from xbsetup.topobathy.uploads import save_uploads
from xbsetup.topobathy.ui import TopobathyApp
from xbsetup.grid.project import read_topobathy_project
from xbsetup.grid.geometry import inspect_topobathy,domain_from_side


class Module1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name)
        cls.x0=440000.;cls.y0=4884000.;cls.crs='EPSG:32632'
        region=gpd.GeoDataFrame(geometry=[box(cls.x0,cls.y0,cls.x0+100,cls.y0+100)],crs=cls.crs)
        cls.aoi=cls.root/'AOI.geojson';region.to_crs(4326).to_file(cls.aoi,driver='GeoJSON')
        cls.raster=cls.root/'topo.tif';rr,cc=np.mgrid[:140,:140]
        transform=from_origin(cls.x0-20,cls.y0+120,1,1)
        xx,yy=transform*(cc+.5,rr+.5);data=.1*(cls.x0+50-xx)
        # A real, narrow raised structure must survive the coast-adjacent merger.
        data[(xx>cls.x0+35)&(xx<cls.x0+45)&(yy>cls.y0+35)&(yy<cls.y0+65)]+=3
        with rasterio.open(cls.raster,'w',driver='GTiff',width=140,height=140,count=1,dtype='float32',crs=cls.crs,transform=transform,nodata=-9999) as dst:dst.write(data.astype('float32'),1)
        cls.bathy=cls.root/'bathy.gpkg'
        points=[];depth=[]
        for x in [20,40,60,80,100,120]:
            for y in [-20,0,20,40,60,80,100,120]:
                points.append(Point(cls.x0+x,cls.y0+y));depth.append(.1*(x-50))
        gpd.GeoDataFrame({'depth':depth},geometry=points,crs=cls.crs).to_crs(4326).to_file(cls.bathy,driver='GPKG',layer='survey')
        cls.coast=cls.root/'coastline.geojson'
        gpd.GeoDataFrame(geometry=[LineString([(cls.x0+50,cls.y0-30),(cls.x0+50,cls.y0+130)])],crs=cls.crs).to_file(cls.coast,driver='GeoJSON')
        cls.sources=[dict(path=str(cls.raster),role='topography',offset_m=0),
                     dict(path=str(cls.bathy),layer='survey',role='bathymetry',z_field='depth',z_sign='positive_down',offset_m=0),
                     dict(path=str(cls.coast),role='coastline',offset_m=0)]

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def build(self,**kwargs):
        return build_surface(self.aoi,self.sources,resolution_m=5,context_buffer_m=20,coastal_band_m=10,
                             max_edge_m=200,max_distance_m=100,constrain_coast=False,**kwargs)

    def test_automatic_utm_and_missing_crs(self):
        a=prepare_aoi(self.aoi);self.assertEqual(a['crs'],'EPSG:32632');self.assertEqual(a['utm_zone'],'32N')
        south=self.root/'south.geojson'
        gpd.GeoDataFrame(geometry=[box(18,-34,18.01,-33.99)],crs=4326).to_file(south,driver='GeoJSON')
        self.assertEqual(prepare_aoi(south)['crs'],'EPSG:32734')
        with self.assertRaises(ValueError):prepare_aoi(self.aoi,work_crs=4326)

    def test_overlap_requires_explicit_choice_and_preserves_structures(self):
        with self.assertRaises(OverlapChoiceRequired) as raised:self.build()
        self.assertGreater(raised.exception.count,0)
        r=self.build(overlap_policy='topography')
        mask=r['aoi_mask']&np.isfinite(r['topography'])
        np.testing.assert_array_equal(r['z'][mask],r['topography'][mask])
        structure=(r['x']>self.x0+35)&(r['x']<self.x0+45)&(r['y']>self.y0+35)&(r['y']<self.y0+65)
        self.assertGreater(r['z'][structure].max(),3)
        self.assertEqual(r['quality']['onland_max_change_from_separate_surface_m'],0)

    def test_bathymetry_preference_and_blend_are_distinct(self):
        top=self.build(overlap_policy='topography');bath=self.build(overlap_policy='bathymetry');blend=self.build(overlap_policy='interpolate')
        mask=top['overlap'];self.assertGreater(mask.sum(),0)
        np.testing.assert_array_equal(bath['z'][mask],bath['bathymetry'][mask])
        low=np.minimum(top['topography'],top['bathymetry']);high=np.maximum(top['topography'],top['bathymetry'])
        self.assertTrue((blend['z'][mask]>=low[mask]-1e-10).all());self.assertTrue((blend['z'][mask]<=high[mask]+1e-10).all())
        self.assertGreater(np.max(np.abs(top['z'][mask]-bath['z'][mask])),1)

    def test_raster_bathymetry_and_explicit_offset(self):
        sources=[dict(self.sources[0],role='bathymetry',offset_m=-2)]
        r=build_surface(self.aoi,sources,resolution_m=5,context_buffer_m=20,separate_land_sea=False,offshore_linear=False)
        mask=r['aoi_mask'];self.assertTrue(np.isfinite(r['z'][mask]).all())
        expected=.1*(self.x0+50-r['x'])-2
        unraised=mask&((r['x']<self.x0+30)|(r['x']>self.x0+50))
        np.testing.assert_allclose(r['z'][unraised],expected[unraised],atol=1e-6)
        with self.assertRaisesRegex(ValueError,'offset'):build_surface(self.aoi,[dict(sources[0],offset_m=None)])

    def test_linear_offshore_extension_reproduces_a_plane(self):
        xy=np.array([[0,0],[0,20],[10,0],[10,20],[5,10]],float)
        z=-2-.1*xy[:,0]+.02*xy[:,1];p=np.c_[xy,z]
        q=np.array([[20,5],[30,15],[2,4]],float)
        predicted=offshore_linear_extension(p,p,q)
        np.testing.assert_allclose(predicted,-2-.1*q[:,0]+.02*q[:,1],atol=1e-8)

    def test_cross_shore_profiles_are_normal_to_local_coast(self):
        r=self.build(overlap_policy='topography');profiles=make_profiles(r,length_m=40)
        self.assertEqual(len(profiles),3)
        for p in profiles:
            self.assertLess(p['orthogonality_error'],1e-12)
            self.assertLess(abs(p['cross_shore_normal'][1]),1e-8)
            self.assertGreater(p['cross_shore_normal'][0],0)

    def test_export_matches_raster_netcdf_and_module2_aoi(self):
        r=self.build(overlap_policy='topography');out=export_surface(r,self.root,'handoff')
        p=read_topobathy_project(out);self.assertTrue(Path(p['aoi']).is_file())
        with rasterio.open(p['topobathy']) as src:
            np.testing.assert_allclose(src.read(1,masked=True).filled(np.nan),r['z'],equal_nan=True,atol=1e-6)
            self.assertEqual(src.crs.to_epsg(),32632)
        with xr.open_dataset(out/'topobathy.nc') as ds:
            np.testing.assert_array_equal(ds.bed_elevation,r['z']);np.testing.assert_array_equal(ds.overlap,r['overlap'])
        info=inspect_topobathy(p['topobathy'],aoi_path=p['aoi']);d=domain_from_side(info,info['suggested_side'])
        self.assertEqual(info['footprint_method'],'AOI convex envelope')
        from shapely.geometry import Polygon
        self.assertTrue(Polygon(d['boundary']).buffer(.001).covers(r['aoi']['geometry']))
        project=json.loads((out/'grid_input.json').read_text());project['ready_for_grid']=False
        (out/'grid_input.json').write_text(json.dumps(project))
        with self.assertRaisesRegex(ValueError,'without data'):read_topobathy_project(out)

    def test_uploaded_zip_does_not_escape_and_never_overwrites(self):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as archive:archive.writestr('../evil.geojson','{}')
        with self.assertRaisesRegex(ValueError,'Unsafe path'):save_uploads([dict(name='evil.zip',content=stream.getvalue())],self.root)
        a=save_uploads([dict(name='points.xyz',content=b'0 0 1\n1 0 2\n')],self.root)
        b=save_uploads([dict(name='points.xyz',content=b'0 0 3\n')],self.root)
        self.assertNotEqual(a,b);self.assertIn('0 0 1',a[0].read_text())

    def test_ui_requires_offsets_and_selects_actual_columns(self):
        app=TopobathyApp(self.root);app.aoi.value=str(self.aoi)
        source=app.add_source(str(self.bathy),'bathymetry')
        self.assertIn('depth',[v for _,v in source.zfield.options])
        source.zfield.value='depth';source.sign.value='positive_down'
        with self.assertRaisesRegex(ValueError,'offset'):source.specification()
        app.set_zero_offsets();spec=source.specification();self.assertEqual(spec['offset_m'],0)
        self.assertEqual(spec['z_field'],'depth')
        table=self.root/'points.csv';table.write_text('east,north,height\n440000,4884000,1\n440010,4884000,2\n440000,4884010,3\n')
        s=app.add_source(str(table));s.offset.value='0';s.crs.value=self.crs
        s.xfield.value='east';s.yfield.value='north';s.zfield.value='height'
        self.assertEqual(s.specification()['z_field'],'height')
        self.assertEqual(inspect_source(table)['kind'],'table')
        app.add_source(str(self.coast),'coastline')
        self.assertTrue(app.coast_constraint.value);self.assertTrue(app.overlap.disabled)
        app.coast_constraint.value=False;self.assertFalse(app.overlap.disabled)

    def test_ui_overlap_choice_keeps_export_disabled_in_live_kernel(self):
        # ipywidgets.Output suppresses exceptions in IPython; emulate that behavior.
        class KernelOutput:
            def __enter__(self):return self
            def __exit__(self,*args):return True
            def append_stdout(self,text):pass
        import matplotlib.pyplot as plt
        app=TopobathyApp(self.root);app.aoi.value=str(self.aoi);app.output=KernelOutput()
        with patch('xbsetup.topobathy.ui.build_surface',side_effect=OverlapChoiceRequired(12,{})), \
             patch('xbsetup.topobathy.ui.overlap_figure',return_value=plt.figure()), \
             patch('xbsetup.topobathy.ui.clear_output'),patch('xbsetup.topobathy.ui.display'):
            app.compute()
        self.assertIsNone(app.result);self.assertTrue(app.export.disabled)
        self.assertIn('12 cells',app.status.value);self.assertIn('Choose',app.status.value)

    def test_coastline_crosses_the_context_boundary(self):
        # Regression: a coastline clipped exactly at the context ends on its boundary only up to
        # rounding error and then failed to split land from sea (GEOS 3.13, real Liguria data).
        aoi=prepare_aoi(self.aoi);context=aoi['geometry'].buffer(100)
        transform=from_origin(self.x0,self.y0+100,5,5)
        xx,yy=np.meshgrid(self.x0+(np.arange(20)+.5)*5,self.y0+100-(np.arange(20)+.5)*5)
        long_coast=self.root/'long_coast.geojson'
        gpd.GeoDataFrame(geometry=[LineString([(self.x0+50,self.y0-400),(self.x0+50,self.y0+500)])],crs=self.crs).to_crs(4326).to_file(long_coast,driver='GeoJSON')
        values,meta=transformed_samples(dict(path=str(long_coast),role='coastline',z_mode='constant',constant_z=0,offset_m=0),
                                        aoi,context,xx,yy,transform)
        coast=meta['coast_geometry']
        self.assertGreater(coast.difference(context).length,0)
        self.assertLessEqual(coast.difference(context.buffer(1.0+1e-6)).length,1e-6)
        self.assertTrue(shapely.contains_xy(context.buffer(1e-6),values[:,0],values[:,1]).all())
        land,sea,report=coastal_regions(context,coast,np.array([[self.x0+80,self.y0+50,-3.]]))
        self.assertEqual(report['regions'],2)

    def test_3d_vectors_constant_values_and_tables(self):
        aoi=prepare_aoi(self.aoi);transform=from_origin(self.x0,self.y0+100,5,5)
        xx,yy=np.meshgrid(self.x0+(np.arange(20)+.5)*5,self.y0+100-(np.arange(20)+.5)*5)
        p=self.root/'3d.geojson'
        gpd.GeoDataFrame(geometry=[LineString([(self.x0,self.y0,2),(self.x0+100,self.y0+100,4)])],crs=self.crs).to_file(p,driver='GeoJSON')
        values,_=transformed_samples(dict(path=str(p),role='mixed',z_mode='geometry',offset_m=1),aoi,aoi['geometry'],xx,yy,transform)
        np.testing.assert_allclose(values[:,2],3+.02*(values[:,0]-self.x0),atol=1e-8)
        values,_=transformed_samples(dict(path=str(p),role='mixed',z_mode='constant',constant_z=12,z_units='cm',offset_m=1),aoi,aoi['geometry'],xx,yy,transform)
        np.testing.assert_allclose(values[:,2],1.12)
        xyz=self.root/'survey.xyz';xyz.write_text(f'{self.x0+10} {self.y0+10} 2\n{self.x0+20} {self.y0+20} 3\n')
        values,_=transformed_samples(dict(path=str(xyz),role='mixed',crs_if_missing=self.crs,offset_m=0),aoi,aoi['geometry'],xx,yy,transform)
        self.assertEqual(len(values),2)

    def island_case(self,offset=0.):
        region=self.root/'island_AOI.geojson'
        gpd.GeoDataFrame(geometry=[box(self.x0,self.y0,self.x0+150,self.y0+100)],crs=self.crs).to_file(region,driver='GeoJSON')
        coast=self.root/'island_coast.geojson'
        line=LineString([(self.x0+50,self.y0-30),(self.x0+50,self.y0+80),
                         (self.x0+60,self.y0+80),(self.x0+60,self.y0+90),
                         (self.x0+50,self.y0+90),(self.x0+50,self.y0+130)])
        gpd.GeoDataFrame(geometry=[line],crs=self.crs).to_file(coast,driver='GeoJSON')
        transform=from_origin(self.x0,self.y0+100,5,5)
        x,y=np.meshgrid(self.x0+np.arange(30)*5+2.5,self.y0+100-np.arange(20)*5-2.5)
        data=np.full(x.shape,-9999.,dtype='float32')
        land=x<self.x0+50;data[land]=2+.02*(self.x0+50-x[land])
        pier=(x>self.x0+50)&(x<self.x0+60)&(y>self.y0+80)&(y<self.y0+90);data[pier]=7.5
        a=(x>self.x0+75)&(x<self.x0+90)&(y>self.y0+20)&(y<self.y0+40);data[a]=1.25
        b=(x>self.x0+110)&(x<self.x0+125)&(y>self.y0+60)&(y<self.y0+75);data[b]=.25
        raster=self.root/'island_DTM.tif'
        with rasterio.open(raster,'w',driver='GTiff',width=30,height=20,count=1,dtype='float32',crs=self.crs,transform=transform,nodata=-9999) as dst:dst.write(data,1)
        bath=self.root/'island_bathy.geojson';positions=[Point(self.x0+i,self.y0+j) for i in [20,40,65,95,130,160] for j in [-10,20,50,80,110]]
        gpd.GeoDataFrame({'z':[-.05*(p.x-self.x0-50) for p in positions]},geometry=positions,crs=self.crs).to_file(bath,driver='GeoJSON')
        sources=[dict(path=str(raster),role='topography',offset_m=offset),
                 dict(path=str(bath),role='bathymetry',z_field='z',offset_m=offset),
                 dict(path=str(coast),role='coastline',offset_m=offset)]
        result=build_surface(region,sources,resolution_m=5,context_buffer_m=20,max_edge_m=300,max_distance_m=300)
        return result,data,x,y

    def test_coast_constraint_preserves_two_islands_pier_and_open_channels(self):
        r,data,x,y=self.island_case()
        self.assertEqual(r['quality']['inferred_emergent_components'],2)
        self.assertEqual(r['quality']['open_water_positive_cells'],0)
        self.assertEqual(r['quality']['missing_cells'],0)
        water=r['aoi_mask']&shapely.intersects(r['sea'],shapely.points(r['x'],r['y']))
        self.assertTrue((r['z'][water]<0).all())
        self.assertLess(r['quality']['observed_topography_max_change_m'],1e-10)
        sample=__import__('scipy').interpolate.RegularGridInterpolator((r['y'][:,0][::-1],r['x'][0]),r['z'][::-1])
        observed=data!=-9999
        np.testing.assert_allclose(sample(np.c_[y[observed],x[observed]]),data[observed],atol=1e-10)
        self.assertAlmostEqual(float(sample([[self.y0+82.5,self.x0+57.5]])[0]),7.5)
        self.assertLess(float(sample([[self.y0+30,self.x0+65]])[0]),0)  # Water between beach and island.
        out=export_surface(r,self.root,'islands')
        self.assertTrue((out/'emergent_features_DTM.geojson').exists());self.assertTrue((out/'coastal_constraint.geojson').exists())
        with rasterio.open(out/'emergent_features_DTM.tif') as src:np.testing.assert_array_equal(src.read(1),r['inferred_emergent_mask'])
        with xr.open_dataset(out/'topobathy.nc') as ds:np.testing.assert_array_equal(ds.observed_emergent_mask,r['inferred_emergent_mask'])

    def test_uniform_coast_offset_translates_the_constrained_surface(self):
        a,*_=self.island_case();b,*_=self.island_case(offset=1.)
        np.testing.assert_allclose(b['z'],a['z']+1,atol=1e-7,equal_nan=True)
        self.assertEqual(b['quality']['coast_constraint_level_m'],1.)
        self.assertLess(b['quality']['raster_loaded_coast_to_zero_distance_p95_m'],5)


if __name__=='__main__':unittest.main()
