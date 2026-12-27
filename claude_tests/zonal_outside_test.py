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

"""Zones that lie partly beyond the raster, in Aspect Zonal Statistics and
Slope Zonal Statistics (tracker entry 15; Jeff, 27 December 2026: "add a
warning, with an area percentage saying how much of each zone was out of
the raster extent").

A raster of 100 by 100 cells of 10 m is made in a temporary folder, with
zones of polygons, polylines, points and a zone raster that reach beyond
it by shares that are known beforehand. Both tools are run on each, and
their warnings are read. Nothing is written outside the temporary folder.

Needs ArcGIS Pro's Python (arcpy).
"""
import os
import re
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))

import arcpy                                                     # noqa: E402
import aspect_tools as AT                                        # noqa: E402
import topographic_tools as TT                                   # noqa: E402

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  {}  {}".format(name, detail))


class Msgs(object):
    def __init__(self):
        self.said, self.warned = [], []

    def addMessage(self, text):
        self.said.append(str(text))

    def addWarningMessage(self, text):
        self.warned.append(str(text))

    def addErrorMessage(self, text):
        self.warned.append("ERROR " + str(text))

    def outside(self):
        return " ".join(w for w in self.warned if "beyond the raster" in w)


# ---------------------------------------------------------------------------
#  the words and the shares, asked directly
# ---------------------------------------------------------------------------
sh = AT.outside_shares({"a": 100.0, "b": 40.0, "c": 10.0, "d": 0.0, "e": 5.0}, {"a": 50.0, "b": 40.0, "e": 9.0},
                       unknown=("e",))
check("shares: half beyond, none beyond, wholly beyond; a zone with no measure and one not known are left out",
      sh == {"a": 50.0, "b": 0.0, "c": 100.0}, sh)
w = AT.outside_words({"a": 50.0, "b": 0.0, "c": 100.0, "f": 0.04, "g": 99.95}, "area")
check("words: the zones partly beyond with their shares, largest first; a share under 0.05% is not said; one "
      "wholly beyond is counted apart",
      w == ("2 zones lie partly beyond the raster's extent, and their statistics are of the part on the raster "
            "only. The share of each zone's area that is beyond the raster: g more than 99.9%; a 50.0%. 1 zone "
            "lies wholly beyond the raster's extent and is not summarized."), w)
check("words: one zone, of points", AT.outside_words({7: 25.0}, "points") == (
    "1 zone lies partly beyond the raster's extent, and its statistics are of the part on the raster only. The "
    "share of its points that is beyond the raster: 7 25.0%."), AT.outside_words({7: 25.0}, "points"))
many = AT.outside_words({i: float(i) for i in range(1, 13)}, "length")
check("words: of more than eight zones only the eight with the largest shares are listed, and the warning says "
      "so before the list (Jeff, 27 December 2026)",
      many.startswith("12 zones lie partly") and "Only the 8 zones with the largest shares are listed here, of the "
      "12: the other 4 have smaller shares. The share of each listed zone's length that is beyond the raster: "
      "12 12.0%; 11 11.0%" in many and many.endswith("; 5 5.0%.") and " 4 4.0%" not in many, many)
nine = AT.outside_words({i: float(i) for i in range(1, 10)}, "area")
eight = AT.outside_words({i: float(i) for i in range(1, 9)}, "area")
check("words: nine zones, one of them not listed; eight zones, all listed and nothing said of a limit",
      "of the 9: the other zone has a smaller share. The share of each listed zone's area" in nine
      and nine.endswith("; 2 2.0%.") and "Only the" not in eight and "each zone's area" in eight
      and eight.endswith("; 1 1.0%."), (nine, eight))
check("words: none when no zone reaches beyond", AT.outside_words({"a": 0.0, "b": 0.01}, "area") is None
      and AT.outside_words({}, "cells") is None)

# ---------------------------------------------------------------------------
#  the data
# ---------------------------------------------------------------------------
work = tempfile.mkdtemp(prefix="zonal_outside_")
arcpy.env.overwriteOutput = True
SR = arcpy.SpatialReference(26912)                               # NAD 1983 UTM zone 12N
X0, Y0, CELL, N = 500000.0, 4000000.0, 10.0, 100                # the raster: 500000 to 501000, 4000000 to 4001000
rng = np.random.default_rng(15)
slope_tif = os.path.join(work, "slope.tif")
aspect_tif = os.path.join(work, "aspect.tif")
arcpy.NumPyArrayToRaster(rng.uniform(0.0, 40.0, (N, N)).astype("float32"), arcpy.Point(X0, Y0), CELL, CELL).save(slope_tif)
arcpy.NumPyArrayToRaster(rng.uniform(0.0, 359.9, (N, N)).astype("float32"), arcpy.Point(X0, Y0), CELL, CELL).save(aspect_tif)
for tif in (slope_tif, aspect_tif):
    arcpy.management.DefineProjection(tif, SR)
gdb = arcpy.management.CreateFileGDB(work, "z.gdb").getOutput(0)


def box(x0, y0, x1, y1, sr=SR):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x0, y0), arcpy.Point(x0, y1), arcpy.Point(x1, y1),
                                      arcpy.Point(x1, y0), arcpy.Point(x0, y0)]), sr)


def make(name, kind, rows, sr=SR):
    fc = arcpy.management.CreateFeatureclass(gdb, name, kind, spatial_reference=sr).getOutput(0)
    arcpy.management.AddField(fc, "Z", "TEXT", field_length=20)
    with arcpy.da.InsertCursor(fc, ["Z", "SHAPE@"]) as cur:
        for z, g in rows:
            cur.insertRow([z, g])
    return fc


circle = arcpy.PointGeometry(arcpy.Point(501000.0, 4000800.0), SR).buffer(100.0)      # true curves; half beyond
polys = make("polys", "POLYGON", [
    ("in", box(500100, 4000100, 500300, 4000300)),
    ("half", box(500800, 4000400, 501200, 4000600)),                                   # 50% beyond
    ("quarter", box(500400, 4000700, 500700, 4000800)),                                # 30,000 m2 on the raster
    ("quarter", box(502000, 4000000, 502100, 4000100)),                                # 10,000 m2 beyond: 25%
    ("gone", box(503000, 4000000, 503100, 4000100)),
    ("circle", circle)])
lines = make("lines", "POLYLINE", [
    ("across", arcpy.Polyline(arcpy.Array([arcpy.Point(500500, 4000500), arcpy.Point(501500, 4000500)]), SR)),
    ("within", arcpy.Polyline(arcpy.Array([arcpy.Point(500100, 4000200), arcpy.Point(500900, 4000200)]), SR))])
points = make("points", "POINT", [
    ("P", arcpy.PointGeometry(arcpy.Point(500105, 4000105), SR)), ("P", arcpy.PointGeometry(arcpy.Point(500205, 4000205), SR)),
    ("P", arcpy.PointGeometry(arcpy.Point(500305, 4000305), SR)), ("P", arcpy.PointGeometry(arcpy.Point(501505, 4000305), SR)),
    ("Q", arcpy.PointGeometry(arcpy.Point(500405, 4000405), SR)), ("Q", arcpy.PointGeometry(arcpy.Point(500505, 4000505), SR))])
GEO = arcpy.SpatialReference(4269)                               # NAD 1983, longitude and latitude
polys_geo = make("polys_geo", "POLYGON", [
    ("half", box(500800, 4000400, 501200, 4000600).projectAs(GEO)),
    ("in", box(500100, 4000100, 500300, 4000300).projectAs(GEO))], GEO)
# a zone raster of 60 by 60 cells from 500700, 4000700: zone 1 its west half (half of it above the raster),
# zone 2 its east half (wholly east of the raster)
zone = np.ones((60, 60), "int32")
zone[:, 30:] = 2
zone_tif = os.path.join(work, "zone.tif")
arcpy.NumPyArrayToRaster(zone, arcpy.Point(500700.0, 4000700.0), CELL, CELL).save(zone_tif)
arcpy.management.DefineProjection(zone_tif, SR)
zone_in = np.full((20, 20), 5, "int32")
zone_in_tif = os.path.join(work, "zone_in.tif")
arcpy.NumPyArrayToRaster(zone_in, arcpy.Point(500200.0, 4000200.0), CELL, CELL).save(zone_in_tif)
arcpy.management.DefineProjection(zone_in_tif, SR)


def zones_of(table):
    field = [f.name for f in arcpy.ListFields(table) if f.name.upper() in ("Z", "VALUE")][0]
    return sorted(str(r[0]) for r in arcpy.da.SearchCursor(table, [field]))


def share_of(text, zone_name):
    m = re.search(r"\b" + re.escape(zone_name) + r" (\d+\.\d)%", text)
    return float(m.group(1)) if m else None


# ---------------------------------------------------------------------------
#  both tools on each kind of zone
# ---------------------------------------------------------------------------
for tool, run, raster in (("Aspect", AT.run_aspect_zonal, aspect_tif), ("Slope", TT.run_slope_zonal, slope_tif)):
    m = Msgs()
    out = os.path.join(gdb, tool.lower() + "_polys")
    run(polys, "Z", raster, out, messages=m)
    w = m.outside()
    check(tool + ", polygons: the three zones that reach beyond the raster are named with the share of their area, "
          "largest first, and the zone wholly beyond is counted",
          w.startswith("3 zones lie partly beyond the raster's extent, and their statistics are of the part on the "
                       "raster only. The share of each zone's area that is beyond the raster: ")
          and share_of(w, "half") == 50.0 and share_of(w, "quarter") == 25.0
          and share_of(w, "circle") is not None and abs(share_of(w, "circle") - 50.0) <= 0.1
          and " in " not in w.split("beyond the raster: ")[1]
          and w.endswith("1 zone lies wholly beyond the raster's extent and is not summarized."), w)
    check(tool + ", polygons: ... and the table holds the zones on the raster, as before",
          zones_of(out) == ["circle", "half", "in", "quarter"], zones_of(out))
    m = Msgs()
    run(lines, "Z", raster, os.path.join(gdb, tool.lower() + "_lines"), messages=m)
    check(tool + ", polylines: the share is of the zone's length",
          m.outside() == ("1 zone lies partly beyond the raster's extent, and its statistics are of the part on the "
                          "raster only. The share of its length that is beyond the raster: across 50.0%."), m.outside())
    m = Msgs()
    run(points, "Z", raster, os.path.join(gdb, tool.lower() + "_points"), messages=m)
    check(tool + ", points: the share is of the zone's points, also of a point the tool's own reading passes over",
          m.outside() == ("1 zone lies partly beyond the raster's extent, and its statistics are of the part on the "
                          "raster only. The share of its points that is beyond the raster: P 25.0%."), m.outside())
    m = Msgs()
    run(polys_geo, "Z", raster, os.path.join(gdb, tool.lower() + "_geo"), messages=m)
    w = m.outside()
    check(tool + ", polygons in longitude and latitude on a projected raster: the share is worked out all the same",
          w.startswith("1 zone lies partly") and share_of(w, "half") is not None
          and abs(share_of(w, "half") - 50.0) <= 0.2, w)
    m = Msgs()
    out = os.path.join(gdb, tool.lower() + "_zr")
    run(zone_tif, "Value", raster, out, messages=m)
    check(tool + ", a zone raster: the share is of the zone's cells, and a zone wholly beyond is counted",
          m.outside() == ("1 zone lies partly beyond the raster's extent, and its statistics are of the part on the "
                          "raster only. The share of its cells that is beyond the raster: 1 50.0%. 1 zone lies "
                          "wholly beyond the raster's extent and is not summarized."), m.outside())
    check(tool + ", a zone raster: ... the table holds zone 1 alone", zones_of(out) == ["1"], zones_of(out))
    m = Msgs()
    run(zone_in_tif, "Value", raster, os.path.join(gdb, tool.lower() + "_zr_in"), messages=m)
    m2 = Msgs()
    arcpy.management.MakeFeatureLayer(polys, "polys_in", "Z = 'in'")
    run("polys_in", "Z", raster, os.path.join(gdb, tool.lower() + "_in"), messages=m2)
    arcpy.management.Delete("polys_in")
    check(tool + ": zones that lie on the raster altogether bring no such warning (a zone raster, and a layer "
          "whose definition query shows one polygon)", m.outside() == "" and m2.outside() == "",
          (m.outside(), m2.outside()))

arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
print("zonal_outside_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
