"""Coast-anchored spacing: finest at the shore and around islands, growing away from them."""
from pathlib import Path
import sys, tempfile, unittest

import numpy as np
import rasterio
from affine import Affine

BASE = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(BASE))
from xbsetup.grid.geometry import inspect_topobathy
from xbsetup.grid.grid import generate_grid
from xbsetup.grid.export import export_bundle
from xbsetup.grid.spacing import band_intervals, coast_axis


def island_beach(folder):
    """Plane beach rising landward (x) with a small island offshore; 5 m pixels, EPSG:32633."""
    rows, cols = 160, 400
    x = (np.arange(cols) + .5) * 5.
    y = (np.arange(rows) + .5) * 5.
    X, Y = np.meshgrid(x, y)
    z = -12 + .01 * X                                           # 0 m at x = 1200 m, +8 m at the land edge
    z = z + 14 * np.exp(-(((X - 600) / 60) ** 2 + ((Y - 400) / 60) ** 2))   # island top ≈ +8 m at x = 600 m
    path = Path(folder) / "island_beach.tif"
    with rasterio.open(path, "w", driver="GTiff", height=rows, width=cols, count=1, dtype="float32",
                       crs=32633, transform=Affine(5, 0, 300000, 0, -5, 5032000 + rows * 5), nodata=-9999) as dst:
        dst.write(z[::-1].astype("float32"), 1)
    return path


class CoastSpacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.info = inspect_topobathy(island_beach(cls.tmp.name))
        cls.side = cls.info["suggested_side"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def grid(self, kind="rectilinear", **kw):
        options = dict(grid_kind=kind, spacing_mode="coast", coast_step_m=2, growth_ratio=1.06, max_sea_step_m=20,
                       max_land_step_m=12, along_step_m=10, band_low_m=-2, band_high_m=2,
                       nodata_policy="nearest", max_fill_distance_m=5)
        options.update(kw)
        return generate_grid(self.info, self.side, **options)

    def test_band_intervals_find_island_and_mainland(self):
        s = np.linspace(0, 2000, 401)
        profile = np.interp(s, [0, 500, 600, 700, 1150, 1250, 2000], [-12, -4, 3, -5, -1, 1, 8])
        intervals = band_intervals(s, profile[None], -2, 2)
        # The island top (+3 m) is above the band: its two flanks are two intervals, then the mainland shore.
        self.assertEqual(len(intervals), 3)
        self.assertTrue(intervals[0][1] < 600 < intervals[1][0] < 700 and intervals[2][0] < 1200 < intervals[2][1])
        thin = band_intervals(s, profile[None], 0, 0)
        self.assertEqual(len(thin), 3)   # two island shores and the mainland shore

    def test_coast_axis_grows_between_and_away_from_bands(self):
        s = coast_axis(3000, [(900, 950), (2000, 2100)], 2, 1.05, 10, 8)
        d = np.diff(s); mid = .5 * (s[1:] + s[:-1])
        self.assertAlmostEqual(s[0], 0); self.assertAlmostEqual(s[-1], 3000)
        self.assertLessEqual(d[(mid > 905) & (mid < 945)].max(), 2.01)
        self.assertLessEqual(d[(mid > 2005) & (mid < 2095)].max(), 2.01)
        self.assertGreater(d[(mid > 1400) & (mid < 1500)].min(), 9)        # channel between island and coast
        self.assertLessEqual(d[mid > 2900].max(), 8.01)                     # landward cap
        self.assertLessEqual(np.max(np.maximum(d[1:] / d[:-1], d[:-1] / d[1:])), 1.06)

    def test_rectilinear_grid_is_fine_at_island_and_coast(self):
        g = self.grid()
        x, y, z = g["x"], g["y"], g["z"]
        dx = np.hypot(np.diff(x, axis=1), np.diff(y, axis=1))
        band = (np.minimum(z[:, 1:], z[:, :-1]) <= 2) & (np.maximum(z[:, 1:], z[:, :-1]) >= -2)
        self.assertTrue(band.any())
        self.assertLessEqual(dx[band].max(), 2.01)
        self.assertGreater(dx.max(), 10)
        self.assertGreaterEqual(len(g["quality"]["fine_band_intervals_m"]), 2)   # island and mainland
        self.assertLessEqual(g["quality"]["max_adjacent_spacing_ratio"], 1.07)

    def test_curvilinear_grid_respects_the_coast_step(self):
        g = self.grid("curvilinear", band_low_m=-1, band_high_m=1)
        z, dx = g["z"], np.hypot(np.diff(g["x"], axis=1), np.diff(g["y"], axis=1))
        band = (np.minimum(z[:, 1:], z[:, :-1]) <= 1) & (np.maximum(z[:, 1:], z[:, :-1]) >= -1)
        self.assertLessEqual(dx[band].max(), 2.02)

    def test_aspect_limit_sets_alongshore_step_and_caps_largest_cell(self):
        g = self.grid(max_sea_step_m=40, max_aspect_ratio=3)
        q = g["quality"]; limit = q["aspect_limit"]
        self.assertAlmostEqual(limit["used_max_step_m"], 18.)               # 2 m × 3²
        self.assertAlmostEqual(limit["alongshore_step_m"], 6.)              # √(2 × 18)
        self.assertLessEqual(q["max_cell_aspect_ratio"], 3.05)
        free = self.grid(max_sea_step_m=40, along_step_m=10)
        self.assertGreater(free["quality"]["max_cell_aspect_ratio"], 4.9)    # 2 × 10 m cells near the coast
        uncapped = self.grid(max_sea_step_m=8, max_land_step_m=8, max_aspect_ratio=3)
        self.assertAlmostEqual(uncapped["quality"]["aspect_limit"]["used_max_step_m"], 8.)
        self.assertAlmostEqual(uncapped["quality"]["aspect_limit"]["alongshore_step_m"], 4.)

    def test_aspect_limit_holds_on_real_curvilinear_cells(self):
        g = self.grid("curvilinear", band_low_m=-1, band_high_m=1, max_sea_step_m=40, max_aspect_ratio=3)
        self.assertLessEqual(g["quality"]["max_cell_aspect_ratio"], 3.02)
        self.assertLessEqual(g["quality"]["max_adjacent_spacing_ratio"], 1.07)

    def test_invalid_settings_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "lower elevation"):
            self.grid(band_low_m=3, band_high_m=-3)
        with self.assertRaisesRegex(ValueError, "coast step"):
            self.grid(max_sea_step_m=1)
        with self.assertRaisesRegex(ValueError, "Growth ratio"):
            self.grid(growth_ratio=1.3)

    def test_export_writes_publication_map(self):
        g = self.grid()
        for fmt in ("png", "pdf"):
            out = export_bundle(g, [], Path(self.tmp.name) / "out", "Island_beach", figure_format=fmt)
            self.assertTrue((out / "figures" / f"grid_overview.{fmt}").stat().st_size > 10_000)
            self.assertTrue((out / "preview.png").is_file())
            self.assertTrue((out / "README.txt").is_file())
        with self.assertRaisesRegex(ValueError, "Map format"):
            export_bundle(g, [], Path(self.tmp.name) / "out", "Island_beach", figure_format="jpg")


if __name__ == "__main__":
    unittest.main()
