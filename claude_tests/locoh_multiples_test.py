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

"""LoCoH (locoh.py), version 1.121.84: multiples of the automatic length and
radius, the faster count of the points each isopleth encloses, the points that
no isopleth encloses, and what the outputs' metadata says of each individual.

- A multiple of the automatic value gives exactly what the same length, typed
  in, gives: for a whole layer, and for each individual from its own value.
- The count by halving is the count made one isopleth at a time, on sets with
  and without repeated locations.
- A place used more often than k is left out of every isopleth by the Standard
  method; the messages and the metadata say how many points and what share the
  widest isopleth holds.
- The method boxes of the toolbox keep their old choices and their defaults
  (from a COPY of the toolbox, never the source).

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B locoh_multiples_test.py
"""
import os
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, TOOLBOXES)
import arcpy  # noqa: E402
from arcpy import metadata as md  # noqa: E402
import locoh  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="locoh_mult_")
gdb = arcpy.management.CreateFileGDB(work, "t.gdb").getOutput(0)
rng = np.random.default_rng(20261130)
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("PASS", name, detail)
    else:
        failed += 1
        print("FAIL", name, detail)


class Msgs(object):
    def __init__(self):
        self.info, self.warn = [], []

    def addMessage(self, t):
        self.info.append(t)

    def addWarningMessage(self, t):
        self.warn.append(t)

    def addErrorMessage(self, t):
        self.warn.append(t)


utm = arcpy.SpatialReference(26912)
wgs = arcpy.SpatialReference(4326)

# Three animals. "Roost" has one place used 30 times, far from its other points.
ROOST_PLACE = np.array([[410000.0, 4010000.0]])
ANIMALS = {
    "Ada": rng.normal(0, 300, (70, 2)) + [400000, 4000000],
    "Bo": rng.normal(0, 600, (50, 2)) + [404000, 4002000],
    "Roost": np.vstack([rng.normal(0, 250, (40, 2)) + [408000, 4008000],
                        np.repeat(ROOST_PLACE, 30, axis=0)]),
}


def make_points(name, sr, labels, to_degrees=False):
    fc = arcpy.management.CreateFeatureclass(gdb, name, "POINT", spatial_reference=sr).getOutput(0)
    arcpy.management.AddField(fc, "Animal", "TEXT", field_length=20)
    with arcpy.da.InsertCursor(fc, ["SHAPE@XY", "Animal"]) as cur:
        for label in labels:
            for x, y in ANIMALS[label]:
                if to_degrees:
                    x, y = -111.5 + (x - 400000.0) / 90000.0, 35.2 + (y - 4000000.0) / 111000.0
                cur.insertRow(((float(x), float(y)), label))
    return fc


def table(fc, extra):
    names = [f.name for f in arcpy.ListFields(fc)]
    fields = ["SHAPE@AREA", "Area", "Point_Count", "Point_Proportion", extra, "Pts_per_SqKm"]
    rows = []
    with arcpy.da.SearchCursor(fc, (["Animal"] if "Animal" in names else []) + fields) as cur:
        for row in cur:
            rows.append(tuple(row))
    return rows


def same_rows(mine, alone):
    if len(mine) != len(alone):
        return False, "%d rows against %d" % (len(mine), len(alone))
    for i, (a, b) in enumerate(zip(mine, alone)):
        if not all((x == y) if isinstance(x, str)
                   else abs(float(x) - float(y)) <= 1e-9 * max(1.0, abs(float(x)), abs(float(y)))
                   for x, y in zip(a, b)):
            return False, "row %d: %s against %s" % (i, a, b)
    return True, "%d rows" % len(mine)


both = make_points("both", utm, ["Ada", "Bo"])
alone = {label: make_points("only_" + label, utm, [label]) for label in ANIMALS}
a1 = {}
r1 = {}
for label in ("Ada", "Bo"):
    xy = locoh.read_points(alone[label])[0]
    a1[label] = locoh._max_pairwise_distance_m(xy, False, 1.0)
    r1[label] = locoh._max_nearest_neighbor_distance_m(xy, False, 1.0) / 2.0

# ---------------------------------------------------------------------------
# a multiple of the automatic value = that length typed in
# ---------------------------------------------------------------------------
for mult in (0.25, 2.0):
    # one layer
    out_m, out_t = os.path.join(gdb, "a_mult"), os.path.join(gdb, "a_typed")
    m = Msgs()
    locoh.run_locoh_adaptive(alone["Ada"], None, 1.0, "Meters", out_m, None, m, a_multiple=mult)
    locoh.run_locoh_adaptive(alone["Ada"], a1["Ada"] * mult, 1.0, "Meters", out_t, None, Msgs())
    ok, detail = same_rows(table(out_m, "Adaptive_Cumulative_Dist"), table(out_t, "Adaptive_Cumulative_Dist"))
    check("adaptive, %g x: one layer gives what that length typed in gives" % mult, ok, detail)
    check("adaptive, %g x: the messages give the distance, the multiple and a" % mult,
          any("a = %g x that = " % mult in line for line in m.info), str([x for x in m.info if " a = " in x]))
    text = md.Metadata(out_m).description or ""
    check("adaptive, %g x: the metadata names the multiple" % mult,
          "set automatically to %g times the maximum distance between any pair of points" % mult in text,
          text[:420])

    # each individual from its own distance
    out_g = os.path.join(gdb, "a_group")
    m = Msgs()
    locoh.run_locoh_adaptive(both, None, 1.0, "Meters", out_g, None, m, individual_field="Animal",
                             a_multiple=mult)
    rows = table(out_g, "Adaptive_Cumulative_Dist")
    for label in ("Ada", "Bo"):
        locoh.run_locoh_adaptive(alone[label], a1[label] * mult, 1.0, "Meters", out_t, None, Msgs())
        ok, detail = same_rows([r[1:] for r in rows if r[0] == label], table(out_t, "Adaptive_Cumulative_Dist"))
        check("adaptive, %g x: %s is analysed with %g x its OWN distance" % (mult, label, mult), ok, detail)
        check("adaptive, %g x: the line of %s gives its a and what it is a multiple of" % (mult, label),
              any('"%s"' % label in line and "a = {:,.2f} m ({:g} x {:,.2f} m)".format(
                  a1[label] * mult, mult, a1[label]) in line for line in m.info),
              str([x for x in m.info if label in x]))
    text = md.Metadata(out_g).description or ""
    check("adaptive, %g x: the metadata of the run for each individual names the multiple" % mult,
          "for each individual, to %g times the maximum distance between any pair" % mult in text, text[:500])

for mult in (0.5, 3.0):
    out_m, out_t = os.path.join(gdb, "r_mult"), os.path.join(gdb, "r_typed")
    m = Msgs()
    locoh.run_locoh_fixed_sphere(alone["Ada"], None, 1.0, "Meters", out_m, None, m, r_multiple=mult)
    locoh.run_locoh_fixed_sphere(alone["Ada"], r1["Ada"] * mult, 1.0, "Meters", out_t, None, Msgs())
    ok, detail = same_rows(table(out_m, "Sphere_Point_Count"), table(out_t, "Sphere_Point_Count"))
    check("fixed sphere, %g x: one layer gives what that radius typed in gives" % mult, ok, detail)
    check("fixed sphere, %g x: the messages give the distance, the multiple and r" % mult,
          any("radius r = %g x half of that = " % mult in line for line in m.info))
    text = md.Metadata(out_m).description or ""
    check("fixed sphere, %g x: the metadata names the multiple" % mult,
          "set automatically to %g times half the maximum nearest-neighbour distance" % mult in text, text[:420])
    out_g = os.path.join(gdb, "r_group")
    m = Msgs()
    locoh.run_locoh_fixed_sphere(both, None, 1.0, "Meters", out_g, None, m, individual_field="Animal",
                                 r_multiple=mult)
    rows = table(out_g, "Sphere_Point_Count")
    for label in ("Ada", "Bo"):
        locoh.run_locoh_fixed_sphere(alone[label], r1[label] * mult, 1.0, "Meters", out_t, None, Msgs())
        ok, detail = same_rows([r[1:] for r in rows if r[0] == label], table(out_t, "Sphere_Point_Count"))
        check("fixed sphere, %g x: %s is analysed with %g x its OWN radius" % (mult, label, mult), ok, detail)

# a multiple of 1 is the tool as it was: the same rows, the same words
out_1, out_0 = os.path.join(gdb, "a_one"), os.path.join(gdb, "a_none")
m1, m0 = Msgs(), Msgs()
locoh.run_locoh_adaptive(both, None, 1.0, "Meters", out_1, None, m1, individual_field="Animal", a_multiple=1.0)
locoh.run_locoh_adaptive(both, None, 1.0, "Meters", out_0, None, m0, individual_field="Animal")
check("a multiple of 1 changes neither the rows nor the messages",
      same_rows(table(out_1, "Adaptive_Cumulative_Dist"), table(out_0, "Adaptive_Cumulative_Dist"))[0]
      and [x for x in m1.info if "Writing" not in x and "layer file" not in x]
      == [x for x in m0.info if "Writing" not in x and "layer file" not in x])
check("with a multiple of 1 the metadata keeps its old words",
      "to the maximum distance between any pair of that individual's points" in (md.Metadata(out_1).description or ""))
try:
    locoh.run_locoh_adaptive(alone["Ada"], None, 1.0, "Meters", out_1, None, Msgs(), a_multiple=-2.0)
    check("a multiple below zero stops the tool", False)
except arcpy.ExecuteError as e:
    check("a multiple below zero stops the tool", "greater than zero" in str(e), str(e))
locoh.run_locoh_adaptive(alone["Ada"], 900.0, 1.0, "Meters", out_1, None, Msgs(), a_multiple=0.25)
locoh.run_locoh_adaptive(alone["Ada"], 900.0, 1.0, "Meters", out_0, None, Msgs())
check("adaptive: a typed length is used as typed, whatever the multiple",
      same_rows(table(out_1, "Adaptive_Cumulative_Dist"), table(out_0, "Adaptive_Cumulative_Dist"))[0]
      and "specified as 900.00 Meters" in (md.Metadata(out_1).description or ""))

# ---------------------------------------------------------------------------
# the count by halving = the count made one isopleth at a time
# ---------------------------------------------------------------------------
for label, sr, geo in (("Ada", utm, False), ("Bo", utm, False), ("Roost", utm, False), ("Roost", wgs, True)):
    fc = alone[label] if not geo else make_points("geo_" + label, wgs, [label], to_degrees=True)
    xy, sr_read, is_geo = locoh.read_points(fc)
    for what, hulls in (
            ("k = 5", locoh.build_local_hulls(xy, 5, sr_read, is_geo)[0]),
            ("a = a1 / 4", locoh.build_adaptive_hulls(
                xy, sr_read, is_geo, None if is_geo else 1.0,
                locoh._max_pairwise_distance_m(xy, is_geo, None if is_geo else 1.0) / 4.0)[0]),
            ("r = r1", locoh.build_fixed_sphere_hulls(
                xy, sr_read, is_geo, None if is_geo else 1.0,
                locoh._max_nearest_neighbor_distance_m(xy, is_geo, None if is_geo else 1.0) / 2.0)[0])):
        cum = locoh.cumulative_unions(hulls)
        fast = locoh.cumulative_point_counts(cum, xy, sr_read)
        slow = locoh.cumulative_point_counts_one_by_one(cum, xy, sr_read)
        check("counts by halving are the counts one by one: %s%s, %s" % (label, " in degrees" if geo else "", what),
              bool(np.array_equal(fast, slow)), "%d isopleths, %d of %d points enclosed" % (
                  len(cum), int(fast[-1]), len(xy)))

# ---------------------------------------------------------------------------
# a place used more often than k: in no isopleth, and the tool says so
# ---------------------------------------------------------------------------
out_r = os.path.join(gdb, "roost_k")
m = Msgs()
locoh.run_locoh_standard(alone["Roost"], 10, out_r, None, m)
rows = table(out_r, "Area")
check("standard, k = 10: the 30 points of the repeated place have no hull",
      any("30 hull(s) were degenerate" in w for w in m.warn), str(m.warn))
check("standard, k = 10: the widest isopleth holds the other 40 points, not all 70",
      max(r[2] for r in rows) == 40 and abs(max(r[3] for r in rows) - 40 / 70.0) < 1e-12)
check("standard, k = 10: a warning counts the points in no isopleth and gives the share enclosed",
      any("30 of the 70 points are in no isopleth" in w and "57.1% of the points" in w for w in m.warn),
      str(m.warn))
text = md.Metadata(out_r).description or ""
check("standard, k = 10: the metadata says the same",
      "30 hulls were degenerate" in text and "30 points are in no isopleth" in text
      and "57.1% of the points" in text, text[-260:])
# The repeated place is 2.8 km from the other points, farther than the automatic
# a can reach with 29 companions at distance zero: the "focal point and its two
# nearest neighbours" of Getz et al. (2007) are then three points at ONE place,
# and the Adaptive method leaves them out as well.
out_a = os.path.join(gdb, "roost_a")
m = Msgs()
locoh.run_locoh_adaptive(alone["Roost"], None, 1.0, "Meters", out_a, None, m)
check("adaptive, automatic a: a repeated place far from every other point is left out here too, and said so",
      max(r[2] for r in table(out_a, "Adaptive_Cumulative_Dist")) == 40
      and any("30 of the 70 points are in no isopleth" in w for w in m.warn), str(m.warn))
out_a = os.path.join(gdb, "ada_a")
m = Msgs()
locoh.run_locoh_adaptive(alone["Ada"], None, 1.0, "Meters", out_a, None, m)
check("adaptive, automatic a, no repeated place: every point is enclosed and nothing is warned of",
      max(r[2] for r in table(out_a, "Adaptive_Cumulative_Dist")) == 70 and not m.warn, str(m.warn))
check("with nothing left out the metadata of one layer has no added sentence",
      "degenerate" not in (md.Metadata(out_a).description or "")
      and "<p>" not in (md.Metadata(out_a).description or ""))

# One point outside, one hull left out: said in the singular.
m = Msgs()
facts = locoh._analysis_facts(1325, 1324, np.array([10, 700, 1324]), m)
check("one point in no isopleth is said in the singular",
      m.warn == ["1 of the 1,325 points is in no isopleth: its hull was degenerate (repeated or collinear "
                 "locations) and no other hull reaches it. The widest isopleth holds 99.9% of the points."],
      str(m.warn))
check("and so it is in the metadata",
      locoh._facts_text(facts) == ", 1 hull was degenerate (repeated or collinear locations) and left out, "
      "1 point is in no isopleth (the widest isopleth holds 99.9% of the points)", locoh._facts_text(facts))

# Three fixes at ONE latitude, apart from the rest (GPS coordinates come in
# steps, and three barn owls of Jeff's run of 2026-11-30 each had such a
# group): their hull is a line. They are not at one location, so they are not
# repeated points. Left where they are, their hulls are left out. With the
# offset chosen, the points of such hulls are offset too and the hulls built
# again (Jeff, 2026-11-30: only those points; adehabitat does not do this).
LINE = np.array([[405000.0, 4005000.0], [405012.0, 4005000.0], [405031.0, 4005000.0]])
ANIMALS["Row"] = np.vstack([rng.normal(0, 200, (40, 2)) + [400000, 4000000], LINE])
row_fc = make_points("row_pts", utm, ["Row"])
out_row = os.path.join(gdb, "row_r")
out_row2, out_row3 = os.path.join(gdb, "row_r2"), os.path.join(gdb, "row_r3")
m = Msgs()
locoh.run_locoh_fixed_sphere(row_fc, None, 1.0, "Meters", out_row, None, m)
check("fixed sphere, points left where they are: three fixes in one line have no hull, and it is said",
      any("3 hull(s) were degenerate" in w for w in m.warn)
      and any("3 of the 43 points are in no isopleth" in w for w in m.warn)
      and max(r[2] for r in table(out_row, "Sphere_Point_Count")) == 40, str(m.warn))
m = Msgs()
locoh.run_locoh_fixed_sphere(row_fc, None, 1.0, "Meters", out_row, None, m, offset_m=1.0, offset_text="1 Meters")
rows_row = table(out_row, "Sphere_Point_Count")
check("fixed sphere, offset chosen: every one of the 43 points is in an isopleth, and nothing is warned of",
      max(r[2] for r in rows_row) == 43 and len(rows_row) == 43 and not m.warn, str(m.warn))
check("the messages say no point was at a repeated location, and that the three in a line were offset",
      any("Offset 0 point(s) at a location that an earlier point already had" in line for line in m.info)
      and any("3 hull(s) came out as a line" in line and "offset those 3 point(s) in the same way" in line
              for line in m.info), str([x for x in m.info if "ffset" in x]))
text = md.Metadata(out_row).description or ""
check("the metadata says so, and that adehabitat does not do this but that it serves the same purpose",
      "(0 point(s) in all), as the adehabitat package for R does with duplicated points (Calenge 2006" in text
      and "The points of each hull that still had no area, because they lay exactly in one line, were offset "
          "in the same way (3 point(s) in all); adehabitat does not do this, but it serves the same purpose."
      in text and "The input points themselves were not changed." in text, text[-520:])
row_xy = locoh.read_points(row_fc)[0]
in_line = [int(j) for j in range(len(row_xy)) if any(np.all(row_xy[j] == p) for p in LINE)]
shifted, n_shift = locoh.offset_points_in_a_line(row_xy, row_xy, [np.array(in_line)], False, 1.0, 1.0, 7)
gone = np.hypot(shifted[:, 0] - row_xy[:, 0], shifted[:, 1] - row_xy[:, 1])
check("only the points of the hull that is a line are moved, each no farther than the distance given",
      n_shift == 3 and sorted(np.nonzero(gone)[0].tolist()) == sorted(in_line) and float(gone.max()) <= 1.0,
      "%s, %.3f m" % (np.nonzero(gone)[0].tolist(), float(gone.max())))
again, n_again = locoh.offset_points_in_a_line(row_xy, shifted, [np.array(in_line)], False, 1.0, 1.0, 8)
check("a point that was already moved is not moved a second time",
      n_again == 0 and bool(np.array_equal(again, shifted)))
locoh.run_locoh_fixed_sphere(row_fc, None, 1.0, "Meters", out_row2, None, Msgs(), offset_m=1.0, offset_text="1 Meters")
check("a second run gives the same rows here too", same_rows(rows_row, table(out_row2, "Sphere_Point_Count"))[0])
with_row = make_points("with_row", utm, ["Ada", "Row"])
m = Msgs()
locoh.run_locoh_fixed_sphere(with_row, None, 1.0, "Meters", out_row2, None, m, individual_field="Animal",
                             offset_m=1.0, offset_text="1 Meters")
rows_wr = table(out_row2, "Sphere_Point_Count")
ok, detail = same_rows([r[1:] for r in rows_wr if r[0] == "Row"], rows_row)
check("with another animal in the layer, Row is offset and analysed exactly as it is alone", ok, detail)
check("its line of the messages counts the points in a line that were offset, and the list in the metadata too",
      any('"Row"' in line and "0 repeated point(s) offset, 3 point(s) in a line offset." in line for line in m.info)
      and "<li>Row: 43 points, r = " in (md.Metadata(out_row2).description or "")
      and "43 isopleths, 0 repeated point(s) offset, 3 point(s) in a line offset</li>" in (
          md.Metadata(out_row2).description or ""), str([x for x in m.info if '"Row"' in x]))
check("an animal with no such hull has no such words in its line",
      any('"Ada"' in line and line.rstrip().endswith("0 repeated point(s) offset.") for line in m.info),
      str([x for x in m.info if '"Ada"' in x]))
for name, run, extra in (
        ("standard, k = 3", lambda out, **kw: locoh.run_locoh_standard(row_fc, 3, out, None, Msgs(), **kw), "Area"),
        ("adaptive, a = 60 m", lambda out, **kw: locoh.run_locoh_adaptive(
            row_fc, 60.0, 1.0, "Meters", out, None, Msgs(), **kw), "Adaptive_Cumulative_Dist")):
    run(out_row3)
    run(out_row2, offset_m=1.0, offset_text="1 Meters")
    check("%s: the three fixes in a line are outside every isopleth as they are, and inside one with the offset" % name,
          max(r[2] for r in table(out_row3, extra)) == 40 and max(r[2] for r in table(out_row2, extra)) == 43,
          "%d as they are, %d with the offset" % (max(r[2] for r in table(out_row3, extra)),
                                                 max(r[2] for r in table(out_row2, extra))))

# An outlier is another matter (the help pages say so): a point 58 km from the
# rest has a hull whatever the parameter, because every hull takes in at least
# its own point and that point's two nearest neighbours. It is in the widest
# isopleth with the points left where they are, and the offset changes nothing.
ANIMALS["Far"] = np.vstack([rng.normal(0, 200, (40, 2)) + [400000, 4000000], [[450000.0, 4030000.0]]])
far_fc = make_points("far_pts", utm, ["Far"])
out_far = os.path.join(gdb, "far_out")
for name, run, extra in (
        ("standard, k = 5", lambda **kw: locoh.run_locoh_standard(far_fc, 5, out_far, None, Msgs(), **kw), "Area"),
        ("adaptive, a = 100 m", lambda **kw: locoh.run_locoh_adaptive(
            far_fc, 100.0, 1.0, "Meters", out_far, None, Msgs(), **kw), "Adaptive_Cumulative_Dist"),
        ("fixed sphere, r = 50 m", lambda **kw: locoh.run_locoh_fixed_sphere(
            far_fc, 50.0, 1.0, "Meters", out_far, None, Msgs(), **kw), "Sphere_Point_Count")):
    run()
    as_they_are = table(out_far, extra)
    run(offset_m=1.0, offset_text="1 Meters")
    check("%s: a point 58 km from the rest is in the widest isopleth, and the offset changes nothing" % name,
          max(r[2] for r in as_they_are) == 41 and len(as_they_are) == 41
          and same_rows(as_they_are, table(out_far, extra))[0],
          "%d rows, widest holds %d" % (len(as_they_are), max(r[2] for r in as_they_are)))

# ---------------------------------------------------------------------------
# the metadata of a run for each individual
# ---------------------------------------------------------------------------
three = make_points("three", utm, ["Ada", "Bo", "Roost"])
out_3 = os.path.join(gdb, "three_k")
m = Msgs()
locoh.run_locoh_standard(three, 10, out_3, None, m, individual_field="Animal")
meta = md.Metadata(out_3)
text = meta.description or ""
check("a warning names the individual whose points are left out",
      any(w.startswith('"Roost": 30 of the 70 points are in no isopleth') for w in m.warn), str(m.warn))
check("the description lists every individual with its points, its k and its isopleths",
      "<li>Ada: 70 points, k = 10, 70 isopleths</li>" in text
      and "<li>Bo: 50 points, k = 10, 50 isopleths</li>" in text, text[-520:])
check("the line of an individual says what was left out",
      "<li>Roost: 70 points, k = 10, 40 isopleths, 30 hulls were degenerate" in text
      and "30 points are in no isopleth (the widest isopleth holds 57.1% of the points)</li>" in text)
check("the credits name the tool's author and the method's source",
      "Jeff Jenness" in (meta.credits or "") and locoh.GETZ_WILMERS_DOI in (meta.credits or ""),
      str(meta.credits))
out_3a = os.path.join(gdb, "three_a")
locoh.run_locoh_adaptive(three, None, 0.3048, "Feet", out_3a, None, Msgs(), individual_field="Animal",
                         a_multiple=0.5)
meta = md.Metadata(out_3a)
text = meta.description or ""
check("adaptive: each individual's line gives its own a in the reporting unit",
      all("<li>{}: {:,} points, a = {:,.2f} Feet, ".format(
          label, len(ANIMALS[label]), 0.5 * a1[label] / 0.3048) in text for label in ("Ada", "Bo")),
      text[-420:])
check("adaptive: the credits cite both papers",
      locoh.GETZ_2007_DOI in (meta.credits or "") and locoh.GETZ_WILMERS_DOI in (meta.credits or ""))

# ---------------------------------------------------------------------------
# Standard: k from the number of points
# ---------------------------------------------------------------------------
check("k from the number of points: the nearest whole number, never below 3, never above n",
      [locoh.k_from_points(1067, 1.0), locoh.k_from_points(1067, 0.5), locoh.k_from_points(1067, 2.0 / 3.0),
       locoh.k_from_points(4, 1.0), locoh.k_from_points(9, 0.5), locoh.k_from_points(3, 1.0),
       locoh.k_from_points(2, 1.0)] == [33, 16, 22, 3, 3, 3, 3])
out_k, out_t = os.path.join(gdb, "k_rule"), os.path.join(gdb, "k_typed")
for mult, word, k_ada, k_bo in ((1.0, "the square root", 8, 7), (0.5, "half the square root", 4, 4),
                                (2.0 / 3.0, "two thirds of the square root", 6, 5)):
    m = Msgs()
    locoh.run_locoh_standard(alone["Ada"], 999, out_k, None, m, k_multiple=mult)
    locoh.run_locoh_standard(alone["Ada"], k_ada, out_t, None, Msgs())
    ok, detail = same_rows(table(out_k, "Area"), table(out_t, "Area"))
    check("standard, %s: one layer gets k = %d, whatever number is in the k box" % (word, k_ada), ok, detail)
    check("standard, %s: the messages give k and the rule" % word,
          any("k = %d (%s of the number of points, 70)." % (k_ada, word) in line for line in m.info),
          str(m.info[:3]))
    text = md.Metadata(out_k).description or ""
    check("standard, %s: the metadata gives k and the rule" % word,
          "Number of nearest neighbours (k): %d, set automatically to %s of the number of points (each local "
          "hull is built from a focal point and its %d nearest neighbours)" % (k_ada, word, k_ada - 1) in text,
          text[:520])
    m = Msgs()
    locoh.run_locoh_standard(both, 999, out_k, None, m, individual_field="Animal", k_multiple=mult)
    rows = table(out_k, "Area")
    for label, kk in (("Ada", k_ada), ("Bo", k_bo)):
        locoh.run_locoh_standard(alone[label], kk, out_t, None, Msgs())
        ok, detail = same_rows([r[1:] for r in rows if r[0] == label], table(out_t, "Area"))
        check("standard, %s: %s gets its own k = %d from its own %d points" % (
            word, label, kk, len(ANIMALS[label])), ok, detail)
        check("standard, %s: the line of %s gives its k" % (word, label),
              any('"%s"' % label in line and ", k = %d." % kk in line for line in m.info),
              str([x for x in m.info if label in x]))
    text = md.Metadata(out_k).description or ""
    span = str(k_ada) if k_ada == k_bo else "%d to %d" % (min(k_ada, k_bo), max(k_ada, k_bo))
    check("standard, %s: the metadata of the run for each individual gives the rule and the range of k" % word,
          "for each individual, to %s of the number of that individual's points (k = %s;" % (word, span) in text
          and "<li>Ada: 70 points, k = %d, " % k_ada in text and "<li>Bo: 50 points, k = %d, " % k_bo in text,
          text[:640])
locoh.run_locoh_standard(alone["Ada"], 10, out_k, None, Msgs())
check("standard, k given as a number: the metadata keeps its old words",
      "Number of nearest neighbours (k): 10 (each local hull is built from a focal point and its 9 nearest "
      "neighbours). 70 points were used" in (md.Metadata(out_k).description or ""))
try:
    locoh.run_locoh_standard(alone["Ada"], 10, out_k, None, Msgs(), k_multiple=-1.0)
    check("standard: a multiple below zero stops the tool", False)
except arcpy.ExecuteError as e:
    check("standard: a multiple below zero stops the tool", "greater than zero" in str(e), str(e))

# ---------------------------------------------------------------------------
# points at the same location: the offset
# ---------------------------------------------------------------------------
# The offset of a point comes from the point itself. THE SAME TABLE is in
# claude_tests/LocohExplorerTest, where the Parameter Explorer's own
# arithmetic (LocohOffsets.cs) must give these values: the tools and the
# Explorer move a point to the same spot (Jeff, 2026-11-30).
check("the stirring of 64 bits",
      (locoh._mix64(0), locoh._mix64(1), locoh._mix64(0xFFFFFFFFFFFFFFFF))
      == (0xe220a8397b1dcdaf, 0x910a2dec89025cc1, 0xe4d971771b652c20))
OFFSET_TABLE = [
    ((-122.224383, 38.219367, 1, 0, True, None, 1.0), (-122.22438111138652, 38.2193703449568)),
    ((-122.224383, 38.219367, 2, 0, True, None, 1.0), (-122.22438301633788, 38.21937463630967)),
    ((-122.224383, 38.219367, 0, 1, True, None, 2.5), (-122.22438772933437, 38.21934652422939)),
    ((405000.0, 4005000.0, 1, 0, False, 1.0, 1.0), (404999.97269059875, 4005000.8944090423)),
    ((405000.0, 4005000.0, 37, 0, False, 0.3048, 3.0), (405005.4993049077, 4005004.1380627677)),
    ((0.0, -0.0, 0, 3, False, 1.0, 1.0), (0.2038132431874577, -0.26427902220462823)),
]
check("a point is offset to the spot written down for it (the table the Explorer is held to)",
      all(locoh.offset_of(*args) == want for args, want in OFFSET_TABLE),
      str([locoh.offset_of(*args) for args, want in OFFSET_TABLE if locoh.offset_of(*args) != want]))
mixed = np.array([[10.0, 10.0], [500.0, 700.0], [500.0, 700.0], [20.0, 20.0], [500.0, 700.0], [30.0, 30.0],
                  [500.0, 700.0], [40.0, 40.0], [500.0, 700.0]])
one_order = locoh.offset_repeated_points(mixed, False, 1.0, 2.0)[0]
other_order = locoh.offset_repeated_points(mixed[[8, 3, 6, 0, 1, 7, 4, 2, 5]], False, 1.0, 2.0)[0]
check("read in another order, the same points end up at the same spots",
      {tuple(p) for p in one_order} == {tuple(p) for p in other_order} and len({tuple(p) for p in one_order}) == 9)
roost_xy = locoh.read_points(alone["Roost"])[0]
moved_xy, n_moved = locoh.offset_repeated_points(roost_xy, False, 1.0, 2.0)
at_place = np.all(roost_xy == ROOST_PLACE[0], axis=1)
check("the offset moves 29 of the 30 points at the repeated place: the first stays",
      n_moved == 29 and int(np.sum(np.any(moved_xy != roost_xy, axis=1))) == 29
      and bool(np.all(moved_xy[np.argmax(at_place)] == ROOST_PLACE[0])), str(n_moved))
check("no other point is moved", bool(np.array_equal(moved_xy[~at_place], roost_xy[~at_place])))
far = np.hypot(moved_xy[at_place, 0] - ROOST_PLACE[0, 0], moved_xy[at_place, 1] - ROOST_PLACE[0, 1])
check("no point is moved farther than the distance given, and none is left on another",
      float(far.max()) <= 2.0 and len({tuple(p) for p in moved_xy}) == 70, "%.3f m" % float(far.max()))
again = locoh.offset_repeated_points(roost_xy, False, 1.0, 2.0)[0]
check("the same points are offset the same way every time", bool(np.array_equal(moved_xy, again)))
check("with no repeated place nothing is moved",
      locoh.offset_repeated_points(locoh.read_points(alone["Ada"])[0], False, 1.0, 2.0)[1] == 0)
geo_roost = make_points("geo_roost2", wgs, ["Roost"], to_degrees=True)
geo_xy = locoh.read_points(geo_roost)[0]
geo_moved, geo_n = locoh.offset_repeated_points(geo_xy, True, None, 2.0)
changed = np.any(geo_moved != geo_xy, axis=1)
import wildlife_geom as wg  # noqa: E402
gap = wg.haversine_distance(geo_xy[changed, 1], geo_xy[changed, 0], geo_moved[changed, 1], geo_moved[changed, 0])
check("in degrees the offset is still no more than the distance in meters",
      geo_n == 29 and float(np.max(gap)) <= 2.0 * 1.001 and float(np.max(gap)) > 0.2, "%.3f m" % float(np.max(gap)))

out_o, out_p = os.path.join(gdb, "roost_off"), os.path.join(gdb, "roost_off2")
before = sorted(tuple(r[0]) for r in arcpy.da.SearchCursor(alone["Roost"], ["SHAPE@XY"]))
m = Msgs()
locoh.run_locoh_standard(alone["Roost"], 10, out_o, None, m, offset_m=1.0, offset_text="1 Meters")
rows_o = table(out_o, "Area")
check("standard, k = 10, offset 1 m: every one of the 70 points is now in an isopleth, and nothing is warned of",
      max(r[2] for r in rows_o) == 70 and len(rows_o) == 70 and not m.warn, str(m.warn))
check("the messages count the points offset and say the input is not changed",
      any("Offset 29 point(s)" in line and "up to 1 Meters" in line and "not changed" in line for line in m.info),
      str(m.info[:3]))
check("the input points are where they were",
      sorted(tuple(r[0]) for r in arcpy.da.SearchCursor(alone["Roost"], ["SHAPE@XY"])) == before)
text = md.Metadata(out_o).description or ""
check("the metadata says what was offset, by how much, and whose treatment it is",
      "offset by up to 1 Meters in a random direction (29 point(s) in all)" in text
      and "adehabitat package for R" in text and "Calenge 2006" in text and locoh.ADEHABITAT_DOI in text
      and "The input points themselves were not changed" in text, text[-420:])
locoh.run_locoh_standard(alone["Roost"], 10, out_p, None, Msgs(), offset_m=1.0, offset_text="1 Meters")
check("a second run gives the same rows", same_rows(rows_o, table(out_p, "Area"))[0])
m = Msgs()
locoh.run_locoh_standard(three, 10, out_p, None, m, individual_field="Animal", offset_m=1.0,
                         offset_text="1 Meters")
rows_g = table(out_p, "Area")
ok, detail = same_rows([r[1:] for r in rows_g if r[0] == "Roost"], rows_o)
check("with the others in the layer, Roost is offset and analysed exactly as it is alone", ok, detail)
locoh.run_locoh_standard(alone["Ada"], 10, out_o, None, Msgs())
ok, detail = same_rows([r[1:] for r in rows_g if r[0] == "Ada"], table(out_o, "Area"))
check("an individual with no repeated place is analysed as it is without the offset", ok, detail)
check("each individual's line counts its points offset",
      any('"Roost"' in line and "29 repeated point(s) offset" in line for line in m.info)
      and any('"Ada"' in line and "0 repeated point(s) offset" in line for line in m.info),
      str([x for x in m.info if '"' in x]))
text = md.Metadata(out_p).description or ""
check("the list of individuals counts them too",
      "<li>Roost: 70 points, k = 10, 70 isopleths, 29 repeated point(s) offset</li>" in text
      and "(29 point(s) in all)" in text, text[-420:])
for name, run, extra in (
        ("adaptive", lambda out, **kw: locoh.run_locoh_adaptive(
            alone["Roost"], None, 1.0, "Meters", out, None, Msgs(), **kw), "Adaptive_Cumulative_Dist"),
        ("fixed sphere", lambda out, **kw: locoh.run_locoh_fixed_sphere(
            alone["Roost"], None, 1.0, "Meters", out, None, Msgs(), **kw), "Sphere_Point_Count")):
    run(out_o)
    run(out_p, offset_m=1.0, offset_text="1 Meters")
    check("%s: the offset puts every point of the repeated place in an isopleth" % name,
          max(r[2] for r in table(out_o, extra)) < 70 and max(r[2] for r in table(out_p, extra)) == 70,
          "%d without, %d with" % (max(r[2] for r in table(out_o, extra)), max(r[2] for r in table(out_p, extra))))

# A crowded place: 150 points at one location. Offset within a meter they lie
# centimeters apart and their hulls are centimeters across. With ArcGIS's usual
# tolerance (about 1 mm) the union of such hulls failed on a real owl; the
# offset points are therefore analysed on a grid and tolerance 100 times finer.
for code in (4326, 26912):
    base = arcpy.SpatialReference(code)
    fine = locoh._fine_sr(base)
    check("the finer spatial reference for %s: the same system, grid and tolerance 100 times finer" % base.name,
          fine.factoryCode == code and abs(fine.XYTolerance * 100.0 / base.XYTolerance - 1.0) < 1e-6
          and abs(fine.XYResolution * 100.0 / base.XYResolution - 1.0) < 1e-6,
          "%g, %g" % (fine.XYResolution, fine.XYTolerance))
ANIMALS["Crowd"] = np.vstack([rng.normal(0, 250, (40, 2)) + [408000, 4008000],
                              np.repeat(np.array([[408050.0, 4008020.0]]), 150, axis=0)])
for sr_c, deg in ((wgs, True), (utm, False)):
    crowd = make_points("crowd_deg" if deg else "crowd_m", sr_c, ["Crowd"], to_degrees=deg)
    m = Msgs()
    try:
        locoh.run_locoh_standard(crowd, 10, out_o, None, m, offset_m=1.0, offset_text="1 Meters")
        got = table(out_o, "Area")
        check("150 points at one place, offset 1 m, %s: the tool runs and every point is in an isopleth" % (
            "degrees" if deg else "meters"), max(r[2] for r in got) == 190 and len(got) == 190 and not m.warn,
            "%d rows, widest holds %d, smallest area %.4f; %s" % (
                len(got), max(r[2] for r in got), min(r[1] for r in got), m.warn))
    except Exception as e:                                               # noqa: BLE001
        check("150 points at one place, offset 1 m, %s: the tool runs and every point is in an isopleth" % (
            "degrees" if deg else "meters"), False, "%s: %s" % (type(e).__name__, str(e)[:200]))

# ---------------------------------------------------------------------------
# the method boxes, as the toolbox offers them (from a copy)
# ---------------------------------------------------------------------------
copy_dir = os.path.join(work, "Toolboxes")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
arcpy.ImportToolbox(os.path.join(copy_dir, "JennessEnterprisesTools.pyt"))
A_OLD = ["Maximum distance between any pair of points", "Specify a length"]
R_OLD = ["Automatic (half the maximum nearest-neighbor distance)", "Specify a radius"]
for tool, pname, old, default, wanted in (
        ("LoCoHAdaptive", "a_method", A_OLD, A_OLD[0],
         ["0.1 x the maximum distance between any pair of points",
          "0.25 x the maximum distance between any pair of points",
          "0.5 x the maximum distance between any pair of points",
          A_OLD[0],
          "2 x the maximum distance between any pair of points",
          A_OLD[1]]),
        ("LoCoHFixedSphere", "r_method", R_OLD, R_OLD[0],
         ["0.5 x the automatic radius",
          R_OLD[0],
          "1.5 x the automatic radius",
          "2 x the automatic radius (the maximum nearest-neighbor distance)",
          "3 x the automatic radius",
          R_OLD[1]])):
    params = {p.name: p for p in arcpy.GetParameterInfo(tool + "_jenness")}
    p = params[pname]
    choices = list(p.filter.list)
    check("%s: the method box keeps its old choices" % tool, all(o in choices for o in old), str(choices))
    check("%s: the default is what it was" % tool, p.value == default, str(p.value))
    check("%s: the choices run from the smallest value to the largest, then the typed one" % tool,
          choices == wanted, str(choices))
    names = [q.name for q in arcpy.GetParameterInfo(tool + "_jenness")]
    check("%s: the parameters it had are in the order they were, and the new ones come last" % tool,
          names[:2] == ["in_features", pname] and names[5:] == ["individual_field", "duplicates",
                                                                "offset_distance"], str(names))
    check("%s: points at the same location are left where they are unless asked, and the distance is 1 meter" % tool,
          params["duplicates"].value == "Leave them where they are"
          and list(params["duplicates"].filter.list) == [
              "Leave them where they are", "Offset each repeated point by a small random distance"]
          and str(params["offset_distance"].valueAsText) == "1 Meters",
          "%s | %s" % (params["duplicates"].value, params["offset_distance"].valueAsText))

# through the toolbox: a choice of the box reaches the engine as its multiple
tb_m, tb_t = os.path.join(gdb, "tb_mult"), os.path.join(gdb, "tb_typed")
arcpy.jenness.LoCoHAdaptive(alone["Ada"], "0.25 x the maximum distance between any pair of points", None, tb_m)
arcpy.jenness.LoCoHAdaptive(alone["Ada"], "Specify a length", "%r Meters" % (a1["Ada"] * 0.25), tb_t)
ok, detail = same_rows(table(tb_m, "Adaptive_Cumulative_Dist"), table(tb_t, "Adaptive_Cumulative_Dist"))
check("LoCoHAdaptive through the toolbox: '0.25 x ...' gives what a quarter of the distance, typed in, gives",
      ok, detail)
arcpy.jenness.LoCoHFixedSphere(alone["Ada"], "2 x the automatic radius (the maximum nearest-neighbor distance)",
                               None, tb_m)
# (Against the engine with the multiple, not against the radius typed in: at 2 x
# the radius IS the greatest nearest-neighbor distance, so one pair of points
# lies exactly on it, and a typed number that differs in its last digit counts
# that pair differently.)
locoh.run_locoh_fixed_sphere(alone["Ada"], None, 1.0, "Meters", tb_t, None, Msgs(), r_multiple=2.0)
ok, detail = same_rows(table(tb_m, "Sphere_Point_Count"), table(tb_t, "Sphere_Point_Count"))
check("LoCoHFixedSphere through the toolbox: '2 x ...' reaches the engine as the multiple 2", ok, detail)
arcpy.jenness.LoCoHFixedSphere(alone["Ada"], "Specify a radius", "%r Meters" % (r1["Ada"] * 1.5), tb_t)
arcpy.jenness.LoCoHFixedSphere(alone["Ada"], "1.5 x the automatic radius", None, tb_m)
ok, detail = same_rows(table(tb_m, "Sphere_Point_Count"), table(tb_t, "Sphere_Point_Count"))
check("LoCoHFixedSphere through the toolbox: '1.5 x ...' gives what that radius, typed in, gives", ok, detail)
arcpy.jenness.LoCoHAdaptive(alone["Ada"], A_OLD[0], None, tb_m)
locoh.run_locoh_adaptive(alone["Ada"], None, 1.0, "Meters", tb_t, None, Msgs())
ok, detail = same_rows(table(tb_m, "Adaptive_Cumulative_Dist"), table(tb_t, "Adaptive_Cumulative_Dist"))
check("LoCoHAdaptive through the toolbox: the old automatic choice is the tool as it was", ok, detail)

# Standard through the toolbox
OFFSET = "Offset each repeated point by a small random distance"
std = {p.name: p for p in arcpy.GetParameterInfo("LoCoHStandard_jenness")}
names = [q.name for q in arcpy.GetParameterInfo("LoCoHStandard_jenness")]
check("LoCoHStandard: the parameters it had are in the order they were, and the new ones come last",
      names == ["in_features", "k", "out_isopleths", "out_hulls", "individual_field", "k_method",
                "duplicates", "offset_distance"], str(names))
check("LoCoHStandard: k is the number entered unless a rule is chosen",
      std["k_method"].value == "Use the number entered for k" and list(std["k_method"].filter.list) == [
          "Use the number entered for k", "Half the square root of the number of points",
          "Two thirds of the square root of the number of points", "Square root of the number of points"],
      str(list(std["k_method"].filter.list)))
arcpy.jenness.LoCoHStandard(alone["Ada"], 8, tb_m)                       # as a script written before
locoh.run_locoh_standard(alone["Ada"], 8, tb_t, None, Msgs())
ok, detail = same_rows(table(tb_m, "Area"), table(tb_t, "Area"))
check("LoCoHStandard through the toolbox: a call with its three old arguments is the tool as it was", ok, detail)
arcpy.jenness.LoCoHStandard(alone["Ada"], 10, tb_m, None, None, "Square root of the number of points")
ok, detail = same_rows(table(tb_m, "Area"), table(tb_t, "Area"))         # the square root of 70 is 8
check("LoCoHStandard through the toolbox: 'Square root of the number of points' gives k = 8 for 70 points",
      ok, detail)
arcpy.jenness.LoCoHStandard(alone["Roost"], 10, tb_m, None, None, None, OFFSET, "2 Meters")
locoh.run_locoh_standard(alone["Roost"], 10, tb_t, None, Msgs(), offset_m=2.0, offset_text="2 Meters")
ok, detail = same_rows(table(tb_m, "Area"), table(tb_t, "Area"))
check("LoCoHStandard through the toolbox: the choice to offset, with 2 meters, reaches the engine", ok, detail)
check("LoCoHStandard through the toolbox: the metadata gives the distance in the unit it was entered in",
      "offset by up to 2 Meters in a random direction" in (md.Metadata(tb_m).description or ""))
arcpy.jenness.LoCoHStandard(alone["Roost"], 10, tb_m, None, None, None, OFFSET)
locoh.run_locoh_standard(alone["Roost"], 10, tb_t, None, Msgs(), offset_m=1.0, offset_text="1 Meters")
ok, detail = same_rows(table(tb_m, "Area"), table(tb_t, "Area"))
check("LoCoHStandard through the toolbox: with no distance given the offset is 1 meter", ok, detail)
arcpy.jenness.LoCoHAdaptive(alone["Roost"], A_OLD[0], None, tb_m, None, None, OFFSET, "3 Feet")
# (ArcGIS Pro's own factor for "Feet", which is not exactly 0.3048.)
foot = arcpy.LinearUnitConversionFactor("Feet", "Meters")
locoh.run_locoh_adaptive(alone["Roost"], None, 1.0, "Meters", tb_t, None, Msgs(), offset_m=3 * foot,
                         offset_text="3 Feet")
ok, detail = same_rows(table(tb_m, "Adaptive_Cumulative_Dist"), table(tb_t, "Adaptive_Cumulative_Dist"))
check("LoCoHAdaptive through the toolbox: an offset of 3 feet reaches the engine in meters", ok,
      detail + " | 1 foot = %r m" % foot)

shutil.rmtree(work, ignore_errors=True)
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
