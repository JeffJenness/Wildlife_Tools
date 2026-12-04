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

"""Where a tool may write, checked for EVERY tool of the toolbox in one place.

Jeff, 3 December 2026: the tools do not write into a GeoPackage or a mobile geodatabase ("refuse both"), and a
run whose output is in a file geodatabase that is not there stops before its work, not after it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B output_places_test.py
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="output_places_")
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
import mahalanobis as MH  # noqa: E402    (the copy's)

arcpy.ImportToolbox(pyt_copy)

gdb = arcpy.management.CreateFileGDB(work, "data.gdb").getOutput(0)
pack = arcpy.management.CreateSQLiteDatabase(os.path.join(work, "pack.gpkg"), "GEOPACKAGE").getOutput(0)
lite = arcpy.management.CreateSQLiteDatabase(os.path.join(work, "plain.sqlite"), "SPATIALITE").getOutput(0)
mobile = arcpy.management.CreateMobileGDB(work, "field.geodatabase").getOutput(0)
so_named = os.path.join(work, "exports.gpkg")                    # a plain FOLDER merely named like a GeoPackage
os.makedirs(so_named)
no_gdb = os.path.join(work, "no_such.gdb")
arcpy.management.CreateFeatureDataset(gdb, "fds", arcpy.SpatialReference(26912))

refuse = getattr(MH, "refused_output_place", lambda p_: "NO SUCH FUNCTION")
missing = getattr(MH, "missing_geodatabase", lambda p_, running=False: "NO SUCH FUNCTION")

# ---- 1. the two questions, asked of a path ------------------------------------------------------------------
said = {
    "a table in a GeoPackage": refuse(os.path.join(pack, "t")),
    "the GeoPackage itself": refuse(pack),
    "a GeoPackage that is not there, in capitals, listed as main.t": refuse(r"D:\no such\PACK.GPKG\main.t"),
    "forward slashes and a separator at the end": refuse(pack.replace("\\", "/") + "/t/"),
    "a table in a mobile geodatabase": refuse(os.path.join(mobile, "t")),
    "a table in an SQLite database": refuse(os.path.join(lite, "t")),
}
kinds = {"a table in a GeoPackage": "a GeoPackage", "the GeoPackage itself": "a GeoPackage",
         "a GeoPackage that is not there, in capitals, listed as main.t": "a GeoPackage",
         "forward slashes and a separator at the end": "a GeoPackage",
         "a table in a mobile geodatabase": "a mobile geodatabase", "a table in an SQLite database": "an SQLite database"}
not_refused = {
    "a table in a file geodatabase": refuse(os.path.join(gdb, "t")),
    "a feature class in a feature dataset": refuse(os.path.join(gdb, "fds", "fc")),
    "a table in a plain folder": refuse(os.path.join(work, "t.dbf")),
    "a table in a plain FOLDER merely named like a GeoPackage": refuse(os.path.join(so_named, "t.dbf")),
    "that folder itself": refuse(so_named),
    "a folder whose name only begins like one": refuse(os.path.join(work, "x.gpkg_exports", "t.dbf")),
    "a file geodatabase named x.gpkg.gdb": refuse(os.path.join(work, "x.gpkg.gdb", "t")),
    "the memory workspace": refuse(r"memory\t"),
    "a path with a model's variable": refuse(r"%workspace%\t"),
    "nothing": refuse(""), "None": refuse(None),
}
check("a place the tools do not write into is told by its path: a table in a GeoPackage, the GeoPackage itself, "
      "one that is not there yet, in capitals or with forward slashes, a mobile geodatabase and an SQLite "
      "database each get a sentence that names the kind of database, the database and what to choose instead",
      all(v_ and kinds[k_] in v_ and "does not write into" in v_ and "file geodatabase or a folder" in v_
          for k_, v_ in said.items())
      and pack in said["a table in a GeoPackage"] and mobile in said["a table in a mobile geodatabase"], said)
check("and nothing is said of a file geodatabase, a feature dataset, a plain folder, a plain FOLDER merely named "
      "like a GeoPackage, a folder whose name only begins like one, a file geodatabase named x.gpkg.gdb, the "
      "memory workspace, a model's variable, or no value", not any(not_refused.values()), not_refused)

gone = {
    "a table in a geodatabase that is not there": missing(os.path.join(no_gdb, "t")),
    "forward slashes and a separator at the end": missing(no_gdb.replace("\\", "/") + "/t/"),
    "a feature class in a feature dataset of it": missing(os.path.join(no_gdb, "fds", "fc")),
}
there = {
    "a table in a geodatabase that is there": missing(os.path.join(gdb, "t")),
    "a feature class in a feature dataset that is not there yet": missing(os.path.join(gdb, "new_fds", "fc")),
    "the missing geodatabase itself": missing(no_gdb),
    "a path that does not say where it begins": missing(r"no_such.gdb\t"),
    "a path with a model's variable": missing(r"%scratch%\no_such.gdb\t"),
    "a folder merely named like a geodatabase": missing(os.path.join(work, "no_such.gdb_exports", "t.dbf")),
    "a plain folder that is not there": missing(os.path.join(work, "no_such_folder", "t.dbf")),
    "the memory workspace": missing(r"memory\t"), "nothing": missing(""), "None": missing(None),
}
running = missing(os.path.join(no_gdb, "t"), running=True)
check("a file geodatabase that is not there is told by the path too: a table or a feature class asked for in it "
      "gets a sentence that names the geodatabase, and at the start of a run the sentence says that the output "
      "cannot be written",
      all(v_ and no_gdb in v_ and "does not exist" in v_ for v_ in gone.values())
      and "cannot be written: the geodatabase" in (running or "") and no_gdb in (running or ""), (gone, running))
check("and nothing is said when the geodatabase is there (a feature dataset in it need not be), of the "
      "geodatabase itself, of a path that does not say where it begins or holds a model's variable, of a folder "
      "merely named like a geodatabase, a plain folder, the memory workspace, or no value",
      not any(there.values()), there)

# an output dataset given as a geodatabase itself (Jeff, 3 December 2026: "we shouldn't accept a geodatabase itself
# as the output dataset"). Given one as an output raster or file, ArcGIS deletes the WHOLE geodatabase before the
# tool's code runs; only an error in the dialog code stops it (measured in Pro 3.8.1 that day).
itself = getattr(MH, "container_as_dataset", lambda p_: None)
is_container = {
    "the geodatabase itself": itself(gdb),
    "with a separator after it": itself(gdb + "\\"),
    "with forward slashes": itself(gdb.replace("\\", "/") + "/"),
    "in capitals": itself(gdb.upper()),
    "one that is not there": itself(no_gdb),
    "in quotes": itself('"%s"' % gdb),
}
connection = itself(r"C:\connections\county.sde")
dataset_there = itself(os.path.join(gdb, "fds"))
not_container = {
    "a dataset's own name in the geodatabase": itself(os.path.join(gdb, "t")),
    "a feature class in the feature dataset": itself(os.path.join(gdb, "fds", "fc")),
    "a name in a feature dataset that is not there": itself(os.path.join(gdb, "new_fds", "fc")),
    "a name in a geodatabase that is not there": itself(os.path.join(no_gdb, "t")),
    "a dataset in a database connection": itself(r"C:\connections\county.sde\owner.parcels"),
    "a folder merely named like a geodatabase": itself(os.path.join(work, "no_such.gdb_exports")),
    "a table in a plain folder": itself(os.path.join(work, "t.dbf")),
    "the memory workspace": itself("memory"), "a dataset in it": itself(r"memory\t"),
    "a path with a model's variable": itself(r"%scratch%\data.gdb"),
    "nothing": itself(""), "None": itself(None),
}
check("an output dataset given as a geodatabase ITSELF is told by its path: with or without a separator after it, "
      "with forward slashes, in capitals, in quotes, there or not, each gets a sentence that names it and says "
      "to give the output a name of its own inside the geodatabase; a database connection itself likewise",
      all(v_ and "is a geodatabase itself" in v_ and "a name of its own inside the geodatabase" in v_
          for v_ in is_container.values()) and gdb in is_container["the geodatabase itself"]
      and connection and "a database connection itself" in connection, (is_container, connection))
check("a feature dataset that is there already is no name for an output either, and the sentence says so",
      bool(dataset_there) and "is a feature dataset that is there already" in dataset_there
      and os.path.join(gdb, "fds") in dataset_there, dataset_there)
check("and nothing is said of a dataset's own name in a geodatabase, in a feature dataset (there or not), in a "
      "geodatabase that is not there or in a database connection, of a folder merely named like a geodatabase, a "
      "plain folder, the memory workspace, a model's variable, or no value", not any(not_container.values()),
      not_container)

# ---- 2. every tool of the toolbox, in its dialog code ---------------------------------------------------------
WORKSPACES = {"out_workspace": True, "workspace": True, "raster_workspace": True, "cost_workspace": False}
tools = pyt.Toolbox().tools
unchecked = [c.__name__ for c in tools if not c.__dict__.get("outputs_checked")]
unknown_ws, wrong, could_not, places, kinds_seen = [], [], [], 0, set()
warned_wrong, warned, hidden, own_words = [], 0, 0, 0
for cls in tools:
    tool = cls()
    for i, p in enumerate(tool.getParameterInfo() or []):
        kind = str(p.datatype)
        is_ws = p.direction == "Input" and kind in ("Workspace", "DEWorkspace")
        if is_ws and p.name not in WORKSPACES:
            unknown_ws.append((cls.__name__, p.name))
        dataset = p.direction == "Output" and p.parameterType != "Derived"
        if not (dataset or (is_ws and WORKSPACES.get(p.name))):
            continue
        kinds_seen.add(kind)
        for label_, database in (("GeoPackage", pack), ("mobile geodatabase", mobile), ("SQLite database", lite)):
            fresh = tool.getParameterInfo()
            q = fresh[i]
            try:
                q.value = os.path.join(database, "x") if dataset else database
            except Exception as e_:                              # noqa: BLE001
                could_not.append((cls.__name__, q.name, label_, str(e_)[:80]))
                continue
            if not q.enabled:                                    # hidden in the dialog until something is chosen
                hidden += 1
                continue
            try:
                tool.updateMessages(fresh)
            except Exception as e_:                              # noqa: BLE001
                wrong.append((cls.__name__, q.name, label_, "RAISED %s" % str(e_)[:120]))
                continue
            places += 1
            said_ = q.message or ""
            # (a tool that already refused such a place in a sentence of its own keeps it: "Put the perimeters
            # in a file geodatabase.", "The output is a netCDF file: give it a name that ends in .nc.")
            own_words += 0 if "does not write into" in said_ else 1
            if not (q.hasError() and said_.strip()):
                wrong.append((cls.__name__, q.name, label_, said_[:120]))
        if dataset:
            fresh = tool.getParameterInfo()
            q = fresh[i]
            try:
                q.value = os.path.join(no_gdb, "x")
                if not q.enabled:
                    continue
                tool.updateMessages(fresh)
            except Exception as e_:                              # noqa: BLE001
                warned_wrong.append((cls.__name__, q.name, "RAISED %s" % str(e_)[:120]))
                continue
            if q.hasError() and str(q.datatype) == "File":         # a file's own name refused: no run to warn of
                continue
            warned += 1
            if q.hasError() or not (q.hasWarning() and no_gdb in (q.message or "") and "does not exist" in (q.message or "")):
                warned_wrong.append((cls.__name__, q.name, "error" if q.hasError() else "", (q.message or "")[:120]))
# every output dataset of every tool, given the geodatabase itself and the feature dataset in it
gdb_wrong, gdb_asked, gdb_renamed, gdb_own, gdb_kinds = [], 0, 0, 0, {}
for cls in tools:
    tool = cls()
    for i, p in enumerate(tool.getParameterInfo() or []):
        if not (p.direction == "Output" and p.parameterType != "Derived"):
            continue
        for label_, given_, words_ in (("the geodatabase itself", gdb, "itself"),
                                       ("a feature dataset that is there", os.path.join(gdb, "fds"), "feature dataset")):
            fresh = tool.getParameterInfo()
            q = fresh[i]
            try:
                q.value = given_
                if not q.enabled:
                    continue
                if os.path.normcase(q.valueAsText or "") != os.path.normcase(given_):
                    gdb_renamed += 1                              # ArcGIS made another name of it: nothing to refuse
                    continue
                tool.updateMessages(fresh)
            except Exception as e_:                              # noqa: BLE001
                gdb_wrong.append((cls.__name__, q.name, label_, "RAISED %s" % str(e_)[:120]))
                continue
            gdb_asked += 1
            gdb_kinds[str(q.datatype)] = gdb_kinds.get(str(q.datatype), 0) + 1
            said_ = q.message or ""
            gdb_own += 0 if (words_ in said_ and "name of its own" in said_) else 1
            if not (q.hasError() and said_.strip()):
                gdb_wrong.append((cls.__name__, q.name, label_, said_[:120]))
check("in the dialog code of every tool, an output dataset given as the geodatabase ITSELF or as a feature "
      "dataset that is there already is an ERROR with a sentence, whatever its kind; a tool that had a sentence "
      "of its own for it keeps it (%d outputs asked: %s; %d in a tool's own words)"
      % (gdb_asked, sorted(gdb_kinds.items()), gdb_own),
      not gdb_wrong and gdb_asked >= 170 and gdb_kinds.get("Raster Dataset", 0) >= 80 and gdb_kinds.get("File", 0) >= 4
      and gdb_own <= gdb_asked // 5, (gdb_wrong[:8], gdb_asked, gdb_renamed, gdb_own))
check("(a feature class or a table given the geodatabase itself is another matter: ArcGIS has made Data.shp or "
      "Data.dbf of the name before any tool's code sees it, %d outputs here, and removes nothing)" % gdb_renamed,
      gdb_renamed >= 70 and "Feature Class" in gdb_kinds and "Table" in gdb_kinds, (gdb_renamed, gdb_kinds))

# the other side of it, and the one way this check could change what another tool does: a PROPER name is never
# taken for the geodatabase or the feature dataset, for any output dataset of any tool
there_fc = arcpy.management.CreateFeatureclass(gdb, "there_already", "POINT",
                                               spatial_reference=arcpy.SpatialReference(26912)).getOutput(0)
proper_wrong, proper_asked = [], 0
for cls in tools:
    tool = cls()
    for i, p in enumerate(tool.getParameterInfo() or []):
        if not (p.direction == "Output" and p.parameterType != "Derived"):
            continue
        for label_, given_ in (("a new name in the geodatabase", os.path.join(gdb, "new_output")),
                               ("a new name in the feature dataset", os.path.join(gdb, "fds", "new_output")),
                               ("the name of a dataset that is there already", there_fc),
                               ("a file in a plain folder", os.path.join(work, "new_output.tif"))):
            fresh = tool.getParameterInfo()
            q = fresh[i]
            try:
                q.value = given_
                if not q.enabled:
                    continue
                tool.updateMessages(fresh)
            except Exception as e_:                              # noqa: BLE001
                proper_wrong.append((cls.__name__, q.name, label_, "RAISED %s" % str(e_)[:120]))
                continue
            proper_asked += 1
            said_ = q.message or ""
            if any(w_ in said_ for w_ in ("is a geodatabase itself", "is a database connection itself",
                                          "is a feature dataset that is there already")):
                proper_wrong.append((cls.__name__, q.name, label_, said_[:120]))
check("and for every output dataset of every tool a PROPER name is never taken for the geodatabase or the "
      "feature dataset: a new name in the geodatabase, a new name in a feature dataset, the name of a dataset "
      "that is there already, a file in a plain folder (%d asked)" % proper_asked,
      not proper_wrong and proper_asked >= 400, (proper_wrong[:8], proper_asked))

check("every tool of the toolbox carries the check of its output places (%d tools)" % len(tools),
      not unchecked and len(tools) >= 86, unchecked[:10])
check("every workspace a tool takes as input is known to this test as a place to write to or a place to read "
      "from, so that a new one is a decision somebody makes", not unknown_ws, unknown_ws)
check("in the dialog code of every tool, every place to write to (each output dataset, and each workspace the "
      "outputs go to) is an ERROR with the sentence when it is in a GeoPackage, a mobile geodatabase or an "
      "SQLite database; a tool that had a sentence of its own for such a place keeps it (%d places asked, of "
      "kinds %s; %d in a tool's own words; %d hidden as the dialog opens)"
      % (places, sorted(kinds_seen), own_words, hidden),
      not wrong and not could_not and places >= 300 and own_words <= places // 5, (wrong[:8], could_not[:8], places))
check("and an output dataset in a file geodatabase that is not there is a WARNING that names the geodatabase, "
      "not an error, since a model may make the geodatabase before the tool runs (%d outputs asked)" % warned,
      not warned_wrong and warned >= 100, (warned_wrong[:8], warned))

# ---- 3. a tool through arcpy ---------------------------------------------------------------------------------
sr = arcpy.SpatialReference(26912)
zones = arcpy.management.CreateFeatureclass(gdb, "zones", "POLYGON", spatial_reference=sr).getOutput(0)
arcpy.management.AddFields(zones, [["Zone", "TEXT", "", 20], ["Val", "DOUBLE"]])
with arcpy.da.InsertCursor(zones, ["SHAPE@", "Zone", "Val"]) as ins:
    for n_, (x_, y_) in enumerate(((0, 0), (100, 0), (0, 100), (100, 100))):
        ring = arcpy.Array([arcpy.Point(400000 + x_ + dx, 3900000 + y_ + dy)
                            for dx, dy in ((0, 0), (90, 0), (90, 90), (0, 90), (0, 0))])
        ins.insertRow((arcpy.Polygon(ring, sr), "ab"[n_ % 2], float(n_ + 1)))


def listed(database):
    was_ = arcpy.env.workspace
    arcpy.env.workspace = database
    try:
        return sorted((arcpy.ListTables() or []) + (arcpy.ListFeatureClasses() or []))
    finally:
        arcpy.env.workspace = was_


def asked(out_table):
    """What a script is told when it asks Weighted Summary Statistics for this table, with EVERY message of
    the run, and how long the call took."""
    t0_ = time.time()
    try:
        arcpy.jenness.WeightedSummaryStatistics(zones, "Val", "Zone", out_table)
        return "RAN", time.time() - t0_
    except Exception as e_:                                      # noqa: BLE001
        return " ".join(("%s %s" % (e_, arcpy.GetMessages())).split()), time.time() - t0_


ran, _t = asked(os.path.join(gdb, "w_ref"))
work_words = arcpy.GetMessages()
before = {d_: listed(d_) for d_ in (pack, mobile, lite)}
told = {label_: asked(os.path.join(d_, "w"))[0]
        for label_, d_ in (("a GeoPackage", pack), ("a mobile geodatabase", mobile), ("an SQLite database", lite))}
check("from a script: Weighted Summary Statistics asked for a table in a GeoPackage, a mobile geodatabase or an "
      "SQLite database is refused with the sentence, no word of its work is among the messages (a run that "
      "works begins by saying its weight basis), and nothing is added to the database",
      ran == "RAN" and "Weight basis" in work_words
      and all(k_ in v_ and "does not write into" in v_ and "Weight basis" not in v_ for k_, v_ in told.items())
      and {d_: listed(d_) for d_ in (pack, mobile, lite)} == before,
      ({k_: v_[:260] for k_, v_ in told.items()}, ran[:200]))
told_gone, took = asked(os.path.join(no_gdb, "w"))
check("from a script: a table asked for in a file geodatabase that is not there stops the run BEFORE its work, "
      "with the tool's own sentence that names the geodatabase (the run did all its work and ended in ArcGIS's "
      "ERROR 000732); the geodatabase is not made",
      "cannot be written: the geodatabase" in told_gone and no_gdb in told_gone and "000732" not in told_gone
      and "Weight basis" not in told_gone and not os.path.exists(no_gdb), (told_gone[:400], round(took, 2)))
told_folder = asked(os.path.join(so_named, "w.dbf"))[0]
check("and a plain FOLDER merely named like a GeoPackage is a folder still: the table is written there",
      told_folder == "RAN" and os.path.isfile(os.path.join(so_named, "w.dbf")), told_folder[:300])

# the geodatabase itself as an output raster and as an output file, through arcpy, with replacing allowed: the
# case in which ArcGIS deletes the whole geodatabase before the tool's code runs
import numpy as np  # noqa: E402

keep = arcpy.management.CreateFileGDB(work, "keep.gdb").getOutput(0)
kept_fc = arcpy.management.CreateFeatureclass(keep, "parcels", "POINT", spatial_reference=sr).getOutput(0)
kept_fds = arcpy.management.CreateFeatureDataset(keep, "surveys", sr).getOutput(0)
kept_fc2 = arcpy.management.CreateFeatureclass(kept_fds, "plots", "POINT", spatial_reference=sr).getOutput(0)
density = os.path.join(work, "density.tif")
arcpy.NumPyArrayToRaster(np.random.default_rng(3).random((40, 50)).astype("float32"),
                         arcpy.Point(400000, 3900000), 10, 10).save(density)
arcpy.management.DefineProjection(density, sr)


def told_of(call):
    try:
        call()
        return "RAN"
    except Exception as e_:                                      # noqa: BLE001
        return " ".join(("%s %s" % (e_, arcpy.GetMessages())).split())


def all_there():
    return (os.path.isdir(keep) and arcpy.Exists(kept_fc) and arcpy.Exists(kept_fds) and arcpy.Exists(kept_fc2))


arcpy.env.overwriteOutput = True
ok_run = told_of(lambda: arcpy.jenness.KernelDensityProportion(density, os.path.join(work, "proportion.tif")))
as_raster = told_of(lambda: arcpy.jenness.KernelDensityProportion(density, keep))
there_1 = all_there()
as_file = told_of(lambda: arcpy.jenness.AccuracySampleSize(n_classes=5, out_report=keep))
there_2 = all_there()
as_fds = told_of(lambda: arcpy.jenness.KernelDensityProportion(density, kept_fds))
there_3 = all_there()
check("from a script, with existing datasets allowed to be replaced: a geodatabase given by itself as an output "
      "RASTER is refused with the sentence, and the geodatabase, its feature class, its feature dataset and the "
      "feature class in that are all still there (the same tool writes a raster when given a raster's name)",
      ok_run == "RAN" and "is a geodatabase itself" in as_raster and keep in as_raster and there_1,
      (ok_run[:200], as_raster[:300], there_1))
check("... given as an output FILE (a report) it is refused as well, by ArcGIS's own check of the kind of file "
      "(a report is a .txt) or by the sentence, and everything is still there",
      ("000814" in as_file or "is a geodatabase itself" in as_file) and "number of classes" not in as_file and there_2,
      (as_file[:300], there_2))
check("... and a feature dataset that is there, given as an output raster, is refused and still there with its "
      "feature class", "is a feature dataset that is there already" in as_fds and there_3, (as_fds[:300], there_3))

print("\n%d passed, %d failed" % (passed, failed))
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
