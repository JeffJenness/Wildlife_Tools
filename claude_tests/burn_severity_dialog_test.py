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

"""The burn severity tools as ArcGIS runs them: the email address of a bundle request stays out of everything.

ArcGIS writes a run's parameters into the outputs' metadata and into the geoprocessing history. The address the
Burn Severity Portal mails a bundle's link to was an ordinary text parameter, so it was written there in full,
and the run's messages printed it as well, while the window's tooltip said the tool does not keep it
(independent review, 2026-12-25; Jeff: "Remove it."). The parameter is now a hidden string and no message
prints the address.

This suite runs the MTBS tool itself, through arcpy, from a COPY of the toolbox whose burn severity engine is
pointed at a web server on this computer (the tool reloads its engine before every run, so the copy's engine
file itself gives the addresses). Nothing reaches the Burn Severity Portal or any other computer: the suite
stops with a failure if anything tries. No bundle is requested of anyone.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" burn_severity_dialog_test.py
"""
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="burn_dialog_")
passed = failed = 0
EMAIL = "your_address@your_location.com"


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


# ---- the stand-in: the fire catalog with one fire, and the portal's bundle queue
web = StandIn()
RING = [[-111.01, 33.49], [-111.01, 33.51], [-110.99, 33.51], [-110.99, 33.49], [-111.01, 33.49]]
FIRE = {"type": "Feature", "id": "fire_polygons.1", "geometry": {"type": "Polygon", "coordinates": [RING]},
        "properties": {"id": 1, "event_id": "AZ3525811164320190721", "incid_name": "WOODBURY", "incid_type": "Wildfire",
                       "map_id": 10016001, "map_prog": "MTBS", "asmt_type": "Extended", "burnbndac": 1000.5,
                       "burnbndlat": "33.5", "burnbndlon": "-111.0", "ig_date": "2019-06-08T00:00:00Z",
                       "postfire_date": "2020-07-07", "dnbr_offst": -12, "dnbr_stddv": 9, "incgreen_t": -9999,
                       "low_t": 70, "mod_t": 520, "high_t": 280, "comment": None, "irwinid": "ABC-123",
                       "nonstandard": False}}
queued = []


def wfs(q):
    if q.one("resultType") == "hits":
        return 200, {"Content-Type": "text/xml"}, '<wfs:FeatureCollection numberMatched="1" numberReturned="0"/>'
    return {"type": "FeatureCollection", "features": [FIRE] if int(q.one("startIndex") or 0) == 0 else []}


def enqueue(q):
    queued.append(q)
    return {"success": True, "message": "Your request has been successfully submitted."}


def no_coverage(q):
    return 404, {"Content-Type": "application/xml"}, ('<ows:ExceptionReport><ows:Exception exceptionCode="NoSuchCoverage"/>'
                                                      '</ows:ExceptionReport>')


def empty_raster(q):
    """An image service's answer for a place where it has no classified cell: a raster of zeros."""
    from osgeo import gdal, osr

    x0, y0, x1, y1 = [float(v) for v in q.one("bbox").split(",")]
    w, h = [int(v) for v in q.one("size").split(",")]
    path = "/vsimem/burn_dialog_empty.tif"
    ds = gdal.GetDriverByName("GTiff").Create(path, w, h, 1, gdal.GDT_Byte)
    ds.SetGeoTransform((x0, (x1 - x0) / w, 0.0, y1, 0.0, -(y1 - y0) / h))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(3857)
    ds.SetProjection(sr.ExportToWkt())
    ds = None
    f = gdal.VSIFOpenL(path, "rb")
    gdal.VSIFSeekL(f, 0, 2)
    size = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = bytes(gdal.VSIFReadL(1, size, f))
    gdal.VSIFCloseL(f)
    gdal.Unlink(path)
    return 200, {"Content-Type": "image/tiff"}, data


web.answer("/geoserver/wfs", handler=wfs)
web.answer("/geoserver/wcs", handler=no_coverage)      # (the tool's product box is filled in by default: the services
web.answer("/images/", handler=empty_raster)           #  are asked, and have no raster for this fire)
web.answer("/queue", handler=enqueue, method="POST")

# ---- a copy of the toolbox whose engine asks the stand-in
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
engine = os.path.join(copy_dir, "burn_severity.py")
RECORD = os.path.join(work, "plans.txt")
with io.open(engine, "a", encoding="utf-8", newline="\n") as fh:
    fh.write("\n\n# (added by burn_severity_dialog_test.py to its own copy: the stand-in's addresses)\n"
             "GEOSERVER = %r\nIMAGERY = %r\nQUEUE = %r\nPAUSE = 0.0\n" % (
                 web.url + "geoserver/", web.url + "images/", web.url + "queue"))
    # (and a note of every plan the tool asks the engine to show in the map. It is in the file, and not put
    # on the module from here, because the tool reloads its engine at every run.)
    fh.write("\n_real_show_plan = show_plan\n\n\ndef show_plan(the_map=None):\n"
             "    with open(%r, 'a', encoding='utf-8') as _fh:\n"
             "        _fh.write(json.dumps(PLAN) + '\\n')\n"
             "    return _real_show_plan(the_map)\n" % RECORD)
sys.path.insert(0, copy_dir)
pyt_path = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_path)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)

# ---- 1. the parameter
for cls in (pyt.MTBSBurnSeverity, pyt.RAVGBurnSeverity, pyt.BAERBurnSeverity):
    params = cls().getParameterInfo()
    names = [p.name for p in params]
    at = names.index("bundle_email") if "bundle_email" in names else -1
    check("%s: the email address is a HIDDEN string, which ArcGIS shows as dots and writes as asterisks" % cls.__name__,
          at >= 0 and params[at].datatype == "String Hidden", at >= 0 and params[at].datatype)
    check("%s: it has the name and the place it had, so a script or a model that gives it still does" % cls.__name__,
          names[:12] == ["fire_name", "year_from", "year_to", "study_area", "extent", "fire_ids", "out_perimeters",
                         "products", "raster_workspace", "bundle_email", "bundle_images", "bundle_projection"], names)
tool = pyt.MTBSBurnSeverity()
P = tool.getParameterInfo()
by = dict((p.name, p) for p in P)
by["year_from"].value = 2019
by["out_perimeters"].value = os.path.join(work, "x.gdb", "fires")
by["bundle_email"].value = "maria at home"
tool.updateMessages(P)
said = by["bundle_email"].message or ""
check("dialog: an address that is not one is refused in words that do not repeat it, and that say the box shows dots",
      by["bundle_email"].hasError() and "maria at home" not in said and "shows the address as dots" in said, said)
by["bundle_email"].value = EMAIL
tool.updateMessages(P)
check("dialog: a good address is not repeated in the dialog's note either",
      not by["bundle_email"].hasError() and EMAIL not in (by["bundle_email"].message or ""), by["bundle_email"].message)

# ---- 1b. the minor faults of the independent review (25 December 2026)
import datetime  # noqa: E402

next_year = datetime.date.today().year + 1
tool_b = pyt.MTBSBurnSeverity()
PB = tool_b.getParameterInfo()
byb = dict((p.name, p) for p in PB)
byb["year_from"].value = next_year
byb["out_perimeters"].value = os.path.join(work, "x.gdb", "fires")
tool_b.updateMessages(PB)
check("dialog: a first year of next year is let through, with a warning that it can bring no fire",
      byb["year_from"].hasWarning() and not byb["year_from"].hasError()
      and "later than this year" in (byb["year_from"].message or ""), byb["year_from"].message)
fds_gdb = arcpy.management.CreateFileGDB(work, "fds.gdb")[0]
arcpy.management.CreateFeatureDataset(fds_gdb, "utm12", arcpy.SpatialReference(26912))
for place, refused in ((os.path.join(fds_gdb, "utm12", "perims"), True), (os.path.join(fds_gdb, "perims"), False)):
    loader_tool = pyt.LoadBurnSeverityBundle()
    LP = loader_tool.getParameterInfo()
    lby = dict((p.name, p) for p in LP)
    lby["out_perimeters"].value = place
    loader_tool.updateMessages(LP)
    said_l = lby["out_perimeters"].message or ""
    check("bundle dialog: perimeters %s" % ("inside a feature dataset are refused, in words that say why" if refused
                                            else "directly in the geodatabase are accepted"),
          (lby["out_perimeters"].hasError() and "not inside a feature dataset" in said_l) if refused
          else not lby["out_perimeters"].hasError(), said_l)

# ---- 2. the tool itself, run by ArcGIS, with an address
gdb = arcpy.management.CreateFileGDB(work, "out.gdb")[0]
out = os.path.join(gdb, "MTBS_fires")
arcpy.ImportToolbox(pyt_path)
try:
    result = arcpy.MTBSBurnSeverity_jenness(year_from=2019, out_perimeters=out, bundle_email=EMAIL)
    messages = result.getMessages()
except Exception as e:                                                # noqa: BLE001
    result, messages = None, "FAILED: %r\n%s" % (e, arcpy.GetMessages())
check("run: the tool ran and wrote the fire", result is not None and arcpy.Exists(out)
      and int(arcpy.management.GetCount(out)[0]) == 1, messages[:1500])
check("run: the engine was the copy's, pointed at the stand-in, and the catalog and the queue were asked there",
      len(web.asked("/geoserver/wfs")) >= 1 and len(queued) == 1, (len(web.asked("/geoserver/wfs")), len(queued)))
check("run: the portal's queue was given the address (the tool still gets the real value of a hidden parameter)",
      bool(queued) and queued[0].form().get("email") == [EMAIL], queued and queued[0].form().get("email"))
check("run: the address is in NO message of the run; the messages say 'the address you gave'",
      EMAIL not in messages and "the address you gave" in messages, messages[:2500])
xml = arcpy.metadata.Metadata(out).xml or "" if arcpy.Exists(out) else ""
check("run: the address is NOT in the output's metadata, where ArcGIS writes the run's parameters: it stands there as "
      "asterisks", bool(xml) and EMAIL not in xml and "your_location" not in xml, xml[:600])
check("run: the metadata does hold the run's other parameters (so the check above looked in the right place)",
      "MTBSBurnSeverity" in xml and "2019" in xml and "*****" in xml,
      [ln for ln in xml.replace(">", ">\n").splitlines() if "MTBSBurnSeverity" in ln][:2])
try:
    shown = [str(result.getInput(i)) for i in range(result.inputCount)] if result is not None else []
except Exception as e:                                                # noqa: BLE001
    shown = ["(could not be read: %r)" % e]
check("run: the result's own record of its inputs does not hold the address", EMAIL not in " ".join(shown), shown)

# ---- 3. Load Burn Severity Bundle: "Add all rasters to the map", and the group layer (Jeff, 27 December 2026)
import datetime  # noqa: E402

import numpy as np  # noqa: E402
from osgeo import gdal, osr  # noqa: E402

gdal.UseExceptions()
LP = pyt.LoadBurnSeverityBundle().getParameterInfo()
check("bundle dialog: the parameters and the outputs that a script or a model already uses keep their names and "
      "their places, and the new box is the LAST of all",
      [p.name for p in LP] == ["in_bundle", "out_workspace", "out_perimeters", "out_summary", "fires_loaded",
                               "out_rasters", "add_to_map"], [p.name for p in LP])
check("bundle dialog: 'Add all rasters to the map' is a check box, optional, and checked",
      LP[-1].displayName == "Add all rasters to the map" and LP[-1].datatype == "Boolean"
      and LP[-1].parameterType == "Optional" and LP[-1].direction == "Input" and LP[-1].value is True,
      (LP[-1].displayName, LP[-1].datatype, LP[-1].parameterType, LP[-1].direction, LP[-1].value))

# postExecute, which ArcGIS calls when the outputs are in the map. Outside ArcGIS Pro there is no map. The
# copy of the engine notes every plan it is asked to show (see the lines added to it above).
import json  # noqa: E402


def plans():
    if not os.path.exists(RECORD):
        return []
    with io.open(RECORD, encoding="utf-8") as fh:
        return [json.loads(ln) for ln in fh if ln.strip()]


check("the download run above: ArcGIS called postExecute when the run was complete, and the run had kept no plan "
      "(it fetched no raster)", plans() == [None], plans())
two_ = [os.path.join(work, "my rasters", "RAVG_ALPHA_2020_%s.tif" % p) for p in ("dnbr", "dnbr_ba7")]
for cls in (pyt.RAVGBurnSeverity, pyt.MTBSBurnSeverity, pyt.BAERBurnSeverity, pyt.LoadBurnSeverityBundle):
    t_ = cls()
    ps_ = t_.getParameterInfo()
    pyt.burn_severity.keep_plan([("ALPHA 2020", two_)], "x")
    try:
        back = t_.postExecute(ps_)
    except Exception as e:                                            # noqa: BLE001
        back = e
    check("%s after a run, outside ArcGIS Pro where there is no map: the tool asks the engine to show the plan that "
          "was kept, the plan is used up, and the error there does not fail the run" % cls.__name__,
          back is None and plans()[-1] == {"outer": None, "items": [["group", "ALPHA 2020", two_[::-1]]]}
          and pyt.burn_severity.PLAN is None, (back, plans()[-1:], pyt.burn_severity.PLAN))
t_ = pyt.RAVGBurnSeverity()
try:
    back = t_.postExecute(t_.getParameterInfo())
except Exception as e:                                                # noqa: BLE001
    back = e
check("a run that kept no plan: nothing happens", back is None and plans()[-1] is None, (back, plans()[-1:]))

# a bundle of one fire, made up here, and the tool run by ArcGIS with the box checked and unchecked
EVENT, MAPID = "AZ3525811164320190721", 10016328
b_dir = os.path.join(work, "bundle", "mtbs", EVENT.lower())
os.makedirs(b_dir)
stem = os.path.join(b_dir, "mtbs_%s_%d_20190705_20200707_" % (EVENT.lower(), MAPID))
cells = np.zeros((16, 20), np.uint8)
cells[3:13, 4:16] = np.repeat(np.arange(1, 6, dtype=np.uint8), 24).reshape(10, 12)
ds = gdal.GetDriverByName("GTiff").Create(stem + "dnbr6.tif", 20, 16, 1, gdal.GDT_Byte)
ds.SetGeoTransform((400000.0, 30.0, 0.0, 3900480.0, 0.0, -30.0))
sr = osr.SpatialReference()
sr.ImportFromEPSG(26912)
ds.SetProjection(sr.ExportToWkt())
ds.GetRasterBand(1).WriteArray(cells)
ds = None
ds = gdal.GetDriverByName("GTiff").Create(stem + "dnbr.tif", 20, 16, 1, gdal.GDT_Int16)     # a second raster,
ds.SetGeoTransform((400000.0, 30.0, 0.0, 3900480.0, 0.0, -30.0))                              # so the fire has
ds.SetProjection(sr.ExportToWkt())                                                           # a group of its own
ds.GetRasterBand(1).SetNoDataValue(-32768)
ds.GetRasterBand(1).WriteArray((np.arange(320).reshape(16, 20) + 100).astype(np.int16))
ds = None
fc = arcpy.management.CreateFeatureclass(b_dir, os.path.basename(stem) + "burn_bndy.shp", "POLYGON",
                                         spatial_reference=arcpy.SpatialReference(26912))[0]
spec = [("Event_ID", "TEXT", EVENT), ("Incid_Name", "TEXT", "WOODBURY"), ("Incid_Type", "TEXT", "Wildfire"),
        ("Map_ID", "LONG", MAPID), ("Map_Prog", "TEXT", "MTBS"), ("Asmnt_Type", "TEXT", "Extended"),
        ("BurnBndAc", "DOUBLE", 26.7), ("Ig_Date", "DATE", datetime.datetime(2019, 6, 8))]
for nm, kind, _v in spec:
    arcpy.management.AddField(fc, nm, kind, field_length=60 if kind == "TEXT" else None)
ring = [(400120.0, 3900090.0), (400120.0, 3900390.0), (400480.0, 3900390.0), (400480.0, 3900090.0)]
with arcpy.da.InsertCursor(fc, ["SHAPE@"] + [x[0] for x in spec]) as cur:
    cur.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in ring + ring[:1]]),
                                 arcpy.SpatialReference(26912))] + [x[2] for x in spec])
bundle_dir = os.path.join(work, "bundle")
for label, extra, added in (("checked (the box is not given, as in a script written before it was there)", [], True),
                            ("unchecked", [False], False)):
    ws_ = arcpy.management.CreateFileGDB(work, "loaded_%s.gdb" % ("yes" if added else "no"))[0]
    perims_, table_ = os.path.join(ws_, "perims"), os.path.join(ws_, "summary")
    try:
        res = arcpy.LoadBurnSeverityBundle_jenness(bundle_dir, ws_, perims_, table_, *extra)
        said = res.getMessages()
        outs = [res.getOutput(i) for i in range(res.outputCount)]
    except Exception as e:                                            # noqa: BLE001
        res, said, outs = None, "FAILED: %r\n%s" % (e, arcpy.GetMessages()), []
    rasters_ = [os.path.join(ws_, "MTBS_WOODBURY_2019_" + p) for p in ("dnbr", "dnbr6")]
    made = all(arcpy.Exists(p) for p in rasters_) and arcpy.Exists(perims_) and arcpy.Exists(table_)
    handed = str(outs[3]) if len(outs) > 3 else None
    check("bundle run, the box %s: the rasters are extracted and the perimeters and the summary table are made"
          % label, res is not None and made and len(outs) == 4 and str(outs[2]) == "1", (outs, said[-1200:]))
    if added:
        check("bundle run, the box checked: the tool hands the rasters back, so ArcGIS adds them to the map, and says "
              "nothing of rasters not added",
              handed is not None and sorted(os.path.normcase(p.strip("'")) for p in handed.split(";"))
              == sorted(os.path.normcase(p) for p in rasters_) and "were not added to the map" not in said,
              (handed, said[-600:]))
        last_ = plans()[-1] if plans() else "(no plan was noted)"
        check("bundle run, the box checked: the plan the tool keeps for the map is the fire's own group, named for the "
              "fire and its year, with its two rasters (the last on top), and no group for the run (one fire)",
              isinstance(last_, dict) and last_.get("outer") is None and len(last_["items"]) == 1
              and last_["items"][0][:2] == ["group", "WOODBURY 2019"]
              and [os.path.normcase(p) for p in last_["items"][0][2]] == [os.path.normcase(p) for p in rasters_[::-1]],
              last_)
    else:
        check("bundle run, the box unchecked: the tool hands NO raster back, so ArcGIS adds none to the map, and says "
              "so and where the rasters are", handed in ("", None, "None")
              and "The rasters were not added to the map, because Add all rasters to the map is unchecked. They "
                  "are in " + ws_ + "." in said, (handed, said[-600:]))
        check("bundle run, the box unchecked: no plan is kept for the map", bool(plans()) and plans()[-1] is None,
              plans()[-1:])

check("at the end: every request found an answer prepared", web.unanswered == [], web.unanswered)
check("at the end: nothing tried to reach another computer", guard.attempts == [], guard.attempts)
web.close()
guard.stop()
print("\n%d passed, %d failed" % (passed, failed))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
