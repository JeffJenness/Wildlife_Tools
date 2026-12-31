# -*- coding: utf-8 -*-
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

"""LSRI on DEM and the Extent environment.

Jeff, 29 December 2026: "If we can allow for a processing extent enviroment
safely, then do that." The tool computes only the output cells the extent
touches, on the DEM's own grid, and reads the DEM a neighborhood radius
beyond the extent. What makes that safe is one rule, which this suite holds
the tool to: A CELL INSIDE THE EXTENT HAS THE VALUE THAT A RUN ON THE WHOLE
DEM GIVES IT. (A DEM clipped to the extent does not: its edge cells see no
contours beyond the clip, and the suite shows that too.)

Also here, found on the way: with a coarser output cell size the saved
contours lost the DEM's top rows, and whole bands of rows when the run took
several strips. They are now the contours of the whole DEM.

Everything is made in a temporary folder, which is removed at the end.
"""
import os
import shutil
import sys
import tempfile

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "WildlifeTools", "Toolboxes"))

import arcpy  # noqa: E402
import lsri  # noqa: E402
import raster_strips as rs  # noqa: E402

gdal.UseExceptions()
osr.UseExceptions()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL: %s %s" % (name, detail))


class Msg(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, m):
        self.lines.append(str(m))

    def addWarningMessage(self, m):
        self.lines.append("WARNING: " + str(m))

    def addErrorMessage(self, m):
        self.lines.append("ERROR: " + str(m))

    def has(self, text):
        return any(text in line for line in self.lines)


W = tempfile.mkdtemp(prefix="lsri_extent_")
arcpy.env.overwriteOutput = True
arcpy.env.scratchWorkspace = W
gdb = arcpy.management.CreateFileGDB(W, "out.gdb").getOutput(0)
NODATA = -9999.0


def make_dem(name, a, gt, epsg):
    p = os.path.join(W, name + ".tif")
    s = osr.SpatialReference()
    s.ImportFromEPSG(epsg)
    d = gdal.GetDriverByName("GTiff").Create(p, a.shape[1], a.shape[0], 1, gdal.GDT_Float32)
    d.SetGeoTransform(gt)
    d.SetProjection(s.ExportToWkt())
    b = d.GetRasterBand(1)
    b.SetNoDataValue(NODATA)
    b.WriteArray(a.astype(np.float32))
    d = None
    return p


def look(path):
    d = arcpy.Describe(path)
    e = d.extent
    a = arcpy.RasterToNumPyArray(arcpy.Raster(path), nodata_to_value=-123456.0).astype(np.float64)
    return {"a": a, "shape": a.shape, "cell": (d.meanCellWidth, d.meanCellHeight),
            "ext": (e.XMin, e.YMin, e.XMax, e.YMax), "sr": d.spatialReference.factoryCode}


def window_of(whole, part):
    """The cells of ``whole`` that lie where ``part`` lies (the two share a grid), and whether they do."""
    cw, ch = whole["cell"]
    c0 = (part["ext"][0] - whole["ext"][0]) / cw
    r0 = (whole["ext"][3] - part["ext"][3]) / ch
    on_grid = abs(c0 - round(c0)) < 1e-6 and abs(r0 - round(r0)) < 1e-6 \
        and abs(part["cell"][0] - cw) < 1e-9 * cw and abs(part["cell"][1] - ch) < 1e-9 * ch
    c0, r0 = int(round(c0)), int(round(r0))
    return whole["a"][r0:r0 + part["shape"][0], c0:c0 + part["shape"][1]], on_grid, (c0, r0)


def same_values(p, q, tol=1e-6):
    """The same NoData cells and, elsewhere, the same values (the length engine is built again for each strip
    and for a part of the DEM, so the sums run in another order: rounding level)."""
    if p.shape != q.shape:
        return False, "shapes %r and %r" % (p.shape, q.shape)
    np_, nq = p == -123456.0, q == -123456.0
    if not np.array_equal(np_, nq):
        return False, "%d cells are NoData in one and not the other" % int((np_ != nq).sum())
    if (~np_).sum() == 0:
        return True, ""
    dif = np.abs(p[~np_] - q[~np_])
    lim = tol * np.maximum(1.0, np.abs(p[~np_]))
    return bool((dif <= lim).all()), "largest difference %.6g of values up to %.6g" % (dif.max(), np.abs(p).max())


def run(dem, name, env=None, strips=None, messages=None, tif=True, **kw):
    out = os.path.join(W, name + ".tif") if tif else os.path.join(gdb, name)
    rs.STRIP_ROWS_OVERRIDE = strips
    try:
        if env:
            with arcpy.EnvManager(**env):
                lsri.run_lsri_on_dem(dem, out, messages=messages or Msg(), **kw)
        else:
            lsri.run_lsri_on_dem(dem, out, messages=messages or Msg(), **kw)
    finally:
        rs.STRIP_ROWS_OVERRIDE = None
    return out


def total_length(fc, rect=None):
    n = 0.0
    with arcpy.da.SearchCursor(fc, ["SHAPE@"]) as cur:
        for (g,) in cur:
            if g is None:
                continue
            if rect is not None:
                g = g.intersect(rect, 2)
            n += g.length if g is not None else 0.0
    return n


try:
    # -----------------------------------------------------------------------------------------------------------
    # 1. A projected DEM (UTM 12 N, 30 m), with a patch of NoData
    # -----------------------------------------------------------------------------------------------------------
    NX, NY, CELL, X0, Y1 = 120, 100, 30.0, 440000.0, 3900000.0
    yy, xx = np.mgrid[0:NY, 0:NX]
    rng = np.random.default_rng(29)
    elev = 1500 + 150 * np.sin(xx / 17.0) + 120 * np.cos(yy / 13.0) + 0.6 * xx + rng.normal(0, 0.5, (NY, NX))
    elev[40:47, 30:41] = NODATA                                   # crosses the west edge of the extent below
    utm = make_dem("utm", elev, (X0, CELL, 0, Y1, 0, -CELL), 26912)
    KW = dict(contour_interval=20.0, radius=5, radius_units="Cells")
    whole = look(run(utm, "utm_whole", **KW))
    check("the whole DEM: the DEM's own grid", whole["shape"] == (NY, NX) and whole["sr"] == 26912)

    # an extent that lies off the cells' edges on every side
    EXT = arcpy.Extent(X0 + 35.3 * CELL, Y1 - 81.6 * CELL, X0 + 97.2 * CELL, Y1 - 19.9 * CELL)
    said = Msg()
    part = look(run(utm, "utm_part", env={"extent": EXT}, messages=said, **KW))
    ref, on_grid, at = window_of(whole, part)
    check("an Extent: the output is the cells the extent touches, on the DEM's grid",
          on_grid and at == (35, 19) and part["shape"] == (82 - 19, 98 - 35) and part["sr"] == 26912,
          "%r %r %r" % (on_grid, at, part["shape"]))
    ok, why = same_values(ref, part["a"])
    check("an Extent: every cell has the value of the run on the whole DEM", ok, why)
    check("an Extent: the NoData patch that crosses its edge is NoData there",
          bool((part["a"][40 - 19:47 - 19, 0:41 - 35] == -123456.0).all()))
    check("an Extent: the run says how many cells are computed, and that the DEM is read beyond the extent",
          said.has("Honoring the Extent environment: 63 x 63 of the 120 x 100 output cells are computed")
          and said.has("neighborhood radius beyond the extent"), repr(said.lines[:6]))

    # several strips, and columns cut: the same values
    part5 = look(run(utm, "utm_part5", env={"extent": EXT}, strips=5, **KW))
    ok, why = same_values(ref, part5["a"])
    check("an Extent in strips of 5 rows: the same grid and values", part5["ext"] == part["ext"] and ok, why)

    # a radius in meters and the lengths in feet
    kw_m = dict(contour_interval=20.0, radius=170.0, radius_units="Meters", length_units="Feet")
    whole_m = look(run(utm, "utm_whole_m", **kw_m))
    part_m = look(run(utm, "utm_part_m", env={"extent": EXT}, **kw_m))
    ok, why = same_values(window_of(whole_m, part_m)[0], part_m["a"])
    check("an Extent with a radius in meters: the values of the whole DEM", ok, why)

    # what the extent spares the user: a DEM clipped to the same rectangle gives other values near its edge,
    # where the neighborhood reaches past the clip. (Compared with a radius in meters: a radius in cells is
    # turned into meters by the cell size at the DEM's middle row, which is another row in a clipped DEM.)
    clip = make_dem("utm_clip", elev[19:82, 35:98], (X0 + 35 * CELL, CELL, 0, Y1 - 19 * CELL, 0, -CELL), 26912)
    clipped = look(run(clip, "utm_clipped", **kw_m))
    ref_m = window_of(whole_m, part_m)[0]
    inner = (slice(8, -8), slice(8, -8))                          # 170 m is under 6 cells
    edge_dif = np.abs(clipped["a"] - ref_m)[(clipped["a"] != -123456.0) & (ref_m != -123456.0)].max()
    ok_inner, why_inner = same_values(ref_m[inner], clipped["a"][inner])
    check("a DEM clipped to the extent differs near its edge and not in its middle (what the extent spares)",
          edge_dif > 1.0 and ok_inner, "largest difference %.4g; in the middle: %s" % (edge_dif, why_inner))

    # a coarser output cell size: the grid is counted from the DEM's corner
    kw_c = dict(KW, out_cell_size=90.0)
    whole_c = look(run(utm, "utm_whole_c", **kw_c))
    said = Msg()
    part_c = look(run(utm, "utm_part_c", env={"extent": EXT}, messages=said, **kw_c))
    ref_c, on_grid, at = window_of(whole_c, part_c)
    ok, why = same_values(ref_c, part_c["a"])
    check("an Extent with a coarser output cell size: whole output cells of the DEM's grid",
          on_grid and at == (11, 6) and part_c["shape"] == (28 - 6, 33 - 11) and part_c["cell"] == (90.0, 90.0),
          "%r %r %r" % (on_grid, at, part_c["shape"]))
    check("an Extent with a coarser output cell size: the values of the whole DEM", ok, why)
    part_c5 = look(run(utm, "utm_part_c5", env={"extent": EXT}, strips=5, **kw_c))
    ok, why = same_values(ref_c, part_c5["a"])
    check("the same in strips of 5 rows", ok, why)

    # an extent that reaches beyond the DEM is cut to it; one that holds all of it changes nothing
    over = arcpy.Extent(X0 - 500.0, Y1 - 40.4 * CELL, X0 + 20.5 * CELL, Y1 + 900.0)
    part_o = look(run(utm, "utm_over", env={"extent": over}, **KW))
    ref_o, on_grid, at = window_of(whole, part_o)
    ok, why = same_values(ref_o, part_o["a"])
    check("an Extent that reaches beyond the DEM is cut to the DEM", on_grid and at == (0, 0)
          and part_o["shape"] == (41, 21) and ok, "%r %r %s" % (at, part_o["shape"], why))
    said = Msg()
    all_of_it = look(run(utm, "utm_all", env={"extent": arcpy.Extent(X0 - 1, Y1 - NY * CELL - 1, X0 + NX * CELL + 1, Y1 + 1)},
                         messages=said, **KW))
    check("an Extent that holds the whole DEM: the whole DEM, and nothing said of an extent",
          all_of_it["shape"] == (NY, NX) and same_values(whole["a"], all_of_it["a"])[0]
          and not said.has("Honoring the Extent environment"))
    exact = arcpy.Extent(X0 + 10 * CELL, Y1 - 30 * CELL, X0 + 40 * CELL, Y1 - 10 * CELL)
    part_x = look(run(utm, "utm_exact", env={"extent": exact}, **KW))
    check("an Extent that lies on the cells' edges takes those cells and no more",
          part_x["shape"] == (20, 30) and window_of(whole, part_x)[2] == (10, 10), repr(part_x["shape"]))

    # an extent that does not touch the DEM stops the run, in words
    try:
        run(utm, "utm_none", env={"extent": arcpy.Extent(X0 + 9000.0, Y1 + 100.0, X0 + 9900.0, Y1 + 900.0)}, **KW)
        check("an Extent that does not touch the DEM stops the run", False, "it ran")
    except arcpy.ExecuteError as e:
        check("an Extent that does not touch the DEM stops the run",
              "does not touch the DEM" in str(e) and "Clear the extent" in str(e), str(e))
    check("and leaves no output", not arcpy.Exists(os.path.join(W, "utm_none.tif")))

    # the other grid environments still move nothing
    part_g = look(run(utm, "utm_grid", env={"extent": EXT, "cellSize": 45,
                                            "outputCoordinateSystem": arcpy.SpatialReference(26913),
                                            "compression": "JPEG 75"}, tif=False, **KW))
    ok, why = same_values(ref, part_g["a"])
    check("with a Cell Size, an Output Coordinate System and a lossy Compression set as well: the extent's "
          "cells, on the DEM's grid, in the DEM's coordinate system, every value kept",
          part_g["shape"] == part["shape"] and part_g["sr"] == 26912
          and abs(part_g["cell"][0] - 30.0) < 1e-9 and ok, "%r %r %s" % (part_g["shape"], part_g["sr"], why))

    # an extent given in another coordinate system (geographic, WGS 84)
    wgs = arcpy.SpatialReference(4326)
    utm_sr = arcpy.SpatialReference(26912)
    corner = arcpy.PointGeometry(arcpy.Point(X0 + 50 * CELL, Y1 - 60 * CELL), utm_sr).projectAs(wgs).firstPoint
    geo_ext = arcpy.Extent(corner.X - 0.004, corner.Y - 0.003, corner.X + 0.006, corner.Y + 0.004,
                           spatial_reference=wgs)
    part_w = look(run(utm, "utm_wgs", env={"extent": geo_ext}, **KW))
    ref_w, on_grid, at = window_of(whole, part_w)
    ok, why = same_values(ref_w, part_w["a"])
    back = arcpy.Polygon(arcpy.Array([arcpy.Point(geo_ext.XMin, geo_ext.YMin), arcpy.Point(geo_ext.XMin, geo_ext.YMax),
                                      arcpy.Point(geo_ext.XMax, geo_ext.YMax), arcpy.Point(geo_ext.XMax, geo_ext.YMin),
                                      arcpy.Point(geo_ext.XMin, geo_ext.YMin)]), wgs).projectAs(utm_sr).extent
    holds = (part_w["ext"][0] <= back.XMin + 0.5 and part_w["ext"][1] <= back.YMin + 0.5
             and part_w["ext"][2] >= back.XMax - 0.5 and part_w["ext"][3] >= back.YMax - 0.5)
    snug = (back.XMin - part_w["ext"][0] < 2 * CELL and part_w["ext"][2] - back.XMax < 2 * CELL
            and back.YMin - part_w["ext"][1] < 2 * CELL and part_w["ext"][3] - back.YMax < 2 * CELL)
    check("an Extent in latitude and longitude: the output holds the extent's rectangle, and little more",
          on_grid and holds and snug and (NY, NX) != part_w["shape"],
          "%r holds %r snug %r" % (part_w["ext"], holds, snug))
    check("an Extent in latitude and longitude: the values of the whole DEM", ok, why)

    # the contours saved with an extent: those inside it, cut at its edge
    fc_whole = os.path.join(gdb, "contours_whole")
    fc_part = os.path.join(gdb, "contours_part")
    fc_part5 = os.path.join(gdb, "contours_part5")
    run(utm, "utm_cw", out_contours=fc_whole, **KW)
    said = Msg()
    run(utm, "utm_cp", env={"extent": EXT}, out_contours=fc_part, messages=said, **KW)
    run(utm, "utm_cp5", env={"extent": EXT}, strips=5, out_contours=fc_part5, **KW)
    rx0, ry0, rx1, ry1 = part["ext"]
    rect = arcpy.Polygon(arcpy.Array([arcpy.Point(rx0, ry0), arcpy.Point(rx0, ry1), arcpy.Point(rx1, ry1),
                                      arcpy.Point(rx1, ry0), arcpy.Point(rx0, ry0)]), utm_sr)
    want = total_length(fc_whole, rect)
    got, got5 = total_length(fc_part), total_length(fc_part5)
    e = arcpy.Describe(fc_part).extent
    check("the contours saved with an Extent lie inside it",
          e.XMin >= rx0 - 1e-6 and e.YMin >= ry0 - 1e-6 and e.XMax <= rx1 + 1e-6 and e.YMax <= ry1 + 1e-6,
          repr((e.XMin, e.YMin, e.XMax, e.YMax)))
    check("and are the whole DEM's contours cut to it (the same total length)",
          want > 1000.0 and abs(got - want) <= 1e-6 * want, "%.6f vs %.6f" % (got, want))
    check("also in strips of 5 rows", abs(got5 - want) <= 1e-6 * want, "%.6f vs %.6f" % (got5, want))
    check("the run says that the saved contours are those inside the extent",
          said.has("The contour polylines saved are those inside the extent"))

    # -----------------------------------------------------------------------------------------------------------
    # 2. The saved contours with a coarser output cell size (the fault found on the way)
    # -----------------------------------------------------------------------------------------------------------
    full = total_length(fc_whole)
    for label, cs, strips in (("3 times coarser", 90.0, None), ("3 times coarser, strips of 5 rows", 90.0, 5),
                              ("10 times coarser, strips of 5 rows", 300.0, 5), ("10 times coarser", 300.0, None)):
        fc = os.path.join(gdb, "contours_coarse")
        run(utm, "utm_coarse", strips=strips, out_contours=fc, **dict(KW, out_cell_size=cs))
        n = total_length(fc)
        e = arcpy.Describe(fc).extent
        check("saved contours, output cells %s: the contours of the whole DEM" % label,
              abs(n - full) <= 1e-6 * full and abs(e.YMax - Y1) < 1e-6, "%.3f vs %.3f, top %.1f" % (n, full, e.YMax))
    co1 = look(run(utm, "utm_co1", **dict(KW, out_cell_size=300.0)))
    co2 = look(run(utm, "utm_co2", strips=5, out_contours=os.path.join(gdb, "contours_coarse"),
                   **dict(KW, out_cell_size=300.0)))
    ok, why = same_values(co1["a"], co2["a"])
    check("and the LSRI raster of such a run is the one of a run that saves no contours", ok, why)

    # -----------------------------------------------------------------------------------------------------------
    # 3. A DEM in latitude and longitude (cells of 0.0005 degrees at 61 north, where a cell is half as wide as tall)
    # -----------------------------------------------------------------------------------------------------------
    GX, GY, DEG, LON0, LAT1 = 110, 90, 0.0005, -150.0, 61.05
    yy, xx = np.mgrid[0:GY, 0:GX]
    gelev = 300 + 80 * np.sin(xx / 11.0) + 60 * np.cos(yy / 9.0) + 0.9 * yy + rng.normal(0, 0.3, (GY, GX))
    geo = make_dem("geo", gelev, (LON0, DEG, 0, LAT1, 0, -DEG), 4326)
    gkw = dict(contour_interval=10.0, radius=200.0, radius_units="Meters")
    gwhole = look(run(geo, "geo_whole", **gkw))
    gext = arcpy.Extent(LON0 + 30.4 * DEG, LAT1 - 70.7 * DEG, LON0 + 80.6 * DEG, LAT1 - 25.2 * DEG)
    gpart = look(run(geo, "geo_part", env={"extent": gext}, **gkw))
    gref, on_grid, at = window_of(gwhole, gpart)
    ok, why = same_values(gref, gpart["a"])
    check("latitude and longitude, an Extent: the cells the extent touches",
          on_grid and at == (30, 25) and gpart["shape"] == (71 - 25, 81 - 30), "%r %r" % (at, gpart["shape"]))
    check("latitude and longitude, an Extent: the values of the whole DEM (a cell there is half as wide as "
          "tall, so the DEM is read farther to the sides, counted in cells)", ok, why)
    gpart5 = look(run(geo, "geo_part5", env={"extent": gext}, strips=5, **gkw))
    ok, why = same_values(gref, gpart5["a"])
    check("the same in strips of 5 rows", ok, why)
    gkw_c = dict(contour_interval=10.0, radius=6, radius_units="Cells")
    gwhole_c = look(run(geo, "geo_whole_c", **gkw_c))
    gpart_c = look(run(geo, "geo_part_c", env={"extent": gext}, **gkw_c))
    ok, why = same_values(window_of(gwhole_c, gpart_c)[0], gpart_c["a"])
    check("latitude and longitude, a radius in cells: the values of the whole DEM", ok, why)

    # -----------------------------------------------------------------------------------------------------------
    # 4. The pieces
    # -----------------------------------------------------------------------------------------------------------
    grid = (X0, CELL, 0.0, Y1, 0.0, -CELL)
    sr12 = arcpy.SpatialReference(26912)
    check("no Extent: no window", lsri._extent_window(grid, NX, NY, sr12) is None)
    with arcpy.EnvManager(extent=EXT):
        check("the window of the extent above", lsri._extent_window(grid, NX, NY, sr12) == (35, 19, 98, 82),
              repr(lsri._extent_window(grid, NX, NY, sr12)))
    with arcpy.EnvManager(extent="MAXOF"):
        check("Union of Inputs: no window", lsri._extent_window(grid, NX, NY, sr12) is None)
    check("the columns read beyond an extent: the radius in cells and two more, on a plane",
          lsri._lsri_halo_cols(grid, NX, NY, None, 150.0, 150.0, 30.0, False, False, 0, 0) == 7)
    check("never more than the DEM is wide",
          lsri._lsri_halo_cols(grid, NX, NY, None, 90000.0, 90000.0, 30.0, False, False, 0, 0) == NX)
finally:
    rs.STRIP_ROWS_OVERRIDE = None
    arcpy.ClearEnvironment("extent")
    shutil.rmtree(W, ignore_errors=True)

print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
