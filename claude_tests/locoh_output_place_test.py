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

"""The three LoCoH tools: the output goes WHERE THE USER PUTS IT.

Jeff, 30 November 2026: in the Standard tool he pressed Browse beside the
output, went to another geodatabase and kept the suggested name, and the tool
sent the output straight back to the input's geodatabase (where a dataset of
that name already was, hence a warning). The tools suggest a name in the
input's own workspace and keep the NAME in step with the input and with k; they
were putting the whole path back, workspace and all, whenever the name was
still a suggested one.

1. Through arcpy, from a COPY of the toolbox (never the source): a script that
   gives an output in another geodatabase, under the very name the tool would
   suggest, gets its output there and nowhere else.
2. The dialog, pass by pass, with stand-ins for the parameters (their
   `hasBeenValidated` and `altered` flags are set as ArcGIS Pro sets them): the
   first suggestion, Browse to another geodatabase, a change of k, a name of the
   user's own, a new input, a dialog opened with its values filled in.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B locoh_output_place_test.py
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
work = tempfile.mkdtemp(prefix="locoh_place_")
gdb_in = arcpy.management.CreateFileGDB(work, "where_the_points_are.gdb").getOutput(0)
gdb_other = arcpy.management.CreateFileGDB(work, "another.gdb").getOutput(0)
gdb_third = arcpy.management.CreateFileGDB(work, "third.gdb").getOutput(0)
folder = os.path.join(work, "shapefiles")
os.makedirs(folder)
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % detail) if detail else ""))


def points(gdb, name, seed):
    sr = arcpy.SpatialReference(26912)
    fc = arcpy.management.CreateFeatureclass(gdb, name, "POINT", spatial_reference=sr).getOutput(0)
    rng = np.random.default_rng(seed)
    with arcpy.da.InsertCursor(fc, ["SHAPE@XY"]) as cur:
        for x, y in zip(rng.uniform(440000, 441000, 60), rng.uniform(3890000, 3891000, 60)):
            cur.insertRow([(float(x), float(y))])
    return fc


owl = points(gdb_in, "Owl_6_Points", 1)
elk = points(gdb_third, "Elk_2", 2)

# a COPY of the toolbox, as every test that runs or loads it uses
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")

# ---- 1. a script's output path is used as given --------------------------------------------
arcpy.ImportToolbox(pyt_copy)
runs = [
    ("Standard", "Owl_6_Points_Cumulative_10k",
     lambda out: arcpy.jenness.LoCoHStandard(owl, 10, out)),
    ("Adaptive", "Owl_6_Points_Adaptive_Cumulative",
     lambda out: arcpy.jenness.LoCoHAdaptive(owl, None, None, out)),
    ("Fixed Sphere", "Owl_6_Points_FixedSphere_Cumulative",
     lambda out: arcpy.jenness.LoCoHFixedSphere(owl, None, None, out)),
]
for label, name, run in runs:
    wanted = os.path.join(gdb_other, name)
    beside_input = os.path.join(gdb_in, name)
    try:
        result = run(wanted)
        said = result.getOutput(0)
    except Exception as e:                                   # noqa: BLE001
        said = "FAILED: %s" % str(e)[:200]
    check("%s, from a script: an output given in another geodatabase under the suggested name is made there, "
          "and not beside the input" % label,
          arcpy.Exists(wanted) and not arcpy.Exists(beside_input)
          and os.path.normcase(said) == os.path.normcase(wanted),
          "made there: %s; beside the input: %s; the tool says %s" % (
              arcpy.Exists(wanted), arcpy.Exists(beside_input), said))

# ---- 2. the dialog, pass by pass -------------------------------------------------------------
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
sys.path.insert(0, copy_dir)
loader.exec_module(pyt)


class Filter(object):
    type = None
    list = []


class Box(object):
    """A parameter of the dialog: what the tool's updateParameters reads and
    writes, and the two flags ArcGIS Pro keeps for it."""

    def __init__(self, value=None):
        self.value = value
        self.hasBeenValidated = True        # False only on the pass after it was changed
        self.altered = False                # True once the user (or a script) has set it
        self.enabled = True
        self.filter = Filter()

    @property
    def valueAsText(self):
        return None if self.value in (None, "") else str(self.value)

    def setErrorMessage(self, text):
        pass

    def setWarningMessage(self, text):
        pass

    def clearMessage(self):
        pass


class Dialog(object):
    def __init__(self, tool, boxes, i_in, i_out):
        self.tool, self.boxes, self.i_in, self.i_out = tool, boxes, i_in, i_out

    def opened(self):
        """The pass ArcGIS Pro makes when the dialog opens: nothing validated yet."""
        for b in self.boxes:
            b.hasBeenValidated = False
        self.tool.updateParameters(self.boxes)
        for b in self.boxes:
            b.hasBeenValidated = True

    def user_sets(self, index, value):
        """The user changes one box; ArcGIS Pro validates with that box alone unvalidated."""
        box = self.boxes[index]
        box.value = value
        box.altered = value not in (None, "")
        box.hasBeenValidated = False
        self.tool.updateParameters(self.boxes)
        box.hasBeenValidated = True

    def idle(self):
        self.tool.updateParameters(self.boxes)

    @property
    def out(self):
        return self.boxes[self.i_out].valueAsText or ""


def same(a, b):
    return os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b or ""))


def standard():
    t = pyt.LoCoHStandard()
    boxes = [Box(), Box(10), Box(), Box(), Box(), Box(t.K_NUMBER), Box("Leave them where they are"), Box("1 Meters")]
    return Dialog(t, boxes, 0, 2)


def adaptive():
    t = pyt.LoCoHAdaptive()
    boxes = [Box(), Box(t.A_MAX if hasattr(t, "A_MAX") else None), Box(), Box(), Box(), Box(),
             Box("Leave them where they are"), Box("1 Meters")]
    return Dialog(t, boxes, 0, 3)


def fixed_sphere():
    t = pyt.LoCoHFixedSphere()
    boxes = [Box(), Box(None), Box(), Box(), Box(), Box(), Box("Leave them where they are"), Box("1 Meters")]
    return Dialog(t, boxes, 0, 3)


for label, make, suffix in (("Standard", standard, "_Cumulative_10k"),
                            ("Adaptive", adaptive, "_Adaptive_Cumulative"),
                            ("Fixed Sphere", fixed_sphere, "_FixedSphere_Cumulative")):
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl)
    first = d.out
    check("%s: choosing the input suggests an output named after it, in the input's own geodatabase" % label,
          same(first, os.path.join(gdb_in, "Owl_6_Points" + suffix)), first)
    d.idle()
    check("%s: and the suggestion stays as it is on the passes that follow" % label, same(d.out, first), d.out)

    # THE FAULT: Browse to another geodatabase, the suggested name kept
    moved = os.path.join(gdb_other, "Owl_6_Points" + suffix)
    d.user_sets(d.i_out, moved)
    d.idle()
    check("%s: Browse to another geodatabase, keeping the suggested name: the output stays in that geodatabase" % label,
          same(d.out, moved), d.out)
    d.user_sets(6, "Offset each repeated point by a small random distance")
    check("%s: and stays there when another box of the dialog is changed" % label, same(d.out, moved), d.out)

    # a new input: a fresh suggestion, beside the new input
    d.user_sets(d.i_in, elk)
    check("%s: a new input brings a new suggestion, in the new input's geodatabase" % label,
          same(d.out, os.path.join(gdb_third, "Elk_2" + suffix)), d.out)

    # a name of the user's own is left alone, whatever changes
    own = os.path.join(gdb_other, "My_owl_range")
    d.user_sets(d.i_out, own)
    d.user_sets(d.i_in, owl)
    d.idle()
    check("%s: a name of the user's own is left alone, through a change of input too" % label, same(d.out, own), d.out)

    # the name ArcGIS Pro makes up itself is replaced by ours, beside the input
    d = make()
    d.opened()
    d.boxes[d.i_out].value = os.path.join(gdb_other, "Owl_6_Points_LoCoH" + label.replace(" ", ""))
    d.user_sets(d.i_in, owl)
    d.idle()
    check("%s: the name ArcGIS Pro makes up for an output is replaced by the tool's, beside the input" % label,
          same(d.out, os.path.join(gdb_in, "Owl_6_Points" + suffix)), d.out)

    # a dialog opened with its values filled in (History, a model, a script): nothing is moved
    d = make()
    d.boxes[d.i_in].value = owl
    d.boxes[d.i_in].altered = True
    d.boxes[d.i_out].value = moved
    d.boxes[d.i_out].altered = True
    d.opened()
    d.idle()
    check("%s: a dialog opened with its values filled in, or a script, keeps the output it was given" % label,
          same(d.out, moved), d.out)

    # an emptied box is filled again (the output is required)
    d.user_sets(d.i_out, None)
    check("%s: an emptied output box gets the suggestion again" % label,
          same(d.out, os.path.join(gdb_in, "Owl_6_Points" + suffix)), d.out)

# ---- Standard: the name follows k, the place stays ---------------------------------------------
d = standard()
d.opened()
d.user_sets(0, owl)
d.user_sets(2, os.path.join(gdb_other, "Owl_6_Points_Cumulative_10k"))
d.user_sets(1, 15)
check("Standard: after Browse, a change of k changes the name and keeps the geodatabase the user chose",
      same(d.out, os.path.join(gdb_other, "Owl_6_Points_Cumulative_15k")), d.out)
rule = d.tool.K_RULES[0][0]
d.user_sets(5, rule)
check("Standard: and so does a rule for k (the name says which rule)",
      same(os.path.dirname(d.out), gdb_other) and "_Cumulative_k_" in os.path.basename(d.out)
      and not d.boxes[1].enabled, d.out)
d.user_sets(5, d.tool.K_NUMBER)
check("Standard: back to the number entered for k: the name with the number again, in the same geodatabase",
      same(d.out, os.path.join(gdb_other, "Owl_6_Points_Cumulative_15k")) and d.boxes[1].enabled, d.out)
d.user_sets(2, os.path.join(folder, "Owl_6_Points_Cumulative_15k.shp"))
d.user_sets(1, 20)
check("Standard: a shapefile in a folder the user chose keeps its folder and its .shp when k changes",
      same(d.out, os.path.join(folder, "Owl_6_Points_Cumulative_20k.shp")), d.out)
d = standard()
d.opened()
d.user_sets(0, owl)
d.user_sets(1, 25)
check("Standard: with no Browse, a change of k renames the suggestion where it is, beside the input",
      same(d.out, os.path.join(gdb_in, "Owl_6_Points_Cumulative_25k")), d.out)

print()
print("%d passed, %d failed" % (passed, failed))
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
