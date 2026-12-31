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

"""Gridded Wind Data, the tool's dialog (the class GriddedWindData of the toolbox): its parameters, what it
hides and suggests, what it says before a run, and the run itself, on the tool's own real arcpy.Parameter
objects and then through ArcGIS. Nothing here touches NASA POWER, gridMET's server or NOAA: a stand-in on this
computer answers in their place (wind_stand_in.py). The engine has its own suite, gridded_wind_test.py.

A COPY of the toolbox is loaded, as in every test that loads it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B gridded_wind_dialog_test.py
"""
import datetime
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="wind_dialog_")
passed = failed = 0
D = datetime.date
DT = datetime.datetime
EPOCH = D(1900, 1, 1)


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import gridded_wind as W  # noqa: E402    (the copy's)
from wind_stand_in import Fake, expect, read_out  # noqa: E402

# ---- study areas --------------------------------------------------------------------------------------------------
gdb = arcpy.management.CreateFileGDB(work, "areas.gdb")[0]
sr14 = arcpy.SpatialReference(26914)                          # UTM zone 14 north: metres, east Kansas


def polygon(name, x, y, side, sr=sr14):
    path = arcpy.management.CreateFeatureclass(gdb, name, "POLYGON", spatial_reference=sr)[0]
    with arcpy.da.InsertCursor(path, ["SHAPE@"]) as cur:
        cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x, y), arcpy.Point(x + side, y), arcpy.Point(x + side, y + side),
                                                  arcpy.Point(x, y + side)]), sr)])
    return path


corner = arcpy.PointGeometry(arcpy.Point(-96.9, 38.3), arcpy.SpatialReference(4326)).projectAs(sr14).firstPoint
AREA = polygon("area", corner.X, corner.Y, 30000.0)             # 30 km square whose south-west corner is 96.9 W, 38.3 N
EMPTY = arcpy.management.CreateFeatureclass(gdb, "empty", "POLYGON", spatial_reference=sr14)[0]
with arcpy.da.SearchCursor(AREA, ["SHAPE@"]) as cur_:
    ext_ = next(cur_)[0].projectAs(arcpy.SpatialReference(4326)).extent
WINDOW = W.window_for_box(W.POWER, (ext_.XMin, ext_.YMin, ext_.XMax, ext_.YMax))     # its cells, and one more all round
folder = os.path.join(work, "out")
os.makedirs(folder)


# ---- the dialog, pass by pass ---------------------------------------------------------------------------------------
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


class Dialog(object):
    """The tool's dialog code run pass by pass, as ArcGIS runs it."""

    def __init__(self, **given):
        self.tool = pyt.GriddedWindData()
        self.params = [Pass(p_, False, True) for p_ in self.tool.getParameterInfo()]
        self.P = {p_.name: p_ for p_ in self.params}
        self.tool.updateParameters(self.params)
        if given:
            self.change(**given)

    def change(self, **values):
        for p_ in self.params:
            p_.hasBeenValidated = p_.name not in values
        for name_, value_ in values.items():
            self.P[name_].value = value_
            self.P[name_].altered = value_ is not None
        self.tool.updateParameters(self.params)
        for p_ in self.params:
            p_.hasBeenValidated = True
        return self

    def said(self):
        """{parameter: (severity, message)} after the dialog's messages have been worked out."""
        for p_ in self.params:
            p_.clearMessage()
        self.tool.updateMessages(self.params)
        got = {}
        for p_ in self.params:
            if p_.hasError():
                got[p_.name] = ("error", p_.message)
            elif p_.hasWarning():
                got[p_.name] = ("warning", p_.message)
        return got


GOOD = dict(study_area=AREA, date_from=DT(2025, 1, 30), date_to=DT(2025, 2, 2), out_netcdf=os.path.join(folder, "wind.nc"))
QS = dict(GOOD, source=W.QUIKSCAT.label, date_from=DT(2005, 1, 1), date_to=DT(2005, 1, 9))
WGS84 = arcpy.SpatialReference(4326)

# ---- the parameters ---------------------------------------------------------------------------------------------------
arcpy.env.workspace = None
d = Dialog()
names = [p_.name for p_ in d.params]
check("parameters: these, in this order", names == [
    "study_area", "extent", "source", "time_step", "date_from", "date_to", "out_netcdf", "max_output_gb", "max_requests",
    "plan_only", "out_file", "time_steps_written", "run_summary", "out_layers", "out_group"], str(names))
check("parameters: none asks for an account, a key or a password (the sources need none)", not any(
    w in (p_.name + " " + p_.displayName).lower() for p_ in d.params for w in ("key", "token", "password", "account", "user")))
check("parameters: what the tool starts with", d.P["source"].valueAsText == W.POWER.label == W.DEFAULT_SOURCE
      and d.P["time_step"].valueAsText == "Daily" and d.P["max_output_gb"].value == W.DEFAULT_MAX_GB == 2.0
      and d.P["max_requests"].value == W.POWER.max_requests == 2500 and not d.P["plan_only"].value
      and d.P["date_from"].value is None and d.P["date_to"].value is None)
check("parameters: the sources offered are the engine's six, each with its comment in the choice itself",
      d.P["source"].filter.list == list(W.LABELS) and len(W.LABELS) == 6
      and sum("historic" in s for s in d.P["source"].filter.list) == 2
      and sum("ocean" in s for s in d.P["source"].filter.list) == 4)
# the limit on the requests is the source's own until a number is given (Jeff, 30 December 2026)
d2 = Dialog()
first_ = d2.P["max_requests"].value
d2.change(source=W.GRIDMET.label)
second_ = d2.P["max_requests"].value
d2.change(source=W.QUIKSCAT.label, date_from=DT(2005, 1, 1), date_to=DT(2005, 1, 9))
third_ = d2.P["max_requests"].value
d2.change(source=W.POWER.label)
check("parameters: the most requests of a run follows the source: 2,500 for NASA POWER, 120 for gridMET and for NOAA",
      (first_, second_, third_, d2.P["max_requests"].value) == (2500, 120, 120, 2500),
      str((first_, second_, third_, d2.P["max_requests"].value)))
d2.change(max_requests=300)
d2.change(source=W.GRIDMET.label)
kept_ = d2.P["max_requests"].value
d2.change(source=W.POWER.label)
check("... a number that was GIVEN is never changed by a change of source",
      (kept_, d2.P["max_requests"].value) == (300, 300), str((kept_, d2.P["max_requests"].value)))
d2.change(max_requests=None)
again_ = d2.P["max_requests"].value
d2.change(source=W.GRIDMET.label)
check("... and a box that is emptied gets the source's number again",
      (again_, d2.P["max_requests"].value) == (2500, 120), str((again_, d2.P["max_requests"].value)))
check("parameters: the limits and the look before the run are in one group, which may stay closed (each has a value)",
      {p_.name for p_ in d.params if p_.category} == {"max_output_gb", "max_requests", "plan_only"}
      and len({p_.category for p_ in d.params if p_.category}) == 1)
check("parameters: the name of the netCDF file is an INPUT of the tool, so that ArcGIS does not delete an earlier file "
      "of that name before the run; five values are given back, the file written first",
      d.P["out_netcdf"].direction == "Input" and [p_.name for p_ in d.params if p_.parameterType == "Derived"]
      == ["out_file", "time_steps_written", "run_summary", "out_layers", "out_group"]
      and [p_.name for p_ in d.params if p_.direction == "Output"][0] == "out_file")
check("the tool is in the toolbox's list and in the Data Tools toolset", pyt.GriddedWindData in pyt.Toolbox().tools
      and pyt.GriddedWindData().category == "Data Tools" and pyt.GriddedWindData().label == "Gridded Wind Data")
check("the tool's outputs are checked for where they are written, as every tool's are",
      bool(pyt.GriddedWindData.__dict__.get("outputs_checked")))
check("the tool's description says the direction is the one the wind comes FROM",
      "comes FROM" in pyt.GriddedWindData().description and "never resampled" in pyt.GriddedWindData().description)

# ---- the time steps follow the source ---------------------------------------------------------------------------------
check("time steps: NASA POWER has days and months", d.P["time_step"].filter.list == ["Daily", "Monthly"])
d.change(source=W.QUIKSCAT.label)
check("time steps: a satellite has NOAA's 3-day composites as well",
      d.P["time_step"].filter.list == ["Daily", "3-day", "Monthly"] and d.P["time_step"].valueAsText == "Daily")
d.change(time_step="3-day")
check("time steps: the 3-day step of a satellite is no error", "time_step" not in d.said(), str(d.said()))
d.change(source=W.GRIDMET.label)
s = d.said()
check("time steps: a step that was GIVEN is never changed by the dialog; where the source has none, its box says why",
      d.P["time_step"].valueAsText == "3-day" and d.P["time_step"].filter.list == ["Daily", "Monthly"]
      and s.get("time_step", ("", ""))[0] == "error" and "gridMET has no 3-day time step" in s["time_step"][1]
      and "only the three satellites" in s["time_step"][1], str(s))
for label in W.LABELS:
    d.change(source=label)
    check("time steps: the list of " + label, d.P["time_step"].filter.list == list(W.source_from(label).steps))

# ---- what is hidden and what is suggested ---------------------------------------------------------------------------
d = Dialog()
check("no workspace folder: no name is suggested", not d.P["out_netcdf"].valueAsText)
arcpy.env.workspace = gdb
d = Dialog()
check("the output is suggested beside the workspace's geodatabase, never in it",
      d.P["out_netcdf"].valueAsText == os.path.join(work, "Gridded_wind.nc"), d.P["out_netcdf"].valueAsText)
with open(os.path.join(work, "Gridded_wind.nc"), "wb") as fh:
    fh.write(b"an earlier file")
d = Dialog()
check("a name that is taken is not suggested", d.P["out_netcdf"].valueAsText == os.path.join(work, "Gridded_wind_2.nc"))
os.remove(os.path.join(work, "Gridded_wind.nc"))
arcpy.env.workspace = None
d = Dialog(**GOOD)
d.change(plan_only=True)
check("a look before the run: the output file is hidden AND EMPTIED, though the user gave it (ArcGIS deletes the file "
      "a hidden output names)", not d.P["out_netcdf"].enabled and not d.P["out_netcdf"].valueAsText)
check("a look before the run needs no output file", "out_netcdf" not in d.said(), str(d.said()))
d.change(plan_only=False)
check("the look switched off: the output file is shown again, and asked for", d.P["out_netcdf"].enabled
      and d.said().get("out_netcdf", ("", ""))[0] == "error")

# ---- what the dialog says ---------------------------------------------------------------------------------------------
d = Dialog(**GOOD)
check("a good request: nothing is said", d.said() == {}, str(d.said()))
s = Dialog().said()
check("nothing given: the study area, both days and the output file are asked for, in plain words",
      s["study_area"][0] == "error" and "one more cell all round" in s["study_area"][1]
      and s["date_from"][0] == "error" and "NASA POWER begins on 1 January 1981" in s["date_from"][1]
      and s["date_to"][0] == "error" and s["out_netcdf"][0] == "error" and ".nc" in s["out_netcdf"][1], str(s))
s = Dialog(source=W.QUIKSCAT.label).said()
check("nothing given, a historic source: the boxes of the days say when it begins and when it ends",
      "QuikSCAT begins on 21 July 1999" in s["date_from"][1] and "QuikSCAT ends on 21 November 2009" in s["date_to"][1], str(s))
s = Dialog(**dict(GOOD, extent=arcpy.Extent(-97, 38, -96, 39, spatial_reference=WGS84))).said()
check("a layer AND a rectangle: one or the other", s.get("extent", ("", ""))[0] == "error" and "not both" in s["extent"][1])
s = Dialog(extent=arcpy.Extent(-97, 38, -96, 39, spatial_reference=WGS84), date_from=GOOD["date_from"],
           date_to=GOOD["date_to"], out_netcdf=GOOD["out_netcdf"]).said()
check("a rectangle alone is a study area", s == {}, str(s))
s = Dialog(**dict(GOOD, date_from=DT(2025, 3, 1))).said()
check("a first day after the last day", s.get("date_to", ("", ""))[0] == "error" and "later than the last day" in s["date_to"][1])
s = Dialog(**dict(GOOD, date_from=DT(1980, 12, 31))).said()
check("a first day before the source begins is refused in the dialog, with the day it begins",
      s.get("date_from", ("", ""))[0] == "error" and "NASA POWER begins on 1 January 1981" in s["date_from"][1], str(s))
d = Dialog(**dict(GOOD, date_from=DT(1980, 6, 1)))
d.change(source=W.GRIDMET.label)
check("1980 is fine for gridMET, which begins in 1979", d.said() == {}, str(d.said()))
s = Dialog(**dict(QS, date_to=DT(2010, 1, 1))).said()
check("a last day after a historic source ends is refused, and the box says no newer values will come",
      s.get("date_to", ("", ""))[0] == "error" and "QuikSCAT ends on 21 November 2009" in s["date_to"][1]
      and "historic" in s["date_to"][1], str(s))
s = Dialog(**dict(QS, time_step="Monthly", date_from=DT(1999, 7, 1), date_to=DT(2009, 11, 30))).said()
check("by the month, any day of the source's first and last month will do", s == {}, str(s))
s = Dialog(**dict(QS, time_step="Monthly", date_to=DT(2009, 12, 1))).said()
check("... and the month after its last is refused", s.get("date_to", ("", ""))[0] == "error", str(s))
s = Dialog(**dict(QS, time_step="3-day", date_to=DT(2005, 1, 2))).said()
check("a 3-day step needs three days", s.get("date_to", ("", ""))[0] == "error" and "at least three days" in s["date_to"][1], str(s))
s = Dialog(**dict(QS, time_step="3-day", date_to=DT(2005, 1, 3))).said()
check("... and three days are one", s == {}, str(s))
today = datetime.date.today()
now = DT(today.year, today.month, today.day)
s = Dialog(**dict(GOOD, date_to=now + datetime.timedelta(days=1))).said()
check("a last day after today", s.get("date_to", ("", ""))[0] == "error" and "after today" in s["date_to"][1], str(s))
s = Dialog(**dict(GOOD, date_to=now)).said()
check("NASA POWER, a last day of today: a warning that the newest time steps are written without values, and that "
      "the run says which", s.get("date_to", ("", ""))[0] == "warning" and "written without values" in s["date_to"][1]
      and "NASA POWER may not hold the newest" in s["date_to"][1] and len(s) == 1, str(s))
s = Dialog(**dict(GOOD, source=W.BLENDED.label, date_to=now - datetime.timedelta(days=20))).said()
check("the Blended Sea Winds, a last day three weeks ago: a warning that the run stops if NOAA does not hold the dates",
      s.get("date_to", ("", ""))[0] == "warning" and "it stops there" in s["date_to"][1]
      and "about a month before today" in s["date_to"][1], str(s))
s = Dialog(**dict(GOOD, source=W.BLENDED.label, date_to=now - datetime.timedelta(days=120))).said()
check("... and none for a last day four months ago", s == {}, str(s))
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(folder, "wind.tif"))).said()
check("an output that is not a .nc file", s.get("out_netcdf", ("", ""))[0] == "error" and ".nc" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(gdb, "wind.nc"))).said()
check("an output inside a geodatabase", s.get("out_netcdf", ("", ""))[0] == "error", str(s))
taken = os.path.join(folder, "taken.nc")
with open(taken, "wb") as fh:
    fh.write(b"an earlier file")
s = Dialog(**dict(GOOD, out_netcdf=taken)).said()
check("an output file that exists: a warning that it is replaced only when the new file is whole",
      s.get("out_netcdf", ("", ""))[0] == "warning" and "replaces it when the new file is whole" in s["out_netcdf"][1], str(s))
arcpy.env.overwriteOutput = False
s = Dialog(**dict(GOOD, out_netcdf=taken)).said()
arcpy.env.overwriteOutput = True
check("... and an error where ArcGIS is set not to let tools replace datasets",
      s.get("out_netcdf", ("", ""))[0] == "error" and "already exists" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, max_output_gb=0)).said()
check("a largest file of nothing", s.get("max_output_gb", ("", ""))[0] == "error")
s = Dialog(**dict(GOOD, max_requests=0)).said()
check("no requests at all", s.get("max_requests", ("", ""))[0] == "error")
s = Dialog(**dict(GOOD, max_requests=2501)).said()
check("more than 2,500 requests in one run is refused, with why",
      s.get("max_requests", ("", ""))[0] == "error" and "1 to 2,500" in s["max_requests"][1]
      and "several runs" in s["max_requests"][1], str(s))
s = Dialog(**dict(GOOD, max_requests=2500)).said()
check("... and 2,500 is the most", s == {}, str(s))


# ---- a run, through the tool's own execute ------------------------------------------------------------------------------
class Msgs:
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


def run_tool(**values):
    tool = pyt.GriddedWindData()
    params = tool.getParameterInfo()
    P_ = {p_.name: p_ for p_ in params}
    for name_, value_ in values.items():
        P_[name_].value = value_
    tool.updateParameters(params)                              # as ArcGIS does before a run, in a script too
    msgs_ = Msgs()
    tool.execute(params, msgs_)
    return P_, msgs_


def worst(path, source_key, time_step, steady):
    """The largest difference between a file and what it must hold (inf where a value is missing or extra)."""
    got_ = read_out(path)
    most = 0.0
    for i in range(len(got_["time"])):
        a = EPOCH + datetime.timedelta(days=float(got_["time_bnds"][i, 0]))
        b = EPOCH + datetime.timedelta(days=float(got_["time_bnds"][i, 1]))
        want_ = expect(fake, source_key, time_step, a, b, got_["lat"], got_["lon"], steady)
        if sorted(want_) != sorted(got_["vars"]):
            return float("inf")
        for code, y in want_.items():
            x = got_["vars"][code][i]
            if (np.isnan(x) != np.isnan(y)).any():
                return float("inf")
            if np.isfinite(x).any():
                diff = np.abs(x - y)
                if code == "wd10":
                    diff = np.minimum(diff, 360.0 - diff)
                most = max(most, float(np.nanmax(diff)))
    return most


pyt.importlib = types.SimpleNamespace(reload=lambda module: module)       # the engine is not loaded afresh, so the stand-in stays
RealService = W.Service
web = StandIn()
fake = Fake()
fake.serve(web)
with pointed(W, Service=lambda pause=0.02: RealService(pause=0.02, retry_wait=0.1, timeout=10), **fake.addresses(web)):
    out_path = os.path.join(folder, "wind.nc")
    P, msgs = run_tool(**GOOD)
    check("a run through the tool: no error, and the file is written", msgs.all("error") == "" and os.path.isfile(out_path),
          msgs.all())
    got = read_out(out_path)
    check("... the study area is taken from the features' own coordinate system to degrees: its cells, and one more "
          "all round", np.allclose(got["lon"], WINDOW.lon_centers()) and np.allclose(got["lat"], WINDOW.lat_centers()),
          "%s %s" % (got["lon"], got["lat"]))
    check("... four days of NASA POWER, with the right values in every cell", got["vars"]["ws10"].shape[0] == 4
          and worst(out_path, "power", "Daily", True) < 2e-4, str(worst(out_path, "power", "Daily", True)))
    check("... the tool gives back the file it wrote", str(P["out_file"].valueAsText or "") == out_path,
          str(P["out_file"].valueAsText))
    check("... the tool gives back the number of time steps and a layer for each variable",
          P["time_steps_written"].value == 4 and sorted(str(P["out_layers"].valueAsText).split(";"))
          == sorted("wind_" + c for c in ("ws10", "wd10", "u10", "v10", "steady10")), str(P["out_layers"].valueAsText))
    check("... outside ArcGIS Pro there is no map: the layers are given singly, and no group layer is made",
          not P["out_group"].valueAsText and "For the map" not in msgs.all(), str(P["out_group"].valueAsText))
    summary = json.loads(P["run_summary"].valueAsText)
    check("... and a summary the add-in's window can read", summary["planned_only"] is False and summary["periods"] == 4
          and summary["requests"] == 17 and summary["requests_planned"] == 17 and summary["cols"] == WINDOW.cols
          and summary["requests_at_most"] is False
          # the four days are the days 4,413 to 4,416 of an object of 5,844: one of its 41 blocks
          and summary["download_bytes"] == 6 * (2048 + int(round(1500000 / 41.0))) + 70000
          and summary["pace"] == "four at a time" and summary["asked_of"] == "NASA POWER's data store"
          and summary["fewer"].startswith("A smaller study area")
          and summary["download_why"].startswith("NASA POWER's store keeps its values in objects, each of which holds")
          and summary["rows"] == WINDOW.rows and summary["source"] == W.POWER.label and summary["source_key"] == "power"
          and summary["path"] == out_path and summary["missing"] == 0 and summary["bytes"] == os.path.getsize(out_path)
          and abs(summary["west"] - WINDOW.west) < 1e-9 and summary["time_step"] == "Daily"
          and summary["first"] == "2025-01-30" and summary["last"] == "2025-02-02"
          and summary["variables"] == ["u10", "v10", "ws10", "wd10", "steady10"], str(summary))
    check("... the messages say what was asked of NASA POWER, what was written and whom to credit",
          "17 requests to NASA POWER's store" in msgs.all() and "four at a time" in msgs.all()
          and "The file would hold " in msgs.all() and "much more than the file will hold" in msgs.all()
          and "Each of the 6 objects of the store is read in part, in two requests" in msgs.all()
          and "second try" not in msgs.all() and "read whole" not in msgs.all()
          and "Wrote " + out_path in msgs.all() and "NASA POWER's store was asked 17 times" in msgs.all()
          and "Source: NASA Prediction of Worldwide Energy Resources (POWER) Project" in msgs.all()
          and "NASA POWER Data v10" in msgs.all() and "CC BY 4.0" in msgs.all(), msgs.all())
    check("... the messages name the help page and how to run the tool from a script",
          "data-tools/gridded-wind-data.html" in msgs.all() and "arcpy.jenness.GriddedWindData(...)" in msgs.all(), msgs.all()[:400])
    meta = open(out_path + ".xml", encoding="utf-8").read() if os.path.isfile(out_path + ".xml") else ""
    check("... the metadata is beside the file, and says which direction is meant and that the values are not measurements",
          "comes FROM" in meta and "not measurements" in meta and "local solar time" in meta
          and "The model each time step is from." in meta and "MERRA-2 model: 2025-01-30 to 2025-02-02" in meta
          and "Amazon S3" in meta, meta[:200])
    check("... and so are the statistics of every variable", os.path.isfile(out_path + ".aux.xml"))

    # a request that failed once and was asked again: the report says so, since its count is one more than planned
    web.forget()
    web.answer("U10M/", status=503, body="<Error><Code>SlowDown</Code></Error>", times=1)
    fake.serve(web)
    again_nc = os.path.join(folder, "asked_again.nc")
    P, msgs = run_tool(**dict(GOOD, out_netcdf=again_nc))
    check("a request that failed once and was asked again after the wait: the report says so, so that its count of "
          "requests explains itself", msgs.all("error") == "" and os.path.isfile(again_nc)
          and "NASA POWER's store was asked 18 times" in msgs.all()
          and "One of those requests was a second try" in msgs.all() and "(503)" in msgs.all(), msgs.all()[-700:])
    web.forget()
    fake.serve(web)

    # ---- a run's layers as ONE group layer, as ArcGIS Pro is given them (Jeff, 30 December 2026) ------------------
    NAME = "NASA POWER, 30 Jan 2025 to 2 Feb 2025"
    check("the name of a run's group: the source and the days the file holds",
          W.group_name("NASA POWER", "Daily", "2025-01-30", "2025-02-02") == NAME)
    check("... one day is said once", W.group_name("gridMET", "Daily", "2025-01-30", "2025-01-30") == "gridMET, 30 Jan 2025")
    check("... months, for the monthly step", W.group_name("gridMET", "Monthly", "2020-01", "2024-12")
          == "gridMET, Jan 2020 to Dec 2024" and W.group_name("gridMET", "Monthly", "2020-03", "2020-03") == "gridMET, Mar 2020")
    check("... a 3-day step is named by its first day, so the last day of the file is two days after the last name",
          W.group_name("QuikSCAT", "3-day", "2005-01-01", "2005-01-07") == "QuikSCAT, 1 Jan 2005 to 9 Jan 2005")
    check("... dates that cannot be read are given as they are", W.group_name("X", "Daily", "soon", "later") == "X, soon to later")
    check("... the tool's own names of the steps are the engine's", (W.STEP_DAILY, W.STEP_3DAY, W.STEP_MONTHLY)
          == ("Daily", "3-day", "Monthly"))
    check("the layers of a group, top to bottom: the speed, the direction, the steadiness, the eastward and the northward wind",
          W.layers_top_down(["u10", "v10", "ws10", "wd10", "steady10"]) == ["ws10", "wd10", "steady10", "u10", "v10"]
          and W.layers_top_down(["u10", "v10", "ws10", "wd10"]) == ["ws10", "wd10", "u10", "v10"]
          and W.layers_top_down(["u10", "new", "ws10"]) == ["ws10", "u10", "new"] and W.layers_top_down(None) == [])
    check("every variable a source can give has its place in that order", all(
        v_.code in W.LAYERS_TOP_DOWN for s_ in W.SOURCES for t_ in s_.steps for v_ in W.variables_for(s_, t_)))
    check("a name a layer of the map has already gets (2), then (3)", W.free_name("A", set()) == "A"
          and W.free_name("A", {"A"}) == "A (2)" and W.free_name("A", {"A", "A (2)"}) == "A (3)")
    defs_ = [{"type": "CIMRasterLayer", "name": n_, "expanded": True, "uRI": "x"} for n_ in ("a", "b", "c")]
    doc_ = W.group_document("G", defs_, {"version": "3.8.0", "build": 1}, "t")
    grp_, kids_ = doc_["layerDefinitions"][0], doc_["layerDefinitions"][1:]
    check("the group's layer file: one group at the top, open and shown; its first layer open and the others closed; "
          "every layer under its own address; the definitions handed in are not changed",
          doc_["type"] == "CIMLayerDocument" and doc_["version"] == "3.8.0" and doc_["build"] == 1
          and doc_["layers"] == [grp_["uRI"]] and grp_["type"] == "CIMGroupLayer" and grp_["name"] == "G"
          and grp_["expanded"] is True and grp_["visibility"] is True and grp_["layers"] == [k_["uRI"] for k_ in kids_]
          and [k_["name"] for k_ in kids_] == ["a", "b", "c"] and [k_["expanded"] for k_ in kids_] == [True, False, False]
          and len({x_["uRI"] for x_ in doc_["layerDefinitions"]}) == 4
          and all(x_["uRI"] == "x" and x_["expanded"] is True for x_ in defs_), json.dumps(doc_)[:400])

    def free(path_):
        """True where no program holds the file."""
        try:
            os.rename(path_, path_ + ".moved")
            os.rename(path_ + ".moved", path_)
            return True
        except OSError:
            return False

    def group_folders():
        return set(f_ for f_ in os.listdir(tempfile.gettempdir()) if f_.startswith("gridded_wind_layers_"))

    folders_before = group_folders()
    # the first run's file, copied: the layers that run made are of this session and hold the file itself
    group_dir = os.path.join(work, "group")
    os.makedirs(group_dir)
    for f_ in os.listdir(folder):
        if f_.startswith("wind.nc"):
            shutil.copy2(os.path.join(folder, f_), os.path.join(group_dir, f_))
    group_nc = os.path.join(group_dir, "wind.nc")
    beside = sorted(os.listdir(group_dir))
    adds_before = arcpy.env.addOutputsToMap
    made = W.layers_as_group(group_nc, ["u10", "v10", "ws10", "wd10", "steady10"], "wind", NAME, taken={NAME})
    check("a run's five layers as one group layer file: its name (with (2), a layer of the map having the name), and its "
          "layers from the top", made is not None and os.path.isfile(made["file"]) and made["name"] == NAME + " (2)"
          and made["layers"] == ["wind_ws10", "wind_wd10", "wind_steady10", "wind_u10", "wind_v10"] and made["left"] == []
          and os.path.basename(made["file"]) == W.GROUP_FILE, str(made))
    check("... the layers made on the way are gone, the netCDF file is let go of, nothing is left beside it, the folder "
          "of the layer file holds that file alone, and ArcGIS's setting for adding outputs to a map is as it was",
          made is not None and free(group_nc) and sorted(os.listdir(group_dir)) == beside
          and os.listdir(os.path.dirname(made["file"])) == [W.GROUP_FILE] and arcpy.env.addOutputsToMap == adds_before,
          str(sorted(os.listdir(group_dir))))
    if made is not None:
        file_ = arcpy.mp.LayerFile(made["file"])
        got_ = file_.listLayers()
        check("... ArcGIS reads the file as ONE group with the five layers in that order, every one sound, a raster "
              "layer, and with its time",
              [x_.longName for x_ in got_] == [made["name"]] + [made["name"] + "\\" + n_ for n_ in made["layers"]]
              and got_[0].isGroupLayer and not any(x_.isBroken for x_ in got_)
              and all(x_.isRasterLayer and x_.supports("TIME") for x_ in got_[1:]), str([x_.longName for x_ in got_]))
        cims_ = [x_.getDefinition("V3") for x_ in got_]
        check("... the group is open, the layer at its top is open so that its legend shows, the layers below it are "
              "closed, and all are switched on", [bool(c_.expanded) for c_ in cims_] == [True, True, False, False, False, False]
              and all(c_.visibility for c_ in cims_), str([c_.expanded for c_ in cims_]))
        check("... each layer shows its own variable of that file, named by the file's whole path, and its legend has the "
              "lowest and the highest value of the variable over every time step",
              all(group_nc.lower() in c_.dataConnection.dataset.lower()
                  and ("<String>%s</String>" % n_[len("wind_"):]) in c_.dataConnection.dataset
                  and len(c_.colorizer.stretchClasses) == 3 and c_.colorizer.stretchClasses[0].label
                  and c_.colorizer.stretchClasses[-1].label for c_, n_ in zip(cims_[1:], made["layers"])),
              cims_[1].dataConnection.dataset[:300])
        lowest = float(np.nanmin(read_out(group_nc)["vars"]["ws10"]))
        check("... the lowest value of the wind speed's legend is the lowest wind speed of the file",
              abs(float(cims_[1].colorizer.stretchClasses[0].value) - lowest) < 1e-3,
              "%s %s" % (cims_[1].colorizer.stretchClasses[0].value, lowest))
        del file_, got_, cims_
    some = W.layers_as_group(group_nc, ["ws10", "wd10", "u10", "not_in_the_file"], "wind", NAME, taken=set())
    check("a variable no layer can be made of is left out and named; the others are the group",
          some is not None and some["layers"] == ["wind_ws10", "wind_wd10", "wind_u10"]
          and some["left"] == ["not_in_the_file"] and some["name"] == NAME, str(some))
    now = group_folders()
    check("two layers or fewer: no group, and nothing is left behind",
          W.layers_as_group(group_nc, ["ws10", "wd10"], "wind", NAME, taken=set()) is None
          and W.layers_as_group(group_nc, ["ws10", "wd10", "not_in_the_file"], "wind", NAME, taken=set()) is None
          and group_folders() == now, str(group_folders() - now))

    # through the tool, as inside ArcGIS Pro: a project with a map (pretended; the map already has a layer of the name)
    class PretendMap(object):
        name = "Map"

        def __init__(self, names_):
            self.names = list(names_)

        def listLayers(self):
            return [types.SimpleNamespace(name=n_, longName=n_, isGroupLayer=False) for n_ in self.names]

        def listTables(self):
            return []

    real_maps, real_group = W.P.project_maps, W.layers_as_group
    W.P.project_maps = lambda: [PretendMap([NAME, "World Topographic Map"])]
    try:
        pro_nc = os.path.join(folder, "in_pro.nc")
        P, msgs = run_tool(**dict(GOOD, out_netcdf=pro_nc))
        group_file = str(P["out_group"].valueAsText or "")
        check("in ArcGIS Pro (pretended), a run of five layers: the tool gives ONE group layer file, and no single layers",
              msgs.all("error") == "" and os.path.isfile(pro_nc) and os.path.basename(group_file) == W.GROUP_FILE
              and os.path.isfile(group_file) and not P["out_layers"].valueAsText,
              "%r %r %s" % (group_file, P["out_layers"].valueAsText, msgs.all()[-300:]))
        check("... the messages name the group, which has (2) since the map has a layer of that name, and the layer at its top",
              ("For the map: one group layer, %s (2), with the run's 5 layers. in_pro_ws10 is at the top with its legend "
               "open; the layers below it are closed." % NAME) in msgs.all(), msgs.all()[-500:])
        if os.path.isfile(group_file):
            doc_ = json.load(open(group_file, encoding="utf-8"))
            check("... the file holds the group and the five layers under the file's name, the wind speed first",
                  [x_["name"] for x_ in doc_["layerDefinitions"]] == [NAME + " (2)"] + [
                      "in_pro_" + c_ for c_ in ("ws10", "wd10", "steady10", "u10", "v10")]
                  and [x_["expanded"] for x_ in doc_["layerDefinitions"]] == [True, True, False, False, False, False])
        # (The file is held from here on, and rightly: ArcGIS reads the layer file into the output parameter as a
        # layer, which shows the netCDF file as the single layers did. Measured apart from this suite on
        # 30 December 2026. That the layers made on the way are gone is checked above, on layers_as_group itself.)
        check("... the group output shows the netCDF file, as the single layers did, and the values of the file are right",
              not free(pro_nc) and worst(pro_nc, "power", "Daily", True) < 2e-4)

        def refuses(*a_, **k_):
            raise RuntimeError("no group today")

        W.layers_as_group = refuses
        P, msgs = run_tool(**dict(GOOD, out_netcdf=os.path.join(folder, "in_pro_b.nc")))
        check("... where the group cannot be made, the run does not fail: the layers are given singly, as before",
              msgs.all("error") == "" and not P["out_group"].valueAsText and "For the map" not in msgs.all()
              and sorted(str(P["out_layers"].valueAsText).split(";"))
              == sorted("in_pro_b_" + c_ for c_ in ("ws10", "wd10", "u10", "v10", "steady10")), msgs.all()[-300:])
    finally:
        W.P.project_maps, W.layers_as_group = real_maps, real_group

    # the layers of an earlier run taken out of the map so that its file can be replaced: their group goes with them
    class Lyr(object):
        def __init__(self, map_, long_name, group_):
            self.map, self.longName, self.name, self.isGroupLayer = map_, long_name, long_name.split("\\")[-1], group_

        def listLayers(self):
            return [x_ for x_ in self.map.layers if x_.longName.startswith(self.longName + "\\")]

    class MapOf(object):
        name = "Map"

        def __init__(self, long_names):
            self.layers = [Lyr(self, n_.rstrip("/"), n_.endswith("/")) for n_ in long_names]

        def listLayers(self):
            return list(self.layers)

        def removeLayer(self, lyr):
            self.layers.remove(lyr)

        def pick(self, *long_names):
            return [(self, x_) for x_ in self.layers if x_.longName in long_names]

    map_ = MapOf(["G/", "G\\a", "G\\b", "H/", "H\\c", "H\\mine", "Outer/", "Outer\\In/", "Outer\\In\\d", "top"])
    gone_ = W.P.remove_layers(map_.pick("G\\a", "G\\b", "H\\c", "Outer\\In\\d", "top"), empty_groups=True)
    check("an earlier run's layers taken out of the map: a group they leave empty goes with them; a group that still "
          "holds a layer stays, and so does the group around an emptied one",
          len(gone_) == 5 and [x_.longName for x_ in map_.layers] == ["H", "H\\mine", "Outer"],
          str([x_.longName for x_ in map_.layers]))
    map_ = MapOf(["G/", "G\\a"])
    gone_ = W.P.remove_layers(map_.pick("G\\a"))
    check("... and only where it is asked for: a tool that does not group its layers never removes a group",
          len(gone_) == 1 and [x_.longName for x_ in map_.layers] == ["G"], str([x_.longName for x_ in map_.layers]))
    import inspect  # noqa: E402
    check("... the three tools that give their layers in a group ask for it (Gridded Wind Data, PRISM Climate Data, "
          "ERA5 Climate Data), and a caller that does not ask never has a group removed",
          "empty_groups=True" in inspect.getsource(W._run) and "empty_groups=True" in inspect.getsource(W.P._run)
          and "empty_groups=True" in inspect.getsource(W.E._run)
          and inspect.signature(W.P.layer_callers).parameters["empty_groups"].default is False
          and inspect.signature(W.P.remove_layers).parameters["empty_groups"].default is False)
    for f_ in group_folders() - folders_before:                  # the folders of layer files this suite made
        shutil.rmtree(os.path.join(tempfile.gettempdir(), f_), ignore_errors=True)

    # a satellite, by NOAA's 3-day composites, for a rectangle
    out_path = os.path.join(folder, "qs.nc")
    before = len(web.requests)
    P, msgs = run_tool(extent=arcpy.Extent(143.3, 12.3, 145.7, 14.7, spatial_reference=WGS84), source=W.QUIKSCAT.label,
                       time_step="3-day", date_from=DT(2005, 1, 1), date_to=DT(2005, 1, 11), out_netcdf=out_path)
    check("a run of QuikSCAT by the 3-day step for a rectangle: three steps, the right values, four requests",
          msgs.all("error") == "" and P["time_steps_written"].value == 3 and worst(out_path, "quikscat", "3-day", True) < 2e-4
          and len(web.requests) - before == 4 and "in no 3-day step" in msgs.all(), msgs.all())
    check("... NOAA's own words on the use of its data are in the messages and in the metadata",
          "redistributed for free" in msgs.all() and "redistributed for free" in open(out_path + ".xml", encoding="utf-8").read())

    # a look
    before = len(web.requests)
    P, msgs = run_tool(**dict(GOOD, plan_only=True, out_netcdf=os.path.join(folder, "never.nc")))
    summary = json.loads(P["run_summary"].valueAsText)
    check("a look: nothing is asked of anyone, nothing is written, and the summary says what a run would take",
          msgs.all("error") == "" and len(web.requests) == before and not os.path.exists(os.path.join(folder, "never.nc"))
          and summary["planned_only"] is True and summary["requests"] == 17 and summary["periods"] == 4
          and P["time_steps_written"].value == 0 and not P["out_file"].valueAsText
          and "Nothing was asked of NASA POWER and no file was written" in msgs.all(), msgs.all())

    # what stops a run before anything is asked
    before = len(web.requests)
    P, msgs = run_tool(**dict(GOOD, study_area=EMPTY, out_netcdf=os.path.join(folder, "empty.nc")))
    check("a study area with no features: said before anything is asked", "no features" in msgs.all("error")
          and len(web.requests) == before, msgs.all())
    P, msgs = run_tool(**dict(GOOD, source=W.GRIDMET.label, study_area=None,
                              extent=arcpy.Extent(143.3, 12.3, 145.7, 14.7, spatial_reference=WGS84),
                              out_netcdf=os.path.join(folder, "guam.nc")))
    check("a study area outside the source's cells: the message says where the cells are, and nothing is asked",
          "conterminous United States" in msgs.all("error") and len(web.requests) == before, msgs.all())
    # 45 years of days of this study area: 18 objects of NASA POWER's store (three parts of its time axis, two
    # blocks of cells, three variables) and five requests to see what the store holds
    P, msgs = run_tool(**dict(GOOD, date_from=DT(1981, 1, 1), date_to=DT(2025, 12, 31), max_requests=20,
                              out_netcdf=os.path.join(folder, "many.nc")))
    check("more requests than the limit: the run says how many, and nothing is asked",
          "23 requests to NASA POWER's store" in msgs.all("error") and "limit of 20" in msgs.all("error")
          and "smaller study area" in msgs.all("error") and len(web.requests) == before, msgs.all())
    P, msgs = run_tool(**dict(GOOD, date_from=DT(1981, 1, 1), date_to=DT(2025, 12, 31), max_requests=23,
                              plan_only=True, out_netcdf=None))
    check("... and with the limit raised to that number the look goes through",
          msgs.all("error") == "" and json.loads(P["run_summary"].valueAsText)["requests"] == 23, msgs.all())
    P, msgs = run_tool(**dict(GOOD, date_from=DT(1981, 1, 1), date_to=DT(2025, 12, 31), plan_only=True, out_netcdf=None))
    said_ = json.loads(P["run_summary"].valueAsText)
    check("... and with no limit given it goes through as well: the limit is NASA POWER's own, 2,500, and the summary "
          "tells the window not to ask about a run of 23 requests",
          msgs.all("error") == "" and said_["requests"] == 23 and said_["max_requests"] == 2500
          and said_["ask_first"] is False, msgs.all() + " " + str(said_))
    P, msgs = run_tool(**dict(QS, plan_only=True, out_netcdf=None))
    said_ = json.loads(P["run_summary"].valueAsText)
    check("... of a server that is asked one request at a time the limit is 120",
          msgs.all("error") == "" and said_["max_requests"] == 120 and said_["ask_first"] is False,
          msgs.all() + " " + str(said_))

    # a server that fails: the tool's words, no traceback, nothing left
    web.forget()
    web.answer("/s3/", status=500, body="Internal Server Error")
    fake.serve(web)
    keep = os.path.join(folder, "keep.nc")
    with open(keep, "wb") as fh:
        fh.write(b"an earlier file")
    P, msgs = run_tool(**dict(GOOD, out_netcdf=keep))
    check("a server that fails: an error in plain words, the earlier file as it was, nothing unfinished left",
          "NASA POWER's store answered with an error (500)" in msgs.all("error") and "Traceback" not in msgs.all()
          and open(keep, "rb").read() == b"an earlier file"
          and not [f for f in os.listdir(folder) if f.endswith(".part")], msgs.all())
    web.forget()
    fake.serve(web)
web.close()

# ---- through ArcGIS itself: a look never costs the user a file -------------------------------------------------------
arcpy.ImportToolbox(pyt_copy)
kept = os.path.join(folder, "kept_arcgis.nc")
for plan_flag, name in ((True, "a look"), (False, "a run")):
    with open(kept, "wb") as fh:
        fh.write(b"an earlier file")
    try:
        # the empty study area stops the tool's own code before it asks anything of anyone
        arcpy.jenness.GriddedWindData(study_area=EMPTY, date_from="2025-01-30", date_to="2025-02-02", out_netcdf=kept,
                                      plan_only=plan_flag)
        said = "(no error)"
    except arcpy.ExecuteError:
        said = arcpy.GetMessages(2)
    if plan_flag:
        check("through ArcGIS, a look that names an existing file as its output: the file is STILL THERE",
              os.path.isfile(kept) and open(kept, "rb").read() == b"an earlier file" and "no features" in said, said)
    else:
        check("through ArcGIS, a run that fails after naming an existing file: the file is STILL THERE",
              os.path.isfile(kept) and open(kept, "rb").read() == b"an earlier file", "the file is gone")
        check("through ArcGIS, the tool's own words reach the user", "no features" in said, said)
try:
    arcpy.jenness.GriddedWindData(study_area=EMPTY, date_from="2025-01-30", date_to="2025-02-02",
                                  out_netcdf=os.path.join(folder, "a_new_name.nc"))
    said = "(no error)"
except arcpy.ExecuteError:
    said = arcpy.GetMessages(2)
check("through ArcGIS, a file name that is not there yet is taken by the input box, and the tool's own code is reached",
      "no features" in said and "000732" not in said and "does not exist" not in said, said)

# the arguments in the order and the text forms the add-in's window sends them: ArcGIS takes every one, and the
# tool's own code is reached (it stops at the empty study area, before any request)
for label in W.LABELS:
    for step_ in W.source_from(label).steps:
        day_ = W.source_from(label).first + datetime.timedelta(days=60)      # dates the source has
        try:
            arcpy.jenness.GriddedWindData(EMPTY, "", label, step_, day_.isoformat(),
                                          (day_ + datetime.timedelta(days=8)).isoformat(), "", "2", "120", "true")
            said = "(no error)"
        except arcpy.ExecuteError:
            said = arcpy.GetMessages(2)
        check("through ArcGIS, the window's arguments for %s, %s (dates and numbers as text, in the tool's order)" % (label, step_),
              "no features" in said and "000800" not in said and "invalid" not in said.lower(), said)
try:
    arcpy.jenness.GriddedWindData(EMPTY, "", W.POWER.label, "3-day", "2021-10-01", "2021-10-09", "", "2", "120", "true")
    said = "(no error)"
except arcpy.ExecuteError:
    said = arcpy.GetMessages(2)
check("through ArcGIS, the 3-day step of a source that has none is refused before the tool's code, with the tool's reason",
      "NASA POWER has no 3-day time step" in said and "no features" not in said, said)
try:
    arcpy.jenness.GriddedWindData(EMPTY, "", "quikscat'; --", "Daily", "2005-01-01", "2005-01-09", "", "2", "120", "true")
    said = "(no error)"
except arcpy.ExecuteError:
    said = arcpy.GetMessages(2)
check("through ArcGIS, a source that is not one of the list is refused", said != "(no error)" and "no features" not in said, said)

# ---- whole runs through ArcGIS itself, against the stand-in on this computer -----------------------------------------
# The tool loads its engine afresh at every run, so the stand-in's addresses are written INTO the copy of the engine.
with StandIn() as web:
    fake = Fake()
    fake.serve(web)
    with io.open(os.path.join(copy_dir, "gridded_wind.py"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write("\n\n# ---- written by gridded_wind_dialog_test.py: a stand-in on this computer\n")
        for name_, value_ in sorted(fake.addresses(web).items()):
            fh.write("%s = %r\n" % (name_, value_))
        fh.write("_RealService = Service\n\n\n"
                 "class Service(_RealService):\n"
                 "    def __init__(self, pause=0.02, retry_wait=0.1, timeout=10):\n"
                 "        _RealService.__init__(self, pause, retry_wait, timeout)\n")

    def through_arcgis(**values):
        """(the result or None, the tool's messages)."""
        try:
            got_ = arcpy.jenness.GriddedWindData(**values)
            return got_, arcpy.GetMessages()
        except arcpy.ExecuteError:
            return None, arcpy.GetMessages()

    ask = dict(study_area=AREA, date_from="2025-01-30", date_to="2025-02-02")
    first_nc = os.path.join(folder, "arcgis_run.nc")
    result, text = through_arcgis(out_netcdf=first_nc, **ask)
    check("through ArcGIS, a whole run under a new name: the file is written, and the first value of the result is the "
          "file, the second the number of time steps", result is not None and os.path.isfile(first_nc)
          and os.path.normcase(result.getOutput(0)) == os.path.normcase(first_nc) and result.getOutput(1) == "4",
          text[-400:])
    check("through ArcGIS: seventeen requests went to the stand-in, each saying who asks", len(web.requests) == 17
          and all("WildlifeTools-AddIn" in r.headers.get("user-agent", "") for r in web.requests), len(web.requests))
    check("through ArcGIS: the values are right", os.path.isfile(first_nc) and worst(first_nc, "power", "Daily", True) < 2e-4)
    check("through ArcGIS, outside ArcGIS Pro: five values come back; the fourth names the five layers, and the fifth "
          "(the group layer) is empty, there being no map",
          result is not None and result.outputCount == 5
          and sorted(str(result.getOutput(3)).split(";")) == sorted("arcgis_run_" + c_ for c_ in ("ws10", "wd10", "u10", "v10", "steady10"))
          and not str(result.getOutput(4) or ""),
          "%s | %r | %r" % (result.outputCount if result is not None else None,
                            result.getOutput(3) if result is not None else None,
                            result.getOutput(4) if result is not None else None))
    first_bytes = open(first_nc, "rb").read() if os.path.isfile(first_nc) else b""
    try:
        os.rename(first_nc, first_nc)
        held_now = False
    except OSError:
        held_now = True
    check("through ArcGIS: the layers the tool made keep the file open, as layers of a map do", held_now)

    # the same name again, for other dates: the tool's own layers hold the file; it removes them and replaces the file
    result, text = through_arcgis(out_netcdf=first_nc, study_area=AREA, date_from="2025-03-03", date_to="2025-03-04")
    check("through ArcGIS, the same name again while the tool's own layers show the file: the run goes through, the "
          "layers are removed when the new file is whole, and the file is replaced",
          result is not None and os.path.normcase(result.getOutput(0)) == os.path.normcase(first_nc)
          and result.getOutput(1) == "2" and open(first_nc, "rb").read() != first_bytes
          and "(a layer of this Python session)" in text and "removed so that the file could be replaced" in text
          and not os.path.exists(os.path.join(folder, "arcgis_run_2.nc")), text[-600:])
    now_bytes = open(first_nc, "rb").read()

    # a run that fails at the provider leaves the earlier file, though the tool's layers show it
    web.forget()
    web.answer("/s3/", status=500, body="Internal Server Error")
    fake.serve(web)
    result, text = through_arcgis(out_netcdf=first_nc, study_area=AREA, date_from="2025-04-03", date_to="2025-04-04")
    check("through ArcGIS, a run that fails at the provider: the earlier file, its statistics and its metadata are as "
          "they were", result is None and "NASA POWER's store answered with an error (500)" in text
          and open(first_nc, "rb").read() == now_bytes and os.path.isfile(first_nc + ".aux.xml")
          and os.path.isfile(first_nc + ".xml") and not [f for f in os.listdir(folder) if f.endswith(".part")], text[-400:])
    web.forget()
    fake.serve(web)

    # a file that a program holds, with no layer of it: the run stops before anything is asked
    dummy = os.path.join(folder, "held_by_a_program.nc")
    with open(dummy, "wb") as fh:
        fh.write(b"an earlier file")
    hold = open(dummy, "rb")
    asked_before = len(web.requests)
    result, text = through_arcgis(out_netcdf=dummy, **ask)
    hold.close()
    check("through ArcGIS, a file that is open in a program and shown by no layer: the run stops before anything is "
          "asked of NASA POWER, and the file is as it was", result is None and "is open in another program" in text
          and "nothing was asked of NASA POWER" in text and len(web.requests) == asked_before
          and open(dummy, "rb").read() == b"an earlier file", text[-400:])
    arcpy.env.overwriteOutput = False
    result, text = through_arcgis(out_netcdf=dummy, **ask)
    arcpy.env.overwriteOutput = True
    check("through ArcGIS, where tools may not replace datasets: a file that exists is refused, and nothing is asked",
          result is None and "already exists" in text and len(web.requests) == asked_before
          and open(dummy, "rb").read() == b"an earlier file", text[-400:])

    # The window's typed rectangle, as the window sends it: four numbers and then WGS 84 (the ERA5 window's lesson of
    # 27 December 2026: bare numbers are read in the map's coordinate system inside Pro). Looks only: nothing is asked.
    WKT = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
           'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')
    look = dict(date_from="2025-01-30", date_to="2025-02-02", plan_only=True, max_requests=1000)
    wide = W.window_for_box(W.POWER, (-100.0, 10.0, 100.0, 60.0))
    words = "on %s by %s cells" % (W.n0(wide.cols), W.n0(wide.rows))
    asked_before = len(web.requests)
    result, text = through_arcgis(extent="-100 10 100 60 " + WKT, **look)
    check("through ArcGIS, the window's typed rectangle with its coordinate system: read as degrees (%s)" % words,
          words in text, text[-500:])
    arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(3857)
    try:
        result, text = through_arcgis(extent="-100 10 100 60 " + WKT, **look)
    finally:
        arcpy.env.outputCoordinateSystem = None
    check("... and the same where the session's output coordinate system is a projected one", words in text, text[-500:])
    across = W.window_for_box(W.POWER, (170.0, 50.0, 190.0, 60.0))
    result, text = through_arcgis(extent="170 50 190 60 " + WKT, **look)
    check("... a rectangle typed past 180 is taken as typed, across the 180th meridian, and no look asked anything",
          "on %s by %s cells" % (W.n0(across.cols), W.n0(across.rows)) in text and "across the 180th meridian" in text
          and len(web.requests) == asked_before, text[-500:])
    check("through ArcGIS: every request was one the stand-in expected", web.unanswered == [], str(web.unanswered)[:300])

# ---- the help: the page in the toolbox's table, and the sidecar in step with the tool itself
import xml.etree.ElementTree as ET  # noqa: E402

check("the tool has a help page in the toolbox's table",
      pyt._HELP_PAGES.get("GriddedWindData") == "data-tools/gridded-wind-data.html", pyt._HELP_PAGES.get("GriddedWindData"))
side = os.path.join(TOOLBOXES, "JennessEnterprisesTools.GriddedWindData.pyt.xml")
check("the tool has a sidecar", os.path.isfile(side) and os.path.getsize(side) > 5000, side)
if os.path.isfile(side):
    root = ET.parse(side).getroot()
    own = pyt.GriddedWindData().getParameterInfo()
    told = [(p.get("name"), p.get("displayname"), p.get("type"), p.get("direction")) for p in root.iter("param")]
    check("... which names every parameter of the tool, in the tool's order, with the tool's own label, kind and direction",
          told == [(p.name, p.displayName, p.parameterType, p.direction) for p in own],
          [a for a, b in zip(told, [(p.name, p.displayName, p.parameterType, p.direction) for p in own]) if a != b][:3])
    check("... every parameter has help, in real paragraphs", all(
        p.find("dialogReference") is not None and len(p.find("dialogReference").findall("para")) >= 1
        and all((q.text or "").strip() or len(q) for q in p.find("dialogReference").findall("para")) for p in root.iter("param")))
    summary, usage = root.find(".//summary"), root.find(".//usage")
    page = pyt._HELP_ROOT + pyt._HELP_PAGES.get("GriddedWindData", "")
    check("... the summary is one paragraph that begins with the link to the help page",
          [c.tag for c in summary] == ["para"] and (summary[0].text or "").startswith("View online help files:")
          and summary[0].find("a") is not None and summary[0].find("a").get("href") == page == summary[0].find("a").text,
          ET.tostring(summary, encoding="unicode")[:300])
    raw = open(side, encoding="utf-8", newline="").read()
    check("... the usage is bare text, with bold and italic runs only, and no two bold runs side by side",
          all(c.tag in ("b", "i") for c in usage.iter() if c is not usage) and "\n\n" in "".join(usage.itertext())
          and "</b> <b>" not in raw and "</b><b>" not in raw)
    code = "\n".join(c.text or "" for c in root.iter("code"))
    options = list(W.LABELS) + list(W.TIME_STEPS)
    check("... the sample for a script imports the toolbox and lists every choice of every list, letter for letter",
          r'arcpy.ImportToolbox(r"C:\path\to\JennessEnterprisesTools.pyt")' in code and "arcpy.jenness.GriddedWindData(" in code
          and all('"%s"' % o in code for o in options), [o for o in options if '"%s"' % o not in code][:5])
    words = "".join(root.find(".//tool").itertext())
    check("... it says which way every direction runs: the direction the wind comes from, the components where the air "
          "is going", "the direction the wind comes from" in words and "where the air is going" in words)
    check("... it gives the first day of every source as the engine has it", all(
        "%d %s %d" % (s_.first.day, pyt.GriddedWindData._MONTHS[s_.first.month - 1], s_.first.year) in words for s_ in W.SOURCES))
    check("... it gives the limits as the engine has them",
          "120 for gridMET's and NOAA's servers, and 2,500 for NASA POWER" in words
          and "The most is 2,500 for every source" in words and "The default is 2." in words
          and W.DEFAULT_MAX_REQUESTS == 120 and W.MOST_REQUESTS == 2500 and W.DEFAULT_MAX_GB == 2.0 and W.PAUSE == 2.0
          and "two seconds after each answer" in words and W.RETRY_WAIT == 60.0 and "once more after a minute" in words)
    check("... tags and a credit are there", 8 <= len(root.findall(".//searchKeys/keyword")) <= 15
          and (root.find(".//idCredit").text or "").startswith("Jeff Jenness, Jenness Enterprises (http://www.jennessent.com)."))

check("nothing in this suite reached, or tried to reach, another computer", guard.attempts == [], guard.attempts)
guard.stop()
try:
    arcpy.management.ClearWorkspaceCache()
except Exception:                                              # noqa: BLE001
    pass
if os.environ.get("KEEP_TEST_DATA") == "1":
    print("test data kept in", work)
else:
    shutil.rmtree(work, ignore_errors=True)
print("gridded_wind_dialog_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
