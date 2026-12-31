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


"""PRISM Climate Data, the tool as ArcGIS runs it (the class PRISMClimateData of the toolbox).

What the independent review of 25 December 2026 found, and what is tested here, lives between ArcGIS and the
tool and not in the engine: ArcGIS deletes an existing OUTPUT dataset before a tool's own code starts, so a run
that then failed, was refused or was cancelled had already destroyed the netCDF file of an earlier run of the
same name, though the help said twice that it never would. The file's path is now an INPUT of the tool, the
engine writes the new file beside the earlier one and swaps the two only when the new file is whole, and a
derived output gives the file that was written.

The tool is run by ArcGIS itself, from a COPY of the toolbox whose engine is pointed at a web server on this
computer, with its settings file and its default folder inside the test's own folder (the tool reloads its
engine before every run, so the copy's engine file itself carries those). The grids are made up and are in
the folder of downloads beforehand. Nothing reaches PRISM or any other computer: the suite stops with a
failure if anything tries. The engine has its own suite, prism_climate_test.py.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B prism_climate_dialog_test.py
"""
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import time
import zipfile

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

gdal.UseExceptions()
arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="prism_dialog_")
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


# ---- a stand-in for PRISM that has no grid to give: a run that needs one fails, as a run does when PRISM is down
web = StandIn()
web.answer(None, status=503, body=b"Service Unavailable")

# ---- a copy of the toolbox whose engine asks the stand-in, and keeps its settings in the test's folder
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
with io.open(os.path.join(copy_dir, "prism_climate.py"), "a", encoding="utf-8", newline="\n") as fh:
    fh.write("\n\n# (added by prism_climate_dialog_test.py to its own copy: the stand-in's address, no pause, and a\n"
             "# settings file and default folder that are the test's own)\n"
             "SERVICE = %r\nLISTING = %r\nPAUSE = 0.0\n\n\n"
             "def settings_path():\n    return %r\n\n\n"
             "def default_folder():\n    return %r\n"
             % (web.url + "prism/data/get/", web.url + "time_series/us/",
                os.path.join(work, "appdata", "prism_settings.json"), os.path.join(work, "home", "PRISM_downloads")))
sys.path.insert(0, copy_dir)
pyt_path = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_path)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import prism_climate as C  # noqa: E402  (the copy's engine)

check("the engine under test is the copy's, and it asks the stand-in",
      os.path.normcase(os.path.dirname(os.path.abspath(C.__file__))) == os.path.normcase(copy_dir)
      and C.SERVICE.startswith(web.url), (C.__file__, C.SERVICE))


# ---- made-up grids, already in the folder of downloads -----------------------------------------------------------
def write_zip(path, resolution, code, token):
    g = C.GRIDS[resolution]
    name = "prism_{}_us_{}_{}".format(code, g["tag"], token)
    tif = os.path.join(work, name + ".tif")
    ds = gdal.GetDriverByName("GTiff").Create(tif, g["cols"], g["rows"], 1, gdal.GDT_Float32, ["COMPRESS=LZW", "TILED=YES"])
    cell = 1.0 / g["per_degree"]
    ds.SetGeoTransform((C.WEST, cell, 0, C.NORTH, 0, -cell))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(4269)
    ds.SetProjection(sr.ExportToWkt())
    rows, cols = np.mgrid[0:g["rows"], 0:g["cols"]]
    ds.GetRasterBand(1).WriteArray(((int(token) % 97) + (rows % 50) * 0.5 + (cols % 40) * 0.01).astype("float32"))
    ds.GetRasterBand(1).SetNoDataValue(-9999.0)
    ds = None
    if not os.path.isdir(os.path.dirname(path)):
        os.makedirs(os.path.dirname(path))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tif, name + ".tif")
        z.writestr(name + ".info.txt", "PRISM_DATASET_FILENAME: {}.tif\nPRISM_DATASET_CREATE_DATE: 20200817-0147\n"
                   "PRISM_DATASET_TYPE: an81/r1812\nPRISM_DATASET_VERSION: M3\n".format(name))
    os.remove(tif)


store = os.path.join(work, "PRISM_store")
for token_ in ("201901", "201902"):
    write_zip(C.kept_path(store, "an", C.RES_4KM, "ppt", token_), C.RES_4KM, "ppt", token_)

area = os.path.join(work, "area.shp")
arcpy.management.CreateFeatureclass(work, "area.shp", "POINT", spatial_reference=arcpy.SpatialReference(4269))
with arcpy.da.InsertCursor(area, ["SHAPE@XY"]) as cur:
    cur.insertRow([(-112.0, 35.0)])
    cur.insertRow([(-111.3, 35.7)])

# ---- the parameters ------------------------------------------------------------------------------------------------
tool = pyt.PRISMClimateData()
params = tool.getParameterInfo()
names = [p.name for p in params]
check("parameters: the inputs are in the order they always were, and the file written is the first of the outputs",
      names == ["study_area", "extent", "variables", "time_step", "year_from", "year_to", "date_from", "date_to", "months",
                "resolution", "dataset", "out_netcdf", "download_folder", "margin_cells", "keep_downloads", "max_download_gb",
                "out_file", "time_steps_written", "out_layers", "out_group"], names)
P0 = {p.name: p for p in params}
check("parameters: the output file's path is an INPUT (ArcGIS deletes an existing output before the tool runs)",
      P0["out_netcdf"].direction == "Input" and P0["out_netcdf"].parameterType == "Required",
      (P0["out_netcdf"].direction, P0["out_netcdf"].parameterType))
check("parameters: the file written is a derived output", "out_file" in P0 and P0["out_file"].direction == "Output"
      and P0["out_file"].parameterType == "Derived")


# ---- the dialog's messages on the output box -----------------------------------------------------------------------
def said(path, overwrite=True):
    """(severity, message) of the output box for a path, after the dialog's messages have been worked out."""
    t_ = pyt.PRISMClimateData()
    ps = t_.getParameterInfo()
    P_ = {p.name: p for p in ps}
    P_["study_area"].value = area
    P_["out_netcdf"].value = path
    was = arcpy.env.overwriteOutput
    try:
        arcpy.env.overwriteOutput = overwrite
        t_.updateMessages(ps)
    finally:
        arcpy.env.overwriteOutput = was
    p = P_["out_netcdf"]
    return ("error" if p.hasError() else "warning" if p.hasWarning() else "", p.message or "")


exists = os.path.join(work, "exists.nc")
with open(exists, "wb") as f:
    f.write(b"AN EARLIER RUN'S FILE")
check("dialog: a new name is neither an error nor a warning", said(os.path.join(work, "new_name.nc")) == ("", ""),
      said(os.path.join(work, "new_name.nc")))
s_ = said(exists)
check("dialog: a file that exists is a warning that says when it is replaced",
      s_[0] == "warning" and "replaces it when the new file is whole" in s_[1] and "leaves it as it is" in s_[1], s_)
with open(exists, "rb") as held:
    s_ = said(exists)
    check("dialog: a file that is open in a program is a warning that the run would stop at its start",
          s_[0] == "warning" and "open in a program" in s_[1] and "stop at its start" in s_[1], s_)
s_ = said(exists, overwrite=False)
check("dialog: where ArcGIS is set not to replace existing datasets, a file that exists is an error",
      s_[0] == "error" and "already exists" in s_[1], s_)
s_ = said(os.path.join(work, "wrong.tif"))
check("dialog: a name that is not a netCDF file is an error", s_[0] == "error" and ".nc" in s_[1], s_)
s_ = said(os.path.join(work, "no_such_folder", "a.nc"))
check("dialog: a folder that is not there is an error", s_[0] == "error" and "does not exist" in s_[1], s_)
check("dialog: the file that exists was not touched by any of this", open(exists, "rb").read() == b"AN EARLIER RUN'S FILE")

# ---- the tool, run by ArcGIS --------------------------------------------------------------------------------------
arcpy.ImportToolbox(pyt_path)


def run(out, months="1;2", **more):
    """Runs the tool through ArcGIS. Returns (result or None, the messages)."""
    try:
        r_ = arcpy.PRISMClimateData_jenness(study_area=area, variables=[C.LABELS[0]], time_step=C.STEP_MONTHLY,
                                            year_from=2019, year_to=2019, months=months, out_netcdf=out,
                                            download_folder=store, **more)
        return r_, r_.getMessages()
    except Exception as e:                                       # noqa: BLE001
        return None, arcpy.GetMessages() + "\n" + str(e)


def in_use(path):
    """True when a program has the file open: Windows refuses to rename an open file, also to its own name."""
    try:
        os.rename(path, path)
        return False
    except OSError:
        return True


def beside(path):
    return sorted(n for n in os.listdir(os.path.dirname(path)) if n.startswith(os.path.basename(path)[:-3]))


# a file that is open in a program, and that no layer of the tool's shows: the run stops before it asks PRISM for anything
with open(exists, "rb") as held:
    r0, m0 = run(exists, months="1;2;3")
check("a file open in another program: the run stops and says what to do",
      r0 is None and "is open in another program" in m0 and "another name" in m0 and "Traceback" not in m0, m0[-700:])
check("a file open in another program: PRISM was asked for nothing, and the file is as it was",
      len(web.requests) == 0 and open(exists, "rb").read() == b"AN EARLIER RUN'S FILE", web.requests)

# a new name
out1 = os.path.join(work, "run", "climate.nc")
os.makedirs(os.path.dirname(out1))
r1, m1 = run(out1)
check("a new name: the tool runs, and the file is written", r1 is not None and os.path.isfile(out1), m1[-600:])
check("a new name: result.getOutput(0) is the file, as it always was",
      r1 is not None and os.path.normcase(str(r1.getOutput(0))) == os.path.normcase(out1), r1 and r1.getOutput(0))
check("a new name: the time steps written are the second output", r1 is not None and str(r1.getOutput(1)) == "2",
      r1 and r1.getOutput(1))
check("a new name: every grid was in the folder, so PRISM was asked for nothing", len(web.requests) == 0, web.requests)
first = open(out1, "rb").read()
first_side = dict((n, open(os.path.join(os.path.dirname(out1), n), "rb").read()) for n in beside(out1))
check("a new name: the statistics and the metadata are beside the file",
      "climate.nc.aux.xml" in first_side and "climate.nc.xml" in first_side, sorted(first_side))
check("a new name: the layer the tool made keeps the file open, as a layer of a map does in ArcGIS Pro",
      arcpy.Exists("climate_ppt") and in_use(out1) is True, arcpy.Exists("climate_ppt"))

# The layer is gone (as when ArcGIS Pro has been closed and opened again, or the layer removed), so nothing holds
# the file: this is where the tool of before 25 December 2026 lost the earlier run's file.
arcpy.management.Delete("climate_ppt")
check("the layer removed: the file is free and is as it was", in_use(out1) is False and open(out1, "rb").read() == first)

# the same name, and a run that fails: it asks for a month that is not in the folder, and PRISM is down
r2, m2 = run(out1, months="1;2;3")
check("the same name, a run that fails: the run fails with PRISM's error and no traceback",
      r2 is None and "returned an error (503)" in m2 and "Traceback" not in m2, m2[-600:])
check("the same name, a run that fails: THE EARLIER FILE IS AS IT WAS, with its statistics and its metadata",
      os.path.isfile(out1) and open(out1, "rb").read() == first
      and dict((n, open(os.path.join(os.path.dirname(out1), n), "rb").read()) for n in beside(out1)) == first_side,
      beside(out1))
check("the same name, a run that fails: no working file is left", not [n for n in beside(out1) if n.endswith(".part")], beside(out1))

# the same name, and a run that is refused by the tool's own check (more to download than is allowed)
r3, m3 = run(out1, months="1;2;3", max_download_gb=0.001)
check("the same name, a run that is refused: refused, and the earlier file is as it was",
      r3 is None and "more than the" in m3 and os.path.isfile(out1) and open(out1, "rb").read() == first, m3[-400:])

# the same name, and a run that succeeds
r5, m5 = run(out1, months="1")
check("the same name, a run that succeeds: the file is replaced, and getOutput(0) is still the name asked for",
      r5 is not None and os.path.normcase(str(r5.getOutput(0))) == os.path.normcase(out1) and str(r5.getOutput(1)) == "1"
      and os.path.isfile(out1) and open(out1, "rb").read() != first, m5[-400:])
check("the same name, a run that succeeds: nothing is left beside it but its statistics and its metadata",
      beside(out1) == ["climate.nc", "climate.nc.aux.xml", "climate.nc.xml"], beside(out1))

# the same name once more, in the same session: the layer of the run before keeps the file open. The tool
# removes the layer it made itself, when the new file is whole, and replaces the file.
check("the same name again: the layer of the run before keeps the file open", in_use(out1) is True)
r7, m7 = run(out1, months="1;2")
check("the same name again, with the tool's own layer on the file: the run goes through and the file is replaced",
      r7 is not None and os.path.normcase(str(r7.getOutput(0))) == os.path.normcase(out1) and str(r7.getOutput(1)) == "2",
      m7[-700:])
check("the same name again: the run says which layer it removed, and nothing is left beside the file",
      "climate_ppt (a layer of this Python session)" in m7 and "removed so that the file could be replaced" in m7
      and beside(out1) == ["climate.nc", "climate.nc.aux.xml", "climate.nc.xml"], (m7[-900:], beside(out1)))
check("the same name again: the new file has a layer again", arcpy.Exists("climate_ppt"))

# the same name, the tool's own layer on the file, and a run that fails: the file AND the layer are as they were
before_fail = open(out1, "rb").read()
r8, m8 = run(out1, months="1;2;3")
check("the same name, the tool's layer on the file, a run that fails: the file and its layer are as they were",
      r8 is None and "returned an error (503)" in m8 and open(out1, "rb").read() == before_fail and arcpy.Exists("climate_ppt"),
      m8[-500:])

# where ArcGIS is set not to replace existing datasets
second = open(out1, "rb").read()
arcpy.env.overwriteOutput = False
try:
    r6, m6 = run(out1)
finally:
    arcpy.env.overwriteOutput = True
check("replacing not allowed in ArcGIS: the run is refused, and the file is as it was",
      r6 is None and "already exists" in m6 and open(out1, "rb").read() == second, m6[-400:])

check("the settings file of the Windows user was not written: the copy kept its own",
      not os.path.exists(C.settings_path()) or os.path.normcase(C.settings_path()).startswith(os.path.normcase(work)),
      C.settings_path())

# ---- in ArcGIS Pro, more than two layers of a run go to the map as ONE group layer (Jeff, 30 December 2026) --------
import json  # noqa: E402
import types  # noqa: E402

check("outside ArcGIS Pro there is no map: four values come back, the third names the run's layer as it always did, "
      "and the fourth (the group layer) is empty",
      r1 is not None and r1.outputCount == 4 and str(r1.getOutput(2)) == "climate_ppt" and not str(r1.getOutput(3) or ""),
      r1 and (r1.outputCount, r1.getOutput(2), r1.getOutput(3)))

FOUR = [v_.code for v_ in C.VARIABLES[:4]]                     # the first four of the tool's list, in its order
for code_ in FOUR[1:]:
    for token_ in ("201901", "201902"):
        write_zip(C.kept_path(store, "an", C.RES_4KM, code_, token_), C.RES_4KM, code_, token_)


class Msgs(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, text):
        self.lines.append(("message", str(text)))

    def addWarningMessage(self, text):
        self.lines.append(("warning", str(text)))

    def addErrorMessage(self, text):
        self.lines.append(("error", str(text)))

    def all(self, kind=None):
        return " | ".join(t for k, t in self.lines if kind in (None, k))


def run_direct(out, codes):
    """The tool's own code, run on the module of the copy (not by ArcGIS), so that a map can be pretended."""
    tool_ = pyt.PRISMClimateData()
    params_ = tool_.getParameterInfo()
    P_ = {p.name: p for p in params_}
    P_["study_area"].value = area
    P_["variables"].values = [C.BY_CODE[c_].label for c_ in codes]
    P_["time_step"].value = C.STEP_MONTHLY
    P_["year_from"].value = 2019
    P_["year_to"].value = 2019
    P_["months"].values = [1, 2]
    P_["out_netcdf"].value = out
    P_["download_folder"].value = store
    tool_.updateParameters(params_)
    msgs_ = Msgs()
    tool_.execute(params_, msgs_)
    return P_, msgs_


class PretendMap(object):
    name = "Map"

    def __init__(self, names_):
        self.names = list(names_)

    def listLayers(self):
        return [types.SimpleNamespace(name=n_, longName=n_, isGroupLayer=False) for n_ in self.names]

    def listTables(self):
        return []


def group_folders():
    return set(f_ for f_ in os.listdir(tempfile.gettempdir()) if f_.startswith("prism_layers_"))


folders_before = group_folders()
GROUP = "PRISM, Jan 2019 to Feb 2019"
real_importlib, real_maps, real_group = pyt.importlib, C.project_maps, C.layers_as_group
pyt.importlib = types.SimpleNamespace(reload=lambda module: module)       # the engine is not loaded afresh: the map stays
C.project_maps = lambda: [PretendMap([GROUP, "World Topographic Map"])]
try:
    requests_before = len(web.requests)
    out4 = os.path.join(work, "run", "grouped.nc")
    P4, m4 = run_direct(out4, FOUR)
    group_file = str(P4["out_group"].valueAsText or "")
    check("in ArcGIS Pro (pretended), a run of four variables: the tool gives ONE group layer file, and no single layers",
          m4.all("error") == "" and os.path.isfile(out4) and os.path.basename(group_file) == "PRISM_layers.lyrx"
          and os.path.isfile(group_file) and not P4["out_layers"].valueAsText and len(web.requests) == requests_before,
          "%r %r %s" % (group_file, P4["out_layers"].valueAsText, m4.all()[-400:]))
    check("... the messages name the group, by PRISM and the months of the file, with (2) since the map has a layer of "
          "that name, and the layer at its top",
          ("For the map: one group layer, %s (2), with the run's 4 layers. grouped_%s is at the top with its legend "
           "open; the layers below it are closed." % (GROUP, FOUR[0])) in m4.all(), m4.all()[-500:])
    if os.path.isfile(group_file):
        with open(group_file, encoding="utf-8") as fh_:
            doc_ = json.load(fh_)
        check("... the file holds the group and the four layers under the file's name, in the order of the tool's list "
              "of variables (precipitation first); the group and its top layer are open, the others closed",
              FOUR[0] == "ppt" and [x_["name"] for x_ in doc_["layerDefinitions"]] == [GROUP + " (2)"] + [
                  "grouped_" + c_ for c_ in FOUR]
              and [x_["expanded"] for x_ in doc_["layerDefinitions"]] == [True, True, False, False, False],
              str([(x_["name"], x_["expanded"]) for x_ in doc_["layerDefinitions"]]))
        file_ = arcpy.mp.LayerFile(group_file)
        got_ = file_.listLayers()
        cims_ = [x_.getDefinition("V3") for x_ in got_]
        check("... ArcGIS reads the file as ONE group with the four layers, every one sound, a raster layer with its "
              "time, each showing its own variable of the netCDF file by the file's whole path",
              [x_.longName for x_ in got_] == [GROUP + " (2)"] + [GROUP + " (2)\\grouped_" + c_ for c_ in FOUR]
              and got_[0].isGroupLayer and not any(x_.isBroken for x_ in got_)
              and all(x_.isRasterLayer and x_.supports("TIME") for x_ in got_[1:])
              and all(out4.lower() in c_.dataConnection.dataset.lower()
                      and ("<String>%s</String>" % code_) in c_.dataConnection.dataset
                      for c_, code_ in zip(cims_[1:], FOUR)), str([x_.longName for x_ in got_]))
        del file_, got_, cims_
    out2 = os.path.join(work, "run", "pair.nc")
    P2, m2 = run_direct(out2, FOUR[:2])
    check("... a run of two variables is not grouped: its two layers are given singly, as before",
          m2.all("error") == "" and not P2["out_group"].valueAsText and "For the map" not in m2.all()
          and str(P2["out_layers"].valueAsText).split(";") == ["pair_" + c_ for c_ in FOUR[:2]],
          "%r %s" % (P2["out_layers"].valueAsText, m2.all()[-300:]))

    def refuses(*a_, **k_):
        raise RuntimeError("no group today")

    C.layers_as_group = refuses
    out3 = os.path.join(work, "run", "single.nc")
    P3, m3 = run_direct(out3, FOUR)
    check("... where the group cannot be made, the run does not fail: the layers are given singly, as before",
          m3.all("error") == "" and not P3["out_group"].valueAsText and "For the map" not in m3.all()
          and str(P3["out_layers"].valueAsText).split(";") == ["single_" + c_ for c_ in FOUR], m3.all()[-300:])
finally:
    pyt.importlib, C.project_maps, C.layers_as_group = real_importlib, real_maps, real_group
for n_ in ["pair_" + c_ for c_ in FOUR[:2]] + ["single_" + c_ for c_ in FOUR]:
    try:
        arcpy.management.Delete(n_)                              # the layers of this session, by name
    except Exception:                                            # noqa: BLE001
        pass
del P4, P2, P3
for f_ in group_folders() - folders_before:                      # the folders of layer files this suite made
    shutil.rmtree(os.path.join(tempfile.gettempdir(), f_), ignore_errors=True)
web.close()
# ---- daily dates of which none is in the months chosen (independent review, 2026-12-25) ---------------------------
import datetime  # noqa: E402


def months_said(first, last, months):
    """(severity, message) of the Months box for daily dates."""
    t_ = pyt.PRISMClimateData()
    ps = t_.getParameterInfo()
    P_ = {p.name: p for p in ps}
    P_["study_area"].value = area
    P_["time_step"].value = C.STEP_DAILY
    P_["date_from"].value = first
    P_["date_to"].value = last
    P_["months"].values = months
    P_["out_netcdf"].value = os.path.join(work, "months.nc")
    try:
        t_.updateMessages(ps)
    except Exception as e_:                                      # noqa: BLE001
        return ("program error", repr(e_))
    p = P_["months"]
    return ("error" if p.hasError() else "warning" if p.hasWarning() else "", p.message or "")


m_ = months_said(datetime.datetime(2020, 1, 1), datetime.datetime(2020, 3, 31), [6, 7, 8])
check("dialog: daily dates of which none is in the months chosen: an error on the months that says so",
      m_[0] == "error" and "is in the months chosen (June, July, August)" in m_[1], m_)
m_ = months_said(datetime.datetime(2020, 1, 1), datetime.datetime(2020, 6, 30), [6, 7, 8])
check("dialog: daily dates with a day in the months chosen: no error", m_[0] == "", m_)
m_ = months_said(datetime.datetime(2020, 1, 1), datetime.datetime(2020, 3, 31), None)
check("dialog: daily dates and no months chosen (all of them): no error", m_[0] == "", m_)

check("nothing reached another computer", guard.attempts == [], guard.attempts)
guard.stop()
print("\n%d passed, %d failed" % (passed, failed))
try:
    shutil.rmtree(work)
except OSError:
    pass
sys.exit(1 if failed else 0)
