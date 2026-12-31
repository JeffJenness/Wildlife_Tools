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

"""ERA5 Climate Data, the tool's dialog (the class ERA5ClimateData of the toolbox): its parameters, what it
hides and suggests, what it says before a run, and the run itself, on the tool's own real arcpy.Parameter
objects. Nothing here touches Copernicus and no key is read: the engine is given the stand-in of
era5_stand_in.py in place of the Climate Data Store. The engine has its own suite, era5_climate_test.py.

A COPY of the toolbox is loaded, as in every test that loads it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B era5_dialog_test.py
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
work = tempfile.mkdtemp(prefix="era5_dialog_")
passed = failed = 0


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
import era5_climate as E  # noqa: E402    (the copy's)
from era5_stand_in import Fake, expect, mean_of, read_out, total_of, truth  # noqa: E402

H = E.hour_number


def no_stored_key():
    raise AssertionError("the test must never read the stored key")


E.stored_key = no_stored_key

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
WINDOW = E.window_for_box(E.SET_ERA5, (ext_.XMin, ext_.YMin, ext_.XMax, ext_.YMax))     # its cells, and one more all round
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
        self.tool = pyt.ERA5ClimateData()
        self.params = [Pass(p_, False, True) for p_ in self.tool.getParameterInfo()]
        self.P = {p_.name: p_ for p_ in self.params}
        self.tool.updateParameters(self.params)
        if given:
            self.change(**given)

    def change(self, **values):
        for p_ in self.params:
            p_.hasBeenValidated = p_.name not in values
        for name_, value_ in values.items():
            if isinstance(value_, list):
                self.P[name_].values = value_
            else:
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


GOOD = dict(study_area=AREA, variables=[E.WIND.label], date_from=datetime.datetime(2025, 1, 30),
            date_to=datetime.datetime(2025, 2, 2), out_netcdf=os.path.join(folder, "wind.nc"))

# ---- the parameters ---------------------------------------------------------------------------------------------------
arcpy.env.workspace = None
d = Dialog()
names = [p_.name for p_ in d.params]
check("parameters: these, in this order", names == [
    "study_area", "extent", "dataset", "variables", "time_step", "date_from", "date_to", "day_utc_offset", "units",
    "out_netcdf", "max_output_gb", "max_wait_minutes", "plan_only", "out_file", "time_steps_written", "run_summary",
    "out_layers", "out_waves_netcdf", "out_group"], str(names))
check("parameters: NONE holds the key (it is never in a model, a script or the history)", not any(
    w in (p_.name + " " + p_.displayName).lower() for p_ in d.params for w in ("key", "token", "password", "secret")))
check("parameters: what the tool starts with", d.P["dataset"].valueAsText == "ERA5" and d.P["time_step"].valueAsText == "Daily"
      and [str(v) for v in d.P["variables"].values] == list(E.DEFAULT_LABELS)
      and list(E.DEFAULT_LABELS) == [E.T2M.label, E.TP.label] and d.P["max_output_gb"].value == E.DEFAULT_MAX_GB
      and d.P["max_wait_minutes"].value == E.DEFAULT_WAIT_MINUTES and not d.P["plan_only"].value
      and d.P["day_utc_offset"].value is None and d.P["units"].valueAsText == E.UNITS_COMMON)
check("parameters: the choices offered are the engine's own", d.P["dataset"].filter.list == list(E.DATASETS)
      and d.P["time_step"].filter.list == list(E.TIME_STEPS) and d.P["variables"].filter.list == list(E.LABELS)
      and d.P["units"].filter.list == list(E.UNIT_CHOICES) and len(E.LABELS) == 27)
check("parameters: the limits and the look before the run are in one group, which may stay closed (each has a value)",
      {p_.name for p_ in d.params if p_.category} == {"max_output_gb", "max_wait_minutes", "plan_only"}
      and len({p_.category for p_ in d.params if p_.category}) == 1)
# (25 December 2026: while the file to write was an OUTPUT parameter, ArcGIS deleted an existing file of that name
# before the tool's code ran. It is an input now, and the file written is the first of the values given back.)
check("parameters: the name of the netCDF file is an INPUT of the tool, so that ArcGIS does not delete an earlier "
      "file of that name before the run; six values are given back, the file written first and the group layer last",
      d.P["out_netcdf"].direction == "Input" and [p_.name for p_ in d.params if p_.parameterType == "Derived"]
      == ["out_file", "time_steps_written", "run_summary", "out_layers", "out_waves_netcdf", "out_group"]
      and [p_.name for p_ in d.params if p_.direction == "Output"][0] == "out_file",
      (d.P["out_netcdf"].direction, [p_.name for p_ in d.params if p_.parameterType == "Derived"]))
check("the tool is in the toolbox's list and in the Data Tools toolset", pyt.ERA5ClimateData in pyt.Toolbox().tools
      and pyt.ERA5ClimateData().category == "Data Tools" and pyt.ERA5ClimateData().label == "ERA5 Climate Data")
check("the tool's outputs are checked for where they are written, as every tool's are",
      bool(pyt.ERA5ClimateData.__dict__.get("outputs_checked")))

# ---- what is hidden and what is suggested ---------------------------------------------------------------------------
check("no workspace folder: no name is suggested", not d.P["out_netcdf"].valueAsText)
arcpy.env.workspace = gdb
d = Dialog()
check("the output is suggested beside the workspace's geodatabase, never in it",
      d.P["out_netcdf"].valueAsText == os.path.join(work, "ERA5_climate.nc"), d.P["out_netcdf"].valueAsText)
with open(os.path.join(work, "ERA5_climate.nc"), "wb") as fh:
    fh.write(b"an earlier file")
d = Dialog()
check("a name that is taken is not suggested", d.P["out_netcdf"].valueAsText == os.path.join(work, "ERA5_climate_2.nc"))
os.remove(os.path.join(work, "ERA5_climate.nc"))
arcpy.env.workspace = None
d = Dialog(**GOOD)
check("days: the clock's parameter is shown", d.P["day_utc_offset"].enabled)
d.change(time_step="Hourly")
check("hours are hours of UTC: the clock's parameter is hidden", not d.P["day_utc_offset"].enabled)
d.change(time_step="Monthly")
check("... and so are months, which are months of UTC", not d.P["day_utc_offset"].enabled)
d.change(variables=[E.T2M.label, E.T_EXTREMES.label])
check("... but a month of the days' highest and lowest temperature is a month of days: the clock is shown for it",
      d.P["day_utc_offset"].enabled and "variables" not in d.said(), str(d.said()))
d.change(day_utc_offset=99)
check("... and a clock that is no clock is refused there too", d.said().get("day_utc_offset", ("", ""))[0] == "error")
d.change(variables=[E.T2M.label])
check("... and hidden again when that choice is taken away; what the hidden parameter still holds is no error",
      not d.P["day_utc_offset"].enabled and "day_utc_offset" not in d.said(), str(d.said()))
d.change(time_step="Hourly", variables=[E.T2M.label, E.T_EXTREMES.label])
check("... by the hour the choice is not offered, and the clock stays hidden", not d.P["day_utc_offset"].enabled
      and d.said().get("variables", ("", ""))[0] == "error")
d.change(time_step="Daily", variables=[E.WIND.label], day_utc_offset=None)
check("... and it is shown again for days", d.P["day_utc_offset"].enabled)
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
      and s["date_from"][0] == "error" and "ERA5 begins on 1 January 1940" in s["date_from"][1]
      and s["date_to"][0] == "error" and s["out_netcdf"][0] == "error" and ".nc" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, extent=arcpy.Extent(-97, 38, -96, 39, spatial_reference=arcpy.SpatialReference(4326)))).said()
check("a layer AND a rectangle: one or the other", s.get("extent", ("", ""))[0] == "error" and "not both" in s["extent"][1])
s = Dialog(extent=arcpy.Extent(-97, 38, -96, 39, spatial_reference=arcpy.SpatialReference(4326)), date_from=GOOD["date_from"],
           date_to=GOOD["date_to"], out_netcdf=GOOD["out_netcdf"]).said()
check("a rectangle alone is a study area", s == {}, str(s))
s = Dialog(**dict(GOOD, date_from=datetime.datetime(2025, 3, 1))).said()
check("a first day after the last day", s.get("date_to", ("", ""))[0] == "error" and "later than the last day" in s["date_to"][1])
s = Dialog(**dict(GOOD, date_from=datetime.datetime(1939, 12, 31))).said()
check("a first day before ERA5 begins is refused in the dialog, with the day it begins",
      s.get("date_from", ("", ""))[0] == "error" and "1 January 1940" in s["date_from"][1], str(s))
d = Dialog(**dict(GOOD, date_from=datetime.datetime(1949, 6, 1)))
check("1949 is fine for ERA5", d.said() == {})
d.change(dataset="ERA5-Land")
s = d.said()
check("... and too early for ERA5-Land, which begins in 1950", s.get("date_from", ("", ""))[0] == "error"
      and "ERA5-Land begins on 1 January 1950" in s["date_from"][1], str(s))
today = datetime.date.today()
s = Dialog(**dict(GOOD, date_to=datetime.datetime(today.year, today.month, today.day))).said()
check("a last day of today: a warning that the newest time steps may not be there yet, and that the run says which",
      s.get("date_to", ("", ""))[0] == "warning" and "left out" in s["date_to"][1], str(s))
old = today - datetime.timedelta(days=60)
s = Dialog(**dict(GOOD, date_to=datetime.datetime(old.year, old.month, old.day))).said()
check("a last day two months back: no such warning for days", "date_to" not in s, str(s))
last_month = today.replace(day=1) - datetime.timedelta(days=1)
s = Dialog(**dict(GOOD, time_step="Monthly", date_to=datetime.datetime(last_month.year, last_month.month, 1))).said()
check("months: last month may not be in the monthly values yet", s.get("date_to", ("", ""))[0] == "warning")
s = Dialog(**dict(GOOD, time_step="Monthly", date_from=None, date_to=None)).said()
check("months: the days asked for are any day of the first and of the last month",
      "any day of the first month" in s["date_from"][1] and "any day of the last month" in s["date_to"][1])
for bad in (-13, 15):
    s = Dialog(**dict(GOOD, day_utc_offset=bad)).said()
    check("a clock %d hours from UTC is refused" % bad, s.get("day_utc_offset", ("", ""))[0] == "error"
          and "0 is UTC" in s["day_utc_offset"][1])
check("clocks from 12 hours behind UTC to 14 ahead are taken", all(
    "day_utc_offset" not in Dialog(**dict(GOOD, day_utc_offset=v)).said() for v in (-12, 0, 14)))
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(folder, "wind.tif"))).said()
check("an output that is no netCDF file", s.get("out_netcdf", ("", ""))[0] == "error" and ".nc" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(gdb, "wind.nc"))).said()
check("an output in a geodatabase", s.get("out_netcdf", ("", ""))[0] == "error" and "geodatabase" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(work, "no_such_folder", "wind.nc"))).said()
check("an output in a folder that is not there", s.get("out_netcdf", ("", ""))[0] == "error" and "does not exist" in s["out_netcdf"][1])
with open(os.path.join(folder, "there.nc"), "wb") as fh:
    fh.write(b"an earlier file")
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(folder, "there.nc"))).said()
check("an output file that exists: a warning that a run replaces it only when the new file is whole",
      s.get("out_netcdf", ("", ""))[0] == "warning" and "A run replaces it when the new file is whole" in s["out_netcdf"][1]
      and "fails or is cancelled leaves it as it is" in s["out_netcdf"][1], str(s))
held_ = open(os.path.join(folder, "there.nc"), "rb")
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(folder, "there.nc"))).said()
held_.close()
check("an output file that exists and is open in a program: a warning that the run would stop at its start",
      s.get("out_netcdf", ("", ""))[0] == "warning" and "is open in a program" in s["out_netcdf"][1]
      and "would stop at its start" in s["out_netcdf"][1], str(s))
arcpy.env.overwriteOutput = False
s = Dialog(**dict(GOOD, out_netcdf=os.path.join(folder, "there.nc"))).said()
arcpy.env.overwriteOutput = True
check("an output file that exists, where ArcGIS is set not to let tools replace datasets: an error",
      s.get("out_netcdf", ("", ""))[0] == "error" and "already exists" in s["out_netcdf"][1], str(s))
s = Dialog(**dict(GOOD, max_output_gb=0)).said()
check("a size limit of nothing", s.get("max_output_gb", ("", ""))[0] == "error")
s = Dialog(**dict(GOOD, variables=[E.T2M.label, E.SST.label, E.SNOW_DEPTH.label], dataset="ERA5-Land")).said()
check("a choice the dataset does not hold is refused in the dialog, by its name and with the reason",
      s.get("variables", ("", ""))[0] == "error" and s["variables"][1].startswith(
          "Not offered for ERA5-Land with the daily time step. Sea surface temperature: ERA5-Land does not hold it.")
      and "Snow depth" not in s["variables"][1] and "Air temperature" not in s["variables"][1], str(s))
s = Dialog(**dict(GOOD, variables=[E.T_EXTREMES.label], time_step="Hourly")).said()
check("... and one that is not written for the time step", s.get("variables", ("", ""))[0] == "error"
      and "Not offered for ERA5 with the hourly time step." in s["variables"][1]
      and "choose the daily or the monthly time step" in s["variables"][1], str(s))
check("the depth of the snow is offered for ERA5 as well as for ERA5-Land, at every time step, and a month of the "
      "days' highest and lowest temperature for both",
      all("variables" not in Dialog(**dict(GOOD, variables=[E.SNOW_DEPTH.label], dataset=ds, time_step=ts)).said()
          for ds in E.DATASETS for ts in E.TIME_STEPS)
      and all("variables" not in Dialog(**dict(GOOD, variables=[E.T_EXTREMES.label], dataset=ds, time_step="Monthly")).said()
              for ds in E.DATASETS))
side = os.path.join(folder, "wind_waves.nc")
with open(side, "wb") as fh:
    fh.write(b"an earlier waves file")
s = Dialog(**dict(GOOD, variables=[E.T2M.label, E.WAVES.label])).said()
check("waves with other choices, and the waves' own file exists: a warning that names it, where outputs may be replaced",
      s.get("out_netcdf", ("", ""))[0] == "warning" and side in s["out_netcdf"][1]
      and "replaced when the run ends well" in s["out_netcdf"][1], str(s))
arcpy.env.overwriteOutput = False
s = Dialog(**dict(GOOD, variables=[E.T2M.label, E.WAVES.label])).said()
check("... and an error where they may not be", s.get("out_netcdf", ("", ""))[0] == "error" and side in s["out_netcdf"][1], str(s))
arcpy.env.overwriteOutput = True
check("... waves alone go to the file that was named, and other choices write no second file: nothing is said",
      Dialog(**dict(GOOD, variables=[E.WAVES.label])).said() == {} and Dialog(**GOOD).said() == {})
# both files of an earlier run are there (independent review, 2026-12-25: the warning named the first only)
main_ = GOOD["out_netcdf"]
made_main_ = not os.path.isfile(main_)
if made_main_:
    with open(main_, "wb") as fh:
        fh.write(b"an earlier file")
s = Dialog(**dict(GOOD, variables=[E.T2M.label, E.WAVES.label])).said()
check("waves with other choices, and BOTH files of an earlier run exist: the warning speaks of both",
      s.get("out_netcdf", ("", ""))[0] == "warning" and s["out_netcdf"][1].startswith("This file exists.")
      and side in s["out_netcdf"][1] and "replaced when the run ends well" in s["out_netcdf"][1], str(s))
held_ = open(side, "rb")
s = Dialog(**dict(GOOD, variables=[E.T2M.label, E.WAVES.label])).said()
held_.close()
check("... and when a program has the waves' file open, it says that a run would stop at its start",
      s.get("out_netcdf", ("", ""))[0] == "warning" and side in s["out_netcdf"][1]
      and "is open in a program, so a run would stop at its start" in s["out_netcdf"][1], str(s))
if made_main_:
    os.remove(main_)
os.remove(side)
s = Dialog(**dict(GOOD, max_wait_minutes=0)).said()
check("a wait of no minutes", s.get("max_wait_minutes", ("", ""))[0] == "error")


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
    tool = pyt.ERA5ClimateData()
    params = tool.getParameterInfo()
    P_ = {p_.name: p_ for p_ in params}
    for name_, value_ in values.items():
        if isinstance(value_, list):
            P_[name_].values = value_
        else:
            P_[name_].value = value_
    tool.updateParameters(params)                              # as ArcGIS does before a run, in a script too
    msgs_ = Msgs()
    tool.execute(params, msgs_)
    return P_, msgs_


pyt.importlib = types.SimpleNamespace(reload=lambda module: module)       # the engine is not loaded afresh, so the stand-in stays
made = []


def stand_in(key=None, **_more):
    made.append(key)
    return fake


fake = Fake()
fake.dois = {i: p[0].rsplit("DOI: ", 1)[1] for i, p in E.CITATIONS.items()}   # the DOIs Copernicus's records give
with pointed(E, Service=stand_in, stored_key=lambda: "a-key-from-the-test"):
    out_path = os.path.join(folder, "wind.nc")
    P, msgs = run_tool(**GOOD)
    check("a run through the tool: no error, and the file is written", msgs.all("error") == "" and os.path.isfile(out_path),
          msgs.all())
    check("... with the key the engine read for itself, which the tool never held", made == ["a-key-from-the-test"]
          and "a-key-from-the-test" not in msgs.all())
    got, attrs, _va = read_out(out_path)
    lats, lons = [float(v) for v in got["lat"]], [float(v) for v in got["lon"]]
    want = expect(H(datetime.datetime(2025, 2, 1)) + 6, 24, lats, lons)
    check("... the study area is taken from the features' own coordinate system to degrees: its cells, and one more "
          "all round", np.allclose(lons, WINDOW.lon_centers()) and np.allclose(lats, WINDOW.lat_centers())
          and abs(lons[0] + 97.25) < 1e-9 and abs(lats[-1] - 38.0) < 1e-9, "%s %s" % (lons, lats))
    check("... four days on the study area's own clock (UTC-6), with the right values",
          got["ws10"].shape[0] == 4 and attrs["days_clock"] == "UTC-6"
          and all(np.allclose(got[c][2], want[c], atol=2e-4) for c in want))
    check("... the tool gives back the file it wrote", "out_file" in P
          and str(P["out_file"].valueAsText or "") == out_path, str(P.get("out_file") and P["out_file"].valueAsText))
    check("... the tool gives back the number of time steps and a layer for each variable",
          P["time_steps_written"].value == 4 and sorted(str(P["out_layers"].valueAsText).split(";"))
          == sorted("wind_" + c for c in ("ws10", "wd10", "u10", "v10", "steady10")), str(P["out_layers"].valueAsText))
    summary = json.loads(P["run_summary"].valueAsText)
    check("... and a summary the add-in's window can read", summary["planned_only"] is False and summary["periods"] == 4
          and summary["requests"] == 2 and summary["cols"] == WINDOW.cols and summary["rows"] == WINDOW.rows
          and summary["clock"] == "UTC-6"
          and summary["path"] == out_path and summary["missing"] == 0 and summary["preliminary"] == 0
          and summary["bytes"] == os.path.getsize(out_path)
          and abs(summary["west"] + 97.375) < 1e-9 and summary["units"] == E.UNITS_COMMON
          and 0 < summary["expected_seconds"] < 900 and len(summary["files"]) == 1
          and summary["files"][0]["path"] == out_path and summary["files"][0]["grid"] == E.GRID_MAIN
          and not P["out_waves_netcdf"].valueAsText, str(summary))
    check("... the messages say what was asked of Copernicus, what was written and whom to credit",
          "2 requests to Copernicus" in msgs.all() and "Wrote " + out_path in msgs.all()
          and "Copernicus Climate Change Service" in msgs.all() and "CC-BY" in msgs.all(), msgs.all())
    check("... the metadata is beside the file", os.path.isfile(out_path + ".xml") and "not measurements" in open(
        out_path + ".xml", encoding="utf-8").read())
    # Jeff, 5 December 2026: the run's report and the output's metadata carry Copernicus's own citations
    day = E.accessed_words(datetime.date.today())
    said_lines = [t for k, t in msgs.lines if k == "message"]
    entry = "Catalogue entry: " + E.CITATIONS["reanalysis-era5-single-levels"][0] + " (Accessed on " + day + ")"
    data = "Data: " + E.CITATIONS["reanalysis-era5-single-levels"][1] + " (Accessed on " + day + ")"
    check("... the report ends with how Copernicus asks for the data to be cited: its lead, the catalogue entry and "
          "the data, in its own wording with today as the date of access",
          said_lines[-3:] == [E.CITE_LEAD, entry, data] and "Hersbach, H., Bell, B." in data
          and "Th" + chr(0xE9) + "paut, J-N. (2023)" in data, str(said_lines[-4:]))
    import html as html_
    import xml.etree.ElementTree as ET_
    root_ = ET_.parse(out_path + ".xml").getroot()
    text_of = lambda tag: html_.unescape(html_.unescape("".join(root_.find(tag).itertext())))    # noqa: E731
    check("... and so does the metadata ArcGIS wrote, in the description and the credits, with the letters of the "
          "authors' names as Copernicus writes them",
          "How to cite the data." in text_of("dataIdInfo/idAbs") and entry in text_of("dataIdInfo/idAbs")
          and data in text_of("dataIdInfo/idAbs") and entry in text_of("dataIdInfo/idCredit")
          and data in text_of("dataIdInfo/idCredit"), text_of("dataIdInfo/idCredit")[-700:])

    # the choices the tool starts with, in the units it starts with, and then in the units of the source
    fake = Fake()
    start = {k: v for k, v in GOOD.items() if k != "variables"}
    out_path = os.path.join(folder, "start.nc")
    P, msgs = run_tool(**dict(start, out_netcdf=out_path))
    got, attrs, va = read_out(out_path)
    first = H(datetime.datetime(2025, 2, 1)) + 6
    check("a run with nothing chosen by the user: the air temperature in degrees Celsius and the precipitation in "
          "millimetres, a layer for each", msgs.all("error") == ""
          and np.allclose(got["t2m"][2], mean_of(167, first, 24, lats, lons) - 273.15, atol=2e-4)
          and np.allclose(got["tp"][2], 1000.0 * total_of(228, first, 24, lats, lons), rtol=3e-5, atol=2e-4)
          and va["t2m"]["units"] == "degree_Celsius" and va["tp"]["units"] == "mm"
          and sorted(str(P["out_layers"].valueAsText).split(";")) == ["start_t2m", "start_tp"]
          and "common units" in msgs.all(), msgs.all())
    fake = Fake()
    out_path = os.path.join(folder, "source.nc")
    P, msgs = run_tool(**dict(start, out_netcdf=out_path, units=E.UNITS_SOURCE))
    got, attrs, va = read_out(out_path)
    check("... and in the units of the source when those are chosen", msgs.all("error") == ""
          and np.allclose(got["t2m"][2], mean_of(167, first, 24, lats, lons), atol=2e-4) and va["t2m"]["units"] == "K"
          and va["tp"]["units"] == "m" and json.loads(P["run_summary"].valueAsText)["units"] == E.UNITS_SOURCE, msgs.all())

    # the ocean waves with something else: two files, both given back, layers from both
    fake = Fake()
    out_path = os.path.join(folder, "sea.nc")
    P, msgs = run_tool(**dict(start, out_netcdf=out_path, variables=[E.T2M.label, E.WAVES.label], day_utc_offset=0))
    summary = json.loads(P["run_summary"].valueAsText)
    side = os.path.join(folder, "sea_waves.nc")
    wgot, _wattrs, _wva = read_out(side)
    wl, wo = [float(v) for v in wgot["lat"]], [float(v) for v in wgot["lon"]]
    check("waves with another choice, through the tool: the waves' file is written beside the output and given back",
          msgs.all("error") == "" and os.path.isfile(out_path) and os.path.isfile(side)
          and os.path.normcase(str(P["out_waves_netcdf"].valueAsText)) == os.path.normcase(side)
          and [f["path"] for f in summary["files"]] == [out_path, side]
          and [f["grid"] for f in summary["files"]] == [E.GRID_MAIN, E.GRID_WAVES]
          and summary["bytes"] == os.path.getsize(out_path) + os.path.getsize(side)
          and "Wrote " + out_path in msgs.all() and "Wrote " + side in msgs.all()
          and os.path.isfile(side + ".xml"), msgs.all())
    check("... its values are the waves' own, on their half-degree cells",
          np.allclose(wgot["swh"][2], mean_of(140229, H(datetime.datetime(2025, 2, 1)), 24, wl, wo), atol=2e-4)
          and all(abs(v * 2 - round(v * 2)) < 1e-9 for v in wl + wo))
    layers_made = str(P["out_layers"].valueAsText).split(";")
    check("... a layer for each variable of both files (eleven here), each named for its own file",
          len(summary["variables"]) == 11 and len(layers_made) == 11 and layers_made[0] == "sea_t2m"
          and layers_made[1] == "sea_waves_swh" and "Layers were made for the first" not in msgs.all(),
          "%s | %s" % (layers_made, msgs.all()))
    # In ArcGIS Pro, more than two layers of a run go to the map as ONE group layer (Jeff, 30 December 2026). The
    # runs above were outside it, where there is no map: their layers came back singly, and no group.
    check("outside ArcGIS Pro: no group layer", not P["out_group"].valueAsText and "For the map" not in msgs.all())
    check("the labels a run of ERA5 Climate Data gives back (an hour, a day, a month) are read for the group's name",
          [E.P.date_words(E.plan_steps(s_, datetime.date(2025, 1, 30), datetime.date(2025, 2, 2))[0].label)
           for s_ in (E.STEP_HOURLY, E.STEP_DAILY, E.STEP_MONTHLY)] == ["30 Jan 2025 00:00", "30 Jan 2025", "Jan 2025"])

    class PretendMap(object):
        name = "Map"

        def __init__(self, names_):
            self.names = list(names_)

        def listLayers(self):
            return [types.SimpleNamespace(name=n_, longName=n_, isGroupLayer=False) for n_ in self.names]

        def listTables(self):
            return []

    def group_folders():
        return set(f_ for f_ in os.listdir(tempfile.gettempdir()) if f_.startswith("era5_layers_"))

    folders_before = group_folders()
    GROUP = "ERA5, 30 Jan 2025 to 2 Feb 2025"
    real_maps, real_group = E.P.project_maps, E.P.layers_as_group
    E.P.project_maps = lambda: [PretendMap(["World Topographic Map"])]
    try:
        fake = Fake()
        out_path = os.path.join(folder, "sea2.nc")
        side = os.path.join(folder, "sea2_waves.nc")
        P, msgs = run_tool(**dict(start, out_netcdf=out_path, variables=[E.T2M.label, E.WAVES.label], day_utc_offset=0))
        group_file = str(P["out_group"].valueAsText or "")
        check("in ArcGIS Pro (pretended), a run of two files and eleven variables: the tool gives ONE group layer file, "
              "and no single layers",
              msgs.all("error") == "" and os.path.isfile(out_path) and os.path.isfile(side)
              and os.path.basename(group_file) == "ERA5_layers.lyrx" and os.path.isfile(group_file)
              and not P["out_layers"].valueAsText,
              "%r %r %s" % (group_file, P["out_layers"].valueAsText, msgs.all()[-400:]))
        check("... the messages name the group, by the dataset and the days of the file, and the layer at its top",
              ("For the map: one group layer, %s, with the run's 11 layers. sea2_t2m is at the top with its legend open; "
               "the layers below it are closed." % GROUP) in msgs.all(), msgs.all()[-500:])
        if os.path.isfile(group_file):
            with open(group_file, encoding="utf-8") as fh_:
                doc_ = json.load(fh_)
            names_ = [x_["name"] for x_ in doc_["layerDefinitions"]]
            check("... the file holds the group and the eleven layers, each named for its own file: the first file's "
                  "variable at the top, then the ocean waves' ten; the group and its top layer open, the others closed",
                  names_[:3] == [GROUP, "sea2_t2m", "sea2_waves_swh"] and len(names_) == 12
                  and all(n_.startswith("sea2_waves_") for n_ in names_[2:])
                  and [x_["expanded"] for x_ in doc_["layerDefinitions"]] == [True, True] + [False] * 10, str(names_))
            file_ = arcpy.mp.LayerFile(group_file)
            got_ = file_.listLayers()
            cims_ = [x_.getDefinition("V3") for x_ in got_]
            check("... ArcGIS reads the file as ONE group with the eleven layers, every one sound, a raster layer with "
                  "its time; the first shows the first file, and the others the ocean waves' file",
                  len(got_) == 12 and got_[0].isGroupLayer and not any(x_.isBroken for x_ in got_)
                  and all(x_.isRasterLayer and x_.supports("TIME") for x_ in got_[1:])
                  and out_path.lower() in cims_[1].dataConnection.dataset.lower()
                  and all(side.lower() in c_.dataConnection.dataset.lower() for c_ in cims_[2:]),
                  str([x_.longName for x_ in got_]))
            del file_, got_, cims_
        fake = Fake()
        P, msgs = run_tool(**dict(start, out_netcdf=os.path.join(folder, "pair.nc")))
        check("... a run of two variables is not grouped: its two layers are given singly, as before",
              msgs.all("error") == "" and not P["out_group"].valueAsText and "For the map" not in msgs.all()
              and sorted(str(P["out_layers"].valueAsText).split(";")) == ["pair_t2m", "pair_tp"], msgs.all()[-300:])

        def refuses(*a_, **k_):
            raise RuntimeError("no group today")

        E.P.layers_as_group = refuses
        fake = Fake()
        P, msgs = run_tool(**dict(GOOD, out_netcdf=os.path.join(folder, "single.nc")))
        check("... where the group cannot be made, the run does not fail: the layers are given singly, as before",
              msgs.all("error") == "" and not P["out_group"].valueAsText and "For the map" not in msgs.all()
              and sorted(str(P["out_layers"].valueAsText).split(";"))
              == sorted("single_" + c_ for c_ in ("ws10", "wd10", "u10", "v10", "steady10")), msgs.all()[-300:])
    finally:
        E.P.project_maps, E.P.layers_as_group = real_maps, real_group
    for f_ in group_folders() - folders_before:                  # the folders of layer files this suite made
        shutil.rmtree(os.path.join(tempfile.gettempdir(), f_), ignore_errors=True)
    fake = Fake()
    P, msgs = run_tool(**dict(start, out_netcdf=os.path.join(folder, "many.nc"),
                              variables=[E.SOIL_WATER.label, E.SOIL_TEMPERATURE.label, E.WIND.label]))
    layers_made = str(P["out_layers"].valueAsText).split(";")
    check("a run of thirteen variables: a layer for every one of them (Jeff, 5 December 2026: no cap), and no "
          "message that any was left out",
          msgs.all("error") == "" and not hasattr(pyt.ERA5ClimateData, "_MOST_LAYERS") and len(layers_made) == 13
          and sorted(layers_made) == sorted(
              "many_" + c for c in ["swvl1", "swvl2", "swvl3", "swvl4", "stl1", "stl2", "stl3", "stl4",
                                    "ws10", "wd10", "u10", "v10", "steady10"])
          and "Layers were made for the first" not in msgs.all()
          and "A layer could not be made" not in msgs.all(), "%s | %s" % (layers_made, msgs.all()))

    # a look before the run
    fake = Fake()
    kept = os.path.join(folder, "kept.nc")
    with open(kept, "wb") as fh:
        fh.write(b"an earlier file")
    P, msgs = run_tool(**dict(GOOD, out_netcdf=kept, plan_only=True, dataset="ERA5-Land", time_step="Monthly",
                              date_from=datetime.datetime(2020, 1, 1), date_to=datetime.datetime(2024, 12, 31)))
    summary = json.loads(P["run_summary"].valueAsText)
    check("a look through the tool: nothing is requested, checked or written, and the file named is left alone",
          msgs.all("error") == "" and not fake.sent and P["time_steps_written"].value == 0
          and open(kept, "rb").read() == b"an earlier file" and not P["out_netcdf"].valueAsText, msgs.all())
    check("... it says how many requests the run would be and how large the file", summary["planned_only"] is True
          and summary["periods"] == 60 and summary["requests"] >= 1 and summary["bytes_before_compression"] > 0
          and "Nothing was downloaded" in msgs.all() and "requests to Copernicus" in msgs.all()
          and summary["licence_pages"] == [E.licence_page("reanalysis-era5-land")]
          and summary["expected_seconds"] > 0 and "Expected wait: about" in msgs.all()
          and len(summary["files"]) == 1 and "path" not in [k for k, v in summary["files"][0].items() if v], str(summary))
    check("... and needs no key", made[-1] is None, str(made))
    P, msgs = run_tool(**dict(GOOD, plan_only=True, time_step="Monthly", variables=[E.T2M.label, E.T_EXTREMES.label],
                              date_from=datetime.datetime(2025, 2, 1), date_to=datetime.datetime(2025, 2, 28),
                              day_utc_offset=-7))
    summary = json.loads(P["run_summary"].valueAsText)
    check("a look at a month of the days' highest and lowest: the days' clock given is the one the run would use",
          msgs.all("error") == "" and summary["clock"] == "UTC-7" and summary["periods"] == 1
          and "their days run from midnight to midnight of the clock UTC-7" in msgs.all(), msgs.all())
    P, msgs = run_tool(**dict(GOOD, plan_only=True, time_step="Monthly", variables=[E.T2M.label],
                              date_from=datetime.datetime(2025, 2, 1), date_to=datetime.datetime(2025, 2, 28),
                              day_utc_offset=99))
    summary = json.loads(P["run_summary"].valueAsText)
    check("... and where the clock means nothing (other months), what the hidden parameter holds is not handed on",
          msgs.all("error") == "" and summary["clock"] == "UTC" and "days run from" not in msgs.all(), msgs.all())

    # what can go wrong, as the user meets it
    fake = Fake(licences=())
    P, msgs = run_tool(**dict(GOOD, out_netcdf=os.path.join(folder, "nolic.nc")))
    check("a licence not accepted: one error that names Copernicus's page, and no traceback",
          len([1 for k, _t in msgs.lines if k == "error"]) == 1 and "manage-licences" in msgs.all("error")
          and "Traceback" not in msgs.all() and not os.path.exists(os.path.join(folder, "nolic.nc")), msgs.all("error"))
    fake = Fake(statuses=["accepted"])
    def cancel_at_the_first_wait(seconds, cancelled):
        raise E.Cancelled()

    with pointed(E, _sleep=cancel_at_the_first_wait):
        P, msgs = run_tool(**dict(GOOD, out_netcdf=os.path.join(folder, "cancel.nc")))
    check("cancelled while waiting: a warning, no error, no file, and the request is taken out of the queue",
          msgs.all("error") == "" and "Cancelled. No netCDF file was written." in msgs.all("warning")
          and not os.path.exists(os.path.join(folder, "cancel.nc")) and fake.dismissed == ["job1"], msgs.all())
    check("cancelled while waiting: the run says that the request was taken out of Copernicus's queue, and says "
          "nothing of an earlier file where there was none",
          "The request was taken out of Copernicus's queue." in msgs.all("message")
          and "earlier file" not in msgs.all("warning"), msgs.all())
    fake = Fake(statuses=["accepted"])
    with open(os.path.join(folder, "cancel_kept.nc"), "wb") as fh:
        fh.write(b"an earlier file")
    with pointed(E, _sleep=cancel_at_the_first_wait):
        P, msgs = run_tool(**dict(GOOD, out_netcdf=os.path.join(folder, "cancel_kept.nc")))
    check("cancelled while waiting, with an earlier file of the name: the file is as it was, and the run says so",
          open(os.path.join(folder, "cancel_kept.nc"), "rb").read() == b"an earlier file"
          and "The earlier file of that name is as it was." in msgs.all("warning"), msgs.all())
    # the add-in's window hands the tool TEXT: a rectangle of degrees with no coordinate system, the dates as
    # year-month-day, the numbers as text (Era5Actions.RunToolAsync)
    fake = Fake()
    P, msgs = run_tool(extent="-97 38 -96 39", dataset="ERA5", time_step="Daily", date_from="2025-01-30",
                       date_to="2025-02-02", day_utc_offset="-7", units=E.UNITS_SOURCE, max_output_gb="5",
                       max_wait_minutes="120", plan_only="true")
    summary = json.loads(P["run_summary"].valueAsText or "{}")
    check("the window's own forms of the arguments (a typed rectangle, dates and numbers as text) are read as meant",
          msgs.all("error") == "" and summary.get("planned_only") is True and summary.get("periods") == 4
          and summary.get("first") == "2025-01-30" and summary.get("last") == "2025-02-02"
          and summary.get("units") == E.UNITS_SOURCE and summary.get("variables") == ["t2m", "tp"]
          # cells centered from -97.25 to -95.75 and from 37.75 to 39.25 (the rectangle and one cell more all
          # round), so the edges of the outermost cells are half a cell (0.125) beyond
          and summary.get("clock") == "UTC-7" and summary.get("cols") == 7 and summary.get("rows") == 7
          and abs(summary.get("west", 0) + 97.375) < 1e-9 and abs(summary.get("north", 0) - 39.375) < 1e-9
          and not fake.sent, "%s | %s" % (summary, msgs.all()))

    fake = Fake()
    P, msgs = run_tool(**dict(GOOD, study_area=EMPTY, out_netcdf=os.path.join(folder, "empty.nc")))
    check("a study area with no features: said before anything is asked of Copernicus",
          "no features" in msgs.all("error") and not fake.sent and fake.costed == 0, msgs.all())

# ---- through ArcGIS itself: a look never costs the user a file -------------------------------------------------------
arcpy.ImportToolbox(pyt_copy)
kept = os.path.join(folder, "kept_arcgis.nc")
for plan_flag, name in ((True, "a look"), (False, "a run")):
    with open(kept, "wb") as fh:
        fh.write(b"an earlier file")
    try:
        # the empty study area stops the tool's own code before it asks anything of Copernicus
        arcpy.jenness.ERA5ClimateData(study_area=EMPTY, date_from="2025-01-30", date_to="2025-02-02", out_netcdf=kept,
                                      plan_only=plan_flag)
        said = "(no error)"
    except arcpy.ExecuteError:
        said = arcpy.GetMessages(2)
    if plan_flag:
        check("through ArcGIS, a look that names an existing file as its output: the file is STILL THERE",
              os.path.isfile(kept) and open(kept, "rb").read() == b"an earlier file" and "no features" in said, said)
    else:
        # (until 25 December 2026 ArcGIS removed the file before the tool's code ran: the name was an OUTPUT)
        check("through ArcGIS, a run that fails after naming an existing file: the file is STILL THERE",
              os.path.isfile(kept) and open(kept, "rb").read() == b"an earlier file", "the file is gone")
        check("through ArcGIS, the tool's own words reach the user", "no features" in said, said)
try:
    arcpy.jenness.ERA5ClimateData(study_area=EMPTY, date_from="2025-01-30", date_to="2025-02-02",
                                  out_netcdf=os.path.join(folder, "a_new_name.nc"))
    said = "(no error)"
except arcpy.ExecuteError:
    said = arcpy.GetMessages(2)
check("through ArcGIS, a file name that is not there yet is taken by the input box, and the tool's own code is reached",
      "no features" in said and "000732" not in said and "does not exist" not in said, said)

# the arguments in the order and the text forms the add-in's window sends them (Era5Actions.RunToolAsync): ArcGIS
# takes every one, and the tool's own code is reached (it stops at the empty study area, before any request)
try:
    offered = [e.label for e in E.ELEMENTS if not e.reason(E.SET_ERA5, E.STEP_DAILY)]
    assert len(offered) == 26, offered
    # quoted as the window quotes them (Era5Actions.Multi): a label with a space in it, and no other
    arcpy.jenness.ERA5ClimateData(EMPTY, "", "ERA5", ";".join(("'%s'" % label) if " " in label else label
                                                              for label in offered), "Daily",
                                  "2025-01-30", "2025-02-02", "-7", E.UNITS_COMMON, "", "5", "120", "true")
    said = "(no error)"
except arcpy.ExecuteError:
    said = arcpy.GetMessages(2)
check("through ArcGIS, the window's arguments (EVERY choice, each quoted, the units by their words, dates and numbers "
      "as text, in the tool's order) are all accepted", "no features" in said and "000800" not in said and "invalid" not in said.lower(), said)

# ---- whole runs through ArcGIS itself, against a stand-in for the Climate Data Store on this computer ---------------
# The tool loads its engine afresh at every run, so the stand-in's address is written INTO the copy of the engine,
# with a made-up key in place of the reader of the stored one: the stored key is never read, and nothing leaves
# this computer.
KEY = "11111111-2222-3333-4444-555555555555"
JSON = {"Content-Type": "application/json"}


def keyed(status, answer):
    def handler(req):
        if req.headers.get("private-token") != KEY:
            return 401, JSON, json.dumps({"title": "Authentication failed"})
        return status, JSON, json.dumps(answer(req) if callable(answer) else answer)
    return handler


with StandIn() as web:
    maker = Fake()

    def made_file(job_):
        p_ = os.path.join(work, "store_" + job_ + ".nc")
        if not os.path.exists(p_):
            maker.fetch("fake://" + job_, p_)
        return p_

    web.answer("/api/catalogue/v1/collections/", handler=lambda req: (200, JSON, json.dumps(
        maker.collection(req.path.split("/")[-1]))))
    web.answer(lambda req: req.path.endswith("/costing"), json={"id": "size", "cost": 1.0, "limit": 121000.0})
    web.answer(lambda req: req.path.endswith("/execution"), handler=keyed(201, lambda req: {
        "jobID": maker.submit(req.path.split("/")[-2], req.json()["inputs"]), "status": "accepted"}))
    web.answer("/api/retrieve/v1/processes/", json={"inputs": {k: {"schema": {}} for k in (
        "variable", "year", "month", "day", "time", "area", "data_format", "download_format", "product_type")}})
    web.answer("/api/profiles/v1/account/verification/pat", handler=keyed(200, {"email": "someone@example.org"}))
    web.answer("/api/profiles/v1/account/licences", handler=keyed(200, {"licences": [
        {"id": "cc-by", "revision": 1}, {"id": "terms-of-use-cds", "revision": 13}]}))
    web.answer(lambda req: req.path.endswith("/results"), handler=keyed(200, lambda req: {"asset": {"value": {
        "href": web.url + "store/" + req.path.split("/")[-2] + ".nc", "type": "application/netcdf",
        "file:size": os.path.getsize(made_file(req.path.split("/")[-2]))}}}))
    web.answer("/api/retrieve/v1/jobs/", method="DELETE", handler=keyed(200, {"status": "dismissed"}))
    web.answer("/api/retrieve/v1/jobs/", handler=keyed(200, {"status": "successful"}))
    web.answer("/store/", handler=lambda req: (200, {"Content-Type": "application/netcdf"},
                                               open(made_file(os.path.basename(req.path)[:-3]), "rb").read()))
    with io.open(os.path.join(copy_dir, "era5_climate.py"), "a", encoding="utf-8", newline="\n") as fh:
        fh.write(
            "\n\n# ---- written by era5_dialog_test.py: a stand-in on this computer, and a made-up key\n"
            "_RealService = Service\n\n\n"
            "class Service(_RealService):\n"
            "    pause = 0\n    waits = (0,)\n    retry_pause = 0\n    trouble_waits = (0.02,)\n    fetch_waits = (0,)\n\n"
            "    def __init__(self, key=None, base=%r, timeout=10):\n"
            "        _RealService.__init__(self, key, base, timeout)\n\n\n"
            "def stored_key():\n    return %r\n" % (web.url + "api", KEY))

    def sent():
        return len(web.asked(lambda req: req.path.endswith("/execution")))

    def through_arcgis(**values):
        """(the result or None, the tool's messages)."""
        try:
            got_ = arcpy.jenness.ERA5ClimateData(**values)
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
    check("through ArcGIS: the stored key was not read (the made-up one went to the stand-in), and two requests were sent",
          sent() == 2 and all(r.headers.get("private-token") == KEY for r in web.asked(
              lambda req: req.path.endswith("/execution"))), sent())
    first_bytes = open(first_nc, "rb").read() if os.path.isfile(first_nc) else b""
    try:
        os.rename(first_nc, first_nc)
        held_now = False
    except OSError:
        held_now = True
    check("through ArcGIS: the layers the tool made keep the file open, as layers of a map do", held_now)

    # the same name again, for other dates: the tool's own layers hold the file; it removes them and replaces the file
    before_ = sent()
    result, text = through_arcgis(out_netcdf=first_nc, study_area=AREA, date_from="2025-03-03", date_to="2025-03-04")
    check("through ArcGIS, the same name again while the tool's own layers show the file: the run goes through, the "
          "layers are removed when the new file is whole, and the file is replaced",
          result is not None and os.path.normcase(result.getOutput(0)) == os.path.normcase(first_nc)
          and result.getOutput(1) == "2" and open(first_nc, "rb").read() != first_bytes
          and "(a layer of this Python session)" in text and "removed so that the file could be replaced" in text
          and not os.path.exists(os.path.join(folder, "arcgis_run_2.nc")), text[-600:])
    now_bytes = open(first_nc, "rb").read()

    # a run that fails at Copernicus leaves the earlier file, though the tool's layers show it
    web.answer("/api/retrieve/v1/jobs/job4", handler=keyed(200, {"status": "failed", "title": "its reason"}))
    web._rules.insert(0, web._rules.pop())                       # asked before the rule that answers every job
    before_ = sent()
    result, text = through_arcgis(out_netcdf=first_nc, study_area=AREA, date_from="2025-04-03", date_to="2025-04-04")
    check("through ArcGIS, a run that fails at Copernicus: the earlier file, its statistics and its metadata are as they "
          "were", result is None and sent() == before_ + 1 and "could not make the data" in text
          and open(first_nc, "rb").read() == now_bytes and os.path.isfile(first_nc + ".aux.xml")
          and os.path.isfile(first_nc + ".xml") and not os.path.exists(first_nc + ".part"), text[-400:])

    # a file that a program holds, with no layer of it: the run stops before anything is asked
    dummy = os.path.join(folder, "held_by_a_program.nc")
    with open(dummy, "wb") as fh:
        fh.write(b"an earlier file")
    hold = open(dummy, "rb")
    before_, asked_before = sent(), len(web.requests)
    result, text = through_arcgis(out_netcdf=dummy, **ask)
    hold.close()
    check("through ArcGIS, a file that is open in a program and shown by no layer: the run stops before anything is "
          "asked of Copernicus, and the file is as it was", result is None and "is open in another program" in text
          and "nothing was asked of Copernicus" in text and len(web.requests) == asked_before
          and open(dummy, "rb").read() == b"an earlier file", text[-400:])
    arcpy.env.overwriteOutput = False
    asked_before = len(web.requests)
    result, text = through_arcgis(out_netcdf=dummy, **ask)
    arcpy.env.overwriteOutput = True
    check("through ArcGIS, where tools may not replace datasets: a file that exists is refused, and nothing is asked",
          result is None and "already exists" in text and len(web.requests) == asked_before
          and open(dummy, "rb").read() == b"an earlier file", text[-400:])
    # The window's typed rectangle, as the window sends it (Era5Actions.BoxArgument): four numbers and then WGS 84.
    # Until 27 December 2026 the numbers went alone. Outside ArcGIS Pro they were read as degrees; in Pro, in a
    # map with a projected coordinate system, longitude -100 to 100 was reported as 3 by 3 cells (Jeff's run of
    # that day). Looks only: nothing is requested.
    WGS84 = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')
    look = dict(date_from="2025-01-30", date_to="2025-02-02", plan_only=True)
    before_ = sent()
    result, text = through_arcgis(extent="-100 10 100 60 " + WGS84, **look)
    check("through ArcGIS, the window's typed rectangle with its coordinate system: read as degrees (803 by 203 cells)",
          "on 803 by 203 cells" in text, text[-500:])
    arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(3857)
    try:
        result, text = through_arcgis(extent="-100 10 100 60 " + WGS84, **look)
        result0, text0 = through_arcgis(extent="-100 10 100 60", **look)
    finally:
        arcpy.env.outputCoordinateSystem = None
    print("  (bare numbers, where the session's output coordinate system is Web Mercator: %s)"
          % [ln.strip()[:90] for ln in text0.splitlines() if " cells" in ln][:1])
    check("... and the same where the session's output coordinate system is a projected one",
          "on 803 by 203 cells" in text, text[-500:])
    result, text = through_arcgis(extent="170 50 190 60 " + WGS84, **look)
    check("... a rectangle typed past 180 is taken as typed, across the 180th meridian (83 by 43 cells), and no look "
          "requested anything", "on 83 by 43 cells" in text and sent() == before_, text[-500:])
    check("through ArcGIS: every request was one the stand-in expected", web.unanswered == [], str(web.unanswered)[:300])

# ---- the help: the page in the toolbox's table, and the sidecar in step with the tool itself
import xml.etree.ElementTree as ET  # noqa: E402

check("the tool has a help page in the toolbox's table",
      pyt._HELP_PAGES.get("ERA5ClimateData") == "data-tools/era5-climate-data.html", pyt._HELP_PAGES.get("ERA5ClimateData"))
side = os.path.join(TOOLBOXES, "JennessEnterprisesTools.ERA5ClimateData.pyt.xml")
check("the tool has a sidecar", os.path.isfile(side) and os.path.getsize(side) > 5000, side)
if os.path.isfile(side):
    root = ET.parse(side).getroot()
    own = pyt.ERA5ClimateData().getParameterInfo()
    told = [(p.get("name"), p.get("displayname"), p.get("type"), p.get("direction")) for p in root.iter("param")]
    check("... which names every parameter of the tool, in the tool's order, with the tool's own label, kind and direction",
          told == [(p.name, p.displayName, p.parameterType, p.direction) for p in own],
          [a for a, b in zip(told, [(p.name, p.displayName, p.parameterType, p.direction) for p in own]) if a != b][:3])
    check("... every parameter has help, in real paragraphs", all(
        p.find("dialogReference") is not None and len(p.find("dialogReference").findall("para")) >= 1
        and all((q.text or "").strip() or len(q) for q in p.find("dialogReference").findall("para")) for p in root.iter("param")))
    summary, usage = root.find(".//summary"), root.find(".//usage")
    page = pyt._HELP_ROOT + pyt._HELP_PAGES.get("ERA5ClimateData", "")
    check("... the summary is one paragraph that begins with the link to the help page",
          [c.tag for c in summary] == ["para"] and (summary[0].text or "").startswith("View online help files:")
          and summary[0].find("a") is not None and summary[0].find("a").get("href") == page == summary[0].find("a").text,
          ET.tostring(summary, encoding="unicode")[:300])
    check("... the usage is bare text, with bold and italic runs only",
          all(c.tag in ("b", "i") for c in usage.iter() if c is not usage) and "\n\n" in "".join(usage.itertext()))
    code = "\n".join(c.text or "" for c in root.iter("code"))
    options = list(E.DATASETS) + list(E.TIME_STEPS) + list(E.UNIT_CHOICES) + list(E.LABELS)
    check("... the sample for a script imports the toolbox and lists every choice of every list, letter for letter",
          r'arcpy.ImportToolbox(r"C:\path\to\JennessEnterprisesTools.pyt")' in code and "arcpy.jenness.ERA5ClimateData(" in code
          and all('"%s"' % o in code for o in options), [o for o in options if '"%s"' % o not in code][:5])
    words = "".join(root.find(".//tool").itertext())
    check("... it says a layer is made for every variable, and names no cap",
          "a multidimensional raster layer of every variable" in words and "one for each variable" in words
          and "first 12" not in words and "No more than" not in words)
    check("... it gives the short name the file uses for potential evapotranspiration, and Copernicus's own",
          "writes it as pet" in words and "potential evaporation (pev)" in words)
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
print("era5_dialog_test: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
