"""The tabbed shell wires the step panels together without modelling logic of its own."""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import sys, tempfile, unittest

import geopandas as gpd
from shapely.geometry import LineString

BASE = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(BASE))
from xbsetup.app import XBeachSetupApp
from xbsetup.topobathy.io import guess_role


class AppShellTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.workspace = Path(self.tmp.name) / "ws"

    def tearDown(self):
        self.tmp.cleanup()

    def test_tabs_and_workspace_defaults(self):
        app = XBeachSetupApp(self.workspace)
        self.assertTrue(self.workspace.is_dir())
        self.assertEqual(app.tabs.titles, ("1 · Topobathymetry", "2 · Grid", "3 · Bottom cover & layers", "4 · Forcing",
                                          "5 · Run package", "6 · Results"))
        self.assertEqual(Path(app.topobathy.destination.value), self.workspace.resolve() / "output_topobathy")
        self.assertEqual(Path(app.grid.destination.value), self.workspace.resolve() / "output_grid")

    def test_topobathy_export_is_handed_to_grid_step(self):
        app = XBeachSetupApp(self.workspace)
        app._handoff_to_grid()
        self.assertEqual(app.grid.project_path.value, "")
        exported = self.workspace / "output_topobathy" / "case_20261214_abc123"
        app.topobathy.last_export = exported
        app._handoff_to_grid()
        self.assertEqual(app.grid.project_path.value, str(exported))
        self.assertIn("Load project from Topobathymetry", app.handoff.value)

    def _upload(self, app, path):
        content = Path(path).read_bytes()
        app.topobathy.upload.value = ({"name": Path(path).name, "type": "", "size": len(content),
                                       "content": memoryview(content),
                                       "last_modified": datetime.now(timezone.utc)},)

    def test_uploaded_coastline_gets_coastline_role(self):
        coast = Path(self.tmp.name) / "Linea_Costa_2022.gpkg"
        gpd.GeoDataFrame(geometry=[LineString([(440000, 4884000), (441000, 4884500)])], crs=32632).to_file(coast, driver="GPKG")
        app = XBeachSetupApp(self.workspace)
        self._upload(app, coast)
        app.topobathy.load_uploads()
        self.assertEqual([s.role.value for s in app.topobathy.sources], ["coastline"])
        self.assertEqual(app.topobathy.sources[0].meta["kind"], "vector")
        self.assertTrue(Path(app.topobathy.sources[0].path.value).is_relative_to(self.workspace.resolve() / "uploads"))
        self.assertEqual(app.topobathy.upload.value, ())
        self.assertIn("Saved and imported 1 files", app.topobathy.upload_status.value)

    def test_upload_failure_is_shown_next_to_the_upload_buttons(self):
        coast = Path(self.tmp.name) / "coast.geojson"
        gpd.GeoDataFrame(geometry=[LineString([(0, 0), (1, 1)])], crs=32632).to_file(coast, driver="GeoJSON")
        app = XBeachSetupApp(self.workspace)
        self._upload(app, coast)
        with patch("xbsetup.topobathy.ui.save_uploads", side_effect=PermissionError("[Errno 13] Permission denied: '/workspace/uploads'")):
            app.topobathy.load_uploads()
        self.assertIn("Upload failed", app.topobathy.upload_status.value)
        self.assertIn("Permission denied", app.topobathy.upload_status.value)
        self.assertEqual(app.topobathy.sources, [])

    def test_overlap_menu_is_explained_when_the_constraint_disables_it(self):
        coast = Path(self.tmp.name) / "coastline.geojson"
        gpd.GeoDataFrame(geometry=[LineString([(440000, 4884000), (441000, 4884500)])], crs=32632).to_file(coast, driver="GeoJSON")
        panel = XBeachSetupApp(self.workspace).topobathy
        self.assertFalse(panel.overlap.disabled); self.assertEqual(panel.overlap_note.value, "")
        panel.add_source(str(coast), "coastline")
        self.assertTrue(panel.overlap.disabled); self.assertIn("Untick the constraint", panel.overlap_note.value)
        panel.coast_constraint.value = False
        self.assertFalse(panel.overlap.disabled); self.assertEqual(panel.overlap_note.value, "")

    def test_role_is_guessed_from_file_names(self):
        self.assertEqual(guess_role("x/Linea_Costa_2022.gpkg"), "coastline")
        self.assertEqual(guess_role("x/shoreline.shp"), "coastline")
        self.assertEqual(guess_role("x/Isobatimetriche_di_dettaglio.gpkg"), "bathymetry")
        self.assertEqual(guess_role("x/dtm.tif"), "topography")
        self.assertEqual(guess_role("x/points.csv"), "mixed")

    def test_site_id_names_both_steps(self):
        app = XBeachSetupApp(self.workspace)
        app.site_id.value = "G42"
        self.assertEqual((app.topobathy.name.value, app.grid.name.value, app.layers.name.value), ("G42", "G42", "G42"))
        app.site_id.value = "bad name!"
        self.assertEqual(app.grid.name.value, "G42")
        self.assertIn("Use only letters", app.site_note.value)

    def test_grid_panel_coast_spacing_end_to_end(self):
        app = XBeachSetupApp(self.workspace)
        app.site_id.value = "Demo_site"
        grid = app.grid
        grid._demo()
        self.assertEqual(grid.coast_box.layout.display, ""); self.assertEqual(grid.threshold_box.layout.display, "none")
        self.assertEqual(grid.spacing.value, "coast")                  # the default
        self.assertEqual((grid.band_low.value, grid.band_high.value), (-5, 5))
        self.assertTrue(grid.limit_aspect.value); self.assertTrue(grid.along.disabled)
        grid.coast_step.value, grid.ratio.value, grid.max_sea.value = 2, 1.06, 15
        grid.along.value, grid.policy.value, grid.distance.value = 10, "nearest", 5
        grid._generate()
        self.assertIsNotNone(grid.grid, grid.status.value)
        self.assertEqual(grid.grid["config"]["spacing_mode"], "coast")
        self.assertIn("fine_band_intervals_m", grid.grid["quality"])
        self.assertIn("Ready for layers/export", grid.status.value)   # preview drawn without errors
        self.assertIn("(automatic)", grid.status.value)
        self.assertLessEqual(grid.grid["quality"]["max_cell_aspect_ratio"], 3.05)
        self.assertAlmostEqual(grid.along.value, round(grid.grid["quality"]["aspect_limit"]["alongshore_step_m"], 2))
        grid.figure_format.value = "pdf"
        grid._export()
        self.assertTrue((grid.last_export / "figures" / "grid_overview.pdf").is_file(), grid.status.value)
        self.assertTrue(grid.last_export.name.startswith("Demo_site_"))

    def test_switching_tabs_resizes_maps(self):
        app = XBeachSetupApp(self.workspace)
        before = app.grid.map.layout.height
        app.tabs.selected_index = 1
        self.assertNotEqual(app.grid.map.layout.height, before)


if __name__ == "__main__":
    unittest.main()
