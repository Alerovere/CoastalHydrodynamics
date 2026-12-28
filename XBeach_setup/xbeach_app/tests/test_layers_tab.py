"""Step 3 tab: polygon cover maps clipped to the area, one value per class and property."""
from pathlib import Path
import json, sys, tempfile, unittest
import numpy as np
import geopandas as gpd
from shapely.geometry import box, Polygon

BASE = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(BASE))
from xbsetup.grid.geometry import inspect_topobathy
from xbsetup.grid.grid import generate_grid
from xbsetup.grid.vector_classes import read_polygons, class_key
from xbsetup.grid.figures import layers_figure
from xbsetup.app import XBeachSetupApp


class LayersTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); cls.folder = Path(cls.temp.name)
        info = inspect_topobathy(BASE / "examples/grid_demo/topobathy_demo.tif")
        cls.grid = generate_grid(info, info["suggested_side"], grid_kind="rectilinear",
                                 nodata_policy="nearest", max_fill_distance_m=5)
        x, y = cls.grid["x"], cls.grid["y"]
        mid = float(np.median(x)); far = x.max() + 5000
        # two habitats over the grid, one far away (must not be listed) and a bow-tie polygon (invalid, repaired)
        x0, x1, y0, y1 = x.min() - 20, x.max() + 20, y.min() - 20, y.max() + 20
        bow = Polygon([(mid, y0), (x1, y1), (x1, y0), (mid, y1)])
        geometries = [box(x0, y0, mid, y1), bow, box(far, y0, far + 100, y0 + 100)]
        frame = gpd.GeoDataFrame({"CLASSE": ["pos", "s", "cyl"],
                                  "DESCRIZIONE": ["Posidonia oceanica meadow", "Sand", "Caulerpa cylindracea"]},
                                 geometry=geometries, crs=32633)
        frame["geometry"] = frame.geometry.apply(lambda g: Polygon([(*c, -3.0) for c in g.exterior.coords]))
        cls.gpkg = cls.folder / "Habitats.gpkg"
        frame.to_file(cls.gpkg, layer="habitats", driver="GPKG")

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def app(self):
        app = XBeachSetupApp(self.folder / "ws")
        app.grid.grid = self.grid
        return app

    def test_invalid_and_3d_polygons_are_repaired(self):
        gdf = read_polygons(self.gpkg)
        self.assertEqual(gdf.attrs["repaired"], 1)
        self.assertTrue(gdf.is_valid.all()); self.assertFalse(gdf.has_z.any())

    def test_tab_lists_only_classes_in_the_grid_and_defaults_to_friction(self):
        app = self.app(); layers = app.layers
        self.assertEqual(app.tabs.titles[2], "3 · Bottom cover & layers")
        source = layers.add_source(self.gpkg)
        self.assertEqual((source.class_field.value, source.label_field.value), ("CLASSE", "DESCRIZIONE"))
        self.assertEqual(sorted(c["class"] for c in source.classes), ["pos", "s"])
        self.assertIn("2 of 3 polygons inside the grid footprint", source.info.value)
        self.assertIn("1 invalid polygon repaired", source.info.value)
        self.assertEqual(source.properties(), ["manning"])

    def test_class_values_become_friction_layer_and_cover_map(self):
        app = self.app(); layers = app.layers; app.site_id.value = "Demo"
        source = layers.add_source(self.gpkg)
        values = {"pos": "0.06", "s": "0.02"}
        for c in source.classes:
            source.inputs[(class_key(c["class"]), "manning")].value = values[c["class"]]
        source.inputs[("base", "manning")].value = "0,025"
        layers.interpolate()
        self.assertEqual(len(layers.layers), 1, layers.status.value)
        manning = layers.layers[0]
        self.assertEqual(manning["metadata"]["polygons_in_file"], 3)
        self.assertEqual(manning["metadata"]["polygons_in_grid"], 2)
        self.assertTrue(set(np.unique(manning["values"]).round(3)) <= {0.06, 0.02, 0.025})
        cover = layers.covers[0]
        self.assertEqual(cover["labels"], [f"{c['class']} · {d}" for c, d in
                                           zip(source.classes, [source.labels[class_key(c["class"])] for c in source.classes])])
        self.assertTrue(((cover["codes"] > 0) == (manning["values"] != 0.025)).all())
        layers.destination.value = str(self.folder / "out"); layers.save()
        out = Path(layers.last_export)
        params = json.loads((out / "spatial_params.json").read_text())
        self.assertEqual(params["bedfriction"], "manning")
        self.assertTrue((out / "layers" / "Habitats_cover.grd").is_file())
        legend = json.loads((out / "layers" / "Habitats_cover.json").read_text())
        self.assertEqual([c["code"] for c in legend["codes"]], [1, 2])
        self.assertTrue((out / "figures" / "layers.png").is_file())

    def test_base_roughness_fills_empty_classes_and_uncovered_nodes(self):
        app = self.app(); layers = app.layers
        source = layers.add_source(self.gpkg)
        self.assertEqual(source.inputs[("base", "manning")].value, "0.02")
        source.friction_type.value = "chezy"
        self.assertEqual(source.inputs[("base", "chezy")].value, "55")
        source.friction_type.value = "manning"
        source.inputs[(class_key("pos"), "manning")].value = "0.06"          # "s" left empty
        layers.interpolate()
        values = layers.layers[0]["values"]
        self.assertEqual(set(np.unique(values).round(3)), {0.02, 0.06})
        self.assertIn("Base value used for the empty classes of Habitats.gpkg: s.", layers.status.value)
        mapping = {r["class"]: r["value_input_units"] for r in layers.layers[0]["metadata"]["class_mapping"]}
        self.assertEqual(mapping, {"pos": 0.06, "s": 0.02})
        source.inputs[("base", "manning")].value = ""
        layers.interpolate()
        self.assertIn("enter Manning n for class", layers.status.value)

    def test_erodibility_and_grain_size_per_class(self):
        app = self.app(); layers = app.layers
        source = layers.add_source(self.gpkg)
        source.friction.value = False; source.erodibility.value = True; source.grain.value = True
        for c in source.classes:
            key = class_key(c["class"])
            source.inputs[(key, "non_erodible")].value = 0. if c["class"] == "pos" else 200.
            source.inputs[(key, "D50")].value = "0.3"; source.inputs[(key, "D90")].value = "0.2"
        source.inputs[("base", "non_erodible")].value = 200.
        source.inputs[("base", "D50")].value = "0.25"; source.inputs[("base", "D90")].value = "0.5"
        layers.interpolate()
        self.assertIn("D90 ≥ D50", layers.status.value)
        for c in source.classes:
            source.inputs[(class_key(c["class"]), "D90")].value = "0.6"
        source.inputs[("base", "D50")].value = ""
        layers.interpolate()
        self.assertIn("enter a value outside the polygons", layers.status.value)
        source.inputs[("base", "D50")].value = "0.25"
        layers.interpolate()
        roles = [l["role"] for l in layers.layers]
        self.assertEqual(roles, ["non_erodible", "D50", "D90"], layers.status.value)
        self.assertAlmostEqual(float(layers.layers[1]["values"].max()), 0.0003)

    def test_figure_has_class_legend(self):
        app = self.app(); layers = app.layers
        source = layers.add_source(self.gpkg)
        for c in source.classes:
            source.inputs[(class_key(c["class"]), "manning")].value = "0.03"
        source.inputs[("base", "manning")].value = "0.025"
        layers.interpolate()
        fig = layers_figure(self.grid, layers.layers, classes=layers.covers)
        texts = [t.get_text() for ax in fig.axes for legend in [ax.get_legend()] if legend for t in legend.get_texts()]
        self.assertTrue(any("Posidonia" in t for t in texts))
        self.assertIn("Bed friction, Manning n", [ax.get_title(loc="left") for ax in fig.axes])


if __name__ == "__main__":
    unittest.main()
