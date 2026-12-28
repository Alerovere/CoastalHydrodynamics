"""Behavioural checks for spatial correctness and the module 3/4 contract."""
from pathlib import Path
import json, tempfile, unittest, sys
from unittest.mock import patch
import numpy as np
import rasterio
from affine import Affine
from pyproj import Transformer
from shapely.geometry import Polygon, Point
import geopandas as gpd
import xarray as xr

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from xbsetup.grid.geometry import inspect_topobathy,domain_from_side
from xbsetup.grid.grid import generate_grid
from xbsetup.grid.sampling import sample_raster
from xbsetup.grid.layers import interpolate_layers
from xbsetup.grid.export import export_bundle
from xbsetup.grid.spacing import cross_axis


class SpatialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.folder=Path(cls.temp.name)
        cls.demo=BASE/'examples/grid_demo/topobathy_demo.tif'
        cls.info=inspect_topobathy(cls.demo)
        cls.grid=generate_grid(cls.info,cls.info['suggested_side'],grid_kind='curvilinear',
            fine_step_m=10,deep_step_m=30,along_step_m=20,nodata_policy='nearest',max_fill_distance_m=5)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def raster(self,name,data,transform=Affine(5,0,300000,0,-5,5032000)):
        p=self.folder/name
        with rasterio.open(p,'w',driver='GTiff',height=data.shape[0],width=data.shape[1],count=1,
                           dtype='float32',crs=32633,transform=transform,nodata=-9999) as dst:
            dst.write(np.asarray(data,dtype='float32'),1)
        return p

    def test_entire_rotated_footprint_and_opposite_edges(self):
        for side in self.info['sides']:
            d=domain_from_side(self.info,side['id'])
            self.assertTrue(Polygon(d['boundary']).buffer(1e-6).covers(self.info['hull']))
            self.assertGreater(np.dot(d['es'],side['inward']),.999999)
        d=domain_from_side(self.info,0,13)
        self.assertTrue(Polygon(d['boundary']).buffer(1e-6).covers(self.info['hull']))
        opposite=(self.info['sides'][0]['alfa_deg']-self.info['sides'][2]['alfa_deg'])%360
        self.assertAlmostEqual(opposite,180,places=5)

    def test_small_valid_lobe_is_not_discarded(self):
        a=np.full((50,80),-9999.);a[10:40,20:60]=0;a[3,4]=2
        info=inspect_topobathy(self.raster('lobe.tif',a))
        self.assertTrue(info['hull'].buffer(1e-6).covers(Point(300020,5031985)))
        self.assertEqual(info['valid_pixels'],1201)

    def test_bilinear_plane_and_crs(self):
        r,c=np.mgrid[:20,:30];p=self.raster('plane.tif',2*c+3*r)
        cc=np.array([[3.2,6.8],[9.1,13.4]]);rr=np.array([[4.3,5.1],[12.2,14.4]])
        x=300000+5*(cc+.5);y=5032000-5*(rr+.5)
        lon,lat=Transformer.from_crs(32633,4326,always_xy=True).transform(x,y)
        values,_=sample_raster(p,lon,lat,4326)
        np.testing.assert_allclose(values,2*cc+3*rr,atol=1e-7)

    def test_nodata_requires_explicit_bounded_fill(self):
        strict=generate_grid(self.info,self.info['suggested_side'])
        self.assertGreater(strict['quality']['remaining_missing_nodes'],0)
        with self.assertRaisesRegex(ValueError,'NoData'):
            export_bundle(strict,[],self.folder,'blocked')
        self.assertFalse(any(self.folder.glob('blocked_*')))

    def test_fill_distance_is_a_hard_limit(self):
        p=self.raster('gap.tif',np.ones((10,10)))
        x=np.array([300025,300000]);y=np.array([5031975,5032000])
        v,m=sample_raster(p,x,y,32633,nodata_policy='nearest',max_fill_distance_m=2,allow_nodata=True)
        self.assertTrue(np.isfinite(v[0]));self.assertTrue(np.isnan(v[1]))
        v,m=sample_raster(p,x,y,32633,nodata_policy='nearest',max_fill_distance_m=4)
        self.assertEqual(m['filled_nodes'],1);self.assertLessEqual(m['max_fill_distance_m'],4)

    def test_spacing_short_and_variable_domains(self):
        for length,start in [(1000,325),(100,0),(20,2),(100,80),(1000,999)]:
            s=cross_axis(length,2,10,start)
            d=np.diff(s);ratio=np.maximum(d[1:]/d[:-1],d[:-1]/d[1:])
            self.assertGreater(d.min(),0);self.assertLessEqual(d.max(),10.00001)
            self.assertLessEqual(ratio.max(initial=1),1.10)
        with self.assertRaises(ValueError):cross_axis(1000000,.1,1,100000,max_nodes=100)

    def test_curvilinear_geometry_and_fine_zone(self):
        g=self.grid;q=g['quality']
        self.assertLess(q['max_angle_deviation_deg'],3)
        self.assertLess(q['max_adjacent_spacing_ratio'],1.16)
        self.assertGreater(abs(q['curvature_amplitude_m']),1)
        self.assertEqual(q['remaining_missing_nodes'],0)
        dx=np.hypot(np.diff(g['x'],axis=1),np.diff(g['y'],axis=1))
        shallow=(g['z'][:,:-1]>=-5)|(g['z'][:,1:]>=-5)
        self.assertLessEqual(dx[shallow].max(),10.1)

    def polygon(self,name,records,geometry):
        p=self.folder/name
        gpd.GeoDataFrame(records,geometry=geometry,crs=32633).to_file(p,driver='GeoJSON')
        return p

    def test_polygon_on_true_curved_nodes_and_units(self):
        g=self.grid;x,y=g['x'],g['y']
        poly=Polygon([(x[8,30],y[8,30]),(x[8,60],y[8,60]),(x[22,60],y[22,60]),(x[22,30],y[22,30])])
        p=self.polygon('grains.geojson',{'size':[.3]},[poly])
        l=interpolate_layers(g,[dict(role='D50',name='sand',path=p,field='size',input_units='mm',default_value=.5)])[0]
        from shapely import intersects,points
        expected=np.where(intersects(poly,points(x,y)),.0003,.0005)
        np.testing.assert_allclose(l['values'],expected)
        self.assertEqual(l['params'],{})

    def test_vector_overlap_and_layer_contracts(self):
        poly=Polygon(self.grid['domain']['boundary'])
        p=self.polygon('overlap.geojson',{'n':[.025,.04]},[poly,poly])
        spec=dict(role='manning',path=p,field='n',default_value=.02)
        with self.assertRaisesRegex(ValueError,'Overlapping polygons'):interpolate_layers(self.grid,[spec])
        l=interpolate_layers(self.grid,[dict(spec,overlap_policy='last_wins')])[0]
        self.assertAlmostEqual(l['values'][10,10],.04)
        with self.assertRaisesRegex(ValueError,'units'):interpolate_layers(self.grid,[dict(spec,input_units='mm')])
        with self.assertRaisesRegex(ValueError,'one friction type'):interpolate_layers(self.grid,[dict(spec,overlap_policy='last_wins'),dict(spec,name='second',overlap_policy='last_wins')])
        with self.assertRaisesRegex(ValueError,'Classes'):interpolate_layers(self.grid,[dict(spec,role='categorical',method='bilinear')])

    def test_export_arrays_and_spatial_contract(self):
        layer=interpolate_layers(self.grid,[dict(role='non_erodible',path=BASE/'examples/grid_demo/non_erodible_demo.geojson',field='erodible_m',default_value=3)])[0]
        self.assertEqual(layer['values'].min(),0)
        a=export_bundle(self.grid,[layer],self.folder,'test_run');b=export_bundle(self.grid,[],self.folder,'test_run')
        self.assertNotEqual(a,b)
        m=json.loads((a/'manifest.json').read_text());p=json.loads((a/'spatial_params.json').read_text())
        self.assertIsNone(m['simulation_start']);self.assertIsNone(m['simulation_end'])
        self.assertEqual((p['xori'],p['yori'],p['alfa']),(0,0,0));self.assertEqual(p['struct'],1)
        self.assertEqual(p['ne_layer'],'layers/non_erodible.grd')
        self.assertFalse((a/'params.txt').exists())
        with xr.open_dataset(a/'grid_and_layers.nc') as ds:
            np.testing.assert_allclose(ds.globalx,np.loadtxt(a/'x.grd'),atol=1e-4)
            np.testing.assert_allclose(ds.bed_elevation,np.loadtxt(a/'bed.dep'),atol=1e-5)
            np.testing.assert_allclose(ds.non_erodible,np.loadtxt(a/'layers/non_erodible.grd'))

    def test_ui_state_and_map_edge_selection(self):
        from xbsetup.grid.ui import GridApp
        app=GridApp(BASE);app._demo()
        self.assertIsNotNone(app.info);self.assertFalse(app.generate.disabled)
        first=app.side.value;other=(first+1)%4
        app.grid=self.grid;app.export.disabled=False
        app._edge_clicked(feature={'properties':{'side_id':other}})
        self.assertEqual(app.side.value,other);self.assertIsNone(app.grid);self.assertTrue(app.export.disabled)
        app.side.value=first;app.policy.value='nearest';app.distance.value=5
        with patch.object(app,'_preview'):
            app._generate();self.assertIsNotNone(app.grid);self.assertFalse(app.export.disabled)
            app._add_layer();row=app._rows[0];row['path'].value=str(BASE/'examples/grid_demo/manning_demo.tif')
            row['fallback'].value=True;row['default'].value=.025
            app._interpolate();self.assertEqual(len(app.layers),1);self.assertFalse(app.export.disabled)
            row['default'].value=.03;self.assertTrue(app.export.disabled)
            app.destination.value=str(self.folder);app.name.value='ui_test';app._export()
            self.assertTrue(app.last_export.is_dir())
        app.fine.value=20;self.assertIsNone(app.grid);self.assertTrue(app.export.disabled)
        app.path.value='missing.tif';self.assertIsNone(app.info);self.assertTrue(app.generate.disabled)


if __name__=='__main__':unittest.main()
