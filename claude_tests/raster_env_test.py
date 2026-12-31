# Wildlife and Forestry Tools for ArcGIS Pro
# Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version, together with the additional terms
# in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
# Memorial Award notice, marking of modified versions, use of names,
# and an additional permission to link with ArcGIS Pro).
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""The raster tools under a project's geoprocessing environments.

Copy Raster obeys the Extent, Cell Size, Snap Raster, Output Coordinate
System and Compression environments. A tool whose output is the grid it
computed on must deliver that grid whatever the project has set, and no
tool may write its cells with a compression that changes them (Jeff,
26 December 2026: "I would prefer to not allow lossy compressions within
our raster-generating tools.").

Each tool is run twice on the same small made-up data: with nothing set,
and with environments set. The two outputs are compared cell by cell.
Before the fix, the runs with JPEG set either changed the values (8-bit
cells) or failed ("JPEG compression only works with 8-bit data").

The tools here stand for their families: every tool that delivers through
topographic_tools._deliver_output is covered by Terrain Ruggedness Index.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" raster_env_test.py
"""
import importlib.machinery
import os
import shutil
import sys
import tempfile
import time

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, TOOLBOXES)
import arcpy  # noqa: E402
import mahalanobis as mh  # noqa: E402
import kernel_density as kd  # noqa: E402
import lsri  # noqa: E402
import hillshade as hs  # noqa: E402
import topographic_tools as tt  # noqa: E402
import aspect_tools as at  # noqa: E402

gdal.UseExceptions()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL: %s %s" % (name, detail))


class Msg(object):
    """A stand-in for a tool's messages."""

    def __init__(self):
        self.lines = []

    def addMessage(self, m):
        self.lines.append(str(m))

    def addWarningMessage(self, m):
        self.lines.append("WARNING: " + str(m))

    def addErrorMessage(self, m):
        self.lines.append("ERROR: " + str(m))

    AddMessage = addMessage
    AddWarning = addWarningMessage
    AddError = addErrorMessage


# ---------------------------------------------------------------------------
# 1. What counts as lossless, and the context managers themselves
# ---------------------------------------------------------------------------
# (the texts are what arcpy.env.compression reads back, measured 26 December 2026)
for text in ("LZ77", "NONE", "'LZW' 75", "'PackBits' 75", "'RLE' 75", "'LERC' 0.000000", None, "", "lz77"):
    check("lossless: %r" % (text,), mh.compression_is_lossless(text))
for text in ("'JPEG' 75", "'JPEG' 100", "'JPEG2000' 75", "'JPEG2000' 100", "'JPEG_YCbCr' 75", "'CCITT_1D' 75",
             "'LERC' 0.010000", "'LERC' 0.500000", "LERC", "'SOMETHING_NEW' 5"):
    check("not known to be lossless: %r" % (text,), not mh.compression_is_lossless(text))

said = []
real_add = arcpy.AddMessage
arcpy.AddMessage = lambda m: said.append(str(m))
try:
    arcpy.env.compression = "JPEG 75"
    before = arcpy.env.compression
    check("the setting reads back as a quoted name and a number", before == "'JPEG' 75", repr(before))
    mh._compression_told = None
    del mh.compression_notes[:]
    with mh.lossless_compression():
        inside = arcpy.env.compression
    check("a lossy setting gives way to LZ77 inside", inside == "LZ77", repr(inside))
    check("and is put back afterwards", arcpy.env.compression == before, repr(arcpy.env.compression))
    check("the run is told, naming the setting", len(said) == 1 and "JPEG 75" in said[0] and "LZ77" in said[0]
          and "left as it was" in said[0], repr(said))
    with mh.lossless_compression():
        pass
    check("a second copy of the same run is not told again", len(said) == 1, repr(said))
    check("each replacement is counted for the suites", mh.compression_notes == ["'JPEG' 75", "'JPEG' 75"],
          repr(mh.compression_notes))
    try:
        with mh.lossless_compression():
            raise ValueError("a copy that fails")
    except ValueError:
        pass
    check("a failure inside still puts the setting back", arcpy.env.compression == before)

    # the toolbox empties the mark at the start of every run
    pyt = importlib.machinery.SourceFileLoader(
        "jenness_pyt_for_env_test", os.path.join(TOOLBOXES, "JennessEnterprisesTools.pyt")).load_module()
    check("the mark is set after a telling", mh._compression_told is not None)
    pyt._scripting_hint(None, "RasterEnvTest")
    check("the toolbox's start of a run empties the mark", mh._compression_told is None)
    with mh.lossless_compression():
        pass
    check("so the next run is told again", len(said) == 2, repr(said))

    ext0 = arcpy.Extent(0, 0, 10, 10)
    with arcpy.EnvManager(extent=ext0, cellSize=45, outputCoordinateSystem=arcpy.SpatialReference(26913)):
        with mh.raster_copy_env():
            check("raster_copy_env: no grid environment inside",
                  arcpy.env.extent is None and arcpy.env.cellSize in (None, "MAXOF")
                  and arcpy.env.outputCoordinateSystem is None,
                  repr((arcpy.env.extent, arcpy.env.cellSize, arcpy.env.outputCoordinateSystem)))
            check("raster_copy_env: LZ77 inside", arcpy.env.compression == "LZ77")
        check("raster_copy_env: the grid environments are put back",
              arcpy.env.extent is not None and str(arcpy.env.cellSize) == "45"
              and arcpy.env.outputCoordinateSystem is not None)
        check("raster_copy_env: the compression is put back", arcpy.env.compression == before)

    for keep in ("LZW", "PackBits", "NONE", "LERC 0"):
        arcpy.env.compression = keep
        mine = arcpy.env.compression
        n = len(mh.compression_notes)
        with mh.lossless_compression():
            inside = arcpy.env.compression
        check("a lossless setting of the user's is used as it is: %s" % keep,
              inside == mine and len(mh.compression_notes) == n, repr((mine, inside)))
finally:
    arcpy.AddMessage = real_add
    arcpy.env.compression = "LZ77"

# ---------------------------------------------------------------------------
# 2. Made-up data
# ---------------------------------------------------------------------------
W = tempfile.mkdtemp(prefix="raster_env_")
arcpy.env.overwriteOutput = True
arcpy.env.scratchWorkspace = W
gdb = arcpy.management.CreateFileGDB(W, "out.gdb").getOutput(0)
folder = os.path.join(W, "tifs")
os.makedirs(folder)
rng = np.random.default_rng(26)
NX, NY, CELL, X0, Y1 = 120, 100, 30.0, 440000.0, 3900000.0
srs = osr.SpatialReference()
srs.ImportFromEPSG(26912)
yy, xx = np.mgrid[0:NY, 0:NX]


def make_tif(name, a):
    p = os.path.join(W, name + ".tif")
    d = gdal.GetDriverByName("GTiff").Create(p, NX, NY, 1, gdal.GDT_Float32)
    d.SetGeoTransform((X0, CELL, 0, Y1, 0, -CELL))
    d.SetProjection(srs.ExportToWkt())
    b = d.GetRasterBand(1)
    b.SetNoDataValue(-9999.0)
    b.WriteArray(a.astype(np.float32))
    d = None
    return p


elev = 1500 + 150 * np.sin(xx / 17.0) + 120 * np.cos(yy / 13.0) + 0.6 * xx + rng.normal(0, 0.5, (NY, NX))
dem = make_tif("dem", elev)
dens = make_tif("dens", np.exp(-((xx - 50) ** 2 + (yy - 40) ** 2) / 600.0)
                + 0.6 * np.exp(-((xx - 90) ** 2 + (yy - 70) ** 2) / 300.0) + 0.001)
d2 = make_tif("d2", rng.chisquare(3, (NY, NX)))
v1 = make_tif("v1", 2000 + 3 * xx + 2 * yy + rng.normal(0, 8, (NY, NX)))
v2 = make_tif("v2", 50 + 20 * np.sin(xx / 9.0) + 10 * np.cos(yy / 7.0) + rng.normal(0, 2, (NY, NX)))
gy, gx = np.gradient(elev, CELL)
aspect = make_tif("aspect", (np.degrees(np.arctan2(-gx, gy)) + 360.0) % 360.0)

sr12 = arcpy.SpatialReference(26912)
pts = arcpy.management.CreateFeatureclass(gdb, "pts", "POINT", spatial_reference=sr12).getOutput(0)
with arcpy.da.InsertCursor(pts, ["SHAPE@XY"]) as cur:
    for _ in range(80):
        cur.insertRow([(X0 + rng.uniform(15, NX - 15) * CELL, Y1 - rng.uniform(15, NY - 15) * CELL)])
halves = arcpy.management.CreateFeatureclass(gdb, "halves", "POLYGON", spatial_reference=sr12).getOutput(0)
arcpy.management.AddField(halves, "val", "DOUBLE")
xm, x1, y0 = X0 + NX * CELL / 2.0, X0 + NX * CELL, Y1 - NY * CELL
with arcpy.da.InsertCursor(halves, ["SHAPE@", "val"]) as cur:
    for xa, xb, val in ((X0, xm, 3.0), (xm, x1, 11.0)):
        ring = arcpy.Array([arcpy.Point(xa, y0), arcpy.Point(xa, Y1), arcpy.Point(xb, Y1), arcpy.Point(xb, y0),
                            arcpy.Point(xa, y0)])
        cur.insertRow([arcpy.Polygon(ring, sr12), val])

# environments a project might have: an extent off the cells, another cell size, another coordinate system,
# and a compression made for imagery
EXT = arcpy.Extent(X0 + 7.3 * CELL, Y1 - (NY - 11.6) * CELL, X0 + (NX - 20.2) * CELL, Y1 - 9.9 * CELL)
GRID_ENVS = {"extent": EXT, "cellSize": 45, "outputCoordinateSystem": arcpy.SpatialReference(26913)}
ALL_ENVS = dict(GRID_ENVS, compression="JPEG 75")


def look(path):
    d = arcpy.Describe(path)
    r = arcpy.Raster(path)
    a = arcpy.RasterToNumPyArray(r, nodata_to_value=-123456).astype(np.float64)
    e = d.extent
    out = {"shape": a.shape, "cell": (round(d.meanCellWidth, 6), round(d.meanCellHeight, 6)),
           "ext": tuple(round(v, 3) for v in (e.XMin, e.YMin, e.XMax, e.YMax)), "sr": d.spatialReference.name,
           "a": a, "stats": (r.minimum, r.maximum, r.mean), "squeeze": r.compressionType}
    del r
    return out


def same_grid(p, q):
    return all(p[k] == q[k] for k in ("shape", "cell", "ext", "sr"))


def same_cells(p, q):
    return p["shape"] == q["shape"] and bool(np.array_equal(p["a"], q["a"]))


def same_stats(p, q):
    return all((x is None and y is None) or (x is not None and y is not None and abs(x - y) <= 1e-9 * max(1, abs(x)))
               for x, y in zip(p["stats"], q["stats"]))


def both_sides(label, run, envs=None, dest=None):
    """Run a tool with nothing set and with environments set; the two outputs must be the same raster."""
    envs = ALL_ENVS if envs is None else envs
    dest = gdb if dest is None else dest
    ext = "" if dest == gdb else ".tif"
    name = "".join(c if c.isalnum() else "_" for c in label)
    plain, under = os.path.join(dest, name + "_plain" + ext), os.path.join(dest, name + "_env" + ext)
    try:
        run(plain)
        a = look(plain)
    except Exception as e:                                          # noqa: BLE001
        check(label + ": runs with nothing set", False, str(e).strip().splitlines()[-1][:200])
        return None, None
    del mh.compression_notes[:]
    try:
        with arcpy.EnvManager(**envs):
            run(under)
        b = look(under)
    except Exception as e:                                          # noqa: BLE001
        check(label + ": runs with the environments set", False, str(e).strip().splitlines()[-1][:200])
        return a, None
    check(label + ": the same grid with the environments set", same_grid(a, b),
          "%r %r %r %r  vs  %r %r %r %r" % (a["shape"], a["cell"], a["ext"], a["sr"],
                                            b["shape"], b["cell"], b["ext"], b["sr"]))
    check(label + ": every cell the same", same_cells(a, b),
          "" if a["shape"] != b["shape"] else "max difference %.6g" % np.abs(a["a"] - b["a"]).max())
    check(label + ": the same statistics on the raster", same_stats(a, b), "%r vs %r" % (a["stats"], b["stats"]))
    if "compression" in envs:
        check(label + ": the lossy setting was replaced, and the output is not JPEG",
              len(mh.compression_notes) >= 1 and "JPEG" not in str(b["squeeze"]).upper(),
              "%r %r" % (mh.compression_notes, b["squeeze"]))
        check(label + ": the project's setting is as it was afterwards", arcpy.env.compression == "LZ77")
    return a, b


# ---------------------------------------------------------------------------
# 3. Tools whose output is the grid of their input: no environment may change it
# ---------------------------------------------------------------------------
both_sides("Kernel Density Proportion Surface",
           lambda out: kd.run_proportion_surface(dens, out, Msg()))
both_sides("Chi-Square Transform",
           lambda out: mh.run_chi_square_transform(d2, 3, out, Msg()))
contours = os.path.join(gdb, "contours")
# (LSRI on DEM honors the Extent environment by its own code since 29 December 2026: lsri_extent_test.py.
# Nothing else moves its output.)
lsri_plain, _ = both_sides("LSRI on DEM",
                           lambda out: lsri.run_lsri_on_dem(dem, out, 20.0, radius=5, radius_units="Cells",
                                                            out_contours=(contours if out.endswith("_plain") else None),
                                                            messages=Msg()),
                           envs={"cellSize": 45, "outputCoordinateSystem": arcpy.SpatialReference(26913),
                                 "compression": "JPEG 75"})
out = os.path.join(gdb, "lsri_dem_extent")
with arcpy.EnvManager(**ALL_ENVS):
    lsri.run_lsri_on_dem(dem, out, 20.0, radius=5, radius_units="Cells", messages=Msg())
g = look(out)
check("LSRI on DEM: an Extent environment is the output's extent, widened to whole cells of the DEM",
      g["ext"] == (X0 + 7 * CELL, Y1 - 89 * CELL, X0 + 100 * CELL, Y1 - 9 * CELL) and g["cell"] == (30.0, 30.0)
      and g["sr"] == lsri_plain["sr"], repr((g["ext"], g["cell"], g["sr"])))
check("LSRI on DEM: with the values of the run on the whole DEM",
      bool(np.allclose(g["a"], lsri_plain["a"][9:89, 7:100], rtol=1e-6, atol=1e-6)))
both_sides("Terrain Ruggedness Index (the shared delivery)",
           lambda out: tt.run_tri(dem, out, method=tt.TRI_METHODS[0], messages=Msg()))
both_sides("Terrain Ruggedness Index to a GeoTIFF, LERC with an error set",
           lambda out: tt.run_tri(dem, out, method=tt.TRI_METHODS[0], messages=Msg()),
           envs=dict(GRID_ENVS, compression="LERC 0.5"), dest=folder)

# Aspect classes: whole numbers, 32-bit, which JPEG cannot hold at all
made = {}


def aspect_classes(out):
    ws = os.path.join(W, "asp_" + os.path.basename(out) + ".gdb")
    arcpy.management.CreateFileGDB(W, os.path.basename(ws))
    res = at.run_aspect_transform(aspect, ws, ["NESW"], base_name="asp", messages=Msg())
    made[out] = res[0]
    # this file's own copy, so that both_sides has a raster under the name it asked for: kept clear of the
    # environments by arcpy's own manager, not by the code under test
    with arcpy.EnvManager(extent=None, cellSize=None, snapRaster=None, outputCoordinateSystem=None,
                          compression="LZ77"):
        arcpy.management.CopyRaster(res[0], out)


a, b = both_sides("Aspect classes (north, east, south, west)", aspect_classes)
if a is not None and b is not None:
    pa = look([v for k, v in made.items() if k.endswith("_plain")][0])
    pb = look([v for k, v in made.items() if k.endswith("_env")][0])
    check("Aspect classes: the tool's own rasters, the same grid", same_grid(pa, pb))
    check("Aspect classes: the tool's own rasters, every class the same", same_cells(pa, pb))
    check("Aspect classes: the classes are the four directions",
          set(np.unique(pa["a"]).astype(int)) - {-123456, -1} == {1, 2, 3, 4}, repr(np.unique(pa["a"])))

# ---------------------------------------------------------------------------
# 4. LSRI on Contour Polylines: the Extent is the tool's own to honor; nothing else moves the output
# ---------------------------------------------------------------------------
if arcpy.Exists(contours):
    def from_contours(out):
        lsri.run_lsri_on_contours(contours, out, 30.0, 5, radius_units="Cells", messages=Msg())

    both_sides("LSRI on Contour Polylines", from_contours,
               envs={"cellSize": 45, "outputCoordinateSystem": arcpy.SpatialReference(26913), "compression": "JPEG 75"})
    out = os.path.join(gdb, "lsri_lines_extent")
    with arcpy.EnvManager(extent=EXT):
        from_contours(out)
    g = look(out)
    check("LSRI on Contour Polylines: an Extent environment is still the output's extent",
          abs(g["ext"][0] - EXT.XMin) < 30.0 and abs(g["ext"][1] - EXT.YMin) < 30.0
          and abs(g["ext"][2] - EXT.XMax) < 30.0 and abs(g["ext"][3] - EXT.YMax) < 30.0, repr(g["ext"]))
    check("LSRI on Contour Polylines: with the cell size it was given", g["cell"] == (30.0, 30.0), repr(g["cell"]))
else:
    check("the contours of LSRI on DEM were saved", False)

# ---------------------------------------------------------------------------
# 5. Tools that honor the grid environments on purpose: only the compression is shielded
# ---------------------------------------------------------------------------
def shade(out):
    hs.run_enhanced_hillshade(dem, out, messages=Msg())


a, b = both_sides("Enhanced Hillshade (8-bit cells, which JPEG changes)", shade, envs={"compression": "JPEG 75"})
out = os.path.join(gdb, "shade_extent")
with arcpy.EnvManager(extent=EXT):
    shade(out)
g = look(out)
check("Enhanced Hillshade: an Extent environment still clips the output (by design)",
      a is not None and g["shape"][0] < a["shape"][0] and g["shape"][1] < a["shape"][1], repr(g["shape"]))

both_sides("Kernel Density Enhanced",
           lambda out: kd.run_kernel_density(points=pts, pop_field=None, out_raster=out, cell_size="45",
                                             search_radius="400", kernel=kd.KERNEL_CHOICES[0][0],
                                             distance_method=kd.DIST_PLANAR, out_value=kd.OUTV_DENSITIES,
                                             area_unit=kd.AREA_UNITS[2][0], messages=Msg()),
           envs={"compression": "JPEG 75"})
# three variables: a raster copied, a raster projected onto the first one's cells, and polygons made into cells
both_sides("Mahalanobis Distance Raster",
           lambda out: mh.run_mahalanobis_raster(var_rows=[(v1, None), (v2, None), (halves, "val")],
                                                 sample_method=mh.SAMPLE_EXACT, stats_source=mh.SRC_POINTS,
                                                 out_type=mh.OUT_D2, out_raster=out, points=pts, messages=Msg()),
           envs={"compression": "JPEG 75"})
out = os.path.join(gdb, "mahal_cell45")
with arcpy.EnvManager(cellSize=45):
    mh.run_mahalanobis_raster(var_rows=[(v1, None), (v2, None)], sample_method=mh.SAMPLE_EXACT,
                              stats_source=mh.SRC_POINTS, out_type=mh.OUT_D2, out_raster=out, points=pts,
                              messages=Msg())
check("Mahalanobis Distance Raster: a Cell Size environment is still the output's cell size (by design)",
      look(out)["cell"] == (45.0, 45.0), repr(look(out)["cell"]))

arcpy.env.compression = "LZ77"
try:
    arcpy.ClearWorkspaceCache_management()
except Exception:                                                   # noqa: BLE001
    pass
time.sleep(0.5)
shutil.rmtree(W, ignore_errors=True)
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
