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

"""The Individual ID field of the three LoCoH tools (locoh.py).

With the field, the analysis is made separately for each individual. The
checks here hold that to its plainest meaning: what the tool writes for an
individual is exactly what it writes when that individual's points are given
to it alone, without the field. They also cover which individuals are left
out and what the messages say of them, the copy of the field in the outputs
(its name, its type, a shapefile's short names), the order of the rows, the
metadata, geographic coordinates, and the parameter as the toolbox offers it
(from a COPY of the toolbox, never the source).

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B locoh_individual_test.py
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
import locoh  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="locoh_indiv_")
gdb = arcpy.management.CreateFileGDB(work, "t.gdb").getOutput(0)
rng = np.random.default_rng(20261128)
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

    def said(self, *words):
        return any(all(w in line for w in words) for line in self.info + self.warn)


utm = arcpy.SpatialReference(26912)
wgs = arcpy.SpatialReference(4326)

# ---------------------------------------------------------------------------
# The animals. Their names are written with the spaces a real table has.
# ---------------------------------------------------------------------------
ANIMALS = [
    # label, number, points, how the name is written in the table
    ("Owl_2", 2, rng.normal(0, 300, (60, 2)) + [400000, 4000000], ["Owl_2"]),
    ("Owl_10", 10, rng.normal(0, 500, (45, 2)) + [403000, 4001000], ["Owl_10"]),
    ("Pad", 3, rng.normal(0, 200, (30, 2)) + [398000, 4003000], ["Pad", "Pad ", " Pad"]),
    ("Few", 4, rng.normal(0, 150, (6, 2)) + [401000, 3998000], ["Few"]),
    ("Tiny", 5, rng.normal(0, 100, (2, 2)) + [405000, 3997000], ["Tiny"]),
    ("Line", 6, np.array([[406000 + 10.0 * i, 4004000 + 20.0 * i] for i in range(5)]), ["Line"]),
]
NO_NAME = rng.normal(0, 100, (7, 2)) + [399000, 3996000]      # 4 nulls and 3 blanks


def make_points(name, sr, to_degrees=False):
    fc = arcpy.management.CreateFeatureclass(gdb, name, "POINT", spatial_reference=sr).getOutput(0)
    arcpy.management.AddFields(fc, [
        ["Animal", "TEXT", "", 20, "", ""], ["Num", "LONG", "", "", "", ""],
        ["Dbl", "DOUBLE", "", "", "", ""], ["Big", "BIGINTEGER", "", "", "", ""],
        ["individual_local_identifier", "TEXT", "", 40, "", ""], ["Area", "TEXT", "", 20, "", ""]])

    def place(x, y):
        if not to_degrees:
            return (float(x), float(y))
        return (-111.5 + (x - 400000.0) / 90000.0, 35.2 + (y - 4000000.0) / 111000.0)

    with arcpy.da.InsertCursor(fc, ["SHAPE@XY", "Animal", "Num", "Dbl", "Big",
                                    "individual_local_identifier", "Area"]) as cur:
        rows = []
        for label, number, pts, spellings in ANIMALS:
            for i, (x, y) in enumerate(pts):
                rows.append((place(x, y), spellings[i % len(spellings)], number, float(number),
                             9000000000 + number, label, label))
        for i, (x, y) in enumerate(NO_NAME):
            rows.append((place(x, y), None if i < 4 else "   ", None, None, None, None, None))
        order = rng.permutation(len(rows))            # the animals are mixed up in the table
        for j in order:
            cur.insertRow(rows[j])
    return fc


def subset(fc, label, name):
    """One animal's points as a feature class of their own."""
    out = os.path.join(gdb, name)
    arcpy.analysis.Select(fc, out, "individual_local_identifier = '{}'".format(label))
    return out


def table(fc, extra):
    """The rows of an output, as numbers that can be compared."""
    names = [f.name for f in arcpy.ListFields(fc)]
    fields = ["SHAPE@AREA", "Area", "Point_Count", "Point_Proportion"] + extra + ["Pts_per_SqKm"]
    idf = "Animal" if "Animal" in names else None
    rows = []
    with arcpy.da.SearchCursor(fc, ([idf] if idf else []) + fields) as cur:
        for row in cur:
            rows.append(tuple(row))
    return rows


def close(a, b):
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def same_rows(mine, alone):
    """The rows of one animal from the run for every animal, against the rows
    of the run made on that animal alone. The tables are in drawing order
    (largest first), so they are compared row for row."""
    if len(mine) != len(alone):
        return False, "%d rows against %d" % (len(mine), len(alone))
    for i, (a, b) in enumerate(zip(mine, alone)):
        if not all(close(float(x), float(y)) for x, y in zip(a, b)):
            return False, "row %d: %s against %s" % (i, a, b)
    return True, "%d rows" % len(mine)


pts = make_points("pts", utm)
alone = {label: subset(pts, label, "only_" + label) for label, _n, _p, _s in ANIMALS}
n_named = sum(len(a[2]) for a in ANIMALS)

# ---------------------------------------------------------------------------
# reading
# ---------------------------------------------------------------------------
individuals, _sr, _geo, without, field = locoh.read_individuals(pts, "animal")
check("the field is found whatever the case of its name", field.name == "Animal")
check("the animals are read in the order of their names, digits as numbers",
      [i.label for i in individuals] == ["Few", "Line", "Owl_2", "Owl_10", "Pad", "Tiny"],
      str([i.label for i in individuals]))
check("spaces around a name do not make another animal",
      [i.xy.shape[0] for i in individuals] == [6, 5, 60, 45, 30, 2])
check("nulls and blanks are counted and belong to no animal", without == 7, str(without))
try:
    locoh.read_individuals(pts, "No_Such_Field")
    check("a field that is not there stops the tool", False)
except arcpy.ExecuteError as e:
    check("a field that is not there stops the tool", "No_Such_Field" in str(e), str(e))
check("an ID that is a whole number kept as a decimal reads as a whole number",
      [i.label for i in locoh.read_individuals(pts, "Dbl")[0]] == ["2", "3", "4", "5", "6", "10"])

# ---------------------------------------------------------------------------
# the three variants: each animal as if it were alone
# ---------------------------------------------------------------------------
RUNS = [
    # name, the run with the field, the same run for one animal alone, extra field, animals analysed
    ("standard k=8",
     lambda out, hulls, m: locoh.run_locoh_standard(pts, 8, out, hulls, m, individual_field="Animal"),
     lambda fc, out, hulls, m: locoh.run_locoh_standard(fc, 8, out, hulls, m),
     [], ["Owl_2", "Owl_10", "Pad"]),
    ("adaptive, automatic a",
     lambda out, hulls, m: locoh.run_locoh_adaptive(pts, None, 1.0, "Meters", out, hulls, m,
                                                    individual_field="Animal"),
     lambda fc, out, hulls, m: locoh.run_locoh_adaptive(fc, None, 1.0, "Meters", out, hulls, m),
     ["Adaptive_Cumulative_Dist"], ["Few", "Owl_2", "Owl_10", "Pad"]),
    ("adaptive, a = 900 m in feet",
     lambda out, hulls, m: locoh.run_locoh_adaptive(pts, 900.0, 0.3048, "Feet", out, hulls, m,
                                                    individual_field="Animal"),
     lambda fc, out, hulls, m: locoh.run_locoh_adaptive(fc, 900.0, 0.3048, "Feet", out, hulls, m),
     ["Adaptive_Cumulative_Dist"], ["Few", "Owl_2", "Owl_10", "Pad"]),
    ("fixed sphere, automatic r",
     lambda out, hulls, m: locoh.run_locoh_fixed_sphere(pts, None, 1.0, "Meters", out, hulls, m,
                                                        individual_field="Animal"),
     lambda fc, out, hulls, m: locoh.run_locoh_fixed_sphere(fc, None, 1.0, "Meters", out, hulls, m),
     ["Sphere_Point_Count"], ["Few", "Owl_2", "Owl_10", "Pad"]),
    ("fixed sphere, r = 250 m",
     lambda out, hulls, m: locoh.run_locoh_fixed_sphere(pts, 250.0, 1.0, "Meters", out, hulls, m,
                                                        individual_field="Animal"),
     lambda fc, out, hulls, m: locoh.run_locoh_fixed_sphere(fc, 250.0, 1.0, "Meters", out, hulls, m),
     ["Sphere_Point_Count"], ["Few", "Owl_2", "Owl_10", "Pad"]),
]

for number, (name, grouped, single, extra, expect) in enumerate(RUNS):
    iso = os.path.join(gdb, "iso_%d" % number)
    hul = os.path.join(gdb, "hul_%d" % number)
    m = Msgs()
    grouped(iso, hul, m)
    rows = table(iso, extra)
    hrows = table(hul, extra)
    found = sorted({r[0] for r in rows})
    check("%s: the animals analysed" % name, found == sorted(expect), str(found))
    check("%s: the individual hulls are of the same animals" % name,
          sorted({r[0] for r in hrows}) == sorted(expect))
    props = [r[4] for r in rows]
    check("%s: the isopleths of all animals are in one drawing order, widest first" % name,
          all(props[i] >= props[i + 1] for i in range(len(props) - 1)))
    for label in expect:
        one_iso = os.path.join(gdb, "one_iso")
        one_hul = os.path.join(gdb, "one_hul")
        single(alone[label], one_iso, one_hul, Msgs())
        ok, detail = same_rows([r[1:] for r in rows if r[0] == label], table(one_iso, extra))
        check("%s: %s has the isopleths it has alone" % (name, label), ok, detail)
        ok, detail = same_rows([r[1:] for r in hrows if r[0] == label], table(one_hul, extra))
        check("%s: %s has the hulls it has alone" % (name, label), ok, detail)
    # what the messages say
    check("%s: the messages count the points and the animals" % name,
          m.said("Read {:,} points of 6 individuals".format(n_named), "'Animal'"), str(m.info[:1]))
    check("%s: the points with no name are reported" % name,
          any("7 point(s) have no value in the field 'Animal'" in w for w in m.warn))
    check("%s: an animal of two points is left out by name" % name,
          any('"Tiny" (2 points) was left out' in w and "at least 3 points" in w for w in m.warn))
    check("%s: an animal whose points are in a line is left out by name" % name,
          any('"Line" (5 points) was left out' in w for w in m.warn), str([w for w in m.warn if "Line" in w]))
    if name.startswith("standard"):
        check("standard: an animal with fewer than k points is left out, with the reason",
              any('"Few" (6 points) was left out: k (8) cannot exceed the number of points (6).' in w
                  for w in m.warn))
    check("%s: one line for each animal analysed" % name,
          all(m.said('"%s"' % label, "isopleths") for label in expect))
    if "automatic" in name:
        word = ", a = " if name.startswith("adaptive") else ", r = "
        check("%s: each animal's own value is in its line" % name,
              all(any('"%s"' % label in line and word in line for line in m.info) for label in expect))
    check("%s: the last line counts the animals and those left out" % name,
          m.said("for {:,} individuals".format(len(expect)), "left out"), m.info[-1])
    # the outputs' own description
    from arcpy import metadata as md
    text = md.Metadata(iso).description or ""
    check("%s: the metadata says the analysis was made for each animal" % name,
          "separately for each of {:,} individuals".format(len(expect)) in text and "'Animal'" in text
          and "7 point(s) with no value" in text, text[-330:])
    if "automatic" in name:
        check("%s: the metadata gives the range of the automatic values" % name,
              "for each individual" in text and " to " in text)

# the field in the outputs
f = {x.name: x for x in arcpy.ListFields(os.path.join(gdb, "iso_0"))}
check("the output's copy of the field keeps its name and is text as long as the longest name",
      "Animal" in f and f["Animal"].type == "String" and f["Animal"].length == 6, str(f["Animal"].length))
check("the field comes first, before the tool's own fields",
      [x.name for x in arcpy.ListFields(os.path.join(gdb, "iso_0"))
       if x.type not in ("OID", "Geometry") and not x.name.lower().startswith("shape")][:2] == ["Animal", "Area"])

# ---------------------------------------------------------------------------
# kinds of ID field
# ---------------------------------------------------------------------------
for fname, ftype, values in (("Num", "Integer", [2, 3, 10]), ("Dbl", "Double", [2.0, 3.0, 10.0]),
                             ("Big", "BigInteger", [9000000002, 9000000003, 9000000010])):
    out = os.path.join(gdb, "by_" + fname)
    locoh.run_locoh_standard(pts, 8, out, None, Msgs(), individual_field=fname)
    got = {x.name: x.type for x in arcpy.ListFields(out)}
    with arcpy.da.SearchCursor(out, [fname]) as cur:
        seen = sorted({r[0] for r in cur})
    check("an ID field of type %s stays %s, with its values" % (ftype, ftype),
          got.get(fname) == ftype and seen == values, "%s %s" % (got.get(fname), seen))

out = os.path.join(gdb, "by_area_name")
locoh.run_locoh_standard(pts, 8, out, None, Msgs(), individual_field="Area")
names = [x.name for x in arcpy.ListFields(out)]
check("an ID field with the name of one of the tool's own fields gets _ID added",
      "Area_ID" in names and "Area" in names, str(names))

# ---------------------------------------------------------------------------
# a shapefile
# ---------------------------------------------------------------------------
shp_dir = os.path.join(work, "shp")
os.makedirs(shp_dir)
shp = os.path.join(shp_dir, "iso_shape.shp")
locoh.run_locoh_adaptive(pts, None, 1.0, "Meters", shp, os.path.join(shp_dir, "hul_shape.shp"), Msgs(),
                         individual_field="individual_local_identifier")
names = [x.name for x in arcpy.ListFields(shp)]
check("a shapefile gets the ID field under a 10-letter name, and the tool's short names",
      "individual" in names and "Point_Cnt" in names and "Cum_Dist" in names and "Id" not in names, str(names))
with arcpy.da.SearchCursor(shp, ["individual"]) as cur:
    check("the shapefile's ID values are the animals' names",
          sorted({r[0] for r in cur}) == ["Few", "Owl_10", "Owl_2", "Pad"])
shp_big = os.path.join(shp_dir, "iso_big.shp")
locoh.run_locoh_standard(pts, 8, shp_big, None, Msgs(), individual_field="Big")
with arcpy.da.SearchCursor(shp_big, ["Big"]) as cur:
    seen = sorted({r[0] for r in cur})
check("a 64-bit ID is written to a shapefile as text, with every digit",
      seen == ["9000000002", "9000000003", "9000000010"], str(seen))

# ---------------------------------------------------------------------------
# geographic coordinates
# ---------------------------------------------------------------------------
gpts = make_points("gpts", wgs, to_degrees=True)
giso = os.path.join(gdb, "g_iso")
locoh.run_locoh_fixed_sphere(gpts, None, 1.0, "Meters", giso, None, Msgs(), individual_field="Animal")
grows = table(giso, ["Sphere_Point_Count"])
for label in ("Owl_2", "Pad"):
    one = os.path.join(gdb, "g_one")
    locoh.run_locoh_fixed_sphere(subset(gpts, label, "g_only_" + label), None, 1.0, "Meters", one, None, Msgs())
    ok, detail = same_rows([r[1:] for r in grows if r[0] == label], table(one, ["Sphere_Point_Count"]))
    check("latitude and longitude: %s has the isopleths it has alone" % label, ok, detail)

# ---------------------------------------------------------------------------
# without the field nothing has changed in what is written
# ---------------------------------------------------------------------------
m = Msgs()
plain = os.path.join(gdb, "plain")
locoh.run_locoh_standard(alone["Owl_2"], 8, plain, None, m)
check("without the field the output has the tool's own fields and no other",
      [x.name for x in arcpy.ListFields(plain) if x.type not in ("OID", "Geometry")
       and not x.name.lower().startswith("shape")] == ["Area", "Point_Count", "Point_Proportion", "Pts_per_SqKm"])
check("without the field the messages are those of one analysis",
      m.info[0] == "Read 60 points (projected coordinate system)."
      and m.info[-1] == "LoCoH (Standard) complete: 60 isopleths." and not m.warn, str(m.info[:1] + m.info[-1:]))
for call, words in (
        (lambda: locoh.run_locoh_standard(alone["Few"], 8, plain, None, Msgs()), "k (8) cannot exceed"),
        (lambda: locoh.run_locoh_standard(alone["Owl_2"], 2, plain, None, Msgs()), "must be at least 3"),
        (lambda: locoh.run_locoh_adaptive(alone["Owl_2"], -1.0, 1.0, "Meters", plain, None, Msgs()),
         "must be greater than zero"),
        (lambda: locoh.run_locoh_standard(alone["Line"], 3, plain, None, Msgs()), "No valid convex hulls")):
    try:
        call()
        check("without the field the tool still stops: " + words, False)
    except arcpy.ExecuteError as e:
        check("without the field the tool still stops: " + words, words in str(e), str(e))

# with the field, a setting that is wrong for every animal stops the tool, and
# a layer in which no animal can be analysed says so
for call, words in (
        (lambda: locoh.run_locoh_standard(pts, 2, plain, None, Msgs(), individual_field="Animal"),
         "must be at least 3"),
        (lambda: locoh.run_locoh_fixed_sphere(pts, 0.0, 1.0, "Meters", plain, None, Msgs(),
                                              individual_field="Animal"), "must be greater than zero"),
        (lambda: locoh.run_locoh_standard(pts, 500, plain, None, Msgs(), individual_field="Animal"),
         "None of the 6 individuals could be analysed")):
    try:
        call()
        check("with the field the tool stops: " + words, False)
    except arcpy.ExecuteError as e:
        check("with the field the tool stops: " + words, words in str(e), str(e))
check("the progress label is put back after a run for each animal", locoh._PROGRESS_PREFIX == "")

# ---------------------------------------------------------------------------
# the parameter, as the toolbox offers it (from a copy)
# ---------------------------------------------------------------------------
copy_dir = os.path.join(work, "Toolboxes")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
arcpy.ImportToolbox(os.path.join(copy_dir, "JennessEnterprisesTools.pyt"))
for tool, lead in (("LoCoHStandard", [8]),
                   ("LoCoHAdaptive", ["Maximum distance between any pair of points", None]),
                   ("LoCoHFixedSphere", ["Automatic (half the maximum nearest-neighbor distance)", None])):
    params = arcpy.GetParameterInfo(tool + "_jenness")
    # The field is the first parameter after the outputs. (It was the last one
    # until 1.121.84, which added parameters AFTER it: locoh_multiples_test.py.)
    names = [p.name for p in params]
    last = params[names.index("out_hulls") + 1]
    check("%s: the Individual ID field comes right after the outputs, optional, a field of the input" % tool,
          last.name == "individual_field" and last.parameterType == "Optional" and last.datatype == "Field"
          and names.index("individual_field") == len(lead) + 3, "%s %s %s" % (last.name, last.datatype, names))
    run = getattr(arcpy.jenness, tool)
    # (An output named ..._LoCoHStandard would be taken for ArcGIS Pro's own
    # suggestion and replaced by the tool's default name: other names here.)
    short = tool[5:8].lower()
    old = os.path.join(gdb, "tb_old_" + short)
    result = run(alone["Owl_2"], *lead, old)             # a script written before the field existed
    good = arcpy.Exists(old) and "Animal" not in [x.name for x in arcpy.ListFields(old)]
    check("%s: a call written before the field existed still runs" % tool, good,
          "" if good else result.getMessages()[-600:])
    new = os.path.join(gdb, "tb_new_" + short)
    result = run(pts, *lead, new, None, "Animal")
    seen = []
    if arcpy.Exists(new):
        with arcpy.da.SearchCursor(new, ["Animal"]) as cur:
            seen = sorted({r[0] for r in cur})
    check("%s: with the field as its last argument it analyses each animal" % tool,
          seen[-3:] == ["Owl_10", "Owl_2", "Pad"], str(seen) if seen else result.getMessages()[-600:])

shutil.rmtree(work, ignore_errors=True)
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
