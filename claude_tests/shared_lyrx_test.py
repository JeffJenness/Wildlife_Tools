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

"""A symbology layer file that two outputs share: the run says so.

A layer file of a dataset in a geodatabase is kept in the folder that holds
the geodatabase, under the dataset's name. Outputs of one name in two
geodatabases of one folder therefore share a single layer file, and each run
replaces it. The data are untouched, and until 29 December 2026 no run said
that it had happened (tracker entry 19; Jeff: "OK, but state this happened in
the messages.").

Everything is made in a temporary folder, which is removed at the end.
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "WildlifeTools", "Toolboxes"))

import arcpy  # noqa: E402
import numpy as np  # noqa: E402
import mahalanobis as M  # noqa: E402

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("ok   " + name)
    else:
        failed += 1
        print("FAIL " + name + ("  [%s]" % (detail,) if detail != "" else ""))


class Msgs(object):
    def __init__(self):
        self.lines, self.warnings = [], []

    def addMessage(self, s):
        self.lines.append(s)

    def addWarningMessage(self, s):
        self.warnings.append(s)


work = tempfile.mkdtemp(prefix="shared_lyrx_test_")
sr = arcpy.SpatialReference(26912)
RAMP = [(0, 0, 0), (255, 255, 255)]


def raster_in(gdb, name="surface"):
    out = os.path.join(gdb, name)
    arcpy.NumPyArrayToRaster(np.arange(100, dtype="float32").reshape(10, 10), arcpy.Point(400000, 3900000), 30, 30).save(out)
    arcpy.management.DefineProjection(out, sr)
    return out


def points_in(ws, name="pts"):
    fc = arcpy.management.CreateFeatureclass(ws, name, "POINT", spatial_reference=sr)[0]
    arcpy.management.AddField(fc, "v", "DOUBLE")
    with arcpy.da.InsertCursor(fc, ["SHAPE@XY", "v"]) as cur:
        for i in range(5):
            cur.insertRow([(400000 + i * 10, 3900000 + i * 10), float(i)])
    return fc


def same(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


gdb_a = arcpy.management.CreateFileGDB(work, "A.gdb")[0]
gdb_b = arcpy.management.CreateFileGDB(work, "B.gdb")[0]
ras_a, ras_b = raster_in(gdb_a), raster_in(gdb_b)
lyrx = os.path.join(work, "surface_symbology.lyrx")

# ---- a raster of one name in two geodatabases of one folder
m = Msgs()
got = M.default_stretch_lyrx(ras_a, RAMP, m)
check("the first output: its layer file is beside the geodatabase, and nothing is said of sharing",
      got is not None and same(got, lyrx) and os.path.isfile(lyrx) and m.lines == [] and m.warnings == [], (got, m.lines))
was = M.lyrx_dataset(lyrx)
check("a layer file is read for the dataset it is of: the geodatabase and the name",
      was is not None and same(was[0], gdb_a) and was[1] == "surface", was)
check("the same output again is its own layer file: no words", M.shared_lyrx_words(lyrx, ras_a) is None)
m = Msgs()
M.default_stretch_lyrx(ras_a, RAMP, m)
check("... and a run that makes it again says nothing of sharing", m.lines == [] and m.warnings == [], m.lines)

m = Msgs()
M.default_stretch_lyrx(ras_b, RAMP, m)
said = m.lines[0] if m.lines else ""
check("an output of the same name in ANOTHER geodatabase of the folder: the run says whose layer file it was, "
      "whose it is now, that the data are as they were, and what to do; as a message, not a warning",
      len(m.lines) == 1 and m.warnings == []
      and said.startswith("The symbology layer file " + lyrx + " was the one of " + os.path.join(gdb_a, "surface")
                          + ", another dataset of the same name.")
      and "It is now the layer file of " + ras_b + "." in said
      and "The data of both datasets are as they were." in said
      and said.endswith("give one of the outputs another name."), m.lines)
was = M.lyrx_dataset(lyrx)
check("... and the layer file is now the second output's", was is not None and same(was[0], gdb_b), was)
m = Msgs()
M.default_stretch_lyrx(ras_a, RAMP, m)
check("back to the first: said again, the other way round",
      len(m.lines) == 1 and " was the one of " + os.path.join(gdb_b, "surface") + "," in m.lines[0], m.lines)

# ---- the other writers of the shared code say it too
m = Msgs()
M.default_aspect_lyrx(ras_b, m)
check("the aspect layer file says it", len(m.lines) == 1 and "another dataset of the same name" in m.lines[0], m.lines)
m = Msgs()
M.default_unique_value_lyrx(ras_a, [(1, "one", (255, 0, 0))], messages=m)
check("the unique-values layer file says it (or makes none, and then says nothing wrong)",
      all("another dataset of the same name" in s for s in m.lines) and len(m.lines) <= 1, (m.lines, m.warnings))

# ---- features in a feature dataset: the layer file names the geodatabase by a path from its own folder
fds_a = arcpy.management.CreateFeatureDataset(gdb_a, "animals", sr)[0]
fds_b = arcpy.management.CreateFeatureDataset(gdb_b, "animals", sr)[0]
pts_a, pts_b = points_in(fds_a), points_in(fds_b)
m = Msgs()
p_lyrx = M.default_unclassed_lyrx(pts_a, "v", RAMP, m)
was = M.lyrx_dataset(p_lyrx) if p_lyrx else None
check("features in a feature dataset: the layer file is read for its geodatabase, feature dataset and name",
      was is not None and same(was[0], gdb_a) and was[1] == "animals\\pts" and m.lines == [], (p_lyrx, was, m.lines))
m = Msgs()
M.default_unclassed_lyrx(pts_a, "v", RAMP, m)
check("... its own again: nothing said", m.lines == [], m.lines)
m = Msgs()
M.default_unclassed_lyrx(pts_b, "v", RAMP, m)
check("... the same name in the other geodatabase: said, with the feature dataset in the other's path",
      len(m.lines) == 1 and " was the one of " + os.path.join(gdb_a, "animals", "pts") + "," in m.lines[0]
      and "It is now the layer file of " + pts_b + "." in m.lines[0], m.lines)

# ---- a raster file of the same name in the folder itself
tif = os.path.join(work, "surface.tif")
arcpy.management.CopyRaster(ras_a, tif)
check("a raster file in the folder shares the layer file of a geodatabase's raster of that name: the words say so",
      (M.shared_lyrx_words(lyrx, tif) or "").startswith("The symbology layer file " + lyrx + " was the one of "))
m = Msgs()
M.default_stretch_lyrx(tif, RAMP, m)
was = M.lyrx_dataset(lyrx)
check("... and after its run the layer file is the raster file's, in the folder",
      len(m.lines) == 1 and was is not None and same(was[0], work) and was[1] == "surface.tif", (m.lines, was))
check("... which is then its own", M.shared_lyrx_words(lyrx, tif) is None)

# ---- what cannot be told is not said, and nothing fails
odd = os.path.join(work, "odd_symbology.lyrx")
open(odd, "w", encoding="utf-8").write("this is not a layer file")
check("a file that cannot be read: no dataset, no words, no failure",
      M.lyrx_dataset(odd) is None and M.shared_lyrx_words(odd, ras_a) is None and M.say_shared_lyrx(odd, ras_a, Msgs()) is None)
json.dump({"layerDefinitions": [{"name": "x"}]}, open(odd, "w", encoding="utf-8"))
check("a layer file with no data connection: no words", M.shared_lyrx_words(odd, ras_a) is None)
json.dump({"layerDefinitions": [{"dataConnection": {"workspaceConnectionString": "SERVER=s;INSTANCE=sde:x;DATABASE=gis",
                                                    "workspaceFactory": "SDE", "dataset": "gis.owner.surface"}}]},
          open(odd, "w", encoding="utf-8"))
check("an enterprise geodatabase's connection is not a path: nothing is said of it",
      M.lyrx_dataset(odd) is None and M.shared_lyrx_words(odd, ras_a) is None)
check("an output in an enterprise geodatabase: nothing is said (its layer file cannot be compared by path)",
      M.shared_lyrx_words(lyrx, os.path.join(work, "conn.sde", "gis.owner.surface")) is None)
check("the memory workspace and an empty path: nothing is said",
      M.shared_lyrx_words(lyrx, "memory\\surface") is None and M.shared_lyrx_words(lyrx, "") is None
      and M.shared_lyrx_words(lyrx, None) is None)
check("a path written with forward slashes, another case and a separator at its end is the same dataset",
      M.shared_lyrx_words(lyrx, tif.replace("\\", "/").upper()) is None
      and M.shared_lyrx_words(lyrx, ras_a.replace("\\", "/") + "/") is not None)


class Broken(object):
    def addMessage(self, s):
        raise RuntimeError("no messages here")


M.default_stretch_lyrx(ras_b, RAMP, Msgs())
check("a messages object that fails does not stop the layer file from being made",
      M.say_shared_lyrx(lyrx, ras_a, Broken()) is None and M.default_stretch_lyrx(ras_a, RAMP, Broken()) is not None)
check("with no messages object the words are still returned", bool(M.say_shared_lyrx(lyrx, ras_b, None)))

print()
print("%d passed, %d failed" % (passed, failed))
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
