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

"""A choice given by a script that is NOT one of the choices is refused, not replaced.

Three tools have choice lists that follow the data (the kind of area of interest, the raster's attribute table,
another choice). Their dialog code used to put the FIRST choice in place of any value that was not in the list,
and said no word: Random Point Generator asked from a script for strata_method="Nope", or for a raster's method on
polygons, made unstratified points; a density asked "per Meter" on polygons was made per hectare; Diversity
Indices asked for a class field the raster does not have counted the cell values. Jeff, 3 December 2026: "yes
make those errors".

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B given_choices_test.py
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="given_choices_")
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % (detail,)) if (detail != "" and not cond) else ""))


# a COPY of the toolbox, as every test that runs or loads it uses
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import random_arrays as RA  # noqa: E402    (the copy's)
import random_points as RP  # noqa: E402

arcpy.ImportToolbox(pyt_copy)

# ---- data: four square polygons in two strata, three lines, a raster of four classes with a table ------------
SR = arcpy.SpatialReference(26912)
X0, Y0 = 400000.0, 3900000.0
gdb = arcpy.management.CreateFileGDB(work, "data.gdb").getOutput(0)
polys = arcpy.management.CreateFeatureclass(gdb, "polys", "POLYGON", spatial_reference=SR).getOutput(0)
arcpy.management.AddField(polys, "Stratum", "TEXT", field_length=10)
arcpy.management.AddField(polys, "Pop", "LONG")
with arcpy.da.InsertCursor(polys, ["SHAPE@", "Stratum", "Pop"]) as cur:
    for i_ in range(4):
        x_ = X0 + 1500.0 * i_
        ring = arcpy.Array([arcpy.Point(x_, Y0), arcpy.Point(x_, Y0 + 1000), arcpy.Point(x_ + 1000, Y0 + 1000),
                            arcpy.Point(x_ + 1000, Y0)])
        cur.insertRow([arcpy.Polygon(ring, SR), "AB"[i_ % 2], 5 + i_])
lines = arcpy.management.CreateFeatureclass(gdb, "lines", "POLYLINE", spatial_reference=SR).getOutput(0)
with arcpy.da.InsertCursor(lines, ["SHAPE@"]) as cur:
    for i_ in range(3):
        y_ = Y0 + 3000.0 + 500.0 * i_
        cur.insertRow([arcpy.Polyline(arcpy.Array([arcpy.Point(X0, y_), arcpy.Point(X0 + 4000, y_)]), SR)])
cells = np.zeros((60, 60), dtype=np.int32)
cells[:30, :30], cells[:30, 30:], cells[30:, :30], cells[30:, 30:] = 1, 2, 3, 4
cells[::7, ::5] = 2                                              # some mixing, so that neighborhoods differ
classed = os.path.join(work, "classed.tif")
r_ = arcpy.NumPyArrayToRaster(cells, arcpy.Point(X0, Y0), 30, 30)
arcpy.management.CopyRaster(r_, classed, pixel_type="8_BIT_UNSIGNED")
arcpy.management.DefineProjection(classed, SR)
arcpy.management.BuildRasterAttributeTable(classed, "Overwrite")
arcpy.management.AddField(classed, "Cover", "TEXT", field_length=10)
with arcpy.da.UpdateCursor(classed, ["Value", "Cover"]) as cur:
    for row in cur:
        cur.updateRow([row[0], "Low" if row[0] in (1, 2) else "High"])
bare = os.path.join(work, "bare.tif")                            # the same cells, with no attribute table
arcpy.management.CopyRaster(classed, bare)
try:
    arcpy.management.DeleteRasterAttributeTable(bare)
except Exception:                                                # noqa: BLE001
    pass
for side in (".vat.dbf", ".vat.cpg"):
    if os.path.exists(bare + side):
        os.remove(bare + side)
del r_
n_out = [0]


def out(stem):
    n_out[0] += 1
    return os.path.join(gdb, "%s_%d" % (stem, n_out[0]))


def asked(call, stem="o", raster=False):
    """What a call through the toolbox gave: ("refused", the message, is anything written) or ("ran", the field
    names or the cells, True)."""
    o_ = os.path.join(work, "%s_%d.tif" % (stem, n_out[0] + 1)) if raster else out(stem)
    if raster:
        n_out[0] += 1
    try:
        call(o_)
    except Exception as e_:                                      # noqa: BLE001
        return "refused", " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:400], arcpy.Exists(o_)
    if raster:
        return "ran", arcpy.RasterToNumPyArray(o_, nodata_to_value=-9999.0), True
    return "ran", [f.name for f in arcpy.ListFields(o_) if f.type not in ("OID", "Geometry")], True


def refused(got, word="000800"):
    return got[0] == "refused" and word in got[1] and not got[2]


J = arcpy.jenness
S_NONE, S_POLY, S_FIELD = RP.STRATA_POLYGON
S_REGION = RP.STRATA_RASTER[2]
A_TOTAL, A_DENS = RP.ALLOC_UNSTRAT
A_EQUAL, A_PROP = RP.ALLOC_STRAT[0], RP.ALLOC_STRAT[1]

# ---- 1. Random Point Generator, asked through the toolbox as a script asks -------------------------------------
got = {
    "no method of that name": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method="Nope", alloc_method=A_TOTAL, n_points=12, out_fc=o_)),
    "a raster's method, on polygons": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_REGION, alloc_method=A_EQUAL, n_per_stratum=3, n_points=12, out_fc=o_)),
    "no allocation of that name": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_NONE, alloc_method="Nope", n_points=12, out_fc=o_)),
    "a stratified allocation with no strata": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_NONE, alloc_method=RP.ALLOC_STRAT[2], population_field="Pop", n_points=12,
        out_fc=o_)),
    "a density per Meter, on polygons": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_NONE, alloc_method=A_DENS, density=0.00001, density_units="Meter",
        out_fc=o_)),
    "a density per Furlong": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_NONE, alloc_method=A_DENS, density=1, density_units="Furlong", out_fc=o_)),
}
wrong = {k_: v_[:2] for k_, v_ in got.items() if not refused(v_)}
check("Random Point Generator from a script: a sampling method that is no choice, a raster's method asked of "
      "polygons, an allocation that is no choice, a stratified allocation asked with no strata, a density per "
      "Meter asked of polygons and a density per Furlong are each refused by ArcGIS (ERROR 000800) and nothing "
      "is written; none of them is replaced by the first choice", not wrong, wrong)

got = {
    "the choices as the dialog lists them": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_POLY, alloc_method=A_EQUAL, n_per_stratum=3, out_fc=o_)),
    "the optional parameters left out": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, n_points=12, out_fc=o_)),
    "the polygons' words, asked of polylines": asked(lambda o_: J.RandomPointGenerator(
        boundary=lines, strata_method=S_POLY, alloc_method=A_PROP, n_points=12, out_fc=o_)),
    "the short words of the engine": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method="INDIV", alloc_method="EQUAL", n_per_stratum=3, out_fc=o_)),
    "strata given, the allocation left out": asked(lambda o_: J.RandomPointGenerator(
        boundary=polys, strata_method=S_POLY, n_points=12, out_fc=o_)),
    "an area's unit given with polylines, where no density is asked": asked(lambda o_: J.RandomPointGenerator(
        boundary=lines, strata_method=S_NONE, alloc_method=A_TOTAL, n_points=12, density_units="Hectare",
        out_fc=o_)),
}
stratified = ("the choices as the dialog lists them", "the polygons' words, asked of polylines",
              "the short words of the engine", "strata given, the allocation left out")
wrong = {k_: v_[:2] for k_, v_ in got.items()
         if v_[0] != "ran" or ("Stratum" in v_[1]) != (k_ in stratified)}
check("and what a script could ask before, it can ask still: the choices as listed; the optional parameters left "
      "out; the polygons' words asked of polylines, and the engine's short words, which mean a choice of the "
      "list (the points carry their stratum); strata given with the allocation left out; and a unit of area "
      "given with polylines where no density is asked for, a parameter the run does not use", not wrong, wrong)

# ---- 2. Random Sample Array Generator ------------------------------------------------------------------------
GRID, TRI, CIRCLE = RA.SHAPES_AREA
ALONG = RA.SHAPES_LINE[3]
O_FIXED, O_RANDOM, O_ALIGN = RA.ORIENT_MODES
AT = RA.ALLOC_UNSTRAT[0]


def arrays(o_, **kw):
    args = dict(boundary=polys, strata_method=S_NONE, alloc_method=AT, n_arrays=4, array_shape=GRID, n_rows=2,
                n_cols=2, point_spacing=20, out_fc=o_)
    args.update(kw)
    args = {k_: v_ for k_, v_ in args.items() if v_ is not None}
    return J.RandomSampleArrayGenerator(**args)


got = {
    "no method of that name": asked(lambda o_: arrays(o_, strata_method="Nope")),
    "a raster's method, on polygons": asked(lambda o_: arrays(o_, strata_method=S_REGION, alloc_method=A_EQUAL,
                                                              n_per_stratum=2)),
    "no allocation of that name": asked(lambda o_: arrays(o_, alloc_method="Nope")),
    "no shape of that name": asked(lambda o_: arrays(o_, array_shape="Hexagon")),
    "arrays aligned to the polyline, on polygons": asked(lambda o_: arrays(o_, orientation_mode=O_ALIGN)),
    "no orientation of that name": asked(lambda o_: arrays(o_, orientation_mode="Sideways")),
    "a density per Meter, on polygons": asked(lambda o_: arrays(
        o_, alloc_method=RA.ALLOC_UNSTRAT[1], n_arrays=None, density=0.00001, density_units="Meter")),
}
wrong = {k_: v_[:2] for k_, v_ in got.items() if not refused(v_)}
along = asked(lambda o_: arrays(o_, array_shape=ALONG, n_rows=None, n_cols=None, array_points=3))
check("Random Sample Array Generator from a script: a method, an allocation, a shape and an orientation that are "
      "no choices, a raster's method asked of polygons, arrays aligned to the polyline asked of polygons and a "
      "density per Meter asked of polygons are each refused (ERROR 000800) with nothing written; the array "
      "along the polyline asked of polygons is refused in the tool's own sentence",
      not wrong and refused(along, "needs a polyline area of interest"), (wrong, along[:2]))

got = {
    "the choices as the dialog lists them": asked(lambda o_: arrays(o_)),
    "a random orientation": asked(lambda o_: arrays(o_, orientation_mode=O_RANDOM)),
    "the short word of the engine for a shape": asked(lambda o_: arrays(
        o_, array_shape="CIRCLE", n_rows=None, n_cols=None, point_spacing=None, array_points=4, radius=20)),
    "an orientation that is no choice, with a circular array, which has none": asked(lambda o_: arrays(
        o_, array_shape=CIRCLE, n_rows=None, n_cols=None, point_spacing=None, array_points=4, radius=20,
        orientation_mode="Sideways")),
    "arrays aligned to the polyline, on polylines": asked(lambda o_: arrays(
        o_, boundary=lines, orientation_mode=O_ALIGN, must_fit=False)),
}
wrong = {k_: v_[:2] for k_, v_ in got.items() if v_[0] != "ran"}
check("and what a script could ask before, it can ask still: the choices as listed, a random orientation, the "
      "engine's short word for a shape, an orientation that is no choice where the shape has no orientation (a "
      "parameter the run does not use), and arrays aligned to the polyline on polylines", not wrong, wrong)


# ---- 3. Diversity Indices: the class field ---------------------------------------------------------------------
def diversity(o_, raster=classed, **kw):
    return J.DiversityIndices(in_raster=raster, out_raster=o_, neighborhood="Circle", nbr_units="Cells", radius=3,
                              **kw)


by_value = asked(lambda o_: diversity(o_), "dv", raster=True)
by_cover = asked(lambda o_: diversity(o_, class_field="Cover"), "dv", raster=True)
other_case = asked(lambda o_: diversity(o_, class_field="COVER"), "dv", raster=True)
value_named = asked(lambda o_: diversity(o_, class_field="value"), "dv", raster=True)
no_field = asked(lambda o_: diversity(o_, class_field="Nope"), "dv", raster=True)
no_table = asked(lambda o_: diversity(o_, raster=bare, class_field="Cover"), "dv", raster=True)
no_table_value = asked(lambda o_: diversity(o_, raster=bare), "dv", raster=True)
ran = all(g_[0] == "ran" for g_ in (by_value, by_cover, other_case, value_named, no_table_value))
check("Diversity Indices from a script: a class field the raster's table does not have is refused by ArcGIS "
      "(ERROR 000800) and no raster is written, and so is any field asked of a raster with no table; it is not "
      "counted by cell value in silence",
      refused(no_field) and refused(no_table), (no_field[:2], no_table[:2]))
check("and the class field that is there is used: Cover gives other numbers than the cell values do, COVER in "
      "other letters gives Cover's, the word value in small letters gives the cell values', and a raster with "
      "no table still runs by its cell values",
      ran and not np.array_equal(by_value[1], by_cover[1]) and np.array_equal(by_cover[1], other_case[1])
      and np.array_equal(by_value[1], value_named[1]) and np.array_equal(by_value[1], no_table_value[1]),
      [g_[1] if g_[0] != "ran" else "ran" for g_ in (by_value, by_cover, other_case, value_named, no_table_value)])


# ---- 4. the dialog: a choice the new data do not offer still gives way --------------------------------------------
class Pass(object):
    """A parameter as the dialog code meets it on one pass: the tool's own real arcpy.Parameter, and the two
    flags that only ArcGIS can set, held here."""

    def __init__(self, p_, altered_, validated_):
        object.__setattr__(self, "_p", p_)
        object.__setattr__(self, "altered", altered_)
        object.__setattr__(self, "hasBeenValidated", validated_)

    def __getattr__(self, name_):
        return getattr(object.__getattribute__(self, "_p"), name_)

    def __setattr__(self, name_, value_):
        if name_ in ("altered", "hasBeenValidated"):
            object.__setattr__(self, name_, value_)
        else:
            setattr(object.__getattribute__(self, "_p"), name_, value_)


def passes(tool_class, values, steps):
    """The tool's updateParameters run over ``steps``; a step is (values to set, the names just changed) or the
    word "first" (a script's first pass: every value given, nothing validated yet). Returns the parameters."""
    tool = tool_class()
    real = tool.getParameterInfo()
    wrapped = [Pass(p_, False, True) for p_ in real]
    by_name = {p_.name: p_ for p_ in wrapped}
    for name_, value_ in values.items():
        by_name[name_].value = value_
        by_name[name_].altered = True
    for step in steps:
        if step == "first":
            for p_ in wrapped:
                p_.hasBeenValidated = False
        else:
            changes, _ = step
            for p_ in wrapped:
                p_.hasBeenValidated = p_.name not in changes
            for name_, value_ in changes.items():
                by_name[name_].value = value_
                by_name[name_].altered = True
        tool.updateParameters(wrapped)
    return by_name


seen, wanted = {}, {}
for tool_class in (pyt.RandomPointGenerator, pyt.RandomSampleArrayGenerator):
    t_ = tool_class.__name__
    A = RP if tool_class is pyt.RandomPointGenerator else RA
    # a raster's method was chosen; then polygons are chosen as the area of interest: the first choice
    P_ = passes(tool_class, {"boundary": classed, "strata_method": S_REGION, "alloc_method": A.ALLOC_STRAT[0]},
                [({}, None), ({"boundary": polys}, None)])
    seen[t_, "the area changed to polygons"] = (P_["strata_method"].valueAsText, P_["alloc_method"].valueAsText)
    wanted[t_, "the area changed to polygons"] = (S_NONE, A.ALLOC_UNSTRAT[0])
    # stratified with an equal count; then no stratification is chosen: the first allocation of that list
    P_ = passes(tool_class, {"boundary": polys, "strata_method": S_POLY, "alloc_method": A.ALLOC_STRAT[0]},
                [({}, None), ({"strata_method": S_NONE}, None)])
    seen[t_, "stratification switched off"] = P_["alloc_method"].valueAsText
    wanted[t_, "stratification switched off"] = A.ALLOC_UNSTRAT[0]
    # a density per hectare; then polylines are chosen: the density per length, per Meter
    P_ = passes(tool_class, {"boundary": polys, "alloc_method": A.ALLOC_UNSTRAT[1], "density_units": "Acre"},
                [({}, None), ({"boundary": lines}, None)])
    seen[t_, "a density, the area changed to polylines"] = (P_["alloc_method"].valueAsText,
                                                            P_["density_units"].valueAsText)
    wanted[t_, "a density, the area changed to polylines"] = (A.ALLOC_UNSTRAT_LINE[1], "Meter")
    # a script: its first pass, and its second, when everything counts as validated
    P_ = passes(tool_class, {"boundary": polys, "strata_method": S_REGION, "alloc_method": "Nope"},
                ["first", ({}, None)])
    seen[t_, "a script's two passes"] = (P_["strata_method"].valueAsText, P_["alloc_method"].valueAsText,
                                         list(P_["strata_method"].filter.list) == list(A.STRATA_POLYGON))
    wanted[t_, "a script's two passes"] = (S_REGION, "Nope", True)
P_ = passes(pyt.RandomSampleArrayGenerator,
            {"boundary": lines, "array_shape": ALONG, "orientation_mode": O_ALIGN},
            [({}, None), ({"boundary": polys}, None)])
seen["arrays", "the area changed from polylines"] = (P_["array_shape"].valueAsText,
                                                    P_["orientation_mode"].valueAsText)
wanted["arrays", "the area changed from polylines"] = (GRID, O_FIXED)
P_ = passes(pyt.DiversityIndices, {"in_raster": classed, "class_field": "Cover"},
            [({"in_raster": classed}, None), ({"in_raster": bare}, None)])
seen["diversity", "a raster with no table chosen after one with Cover"] = P_["class_field"].valueAsText
wanted["diversity", "a raster with no table chosen after one with Cover"] = "Value"
P_ = passes(pyt.DiversityIndices, {"in_raster": bare, "class_field": "Cover"}, ["first", ({}, None)])
seen["diversity", "a script's two passes"] = (P_["class_field"].valueAsText, bool(P_["class_field"].enabled))
wanted["diversity", "a script's two passes"] = ("Cover", True)
wrong = {"%s: %s" % k_: (seen[k_], wanted[k_]) for k_ in seen if seen[k_] != wanted[k_]}
check("the dialog code, run over the tools' own parameters (the two flags held by stand-ins): a choice the newly "
      "chosen data do not offer still gives way to the first choice (a raster's method when polygons are "
      "chosen, the array along the polyline and its alignment when polygons are chosen, a class field when a "
      "raster without it is chosen), a stratified allocation gives way when stratification is switched off, a "
      "density per area becomes one per length, per Meter, with polylines; and a value a script gave that is "
      "no choice stays through both of its passes, for ArcGIS to refuse, shown in the dialog", not wrong, wrong)

print()
print("%d passed, %d failed" % (passed, failed))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
