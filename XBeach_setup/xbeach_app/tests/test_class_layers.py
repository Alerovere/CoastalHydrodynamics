"""Class assignments must remain explicit, physically valid and reproducible."""
from pathlib import Path
import json,sys,tempfile,unittest
from unittest.mock import patch
import numpy as np
import geopandas as gpd
import shapely
from shapely.geometry import box

BASE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(BASE))
from xbsetup.grid.geometry import inspect_topobathy
from xbsetup.grid.grid import generate_grid
from xbsetup.grid.vector_classes import read_polygons,polygon_classes,mapped_classes,class_key
from xbsetup.grid.layers import interpolate_layers
from xbsetup.grid.export import export_bundle
from xbsetup.grid.ui import GridApp


class ClassLayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.folder=Path(cls.temp.name)
        info=inspect_topobathy(BASE/'examples/grid_demo/topobathy_demo.tif')
        cls.grid=generate_grid(info,info['suggested_side'],grid_kind='curvilinear',
                               nodata_policy='nearest',max_fill_distance_m=5)

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def geojson(self,name,values,field='class_name',geometries=None):
        p=self.folder/name
        x,y=self.grid['x'],self.grid['y'];mid=float(np.median(x))
        if geometries is None:
            geometries=[box(x.min()-20,y.min()-20,mid-10,y.max()+20),
                        box(mid+10,y.min()-20,x.max()+20,y.max()+20)][:len(values)]
        data={field:values} if field else {}
        gpd.GeoDataFrame(data,geometry=geometries,crs=32633).to_file(p,driver='GeoJSON')
        return p

    def test_text_classes_sample_true_curved_nodes_and_export_mapping(self):
        p=self.geojson('text.geojson',['sand','dune'])
        records=[{'class':'sand','value':.025},{'class':'dune','value':.05}]
        spec=dict(role='manning',path=p,name='roughness',class_field='class_name',class_values=records,default_value=.03)
        layer=interpolate_layers(self.grid,[spec])[0]
        gdf=read_polygons(p);points=shapely.points(self.grid['x'],self.grid['y'])
        expected=np.full(self.grid['z'].shape,.03)
        for geom,value in zip(gdf.geometry,[.025,.05]):expected[shapely.intersects(geom,points)]=value
        np.testing.assert_array_equal(layer['values'],expected)
        out=export_bundle(self.grid,[layer],self.folder,'classes')
        manifest=json.loads((out/'manifest.json').read_text())
        table=json.loads((out/'layers/roughness_classes.json').read_text())
        self.assertEqual(table['class_field'],'class_name');self.assertEqual(table['mapping'][0]['class'],'sand')
        self.assertEqual(table['mapping'][1]['value_output_units'],.05)
        self.assertEqual(manifest['layers'][0]['metadata']['class_mapping'],table['mapping'])
        np.testing.assert_allclose(np.loadtxt(out/'layers/roughness.grd'),expected)

    def test_numeric_classes_json_roundtrip_and_mm_conversion(self):
        p=self.geojson('numbers.geojson',[1,2])
        records=json.loads(json.dumps([{'class':1.,'value':0},{'class':2,'value':2000}]))
        layer=interpolate_layers(self.grid,[dict(role='non_erodible',path=p,class_field='class_name',
                                    class_values=records,input_units='mm',default_value=3000)])[0]
        self.assertEqual(set(np.unique(layer['values'])),{0,2,3})
        self.assertEqual(layer['params'],{'struct':1,'ne_layer':'layers/non_erodible.grd'})
        self.assertEqual(layer['metadata']['class_mapping'][1]['value_output_units'],2)

    def test_missing_extra_duplicate_and_invalid_values_block(self):
        p=self.geojson('validation.geojson',['A','B'])
        base=dict(role='manning',path=p,class_field='class_name',default_value=.03)
        cases=[([{'class':'A','value':.02}],'Missing values'),
               ([{'class':'A','value':.02},{'class':'B','value':.04},{'class':'C','value':.05}],'classes have changed'),
               ([{'class':'A','value':.02},{'class':'A','value':.04}],'Duplicate class'),
               ([{'class':'A','value':None},{'class':'B','value':.04}],'Missing or non-numeric'),
               ([{'class':'A','value':float('nan')},{'class':'B','value':.04}],'Non-finite'),
               ([{'class':'A','value':0},{'class':'B','value':.04}],'strictly positive')]
        for records,error in cases:
            with self.subTest(error=error),self.assertRaisesRegex(ValueError,error):
                interpolate_layers(self.grid,[dict(base,class_values=records)])
        with self.assertRaisesRegex(ValueError,'cannot be negative'):
            interpolate_layers(self.grid,[dict(base,role='non_erodible',class_values=[{'class':'A','value':-1},{'class':'B','value':0}])])

    def test_null_class_is_explicit_and_class_identities_do_not_collide(self):
        p=self.geojson('null.geojson',['A',None]);gdf=read_polygons(p)
        classes=polygon_classes(gdf,'class_name');self.assertIsNone(classes[1]['class'])
        with self.assertRaisesRegex(ValueError,'Missing values'):mapped_classes(gdf,'class_name',[{'class':'A','value':1}])
        lookup,_=mapped_classes(gdf,'class_name',[{'class':'A','value':1},{'class':None,'value':0}])
        self.assertEqual(lookup[class_key(None)],0)
        self.assertNotEqual(class_key('1'),class_key(1));self.assertNotEqual(class_key(True),class_key(1))
        self.assertEqual(class_key(1.),class_key(1))

    def test_uncovered_polygons_and_overlap_still_need_explicit_choices(self):
        p=self.geojson('uncovered.geojson',['A','B'])
        records=[{'class':'A','value':.02},{'class':'B','value':.04}]
        spec=dict(role='manning',path=p,class_field='class_name',class_values=records)
        with self.assertRaisesRegex(ValueError,'do not cover'):interpolate_layers(self.grid,[spec])
        poly=box(self.grid['x'].min()-20,self.grid['y'].min()-20,self.grid['x'].max()+20,self.grid['y'].max()+20)
        p=self.geojson('overlap.geojson',['A','B'],geometries=[poly,poly])
        with self.assertRaisesRegex(ValueError,'Overlapping polygons'):interpolate_layers(self.grid,[dict(spec,path=p)])
        layer=interpolate_layers(self.grid,[dict(spec,path=p,overlap_policy='last_wins')])[0]
        np.testing.assert_array_equal(layer['values'],np.full(self.grid['z'].shape,.04))

    def test_editor_requires_every_value_and_detects_stale_file(self):
        p=self.geojson('editor.geojson',['A','B'])
        app=GridApp(BASE);app._add_layer();row=app._rows[0];row['path'].value=str(p)
        editor=row['class_editor'];editor.load();editor.field.value='class_name'
        self.assertEqual(len(editor.entries),2)
        self.assertTrue(all(entry['input'].value=='' for entry in editor.entries))
        with self.assertRaisesRegex(ValueError,'Assign'):app._layer_specs()
        editor.entries[0]['input'].value='0,025';editor.entries[1]['input'].value='0.04'
        spec=app._layer_specs()[0];self.assertEqual(spec['class_values'][0]['value'],.025)
        app.grid=self.grid;row['fallback'].value=True;row['default'].value=.03
        with patch.object(app,'_preview'):
            app._interpolate();self.assertEqual(len(app.layers),1);self.assertFalse(app.export.disabled)
        editor.entries[1]['input'].value='.06';self.assertTrue(app.export.disabled);self.assertEqual(app.layers,[])
        p.write_text(p.read_text()+'\n')
        with self.assertRaisesRegex(ValueError,'changed on disk'):app._layer_specs()
        with self.assertRaisesRegex(ValueError,'changed on disk'):interpolate_layers(self.grid,[spec])
        editor.load();editor.field.value='class_name';self.assertEqual(len(editor.entries),2)
        row['role'].value='non_erodible';self.assertTrue(all(e['input'].value is None for e in editor.entries))
        row['path'].value=str(self.folder/'different.geojson');self.assertIsNone(editor.gdf)

    def test_no_attributes_uses_explicit_uniform_mode(self):
        p=self.geojson('no_attrs.geojson',[None],field=None)
        app=GridApp(BASE);app._add_layer();row=app._rows[0];row['path'].value=str(p)
        row['class_editor'].load();self.assertTrue(row['class_editor'].field.disabled)
        self.assertIn('Uniform value',row['class_editor'].note.value)
        with self.assertRaisesRegex(ValueError,'class attribute'):app._layer_specs()
        row['role'].value='non_erodible';row['polygon_mode'].value='constant';row['inside_state'].value=0
        row['fallback'].value=True;row['outside_state'].value=200
        layer=interpolate_layers(self.grid,app._layer_specs())[0]
        self.assertEqual(layer['values'].min(),0)
        self.assertEqual(layer['values'].max(),200)
        row['polygon_mode'].value='field'
        with self.assertRaisesRegex(ValueError,'numeric attribute'):app._layer_specs()

    def test_two_independent_layer_tables_are_exported(self):
        p=self.geojson('shared.geojson',['A','B'])
        app=GridApp(BASE);app.grid=self.grid
        for role,values in [('manning',[.025,.04]),('non_erodible',[0,200])]:
            app._add_layer();row=app._rows[-1];row['role'].value=role;row['path'].value=str(p)
            editor=row['class_editor'];editor.load();editor.field.value='class_name'
            for entry,value in zip(editor.entries,values):entry['input'].value=value if role=='non_erodible' else str(value)
            row['fallback'].value=True
            if role=='manning':row['default'].value=.03
            else:row['outside_state'].value=200
        with patch.object(app,'_preview'):
            app._interpolate();self.assertEqual(len(app.layers),2)
        app.destination.value=str(self.folder);app.name.value='independent_tables';app._export()
        self.assertIsNotNone(app.last_export)
        first=json.loads((app.last_export/'layers/layer_1_classes.json').read_text())
        second=json.loads((app.last_export/'layers/layer_2_classes.json').read_text())
        self.assertEqual(first['mapping'][0]['value_output_units'],.025)
        self.assertEqual(second['mapping'][0]['value_output_units'],0)
        self.assertEqual(second['mapping'][1]['value_output_units'],200)
        self.assertEqual(set(np.unique(app.layers[1]['values'])),{0,200})
        params=json.loads((app.last_export/'spatial_params.json').read_text())
        self.assertEqual(params['bedfriction'],'manning');self.assertEqual(params['struct'],1)

    def test_file_dependent_labels_and_binary_thickness_choices(self):
        from traitlets import TraitError
        p=self.geojson('custom_names.geojson',['urban_type_7','Cover XYZ'])
        app=GridApp(BASE);app._add_layer();row=app._rows[0];row['path'].value=str(p)
        editor=row['class_editor'];editor.load();editor.field.value='class_name'
        self.assertEqual([e['class'] for e in editor.entries],['urban_type_7','Cover XYZ'])
        row['role'].value='non_erodible'
        self.assertTrue(row['units'].disabled);self.assertEqual(row['units'].value,'m')
        with self.assertRaisesRegex(ValueError,'state'):app._layer_specs()
        for entry in editor.entries:
            self.assertEqual(set(v for _,v in entry['input'].options),{None,0.,200.})
            with self.assertRaises(TraitError):entry['input'].value=3
        editor.entries[0]['input'].value=0.;editor.entries[1]['input'].value=200.
        row['fallback'].value=True
        spec=app._layer_specs()[0]
        self.assertEqual(spec['default_value'],200.)
        self.assertEqual(spec['class_values'],[{'class':'urban_type_7','value':0.},{'class':'Cover XYZ','value':200.}])

    def grain_form(self,name='grain_classes.geojson'):
        p=self.geojson(name,['sediment A','sediment B'])
        app=GridApp(BASE);app.grid=self.grid;app._add_layer();row=app._rows[0]
        row['role'].value='granulometry';row['name'].value='sedimenti';row['path'].value=str(p)
        editor=row['class_editor'];editor.load();editor.field.value='class_name'
        return app,row,editor

    def test_paired_granulometry_converts_mm_and_exports_both_maps(self):
        app,row,editor=self.grain_form()
        self.assertEqual(row['units'].value,'mm');self.assertTrue(row['polygon_mode'].disabled)
        for entry,d50,d90 in zip(editor.entries,['0,2','0.5'],['0.4','0.8']):
            entry['input'].value=d50;entry['d90_input'].value=d90
        row['fallback'].value=True;row['outside_d50'].value='.3';row['outside_d90'].value='.6'
        specs=app._layer_specs();layers=interpolate_layers(self.grid,specs)
        self.assertEqual([l['role'] for l in layers],['D50','D90'])
        self.assertEqual(set(np.round(np.unique(layers[0]['values']),8)),{.0002,.0005,.0003})
        self.assertTrue((layers[1]['values']>=layers[0]['values']).all())
        out=export_bundle(self.grid,layers,self.folder,'paired_grains')
        for name in ['sedimenti_D50','sedimenti_D90']:
            self.assertTrue((out/f'layers/{name}.grd').is_file())
            table=json.loads((out/f'layers/{name}_classes.json').read_text())
            self.assertEqual(table['input_units'],'mm');self.assertEqual(table['output_units'],'m')
        params=json.loads((out/'spatial_params.json').read_text())
        self.assertNotIn('D50file',params);self.assertNotIn('D90file',params)

    def test_paired_granulometry_requires_complete_valid_pairs_and_outside(self):
        app,row,editor=self.grain_form('incomplete_grains.geojson')
        editor.entries[0]['input'].value='.3'
        with self.assertRaisesRegex(ValueError,'D90'):app._layer_specs()
        for entry in editor.entries:entry['input'].value='.3';entry['d90_input'].value='.2'
        with self.assertRaisesRegex(ValueError,'D90 ≥ D50'):app._layer_specs()
        for entry in editor.entries:entry['d90_input'].value='.6'
        row['fallback'].value=True
        with self.assertRaisesRegex(ValueError,'(?i)outside the polygons'):app._layer_specs()
        row['outside_d50'].value='.4';row['outside_d90'].value='.2'
        with self.assertRaisesRegex(ValueError,'D90 ≥ D50'):app._layer_specs()
        row['outside_d90'].value='.8'
        app.export.disabled=False;editor.entries[1]['d90_input'].value='.9'
        self.assertTrue(app.export.disabled)
        row['units'].value='m'
        self.assertTrue(all(e['input'].value==e['d90_input'].value=='' for e in editor.entries))

    def test_granulometry_requires_polygon_file_and_excludes_duplicate_D50(self):
        app,row,editor=self.grain_form('duplicate_grains.geojson')
        for entry in editor.entries:entry['input'].value='.2';entry['d90_input'].value='.5'
        row['fallback'].value=True;row['outside_d50'].value='.2';row['outside_d90'].value='.5'
        specs=app._layer_specs()
        with self.assertRaisesRegex(ValueError,'one D50 layer'):
            interpolate_layers(self.grid,specs+[dict(specs[0],name='another_D50')])
        row['path'].value=str(BASE/'examples/grid_demo/manning_demo.tif')
        with self.assertRaisesRegex(ValueError,'polygon GeoJSON'):app._layer_specs()


if __name__=='__main__':unittest.main()
