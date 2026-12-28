"""Source summaries shown in the topobathymetry panel must be readable, not raw JSON."""
from pathlib import Path
import sys, unittest

BASE = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(BASE))
from xbsetup.topobathy.describe import source_summary

RASTER = {"path": "/workspace/Example/Topography/a7ea_dtm_1x1_0/liguria_140_C44100824_0101_DTM.tiff",
          "kind": "raster", "crs": "EPSG:4326", "fields": [], "layers": [], "shape": [1000, 1000],
          "resolution": [1e-05, 1e-05], "bounds": [8.24, 44.1, 8.25, 44.11], "bands": 1,
          "z_range": [-0.16599999368190765, 5.8480000495910645]}


class SourceSummaryTests(unittest.TestCase):
    def test_geographic_raster(self):
        text = source_summary(RASTER)
        self.assertIn("<b>liguria_140_C44100824_0101_DTM.tiff</b>", text)
        self.assertIn("1 band · 1,000 × 1,000 pixels", text)
        self.assertIn("EPSG:4326", text); self.assertIn("geographic, degrees", text)
        self.assertIn("≈ 0.8 × 1.1 m", text)
        self.assertIn("8.2400–8.2500° E, 44.1000–44.1100° N", text)
        self.assertIn("-0.17 to 5.85", text)
        self.assertNotIn('"kind"', text)

    def test_vector_and_missing_crs(self):
        meta = {"path": "/x/isobaths.gpkg", "kind": "vector", "crs": None, "fields": ["VALUE", "ID"],
                "layers": ["isobaths", "other"], "layer": "isobaths", "features": 245,
                "bounds": [440000.0, 4884000.0, 441000.0, 4885000.0], "geometry_types": ["MultiLineString"]}
        text = source_summary(meta)
        self.assertIn("Vector · 245 features (multilines)", text)
        self.assertIn("CRS missing", text)
        self.assertIn("layer <b>isobaths</b> of 2", text)
        self.assertIn("Attribute fields: VALUE, ID", text)

    def test_projected_raster_and_table(self):
        projected = dict(RASTER, crs="EPSG:32632", resolution=[2.0, 2.0], bounds=[440000, 4884000, 442000, 4886000])
        self.assertIn("projected, metres", source_summary(projected))
        self.assertIn("pixel 2 m", source_summary(projected))
        table = {"path": "/x/points.xyz", "kind": "table", "crs": None, "layers": [], "fields": ["0", "1", "2"], "features": 3}
        text = source_summary(table)
        self.assertIn("Table · 3 rows", text); self.assertIn("Columns: 0, 1, 2", text)


if __name__ == "__main__":
    unittest.main()
