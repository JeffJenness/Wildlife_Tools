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

"""Weather Station Data, the tool's dialog (the class WeatherStationData of the toolbox): its parameters, what it
hides, empties and suggests, what it says before a run, and the run itself, on the tool's own real arcpy.Parameter
objects. Nothing here touches NOAA: the engine is pointed at the stand-in of weather_stand_in.py. The engine has
its own suite, weather_stations_test.py.

A COPY of the toolbox is loaded, as in every test that loads it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B weather_stations_dialog_test.py
"""
import datetime
import importlib.machinery
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="weather_dialog_")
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
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", os.path.join(copy_dir, "JennessEnterprisesTools.pyt"))
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import weather_stations as W  # noqa: E402    (the copy's)
import weather_stand_in as S  # noqa: E402

check("the engine is the copy's", os.path.dirname(W.__file__) == copy_dir, W.__file__)
W.settings_path = lambda: os.path.join(work, "appdata", "weather_station_settings.json")
W.default_folder = lambda: os.path.join(work, "home", "Weather_Station_downloads")
# the tool reloads its engine before a run, which would undo the pointing at the stand-in: not in this test
pyt.importlib = types.SimpleNamespace(reload=lambda m: m)

gdb = arcpy.management.CreateFileGDB(work, "dialog.gdb")[0]
sr = arcpy.SpatialReference(4326)
POLY = arcpy.management.CreateFeatureclass(gdb, "area", "POLYGON", spatial_reference=sr)[0]
with arcpy.da.InsertCursor(POLY, ["SHAPE@"]) as cur:
    cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(10.0, 40.0), arcpy.Point(10.0, 40.5),
                                              arcpy.Point(10.5, 40.5), arcpy.Point(10.5, 40.0)]), sr)])
PTS = arcpy.management.CreateFeatureclass(gdb, "pts", "POINT", spatial_reference=sr)[0]
with arcpy.da.InsertCursor(PTS, ["SHAPE@XY"]) as cur:
    cur.insertRow([(10.30, 40.30)])


class Pass(object):
    """A parameter as the dialog code meets it on one pass, with the two flags only ArcGIS sets."""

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
    def __init__(self, **given):
        self.tool = pyt.WeatherStationData()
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


# ---- the parameters --------------------------------------------------------------------------------------------
arcpy.env.workspace = gdb
d = Dialog()
names = [p_.name for p_ in d.params]
check("parameters: these, in this order", names == [
    "study_area", "distance", "extent", "station_ids", "time_step", "date_from", "date_to", "clock", "out_stations",
    "out_table", "download_folder", "keep_downloads", "keep_flagged", "max_download_gb", "list_file",
    "rows_written"], names)
check("tool: in the toolbox's list, with its help page", pyt.WeatherStationData in pyt.Toolbox().tools
      and pyt._HELP_PAGES.get("WeatherStationData") == "data-tools/weather-station-data.html")
check("tool: carries the mark of a tool that writes a table (_folder_tables)",
      "_folder_tables" in pyt.WeatherStationData.updateParameters.__qualname__
      or "_folder_tables" in pyt.WeatherStationData.execute.__qualname__,
      (pyt.WeatherStationData.updateParameters.__qualname__, pyt.WeatherStationData.execute.__qualname__))
check("defaults: daily, local clock, downloads kept, flagged values left out",
      d.P["time_step"].valueAsText == W.STEP_DAILY and d.P["clock"].valueAsText == W.CLOCK_LOCAL
      and d.P["keep_downloads"].value is True and d.P["keep_flagged"].value is False)
check("outputs suggested in the workspace geodatabase, never named 'values'",
      os.path.basename(d.P["out_stations"].valueAsText or "") == "Weather_Stations"
      and os.path.basename(d.P["out_table"].valueAsText or "") == "Weather_Station_Records",
      (d.P["out_stations"].valueAsText, d.P["out_table"].valueAsText))
check("the distance is hidden until a layer is given", d.P["distance"].enabled is False)
said = d.said()
check("no study area: said", said.get("study_area", ("",))[0] == "error" and "study area" in said["study_area"][1],
      said.get("study_area"))
check("no dates: said", said.get("date_from", ("",))[0] == "error" and said.get("date_to", ("",))[0] == "error")
check("no folder chosen yet: the dialog names the default folder and says any folder may be chosen, and one that "
      "people share on a network drive",
      said.get("download_folder", ("",))[0] == "warning" and W.default_folder() in said["download_folder"][1]
      and "any folder" in said["download_folder"][1] and "network drive" in said["download_folder"][1]
      and "the same folder" in said["download_folder"][1], said.get("download_folder"))
d.change(extent="10 40 10.5 40.5", station_ids="ZZ000000001")
check("two study areas: refused", d.said().get("station_ids", ("",))[0] == "error", d.said())
d = Dialog(study_area=PTS, date_from=datetime.datetime(2025, 6, 1), date_to=datetime.datetime(2025, 7, 31))
check("a layer shows the distance", d.P["distance"].enabled is True)
check("points with no distance: refused in words", d.said().get("distance", ("",))[0] == "error"
      and "Points and polylines" in d.said()["distance"][1], d.said().get("distance"))
d.change(distance="3 Kilometers")
check("points with a distance: fine", "distance" not in d.said(), d.said().get("distance"))
d.change(distance="2 DecimalDegrees")
check("a distance in degrees: refused", d.said().get("distance", ("",))[0] == "error")
d = Dialog(study_area=POLY, date_from=datetime.datetime(2025, 7, 31), date_to=datetime.datetime(2025, 6, 1))
check("polygons need no distance", "distance" not in d.said(), d.said())
check("a layer with a coordinate system: nothing is said of it", "study_area" not in d.said(), d.said())
# (independent review, 2026-12-25: a layer with no coordinate system gave "No station ... has data")
NO_CS = arcpy.management.CreateFeatureclass(gdb, "no_cs", "POLYGON")[0]
with arcpy.da.InsertCursor(NO_CS, ["SHAPE@"]) as cur:
    cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(400000, 3900000), arcpy.Point(450000, 3900000),
                                              arcpy.Point(450000, 3950000), arcpy.Point(400000, 3900000)]))])
d_no = Dialog(study_area=NO_CS, date_from=datetime.datetime(2025, 6, 1), date_to=datetime.datetime(2025, 7, 31))
check("a layer with no coordinate system: refused in the dialog, in words that say what to do",
      d_no.said().get("study_area", ("", ""))[0] == "error" and "no coordinate system" in d_no.said()["study_area"][1]
      and "Define Projection" in d_no.said()["study_area"][1], d_no.said().get("study_area"))
check("dates in the wrong order: said", d.said().get("date_to", ("",))[0] == "error")
d.change(date_to=datetime.datetime.combine(datetime.date.today(), datetime.time()),
         date_from=datetime.datetime(2025, 6, 1))
check("a span to today: warned that NOAA's newest days come later", d.said().get("date_to", ("",))[0] == "warning",
      d.said().get("date_to"))
d.change(out_table=os.path.join(gdb, "values"))
check("a table named with a word geodatabases keep: refused", d.said().get("out_table", ("",))[0] == "error",
      d.said().get("out_table"))
# two outputs that are one dataset: the table would replace the stations (independent review, 25 December 2026)
d.change(out_stations=os.path.join(gdb, "Weather"), out_table=os.path.join(gdb, "weather"))
check("one name for both outputs: refused at the table, in words that say why",
      d.said().get("out_table", ("", ""))[0] == "error"
      and "have the same name in the same geodatabase" in d.said()["out_table"][1], d.said().get("out_table"))
d.change(out_stations=os.path.join(work, "Weather.shp"), out_table=os.path.join(work, "Weather.dbf"))
check("a shapefile and the dBASE table of its own name: refused", d.said().get("out_table", ("", ""))[0] == "error"
      and "keeps its attributes in Weather.dbf" in d.said()["out_table"][1], d.said().get("out_table"))
d.change(out_stations=os.path.join(gdb, "Weather"), out_table=os.path.join(gdb, "Weather_Records"))
check("two names: fine", "out_table" not in d.said(), d.said().get("out_table"))
d.change(download_folder=os.path.join(gdb))
check("downloads into a geodatabase: refused", d.said().get("download_folder", ("",))[0] == "error")
lf = os.path.join(work, "list.json")
d = Dialog(extent="10 40 10.5 40.5", date_from=datetime.datetime(2025, 6, 1), date_to=datetime.datetime(2025, 7, 31))
check("outputs are filled before a list is asked for", bool(d.P["out_stations"].valueAsText))
d.change(list_file=lf)
check("only a list: the outputs are hidden AND emptied (ArcGIS deletes what a hidden output names)",
      not d.P["out_stations"].enabled and not d.P["out_table"].enabled and not d.P["out_stations"].valueAsText
      and not d.P["out_table"].valueAsText, (d.P["out_stations"].valueAsText, d.P["out_table"].valueAsText))
check("only a list: no output is asked for", not any(k.startswith("out_") for k in d.said()), d.said())
# Jeff, 7 December 2026: a rectangle typed as 170 to -170 reaches the tool as -170 to 170 (ArcGIS puts the lesser
# longitude first): 340 degrees wide, not the 20 across 180 degrees that was meant. The dialog says so.
d = Dialog(extent="170 -20 -170 -10", date_from=datetime.datetime(2025, 6, 1), date_to=datetime.datetime(2025, 7, 31))
wide = d.said().get("extent", ("", ""))
check("180 degrees: ArcGIS turns 170 to -170 into -170 to 170", (d.P["extent"].valueAsText or "").split()[:3:2]
      == ["-170", "170"], d.P["extent"].valueAsText)
check("180 degrees: a rectangle in degrees more than 180 wide is warned of, with the longitudes to type instead",
      wide[0] == "warning" and "340 degrees of longitude wide" in wide[1] and "20 degrees" in wide[1]
      and "as 170 to 190" in wide[1], wide)
for typed in ("170 -20 190 -10", "-102 37 -94.6 40", "-180 -60 180 70"):
    d = Dialog(extent=typed, date_from=datetime.datetime(2025, 6, 1), date_to=datetime.datetime(2025, 7, 31))
    check("180 degrees: no warning for {}".format(typed), "extent" not in d.said(), d.said().get("extent"))


# ---- runs ---------------------------------------------------------------------------------------------------------
class Msgs(object):
    def __init__(self):
        self.lines = []

    def addMessage(self, t):
        self.lines.append(("i", t))

    def addWarningMessage(self, t):
        self.lines.append(("w", t))

    def addErrorMessage(self, t):
        self.lines.append(("e", t))

    def addIDMessage(self, *a):
        self.lines.append(("i", str(a)))


folder = os.path.join(work, "downloads")
with StandIn() as web:
    S.FakeNoaa(web)
    with S.pointed_at(web, W):
        d = Dialog(extent="10 40 10.5 40.5", date_from=datetime.datetime(2025, 6, 1),
                   date_to=datetime.datetime(2025, 7, 31), clock=W.CLOCK_UTC, download_folder=folder,
                   list_file=lf)
        m = Msgs()
        d.tool.execute(d.params, m)
        data = json.load(open(lf, encoding="utf-8"))
        check("run, list only: the window's list, nothing else", not any(k == "e" for k, _t in m.lines)
              and [r["id"] for r in data["stations"]][:2] == ["ZZ000000001", "ZZ000000002"]
              and not os.path.isdir(os.path.join(folder, "daily")), (m.lines[-3:], data.get("stations", [])[:1]))
        check("run, list only: the folder given is remembered", W.same_folder(W.remembered_folder(), folder))
        d = Dialog(extent="10 40 10.5 40.5", date_from=datetime.datetime(2025, 6, 1),
                   date_to=datetime.datetime(2025, 7, 31), clock=W.CLOCK_UTC, download_folder=folder)
        m = Msgs()
        d.tool.execute(d.params, m)
        check("run: no error", not any(k == "e" for k, _t in m.lines), [t for k, t in m.lines if k == "e"])
        check("run: the outputs, and the rows written", arcpy.Exists(d.P["out_stations"].valueAsText)
              and arcpy.Exists(d.P["out_table"].valueAsText) and int(d.P["rows_written"].value or 0) > 50,
              (d.P["out_stations"].valueAsText, d.P["rows_written"].value))
        check("run: the scripting hint, then the engine's report", any("Downloaded" in t for _k, t in m.lines))
        d = Dialog(station_ids="ZZ000000009", date_from=datetime.datetime(2025, 6, 1),
                   date_to=datetime.datetime(2025, 7, 31), download_folder=folder)
        m = Msgs()
        d.tool.execute(d.params, m)
        check("run with no data: one error in plain words, no traceback",
              [k for k, _t in m.lines].count("e") == 1 and "Traceback" not in " ".join(t for _k, t in m.lines),
              m.lines[-2:])
check("no request left this computer", guard.attempts == [], guard.attempts)
guard.stop()
shutil.rmtree(work, ignore_errors=True)
shutil.rmtree(S.FILES, ignore_errors=True)
print("{} passed, {} failed".format(passed, failed))
sys.exit(1 if failed else 0)
