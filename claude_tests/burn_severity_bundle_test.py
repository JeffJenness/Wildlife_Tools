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

"""Load Burn Severity Bundle (burn_severity_bundle.py). Nothing here touches
the Burn Severity Portal: the bundles are made up, with rasters of 20 by 16
cells whose values are set by this file, so every count, area and mean
below is worked out here and not taken from the tool. The one place where
the engine asks the portal's fire catalog (a fire in the portal's older
form) is answered by a stand-in.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" burn_severity_bundle_test.py
"""
import datetime
import os
import shutil
import sys
import tarfile
import tempfile
import zipfile

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
import arcpy  # noqa: E402
import burn_severity as B  # noqa: E402
import burn_severity_bundle as BB  # noqa: E402

gdal.UseExceptions()
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


known = 0


def known_fault(name, ok, detail=""):
    """A fault that has been found and reported and is not yet fixed: shown on every run, and not counted as a
    failure. When the engine is corrected this says so, and the line is to become an ordinary check()."""
    global known, passed
    if ok:
        passed += 1
        print("NOW PASSES (make it an ordinary check)  %s" % name)
    else:
        known += 1
        print("KNOWN FAULT, not yet fixed  %s  %s" % (name, detail))


def raises(name, fn, has):
    try:
        fn()
        check(name, False, "no error was raised")
    except BB.BundleError as e:
        check(name, has in str(e), str(e))
    except Exception as e:                                            # noqa: BLE001
        check(name, False, "wrong kind of error: %r" % e)


class Msgs:
    def __init__(self):
        self.lines, self.warnings = [], []

    def addMessage(self, s):
        self.lines.append(s)

    def addWarningMessage(self, s):
        self.warnings.append(s)

    def has(self, text):
        return any(text in s for s in self.lines)

    def warned(self, text):
        return any(text in s for s in self.warnings)


def no_catalog(*_a, **_k):
    raise AssertionError("the test asked the fire catalog when it should not have")


REAL_SEARCH = B.search
B.search = no_catalog                    # nothing below may reach the portal

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="bundle_test_")
ROWS, COLS, CELL = 16, 20, 30.0
X0, YTOP = 400000.0, 3900000.0 + ROWS * CELL
INSIDE = np.zeros((ROWS, COLS), bool)
INSIDE[3:13, 4:16] = True                # the burned area: 10 rows by 12 columns = 120 cells
PERIM = [(X0 + 4 * CELL, YTOP - 13 * CELL), (X0 + 4 * CELL, YTOP - 3 * CELL), (X0 + 16 * CELL, YTOP - 3 * CELL),
         (X0 + 16 * CELL, YTOP - 13 * CELL)]                                    # its outline, on cell edges
HA, ACRE = CELL * CELL / 10000.0, CELL * CELL / (43560.0 * 0.3048 ** 2)        # one cell: 0.09 ha, 0.2224 acres
RAMP = (np.arange(ROWS)[:, None] * 100 + np.arange(COLS)[None, :])             # every cell its own value


def classes_inside(counts, outside):
    """A class raster: ``outside`` everywhere but the burned area, which is filled in reading order with
    ``counts`` = [(value, how many cells), ...] adding up to 120."""
    a = np.full((ROWS, COLS), outside, np.uint8)
    a[INSIDE] = np.concatenate([np.full(n, v, np.uint8) for v, n in counts])
    return a


def write_raster(path, a, epsg, nodata=None, colors=False, driver="GTiff"):
    kind = {"uint8": gdal.GDT_Byte, "int16": gdal.GDT_Int16, "float32": gdal.GDT_Float32}[a.dtype.name]
    bands = 1 if a.ndim == 2 else a.shape[0]
    ds = gdal.GetDriverByName(driver).Create(path, COLS, ROWS, bands, kind)
    ds.SetGeoTransform((X0, CELL, 0.0, YTOP, 0.0, -CELL))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(epsg)
    ds.SetProjection(sr.ExportToWkt())
    for b in range(bands):
        band = ds.GetRasterBand(b + 1)
        if colors:                               # a GeoTIFF takes its color table only before its cells
            ct = gdal.ColorTable()
            for v in range(256):
                ct.SetColorEntry(v, (v, 255 - v, 0, 255))
            band.SetColorTable(ct)
        if nodata is not None:
            band.SetNoDataValue(nodata)
        band.WriteArray(a if a.ndim == 2 else a[b])
    ds = None


def write_perimeter(path, epsg, attrs):
    folder, name = os.path.split(path)
    fc = arcpy.management.CreateFeatureclass(folder, name, "POLYGON", spatial_reference=arcpy.SpatialReference(epsg))[0]
    spec = [("Event_ID", "TEXT"), ("Incid_Name", "TEXT"), ("Incid_Type", "TEXT"), ("Map_ID", "LONG"),
            ("Map_Prog", "TEXT"), ("Asmnt_Type", "TEXT"), ("BurnBndAc", "DOUBLE"), ("Ig_Date", "DATE"),
            ("Pre_ID", "TEXT"), ("Post_ID", "TEXT"), ("dNBR_offst", "LONG"), ("dNBR_stdDv", "LONG"),
            ("IncGreen_T", "LONG"), ("Low_T", "LONG"), ("Mod_T", "LONG"), ("High_T", "LONG"), ("Comment", "TEXT")]
    for nm, kind in spec:
        arcpy.management.AddField(fc, nm, kind, field_length=60 if kind == "TEXT" else None)
    shape = arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in PERIM + PERIM[:1]]), arcpy.SpatialReference(epsg))
    with arcpy.da.InsertCursor(fc, ["SHAPE@"] + [s[0] for s in spec]) as c:
        # a shapefile has no empty values: text is "" and a number 0 where the bundle says nothing
        c.insertRow([shape] + [attrs.get(nm, "" if kind == "TEXT" else None if kind == "DATE" else 0)
                               for nm, kind in spec])


# ---------------------------------------------------------------------------------------------------------
#  the made-up bundle: one fire of each program
# ---------------------------------------------------------------------------------------------------------
bundle = os.path.join(work, "bundle_src")
MT, RV, BA = "AZ3525811164320190721", "CA3712011932120200904", "NM3364610811320210605"
mt_dir = os.path.join(bundle, "mtbs", MT.lower())
rv_dir = os.path.join(bundle, "ravg", RV.lower())
ba_dir = os.path.join(bundle, "baer", BA.lower())
for d in (mt_dir, rv_dir, ba_dir):
    os.makedirs(d)
mt = os.path.join(mt_dir, "mtbs_%s_10016328_20190705_20200707_" % MT.lower())
rv = os.path.join(rv_dir, "ravg_%s_2001_20200820_20200925_" % RV.lower())
ba = os.path.join(ba_dir, "baer_%s_3001_20210601_20210612_" % BA.lower())

# MTBS: dNBR with three cells of the burned area missing; RdNBR that declares -9999 and is filled with
# -32768 outside the fire; six classes with no "no data" value declared and 0 outside the fire; two images.
DNBR = RAMP.astype(np.int16).copy()
for rc in ((3, 4), (5, 9), (12, 15)):
    DNBR[rc] = -32768
RDNBR = (2000 - RAMP).astype(np.int16)
RDNBR[~INSIDE] = -32768
RDNBR[4, 5] = RDNBR[6, 6] = -32768
DNBR6_COUNTS = [(1, 40), (2, 30), (3, 20), (4, 15), (5, 5), (6, 10)]            # 6 is the mask class
DNBR6 = classes_inside(DNBR6_COUNTS, 0)
IMAGE = np.stack([RAMP.astype(np.int16) + k for k in (1, 2, 3)])
write_raster(mt + "dnbr.tif", DNBR, 26912, nodata=-32768)
write_raster(mt + "rdnbr.tif", RDNBR, 26912, nodata=-9999)
write_raster(mt + "dnbr6.tif", DNBR6, 26912, colors=True)
write_raster(os.path.join(mt_dir, "mtbs_%s_10016328_20190705_l8_refl.tif" % MT.lower()), IMAGE, 26912)
write_raster(os.path.join(mt_dir, "mtbs_%s_10016328_20200707_l8_refl.tif" % MT.lower()), IMAGE, 26912)
write_perimeter(mt + "burn_bndy.shp", 26912, {
    "Event_ID": MT, "Incid_Name": "WOODBURY", "Incid_Type": "Wildfire", "Map_ID": 10016328, "Map_Prog": "MTBS",
    "Asmnt_Type": "Extended", "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2019, 6, 8),
    "Pre_ID": "804003620190705", "Post_ID": "804003620200707", "dNBR_offst": -12, "dNBR_stdDv": 9,
    "IncGreen_T": -9999, "Low_T": 70, "Mod_T": 280, "High_T": 520, "Comment": ""})

# RAVG, in another UTM zone: basal area loss as decimals with four cells missing; seven classes with 0 declared
# as "no data"; four classes whose file name has two words for the product, with 255 declared.
BASAL = (RAMP / 16.0).astype(np.float32)
for rc in ((3, 5), (7, 7), (9, 14), (12, 4)):
    BASAL[rc] = -9999.0
BA7_COUNTS = [(1, 20), (2, 10), (3, 10), (4, 20), (5, 20), (6, 10), (7, 20), (9, 10)]      # 9 is the mask class
CBI4_COUNTS = [(1, 60), (2, 30), (3, 20), (4, 10)]
write_raster(rv + "ba.tif", BASAL, 26911, nodata=-9999.0)
write_raster(rv + "ba7.tif", classes_inside(BA7_COUNTS, 0), 26911, nodata=0, colors=True)
write_raster(rv + "rdnbr_cbi4.tif", classes_inside(CBI4_COUNTS, 255), 26911, nodata=255, colors=True)
write_perimeter(rv + "burn_bndy.shp", 26911, {
    "Event_ID": RV, "Incid_Name": "CREEK", "Incid_Type": "Wildfire", "Map_ID": 2001, "Map_Prog": "RAVG",
    "Asmnt_Type": "Initial", "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2020, 9, 4)})

# BAER: soil burn severity that declares 0 as "no data", holds none, and is filled with 255 outside the fire;
# and the 256-value BARC, which is not a class raster.
SBS_COUNTS = [(1, 50), (2, 40), (3, 20), (4, 5), (5, 5)]                         # 5 is the mask class
BARC256 = (RAMP % 200).astype(np.uint8)
write_raster(ba + "sbs.tif", classes_inside(SBS_COUNTS, 255), 32613, nodata=0, colors=True)
write_raster(ba + "barc256.tif", BARC256, 32613)
write_perimeter(ba + "burn_bndy.shp", 32613, {
    "Event_ID": BA, "Incid_Name": "JOHNSON 2", "Incid_Type": "Wildfire", "Map_ID": 3001, "Map_Prog": "BAER",
    "Asmnt_Type": "Emergency", "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2021, 6, 5)})

# ---- 1. reading the names of a bundle's files
fires = BB.find_fires(bundle)
check("names: three fires, each known by its program, its ID and its map number",
      sorted(fires) == [("BAER", BA, "3001"), ("MTBS", MT, "10016328"), ("RAVG", RV, "2001")], sorted(fires))
f = fires.get(("MTBS", MT, "10016328"), {"rasters": {}})
check("names: the MTBS fire's rasters, with the two images told apart by their dates",
      sorted(f["rasters"]) == ["dnbr", "dnbr6", "post_20200707_l8_refl", "pre_20190705_l8_refl", "rdnbr"],
      sorted(f["rasters"]))
check("names: its perimeter is the shapefile", str(f.get("perimeter", "")).endswith("burn_bndy.shp"), f.get("perimeter"))
check("names: a product named with two words keeps both",
      sorted(fires.get(("RAVG", RV, "2001"), {"rasters": {}})["rasters"]) == ["ba", "ba7", "rdnbr_cbi4"],
      fires.get(("RAVG", RV, "2001")))
loose = os.path.join(work, "loose")
os.makedirs(loose)
for nm in ("mtbs_az3525811164320190721_10016328_20190705_20200707_dnbr.tif",
           "MTBS_AZ3525811164320190721_10016328_20190705_20200707_DNBR6.TIF",
           "mtbs_az3525811164320190721_10016328_20190705_20200707_rep_pts.shp",
           "mtbs_az3525811164320190721_10016328_20190705_20200707_burn_bndy.shp",
           "mtbs_az3525811164320190721_10016328_20190705_20200707_metadata.xml",
           "readme.txt", "dnbr.tif", "mtbs_notanevent_1_dnbr.tif",
           "mtbs_az3525811164320190721_10016329_20190705_20200707_dnbr.tif"):
    open(os.path.join(loose, nm), "w").close()
lf = BB.find_fires(loose)
k1, k2 = ("MTBS", MT, "10016328"), ("MTBS", MT, "10016329")
check("names: capital letters in a file name make no difference; a second map of the same fire is a second entry",
      sorted(lf) == [k1, k2] and sorted(lf[k1]["rasters"]) == ["dnbr", "dnbr6"] and sorted(lf[k2]["rasters"]) == ["dnbr"],
      dict((k, sorted(v["rasters"])) for k, v in lf.items()))
check("names: of two shapefiles, the perimeter is the one named for the burn boundary",
      os.path.basename(lf[k1]["perimeter"]).endswith("burn_bndy.shp"), lf[k1]["perimeter"])
check("names: the dates before and after the fire are read from the name",
      (lf[k1]["pre"], lf[k1]["post"]) == ("20190705", "20200707"), (lf[k1]["pre"], lf[k1]["post"]))

# ---- 2. what kind of raster a product is
u8 = np.array([[1, 2], [3, 0]], np.uint8)
check("kinds: the known products",
      [BB.classify_product(p, u8, None, True, np)[0] for p in ("dnbr", "rdnbr", "dnbr6", "ba", "cc", "cbi", "ba7",
                                                                "cc5", "cbi4", "sbs", "barc4", "barc256")]
      == ["continuous", "continuous", "classified", "continuous", "continuous", "continuous", "classified",
          "classified", "classified", "classified", "classified", "continuous"])
check("kinds: each class raster gets its own program's classes",
      BB.classify_product("dnbr6", u8, None, True, np)[1] is B.MTBS_CLASSES
      and BB.classify_product("ba7", u8, None, True, np)[1] is B.BA7_CLASSES
      and BB.classify_product("cc5", u8, None, True, np)[1] is B.CC5_CLASSES
      and BB.classify_product("rdnbr_cbi4", u8, None, True, np)[1] is B.CBI4_CLASSES
      and BB.classify_product("sbs", u8, None, True, np)[1] is B.SBS_CLASSES)
check("kinds: an unknown product of a few whole values is taken as classes without names",
      BB.classify_product("mystery", u8, None, True, np)[:2] == ("classified", None))
check("kinds: an unknown product of many values, or of decimals, is taken as continuous",
      BB.classify_product("mystery", np.arange(100, dtype=np.uint8), None, True, np)[0] == "continuous"
      and BB.classify_product("mystery", u8.astype(np.float32), None, False, np)[0] == "continuous")
check("classes: the mask class of each program is the one left out of the percentages",
      [[c["value"] for c in cl if c["mask"]] for cl in (B.MTBS_CLASSES, B.BA7_CLASSES, B.CC5_CLASSES, B.CBI4_CLASSES,
                                                        B.SBS_CLASSES)] == [[6], [9], [9], [9], [5]])

# ---- 3. unpacking
zip_path = os.path.join(work, "Jenness_bundle_2026.zip")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for base, _d, files in os.walk(bundle):
        for fn in files:
            full = os.path.join(base, fn)
            z.write(full, os.path.relpath(full, bundle))
home = os.path.join(work, "home")
os.makedirs(home)
folder, unpacked = BB.unpack(zip_path, home)
check("unpack: a zip goes into a folder of its own name under Burn_Severity_Bundles",
      unpacked is True and folder == os.path.join(home, "Burn_Severity_Bundles", "Jenness_bundle_2026")
      and os.path.isfile(os.path.join(folder, "mtbs", MT.lower(), os.path.basename(mt + "dnbr.tif"))), folder)
check("unpack: every file of the zip is there, whole",
      sorted(os.path.relpath(os.path.join(b, fn), folder) for b, _d, fs in os.walk(folder) for fn in fs)
      == sorted(os.path.relpath(os.path.join(b, fn), bundle) for b, _d, fs in os.walk(bundle) for fn in fs)
      and open(os.path.join(folder, "mtbs", MT.lower(), os.path.basename(mt + "dnbr.tif")), "rb").read()
      == open(mt + "dnbr.tif", "rb").read())
stamp = os.path.getmtime(os.path.join(folder, "mtbs", MT.lower(), os.path.basename(mt + "dnbr.tif")))
BB.unpack(zip_path, home)
check("unpack: a second time, files already there are not written again",
      os.path.getmtime(os.path.join(folder, "mtbs", MT.lower(), os.path.basename(mt + "dnbr.tif"))) == stamp)
check("unpack: a folder is used where it is", BB.unpack(bundle, home) == (bundle, False))
check("unpack: quotation marks around a pasted path are ignored", BB.unpack('"%s"' % bundle, home) == (bundle, False))
raises("unpack: a path that is not there", lambda: BB.unpack(os.path.join(work, "nothing.zip"), home),
       "There is no file or folder at")
not_zip = os.path.join(work, "not_a_zip.zip")
open(not_zip, "w").write("this is text")
raises("unpack: a file that is not a zip", lambda: BB.unpack(not_zip, home), "is not a zip file")
evil = os.path.join(work, "evil.zip")
with zipfile.ZipFile(evil, "w") as z:
    z.writestr("ok.txt", "fine")
    z.writestr("../../escaped_by_the_bundle_test.txt", "should never be written")
raises("unpack: a zip with an entry that points outside its own folder is refused", lambda: BB.unpack(evil, home),
       "holds an entry outside its own folder")
check("unpack: and nothing was written outside",
      not os.path.exists(os.path.join(home, "escaped_by_the_bundle_test.txt"))
      and not os.path.exists(os.path.join(work, "escaped_by_the_bundle_test.txt"))
      and not os.path.exists(os.path.join(home, "Burn_Severity_Bundles", "escaped_by_the_bundle_test.txt")))

# ---- 4. a whole run, from the zip, into a geodatabase
gdb = arcpy.management.CreateFileGDB(home, "fires.gdb")[0]
perims, summary = os.path.join(gdb, "bundle_perimeters"), os.path.join(gdb, "bundle_summary")
m = Msgs()
r = BB.run(zip_path, gdb, out_perimeters=perims, out_summary=summary, messages=m)
check("run: three fires, ten rasters, the perimeters and the summary",
      r["fires"] == 3 and len(r["rasters"]) == 10 and r["perimeters"] == perims and r["summary"] == summary,
      (r["fires"], len(r["rasters"]), r["perimeters"], r["summary"]))
check("run: the rasters by fire, for the group layers of the map: each fire once, named for the fire and its year, "
      "in the order of the names, and every raster of the run with one of them",
      [g[0] for g in r["groups"]] == ["CREEK 2020", "JOHNSON 2 2021", "WOODBURY 2019"]
      and sorted(p for _g, ps in r["groups"] for p in ps) == sorted(r["rasters"])
      and [len(ps) for _g, ps in r["groups"]] == [len([p for p in r["rasters"] if os.path.basename(p).startswith(h)])
                                                   for h in ("RAVG_", "BAER_", "MTBS_")],
      r["groups"])
check("run: it says where the zip was unpacked and what it holds",
      m.has("Unpacked the zip file into " + folder) and m.has("The bundle holds 3 fires."), m.lines[:2])
check("run: each fire is listed with its rasters",
      m.has("MTBS WOODBURY 2019 (%s): dnbr, dnbr6, post_20200707_l8_refl, pre_20190705_l8_refl, rdnbr." % MT)
      and m.has("RAVG CREEK 2020 (%s): ba, ba7, rdnbr_cbi4." % RV)
      and m.has("BAER JOHNSON 2 2021 (%s): barc256, sbs." % BA), m.lines[2:6])
check("run: nothing warned about", m.warnings == [], m.warnings)
names = sorted(os.path.basename(p) for p in r["rasters"])
check("run: the rasters are named for the program, the fire, the year and the product",
      names == sorted(["MTBS_WOODBURY_2019_dnbr", "MTBS_WOODBURY_2019_dnbr6", "MTBS_WOODBURY_2019_rdnbr",
                       "MTBS_WOODBURY_2019_pre_20190705_l8_refl", "MTBS_WOODBURY_2019_post_20200707_l8_refl",
                       "RAVG_CREEK_2020_ba", "RAVG_CREEK_2020_ba7", "RAVG_CREEK_2020_rdnbr_cbi4",
                       "BAER_JOHNSON_2_2021_barc256", "BAER_JOHNSON_2_2021_sbs"]), names)


def out(name):
    return os.path.join(gdb, name)


def cells_of(name):
    return arcpy.RasterToNumPyArray(out(name))


def table_of(name):
    return dict((int(r[0]), r[1:]) for r in arcpy.da.SearchCursor(
        out(name), ["Value", "Count", "Class_Name", "Hectares", "Acres", "Percent"]))


def summary_rows(product, fire_name):
    flds = [f[0] for f in BB.SUMMARY_FIELDS]
    return [dict(zip(flds, row)) for row in arcpy.da.SearchCursor(summary, flds)
            if row[flds.index("product")] == product and row[flds.index("fire_name")] == fire_name]


def close(a, b, rel=1e-9):
    return a is not None and b is not None and abs(a - b) <= rel * max(1.0, abs(b))


# the rasters themselves: same cells, same place, same projection
d = arcpy.Describe(out("MTBS_WOODBURY_2019_dnbr"))
check("rasters: copied with their own cells (30 m), extent and projection",
      (d.width, d.height, d.meanCellWidth, d.meanCellHeight) == (COLS, ROWS, CELL, CELL)
      and close(d.extent.XMin, X0) and close(d.extent.YMax, YTOP) and d.spatialReference.factoryCode == 26912,
      (d.width, d.height, d.meanCellWidth, d.extent.XMin, d.extent.YMax, d.spatialReference.factoryCode))
check("rasters: each fire keeps its own projection",
      arcpy.Describe(out("RAVG_CREEK_2020_ba")).spatialReference.factoryCode == 26911
      and arcpy.Describe(out("BAER_JOHNSON_2_2021_sbs")).spatialReference.factoryCode == 32613)
check("rasters: the values are the bundle's values", np.array_equal(cells_of("MTBS_WOODBURY_2019_dnbr"), DNBR)
      and np.array_equal(cells_of("MTBS_WOODBURY_2019_dnbr6"), DNBR6)
      and np.array_equal(cells_of("BAER_JOHNSON_2_2021_barc256"), BARC256)
      and np.allclose(cells_of("RAVG_CREEK_2020_ba"), BASAL))
check("rasters: an image of several bands is copied with all its bands",
      arcpy.Describe(out("MTBS_WOODBURY_2019_pre_20190705_l8_refl")).bandCount == 3
      and np.array_equal(cells_of("MTBS_WOODBURY_2019_pre_20190705_l8_refl"), IMAGE))


def empty_cells(name):
    """Which cells ArcGIS takes as 'no data' (a geodatabase raster keeps them as a mask, not as a value)."""
    return (arcpy.RasterToNumPyArray(out(name), nodata_to_value=77)
            != arcpy.RasterToNumPyArray(out(name), nodata_to_value=78))


check("rasters: the cells without data are the ones the bundle's cells really mark, whatever the file declared",
      np.array_equal(empty_cells("MTBS_WOODBURY_2019_dnbr"), DNBR == -32768)
      and np.array_equal(empty_cells("MTBS_WOODBURY_2019_rdnbr"), RDNBR == -32768)       # the file said -9999
      and np.array_equal(empty_cells("MTBS_WOODBURY_2019_dnbr6"), ~INSIDE)               # the file said nothing: 0
      and np.array_equal(empty_cells("BAER_JOHNSON_2_2021_sbs"), ~INSIDE)                # the file said 0: 255
      and np.array_equal(empty_cells("RAVG_CREEK_2020_ba7"), ~INSIDE)
      and np.array_equal(empty_cells("RAVG_CREEK_2020_rdnbr_cbi4"), ~INSIDE)
      and np.array_equal(empty_cells("RAVG_CREEK_2020_ba"), BASAL == -9999.0)
      and not empty_cells("BAER_JOHNSON_2_2021_barc256").any(),
      [int(empty_cells(n).sum()) for n in ("MTBS_WOODBURY_2019_dnbr", "MTBS_WOODBURY_2019_rdnbr",
                                           "MTBS_WOODBURY_2019_dnbr6", "BAER_JOHNSON_2_2021_sbs",
                                           "RAVG_CREEK_2020_ba7", "RAVG_CREEK_2020_rdnbr_cbi4")])
ras = arcpy.Raster(out("MTBS_WOODBURY_2019_dnbr"))
good = DNBR[DNBR != -32768].astype(float)
# (ArcGIS gives the standard deviation of a sample, n - 1; either form is taken here)
check("rasters: statistics come with the raster, and are those of its real values",
      ras.minimum == good.min() and ras.maximum == good.max() and close(ras.mean, good.mean(), 1e-6)
      and (close(ras.standardDeviation, good.std(ddof=1), 1e-6) or close(ras.standardDeviation, good.std(), 1e-6)),
      (ras.minimum, ras.maximum, ras.mean, ras.standardDeviation))
ras = arcpy.Raster(out("MTBS_WOODBURY_2019_rdnbr"))
good = RDNBR[RDNBR != -32768].astype(float)
check("rasters: the statistics leave out the fill value that the file did not declare",
      ras.minimum == good.min() and ras.maximum == good.max() and close(ras.mean, good.mean(), 1e-6),
      (ras.minimum, ras.maximum, ras.mean, good.min(), good.max(), good.mean()))
md = arcpy.metadata.Metadata(out("MTBS_WOODBURY_2019_dnbr6"))
check("rasters: each says in its metadata what it is and where it came from",
      (md.summary or "").startswith("MTBS thematic burn severity, 6 classes of the WOODBURY fire of 2019 (fire ID %s), "
                                    "loaded on %s" % (MT, datetime.date.today().strftime("%Y-%m-%d")))
      and "attribute table names each class" in (md.description or ""), md.summary)

# the class tables
t = table_of("MTBS_WOODBURY_2019_dnbr6")
want = dict((c["value"], c["name"]) for c in B.MTBS_CLASSES)
check("class table: a row for each class in the raster, with the program's name for it, and none for 0",
      sorted(t) == [1, 2, 3, 4, 5, 6] and all(t[v][1] == want[v] for v in t), dict((v, t[v][1]) for v in t))
check("class table: the count, hectares and acres of each class (a cell is 0.09 ha)",
      all(t[v][0] == n and close(t[v][2], n * HA) and close(t[v][3], n * ACRE) for v, n in DNBR6_COUNTS),
      dict((v, t[v][:1] + t[v][2:4]) for v in t))
check("class table: the percentages are of the 110 cells assessed, and the mask class has none",
      all(close(t[v][4], 100.0 * n / 110.0) for v, n in DNBR6_COUNTS if v != 6) and t[6][4] is None,
      dict((v, t[v][4]) for v in t))
check("class table: the percentages add up to 100", close(sum(t[v][4] for v in t if t[v][4] is not None), 100.0, 1e-9))
t = table_of("RAVG_CREEK_2020_ba7")
check("class table (RAVG, 7 classes): counts, names and percentages of the 110 cells not masked",
      sorted(t) == [1, 2, 3, 4, 5, 6, 7, 9] and all(t[v][0] == n for v, n in BA7_COUNTS)
      and all(close(t[v][4], 100.0 * n / 110.0) for v, n in BA7_COUNTS if v != 9) and t[9][4] is None
      and t[9][1] == "Masked" and t[7][1] == "90% to 100%", t)
t = table_of("RAVG_CREEK_2020_rdnbr_cbi4")
check("class table (RAVG, 4 classes, product named with two words): counts and percentages of all 120 cells",
      sorted(t) == [1, 2, 3, 4] and all(t[v][0] == n and close(t[v][4], 100.0 * n / 120.0) for v, n in CBI4_COUNTS)
      and t[4][1] == "High (CBI 2.25 to 3.0)", t)
t = table_of("BAER_JOHNSON_2_2021_sbs")
check("class table (BAER): the 255 outside the fire is not a class; percentages are of the 115 cells not masked",
      sorted(t) == [1, 2, 3, 4, 5] and all(t[v][0] == n for v, n in SBS_COUNTS)
      and all(close(t[v][4], 100.0 * n / 115.0) for v, n in SBS_COUNTS if v != 5) and t[5][4] is None, t)
check("class table: a raster of continuous values has none",
      "Class_Name" not in [f.name for f in arcpy.ListFields(out("MTBS_WOODBURY_2019_dnbr"))])

# the summary table
rows = summary_rows("dnbr6", "WOODBURY")
by = dict((x["class_value"], x) for x in rows)
check("summary: a row for each class of a class raster",
      sorted(by) == [1, 2, 3, 4, 5, 6] and all(by[v]["class_name"] == want[v] and by[v]["cells"] == n
                                                and close(by[v]["hectares"], n * HA) and close(by[v]["acres"], n * ACRE)
                                                for v, n in DNBR6_COUNTS), rows[:2])
check("summary: the same percentages as the raster's own table",
      all(close(by[v]["percent"], 100.0 * n / 110.0) for v, n in DNBR6_COUNTS if v != 6) and by[6]["percent"] is None,
      dict((v, by[v]["percent"]) for v in by))
check("summary: each row says which fire, program, year and raster it is about",
      all((x["program"], x["fire_id"], x["fire_year"], x["kind"], x["raster"]) ==
          ("MTBS", MT, 2019, "classified", out("MTBS_WOODBURY_2019_dnbr6")) and x["mean"] is None for x in rows), rows[:1])
rows = summary_rows("dnbr", "WOODBURY")
inside = DNBR[INSIDE & (DNBR != -32768)].astype(float)
check("summary: one row for a continuous raster, of the burned area only, without the missing cells (117 cells)",
      len(rows) == 1 and rows[0]["cells"] == 117 == inside.size and rows[0]["kind"] == "continuous"
      and rows[0]["class_value"] is None and rows[0]["percent"] is None, rows)
check("summary: its mean, standard deviation, least, median and greatest value",
      len(rows) == 1 and close(rows[0]["mean"], inside.mean()) and close(rows[0]["std_dev"], inside.std())
      and rows[0]["minimum"] == inside.min() and rows[0]["median"] == float(np.median(inside))
      and rows[0]["maximum"] == inside.max() and close(rows[0]["hectares"], 117 * HA)
      and close(rows[0]["acres"], 117 * ACRE), rows)
rows = summary_rows("rdnbr", "WOODBURY")
inside = RDNBR[INSIDE & (RDNBR != -32768)].astype(float)
check("summary: a fill value the file did not declare is left out (118 cells)",
      len(rows) == 1 and rows[0]["cells"] == 118 and close(rows[0]["mean"], inside.mean())
      and rows[0]["minimum"] == inside.min(), rows)
rows = summary_rows("ba", "CREEK")
inside = BASAL[INSIDE & (BASAL != -9999.0)].astype(float)
check("summary: a raster of decimals (116 cells)",
      len(rows) == 1 and rows[0]["cells"] == 116 and close(rows[0]["mean"], inside.mean(), 1e-6)
      and close(rows[0]["maximum"], inside.max(), 1e-6) and close(rows[0]["median"], float(np.median(inside)), 1e-6),
      rows)
rows = summary_rows("barc256", "JOHNSON 2")
inside = BARC256[INSIDE].astype(float)
check("summary: BARC of 256 values is summarized as continuous, over the burned area (120 cells)",
      len(rows) == 1 and rows[0]["kind"] == "continuous" and rows[0]["cells"] == 120
      and close(rows[0]["mean"], inside.mean()), rows)
check("summary: the images of several bands have no rows", summary_rows("pre_20190705_l8_refl", "WOODBURY") == [])
n_rows = int(arcpy.management.GetCount(summary)[0])
check("summary: 6 + 1 + 1 rows for MTBS, 1 + 8 + 4 for RAVG, 1 + 5 for BAER", n_rows == 27 == len(r["rows"]), n_rows)
ix_summary = sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(summary)
                    if len(i_.fields) == 1 and i_.fields[0].type != "OID")
check("summary: the fire's identifier has an attribute index, and the run says so (Jeff, 9 December 2026: a table "
      "likely to be joined to its source gets an index on its identifier column)",
      ix_summary == ["fire_id", "map_id"] and m.has("The columns fire_id and map_id have attribute indexes"),
      (ix_summary, [s for s in m.lines if "index" in s]))
# the map ID of the assessment (Jeff, 29 December 2026: "Add a Map ID column.")
_all = [dict(zip([f[0] for f in BB.SUMMARY_FIELDS], row))
        for row in arcpy.da.SearchCursor(summary, [f[0] for f in BB.SUMMARY_FIELDS])]
_perim_ids = dict(((p_, f_), i_) for p_, f_, i_ in arcpy.da.SearchCursor(perims, ["program", "fire_id", "map_id"]))
check("summary: map_id is the LAST column, a whole number, and every row has the map ID its fire's perimeter has",
      BB.SUMMARY_FIELDS[-1][0] == "map_id" and BB.SUMMARY_FIELDS[-2][0] == "raster"
      and {f.name: f.type for f in arcpy.ListFields(summary)}.get("map_id") == "Integer"
      and len(_all) == 27 and all(x["map_id"] is not None and x["map_id"] == _perim_ids.get((x["program"], x["fire_id"]))
                                  for x in _all)
      and {x["map_id"] for x in _all if x["fire_name"] == "WOODBURY" and x["program"] == "MTBS"} == {10016328},
      sorted({(x["program"], x["fire_id"], x["map_id"]) for x in _all}))
check("summary, map_id: the bundle's own number first, then the number in the names of the files, else empty",
      BB.map_id_of(("MTBS", "X", "5001"), {"MAP_ID": 77}) == 77 and BB.map_id_of(("MTBS", "X", "5001"), {}) == 5001
      and BB.map_id_of(("MTBS", "X", "5001"), {"MAP_ID": " "}) == 5001 and BB.map_id_of(("MTBS", "X", "5001"), {"MAP_ID": 0}) == 0
      and BB.map_id_of(("BAER", "X", ""), {"MAP_ID": None}) is None and BB.map_id_of(("BAER", "X", ""), None) is None
      and BB.map_id_of(("MTBS", "X", "5001"), {"MAP_ID": 10016328.0}) == 10016328)

# the perimeters
flds = ["program", "fire_name", "fire_id", "fire_year", "ignition_date", "fire_type", "assessment", "acres",
        "dnbr_offset", "dnbr_stddev", "greenness_t", "low_t", "moderate_t", "high_t", "pre_scene", "post_scene",
        "comment", "map_id"]
got = dict((row[1], dict(zip(flds, row[:-1]) , shape=row[-1])) for row in arcpy.da.SearchCursor(perims, flds + ["SHAPE@"]))
w = got.get("WOODBURY", {})
check("perimeters: one row for each fire", sorted(got) == ["CREEK", "JOHNSON 2", "WOODBURY"], sorted(got))
check("perimeters: what the bundle says of the fire",
      [w.get(k) for k in flds[:8]] == ["MTBS", "WOODBURY", MT, 2019, "2019-06-08", "Wildfire", "Extended", 26.7],
      [w.get(k) for k in flds[:8]])
check("perimeters: the thresholds the analyst chose; one that was not used (-9999) is left empty",
      [w.get(k) for k in ("dnbr_offset", "dnbr_stddev", "greenness_t", "low_t", "moderate_t", "high_t")]
      == [-12, 9, None, 70, 280, 520], [w.get(k) for k in flds[8:14]])
check("perimeters: the two images and the map number",
      [w.get(k) for k in ("pre_scene", "post_scene", "map_id")] == ["804003620190705", "804003620200707", 10016328],
      [w.get(k) for k in flds[14:]])
check("perimeters: a comment the bundle left blank is empty here (not the one space a shapefile gives back)",
      w.get("comment") is None, repr(w.get("comment")))
check("perimeters: in latitude and longitude (WGS 84)", arcpy.Describe(perims).spatialReference.factoryCode == 4326)
areas = dict((k, v["shape"].getArea("GEODESIC", "SQUAREMETERS")) for k, v in got.items())
check("perimeters: each outline is still its 120 cells (108,000 sq m, within 0.2 percent)",
      all(abs(a - 120 * CELL * CELL) < 0.002 * 120 * CELL * CELL for a in areas.values()), areas)
utm = w["shape"].projectAs(arcpy.SpatialReference(26912)) if w else None
check("perimeters: and lies where the bundle put it (within 2 m)",
      utm is not None and abs(utm.extent.XMin - PERIM[0][0]) < 2.0 and abs(utm.extent.YMax - PERIM[1][1]) < 2.0,
      utm and (utm.extent.XMin - PERIM[0][0], utm.extent.YMax - PERIM[1][1]))
md = arcpy.metadata.Metadata(perims)
check("perimeters: the metadata says what they are", "the perimeters of 3 fires" in (md.summary or ""), md.summary)
src_ds = gdal.Open(mt + "dnbr6.tif")                 # held in a name: GDAL frees a dataset nothing refers to
check("the bundle's own files are not changed", np.array_equal(src_ds.ReadAsArray(), DNBR6)
      and src_ds.GetRasterBand(1).GetColorTable() is not None)
src_ds = None

# ---- 5. the same bundle from its folder, into a folder
out_folder = os.path.join(work, "as_files")
os.makedirs(out_folder)
m = Msgs()
r2 = BB.run(bundle, out_folder, messages=m)
check("folder run: nothing is unpacked, and the rasters are GeoTIFFs",
      not m.has("Unpacked") and len(r2["rasters"]) == 10 and all(p.lower().endswith(".tif") and os.path.isfile(p)
                                                                 for p in r2["rasters"])
      and not r2["perimeters"] and not r2["summary"], (r2["perimeters"], r2["summary"], r2["rasters"][:1]))
t_ds = gdal.Open(os.path.join(out_folder, "MTBS_WOODBURY_2019_rdnbr.tif"))
check("folder run: a GeoTIFF declares the 'no data' value its cells really use (-32768, where the bundle said -9999)",
      t_ds.GetRasterBand(1).GetNoDataValue() == -32768.0 and np.array_equal(t_ds.ReadAsArray(), RDNBR),
      t_ds.GetRasterBand(1).GetNoDataValue())
t_ds = None
tif = os.path.join(out_folder, "MTBS_WOODBURY_2019_dnbr6.tif")
t2 = dict((int(x[0]), x[1:]) for x in arcpy.da.SearchCursor(tif, ["Value", "Count", "Class_Name", "Percent"]))
check("folder run: the class table is there too; a file's table cannot be empty, so the mask's percent is -999",
      sorted(t2) == [1, 2, 3, 4, 5, 6] and t2[1][1] == "Unburned to Low" and close(t2[1][2], 100.0 * 40 / 110.0)
      and t2[6][2] == -999.0, t2)
check("folder run: the summary rows are returned even when no table is asked for", len(r2["rows"]) == 27, len(r2["rows"]))
check("folder run: the bundle's folder is left as it was",
      sorted(os.listdir(bundle)) == ["baer", "mtbs", "ravg"] and not os.path.isdir(os.path.join(out_folder, BB.FOLDER)))

# a second run into the same place replaces what is there
r3 = BB.run(bundle, gdb, out_perimeters=perims, out_summary=summary, messages=Msgs())
check("second run: the outputs are replaced, not added to",
      int(arcpy.management.GetCount(summary)[0]) == 27 and int(arcpy.management.GetCount(perims)[0]) == 3
      and sorted(os.path.basename(p) for p in r3["rasters"]) == names)

# ---- 6. what is refused
raises("refused: an output place that is not there", lambda: BB.run(bundle, os.path.join(work, "no_such_folder")),
       "does not exist")
raises("refused: the memory workspace", lambda: BB.run(bundle, "memory"), "cannot be written to the memory workspace")
raises("refused: no output place", lambda: BB.run(bundle, ""), "Give a folder or a file geodatabase for the output")
raises("refused: perimeters outside a geodatabase",
       lambda: BB.run(bundle, gdb, out_perimeters=os.path.join(out_folder, "p.shp")),
       "Put the output perimeters in a file geodatabase.")
raises("refused: a summary table as a dBASE table in a folder (its columns do not fit one), with what would do",
       lambda: BB.run(bundle, gdb, out_summary=os.path.join(out_folder, "s.dbf")),
       "Put the summary table in a file geodatabase, or give it a name that ends in .csv in a folder")
raises("refused: a summary table named .txt in a folder",
       lambda: BB.run(bundle, gdb, out_summary=os.path.join(out_folder, "s.txt")),
       "or give it a name that ends in .csv in a folder")

# ---- 6b. the summary as comma-separated text in a folder (Jeff, 2 December 2026)
csv_summary = os.path.join(out_folder, "bundle summary files", "s.csv")
os.makedirs(os.path.dirname(csv_summary))
m_csv = Msgs()
r_csv = BB.run(bundle, gdb, out_summary=csv_summary, messages=m_csv)
flds_ = [f[0] for f in BB.SUMMARY_FIELDS]
in_gdb = [row for row in arcpy.da.SearchCursor(summary, flds_)]
in_csv = [row for row in arcpy.da.SearchCursor(csv_summary, flds_)] if os.path.isfile(csv_summary) else []


def same_cell(a, b):
    if a is None or b is None:
        return a is None and b is None
    return close(a, b, 1e-12) if isinstance(a, float) else a == b


check("csv summary: written where it was asked for, and the run says so",
      r_csv["summary"] == csv_summary and os.path.isfile(csv_summary) and m_csv.has("to " + csv_summary)
      and m_csv.warnings == [], (r_csv["summary"], m_csv.warnings))
check("csv summary: the same rows and the same values as the geodatabase table, the columns named at full length, "
      "and an empty cell (not -999 and not 0) where a row has no value",
      len(in_csv) == len(in_gdb) == 27
      and [f.name for f in arcpy.ListFields(csv_summary)] == flds_
      and all(all(same_cell(a, b) for a, b in zip(ra, rb)) for ra, rb in zip(in_csv, in_gdb))
      and any(v is None for row in in_csv for v in row),
      [(ra, rb) for ra, rb in zip(in_csv, in_gdb) if not all(same_cell(a, b) for a, b in zip(ra, rb))][:2])
types_ = {f.name: f.type for f in arcpy.ListFields(csv_summary)}
check("csv summary: ArcGIS reads each column as the type the table gave it (the folder's schema.ini says which), "
      "and the table's metadata is beside the file",
      types_.get("fire_year") == "Integer" and types_.get("fire_id") == "String" and types_.get("hectares") == "Double"
      and os.path.isfile(csv_summary + ".xml")
      and "[s.csv]" in open(os.path.join(os.path.dirname(csv_summary), "schema.ini"), encoding="utf-8").read(),
      types_)
was_ws = arcpy.env.workspace
arcpy.env.workspace = "memory"
in_memory = list(arcpy.ListTables("csv_*") or [])
arcpy.env.workspace = was_ws
check("csv summary: nothing of the making is left behind, in the folder or in memory",
      sorted(os.listdir(os.path.dirname(csv_summary))) == ["s.csv", "s.csv.xml", "schema.ini"] and not in_memory,
      (sorted(os.listdir(os.path.dirname(csv_summary))), in_memory))
check("csv summary: comma-separated text has no attribute index, and the run does not speak of one",
      not m_csv.has("attribute index"), [s for s in m_csv.lines if "index" in s])
empty = os.path.join(work, "empty_bundle")
os.makedirs(os.path.join(empty, "notes"))
open(os.path.join(empty, "notes", "readme.txt"), "w").write("nothing")
raises("refused: a folder with no bundle files, naming what it does hold", lambda: BB.run(empty, gdb),
       "The folder does hold files in another form: notes (1 .txt)")

# ---- 7. a bundle with a part this tool cannot read, and a class raster of a kind it does not know
mixed = os.path.join(work, "mixed")
shutil.copytree(mt_dir, os.path.join(mixed, "mtbs", MT.lower()))
os.makedirs(os.path.join(mixed, "extras", "maps"))
for nm in ("map1.pdf", "map2.pdf", "notes.docx"):
    open(os.path.join(mixed, "extras", "maps", nm), "w").write("x")
write_raster(os.path.join(mixed, "mtbs", MT.lower(), "mtbs_%s_10016328_20190705_20200707_zones.tif" % MT.lower()),
             classes_inside([(1, 60), (2, 60)], 0), 26912)
gdb2 = arcpy.management.CreateFileGDB(work, "mixed.gdb")[0]
m = Msgs()
r4 = BB.run(mixed, gdb2, out_summary=os.path.join(gdb2, "s"), messages=m)
check("unread: the run says how many fires it reads, and warns of the folder it could not use",
      m.has("The bundle holds 1 fire that this tool reads.")
      and m.warned("1 folder of the bundle was NOT LOADED") and m.warned("maps (1 .docx, 2 .pdf)".replace("maps", os.path.join("extras", "maps"))),
      (m.lines[:1], m.warnings))
check("unknown class raster: loaded, summarized by value without names, and warned of",
      m.warned("1 classified raster is of a kind this tool does not know")
      and sorted((x[6], x[7], x[8]) for x in r4["rows"] if x[4] == "zones")
      == [(1, "(no name known for value 1)", 60), (2, "(no name known for value 2)", 60)],
      (m.warnings, [x[6:9] for x in r4["rows"] if x[4] == "zones"]))

# ---- 7b. "no data" in two more forms
edge = os.path.join(work, "edge")
EV = "UT3812311190320220701"
edge_dir = os.path.join(edge, "baer", EV.lower())
os.makedirs(edge_dir)
ed = os.path.join(edge_dir, "baer_%s_4001_20220620_20220712_" % EV.lower())
BOTH = RAMP.astype(np.int16).copy()                 # declares -9999 and holds it; holds -32768 as well
BOTH[~INSIDE] = -32768
BOTH[3, 4] = BOTH[4, 4] = -9999
BOTH[5, 5] = -32768
write_raster(ed + "dnbr.tif", BOTH, 26912, nodata=-9999)
SBS2_COUNTS = [(1, 50), (2, 40), (3, 20), (4, 5), (5, 5)]
write_raster(ed + "sbs.tif", classes_inside(SBS2_COUNTS, 255), 26912, colors=True)       # 255 outside, nothing declared
write_perimeter(ed + "burn_bndy.shp", 26912, {"Event_ID": EV, "Incid_Name": "EDGE", "Map_Prog": "BAER",
                                              "Ig_Date": datetime.datetime(2022, 7, 1)})
gdb_e = arcpy.management.CreateFileGDB(work, "edge.gdb")[0]
m = Msgs()
r7 = BB.run(edge, gdb_e, messages=m)
rows = [x for x in r7["rows"] if x[4] == "dnbr"]
inside = BOTH[INSIDE & (BOTH != -32768) & (BOTH != -9999)].astype(float)
check("no data, both forms: a raster that holds the value it declares AND an undeclared -32768 is summarized "
      "without either (117 cells)",
      len(rows) == 1 and rows[0][8] == 117 == inside.size and close(rows[0][12], inside.mean())
      and rows[0][14] == inside.min(), rows and (rows[0][8], rows[0][12], rows[0][14], inside.mean(), inside.min()))
rows = [x for x in r7["rows"] if x[4] == "sbs"]
check("no data, 255 undeclared: a soil burn severity raster filled with 255 outside the fire, with no value "
      "declared, has no class 255",
      sorted((x[6], x[8]) for x in rows) == SBS2_COUNTS
      and all(close(x[11], 100.0 * x[8] / 115.0) for x in rows if x[6] != 5), [(x[6], x[7], x[8], x[11]) for x in rows])

e_dnbr = arcpy.RasterToNumPyArray(os.path.join(gdb_e, "BAER_EDGE_2022_dnbr"), nodata_to_value=77) \
    != arcpy.RasterToNumPyArray(os.path.join(gdb_e, "BAER_EDGE_2022_dnbr"), nodata_to_value=78)
e_sbs = arcpy.RasterToNumPyArray(os.path.join(gdb_e, "BAER_EDGE_2022_sbs"), nodata_to_value=77) \
    != arcpy.RasterToNumPyArray(os.path.join(gdb_e, "BAER_EDGE_2022_sbs"), nodata_to_value=78)
check("no data, both forms: in the raster that is written, the cells of BOTH values are without data",
      np.array_equal(e_dnbr, (BOTH == -32768) | (BOTH == -9999)), int(e_dnbr.sum()))
check("no data, 255 undeclared: in the raster that is written, the 255 cells are without data, and its table has "
      "the five classes only",
      np.array_equal(e_sbs, ~INSIDE) and sorted(int(x[0]) for x in arcpy.da.SearchCursor(
          os.path.join(gdb_e, "BAER_EDGE_2022_sbs"), ["Value"])) == [1, 2, 3, 4, 5], int(e_sbs.sum()))
check("no data: the bundle's own files are left as they were",
      np.array_equal(gdal.Open(ed + "dnbr.tif").ReadAsArray(), BOTH))

# the rule itself, case by case (see fill_values)
u8 = lambda *v: np.array(v, np.uint8)                                          # noqa: E731
i16 = lambda *v: np.array(v, np.int16)                                         # noqa: E731
SBS = B.SBS_CLASSES
check("no-data rule, classes: nothing declared, 0 outside the fire", BB.fill_values("classified", SBS, u8(0, 1, 2), None, np) == [0])
check("no-data rule, classes: nothing declared, 255 outside the fire", BB.fill_values("classified", SBS, u8(255, 1, 2), None, np) == [255])
check("no-data rule, classes: a value declared and not used, 255 outside the fire",
      BB.fill_values("classified", SBS, u8(255, 1, 2), 0, np) == [255])
check("no-data rule, classes: the value declared is used, and nothing else",
      BB.fill_values("classified", SBS, u8(255, 1, 2), 255, np) == [255] and BB.fill_values("classified", SBS, u8(0, 1, 2), 0, np) == [0])
check("no-data rule, classes: 0 and 255 both mark empty cells: the declared one comes first",
      BB.fill_values("classified", SBS, u8(0, 255, 1), 255, np) == [255, 0]
      and BB.fill_values("classified", SBS, u8(0, 255, 1), None, np) == [0, 255])
check("no-data rule, classes: no empty cells at all", BB.fill_values("classified", SBS, u8(1, 2, 3), None, np) == []
      and BB.fill_values("classified", SBS, u8(1, 2, 3), 0, np) == [])
check("no-data rule, classes of a kind not known: only 0, and only when nothing is declared (255 may be a class)",
      BB.fill_values("classified", None, u8(0, 255, 7), None, np) == [0]
      and BB.fill_values("classified", None, u8(0, 255, 7), 9, np) == []
      and BB.fill_values("classified", None, u8(0, 255, 7), 255, np) == [255])
check("no-data rule, continuous: -32768 that is not declared", BB.fill_values("continuous", None, i16(-32768, 5, 9), -9999, np) == [-32768]
      and BB.fill_values("continuous", None, i16(-32768, 5, 9), None, np) == [-32768])
check("no-data rule, continuous: the declared value and -32768 both: the declared one comes first",
      BB.fill_values("continuous", None, i16(-32768, -9999, 9), -9999, np) == [-9999, -32768])
check("no-data rule, continuous: nothing to do when the file is right, and 0 and 255 are values like any other",
      BB.fill_values("continuous", None, i16(-32768, 5, 9), -32768, np) == [-32768]
      and BB.fill_values("continuous", None, i16(0, 255, 9), None, np) == []
      and BB.fill_values("continuous", None, np.array([0.5, -32768.0], np.float32), None, np) == [])

# ---- 8. the portal's older form: Imagine rasters in a folder named for the fire, some in a tar, no perimeter
OLD = "AZ3364611101320110529"
old_bundle = os.path.join(work, "old_bundle")
old_dir = os.path.join(old_bundle, "baer", OLD.lower())
os.makedirs(old_dir)
BARC4 = np.full((ROWS, COLS), 1, np.uint8)                                 # the land outside is in the lowest class
BARC4[INSIDE] = np.concatenate([np.full(n, v, np.uint8) for v, n in [(1, 30), (2, 40), (3, 30), (4, 20)]])
write_raster(os.path.join(old_dir, "wallow_barc4_utm.img"), BARC4, 32612, driver="HFA")
write_raster(os.path.join(old_dir, "wallow_dnbr_utm.img"), RAMP.astype(np.int16), 32612, driver="HFA")
write_raster(os.path.join(old_dir, "wallow_20110605_post_utm.img"), IMAGE, 32612, driver="HFA")
tar_src = os.path.join(work, "wallow_barc256_utm.img")
write_raster(tar_src, BARC256, 32612, driver="HFA")
with tarfile.open(os.path.join(old_dir, "wallow_more.tar"), "w") as tf:
    tf.add(tar_src, arcname="deep/inside/wallow_barc256_utm.img")
    info = tarfile.TarInfo("../outside_by_the_bundle_test.txt")
    info.size = 0
    tf.addfile(info)

found = {}
added = BB.find_older(old_bundle, found)
key = ("BAER", OLD, "")
check("older form: the fire is known by the folder's name",
      added == [key] and found[key].get("older") is True and found[key]["perimeter"] is None, added)
check("older form: every raster is taken, named for its product; an image keeps its date; the tar is opened",
      sorted(found.get(key, {"rasters": {}})["rasters"]) == ["barc256", "barc4", "dnbr", "post_20110605"],
      sorted(found.get(key, {"rasters": {}})["rasters"]))
check("older form: a tar's files are unpacked into one folder beside it, each by its own name: an entry that "
      "points outside (../) lands inside that folder like the rest, and nothing is written anywhere else",
      sorted(os.listdir(os.path.join(old_dir, "wallow_more_unpacked")))
      == ["outside_by_the_bundle_test.txt", "wallow_barc256_utm.img"]
      and not os.path.exists(os.path.join(old_dir, "outside_by_the_bundle_test.txt"))
      and not os.path.exists(os.path.join(old_bundle, "baer", "outside_by_the_bundle_test.txt")),
      (os.listdir(old_dir), os.listdir(os.path.join(old_dir, "wallow_more_unpacked"))))
check("older form: its folders are not reported as unread", BB.find_unread(old_bundle, found) == [],
      BB.find_unread(old_bundle, found))

# the catalog's answer: the same outline, in latitude and longitude
sr_utm = arcpy.SpatialReference(32612)
outline = arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in PERIM + PERIM[:1]]), sr_utm).projectAs(
    arcpy.SpatialReference(4326))
ring = [[p.X, p.Y] for p in outline.getPart(0)]
asked = []


def catalog(program, cancelled=None, with_geometry=True, limit=None, **criteria):
    asked.append((program, criteria))
    return [{"type": "Feature",
             "properties": {"event_id": OLD, "incid_name": "WALLOW", "incid_type": "Wildfire", "map_prog": "BAER",
                            "asmt_type": "Emergency", "ig_date": "2011-05-29T00:00:00Z", "burnbndac": 26.7,
                            "high_t": 111, "mod_t": 222, "low_t": 50},
             "geometry": {"type": "Polygon", "coordinates": [ring]}}]


B.search = catalog
gdb3 = arcpy.management.CreateFileGDB(work, "old.gdb")[0]
p3, s3 = os.path.join(gdb3, "perims"), os.path.join(gdb3, "summary")
m = Msgs()
r5 = BB.run(old_bundle, gdb3, out_perimeters=p3, out_summary=s3, messages=m)
check("older form: the catalog is asked once, for this fire only",
      asked == [("BAER", {"fire_ids": [OLD]})], asked)
check("older form: the run explains the older form, and names the fire from the catalog",
      m.has("The fire came in the portal's older form") and m.has("BAER WALLOW 2011 (%s, older form): "
                                                                      "barc256, barc4, dnbr, post_20110605." % OLD),
      m.lines[:4])
check("older form: four rasters are loaded",
      sorted(os.path.basename(p) for p in r5["rasters"]) == ["BAER_WALLOW_2011_barc256", "BAER_WALLOW_2011_barc4",
                                                             "BAER_WALLOW_2011_dnbr", "BAER_WALLOW_2011_post_20110605"],
      r5["rasters"])
rows = [x for x in r5["rows"] if x[4] == "barc4"]
check("older form: the classes are counted inside the perimeter only (30, 40, 30 and 20 cells of 120)",
      sorted((x[6], x[8]) for x in rows) == [(1, 30), (2, 40), (3, 30), (4, 20)]
      and all(close(x[11], 100.0 * x[8] / 120.0) for x in rows), [(x[6], x[8], x[11]) for x in rows])
rows = [x for x in r5["rows"] if x[4] == "dnbr"]
inside = RAMP[INSIDE].astype(float)
check("older form: a continuous raster is summarized inside the perimeter (120 cells)",
      len(rows) == 1 and rows[0][8] == 120 and close(rows[0][12], inside.mean()), rows)
got = [row for row in arcpy.da.SearchCursor(p3, ["program", "fire_name", "fire_id", "fire_year", "ignition_date",
                                                 "assessment", "moderate_t", "high_t", "low_t", "SHAPE@"])]
check("older form: the perimeter and what is known of the fire come from the catalog",
      len(got) == 1 and got[0][:6] == ("BAER", "WALLOW", OLD, 2011, "2011-05-29", "Emergency")
      and abs(got[0][-1].getArea("GEODESIC", "SQUAREMETERS") - 108000.0) < 216.0, got and got[0][:9])
md = arcpy.metadata.Metadata(p3)
check("older form: the perimeters' metadata says where that one came from",
      "1 of the perimeters is of fires whose bundle came in the portal's older form" in (md.description or ""),
      (md.description or "")[:300])


# the catalog cannot be reached: the rasters are still loaded, and the run says what is missing
def no_service(program, **_k):
    raise BB.BundleError("The fire catalog did not answer.")


B.search = no_service
m = Msgs()
r6 = BB.run(old_bundle, gdb3, out_perimeters=os.path.join(gdb3, "perims2"), out_summary=os.path.join(gdb3, "summary2"),
            messages=m)
check("older form, no catalog: warned, with the reason",
      m.warned("The fire catalog could not be read (The fire catalog did not answer), so the fires in the older form "
               "have no perimeter and no name here"), m.warnings)
check("older form, no catalog: the rasters are loaded under the fire's ID, and no perimeters are written",
      len(r6["rasters"]) == 4 and r6["perimeters"] == "" and not arcpy.Exists(os.path.join(gdb3, "perims2"))
      and all(os.path.basename(p).startswith("BAER_%s_2011_" % OLD) for p in r6["rasters"])
      and m.warned("The bundle holds no perimeter shapefile, so no perimeters were written."),
      (r6["rasters"], r6["perimeters"], m.warnings))
rows = [x for x in r6["rows"] if x[4] == "dnbr"]
check("older form, no catalog: a continuous raster is then summarized over its whole rectangle (320 cells)",
      len(rows) == 1 and rows[0][8] == ROWS * COLS and close(rows[0][12], RAMP.mean()), rows)
B.search = no_catalog

# ---- two bundles saved under one file name; the project's geoprocessing environments
#      (independent review, 2026-12-25)
def zip_of(src_dir, name, into):
    os.makedirs(into)
    path = os.path.join(into, name)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z_:
        for base_, _d, files_ in os.walk(src_dir):
            for fn_ in files_:
                z_.write(os.path.join(base_, fn_), os.path.relpath(os.path.join(base_, fn_), os.path.dirname(src_dir)))
    return path


home7 = os.path.join(work, "home7")
os.makedirs(home7)
gdb7 = arcpy.management.CreateFileGDB(home7, "fires.gdb")[0]
zip_a = zip_of(os.path.join(bundle, "mtbs"), "Museum.zip", os.path.join(work, "download_1"))
zip_b = zip_of(os.path.join(bundle, "baer"), "Museum.zip", os.path.join(work, "download_2"))
m = Msgs()
ra = BB.run(zip_a, gdb7, out_perimeters=os.path.join(gdb7, "p_a"), messages=m)
folder_a = os.path.join(home7, BB.FOLDER, "Museum")
files_a = sorted(os.path.relpath(os.path.join(b, fn), folder_a) for b, _d, fs in os.walk(folder_a) for fn in fs)
m = Msgs()
rb = BB.run(zip_b, gdb7, out_perimeters=os.path.join(gdb7, "p_b"), messages=m)
check("two bundles saved under one file name: the second is unpacked into a folder of its own beside the first, and the "
      "run loads its fire alone (it loaded the first bundle's fire again)",
      ra["fires"] == 1 and rb["fires"] == 1 and m.has("Unpacked the zip file into " + folder_a + "_2")
      and m.has("The bundle holds 1 fire.") and [x[0] for x in arcpy.da.SearchCursor(os.path.join(gdb7, "p_b"), ["fire_name"])]
      == ["JOHNSON 2"], (ra["fires"], rb["fires"], m.lines[:3]))
check("two bundles saved under one file name: the first bundle's folder is as it was",
      files_a == sorted(os.path.relpath(os.path.join(b, fn), folder_a) for b, _d, fs in os.walk(folder_a) for fn in fs)
      and not os.path.isdir(os.path.join(folder_a, "baer")), files_a[:3])
m = Msgs()
BB.run(zip_a, gdb7, messages=m)
check("the first zip loaded again: its own folder is used again, and no third folder is made",
      m.has("Unpacked the zip file into " + folder_a + ".") and sorted(os.listdir(os.path.join(home7, BB.FOLDER)))
      == ["Museum", "Museum_2"], (m.lines[:1], os.listdir(os.path.join(home7, BB.FOLDER))))

# the same fire again under the same zip name, its files of the same names and SIZES and other contents (as the portal's
# bundle of one fire in another projection): every file that differs is unpacked again
again = os.path.join(work, "again", "mtbs", MT.lower())
shutil.copytree(mt_dir, again)
write_raster(os.path.join(again, os.path.basename(mt + "dnbr.tif")), (DNBR + 7).astype(np.int16), 26912, nodata=-32768)
same_size = os.path.getsize(os.path.join(again, os.path.basename(mt + "dnbr.tif"))) == os.path.getsize(mt + "dnbr.tif")
zip_c = zip_of(os.path.join(work, "again", "mtbs"), "Museum.zip", os.path.join(work, "download_3"))
BB.run(zip_c, gdb7, messages=Msgs())
got7 = arcpy.RasterToNumPyArray(os.path.join(gdb7, "MTBS_WOODBURY_2019_dnbr"), nodata_to_value=-32768)
check("a file of the same name and size and other contents is unpacked again: the raster loaded is the later bundle's "
      "(a file was kept when its size alone was the same)",
      same_size and np.array_equal(got7[DNBR != -32768], (DNBR + 7)[DNBR != -32768]),
      (same_size, int(got7[0, 0]), int(DNBR[0, 0])))

gdb8 = arcpy.management.CreateFileGDB(home7, "with_environments.gdb")[0]
try:
    arcpy.env.extent = arcpy.Extent(X0 + 2 * CELL, YTOP - 6 * CELL, X0 + 7 * CELL, YTOP - 2 * CELL)
    arcpy.env.cellSize = 90
    arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(5070)
    r8 = BB.run(bundle, gdb8, messages=Msgs())
    kept8 = (arcpy.env.cellSize, arcpy.env.outputCoordinateSystem.factoryCode, arcpy.env.extent is not None)
finally:
    arcpy.env.extent = None
    arcpy.env.cellSize = None
    arcpy.env.outputCoordinateSystem = None
d8 = arcpy.Describe(os.path.join(gdb8, "MTBS_WOODBURY_2019_dnbr6"))
check("an Extent, a Cell Size and an Output Coordinate System set in the project: each raster is still copied with its own "
      "cells, extent and projection, and they are as they were after the run",
      (d8.width, d8.height, d8.meanCellWidth, d8.spatialReference.factoryCode) == (COLS, ROWS, CELL, 26912)
      and np.array_equal(arcpy.RasterToNumPyArray(os.path.join(gdb8, "MTBS_WOODBURY_2019_dnbr6"), nodata_to_value=0), DNBR6)
      and kept8 == ("90", 5070, True), (d8.width, d8.height, d8.meanCellWidth, d8.spatialReference.factoryCode, kept8))

# ---- whose raster a name is (independent review, 2026-12-25, and Jeff's decision of that day: "Fire ID.")
#      Two fires of one name and year had the same raster names, and the second fire's were numbered ..._2; a later
#      bundle of the second fire alone then replaced the FIRST fire's rasters.
CA, OR = "CA3982012144020190608", "OR4400012100020190608"
names_src = os.path.join(work, "names_src")


def camp(event, map_id, folder=names_src, assessment="Extended", counts=None):
    d_ = os.path.join(folder, "mtbs", event.lower())
    if not os.path.isdir(d_):
        os.makedirs(d_)
    stem = os.path.join(d_, "mtbs_%s_%d_20190705_20200707_" % (event.lower(), map_id))
    write_raster(stem + "dnbr6.tif", classes_inside(counts or DNBR6_COUNTS, 0), 26912, colors=True)
    write_perimeter(stem + "burn_bndy.shp", 26912, {
        "Event_ID": event, "Incid_Name": "CAMP", "Incid_Type": "Wildfire", "Map_ID": map_id, "Map_Prog": "MTBS",
        "Asmnt_Type": assessment, "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2019, 6, 8)})


def summary_text(path):
    return (arcpy.metadata.Metadata(path).summary or "") if arcpy.Exists(path) else ""


def class_counts(path):
    return sorted((int(v), int(n)) for v, n in arcpy.da.SearchCursor(path, ["Value", "Count"])) if arcpy.Exists(path) else []


camp(CA, 5001)
camp(OR, 5002, counts=[(1, 100), (2, 20)])
gdb9 = arcpy.management.CreateFileGDB(work, "names.gdb")[0]
m9 = Msgs()
r9 = BB.run(names_src, gdb9, messages=m9)
ca9, or9 = os.path.join(gdb9, "MTBS_CAMP_2019_%s_dnbr6" % CA), os.path.join(gdb9, "MTBS_CAMP_2019_%s_dnbr6" % OR)
check("names: two fires of one name and year in one bundle BOTH have their fire ID in the raster's name, and none is numbered",
      sorted(r9["rasters"]) == sorted([ca9, or9]) and not arcpy.Exists(os.path.join(gdb9, "MTBS_CAMP_2019_dnbr6"))
      and not arcpy.Exists(os.path.join(gdb9, "MTBS_CAMP_2019_dnbr6_2")), r9["rasters"])
check("names: each is its own fire's raster, and the run says which rasters were named with the fire ID and why",
      class_counts(ca9) == sorted(DNBR6_COUNTS) and class_counts(or9) == [(1, 100), (2, 20)]
      and m9.has("2 rasters were named with the fire's ID, in the form MTBS_name_year_fireID_product")
      and m9.has("MTBS_CAMP_2019_%s_dnbr6 (another fire of this run has the same name and year)" % CA), m9.lines)
# a bundle of ONE of them, into a workspace where the other fire's raster has the plain name
one_src = os.path.join(work, "one_src")
camp(CA, 5001, folder=one_src)
gdb10 = arcpy.management.CreateFileGDB(work, "one_then_other.gdb")[0]
r10 = BB.run(one_src, gdb10, messages=Msgs())
plain10 = os.path.join(gdb10, "MTBS_CAMP_2019_dnbr6")
check("names: a fire alone in its bundle has the plain name", r10["rasters"] == [plain10] and CA in summary_text(plain10),
      (r10["rasters"], summary_text(plain10)))
other_src = os.path.join(work, "other_src")
camp(OR, 5002, folder=other_src, counts=[(1, 100), (2, 20)])
m11 = Msgs()
r11 = BB.run(other_src, gdb10, messages=m11)
or11 = os.path.join(gdb10, "MTBS_CAMP_2019_%s_dnbr6" % OR)
check("names: a later bundle of ANOTHER fire of that name and year does not replace the first fire's raster: its own is "
      "named with its fire ID, and the run says why",
      r11["rasters"] == [or11] and class_counts(plain10) == sorted(DNBR6_COUNTS) and CA in summary_text(plain10)
      and class_counts(or11) == [(1, 100), (2, 20)]
      and m11.has("a raster of the plain name was already there, made for another fire"), (r11["rasters"], m11.lines))
m12 = Msgs()
r12 = BB.run(one_src, gdb10, messages=m12)
check("names: the same fire's bundle again replaces its raster of the plain name, as before, and says nothing of fire IDs",
      r12["rasters"] == [plain10] and not m12.has("named with the fire's ID"), (r12["rasters"], m12.lines))
# two assessments of ONE fire in one bundle: the fire's ID is the same, so the later one carries its map ID
two_src = os.path.join(work, "two_assessments_src")
camp(CA, 5001, folder=two_src, assessment="Initial")
camp(CA, 5003, folder=two_src, counts=[(1, 60), (2, 60)])
gdb13 = arcpy.management.CreateFileGDB(work, "two_assessments.gdb")[0]
r13 = BB.run(two_src, gdb13, out_summary=os.path.join(gdb13, "s13"), messages=Msgs())
_rows13 = sorted(arcpy.da.SearchCursor(os.path.join(gdb13, "s13"), ["fire_id", "map_id", "class_value", "cells"]))
check("summary: two assessments of ONE fire are told apart by map_id (until 2026-12-29 nothing in the table did)",
      {r_[0] for r_ in _rows13} == {CA} and {r_[1] for r_ in _rows13} == {5001, 5003}
      and [(r_[2], r_[3]) for r_ in _rows13 if r_[1] == 5003] == [(1, 60), (2, 60)]
      and sorted((r_[2], r_[3]) for r_ in _rows13 if r_[1] == 5001) == sorted(DNBR6_COUNTS), _rows13)
first13, later13 = os.path.join(gdb13, "MTBS_CAMP_2019_dnbr6"), os.path.join(gdb13, "MTBS_CAMP_2019_5003_dnbr6")
check("names: two assessments of ONE fire in one bundle: the first has the plain name and the later one its map ID (before: ..._2)",
      sorted(r13["rasters"]) == sorted([first13, later13]) and class_counts(first13) == sorted(DNBR6_COUNTS)
      and class_counts(later13) == [(1, 60), (2, 60)], r13["rasters"])

# ---- the minor faults of the independent review (25 December 2026)
from osgeo import ogr  # noqa: E402


def one_fire(folder, event, map_id, name="CAMP", sub="", attrs=None, counts=None):
    """A bundle folder with one MTBS fire: its six-class raster and its perimeter."""
    d_ = os.path.join(folder, sub, "mtbs", event.lower()) if sub else os.path.join(folder, "mtbs", event.lower())
    os.makedirs(d_)
    stem = os.path.join(d_, "mtbs_%s_%d_20190705_20200707_" % (event.lower(), map_id))
    write_raster(stem + "dnbr6.tif", classes_inside(counts or DNBR6_COUNTS, 0), 26912, colors=True)
    a_ = {"Event_ID": event, "Incid_Name": name, "Incid_Type": "Wildfire", "Map_ID": map_id, "Map_Prog": "MTBS",
          "Asmnt_Type": "Extended", "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2019, 6, 8)}
    a_.update(attrs or {})
    write_perimeter(stem + "burn_bndy.shp", 26912, a_)
    return stem + "burn_bndy.shp"


def perimeter_row(fc):
    names = ["fire_name", "acres", "dnbr_offset", "dnbr_stddev", "greenness_t", "low_t", "moderate_t", "high_t"]
    rows_ = [dict(zip(names, row)) for row in arcpy.da.SearchCursor(fc, names)] if arcpy.Exists(fc) else []
    return rows_[0] if rows_ else {}


# numbers that the bundle's perimeter leaves EMPTY. (A shapefile written by ArcGIS has 0 there; the portal's
# own have nothing, and arcpy reads nothing as 0.)
empty_src = os.path.join(work, "empty_src")
shp14 = one_fire(empty_src, CA, 5001, attrs={"dNBR_offst": 0, "dNBR_stdDv": 5, "IncGreen_T": -150, "Low_T": 70,
                                               "Mod_T": 280, "High_T": 520})
ds14 = ogr.Open(shp14, 1)
lyr14 = ds14.GetLayer(0)
for ft in lyr14:
    for nm in ("dNBR_stdDv", "IncGreen_T", "Mod_T"):
        ft.SetFieldNull(ft.GetFieldIndex(nm))
    lyr14.SetFeature(ft)
ds14 = None
check("(the test's own bundle: arcpy reads the perimeter's empty numbers as 0)",
      [row for row in arcpy.da.SearchCursor(shp14, ["dNBR_stdDv", "IncGreen_T", "Mod_T", "Low_T"])] == [(0, 0, 0, 70)],
      [row for row in arcpy.da.SearchCursor(shp14, ["dNBR_stdDv", "IncGreen_T", "Mod_T", "Low_T"])])
gdb14 = arcpy.management.CreateFileGDB(work, "minor.gdb")[0]
p14 = os.path.join(gdb14, "perims_empty")
BB.run(empty_src, gdb14, out_perimeters=p14, messages=Msgs())
row14 = perimeter_row(p14)
check("numbers that the bundle's perimeter leaves empty are empty in the output, not 0; a number that IS 0 stays 0",
      [row14.get(k) for k in ("dnbr_stddev", "greenness_t", "moderate_t")] == [None, None, None]
      and [row14.get(k) for k in ("dnbr_offset", "low_t", "high_t")] == [0, 70, 520], row14)

# 999 and -999 in a threshold
nines_src = os.path.join(work, "nines_src")
one_fire(nines_src, CA, 5001, attrs={"dNBR_offst": 3, "dNBR_stdDv": 5, "IncGreen_T": -999, "Low_T": 70, "Mod_T": 280,
                                      "High_T": 999})
p15 = os.path.join(gdb14, "perims_nines")
BB.run(nines_src, gdb14, out_perimeters=p15, messages=Msgs())
row15 = perimeter_row(p15)
check("999 and -999 in a threshold of the bundle's perimeter are left empty, as 9999 is",
      [row15.get(k) for k in ("greenness_t", "low_t", "moderate_t", "high_t")] == [None, 70, 280, None], row15)

# perimeters inside a feature dataset
arcpy.management.CreateFeatureDataset(gdb14, "utm12", arcpy.SpatialReference(26912))
raises("refused: perimeters inside a feature dataset, which would take the dataset's coordinate system and not WGS 84",
       lambda: BB.run(nines_src, gdb14, out_perimeters=os.path.join(gdb14, "utm12", "perims_fds")),
       "not inside a feature dataset")
check("... and nothing was written there", not arcpy.Exists(os.path.join(gdb14, "utm12", "perims_fds")))

# a long fire name
long_src = os.path.join(work, "long_src")
LONG_NAME = "CALKR COMPLEX OF THE NORTH FORK AND THE SOUTH FORK AND MORE"          # 59 characters
one_fire(long_src, CA, 5001, name=LONG_NAME)
gdb16 = arcpy.management.CreateFileGDB(work, "long.gdb")[0]
r16 = BB.run(long_src, gdb16, messages=Msgs())
n16 = [os.path.basename(p_) for p_ in r16["rasters"]]
check("a fire with a long name: the raster's name keeps its year and its product, and the fire's name is what is "
      "shortened", len(n16) == 1 and n16[0].endswith("_2019_dnbr6") and n16[0].startswith("MTBS_CALKR_COMPLEX")
      and len(n16[0]) <= 60, n16)

# the same fire twice in one folder (the portal sends a fire in the UTM projection or in Albers)
twice_src = os.path.join(work, "twice_src")
one_fire(twice_src, CA, 5001, sub="utm")
one_fire(twice_src, CA, 5001, sub="albers", counts=[(1, 100), (2, 20)])
gdb17 = arcpy.management.CreateFileGDB(work, "twice.gdb")[0]
m17 = Msgs()
r17 = BB.run(twice_src, gdb17, messages=m17)
all17 = " | ".join(m17.warnings)
check("the same fire's bundle twice in one folder: one of the two is loaded, under the plain name",
      [os.path.basename(p_) for p_ in r17["rasters"]] == ["MTBS_CAMP_2019_dnbr6"]
      and class_counts(os.path.join(gdb17, "MTBS_CAMP_2019_dnbr6")) == [(1, 100), (2, 20)],
      ([os.path.basename(p_) for p_ in r17["rasters"]], class_counts(os.path.join(gdb17, "MTBS_CAMP_2019_dnbr6"))))
check("... and the warning says that the fire is there twice, which folder was loaded and which was not, and does not "
      "say that the other folder holds nothing the tool can read",
      "twice" in all17 and os.path.join("albers", "mtbs", CA.lower()) in all17
      and os.path.join("utm", "mtbs", CA.lower()) in all17 and "no raster or perimeter it can read" not in all17, m17.warnings)

# ---- the catalog says that requests are limited: it is not asked for the next program's fires
two_old = os.path.join(work, "two_old")
for prog, ev, nm in (("baer", "AZ3364611101320110529", "wallow"), ("ravg", "AZ3364611101320110601", "horse")):
    d = os.path.join(two_old, prog, ev.lower())
    os.makedirs(d)
    write_raster(os.path.join(d, nm + "_barc4_utm.img"), BARC4, 32612, driver="HFA")
limited_calls = []


def limited(program, cancelled=None, with_geometry=True, limit=None, **criteria):
    limited_calls.append(program)
    raise B.FireError(B.limit_words("the.catalog", 120), 429, "", 120)


kept_search = B.search
B.search = limited
out_two = os.path.join(work, "two_old_out")
os.makedirs(out_two)
m18 = Msgs()
try:
    r18 = BB.run(two_old, out_two, messages=m18)
finally:
    B.search = kept_search
check("older form of two programs, and the catalog says that requests are limited: it is asked ONCE, the warning is "
      "given once, and the rasters are loaded",
      limited_calls == ["BAER"] and len([w for w in m18.warnings if "The fire catalog could not be read" in w]) == 1
      and m18.warned("limiting requests") and len(r18["rasters"]) == 2, (limited_calls, m18.warnings, r18["rasters"]))
check("older form of two programs: the words about BARC are said of the BAER fire alone, and the fire of another "
      "program gets words of its own",
      m18.has("1 of the 2 fires came in the portal's older form: rasters in ERDAS Imagine (.img) format")
      and m18.has("1 of the 2 fires (RAVG) came with files that are not named as the portal names a bundle's files")
      and len([x for x in m18.lines if "(BARC)" in x]) == 1, m18.lines[:4])

# ---- RAVG's earlier way of naming a bundle's files: <fire ID>_<date>_<date>_<product>, with the perimeter and a
#      metadata text file beside the rasters, and no program or map ID in the names. (Jeff's run of 26 December
#      2026: the bundle the portal sent for the Initial assessment of the Prisoner Lake fire of 2012 was taken for
#      BAER's older form. The run said it held Imagine files and no perimeter, took the perimeter from the
#      catalog, named the rasters by their files and gave the four class rasters no class names.)
DT = "MT4700011300020120730"
dated_bundle = os.path.join(work, "dated_bundle")
dt_dir = os.path.join(dated_bundle, "ravg", "2012", DT.lower())
os.makedirs(dt_dir)
dt = os.path.join(dt_dir, "%s_20110813_20120916_" % DT.lower())
BA4_COUNTS = [(1, 30), (2, 40), (3, 30), (4, 20)]
BA4 = classes_inside(BA4_COUNTS, 0)
BA4[0, 0] = 4                  # RAVG cuts its class rasters to its own perimeter: every cell above 0 is counted
BA7U_COUNTS = [(1, 20), (2, 10), (3, 10), (4, 20), (5, 20), (6, 20), (7, 10), (9, 10)]      # 9: could not be assessed
CC5_COUNTS = [(1, 24), (2, 24), (3, 24), (4, 24), (5, 24)]
BA_DEC = (RAMP / 16.0).astype(np.float32)
write_raster(dt + "dndvi.tif", RAMP.astype(np.int16), 32612, nodata=-32768)
write_raster(dt + "rdndvi.tif", (2000 - RAMP).astype(np.int16), 32612)
write_raster(dt + "rdndvi_ba.tif", BA_DEC, 32612)
write_raster(dt + "rdndvi_ba4.tif", BA4, 32612, colors=True)
write_raster(dt + "rdndvi_ba7.tif", classes_inside(BA7_COUNTS, 0), 32612, colors=True)
write_raster(dt + "rdndvi_cbi4.tif", classes_inside(CBI4_COUNTS, 0), 32612, colors=True)
write_raster(dt + "rdndvi_cc5.tif", classes_inside(CC5_COUNTS, 0), 32612, colors=True)
write_raster(dt + "rdndvi_ba7_unmappable.tif", classes_inside(BA7U_COUNTS, 0), 32612, colors=True)
write_raster(os.path.join(dt_dir, "%s_20110813_s4_refl.tif" % DT.lower()), IMAGE, 32612)
write_raster(os.path.join(dt_dir, "%s_20120916_s4_refl.tif" % DT.lower()), IMAGE, 32612)


def write_dated_perimeter(path, epsg, fire_id, name, acres):
    """The perimeter as such a bundle holds it: other field names, and no program, map ID or assessment."""
    folder_, name_ = os.path.split(path)
    fc = arcpy.management.CreateFeatureclass(folder_, name_, "POLYGON",
                                             spatial_reference=arcpy.SpatialReference(epsg))[0]
    spec = [("Area", "DOUBLE"), ("Perimeter", "DOUBLE"), ("Acres", "DOUBLE"), ("Fire_ID", "TEXT"),
            ("Fire_Name", "TEXT"), ("Year", "LONG"), ("StartMonth", "LONG"), ("StartDay", "LONG"),
            ("Confidence", "TEXT"), ("Comment", "TEXT")]
    for nm, kind in spec:
        arcpy.management.AddField(fc, nm, kind, field_length=60 if kind == "TEXT" else None)
    shape = arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in PERIM + PERIM[:1]]), arcpy.SpatialReference(epsg))
    with arcpy.da.InsertCursor(fc, ["SHAPE@"] + [s[0] for s in spec]) as c:
        c.insertRow([shape, 108000.0, 1320.0, acres, fire_id, name, 2012, 7, 30, "", ""])


write_dated_perimeter(dt + "burn_bndy.shp", 32612, DT, "Test Lake", 26.69)
with open(os.path.join(dt_dir, "%s_20110813_20120916_ravg_metadata.txt" % DT), "w") as fh:
    fh.write("Identification_Information:\n  Description:\n    Supplemental_Information:\n"
             "      Fire Name: TEST LAKE\n      Type of assessment: Initial\n      Pre-Fire Image Date: 2011-08-13\n")
for extra in ("ravg_map.pdf", "ravg_table.xlsx"):
    with open(os.path.join(dt_dir, "%s_20110813_20120916_%s" % (DT, extra)), "wb") as fh:
        fh.write(b"not read by the tool")

found = BB.find_fires(dated_bundle)
check("dated names: the portal's usual way of reading finds nothing there", found == {}, found)
added = BB.find_dated(dated_bundle, found)
dkey = ("RAVG", DT, "")
dd = found.get(dkey, {"rasters": {}})
check("dated names: the fire is found, with its program from the folders above it and no map ID",
      added == [dkey] and dd.get("dated") is True and not dd.get("older"), added)
check("dated names: the perimeter is the bundle's own, and the assessment is read from its metadata text file",
      os.path.basename(dd.get("perimeter") or "") == os.path.basename(dt + "burn_bndy.shp")
      and dd.get("assessment") == "Initial" and (dd.get("pre"), dd.get("post")) == ("20110813", "20120916"),
      (dd.get("perimeter"), dd.get("assessment"), dd.get("pre"), dd.get("post")))
check("dated names: every raster is named for its product, and the two images for their dates",
      sorted(dd["rasters"]) == ["dndvi", "post_20120916_s4_refl", "pre_20110813_s4_refl", "rdndvi", "rdndvi_ba",
                                "rdndvi_ba4", "rdndvi_ba7", "rdndvi_ba7_unmappable", "rdndvi_cbi4", "rdndvi_cc5"],
      sorted(dd["rasters"]))
check("dated names: the older form's reading then takes nothing, and no folder is left unread",
      BB.find_older(dated_bundle, found) == [] and BB.find_unread(dated_bundle, found) == [],
      BB.find_unread(dated_bundle, found))
check("dated names: with the fire's own folder as the bundle, the program is read from a file's name "
      "(..._ravg_metadata.txt)", BB.find_dated(dt_dir, {}) == [dkey], BB.find_dated(dt_dir, {}))
bare = os.path.join(work, "dated_bare", DT.lower())
os.makedirs(bare)
for fn in os.listdir(dt_dir):
    if "ravg" not in fn.lower():
        shutil.copy2(os.path.join(dt_dir, fn), os.path.join(bare, fn))
check("dated names: with nothing that names a program, a folder with RAVG's products is RAVG's",
      BB.find_dated(os.path.dirname(bare), {}) == [dkey], BB.find_dated(os.path.dirname(bare), {}))
check("dated names: BAER's older form is not taken for it (its files are not named by the fire's ID and two dates)",
      BB.find_dated(old_bundle, {}) == [], BB.find_dated(old_bundle, {}))
single = os.path.join(work, "dated_single")
os.makedirs(os.path.join(single, "baer", OLD.lower()))
write_raster(os.path.join(single, "baer", OLD.lower(), "%s_20110605_barc4.img" % OLD.lower()), BARC4, 32612,
             driver="HFA")
check("dated names: a folder whose files carry the fire's ID and ONE date is left to the older form",
      BB.find_dated(single, {}) == [] and BB.find_older(single, {}) == [("BAER", OLD, "")], BB.find_dated(single, {}))
check("dated names: such files count as a bundle's own when a zip of the same name is unpacked beside them",
      BB._holds_another_bundle(dated_bundle, set()) is True
      and BB._holds_another_bundle(dated_bundle, set(fn.lower() for fn in os.listdir(dt_dir))) is False)
a_ = np.zeros((2, 2), np.uint8)
check("dated names: the four classes of basal area loss are named as the bundle's metadata lists them",
      [(c["value"], c["name"]) for c in BB.classify_product("rdndvi_ba4", a_, None, True, np)[1]]
      == [(1, "0% basal area loss"), (2, ">0% to <25%"), (3, "25% to <75%"), (4, "75% to 100%")],
      BB.classify_product("rdndvi_ba4", a_, None, True, np)[1])
check("dated names: dNDVI and RdNDVI are continuous rasters with names of their own, and the seven classes with "
      "the cells that could not be assessed are the seven classes",
      BB.classify_product("dndvi", a_, None, False, np)[0] == "continuous"
      and BB.classify_product("dndvi", a_, None, False, np)[2].startswith("dNDVI: differenced Normalized Difference")
      and BB.classify_product("rdndvi", a_, None, False, np)[2].startswith("RdNDVI: Relative differenced")
      and BB.classify_product("rdndvi_ba7_unmappable", a_, None, True, np)[1] is B.BA7_CLASSES
      and BB.classify_product("rdndvi_cbi4", a_, None, True, np)[1] is B.CBI4_CLASSES)

gdb9 = arcpy.management.CreateFileGDB(work, "dated.gdb")[0]
p9, s9 = os.path.join(gdb9, "perims"), os.path.join(gdb9, "summary")
m = Msgs()
r9 = BB.run(dated_bundle, gdb9, out_perimeters=p9, out_summary=s9, messages=m)      # (the catalog is not asked)
check("dated names, a run: the summary's map_id is empty, as the perimeters' is (the files give no map ID)",
      {row[0] for row in arcpy.da.SearchCursor(s9, ["map_id"])} == {None},
      sorted({str(row[0]) for row in arcpy.da.SearchCursor(s9, ["map_id"])}))
check("dated names, a run: it says how the files are named, names the fire and its assessment, and says nothing of "
      "an older form, of Imagine files or of BARC",
      m.has("The fire came with files named in an earlier way, by the fire's ID and the dates of its two satellite "
            "images") and m.has("RAVG TEST LAKE 2012 (%s, Initial assessment): dndvi, " % DT)
      and not [x for x in m.lines + m.warnings if "older form" in x or "Imagine" in x or "BARC" in x], m.lines[:4])
check("dated names, a run: the rasters are named for the fire and the product, as any bundle's",
      sorted(os.path.basename(p) for p in r9["rasters"]) == sorted(
          "RAVG_TEST_LAKE_2012_" + x for x in ("dndvi", "post_20120916_s4_refl", "pre_20110813_s4_refl", "rdndvi",
                                                 "rdndvi_ba", "rdndvi_ba4", "rdndvi_ba7", "rdndvi_ba7_unmappable",
                                                 "rdndvi_cbi4", "rdndvi_cc5")), r9["rasters"])
check("dated names, a run: no class raster is 'of a kind this tool does not know'",
      not m.warned("of a kind this tool does not know"), m.warnings)
rows = [x for x in r9["rows"] if x[4] == "rdndvi_ba4"]
check("dated names, a run: the four classes are named and every cell above 0 is counted (30, 40, 30 and 21 of 121): "
      "the program cut the raster to its own perimeter",
      sorted((x[6], x[7], x[8]) for x in rows) == [(1, "0% basal area loss", 30), (2, ">0% to <25%", 40),
                                                    (3, "25% to <75%", 30), (4, "75% to 100%", 21)]
      and all(close(x[11], 100.0 * x[8] / 121.0) for x in rows), [(x[6], x[7], x[8], x[11]) for x in rows])
rows = [x for x in r9["rows"] if x[4] == "rdndvi_ba7_unmappable"]
check("dated names, a run: class 9 of the seven classes is the mask class: named, without a percent, and not in "
      "the total of the others (110 cells)",
      sorted((x[6], x[8]) for x in rows) == sorted(BA7U_COUNTS)
      and [x[7] for x in rows if x[6] == 9] == ["Masked"] and [x[11] for x in rows if x[6] == 9] == [None]
      and all(close(x[11], 100.0 * x[8] / 110.0) for x in rows if x[6] != 9), [(x[6], x[7], x[8], x[11]) for x in rows])
rows = [x for x in r9["rows"] if x[4] in ("dndvi", "rdndvi_ba")]
check("dated names, a run: the continuous rasters are summarized inside the bundle's own perimeter (120 cells)",
      sorted((x[4], x[8]) for x in rows) == [("dndvi", 120), ("rdndvi_ba", 120)]
      and close([x[12] for x in rows if x[4] == "dndvi"][0], RAMP[INSIDE].astype(float).mean())
      and close([x[12] for x in rows if x[4] == "rdndvi_ba"][0], BA_DEC[INSIDE].astype(float).mean()), rows)
got = [row for row in arcpy.da.SearchCursor(p9, ["program", "fire_name", "fire_id", "fire_year", "ignition_date",
                                                 "assessment", "acres", "fire_type", "map_id", "low_t", "SHAPE@"])]
check("dated names, a run: the perimeter is the bundle's own, with what the bundle says of the fire: its name in "
      "capitals as the catalog writes it, the date from the year, month and day, the assessment from the metadata "
      "file, and no map ID, fire type or threshold",
      len(got) == 1 and got[0][:6] == ("RAVG", "TEST LAKE", DT, 2012, "2012-07-30", "Initial")
      and close(got[0][6], 26.69) and got[0][7:10] == (None, None, None)
      and abs(got[0][-1].getArea("GEODESIC", "SQUAREMETERS") - 108000.0) < 216.0, got and got[0][:10])
check("dated names, a run: the perimeters' metadata does not speak of an older form or of the catalog",
      "older form" not in (arcpy.metadata.Metadata(p9).description or "")
      and "fire catalog" not in (arcpy.metadata.Metadata(p9).description or ""))
tab = dict((int(r_[0]), r_[1:]) for r_ in arcpy.da.SearchCursor(
    os.path.join(gdb9, "RAVG_TEST_LAKE_2012_rdndvi_ba4"), ["Value", "Class_Name", "Red", "Green", "Blue", "Count"]))
check("dated names, a run: the raster's attribute table names the four classes, in the colors of the bundle's own "
      "raster",
      tab == {1: ("0% basal area loss", 0, 100, 0, 30), 2: (">0% to <25%", 0, 255, 0, 40),
              3: ("25% to <75%", 255, 255, 0, 30), 4: ("75% to 100%", 255, 0, 0, 21)}, tab)
check("dated names, a run: a raster's description does not say that the bundle came in the older form",
      "older form" not in (arcpy.metadata.Metadata(os.path.join(gdb9, "RAVG_TEST_LAKE_2012_rdndvi_ba4")).description
                           or "x older form"))

# the same fire's folder twice in one bundle
twice_dated = os.path.join(work, "dated_twice")
for sub in ("albers", "utm"):
    shutil.copytree(dt_dir, os.path.join(twice_dated, sub, "ravg", "2012", DT.lower()))
os.remove(os.path.join(twice_dated, "utm", "ravg", "2012", DT.lower(), os.path.basename(dt + "rdndvi_cc5.tif")))
out_twice = os.path.join(work, "dated_twice_out")
os.makedirs(out_twice)
m = Msgs()
r10 = BB.run(twice_dated, out_twice, messages=m)
check("dated names, the fire's folder twice: one of the two is loaded (the one with more files), and the warning "
      "names the other and has no empty map ID in it",
      r10["fires"] == 1 and len(r10["rasters"]) == 10
      and m.warned("RAVG fire %s is in this bundle twice, in folders that hold files of the same names. It was "
                   "loaded from %s. The files in %s were NOT LOADED." % (
                       DT, os.path.join("albers", "ravg", "2012", DT.lower()),
                       os.path.join("utm", "ravg", "2012", DT.lower())))
      and not m.warned("NOT LOADED, because this tool found no raster"), m.warnings)


# ---- an older fire that the catalog lists twice: the run says whose perimeter it took
def catalog_two(program, cancelled=None, with_geometry=True, limit=None, **criteria):
    return [{"type": "Feature",
             "properties": {"event_id": OLD, "incid_name": "WALLOW", "incid_type": "Wildfire", "map_prog": "BAER",
                            "asmt_type": kind_, "map_id": map_id_, "ig_date": "2011-05-29T00:00:00Z",
                            "burnbndac": acres_},
             "geometry": {"type": "Polygon", "coordinates": [ring]}}
            for kind_, map_id_, acres_ in (("Initial", 0, 26.7), ("Extended", 77, 19.0), ("Extended", 77, 19.0))]


B.search = catalog_two
m = Msgs()
try:
    r11 = BB.run(old_bundle, gdb3, out_perimeters=os.path.join(gdb3, "perims3"), messages=m)
finally:
    B.search = no_catalog
got = [row for row in arcpy.da.SearchCursor(os.path.join(gdb3, "perims3"), ["assessment", "map_id", "acres"])]
check("older form, a fire the catalog lists twice: the warning names the assessments (a repeated row once) and "
      "says that the first one's perimeter was taken; and it was",
      m.warned("The fire catalog lists 2 assessments of BAER fire %s (Initial, map ID 0; Extended, map ID 77), and the "
               "files of this bundle do not say which of them they are. The perimeter and what is said of the fire "
               "here are those of the first (Initial, map ID 0)." % OLD) and got == [("Initial", 0, 26.7)],
      (m.warnings, got))
B.search = catalog
m = Msgs()
try:
    BB.run(old_bundle, gdb3, out_perimeters=os.path.join(gdb3, "perims4"), messages=m)
finally:
    B.search = no_catalog
check("older form, a fire the catalog lists once: no such warning", not m.warned("The fire catalog lists"),
      m.warnings)

# ---------------------------------------------------------------------------------------------------------
#  a dNBR of 0 that is a measurement (Jeff, 27 December 2026)
# ---------------------------------------------------------------------------------------------------------
# MTBS's dNBR files mostly declare 0 as "no data", and 0 is the fill around the image; but a dNBR of exactly 0
# is also a measurement (no change). Where the class raster of the same fire, on the same cells, holds a class
# that is not its mask, the cell of 0 is a value; everywhere else it is without data, as the file declares.
zero_src = os.path.join(work, "zero_src")
ZF, NC = "AZ3500011100020200601", "AZ3600011200020200701"
ZD = (RAMP + 1).astype(np.int16)                # no cell of 0 of its own
ZD[0, :] = ZD[:, 0] = 0                         # the fill around the image
ZD[4, 5] = ZD[6, 7] = 0                         # no change, where the class raster says Unburned to Low (class 1)
ZD[12, 10] = 0                                  # in the class raster's mask class (6)
ZD[1, 10] = 0                                   # outside the fire, where the class raster holds nothing
ZD[5, 9] = -32768                               # another fill value, at a cell the class raster gives class 1
for fire_, name_, with_classes in ((ZF, "NOCHANGE", True), (NC, "NOCLASSES", False)):
    d_ = os.path.join(zero_src, "mtbs", fire_.lower())
    os.makedirs(d_)
    stem_ = os.path.join(d_, "mtbs_%s_7001_20200501_20210601_" % fire_.lower())
    write_raster(stem_ + "dnbr.tif", ZD, 26912, nodata=0)
    if with_classes:
        write_raster(stem_ + "dnbr6.tif", classes_inside(DNBR6_COUNTS, 0), 26912, colors=True)
    write_perimeter(stem_ + "burn_bndy.shp", 26912, {
        "Event_ID": fire_, "Incid_Name": name_, "Incid_Type": "Wildfire", "Map_ID": 7001, "Map_Prog": "MTBS",
        "Asmnt_Type": "Extended", "BurnBndAc": 26.7, "Ig_Date": datetime.datetime(2020, 6, 1)})
gdbz = arcpy.management.CreateFileGDB(work, "zeros.gdb")[0]
sumz = os.path.join(gdbz, "summary_z")
mz = Msgs()
BB.run(zero_src, gdbz, out_summary=sumz, messages=mz)


def _empty_z(name):
    p_ = os.path.join(gdbz, name)
    return arcpy.RasterToNumPyArray(p_, nodata_to_value=77) != arcpy.RasterToNumPyArray(p_, nodata_to_value=78)


def _row_z(fire_name):
    flds = [f[0] for f in BB.SUMMARY_FIELDS]
    got = [dict(zip(flds, row)) for row in arcpy.da.SearchCursor(sumz, flds)
           if row[flds.index("product")] == "dnbr" and row[flds.index("fire_name")] == fire_name]
    return got[0] if len(got) == 1 else {}


kept_z = np.zeros(ZD.shape, bool)
kept_z[4, 5] = kept_z[6, 7] = True
want_empty = ((ZD == 0) & ~kept_z) | (ZD == -32768)
got_z = arcpy.RasterToNumPyArray(os.path.join(gdbz, "MTBS_NOCHANGE_2020_dnbr"), nodata_to_value=-32768)
check("a dNBR of 0: where the class raster of the same fire holds a class that is not its mask, the cell of 0 is "
      "a value in the copy; the fill around the image, a 0 in the mask class, a 0 where the class raster holds "
      "nothing and a cell of another fill value are without data",
      np.array_equal(_empty_z("MTBS_NOCHANGE_2020_dnbr"), want_empty) and got_z[4, 5] == 0 and got_z[6, 7] == 0
      and np.array_equal(got_z[~want_empty], ZD[~want_empty]), int(_empty_z("MTBS_NOCHANGE_2020_dnbr").sum()))
in_z = ZD[INSIDE & ~want_empty].astype(float)
rz = _row_z("NOCHANGE")
check("a dNBR of 0: the summary counts those cells (118 of the 120 cells of the burned area, two of them 0)",
      rz.get("cells") == 118 == in_z.size and rz.get("minimum") == 0.0 and close(rz.get("mean"), in_z.mean())
      and close(rz.get("std_dev"), in_z.std()), rz)
check("a dNBR of 0: the run says how many cells, in which raster, and why",
      mz.has("In 1 dNBR raster (MTBS_NOCHANGE_2020_dnbr), 2 cells of 0 are kept as values.")
      and mz.has("the class raster of the same fire holds a severity class")
      and mz.has("The copy declares -32768 as its \"no data\" value in place of 0"), mz.lines)
no_z = ZD[INSIDE & (ZD != 0) & (ZD != -32768)].astype(float)
rn = _row_z("NOCLASSES")
check("a dNBR of 0 in a fire with no class raster: every cell of 0 is without data, as the file declares, and "
      "nothing is said of that raster",
      np.array_equal(_empty_z("MTBS_NOCLASSES_2020_dnbr"), (ZD == 0) | (ZD == -32768))
      and rn.get("cells") == 116 == no_z.size and close(rn.get("mean"), no_z.mean())
      and not mz.has("MTBS_NOCLASSES_2020_dnbr), "), (rn, mz.lines))
check("a dNBR of 0: the words for one cell and for several rasters; no words when none was kept",
      BB.zeros_kept_words([]) is None
      and BB.zeros_kept_words([("a", 1)]).startswith("In 1 dNBR raster (a), 1 cell of 0 is kept as a value.")
      and "at that cell" in BB.zeros_kept_words([("a", 1)])
      and BB.zeros_kept_words([("a", 3), ("b", 4)]).startswith("In 2 dNBR rasters (a; b), 7 cells of 0 are kept as "
                                                              "values.")
      and "The copies declare -32768 as their" in BB.zeros_kept_words([("a", 3), ("b", 4)]),
      BB.zeros_kept_words([("a", 1)]))
other_grid = np.zeros((ROWS, COLS), np.int16)
check("a dNBR of 0: it cannot be told for a product with no class raster beside it",
      BB.measured_zeros({"rdnbr": "x.tif"}, "rdnbr", "x.tif", other_grid, np) is None
      and BB.measured_zeros({"dnbr": "x.tif"}, "dnbr", "x.tif", other_grid, np) is None
      and BB.measured_zeros({"dnbr": "x.tif", "dnbr6": "no_such_file.tif"}, "dnbr", "x.tif", other_grid, np) is None)

# ---- the mask_area shapefiles that the portal sends with some fires (Jeff's run of 27 December 2026: four
#      of them were reported as "NOT LOADED", among the files the tool could not read; "Is this a bug?")
masked = os.path.join(work, "masked")
mk_dir = os.path.join(masked, "mtbs", MT.lower())
shutil.copytree(mt_dir, mk_dir)
mk = "mtbs_%s_10016328_20190705_20200707_" % MT.lower()
write_perimeter(os.path.join(mk_dir, mk + "mask_area.shp"), 26912, {"Event_ID": MT, "Incid_Name": "WOODBURY",
                                                                     "Map_ID": 10016328})
gdb_mk = arcpy.management.CreateFileGDB(work, "masked.gdb")[0]
mm = Msgs()
r_mk = BB.run(masked, gdb_mk, messages=mm)
check("a mask_area shapefile: the run says in plain words what the file is and that it was not loaded, names it and "
      "the folder, and does NOT warn of it as a file it could not read; the fire's rasters are loaded as before",
      mm.has("1 mask_area shapefile of the bundle was not loaded: " + os.path.join("mtbs", MT.lower(), mk + "mask_area.shp") + ".")
      and mm.has("hold as their mask class") and mm.has("add it to a map yourself from " + masked + ".")
      and not mm.warned("NOT LOADED") and not any("mask_area" in w for w in mm.warnings)
      and len(r_mk["rasters"]) == 5, (mm.lines, mm.warnings, len(r_mk["rasters"])))
write_perimeter(os.path.join(mk_dir, mk + "other_part.shp"), 26912, {"Event_ID": MT, "Incid_Name": "WOODBURY",
                                                                      "Map_ID": 10016328})
mm = Msgs()
BB.run(masked, gdb_mk, messages=mm)
check("a shapefile of a kind the tool does not know, beside a mask_area file: it alone is warned of as NOT LOADED",
      mm.warned("1 raster or shapefile beside the files that were read was NOT LOADED: "
                + os.path.join("mtbs", MT.lower(), mk + "other_part.shp") + ".")
      and not any("mask_area" in w for w in mm.warnings)
      and mm.has("1 mask_area shapefile of the bundle was not loaded"), (mm.lines, mm.warnings))
check("the words for several mask_area files, and for more than twelve",
      BB.mask_words(["a_mask_area.shp", "b_mask_area.shp"], "D:\\x").startswith(
          "2 mask_area shapefiles of the bundle were not loaded: a_mask_area.shp; b_mask_area.shp. ")
      and "add them to a map yourself from D:\\x." in BB.mask_words(["a_mask_area.shp", "b_mask_area.shp"], "D:\\x")
      and " and 3 more. " in BB.mask_words(["f%d_mask_area.shp" % i for i in range(15)], "D:\\x"),
      BB.mask_words(["a_mask_area.shp", "b_mask_area.shp"], "D:\\x"))

print("\n%d passed, %d failed%s" % (passed, failed, " (and %d known faults not yet fixed)" % known if known else ""))
B.search = REAL_SEARCH
arcpy.management.ClearWorkspaceCache()
if os.environ.get("KEEP_TEST_DATA"):
    print("kept:", work)
else:
    shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
