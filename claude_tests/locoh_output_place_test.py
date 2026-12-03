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
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % (detail,)) if detail else ""))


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

# ---- a suggested name is a free name (Jeff, 2 December 2026) ----------------------------------
# "I would like the LoCoH tools to suggest a new name, based on the suggested name appended with a
# number if that name already exists." The suggestion is the tool's for as long as the user has not
# set the box (its `altered` flag is off); an output the user typed or placed is never renamed for
# being there already, and never moved.
OFFSET, LEAVE = "Offset each repeated point by a small random distance", "Leave them where they are"


def written(path):
    """What a run leaves behind: a feature class of that name."""
    where, name = os.path.split(path)
    arcpy.management.CreateFeatureclass(where, name, "POLYGON")


owl_shp = arcpy.management.CopyFeatures(owl, os.path.join(folder, "Owl_6_Points.shp")).getOutput(0)

for label, make, suffix in (("Standard", standard, "_Cumulative_10k"),
                            ("Adaptive", adaptive, "_Adaptive_Cumulative"),
                            ("Fixed Sphere", fixed_sphere, "_FixedSphere_Cumulative")):
    first = os.path.join(gdb_third, "Elk_2" + suffix)
    d = make()
    d.opened()
    d.user_sets(d.i_in, elk)
    began = d.out
    written(first)                                           # the run
    d.user_sets(6, OFFSET)                                   # any later pass
    check("%s: when a run has written the output the tool suggested, the next pass suggests a free name in the "
          "same geodatabase, the same name with _2 (the same name stayed, with a warning that it exists)" % label,
          same(began, first) and same(d.out, first + "_2") and not arcpy.Exists(d.out)
          and not d.boxes[d.i_out].altered, "%s, then %s" % (began, d.out))
    written(first + "_2")
    d.idle()
    third = d.out
    arcpy.management.Delete(first + "_2")
    d.idle()
    check("%s: then _3; and when the output numbered 2 is gone again, 2 is the free name again" % label,
          same(third, first + "_3") and same(d.out, first + "_2"), "%s, then %s" % (third, d.out))
    d = make()
    d.opened()
    d.user_sets(d.i_in, elk)
    check("%s: a dialog opened afresh suggests the free name at once" % label, same(d.out, first + "_2"), d.out)
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl)
    d.user_sets(d.i_in, elk)
    check("%s: and so does a change of input" % label, same(d.out, first + "_2"), d.out)

    # the user's own choices are not the tool's to rename
    d.user_sets(d.i_out, first)
    d.idle()
    d.user_sets(6, LEAVE)
    check("%s: an output the user TYPED is kept, though it is the suggested name and is there already (the "
          "user means to replace it)" % label, arcpy.Exists(first) and same(d.out, first), d.out)
    placed = os.path.join(gdb_other, "Owl_6_Points" + suffix)          # made by the script runs above
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl)
    d.user_sets(d.i_out, placed)
    d.idle()
    d.user_sets(6, OFFSET)
    check("%s: an output the user placed in another geodatabase is neither renamed nor moved, though a dataset "
          "of that name is there (the fault of 30 November 2026 must not return)" % label,
          arcpy.Exists(placed) and same(d.out, placed), d.out)
    numbered = os.path.join(gdb_other, "Owl_6_Points" + suffix + "_7")
    d.user_sets(d.i_out, numbered)
    d.idle()
    d.user_sets(6, LEAVE)
    check("%s: a numbered name the user typed keeps its number" % label, same(d.out, numbered), d.out)

    # a folder: the output is a shapefile
    in_folder = os.path.join(folder, "Owl_6_Points" + suffix)
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl_shp)
    began = d.out
    d.boxes[d.i_out].value = in_folder + ".shp"              # ArcGIS Pro puts .shp on it
    written(in_folder + ".shp")
    d.idle()
    check("%s: the same in a folder, where the output is a shapefile: name.shp, then name_2.shp" % label,
          same(began, in_folder) and same(d.out, in_folder + "_2.shp"), "%s, then %s" % (began, d.out))
    d.user_sets(d.i_in, owl)
    d.user_sets(d.i_in, owl_shp)
    check("%s: and a suggestion made afresh in that folder is the free name too" % label,
          same(d.out, in_folder + "_2"), d.out)

# Standard: the numbered name follows k
d = standard()
d.opened()
d.user_sets(0, elk)
was = d.out
d.user_sets(1, 15)
free15 = d.out
d.user_sets(1, 10)
check("Standard: a numbered suggestion follows k: the name for the new k with no number when that name is free, "
      "and the number again when k goes back",
      same(was, os.path.join(gdb_third, "Elk_2_Cumulative_10k_2"))
      and same(free15, os.path.join(gdb_third, "Elk_2_Cumulative_15k")) and same(d.out, was),
      "%s, %s, %s" % (was, free15, d.out))
d = standard()
d.opened()
d.user_sets(0, owl)
d.user_sets(2, os.path.join(gdb_other, "Owl_6_Points_Cumulative_15k"))
d.user_sets(1, 10)
renamed = d.out
d.idle()
d.user_sets(6, OFFSET)
check("Standard: after Browse, a change of k to a name that is taken in the geodatabase the user chose gives "
      "the free name THERE, and it then stays",
      same(renamed, os.path.join(gdb_other, "Owl_6_Points_Cumulative_10k_2")) and same(d.out, renamed),
      "%s, then %s" % (renamed, d.out))
d.user_sets(2, os.path.join(gdb_other, "Owl_6_Points_Cumulative_10k_7"))
d.user_sets(1, 12)
check("Standard: and a numbered name the user typed still follows k, in the user's geodatabase",
      same(d.out, os.path.join(gdb_other, "Owl_6_Points_Cumulative_12k")), d.out)

# ---- what a script or the user set is theirs (the reader of 2 December 2026) -------------------
# A script is validated TWICE: with every parameter unvalidated, then with every one validated. On
# the second pass nothing is "given on the first pass" any more, and an output whose name merely
# LOOKED like one of the tool's was renamed, or moved beside the input: asked for as
# other.gdb\Herd_A_Cumulative_10k, made as other.gdb\Owl_6_Points_Cumulative_10k_2.
gdb_scripts = arcpy.management.CreateFileGDB(work, "a_scripts_own.gdb").getOutput(0)
LOOKALIKES = [
    ("Standard", standard, lambda out: arcpy.jenness.LoCoHStandard(owl, 10, out),
     ["Herd_A_Cumulative_10k", "Owl_6_Points_Cumulative_15k", "Herd_A_Cumulative_10k_2",
      "Owl_6_Points_Cumulative_10k_7", "Owl_6_Points_LoCoHStandard"]),
    ("Adaptive", adaptive, lambda out: arcpy.jenness.LoCoHAdaptive(owl, None, None, out),
     ["Herd_A_Adaptive_Cumulative_2024", "Owl_6_Points_LoCoHAdaptive"]),
    ("Fixed Sphere", fixed_sphere, lambda out: arcpy.jenness.LoCoHFixedSphere(owl, None, None, out),
     ["Herd_A_FixedSphere_Cumulative_3", "Owl_6_Points_LoCoHFixedSphere2"]),
]


def feature_classes(*workspaces):
    found = set()
    was = arcpy.env.workspace
    for ws in workspaces:
        arcpy.env.workspace = ws
        found |= {os.path.normcase(os.path.join(ws, n)) for n in (arcpy.ListFeatureClasses() or [])}
    arcpy.env.workspace = was
    return found


for label, make, run, names in LOOKALIKES:
    wrong = []
    for name in names:
        wanted = os.path.join(gdb_scripts, name)
        before = feature_classes(gdb_in, gdb_scripts)
        try:
            said = run(wanted).getOutput(0)
        except Exception as e:                               # noqa: BLE001
            said = "FAILED: %s" % str(e)[:160]
        made = feature_classes(gdb_in, gdb_scripts) - before
        if not (same(said, wanted) and made == {os.path.normcase(wanted)}):
            wrong.append((name, said, sorted(os.path.basename(m) for m in made)))
    check("%s, from a script: an output whose name only LOOKS like a suggested one (another input's, another k, "
          "a number at its end, a name like ArcGIS Pro's) is made under that name and in that geodatabase, and "
          "nothing else is made" % label, not wrong, wrong)

    # the same through the dialog's code, pass by pass: a script's two passes, then idle ones
    wrong = []
    for name in names:
        wanted = os.path.join(gdb_scripts, name)
        d = make()
        for i, v in ((d.i_in, owl), (d.i_out, wanted)):
            d.boxes[i].value = v
            d.boxes[i].altered = True
        d.opened()                                           # pass 1: nothing validated
        first = d.out
        d.idle()                                             # pass 2: everything validated
        second = d.out
        d.idle()
        d.user_sets(6, OFFSET)                               # a dialog opened from History, then used
        if not (same(first, wanted) and same(second, wanted) and same(d.out, wanted)):
            wrong.append((name, first, second, d.out))
    check("%s: such an output, given by a script or in a dialog opened from History, is kept through the first "
          "pass, the second and those after" % label, not wrong, wrong)

    # typed into a dialog that has its input and its suggestion
    wrong = []
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl)
    for name in names + ["Run2_LoCoH%s2" % label.replace(" ", "")]:
        typed = os.path.join(gdb_other, name)
        d.user_sets(d.i_out, typed)
        d.idle()
        d.user_sets(6, OFFSET)
        d.user_sets(6, LEAVE)
        if not same(d.out, typed):
            wrong.append((name, d.out))
    check("%s: and typed into the dialog it stays as typed: not renumbered, not renamed, not moved beside the "
          "input" % label, not wrong, wrong)

    # a name ArcGIS Pro made up, in a box the user has NOT set, is still replaced on any pass
    d = make()
    d.opened()
    d.user_sets(d.i_in, owl)
    d.boxes[d.i_out].value = os.path.join(gdb_in, "Owl_6_Points_LoCoH" + label.replace(" ", ""))
    d.boxes[d.i_out].altered = False
    d.idle()
    check("%s: a name ArcGIS Pro made up, in a box the user has not set, is still replaced by the tool's" % label,
          "_LoCoH" not in d.out and same(os.path.dirname(d.out), gdb_in) and "Cumulative" in d.out, d.out)

# Standard: the user's output follows k only when it is THIS input's suggested name and k has just changed
d = standard()
for i, v in ((0, owl), (1, 10), (2, os.path.join(gdb_scripts, "Owl_6_Points_Cumulative_15k"))):
    d.boxes[i].value = v
    d.boxes[i].altered = True
d.opened()
d.idle()
kept = d.out
d.user_sets(1, 12)
check("Standard: a dialog opened from History with an output that says 15k while k is 10 keeps it; when k is then "
      "changed, the name follows k, in the geodatabase it was in",
      same(kept, os.path.join(gdb_scripts, "Owl_6_Points_Cumulative_15k"))
      and same(d.out, os.path.join(gdb_scripts, "Owl_6_Points_Cumulative_12k")), "%s, then %s" % (kept, d.out))
d = standard()
d.opened()
d.user_sets(0, owl)
anothers = os.path.join(gdb_other, "Herd_A_Cumulative_10k")
d.user_sets(2, anothers)
d.user_sets(1, 15)
after_k = d.out
d.user_sets(5, d.tool.K_RULES[0][0])
check("Standard: an output under ANOTHER input's name is not renamed when k or its rule changes",
      same(after_k, anothers) and same(d.out, anothers), "%s, then %s" % (after_k, d.out))

# ---- an input in a feature dataset: the names of the whole geodatabase are taken ---------------
# A feature dataset shares its names with its geodatabase. ArcGIS, asked whether gdb\dataset\name
# exists, says no for a name that is in use at the geodatabase's root, and then cannot make it
# (ERROR 002851): such a name was suggested as free.
gdb_fds = arcpy.management.CreateFileGDB(work, "with_a_dataset.gdb").getOutput(0)
animals = arcpy.management.CreateFeatureDataset(gdb_fds, "animals", arcpy.SpatialReference(26912)).getOutput(0)
fox = points(animals, "Fox_3", 3)
for label, make, suffix in (("Standard", standard, "_Cumulative_10k"),
                            ("Adaptive", adaptive, "_Adaptive_Cumulative"),
                            ("Fixed Sphere", fixed_sphere, "_FixedSphere_Cumulative")):
    d = make()
    d.opened()
    d.user_sets(d.i_in, fox)
    free = d.out
    arcpy.management.CreateFeatureclass(gdb_fds, "Fox_3" + suffix, "POLYGON")        # at the ROOT
    d.idle()
    check("%s: for an input in a feature dataset the suggestion is in that dataset, and a name in use at the "
          "geodatabase's root is not suggested as free: the same name with _2" % label,
          same(free, os.path.join(animals, "Fox_3" + suffix)) and same(d.out, os.path.join(animals, "Fox_3" + suffix + "_2")),
          "%s, then %s" % (free, d.out))

# ---- a run whose output is IN a feature dataset must not break the dataset --------------------
# The second reader of 2 December 2026: the layer file was written to "the folder of the output",
# and for x.gdb\animals\out that is the dataset's own path. Save To Layer File made a plain folder
# "animals" inside the geodatabase's folder, and from then on the dataset listed nothing and
# nothing could be made in it. The tools SUGGEST the dataset whenever the input is in one.
import mahalanobis as MH_  # noqa: E402    (the copy's)

d_ = os.path.join("C:\\", "data")
check("the folder for a layer file is the one that HOLDS the geodatabase, wherever in the geodatabase the output "
      "is: for a feature dataset too; a plain folder is itself, also one named like a geodatabase; the memory "
      "workspace has none",
      MH_.lyrx_dir_for(os.path.join(d_, "x.gdb")) == d_ and MH_.lyrx_dir_for(os.path.join(d_, "x.gdb", "animals")) == d_
      and MH_.lyrx_dir_for(os.path.join(d_, "x.gdb", "animals") + "\\") == d_
      and MH_.lyrx_dir_for(os.path.join(d_, "X.GDB", "animals").replace("\\", "/")) == d_
      and MH_.lyrx_dir_for(os.path.join(d_, "conn.sde", "owner.animals")) == d_
      and MH_.lyrx_dir_for(os.path.join(d_, "pack.gpkg")) == d_
      and MH_.lyrx_dir_for(os.path.join(d_, "shapes")) == os.path.join(d_, "shapes")
      and MH_.lyrx_dir_for(os.path.join(d_, "My.gdb_exports", "out")) == os.path.join(d_, "My.gdb_exports", "out")
      and MH_.lyrx_dir_for("memory") is None and MH_.lyrx_dir_for("in_memory\\x") is None,
      [MH_.lyrx_dir_for(os.path.join(d_, "x.gdb", "animals")), MH_.lyrx_dir_for(os.path.join(d_, "pack.gpkg"))])


def in_dataset():
    was = arcpy.env.workspace
    arcpy.env.workspace = gdb_fds
    try:
        return sorted(arcpy.ListFeatureClasses(feature_dataset="animals") or [])
    finally:
        arcpy.env.workspace = was


before = in_dataset()
ran = []
for label, name, run in (("Standard", "Fox_run_standard", lambda out: arcpy.jenness.LoCoHStandard(fox, 10, out)),
                         ("Adaptive", "Fox_run_adaptive", lambda out: arcpy.jenness.LoCoHAdaptive(fox, None, None, out)),
                         ("Fixed Sphere", "Fox_run_sphere", lambda out: arcpy.jenness.LoCoHFixedSphere(fox, None, None, out))):
    try:
        said = run(os.path.join(animals, name)).getOutput(0)
    except Exception as e:                                   # noqa: BLE001
        said = "FAILED: %s" % str(e)[:200]
    ran.append((label, name, said))
after = in_dataset()
try:
    arcpy.management.CreateFeatureclass(animals, "made_afterwards", "POINT")
    still_works = "made"
except Exception as e:                                       # noqa: BLE001
    still_works = "CANNOT: %s" % " ".join(str(e).split())[:120]
check("the three tools run with their output IN a feature dataset: each output is made there, the dataset still "
      "lists what was in it and what was added, a feature class can still be made in it, and no plain folder of "
      "the dataset's name has been made inside the geodatabase's folder",
      before == ["Fox_3"] and after == ["Fox_3", "Fox_run_adaptive", "Fox_run_sphere", "Fox_run_standard"]
      and all(same(said, os.path.join(animals, name)) for _l, name, said in ran) and still_works == "made"
      and not os.path.isdir(os.path.join(gdb_fds, "animals")), (before, after, ran, still_works))
check("and each run's layer file is beside the geodatabase, where a layer file can be",
      all(os.path.isfile(os.path.join(work, name + ".lyrx")) for _l, name, _s in ran),
      [f for f in os.listdir(work) if f.lower().endswith(".lyrx")])
squares = arcpy.management.CreateFeatureclass(animals, "squares", "POLYGON").getOutput(0)
with arcpy.da.InsertCursor(squares, ["SHAPE@"]) as cur:
    for x0 in (440100.0, 440500.0):
        cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x0, 3890100), arcpy.Point(x0 + 200, 3890100),
                                                  arcpy.Point(x0 + 200, 3890300), arcpy.Point(x0, 3890300)]),
                                     arcpy.SpatialReference(26912))])
try:
    said = arcpy.jenness.ShadowPolygons(squares, os.path.join(animals, "squares_shadow")).getOutput(0)
except Exception as e:                                       # noqa: BLE001
    said = "FAILED: %s" % str(e)[:200]
shadow_lyrx = os.path.join(work, "squares_shadow.lyrx")
try:
    shadow_layer = arcpy.mp.LayerFile(shadow_lyrx).listLayers()[0]
    points_at = "broken" if shadow_layer.isBroken else shadow_layer.dataSource
except Exception as e:                                       # noqa: BLE001
    points_at = "NO LAYER FILE: %s" % str(e)[:120]
check("Shadow Polygons with its output in the feature dataset: the output is there, its layer file is beside the "
      "geodatabase and points at the output (it took the dataset's path for a folder of shapefiles), and the "
      "dataset is whole",
      same(said, os.path.join(animals, "squares_shadow")) and same(points_at, os.path.join(animals, "squares_shadow"))
      and "squares_shadow" in in_dataset() and not os.path.isdir(os.path.join(gdb_fds, "animals")),
      (said, points_at, in_dataset()))
# (a tool that takes the folder for its layer file from the shared mahalanobis.lyrx_dir_for, as the
# Kernel Density, Mahalanobis and Identify Termini tools do)
import numpy as np_  # noqa: E402

yy, xx = np_.mgrid[0:40, 0:40]
hills = (50.0 * np_.exp(-((yy - 12) ** 2 + (xx - 12) ** 2) / 30.0)
         + 80.0 * np_.exp(-((yy - 28) ** 2 + (xx - 27) ** 2) / 40.0)).astype("float32")
hills_tif = os.path.join(work, "hills.tif")
surface = arcpy.NumPyArrayToRaster(hills, arcpy.Point(440000.0, 3890000.0), 30.0, 30.0)
arcpy.management.DefineProjection(surface, arcpy.SpatialReference(26912))
surface.save(hills_tif)
del surface
try:
    said = arcpy.jenness.FindRasterExtremeValues(hills_tif, None, os.path.join(animals, "hill_tops")).getOutput(0)
except Exception as e:                                       # noqa: BLE001
    said = "FAILED: %s" % str(e)[:200]
tops_lyrx = os.path.join(work, "hill_tops_symbology.lyrx")       # this tool's name for it
check("Find Raster Extreme Values with its output in the feature dataset: the points are there, the layer file "
      "is beside the geodatabase, the dataset is whole and no plain folder has been made inside the geodatabase",
      same(said, os.path.join(animals, "hill_tops")) and os.path.isfile(tops_lyrx) and "hill_tops" in in_dataset()
      and "Fox_3" in in_dataset() and not os.path.isdir(os.path.join(gdb_fds, "animals")),
      (said, os.path.isfile(tops_lyrx), in_dataset(), os.path.isdir(os.path.join(gdb_fds, "animals"))))

# ---- two more of the second reader's -----------------------------------------------------------
d = standard()
for i, v in ((0, owl), (2, os.path.join(gdb_scripts, "Herd_B_Cumulative_10k"))):
    d.boxes[i].value = v
    d.boxes[i].altered = True
    d.boxes[i].hasBeenValidated = False                      # the input AND the output, and nothing else
d.tool.updateParameters(d.boxes)
both = d.out
for i in (0, 2):
    d.boxes[i].hasBeenValidated = True
d.idle()
check("Standard: on a pass where the input and the output are both newly set and the other boxes are not (a "
      "model), the output is kept as given, and on the passes after",
      same(both, os.path.join(gdb_scripts, "Herd_B_Cumulative_10k")) and same(d.out, both), "%s, then %s" % (both, d.out))
fox_rule = points(gdb_third, "Fox_Cumulative_k_sqrtN", 5)    # an input named as a suggested output ends
d = standard()
d.opened()
d.user_sets(0, fox_rule)
d.user_sets(2, os.path.join(gdb_other, "Fox_Cumulative_k_sqrtN_Cumulative_10k"))
d.user_sets(5, d.tool.K_RULES[0][0])
with_rule = d.out
d.user_sets(5, d.tool.K_NUMBER)
d.user_sets(1, 15)
check("Standard: an input whose own name ends as a suggested name does: after Browse the output still follows "
      "the rule for k, and k, in the user's geodatabase",
      same(os.path.dirname(with_rule), gdb_other)
      and os.path.basename(with_rule).startswith("Fox_Cumulative_k_sqrtN_Cumulative_k_")
      and with_rule.endswith("sqrtN")
      and same(d.out, os.path.join(gdb_other, "Fox_Cumulative_k_sqrtN_Cumulative_15k")), "%s, then %s" % (with_rule, d.out))

# ---- the third reader's (3 December 2026) ------------------------------------------------------
# A folder whose name has a capital dotted I. Its lower case is two characters, so a position found in the
# lower-cased path cut the path as written one letter late: the layer file went INSIDE the geodatabase's folder.
izmir = os.path.join(work, "\u0130zmir")
os.makedirs(izmir)
gdb_iz = arcpy.management.CreateFileGDB(izmir, "x.gdb").getOutput(0)
fds_iz = arcpy.management.CreateFeatureDataset(gdb_iz, "animals", arcpy.SpatialReference(26912)).getOutput(0)
fox_iz = points(fds_iz, "Fox_9", 9)
sq_iz = arcpy.management.CreateFeatureclass(fds_iz, "sq", "POLYGON").getOutput(0)
with arcpy.da.InsertCursor(sq_iz, ["SHAPE@"]) as cur:
    for x0 in (440100.0, 440500.0):
        cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x0, 3890100), arcpy.Point(x0 + 200, 3890100),
                                                  arcpy.Point(x0 + 200, 3890300), arcpy.Point(x0, 3890300)]),
                                     arcpy.SpatialReference(26912))])
said_iz = []
for label, name, run in (
        ("LoCoH Standard", "loc_std", lambda out: arcpy.jenness.LoCoHStandard(fox_iz, 10, out)),
        ("Shadow Polygons", "sq_shadow", lambda out: arcpy.jenness.ShadowPolygons(sq_iz, out)),
        ("Find Raster Extreme Values", "tops", lambda out: arcpy.jenness.FindRasterExtremeValues(hills_tif, None, out))):
    try:
        said = run(os.path.join(fds_iz, name)).getOutput(0)
    except Exception as e:                                   # noqa: BLE001
        said = "FAILED: %s" % str(e)[:200]
    said_iz.append((label, name, said))
stray = sorted(f for f in os.listdir(gdb_iz) if f.lower().endswith(".lyrx") or os.path.isdir(os.path.join(gdb_iz, f)))
beside = sorted(f for f in os.listdir(izmir) if f.lower().endswith(".lyrx"))
try:
    shadow_layer = arcpy.mp.LayerFile(os.path.join(izmir, "sq_shadow.lyrx")).listLayers()[0]
    shadow_at = "broken" if shadow_layer.isBroken else shadow_layer.dataSource
except Exception as e:                                       # noqa: BLE001
    shadow_at = "NO LAYER FILE: %s" % str(e)[:120]
check("under a folder named with a capital dotted I, an output in a feature dataset: LoCoH Standard, Shadow "
      "Polygons and Find Raster Extreme Values each make their output, each layer file is beside the geodatabase "
      "and none is inside the geodatabase's folder, and Shadow Polygons' layer file points at its output",
      all(same(said, os.path.join(fds_iz, name)) for _l, name, said in said_iz) and not stray
      and beside == ["loc_std.lyrx", "sq_shadow.lyrx", "tops_symbology.lyrx"]
      and same(shadow_at, os.path.join(fds_iz, "sq_shadow")), (said_iz, stray, beside, shadow_at))

# A name with no folder that the user or a script gave is the user's, though it looks like a suggested one.
# It was replaced by the tool's own name beside the input.
d = standard()
d.opened()
d.user_sets(0, owl)
d.user_sets(2, "Herd_Cumulative_10k")
typed = d.out
d.idle()
check("Standard: a name with no folder that the user typed, one that looks like a suggested name: left as typed, "
      "on the pass it is typed and after (ArcGIS gives a bare name its folder, as with any other name)",
      typed == "Herd_Cumulative_10k" and d.out == "Herd_Cumulative_10k", "%s, then %s" % (typed, d.out))
d = standard()
for i, v in ((0, owl), (1, 10), (2, "Owl_6_Points_Cumulative_25k")):
    d.boxes[i].value = v
    d.boxes[i].altered = True
d.opened()                                                   # a script's first pass: nothing validated
first = d.out
d.idle()                                                     # and its second: everything validated
check("Standard, a script's two passes with a bare name that is this input's suggested name for another k: kept "
      "as given on both (it became <input>_Cumulative_10k_2 beside the input)",
      first == "Owl_6_Points_Cumulative_25k" and d.out == first, "%s, then %s" % (first, d.out))
d = standard()
d.opened()
d.user_sets(0, owl)
suggested = d.out
d.boxes[2].value = os.path.basename(suggested)               # the tool's own value, were it ever without a folder
d.boxes[2].altered = False
d.idle()
check("Standard: a suggested name with no folder in a box the user has NOT set still gets the whole suggestion",
      os.path.dirname(d.out) != "" and same(os.path.dirname(d.out), gdb_in), d.out)


def classes_in(g):
    was = arcpy.env.workspace
    arcpy.env.workspace = g
    try:
        return set(arcpy.ListFeatureClasses() or [])
    finally:
        arcpy.env.workspace = was


was_ws = arcpy.env.workspace
arcpy.env.workspace = None
there_before = classes_in(gdb_in)
try:
    said_bare = "RAN: " + arcpy.jenness.LoCoHStandard(owl, 10, "Herd_Cumulative_10k").getOutput(0)
except Exception as e:                                       # noqa: BLE001
    said_bare = " ".join(str(e).split())[:300]
arcpy.env.workspace = was_ws
new_there = classes_in(gdb_in) - there_before
check("from a script with no current workspace, a bare output name that looks like a suggested one: nothing is "
      "made beside the input under the tool's own name. Either ArcGIS refuses the bare name, as it refuses any "
      "other with no workspace, or what is made has the name that was asked for",
      new_there <= {"Herd_Cumulative_10k"}
      and (("RAN: " in said_bare and os.path.basename(said_bare) == "Herd_Cumulative_10k") or "RAN: " not in said_bare),
      (said_bare, sorted(new_there)))

print()
print("%d passed, %d failed" % (passed, failed))
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
