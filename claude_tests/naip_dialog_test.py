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

"""NAIP Imagery, the tool's dialog (the class NAIPImagery of the toolbox): the list of years it offers, the
name it suggests, what it says before a run, and the run itself, on the tool's own real arcpy.Parameter
objects. Nothing here touches a service: the catalog's answers are written out below and given to the engine
in place of its one function that asks, and the imagery is a made-up file read through a stand-in source.
The engine has its own suite, naip_imagery_test.py.

A COPY of the toolbox is loaded, as in every test that loads it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B naip_dialog_test.py
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile
import types

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import no_internet, pointed  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

gdal.UseExceptions()
arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="naip_dialog_")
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
import naip_imagery as N  # noqa: E402    (the copy's)

NEWEST = N.YEAR_NEWEST


# ---- the study areas, and the catalog's answers for them ---------------------------------------------------------
def to(epsg_from, epsg_to, x, y):
    a, b = osr.SpatialReference(), osr.SpatialReference()
    a.ImportFromEPSG(epsg_from)
    b.ImportFromEPSG(epsg_to)
    a.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    b.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return osr.CoordinateTransformation(a, b).TransformPoint(x, y)[:2]


sr14 = arcpy.SpatialReference(26914)
gdb = arcpy.management.CreateFileGDB(work, "areas.gdb")[0]
X0, Y0 = (int(round(v)) for v in to(4269, 26914, -98.0, 38.5))


def square(name, x, y, side):
    path = arcpy.management.CreateFeatureclass(gdb, name, "POLYGON", spatial_reference=sr14)[0]
    with arcpy.da.InsertCursor(path, ["SHAPE@"]) as cur:
        cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x, y), arcpy.Point(x + side, y), arcpy.Point(x + side, y + side),
                                                  arcpy.Point(x, y + side)]), sr14)])
    return path


WEST = square("west", X0 + 100, Y0 + 100, 200)                # 200 m square: three years, one of them part only
EAST = square("east", X0 + 150000, Y0 + 100, 200)             # far to the east: one year
BIG = square("big", X0, Y0, 20000)                            # 20 km square, in the west


def facts(images, gsd, share):
    return {"images": images, "gsd": gsd, "days": ["2023-07-01", "2023-07-20"], "share": share}


asked = []
answer = {"fail": False}


def fake_ask(box, source, timeout):
    asked.append((tuple(round(v, 3) for v in box), source, timeout))
    if answer["fail"]:
        raise N.NaipError("The Planetary Computer at the catalog could not be reached (the test says so).")
    if (box[0] + box[2]) / 2.0 > -97.0:
        return {2022: facts(1, 0.6, 1.0)}
    return {2025: facts(4, 0.3, 1.0), 2023: facts(2, 0.3, 0.6), 2021: facts(4, 0.6, 1.0)}


WEST_LIST = [NEWEST, "2025: 0.3 m cells", "2023: 0.3 m cells, about 60% of the study area's rectangle", "2021: 0.6 m cells"]
EAST_LIST = [NEWEST, "2022: 0.6 m cells"]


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

    def __init__(self, given=None):
        N._YEARS.clear()
        N._YEARS_FAILED.clear()
        del asked[:]
        self.tool = pyt.NAIPImagery()
        self.params = [Pass(p_, False, True) for p_ in self.tool.getParameterInfo()]
        self.P = {p_.name: p_ for p_ in self.params}
        if given is not None:                                  # a script's two passes: everything given, then all validated
            for name_, value_ in given.items():
                self.P[name_].value = value_
                self.P[name_].altered = True
            for p_ in self.params:
                p_.hasBeenValidated = False
            self.tool.updateParameters(self.params)
            for p_ in self.params:
                p_.hasBeenValidated = True
            self.tool.updateParameters(self.params)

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

    def messages(self):
        for p_ in self.params:
            p_.clearMessage()
        self.tool.updateMessages(self.params)
        return {p_.name: (("error" if p_.hasError() else "warning" if p_.hasWarning() else ""), p_.message or "")
                for p_ in self.params}

    def year(self):
        return self.P["year"].valueAsText, list(self.P["year"].filter.list)


with pointed(N, _ask_years=fake_ask):
    # ---- the list of years ---------------------------------------------------------------------------------------
    d = Dialog()
    check("a new dialog offers the newest year, and asks nothing of the catalog", d.year() == (NEWEST, [NEWEST]) and asked == [],
          (d.year(), asked))
    d.change(study_area=WEST)
    check("a study area is chosen: the years with imagery there, newest first, each with its cells and how much it covers",
          d.year() == (NEWEST, WEST_LIST) and len(asked) == 1 and asked[0][1] == N.SOURCE_PC and asked[0][2] <= 10,
          (d.year(), asked))
    d.change(cell_size=2.0).change(out_ndvi=os.path.join(work, "n.tif")).change(year=WEST_LIST[3])
    check("other settings are changed: the catalog is not asked again, and a year chosen stays chosen",
          d.year() == (WEST_LIST[3], WEST_LIST) and len(asked) == 1, (d.year(), len(asked)))
    d.change(margin=500.0)
    check("the distance around the area is changed: the catalog is asked about the wider rectangle, once, and the year stays chosen",
          d.year() == (WEST_LIST[3], WEST_LIST) and len(asked) == 2 and asked[1][0] != asked[0][0], (d.year(), asked))
    d.change(study_area=EAST)
    check("the study area is changed to one with no imagery of the chosen year: the newest, and the new area's years",
          d.year() == (NEWEST, EAST_LIST) and len(asked) == 3, (d.year(), len(asked)))
    d.change(year=EAST_LIST[1]).change(study_area=WEST)
    check("... and back, with a year chosen that the other area lacks: the newest again, from the remembered answer",
          d.year() == (NEWEST, WEST_LIST) and len(asked) == 3, (d.year(), len(asked)))
    d = Dialog()
    d.change(study_area=WEST).change(year=WEST_LIST[2])
    d.change(study_area=BIG)
    check("the study area is changed to one that has the chosen year too: the year is kept, under its new words",
          d.year()[0].startswith("2023: 0.3 m cells") and d.year()[1][0] == NEWEST, d.year())
    d.change(study_area=None)
    check("the study area is taken away: only the newest is offered", d.year() == (NEWEST, [NEWEST]), d.year())
    d = Dialog()
    d.change(extent=arcpy.Extent(X0 + 100, Y0 + 100, X0 + 300, Y0 + 300, spatial_reference=sr14))
    check("a rectangle as the study area: its years", d.year() == (NEWEST, WEST_LIST), d.year())
    d.change(study_area=WEST)
    check("a layer AND a rectangle: no list (the dialog asks for one of them)", d.year() == (NEWEST, [NEWEST]), d.year())

    # a script
    d = Dialog({"study_area": WEST, "year": "2021", "out_raster": os.path.join(work, "s.tif")})
    check("a script gives the year alone: it is the choice of that year", d.year() == (WEST_LIST[3], WEST_LIST) and len(asked) == 1,
          (d.year(), len(asked)))
    d = Dialog({"study_area": WEST, "year": "newest", "out_raster": os.path.join(work, "s.tif")})
    check("a script gives 'newest' in small letters: the choice Newest", d.year()[0] == NEWEST, d.year())
    d = Dialog({"study_area": WEST, "year": "2019", "out_raster": os.path.join(work, "s.tif")})
    check("a script gives a year with no imagery there: it is NOT replaced, so ArcGIS refuses it and lists the years",
          d.year() == ("2019", WEST_LIST), d.year())
    d = Dialog({"study_area": WEST, "year": WEST_LIST[2], "out_raster": os.path.join(work, "s.tif")})
    check("a dialog opened again with a choice's own words: kept", d.year() == (WEST_LIST[2], WEST_LIST), d.year())
    check("the year a choice stands for, as the engine is given it",
          [pyt.NAIPImagery._year_of(t) for t in (WEST_LIST[2], "2021", NEWEST, "newest", "", None, "last year")]
          == ["2023", "2021", NEWEST, NEWEST, NEWEST, NEWEST, "last year"])

    # the catalog cannot be asked
    answer["fail"] = True
    d = Dialog({"study_area": WEST, "year": "2019", "out_raster": os.path.join(work, "s.tif")})
    check("the catalog cannot be asked: any year may be typed (the run asks again), and what was given is kept",
          d.year() == ("2019", []), d.year())
    check("... and it is asked once, not on both of a script's passes", len(asked) == 1, len(asked))
    d.change(source=N.SOURCE_PC)
    check("... nor again within the minute for the same study area: the dialog does not wait twice", len(asked) == 1, len(asked))
    m = d.messages()
    check("... and the dialog raises no error of its own over it", m["year"][0] == "" and m["study_area"][0] == "", (m["year"], m["study_area"]))
    answer["fail"] = False

    # the second source
    d = Dialog()
    d.change(study_area=WEST).change(year=WEST_LIST[3])
    n = len(asked)
    d.change(source=N.SOURCE_USGS)
    check("the second source: one year is all it holds, so Newest is all that is offered; its service is not asked",
          d.year() == (NEWEST, [NEWEST]) and len(asked) == n, (d.year(), len(asked)))
    d = Dialog({"study_area": WEST, "source": N.SOURCE_USGS, "year": "2021", "out_raster": os.path.join(work, "s.tif")})
    check("... and a script that asks it for an older year is not given the newest in silence", d.year() == ("2021", [NEWEST]), d.year())
    d.change(source=N.SOURCE_PC)
    check("... back to the first source: its years again", d.year()[1] == WEST_LIST, d.year())
    d = Dialog({"study_area": WEST, "source": N.SOURCE_USGS, "out_raster": os.path.join(work, "s5.tif"), "cell_size": 5.0})
    m = d.messages()
    check("the second source with a cell size: an error at the cell size, which says to leave it empty or to choose the other source",
          m["cell_size"][0] == "error" and "own cells only" in m["cell_size"][1] and "other source" in m["cell_size"][1], m["cell_size"])
    d.change(source=N.SOURCE_PC)
    check("... and the first source takes the cell size", d.messages()["cell_size"][0] == "", d.messages()["cell_size"])

    # ---- the suggested output name -----------------------------------------------------------------------------------
    arcpy.env.workspace = gdb
    d = Dialog()
    d.change(study_area=WEST)
    first = d.P["out_raster"].valueAsText
    check("the output: a GeoTIFF named NAIP_imagery in the folder that holds the project's geodatabase",
          first == os.path.join(work, "NAIP_imagery.tif"), first)
    with open(os.path.join(work, "NAIP_imagery.tif"), "w") as f:
        f.write("taken")
    d = Dialog()
    d.change(study_area=WEST)
    check("... or the next free name when that one is taken", d.P["out_raster"].valueAsText == os.path.join(work, "NAIP_imagery_2.tif"),
          d.P["out_raster"].valueAsText)
    d.change(out_raster=os.path.join(gdb, "mine")).change(study_area=EAST)
    check("... and a name the user gave is left alone", d.P["out_raster"].valueAsText == os.path.join(gdb, "mine"),
          d.P["out_raster"].valueAsText)
    check("the index rasters are not suggested: they are written only when asked for",
          not d.P["out_ndvi"].valueAsText and not d.P["out_ndwi"].valueAsText)
    os.remove(os.path.join(work, "NAIP_imagery.tif"))

    # ---- what the dialog says ------------------------------------------------------------------------------------------
    d = Dialog()
    m = d.messages()
    check("no study area: an error that asks for one", m["study_area"][0] == "error" and "Give a study area" in m["study_area"][1], m["study_area"])
    d.change(study_area=WEST, extent=arcpy.Extent(X0, Y0, X0 + 50, Y0 + 50, spatial_reference=sr14))
    m = d.messages()
    check("a layer and a rectangle: an error", m["extent"][0] == "error" and "not both" in m["extent"][1], m["extent"])
    d = Dialog()
    d.change(study_area=WEST, out_raster=os.path.join(work, "a.tif"))
    m = d.messages()
    check("a small study area, the newest year: nothing to say", all(k == "" for k, _t in m.values()), {k: v for k, v in m.items() if v[0]})
    d.change(year=WEST_LIST[2])
    m = d.messages()
    check("a year whose imagery lies on part of the area: a warning with the share and the years that cover all of it",
          m["year"][0] == "warning" and "about 60%" in m["year"][1] and "will be NoData" in m["year"][1]
          and "2025, 2021" in m["year"][1], m["year"])
    d.change(year=NEWEST, out_ndvi=os.path.join(work, "a"))
    m = d.messages()
    check("an index under the image's name (a.tif and a): an error", m["out_ndvi"][0] == "error" and "names of their own" in m["out_ndvi"][1],
          m["out_ndvi"])
    d.change(out_ndvi=os.path.join(work, "a_ndvi.img"), out_ndwi="memory\\a_ndwi")
    m = d.messages()
    check("an index in another format, or in the memory workspace: errors that say what will do",
          m["out_ndvi"][0] == "error" and "GeoTIFF" in m["out_ndvi"][1] and m["out_ndwi"][0] == "error"
          and "memory workspace" in m["out_ndwi"][1], (m["out_ndvi"], m["out_ndwi"]))
    d.change(out_ndvi=None, out_ndwi=None, cell_size=0.0, margin=-1.0, max_output_gb=0.0)
    m = d.messages()
    check("a cell size of 0, a negative distance, a limit of 0: an error each",
          [m[k][0] for k in ("cell_size", "margin", "max_output_gb")] == ["error"] * 3, [m[k] for k in ("cell_size", "margin", "max_output_gb")])

    d = Dialog()
    d.change(study_area=BIG, out_raster=os.path.join(work, "big.tif"))
    m = d.messages()
    check("a 20 km square at 0.3 m: the size is said in the dialog, and that the tool will stop before reading",
          m["out_raster"][0] == "warning" and "cells of 0.3 m" in m["out_raster"][1] and "GB before compression" in m["out_raster"][1]
          and "largest output allowed (5 GB)" in m["out_raster"][1] and "stop before reading" in m["out_raster"][1], m["out_raster"])
    exact = N.plan_for((X0, Y0, X0 + 20000, Y0 + 20000), 26914, 0.3)
    check("... and the count of cells is the one a run makes of the square as it lies in its UTM zone, not a rough one from degrees",
          "{:,} by {:,} cells".format(exact.cols, exact.rows) in m["out_raster"][1] and exact.cols in (66667, 66668), m["out_raster"])
    d.change(max_output_gb=50.0)
    m = d.messages()
    check("... with a larger limit: the size and the time, and no more", m["out_raster"][0] == "warning"
          and "stop before reading" not in m["out_raster"][1] and "53 minutes of reading" in m["out_raster"][1], m["out_raster"])
    d.change(out_ndvi=os.path.join(work, "big_ndvi.tif"))
    m2 = d.messages()
    check("... an index adds its own size to it", m2["out_raster"][1] != m["out_raster"][1] and "GB before compression" in m2["out_raster"][1],
          m2["out_raster"])
    d.change(cell_size=3.0, out_ndvi=None)
    m = d.messages()
    check("... at 3 m cells the output is small, but every one of the imagery's own cells is still read: the note says so, with the same reading time",
          m["out_raster"][0] == "warning" and "169.6 MB before compression" in m["out_raster"][1]
          and "the tool reads every one of those (4,444,888,900 cells)" in m["out_raster"][1]
          and "53 minutes of reading" in m["out_raster"][1], m["out_raster"])
    d = Dialog()
    d.change(study_area=BIG, out_raster=os.path.join(work, "big.tif"))
    n_asked = len(asked)
    d.change(margin=500.0)
    m = d.messages()
    check("a distance typed after the study area: the size is still said, from the catalog's answer for the wider rectangle",
          m["out_raster"][0] == "warning" and "GB before compression" in m["out_raster"][1] and len(asked) == n_asked + 1,
          (m["out_raster"], len(asked), n_asked))
    dlg_gdb = arcpy.management.CreateFileGDB(work, "dlg.gdb")[0]
    d = Dialog()
    d.change(study_area=WEST, out_raster=dlg_gdb)
    m = d.messages()
    check("the output raster given as a geodatabase itself: an error, which is what stops ArcGIS from deleting the geodatabase",
          m["out_raster"][0] == "error" and "is a geodatabase" in m["out_raster"][1] and os.path.isdir(dlg_gdb), m["out_raster"])
    d.change(out_raster=os.path.join(work, "one.tif"), out_ndvi=work + "\\.\\one.tif")
    m = d.messages()
    check("one file given for two outputs, spelled two ways: an error", m["out_ndvi"][0] == "error"
          and "names of their own" in m["out_ndvi"][1], m["out_ndvi"])
    d = Dialog()
    d.change(study_area=BIG, out_raster=os.path.join(work, "big.img"))
    m = d.messages()
    check("an error on the output is not replaced by the note on its size", m["out_raster"][0] == "error" and "GeoTIFF" in m["out_raster"][1],
          m["out_raster"])
    with pointed(N, _ask_years=lambda box, source, timeout: {}):
        d = Dialog()
        d.change(study_area=EAST, out_raster=os.path.join(work, "none.tif"))
        m = d.messages()
        check("the catalog lists no imagery on the study area: a warning that says where there is some",
              d.year() == (NEWEST, [NEWEST]) and m["study_area"][0] == "warning" and "lists no NAIP imagery" in m["study_area"][1]
              and "conterminous United States" in m["study_area"][1], (d.year(), m["study_area"]))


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


def make_image(name, x0, y1, cols, rows, year, day):
    a = np.empty((4, rows, cols), np.uint8)
    a[0], a[1], a[2] = 60, 90, 40
    a[3] = 180
    path = os.path.join(work, name + ".tif")
    ds = gdal.GetDriverByName("GTiff").Create(path, cols, rows, 4, gdal.GDT_Byte, ["TILED=YES", "PHOTOMETRIC=RGB", "ALPHA=NO"])
    ds.SetGeoTransform((x0, 1.0, 0, y1, 0, -1.0))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(26914)
    ds.SetProjection(sr.ExportToWkt())
    ds.WriteArray(a)
    ds = None
    box = (x0, y1 - rows, x0 + cols, y1)
    corners = [to(26914, 4269, x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    return N.Image(name, year, day, "ks", 1.0, 26914, box,
                   (min(c[0] for c in corners), min(c[1] for c in corners), max(c[0] for c in corners), max(c[1] for c in corners)), path)


class Local(object):
    name = words = "the test's own files"
    rate = 1.0e7
    covers = ""

    def __init__(self, images):
        self.images = images

    def search(self, box, year=None, cancelled=None, most_pages=None, timeout=None):
        w, s, e, n = box
        return [im for im in self.images if im.lonlat[0] <= e and im.lonlat[2] >= w and im.lonlat[1] <= n and im.lonlat[3] >= s
                and (year is None or im.year == int(year))], True

    def path(self, image):
        return image.href

    def renewed(self):
        return False

    def scrub(self, text):
        return str(text)


IMAGES = [make_image("im23", X0, Y0 + 600, 600, 600, 2023, "2023-07-01"), make_image("im21", X0, Y0 + 600, 600, 600, 2021, "2021-06-15")]
sources = []


def stand_in_source(label):
    sources.append(label)
    return Local(IMAGES)


def run_tool(**values):
    tool = pyt.NAIPImagery()
    params = tool.getParameterInfo()
    P = {p_.name: p_ for p_ in params}
    for name_, value_ in values.items():
        P[name_].value = value_
    msgs = Msgs()
    tool.execute(params, msgs)
    return P, msgs


pyt.importlib = types.SimpleNamespace(reload=lambda module: module)       # the engine is not loaded afresh, so the stand-in stays
with pointed(N, source_for=stand_in_source):
    out_dir = os.path.join(work, "runs")
    os.makedirs(out_dir)
    P, msgs = run_tool(study_area=WEST, year=WEST_LIST[3], out_raster=os.path.join(out_dir, "img"), out_ndvi=os.path.join(out_dir, "img_ndvi.tif"))
    out = P["out_raster"].valueAsText
    check("a run through the tool: the raster is written, and the output is given back under the name it was written to",
          out == os.path.join(out_dir, "img.tif") and os.path.isfile(out) and msgs.all("error") == "", (out, msgs.all("error")))
    check("... of the year the choice stands for, which the tool also gives back as a number",
          P["imagery_year"].value == 2021 and "NAIP imagery of 2021" in msgs.all() and sources == [N.SOURCE_PC],
          (P["imagery_year"].value, sources))
    arr = arcpy.RasterToNumPyArray(out, nodata_to_value=255)
    check("... four bands of the study area's 200 by 200 cells", arr.shape == (4, 200, 200) and (arr[0] == 60).all() and (arr[3] == 180).all(), arr.shape)
    nd = arcpy.RasterToNumPyArray(P["out_ndvi"].valueAsText)
    check("... and the NDVI raster: (180 - 60) / (180 + 60) = 0.5", nd.shape == (200, 200) and np.allclose(nd, 0.5), float(nd.mean()))
    check("... with the help page and the lines for a script in the messages",
          "data-tools/naip-imagery.html" in msgs.all() and "arcpy.jenness.NAIPImagery" in msgs.all(), msgs.all()[:300])
    P, msgs = run_tool(extent=arcpy.Extent(X0 + 100, Y0 + 100, X0 + 180, Y0 + 160, spatial_reference=sr14), source=N.SOURCE_USGS,
                       out_raster=os.path.join(gdb, "from_rectangle"))
    check("a rectangle, the other source named, a geodatabase: written there, the newest year",
          arcpy.Exists(os.path.join(gdb, "from_rectangle")) and P["imagery_year"].value == 2023 and sources[-1] == N.SOURCE_USGS
          and msgs.all("error") == "", (msgs.all("error"), sources))
    before = sorted(os.listdir(out_dir))
    P, msgs = run_tool(study_area=WEST, year="2019", out_raster=os.path.join(out_dir, "none.tif"))
    check("a failure the user can act on: one error message in plain words, no traceback, nothing written",
          "There is no NAIP imagery of 2019" in msgs.all("error") and "Traceback" not in msgs.all() and sorted(os.listdir(out_dir)) == before,
          msgs.all("error"))
    P, msgs = run_tool(study_area=WEST, extent=arcpy.Extent(X0, Y0, X0 + 50, Y0 + 50, spatial_reference=sr14),
                       out_raster=os.path.join(out_dir, "none.tif"))
    check("a layer and a rectangle given to a run: an error, nothing written",
          "not both" in msgs.all("error") and sorted(os.listdir(out_dir)) == before, msgs.all("error"))
    P, msgs = run_tool(study_area=WEST, out_raster=os.path.join(out_dir, "big.tif"), max_output_gb=0.0001)
    check("over the largest output allowed: the size first, then the error; nothing written",
          "This request reads" in msgs.all("message") and "largest output allowed" in msgs.all("error")
          and sorted(os.listdir(out_dir)) == before, msgs.all("error"))

    def cancelling(*a, **k):
        raise N.Cancelled()

    with pointed(N, run=cancelling):
        P, msgs = run_tool(study_area=WEST, out_raster=os.path.join(out_dir, "cancelled.tif"))
    check("cancelled: a warning that says nothing was written, and no error", "Cancelled. No raster was written." in msgs.all("warning")
          and msgs.all("error") == "", msgs.lines[-2:])

check("the tool is in the toolbox's list, has a help page, and its outputs are checked for refused places",
      pyt.NAIPImagery in pyt.Toolbox().tools and pyt._HELP_PAGES.get("NAIPImagery") == "data-tools/naip-imagery.html"
      and pyt.NAIPImagery().category == "Data Tools")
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
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
