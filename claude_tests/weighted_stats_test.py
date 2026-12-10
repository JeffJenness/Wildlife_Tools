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

"""Tests for the Weighted Summary Statistics tool (weighted_stats.py).

Run with ArcGIS Pro's python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" weighted_stats_test.py
"""
import os
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE),
                                "WildlifeTools", "Toolboxes"))

import weighted_stats as ws  # noqa: E402

PASS = 0
FAIL = 0


def check(name, ok, detail=""):
    global PASS, FAIL
    if ok:
        PASS += 1
        print("  PASS  {}".format(name))
    else:
        FAIL += 1
        print("  FAIL  {}  {}".format(name, detail))


def close(a, b, tol=1e-10):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


# ---------------------------------------------------------------------------
print("== pure math ==")

# 1) equal weights reduce EXACTLY to the ordinary sample statistics
v = np.array([3.0, 1.0, 4.0, 1.0, 5.0, 9.0, 2.0, 6.0])
s = ws.weighted_summary(v, np.full(v.size, 7.5))
check("equal-w mean == mean", close(s["w_mean"], v.mean()))
check("equal-w var == n-1 var", close(s["w_var"], v.var(ddof=1)))
check("equal-w sd == n-1 sd", close(s["w_sd"], v.std(ddof=1)))
check("equal-w median == median (even n)", close(s["w_median"], np.median(v)))

v2 = np.array([3.0, 1.0, 4.0, 1.0, 5.0, 9.0, 2.0])
s2 = ws.weighted_summary(v2, np.ones(v2.size))
check("equal-w median == median (odd n)", close(s2["w_median"], np.median(v2)))

# 2) weighted values against an independent numpy computation
rng = np.random.default_rng(42)
v = rng.normal(50, 10, 500)
w = rng.uniform(0.1, 30, 500)
s = ws.weighted_summary(v, w)
W = w.sum()
mw = (w * v).sum() / W
var_w = (w * (v - mw) ** 2).sum() / (W - (w * w).sum() / W)
check("weighted mean vs numpy", close(s["w_mean"], mw))
check("weighted var vs numpy", close(s["w_var"], var_w))
check("weighted sd vs numpy", close(s["w_sd"], np.sqrt(var_w)))
check("unweighted family intact", close(s["mean"], v.mean())
      and close(s["var"], v.var(ddof=1)) and close(s["median"], np.median(v)))
check("w_total = sum of weights", close(s["w_total"], W))

# 3) weighted median: replication equivalence -- integer weights behave
#    exactly like repeating each value that many times
v = np.array([10.0, 20.0, 30.0, 40.0])
w = np.array([1.0, 1.0, 6.0, 2.0])
rep = np.repeat(v, w.astype(int))
s = ws.weighted_summary(v, w)
check("weighted median == replicated median", close(s["w_median"],
                                                    np.median(rep)))

# 4) dominant weight pulls the median to that value
s = ws.weighted_summary(np.array([1.0, 2.0, 100.0]),
                        np.array([1.0, 1.0, 50.0]))
check("dominant-weight median", close(s["w_median"], 100.0))

# 5) zero weights: excluded from the weighted family, kept in the record
#    family
v = np.array([5.0, 7.0, 1000.0])
w = np.array([2.0, 2.0, 0.0])
s = ws.weighted_summary(v, w)
check("zero-weight kept unweighted", close(s["mean"], v.mean()))
check("zero-weight dropped weighted", close(s["w_mean"], 6.0))

# 6) edge cases
s = ws.weighted_summary(np.array([]), np.array([]))
check("empty -> n=0, stats None", s["n"] == 0 and s["mean"] is None
      and s["w_mean"] is None)
s = ws.weighted_summary(np.array([4.2]), np.array([3.0]))
check("n=1 -> sd/var None, w_var None", s["sd"] is None and s["var"] is None
      and s["w_var"] is None and close(s["w_mean"], 4.2)
      and close(s["mean"], 4.2))
s = ws.weighted_summary(np.array([1.0, 2.0]), np.array([0.0, 0.0]))
check("all-zero weights -> weighted None", s["w_mean"] is None
      and close(s["mean"], 1.5))

# ---------------------------------------------------------------------------
print("== arcpy round trip ==")
import arcpy  # noqa: E402

tmp = tempfile.mkdtemp(prefix="wstats_")
gdb = os.path.join(tmp, "t.gdb")
arcpy.management.CreateFileGDB(tmp, "t.gdb")
sr = arcpy.SpatialReference(26912)   # NAD83 UTM 12N

fc = os.path.join(gdb, "polys")
arcpy.management.CreateFeatureclass(gdb, "polys", "POLYGON",
                                    spatial_reference=sr)
arcpy.management.AddField(fc, "HSI", "DOUBLE")
arcpy.management.AddField(fc, "CLASS", "TEXT", field_length=20)


def square(x0, y0, side):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(x0, y0),
                                      arcpy.Point(x0, y0 + side),
                                      arcpy.Point(x0 + side, y0 + side),
                                      arcpy.Point(x0 + side, y0)]), sr)


# big low-value block + small high-value slivers: the classic case where
# the unweighted mean is misleadingly optimistic
rows = [
    (square(400000, 3800000, 5000), 20.0, "A"),   # 25 km2 of poor habitat
    (square(410000, 3800000, 500), 90.0, "A"),    # 0.25 km2 excellent
    (square(412000, 3800000, 500), 80.0, "A"),
    (square(414000, 3800000, 1000), 50.0, "B"),
    (square(416000, 3800000, 2000), 60.0, "B"),
    (square(419000, 3800000, 1000), None, "B"),   # null value
]
with arcpy.da.InsertCursor(fc, ["SHAPE@", "HSI", "CLASS"]) as cur:
    for r in rows:
        cur.insertRow(r)

# expected: recompute with geodesic areas read independently
areas = {}
with arcpy.da.SearchCursor(fc, ["OID@", "SHAPE@", "HSI", "CLASS"]) as cur:
    data = [(oid, shp.getArea("GEODESIC", "SQUAREMETERS"), hsi, cl)
            for oid, shp, hsi, cl in cur]

out1 = os.path.join(gdb, "stats_all")
ws.run_weighted_stats(fc, ["HSI"], out1, case_field=None, messages=None)

vals = np.array([d[2] for d in data if d[2] is not None])
wts = np.array([d[1] for d in data if d[2] is not None])
exp = ws.weighted_summary(vals, wts)

got = [r for r in arcpy.da.SearchCursor(
    out1, ["FIELD_NAME", "N", "N_NULL", "MEAN", "W_MEAN", "W_STD_DEV",
           "W_MEDIAN", "W_TOTAL", "MEDIAN", "STD_DEV"])]
check("one row, field name", len(got) == 1 and got[0][0] == "HSI")
r = got[0]
check("N / N_NULL", r[1] == 5 and r[2] == 1)
check("table MEAN", close(r[3], vals.mean(), 1e-9))
check("table W_MEAN vs independent calc", close(r[4], exp["w_mean"], 1e-9))
check("table W_STD_DEV", close(r[5], exp["w_sd"], 1e-9))
check("table W_MEDIAN", close(r[6], exp["w_median"], 1e-9))
check("table W_TOTAL", close(r[7], exp["w_total"], 1e-9))
check("weighted mean pulled toward the big poor block",
      r[4] < r[3] - 10, "W_MEAN {} vs MEAN {}".format(r[4], r[3]))

# case-field run
out2 = os.path.join(gdb, "stats_case")
said2 = []


class _Keep(object):
    def addMessage(self, t):
        said2.append(str(t))

    addWarningMessage = addMessage


ws.run_weighted_stats(fc, ["HSI"], out2, case_field="CLASS", messages=_Keep())
got = {r[0]: r for r in arcpy.da.SearchCursor(
    out2, ["CASE_VAL", "N", "N_NULL", "W_MEAN"])}
check("case rows A and B", set(got) == {"A", "B"})
va = np.array([d[2] for d in data if d[3] == "A" and d[2] is not None])
wa = np.array([d[1] for d in data if d[3] == "A" and d[2] is not None])
expA = ws.weighted_summary(va, wa)
check("case A n/null", got["A"][1] == 3 and got["A"][2] == 0)
check("case B n/null", got["B"][1] == 2 and got["B"][2] == 1)
check("case A W_MEAN", close(got["A"][3], expA["w_mean"], 1e-9))


# attribute index on the case values (Jeff, 9 December 2026: a table likely
# to be joined to its source gets an index on its identifier column)
def indexed_columns(table):
    return sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(table)
                  if len(i_.fields) == 1 and i_.fields[0].type != "OID")


class _Said(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, t):
        self.lines.append(str(t))

    addWarningMessage = addMessage


said = _Said()
out2d = os.path.join(tmp, "stats_case_d.dbf")
ws.run_weighted_stats(fc, ["HSI"], out2d, case_field="CLASS", messages=said)
said1 = _Said()
out2c = os.path.join(tmp, "stats_case_c.csv")
ws.run_weighted_stats(fc, ["HSI"], out2c, case_field="CLASS", messages=said1)
check("the case values have an attribute index in the geodatabase, and the "
      "run says so; a table without a case field has none",
      indexed_columns(out2) == ["CASE_VAL"] and indexed_columns(out1) == []
      and any("The column CASE_VAL has an attribute index" in t for t in said2),
      (indexed_columns(out2), indexed_columns(out1),
       [t for t in said2 if "index" in t]))
# measured 9 December 2026, Pro 3.8: a dBASE table refuses an index on a
# text column wider than 80 characters. Jeff, 10 December 2026: index the
# column when it is within that limit, never change the case values, and
# say so when the column has no index.
def width_of(table, column):
    return [f.length for f in arcpy.ListFields(table) if f.name == column][0]


atx = sorted(f_ for f_ in os.listdir(tmp) if f_.lower().endswith(".atx"))
check("dBASE, every case value within 80 characters: CASE_VAL is 80 wide "
      "and has its index, and the run says so; in the geodatabase it is "
      "254 wide; comma-separated text has no index and says nothing of one",
      os.path.isfile(out2d) and os.path.isfile(out2c)
      and width_of(out2d, "CASE_VAL") == 80 and width_of(out2, "CASE_VAL") == 254
      and atx == ["stats_case_d.CASE_VAL.atx"]
      and indexed_columns(out2d) == ["CASE_VAL"]
      and any("The column CASE_VAL has an attribute index" in t for t in said.lines)
      and not any("no attribute index" in t for t in said.lines)
      and not any("attribute index" in t for t in said1.lines)
      and sorted(r[0] for r in arcpy.da.SearchCursor(out2d, ["CASE_VAL"])) == ["A", "B"],
      (width_of(out2d, "CASE_VAL"), width_of(out2, "CASE_VAL"), atx,
       [t for t in said.lines + said1.lines if "index" in t]))
# a case value longer than 80 characters: the column stays 254 wide, the
# value is whole, there is no index, and the run says so
fc_long = os.path.join(gdb, "wtest_long")
arcpy.management.CopyFeatures(fc, fc_long)
arcpy.management.AddField(fc_long, "LONGNAME", "TEXT", field_length=120)
LONG_A = "A" + "-long case value" * 5 + " end"          # 85 characters
EIGHTY = "B" * 80
with arcpy.da.UpdateCursor(fc_long, ["CLASS", "LONGNAME"]) as cur:
    for cl, _n in cur:
        cur.updateRow([cl, LONG_A if cl == "A" else EIGHTY])
said_l = _Said()
out_long = os.path.join(tmp, "stats_long.dbf")
ws.run_weighted_stats(fc_long, ["HSI"], out_long, case_field="LONGNAME", messages=said_l)
said_g = _Said()
out_long_g = os.path.join(gdb, "stats_long")
ws.run_weighted_stats(fc_long, ["HSI"], out_long_g, case_field="LONGNAME", messages=said_g)
atx = sorted(f_ for f_ in os.listdir(tmp) if f_.lower().endswith(".atx"))
no_ix = [t for t in said_l.lines if "no attribute index" in t]
check("dBASE, a case value of 85 characters: CASE_VAL stays 254 wide, the "
      "value is whole, there is no index and the run says so; the "
      "geodatabase table has its index",
      len(LONG_A) == 85 and width_of(out_long, "CASE_VAL") == 254
      and sorted(r[0] for r in arcpy.da.SearchCursor(out_long, ["CASE_VAL"])) == sorted([LONG_A, EIGHTY])
      and atx == ["stats_case_d.CASE_VAL.atx"] and indexed_columns(out_long) == []
      and len(no_ix) == 1 and "a dBASE table cannot index a text column wider than 80 characters" in no_ix[0]
      and "CASE_VAL is 254 wide" in no_ix[0]
      and not any("has an attribute index" in t for t in said_l.lines)
      and indexed_columns(out_long_g) == ["CASE_VAL"]
      and any("The column CASE_VAL has an attribute index" in t for t in said_g.lines)
      and not any("no attribute index" in t for t in said_g.lines),
      (width_of(out_long, "CASE_VAL"), atx, [t for t in said_l.lines + said_g.lines if "index" in t]))
# exactly 80 characters is within the limit
with arcpy.da.UpdateCursor(fc_long, ["LONGNAME"]) as cur:
    for (n_,) in cur:
        cur.updateRow([EIGHTY if n_ == EIGHTY else "A"])
said_e = _Said()
out_80 = os.path.join(tmp, "stats_eighty.dbf")
ws.run_weighted_stats(fc_long, ["HSI"], out_80, case_field="LONGNAME", messages=said_e)
check("dBASE, a case value of exactly 80 characters: indexed, value whole",
      width_of(out_80, "CASE_VAL") == 80 and indexed_columns(out_80) == ["CASE_VAL"]
      and sorted(r[0] for r in arcpy.da.SearchCursor(out_80, ["CASE_VAL"])) == ["A", EIGHTY]
      and os.path.isfile(os.path.join(tmp, "stats_eighty.CASE_VAL.atx"))
      and any("The column CASE_VAL has an attribute index" in t for t in said_e.lines),
      (width_of(out_80, "CASE_VAL"), [t for t in said_e.lines if "index" in t]))

# selection honored (layer with 2 selected features)
lyr = arcpy.management.MakeFeatureLayer(fc, "wtest_lyr").getOutput(0)
arcpy.management.SelectLayerByAttribute(
    lyr, "NEW_SELECTION", "HSI IN (90, 80)")
out3 = os.path.join(gdb, "stats_sel")
ws.run_weighted_stats(lyr, ["HSI"], out3, case_field=None, messages=None)
got = [r for r in arcpy.da.SearchCursor(out3, ["N", "MEAN"])]
check("selection honored", got[0][0] == 2 and close(got[0][1], 85.0, 1e-9))

# polylines: length weighting
fcl = os.path.join(gdb, "lines")
arcpy.management.CreateFeatureclass(gdb, "lines", "POLYLINE",
                                    spatial_reference=sr)
arcpy.management.AddField(fcl, "VAL", "DOUBLE")
with arcpy.da.InsertCursor(fcl, ["SHAPE@", "VAL"]) as cur:
    cur.insertRow((arcpy.Polyline(arcpy.Array(
        [arcpy.Point(400000, 3800000), arcpy.Point(409000, 3800000)]), sr),
        10.0))
    cur.insertRow((arcpy.Polyline(arcpy.Array(
        [arcpy.Point(400000, 3801000), arcpy.Point(401000, 3801000)]), sr),
        90.0))
with arcpy.da.SearchCursor(fcl, ["SHAPE@", "VAL"]) as cur:
    ldata = [(shp.getLength("GEODESIC", "METERS"), v) for shp, v in cur]
out4 = os.path.join(gdb, "stats_lines")
ws.run_weighted_stats(fcl, ["VAL"], out4, case_field=None, messages=None)
lv = np.array([d[1] for d in ldata])
lw = np.array([d[0] for d in ldata])
lexp = ws.weighted_summary(lv, lw)
got = [r for r in arcpy.da.SearchCursor(out4, ["MEAN", "W_MEAN"])]
check("lines: MEAN 50", close(got[0][0], 50.0, 1e-9))
check("lines: W_MEAN length-weighted", close(got[0][1], lexp["w_mean"],
                                             1e-9))
check("lines: long poor line dominates", got[0][1] < 25,
      "W_MEAN {}".format(got[0][1]))

# folder output -> .dbf appended
out5 = os.path.join(tmp, "folder_stats")
res = ws.run_weighted_stats(fc, ["HSI"], out5, case_field=None,
                            messages=None)
check("folder output gains .dbf", res.lower().endswith(".dbf")
      and arcpy.Exists(res))

# points rejected
fcp = os.path.join(gdb, "pts")
arcpy.management.CreateFeatureclass(gdb, "pts", "POINT",
                                    spatial_reference=sr)
try:
    ws.run_weighted_stats(fcp, ["OBJECTID"], os.path.join(gdb, "x"),
                          case_field=None, messages=None)
    check("points rejected", False, "no error raised")
except ValueError as e:
    check("points rejected", "POLYLINE or POLYGON" in str(e))

# metadata stamped
md = arcpy.metadata.Metadata(out1)
check("metadata stamped", "Weighted Summary Statistics" in (md.title or "")
      and "ecologically correct" in (md.description or ""))

# .pyt registration: import the toolbox and check the tool exists
pyt = os.path.join(os.path.dirname(HERE), "WildlifeTools", "Toolboxes",
                   "JennessEnterprisesTools.pyt")
arcpy.ImportToolbox(pyt)
check("pyt tool registered", hasattr(arcpy.jenness,
                                     "WeightedSummaryStatistics"))

# full GP-level run through the .pyt
out6 = os.path.join(gdb, "stats_gp")
arcpy.jenness.WeightedSummaryStatistics(fc, "HSI", "CLASS", out6)
got = {r[0]: r[1] for r in arcpy.da.SearchCursor(out6,
                                                 ["CASE_VAL", "W_MEAN"])}
check("gp-level run matches engine",
      close(got["A"], expA["w_mean"], 1e-9))

print("\n{} passed, {} failed".format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
