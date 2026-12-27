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

"""MTBS, RAVG and BAER Burn Severity (burn_severity.py): the fire catalog,
the classified rasters of the image services, and the request for data
bundles. Nothing here touches the Burn Severity Portal, the U.S. Geological
Survey's or the Forest Service's servers, or the internet: a stand-in
service on this computer answers in their forms, and a guard stops any
attempt to reach another computer. The stand-in's rasters are made here,
with a class for every cell that depends only on where the cell is, and the
fires' perimeters run through the middles of cells, so which cells belong to
a fire, and the true area of each class, are worked out here beforehand.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" burn_severity_test.py
"""
import datetime
import json
import math
import os
import re
import shutil
import sys
import tempfile
import urllib.parse

import numpy as np
from osgeo import gdal, osr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
import arcpy  # noqa: E402
import burn_severity as B  # noqa: E402
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

gdal.UseExceptions()
guard = no_internet()                    # from here on, nothing may reach another computer
passed = failed = known = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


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


def error_of(fn):
    try:
        fn()
        return None
    except BaseException as e:                                        # noqa: BLE001
        return e


def refused(name, fn, has):
    e = error_of(fn)
    check(name, isinstance(e, B.FireError) and has in str(e), "%s: %s" % (type(e).__name__, e))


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


class Clock:
    def __init__(self):
        self.now, self.slept = 7000.0, []

    def time(self):
        self.now += 0.001
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(float(seconds), 3))
        self.now += float(seconds)


EMAIL = "your_address@your_location.com"
R = 6378137.0
CELL = 30.0


def unmerc(x, y):
    return math.degrees(x / R), math.degrees(2.0 * math.atan(math.exp(y / R)) - math.pi / 2.0)


def class_at(col, row):
    """The class of the stand-in's cell (col, row): 1 to 4, in stripes four cells wide. It depends only on
    where the cell is, never on what was asked for."""
    return 1 + (col // 4) % 4


# a fire whose perimeter is a rectangle through the middles of cells: 31 columns by 21 rows of cells touch it
CX, CY = int(math.radians(-111.0) * R // CELL), int(math.log(math.tan(math.pi / 4 + math.radians(33.5) / 2)) * R // CELL)
COLS = range(CX + 10, CX + 41)
ROWS = range(CY + 5, CY + 26)


def ring_of(c0, c1, r0, r1):
    """A rectangle from the middle of cell column c0 to the middle of column c1 (and rows likewise), as
    longitude and latitude."""
    corners = [((c0 + 0.5) * CELL, (r0 + 0.5) * CELL), ((c0 + 0.5) * CELL, (r1 + 0.5) * CELL),
               ((c1 + 0.5) * CELL, (r1 + 0.5) * CELL), ((c1 + 0.5) * CELL, (r0 + 0.5) * CELL)]
    pts = [list(unmerc(x, y)) for x, y in corners]
    return pts + [pts[0]]


E2 = 0.00669437999014             # WGS 84: the square of the ellipsoid's first eccentricity


def true_areas(cols, rows, known=(1, 2, 3, 4, 5, 6), sphere=False):
    """{class: square meters on the ground} for a block of cells. On a sphere a Web Mercator cell at
    latitude phi would cover its map area times the square of the cosine of phi. On the WGS 84 ellipsoid,
    which is the ground, it covers that times (1 - e2) / (1 - e2 sin2 phi) squared: east to west a degree
    is N cos phi and north to south it is M, where N and M are the ellipsoid's two radii of curvature."""
    out = {}
    for r in rows:
        lat = 2.0 * math.atan(math.exp((r + 0.5) * CELL / R)) - math.pi / 2.0
        on_ground = CELL * CELL * math.cos(lat) ** 2
        if not sphere:
            on_ground *= (1.0 - E2) / (1.0 - E2 * math.sin(lat) ** 2) ** 2
        for c in cols:
            v = class_at(c, r)
            if v in known:
                out[v] = out.get(v, 0.0) + on_ground
    return out


def fire(n, name="WOODBURY", event="AZ3525811164320190721", year=2019, cols=(CX + 10, CX + 40), rows=(CY + 5, CY + 25), **over):
    p = {"id": n, "event_id": event, "incid_name": name, "incid_type": "Wildfire", "map_id": 10016000 + n, "map_prog": "MTBS",
         "asmt_type": "Extended", "burnbndac": 1000.5, "burnbndlat": "33.5", "burnbndlon": "-111.0",
         "ig_date": "%d-06-08T00:00:00Z" % year, "postfire_date": "%d-07-07" % (year + 1), "dnbr_offst": -12, "dnbr_stddv": 9,
         "incgreen_t": -9999, "low_t": 70, "mod_t": 520, "high_t": 280, "comment": None, "irwinid": "ABC-123",
         "nonstandard": False}
    p.update(over)
    return {"type": "Feature", "id": "fire_polygons.%d" % n, "properties": p,
            "geometry": {"type": "Polygon", "coordinates": [ring_of(cols[0], cols[1], rows[0], rows[1])]}}


N_TIF = [0]


def tiff(x0, y0, x1, y1, empty=False, only_cols=None):
    """A GeoTIFF of the stand-in's classes for a rectangle of Web Mercator, as bytes."""
    w, h = int(round((x1 - x0) / CELL)), int(round((y1 - y0) / CELL))
    N_TIF[0] += 1
    path = "/vsimem/stand_in_%d.tif" % N_TIF[0]
    ds = gdal.GetDriverByName("GTiff").Create(path, w, h, 1, gdal.GDT_Byte)
    ds.SetGeoTransform((x0, CELL, 0.0, y1, 0.0, -CELL))
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(3857)
    ds.SetProjection(sr.ExportToWkt())
    c0, r_top = int(round(x0 / CELL)), int(round(y1 / CELL)) - 1
    a = np.zeros((h, w), np.uint8)
    if not empty:
        for j in range(w):
            if only_cols is None or (c0 + j) in only_cols:
                a[:, j] = class_at(c0 + j, 0)
    ds.GetRasterBand(1).WriteArray(a)
    ds = None
    f = gdal.VSIFOpenL(path, "rb")
    gdal.VSIFSeekL(f, 0, 2)
    size = gdal.VSIFTellL(f)
    gdal.VSIFSeekL(f, 0, 0)
    data = bytes(gdal.VSIFReadL(1, size, f))
    gdal.VSIFCloseL(f)
    gdal.Unlink(path)
    return data


class FakePortal:
    """The catalog (a WFS), the U.S. Geological Survey's map server (a WCS), the Forest Service's image services
    and the portal's bundle queue."""

    def __init__(self, web):
        self.web = web
        self.fires = []
        self.wcs = "ok"                  # ok | none | error | page
        self.image = "ok"                # ok | empty | error | refusal | partial
        self.queue = {"success": True, "message": "Your request has been successfully submitted."}
        self.queued = []
        self.near = []                   # fires that only a search by rectangle finds: a fire's neighbours
        self.near_fails = False          # ... or the catalog fails when it is asked for them
        self.boxes = []                  # the rectangles the raster services were asked for (Web Mercator)
        web.answer("/geoserver/wfs", handler=self.wfs)
        web.answer("/geoserver/wcs", handler=self.coverage)
        web.answer("/images/", handler=self.export)
        web.answer("/queue", handler=self.enqueue, method="POST")

    def match(self, q):
        cql = q.one("cql_filter") or ""
        out = list(self.fires)
        m = re.search(r"event_id IN \(([^)]*)\)", cql)
        if m:
            ids = set(x.strip().strip("'") for x in m.group(1).split(","))
            out = [f for f in out if f["properties"]["event_id"] in ids]
        if "BBOX(" in cql:
            out = out + list(self.near)
        return out

    def wfs(self, q):
        if self.near_fails and "BBOX(" in (q.one("cql_filter") or ""):
            return 500, {}, "Internal error"
        hits = self.match(q)
        if q.one("resultType") == "hits":
            return 200, {"Content-Type": "text/xml"}, '<wfs:FeatureCollection numberMatched="%d" numberReturned="0"/>' % len(hits)
        start, count = int(q.one("startIndex") or 0), int(q.one("count") or 500)
        return {"type": "FeatureCollection", "features": hits[start:start + count]}

    def coverage(self, q):
        if self.wcs == "none":
            return 404, {"Content-Type": "application/xml"}, '<ows:ExceptionReport><ows:Exception exceptionCode="NoSuchCoverage"/></ows:ExceptionReport>'
        if self.wcs == "error":
            return 500, {}, "Internal error"
        if self.wcs == "page":
            return 200, {"Content-Type": "image/tiff"}, "<html><body>Service is restarting</body></html>"
        xs = re.search(r"X\(([-\d.]+),([-\d.]+)\)", q.query_text.replace("%28", "(").replace("%29", ")").replace("%2C", ","))
        ys = re.search(r"Y\(([-\d.]+),([-\d.]+)\)", q.query_text.replace("%28", "(").replace("%29", ")").replace("%2C", ","))
        self.boxes.append((float(xs.group(1)), float(ys.group(1)), float(xs.group(2)), float(ys.group(2))))
        return 200, {"Content-Type": "image/tiff"}, tiff(float(xs.group(1)), float(ys.group(1)), float(xs.group(2)), float(ys.group(2)))

    def export(self, q):
        if self.image == "error":
            return 500, {}, "Internal error"
        if self.image == "refusal":      # the image services answer some failures with 200 and a message
            return 200, {"Content-Type": "image/tiff"}, json.dumps({"error": {"code": 400, "message": "Invalid or missing input parameters."}})
        x0, y0, x1, y1 = [float(v) for v in q.one("bbox").split(",")]
        self.boxes.append((x0, y0, x1, y1))
        return 200, {"Content-Type": "image/tiff"}, tiff(x0, y0, x1, y1, empty=self.image == "empty",
                                                         only_cols=range(CX + 10, CX + 14) if self.image == "partial" else None)

    def enqueue(self, q):
        self.queued.append(q)
        return self.queue


work = tempfile.mkdtemp(prefix="burn_test_")
arcpy.env.overwriteOutput = True
gdb = arcpy.management.CreateFileGDB(work, "t.gdb")[0]
web = StandIn()
clock = Clock()


def fresh():
    web.forget()
    del clock.slept[:]
    B._last[0] = 0.0
    return FakePortal(web)


point = pointed(B, GEOSERVER=web.url + "geoserver/", IMAGERY=web.url + "images/", QUEUE=web.url + "queue", time=clock)
point.__enter__()

# =========================================================================================================
#  1. small pieces
# =========================================================================================================
check("the catalog's filter: the program alone", B.catalog_filter("MTBS") == "map_prog='MTBS'")
check("the catalog's filter: names (either of two), years, a rectangle and fire IDs, with an apostrophe made safe",
      B.catalog_filter("BAER", name="wood; O'Neil", year_from=2019, year_to=2020, box=(-112.0, 33.0, -111.0, 34.5),
                       fire_ids=["AZ1", "AZ2"])
      == "map_prog='BAER' AND event_id IN ('AZ1', 'AZ2') AND (incid_name ILIKE '%wood%' OR incid_name ILIKE '%O''Neil%') "
         "AND ig_date >= '2019-01-01' AND ig_date <= '2020-12-31' AND BBOX(geom,-112.000000,33.000000,-111.000000,34.500000,'EPSG:4326')",
      B.catalog_filter("BAER", name="wood; O'Neil", year_from=2019, year_to=2020, box=(-112.0, 33.0, -111.0, 34.5), fire_ids=["AZ1", "AZ2"]))
check("fire IDs: a fire, or one assessment of a fire (ID:map ID); a fire named both ways has all its assessments",
      B.split_fire_ids("az1; AZ2:100; AZ2:200\nAZ3; AZ3:5") == (["AZ1", "AZ2", "AZ3"], {"AZ2": {100, 200}}), B.split_fire_ids("az1; AZ2:100; AZ2:200\nAZ3; AZ3:5"))
refused("fire IDs: a map ID that is not a number", lambda: B.split_fire_ids("AZ1:abc"), 'The fire ID entry "AZ1:abc" could not be read.')
check("a long list of fire IDs is asked for 100 at a time",
      [len(b["fire_ids"]) for b in B._id_batches({"fire_ids": ["F%d" % i for i in range(250)]})] == [100, 100, 50]
      and B._id_batches({"name": "x"}) == [{"name": "x", "fire_ids": None}])
f0 = fire(1)
check("a fire's year, rectangle and region", B.year_of(f0) == 2019 and B.region_of(f0) == "CONUS"
      and B.region_of(fire(2, burnbndlat="64.0", burnbndlon="-150.0")) == "AK" and B.region_of(fire(3, burnbndlat="20.0", burnbndlon="-156.0")) == "HI"
      and B.region_of(fire(4, burnbndlat="18.2", burnbndlon="-66.5")) == "PR" and abs(B.box_of(f0)[0] - unmerc((CX + 10.5) * CELL, 0)[0]) < 1e-9)
lon0, lat0 = unmerc((CX + 10.5) * CELL, (CY + 5.5) * CELL)
check("longitude and latitude to Web Mercator and back", abs(B.merc(lon0, lat0)[0] - (CX + 10.5) * CELL) < 1e-6
      and abs(B.merc(lon0, lat0)[1] - (CY + 5.5) * CELL) < 1e-6)
# the fire is 30 cells by 20 cells of 30 m on the map; on the ground each is smaller by the cosine of the latitude
lat_mid = math.radians(unmerc(0, (CY + 15.5) * CELL)[1])
# (the engine measures a perimeter on a sphere, "good to a fraction of a percent": it is used only to tell whether
# a raster covers its fire)
check("a perimeter's area: its map area times the square of the cosine of its latitude (to 0.5 percent)",
      abs(B.area_of(f0) - 30 * 20 * 900.0 * math.cos(lat_mid) ** 2) < 0.005 * B.area_of(f0), (B.area_of(f0), 30 * 20 * 900.0 * math.cos(lat_mid) ** 2))
check("a request's rectangle is grown to whole cells, with one cell to spare", B._snap((100.0, 200.0, 310.0, 400.0)) == (60.0, 150.0, 360.0, 450.0))
check("what is a TIFF and what is not", B._is_tiff(tiff(0, 0, 60, 60)) and not B._is_tiff(b"<html>") and not B._is_tiff(b'{"error":1}'))
check("what a service said in place of a raster, in a line",
      B._refusal(b'{"error": {"code": 400, "message": "Invalid size"}}') == "Invalid size (code 400)"
      and B._refusal(b"<html><body><h1>Bad  Gateway</h1></body></html>") == "Bad Gateway" and B._refusal(b"") == "nothing")
check("names made safe for a dataset", (B.safe_name("MTBS_O'Neil / East_2019_severity"), B.safe_name("2019 fire"), B.safe_name("x" * 80, 20))
      == ("MTBS_O_Neil_East_2019_severity", "fire_2019_fire", "x" * 20))
check("whole paths joined, as many as fit; never a cut path",
      B.join_paths(["C:\\a\\one", "C:\\a\\two", "C:\\a\\three"], 22) == "C:\\a\\one; C:\\a\\two" and B.join_paths(["x" * 30], 20) == "")
check("an email address is told from what is not one", B.valid_email(EMAIL) and not B.valid_email("maria at home") and not B.valid_email(""))
check("each program's class raster products",
      list(B.PROGRAMS["MTBS"]["products"]) == [B.PRODUCT_MTBS] and list(B.PROGRAMS["RAVG"]["products"]) == [B.PRODUCT_BA7, B.PRODUCT_CC5, B.PRODUCT_CBI4]
      and list(B.PROGRAMS["BAER"]["products"]) == [B.PRODUCT_SBS])

# =========================================================================================================
#  2. talking to the services
# =========================================================================================================
portal = fresh()
web.answer("/geoserver/ping", body="pong")
with pointed(B, PAUSE=0.5):
    for _ in range(3):
        B._read(web.url + "geoserver/ping")
a = web.asked("/geoserver/ping")
check("requests say who is asking, and are half a second apart", len(a) == 3 and all(x.headers.get("user-agent") == B.USER_AGENT for x in a)
      and len(clock.slept) == 2 and all(0.45 <= s <= 0.5 for s in clock.slept) and "@" not in B.USER_AGENT, clock.slept)
with pointed(B, PAUSE=0.0):
    web.forget()
    del clock.slept[:]
    web.answer("/geoserver/busy", status=503, body="busy", times=2)
    web.answer("/geoserver/busy", body="ok")
    check("busy twice, then an answer: asked three times, after waits of 2 and 5 seconds",
          B._read(web.url + "geoserver/busy")[0] == b"ok" and len(web.asked("/geoserver/busy")) == 3 and clock.slept == [2.0, 5.0], clock.slept)
    for status, again in ((429, 1), (408, 3), (400, 1), (404, 1), (403, 1)):
        web.forget()
        web.answer("/geoserver/no", status=status, body="the reason given")
        e = error_of(lambda: B._read(web.url + "geoserver/no"))
        check("status %d: %s, and the service's own words are kept" % (status, "asked again" if again > 1 else "reported at once"),
              isinstance(e, B.FireError) and e.status == status and "the reason given" in e.detail and len(web.asked("/geoserver/no")) == again,
              (repr(e), len(web.asked("/geoserver/no"))))
    web.forget()
    web.fail("/geoserver/cut", "cut", body=b"x" * 5000)
    e = error_of(lambda: B._read(web.url + "geoserver/cut"))
    check("an answer cut off part way is never taken as whole: it is asked for again, then reported as cut off",
          isinstance(e, B.FireError) and "stopped answering part way" in str(e) and len(web.asked("/geoserver/cut")) == 3, repr(e))
    web.forget()
    # (the standing rule asks for both forms of a cut answer; this suite had the first alone: tracker entry 113)
    web.fail("/geoserver/cutstream", "cut stream", body=b"x" * 5000)
    e = error_of(lambda: B._read(web.url + "geoserver/cutstream"))
    check("an answer sent in pieces with no length promised, and cut off: never taken as whole",
          isinstance(e, B.FireError), repr(e))
    web.forget()
    web.fail("/geoserver/gone", "refuse")
    e = error_of(lambda: B._read(web.url + "geoserver/gone"))
    check("a connection that is dropped: reported in words, not as a crash", isinstance(e, B.FireError)
          and ("could not be reached" in str(e) or "stopped answering" in str(e)), repr(e))

# =========================================================================================================
#  3. the catalog
# =========================================================================================================
B.PAUSE = 0.0
portal = fresh()
portal.fires = [fire(i, name="FIRE %d" % i, event="AZ%017d" % i) for i in range(1200)]
check("counting: the catalog is asked for the number alone", B.count("MTBS", name="fire") == 1200
      and web.asked("/geoserver/wfs")[0].one("resultType") == "hits" and web.asked("/geoserver/wfs")[0].one("typeNames") == B.CATALOG)
web.forget()
portal = FakePortal(web)
portal.fires = [fire(i, name="FIRE %d" % i, event="AZ%017d" % i) for i in range(1200)]
found = B.search("MTBS", name="fire", year_from=2019)
reqs = web.asked("/geoserver/wfs")
check("searching: 1,200 fires come in three requests of 500, in order, none lost or repeated",
      len(found) == 1200 and [(r.one("count"), r.one("startIndex")) for r in reqs] == [("500", "0"), ("500", "500"), ("500", "1000")]
      and [f["properties"]["id"] for f in found] == list(range(1200)), [(r.one("count"), r.one("startIndex")) for r in reqs])
check("searching: longitude and latitude, oldest first, with the filter",
      reqs[0].one("srsName") == "EPSG:4326" and reqs[0].one("sortBy") == "ig_date,id" and reqs[0].one("outputFormat") == "application/json"
      and reqs[0].one("cql_filter") == "map_prog='MTBS' AND (incid_name ILIKE '%fire%') AND ig_date >= '2019-01-01'", reqs[0].query)
# ---- text a user typed is only ever text (Jeff, 26 December 2026)
check("a typed name: its quotation marks cannot end the quotation and add words to the filter",
      B.catalog_filter("MTBS", name="x' OR '1'='1") == "map_prog='MTBS' AND (incid_name ILIKE '%x'' OR ''1''=''1%')",
      B.catalog_filter("MTBS", name="x' OR '1'='1"))
check("a typed name: %, _ and a backslash are never sent as typed (each goes as the tool's own \"any one character\")",
      B.catalog_filter("MTBS", name="50% left; a\\b_c")
      == "map_prog='MTBS' AND (incid_name ILIKE '%50_ left%' OR incid_name ILIKE '%a_b_c%')",
      B.catalog_filter("MTBS", name="50% left; a\\b_c"))
for bad_name in ("%", "_", "\\", "%a", "_ %"):
    e = error_of(lambda: B.catalog_filter("MTBS", name=bad_name))
    check("a typed name of such characters with fewer than two others (%r) is refused: it would ask for every fire" % bad_name,
          isinstance(e, B.FireError) and "not wildcards" in str(e), repr(e))
check("a typed name with two other characters beside such a character is taken",
      "ILIKE '%ab_%'" in B.catalog_filter("MTBS", name="ab%"), B.catalog_filter("MTBS", name="ab%"))
check("a fire's name against the typed text: as typed, capitals or not; any of several names; no name at all",
      B.name_matches("MUSEUM", "museum") and not B.name_matches("MUSEUM", "M_SEUM") and B.name_matches("M_SEUM 2", "m_seum")
      and B.name_matches("WOOD", "x_y; woo") and B.name_matches("ANY", None) and B.name_matches("ANY", " ; ")
      and not B.name_matches("100 PERCENT", "100%") and B.name_matches("100% CONTAINED", "100%"))
web.forget()
portal = FakePortal(web)
three = [fire(0, name="MUSEUM", event="AZ%017d" % 0), fire(1, name="M_SEUM", event="AZ%017d" % 1),
         fire(2, name="MXSEUM", event="AZ%017d" % 2)]
portal.fires = three
found = B.search("MTBS", name="m_seum")
check("searching with a _ in the name: of the fires the catalog sends, only the one that holds the typed text is kept",
      [f["properties"]["incid_name"] for f in found] == ["M_SEUM"], [f["properties"]["incid_name"] for f in found])
web.forget()
portal = FakePortal(web)
portal.fires = three
check("counting with a _ in the name: the fires kept are counted, not the catalog's own number",
      B.count("MTBS", name="m_seum") == 1 and all(r.one("resultType") != "hits" for r in web.asked("/geoserver/wfs")),
      [r.one("resultType") for r in web.asked("/geoserver/wfs")])
web.forget()
portal = FakePortal(web)
portal.fires = three
check("searching with a plain name: the catalog's answer is taken whole, as before",
      len(B.search("MTBS", name="museum")) == 3)
web.forget()
portal = FakePortal(web)
portal.fires = [fire(i, name="FIRE %d" % i, event="AZ%017d" % i, year=2021 - (i % 3)) for i in range(250)]
found = B.search("MTBS", fire_ids=["AZ%017d" % i for i in range(250)])
check("searching by 250 fire IDs: three requests, and the fires are still oldest first",
      len(found) == 250 and len(web.asked("/geoserver/wfs")) == 3 and [B.year_of(f) for f in found] == sorted(B.year_of(f) for f in found),
      (len(found), len(web.asked("/geoserver/wfs"))))
check("searching: at most the number asked for", len(B.search("MTBS", limit=7, name="fire")) == 7)
e = error_of(lambda: B.search("MTBS", cancelled=lambda: True, name="x"))
check("searching: cancelled before the first request", isinstance(e, B.Cancelled), repr(e))
web.forget()
web.answer("/geoserver/wfs", body="<html>maintenance</html>")
refused("a catalog that answers with a web page", lambda: B.search("MTBS", name="x"), "The fire catalog did not answer as expected.")
refused("and a count that is not a count", lambda: B.count("MTBS", name="x"), "The fire catalog did not answer as expected.")

# =========================================================================================================
#  4. a class raster for one fire
# =========================================================================================================
portal = fresh()
raw = os.path.join(work, "raw.tif")
ok = B.fetch_classes(f0, ("wcs", None), raw)
q = web.asked("/geoserver/wcs")[0]
text = urllib.parse.unquote(q.query_text)
check("MTBS, first source: the Survey's map server is asked for the fire's region and year, in whole cells around the fire",
      ok is True and "coverageId=mtbs__mtbs_CONUS_2019" in text
      and "subset=X(%.1f,%.1f)" % ((CX + 9) * CELL, (CX + 42) * CELL) in text and "subset=Y(%.1f,%.1f)" % ((CY + 4) * CELL, (CY + 27) * CELL) in text, text)
cut = os.path.join(work, "cut.tif")
areas = B.cut_to_fire(raw, f0, cut, B.MTBS_CLASSES)
want = true_areas(COLS, ROWS)
check("cut to the fire: the classes found are those of the cells the perimeter touches", sorted(areas) == sorted(want), (sorted(areas), sorted(want)))
check("cut to the fire: each class's TRUE area on the ground, row by row (to a millionth)",
      all(abs(areas[v] - want[v]) < 1e-6 * want[v] for v in want), dict((v, (areas[v], want[v])) for v in want))
# A second measure, which shares nothing with the engine's arithmetic: the block of 31 by 21 cells as a polygon,
# measured on the ellipsoid by ArcGIS. (Until 2026-11-23 the engine's areas were on a sphere, cell size times the
# cosine of the latitude, squared, which is 0.26 percent more than the ground at 33.5 N. This check found it.)
edges = [unmerc((CX + 10) * CELL, (CY + 5) * CELL), unmerc((CX + 10) * CELL, (CY + 26) * CELL),
         unmerc((CX + 41) * CELL, (CY + 26) * CELL), unmerc((CX + 41) * CELL, (CY + 5) * CELL)]
on_ellipsoid = arcpy.Polygon(arcpy.Array([arcpy.Point(x, y) for x, y in edges + edges[:1]]),
                             arcpy.SpatialReference(4326)).getArea("GEODESIC", "SQUAREMETERS")
check("cut to the fire: the areas called TRUE are the ground's own (within 0.01 percent of ArcGIS's measure on the ellipsoid)",
      abs(sum(areas.values()) - on_ellipsoid) < 1e-4 * on_ellipsoid,
      "they differ by %.3f percent (%.1f against %.1f sq m)" % (
          100.0 * (sum(areas.values()) / on_ellipsoid - 1.0), sum(areas.values()), on_ellipsoid))
on_sphere = sum(true_areas(COLS, ROWS, sphere=True).values())
check("for the record: on a sphere the same cells would measure 0.26 percent more, 26 times what the check above allows",
      0.0025 < on_sphere / on_ellipsoid - 1.0 < 0.0027, on_sphere / on_ellipsoid - 1.0)
check("cut to the fire: that is about 70 percent of the area counted in map cells, at this latitude",
      0.69 < sum(areas.values()) / (31 * 21 * 900.0) < 0.70, sum(areas.values()) / (31 * 21 * 900.0))
ds = gdal.Open(cut)
arr = ds.GetRasterBand(1).ReadAsArray()
gt = ds.GetGeoTransform()
nodata, has_colors = ds.GetRasterBand(1).GetNoDataValue(), ds.GetRasterBand(1).GetColorTable() is not None
ds = None
c0, r_top = int(round(gt[0] / CELL)), int(round(gt[3] / CELL)) - 1
inside = np.array([[(c0 + j) in COLS and (r_top - i) in ROWS for j in range(arr.shape[1])] for i in range(arr.shape[0])])
expect = np.array([[class_at(c0 + j, r_top - i) for j in range(arr.shape[1])] for i in range(arr.shape[0])])
check("cut to the fire: every cell the perimeter touches keeps its class, every other cell is 0, which is 'no data'",
      np.array_equal(arr[inside], expect[inside]) and not arr[~inside].any() and nodata == 0 and int(inside.sum()) == 31 * 21,
      (int((arr[inside] != expect[inside]).sum()), int(arr[~inside].astype(bool).sum())))
check("cut to the fire: no color table is written (it would give ArcGIS Pro 250 black boxes without names)", not has_colors)
areas5 = B.cut_to_fire(raw, f0, os.path.join(work, "cut5.tif"), [c for c in B.MTBS_CLASSES if c["value"] in (1, 2)])
check("cut to the fire: values that are not classes of the product are left out", sorted(areas5) == [1, 2], sorted(areas5))
portal.wcs = "none"
check("MTBS, first source has no raster for the year: that is 'none here', not a failure", B.fetch_classes(f0, ("wcs", None), raw) is False)
ok = B.fetch_classes(f0, ("wcs", None), raw, attempt=1)
q = web.asked("/images/")[0]
rule = json.loads(q.one("mosaicRule"))
check("MTBS, second source: the Forest Service's image service of the same region, for that year, cell for cell",
      ok is True and q.path == "/images/USFS_EDW_MTBS_CONUS/ImageServer/exportImage" and rule["where"] == "year = 2019"
      and q.one("bbox") == "%.1f,%.1f,%.1f,%.1f" % ((CX + 9) * CELL, (CY + 4) * CELL, (CX + 42) * CELL, (CY + 27) * CELL)
      and q.one("size") == "33,23" and (q.one("bboxSR"), q.one("imageSR"), q.one("format"), q.one("interpolation"), q.one("noData"))
      == ("3857", "3857", "tiff", "RSP_NearestNeighbor", "0"), q.query)
check("there is no third source", B.fetch_classes(f0, ("wcs", None), raw, attempt=2) is None
      and B.fetch_classes(f0, ("image", "X"), raw, attempt=1) is None)
ok = B.fetch_classes(fire(9, map_prog="RAVG"), ("image", "USFS_EDW_RAVG_BasalAreaPercentChange"), raw)
q = web.asked("/images/")[-1]
check("RAVG: the image service's mosaic whose years hold the fire's year",
      ok is True and q.path == "/images/USFS_EDW_RAVG_BasalAreaPercentChange/ImageServer/exportImage"
      and json.loads(q.one("mosaicRule"))["where"] == "beginyear <= 2019 AND endyear >= 2019", q.one("mosaicRule"))
portal.image = "refusal"
refused("an image service that answers 'OK' with a message in place of a raster: a failure, with what it said",
        lambda: B.fetch_classes(f0, ("image", "USFS_EDW_BAER_SoilBurnSeverityClassification"), raw),
        "sent no raster for a request of 33 by 23 cells. It answered: Invalid or missing input parameters. (code 400)")
portal.wcs = "page"
refused("the map server answering with a web page: a failure, with what it said", lambda: B.fetch_classes(f0, ("wcs", None), raw),
        "The U.S. Geological Survey's map server sent no raster. It answered: Service is restarting")
portal.image = "empty"
B.fetch_classes(f0, ("image", "X"), raw)
check("a raster with no class cells for the fire is 'nothing here'", B.cut_to_fire(raw, f0, os.path.join(work, "none.tif"), B.MTBS_CLASSES) is None)

# =========================================================================================================
#  5. whole runs
# =========================================================================================================
N_RUN = [0]


def run(**kw):
    m = Msgs()
    N_RUN[0] += 1
    o = kw.pop("out", None) or os.path.join(gdb, "fires_%02d" % N_RUN[0])
    try:
        r = B.run(o, messages=m, **kw)
    except BaseException as e:                                        # noqa: BLE001
        r = e
    return r, o, m


FLD = [f[0] for f in B.FIELDS]


def table(fc):
    return [dict(zip(["shape"] + FLD, row)) for row in arcpy.da.SearchCursor(fc, ["SHAPE@"] + FLD)]


ras_gdb = arcpy.management.CreateFileGDB(work, "rasters.gdb")[0]
portal = fresh()
other = fire(2, name="O'NEIL EAST", event="AZ3300011100020200601", year=2020, cols=(CX + 100, CX + 120), rows=(CY + 5, CY + 15),
             nonstandard="True", comment="Mapped from a late image", incgreen_t=-150, burnbndac=500.25)
portal.fires = [f0, other]
r, o, m = run(program="mtbs", fire_name="wood; neil", year_from=2019, year_to=2020, products=[B.PRODUCT_MTBS],
              raster_workspace=ras_gdb, bundle_email=EMAIL, bundle_images=True)
ras1, ras2 = os.path.join(ras_gdb, "MTBS_WOODBURY_2019_severity"), os.path.join(ras_gdb, "MTBS_O_NEIL_EAST_2020_severity")
check("run: it returns what was found and written, the rasters, and the portal's answer about the bundles",
      isinstance(r, dict) and (r["found"], r["written"], r["rasters"]) == (2, 2, [ras1, ras2]) and "successfully" in r["bundle_message"], r)
rows_ = dict((x["fire_name"], x) for x in table(o))
w = rows_.get("WOODBURY", {})
check("perimeters: what the catalog says of the fire",
      [w.get(k) for k in ("program", "fire_id", "fire_year", "ignition_date", "fire_type", "assessment", "acres", "map_id", "irwin_id")]
      == ["MTBS", "AZ3525811164320190721", 2019, datetime.datetime(2019, 6, 8), "Wildfire", "Extended", 1000.5, 10016001, "ABC-123"], w)
check("perimeters: the thresholds, with the catalog's two crossed columns put right, and its 'no value' (-9999) left empty",
      [w.get(k) for k in ("dnbr_offset", "dnbr_stddev", "greenness_t", "low_t", "moderate_t", "high_t")] == [-12, 9, None, 70, 280, 520]
      and rows_["O'NEIL EAST"]["greenness_t"] == -150, [w.get(k) for k in ("greenness_t", "low_t", "moderate_t", "high_t")])
check("perimeters: where to find the fire on the portal, and the raster fetched for it",
      w.get("portal_url") == B.PORTAL + "viewer/?product=MTBS" and w.get("raster") == ras1 and rows_["O'NEIL EAST"]["comment"] == "Mapped from a late image"
      and w.get("comment") is None, (w.get("portal_url"), w.get("raster")))
check("perimeters: the outline, in WGS 84, with the fire's true area (to 0.5 percent)",
      arcpy.Describe(o).spatialReference.factoryCode == 4326
      and abs(w["shape"].getArea("GEODESIC", "SQUAREMETERS") - B.area_of(f0)) < 0.005 * B.area_of(f0),
      w and (w["shape"].getArea("GEODESIC", "SQUAREMETERS"), B.area_of(f0)))
check("run: the messages say what was found and written", m.has('2 MTBS fires match (name contains "wood; neil"; 2019 to 2020).')
      and m.has("Wrote 2 perimeters to %s: 1,501 acres in all, as MTBS reports them." % o)
      and m.has("Fetched 2 classified rasters into " + ras_gdb), m.lines)
t = dict((int(x[0]), x[1:]) for x in arcpy.da.SearchCursor(ras1, ["Value", "Count", "Class_Name", "Hectares", "Acres", "Percent"]))
names = dict((c["value"], c["name"]) for c in B.MTBS_CLASSES)
total = sum(want.values())
check("raster: its table names each class and gives its TRUE area, not its cells times 900",
      sorted(t) == sorted(want) and all(t[v][1] == names[v] and abs(t[v][2] - want[v] / 10000.0) < 1e-6 * want[v] / 10000.0
                                        and abs(t[v][3] - want[v] / 4046.8564224) < 1e-6 * want[v] and abs(t[v][4] - 100.0 * want[v] / total) < 1e-6
                                        for v in want), t)
d = arcpy.Describe(ras1)
check("raster: in Web Mercator, on the services' own 30-unit grid", d.spatialReference.factoryCode == 3857 and d.meanCellWidth == 30.0, d.meanCellWidth)
bundle = portal.queued[0] if portal.queued else None
form = bundle.form() if bundle else {}
body = json.loads(form.get("products", ["{}"])[0])
check("bundles: one request, in the form of the portal's own viewer, its origin 'External' as the portal asked, "
      "with the address to mail the link to; it names itself by its User-Agent and names no page of the portal as "
      "the page it came from (no Referer: Jeff, 27 December 2026)",
      len(portal.queued) == 1 and form.get("email") == [EMAIL] and form.get("request_origin") == ["'External'"]
      and bundle.headers.get("referer") is None and bundle.headers.get("user-agent") == B.USER_AGENT
      and body["download_type"] == "mapping_products"
      and body["projection"] == "UTM", (form.get("email"), bundle and bundle.headers))
check("bundles: an ordinary fire by its map ID, a non-standard one by its file; every product of the program, and the two images",
      body.get("mapping_ids") == [10016001] and body.get("mapping_bundles") == [["mtbs/2020/AZ3300011100020200601.zip", 10016002]]
      and body.get("mapping_products") == B.PROGRAMS["MTBS"]["bundle_products"] + B.BUNDLE_IMAGES, body)
order = [("queue" if a.path == "/queue" else "raster") for a in web.requests if a.path == "/queue" or "wcs" in a.path or "/images/" in a.path]
check("bundles: asked for BEFORE the rasters are fetched, so the portal works meanwhile", order[:1] == ["queue"] and "raster" in order[1:], order)
check("bundles: the run says they were asked for, and afterward that they were NOT downloaded and where the link goes",
      m.has("The request for the data bundles of 2 fires was sent to the Burn Severity Portal") and m.warned("THE DATA BUNDLES WERE NOT DOWNLOADED.")
      and m.warned("sends an email with a link to the address you gave") and m.has("will send an email with a link to the address you gave"),
      (m.lines, m.warnings))
# (Jeff, 2026-12-25: "Remove it." The address went into every run's messages, and so into the geoprocessing history)
check("bundles: the address itself is in NO message of the run", not [t for t in m.lines + m.warnings if EMAIL in t],
      [t for t in m.lines + m.warnings if EMAIL in t])
md = arcpy.metadata.Metadata(o)
check("metadata: what was asked for and done; the address the link was mailed to is NOT written into the output",
      'Choices: name contains "wood; neil"; 2019 to 2020. 2 perimeters written; 2 classified rasters fetched into' in (md.summary or "")
      and "data bundles requested by email" in (md.summary or "")
      and EMAIL not in ((md.summary or "") + (md.description or "") + (md.credits or "") + (md.accessConstraints or "")), md.summary)

# a study area chooses the fires by their perimeters, not by the rectangle around it
portal = fresh()
portal.fires = [f0, other]
sr = arcpy.SpatialReference(4326)
area = arcpy.management.CreateFeatureclass(gdb, "study_area", "POLYGON", spatial_reference=sr)[0]
ax, ay = unmerc((CX + 30) * CELL, (CY + 40) * CELL)        # a triangle whose south corner reaches into WOODBURY only;
bx, by = unmerc((CX + 130) * CELL, (CY + 40) * CELL)       # the rectangle around it also covers O'NEIL EAST
cx, cy = unmerc((CX + 30) * CELL, (CY + 10) * CELL)
with arcpy.da.InsertCursor(area, ["SHAPE@"]) as c:
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(ax, ay), arcpy.Point(bx, by), arcpy.Point(cx, cy)]), sr),))
r, o, m = run(study_area=area)
q = web.asked("/geoserver/wfs")[0]
check("study area: the catalog is asked for the rectangle around it", "BBOX(geom," in q.one("cql_filter") and isinstance(r, dict), q.one("cql_filter"))
check("study area: only the fire whose perimeter touches the study area itself is kept, and it is written whole",
      isinstance(r, dict) and r["written"] == 1 and [x["fire_name"] for x in table(o)] == ["WOODBURY"]
      and m.has("1 MTBS fire matches (perimeters that touch the study area).")
      and m.has("The study area only selects the fires. Each fire that touches it is written whole"), (repr(r), m.lines))

# one assessment of a fire, by its map ID
portal = fresh()
portal.fires = [fire(1), fire(2, asmt_type="Initial")]
r, o, m = run(fire_ids="AZ3525811164320190721:10016002; AZ3525811164320190721:999")
check("fire ID with a map ID: that assessment alone; the other is said to be left out, and an entry with no assessment is warned of",
      isinstance(r, dict) and r["written"] == 1 and table(o)[0]["assessment"] == "Initial"
      and m.has("1 other assessment of these fires was left out") and m.warned("The MTBS catalog has no assessment for this entry: AZ3525811164320190721:999."),
      (repr(r), m.lines, m.warnings))
# (Jeff's run of 26 December 2026, the Prisoner Lake fire of 2012 by its Initial assessment alone: the raster's
# metadata said that the image service does not tell which assessment its cells show, and the messages did not)
check("fire ID with a map ID, perimeters only: nothing is said of the image service",
      not m.has("does not say which assessment its cells show"), m.lines)
r, o, m = run(fire_ids="AZ3525811164320190721:10016002", products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
check("fire ID with a map ID, with rasters: the run says that the perimeter is the assessment's own, and that the "
      "image service holds one raster and does not say which assessment its cells show",
      isinstance(r, dict) and m.has("1 other assessment of these fires was left out: the fire IDs name particular "
                                    "assessments (a fire ID, a colon and a map ID), and only those were asked for. "
                                    "The perimeters are those of the assessments asked for. The classified rasters "
                                    "come from the image service, which holds one raster for a fire's year, a mosaic "
                                    "of the year's fires, and does not say which assessment its cells show. The data "
                                    "bundle of an assessment holds that assessment's own rasters."),
      (repr(r), m.lines))

# sources that have nothing, fail, or hold only part of a fire
portal = fresh()
portal.fires = [f0]
portal.wcs = "none"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
check("the first source has nothing: the second is asked, and the raster comes from it",
      isinstance(r, dict) and len(r["rasters"]) == 1 and len(web.asked("/geoserver/wcs")) == 1 and len(web.asked("/images/")) == 1 and m.warnings == [],
      (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.wcs, portal.image = "none", "empty"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
check("neither source has a raster for the fire: the perimeter is still written, with an empty raster field, and the run says "
      "the fire's bundle is the other place to look", isinstance(r, dict) and r["rasters"] == [] and r["written"] == 1 and table(o)[0]["raster"] in (None, "")
      and m.warned("The image services hold no classified raster for 1 of the fires: WOODBURY 2019 (severity).")
      and not m.warned("COULD NOT BE FETCHED"), (repr(r), m.warnings))
portal = fresh()
portal.fires = [fire(i, name="FIRE %d" % i, event="AZ%017d" % i) for i in range(8)]
portal.wcs, portal.image = "error", "error"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
check("both sources FAIL: reported as failures, apart from 'no raster'; after five in a row the tool stops asking, and says "
      "how many it did not ask for", isinstance(r, dict) and r["rasters"] == [] and r["written"] == 8
      and m.warned("5 rasters COULD NOT BE FETCHED, because the image service failed or refused the request")
      and m.warned("After 5 requests in a row had failed the tool stopped asking, so 3 more rasters were not asked for.")
      and not m.warned("hold no classified raster"), (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.wcs, portal.image = "none", "partial"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
part = sum(true_areas(range(CX + 10, CX + 14), ROWS).values())
check("a raster that covers a small part of its fire (4 of 31 columns): written, with a warning that gives the hectares "
      "mapped and the share",
      isinstance(r, dict) and len(r["rasters"]) == 1
      and m.warned("1 of the rasters covers only a small part of its fire: WOODBURY 2019 (severity): %d of %d hectares, %d percent" % (
          round(part / 1e4), round(B.area_of(f0) / 1e4), round(100.0 * part / B.area_of(f0)))), (repr(r), m.warnings))
folder = os.path.join(work, "as_files")
os.makedirs(folder)
portal = fresh()
portal.fires = [f0]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=folder)
check("rasters into a folder: a GeoTIFF with its class table", isinstance(r, dict) and r["rasters"] == [os.path.join(folder, "MTBS_WOODBURY_2019_severity.tif")]
      and os.path.isfile(r["rasters"][0]) and [x[0] for x in arcpy.da.SearchCursor(r["rasters"][0], ["Class_Name"])][:1] == ["Unburned to Low"], repr(r))

# ---- a later run into the same folder: the earlier run's raster is replaced only by a whole new one
#      (independent review, 2026-12-25: a run in which the image service failed deleted the earlier raster, and a
#      raster that was open in ArcGIS Pro stopped the run with a bare PermissionError)
first = r["rasters"][0]


def classes_in(path):
    with arcpy.da.SearchCursor(path, ["Value", "Class_Name", "Hectares"]) as c_:
        return sorted((int(v), n, round(h, 6)) for v, n, h in c_)


def bytes_of(path):
    with open(path, "rb") as fh:
        return fh.read()


was = (bytes_of(first), classes_in(first))
for how_, wcs_, image_, said in (("fails", "error", "error", "1 raster COULD NOT BE FETCHED"),
                                 ("has no raster for the fire", "none", "empty", "hold no classified raster for 1 of the fires")):
    portal = fresh()
    portal.fires = [f0]
    portal.wcs, portal.image = wcs_, image_
    r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=folder)
    check("a later run into the folder, in which the image service %s: the earlier run's raster is still there, cell for cell, "
          "with its class table" % how_,
          isinstance(r, dict) and r["rasters"] == [] and m.warned(said) and os.path.isfile(first)
          and (bytes_of(first), classes_in(first)) == was, (repr(r), os.path.isfile(first), m.warnings))
portal = fresh()
portal.fires = [f0]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=folder)     # (each check from a raster that is there)
was = (bytes_of(first), classes_in(first))
portal = fresh()
portal.fires = [f0]
held = open(first, "rb")                 # a program that has the raster open, as ArcGIS Pro has a raster that is in a map
try:
    r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=folder)
finally:
    held.close()
check("a later run while the earlier raster is open in a program: the run goes on and says which raster it could not replace; "
      "the raster is as it was, and the perimeters still name it",
      isinstance(r, dict) and r["written"] == 1 and r["rasters"] == [] and (bytes_of(first), classes_in(first)) == was
      and m.warned("1 raster of an earlier run could not be replaced, most likely because it is open in ArcGIS Pro or in "
                   "another program: MTBS_WOODBURY_2019_severity.tif.")
      and table(o)[0]["raster"] == first and m.has("Fetched 0 classified rasters into " + folder), (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.wcs, portal.image = "none", "partial"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=folder)
now = classes_in(first) if os.path.isfile(first) else []
check("a later run that fetches another raster for the fire: the earlier one is replaced, and nothing that described the "
      "earlier cells is left beside it (the class table is the new raster's own)",
      isinstance(r, dict) and r["rasters"] == [first] and bytes_of(first) != was[0]
      and abs(sum(h for _v, _n, h in now) - part / 1e4) < 1e-6 * part / 1e4
      and not [x for x in os.listdir(folder) if ".new" in x], (repr(r), now, os.listdir(folder)))
check("nothing of a run is left in the scratch folder, whether the run fetched its rasters or not",
      not [x for x in os.listdir(arcpy.env.scratchFolder) if x.startswith(("burn_cut_", "fire_raw_"))],
      os.listdir(arcpy.env.scratchFolder))

# =========================================================================================================
#  6. one fire, one request; whose raster a name is; a raster that may hold another fire's cells
#     (independent review, 2026-12-25, and Jeff's four decisions of that day)
# =========================================================================================================
def n_raster_requests():
    return len(web.asked("/geoserver/wcs")) + len(web.asked("/images/"))


def there(path):
    return os.path.isfile(path) if path.lower().endswith(".tif") else bool(arcpy.Exists(path))


def hectares(path):
    """The hectares in a raster's class table; -1 for a raster that is not there."""
    return round(sum(h for _v, _n, h in classes_in(path)), 6) if there(path) else -1.0


def summary_of(path):
    return (arcpy.metadata.Metadata(path).summary or "") if there(path) else ""


def description_of(path):
    return re.sub(r"<[^>]+>", " ", arcpy.metadata.Metadata(path).description or "") if there(path) else ""


# ---- the names -----------------------------------------------------------------------------------------
ID_W = "AZ3525811164320190721"
check("names: the plain name is program_name_year_product, as it always was",
      B.raster_name("MTBS", "WOODBURY", 2019, "severity") == "MTBS_WOODBURY_2019_severity"
      and B.raster_name("MTBS", "O'NEIL EAST", 2020, "severity") == "MTBS_O_NEIL_EAST_2020_severity")
check("names: with the fire ID it is program_name_year_fireID_product",
      B.raster_name("MTBS", "WOODBURY", 2019, "severity", [ID_W]) == "MTBS_WOODBURY_2019_%s_severity" % ID_W
      and B.raster_name("RAVG", "RAMSEY", 2012, "cbi4", [ID_W, 10016002]) == "RAVG_RAMSEY_2012_%s_10016002_cbi4" % ID_W)
long_ = B.raster_name("MTBS", "A VERY LONG NAME OF A FIRE THAT GOES ON AND ON AND ON WITHOUT END", 2019, "severity", [ID_W])
check("names: in a name with the ID only the fire's NAME is cut; the year, the ID and the product are whole",
      long_.endswith("_2019_%s_severity" % ID_W) and long_.startswith("MTBS_A_VERY_LONG_NAME") and len(long_) <= 60 + len(ID_W) + 1,
      long_)
twins = [fire(1, name="CAMP", event="CA3982012144020190608"), fire(2, name="CAMP", event="OR4400012100020190608", cols=(CX + 100, CX + 120)),
         fire(3, name="OTHER", event="NV4000011700020190608", cols=(CX + 200, CX + 220))]
g_, shared_ = B.fire_groups("MTBS", twins + [fire(4, name="OTHER", event="NV4000011700020190608", asmt_type="Initial", cols=(CX + 200, CX + 220))])
check("names: two FIRES of one name and year are told from one fire that the catalog lists twice",
      [rows for _k, rows in g_] == [[0], [1], [2, 3]]
      and shared_ == {("CA3982012144020190608", 2019), ("OR4400012100020190608", 2019)}, (g_, shared_))

# two fires of one name and year in one run: BOTH get their fire ID (before: MTBS_CAMP_2019_severity and ..._2)
names_gdb = arcpy.management.CreateFileGDB(work, "names.gdb")[0]
portal = fresh()
portal.fires = twins[:2]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=names_gdb)
camp_ca = os.path.join(names_gdb, "MTBS_CAMP_2019_CA3982012144020190608_severity")
camp_or = os.path.join(names_gdb, "MTBS_CAMP_2019_OR4400012100020190608_severity")
rows_ = dict((x["fire_id"], x) for x in table(o)) if isinstance(r, dict) else {}
check("names: two fires of one name and year in one run BOTH have their fire ID in the raster's name, and none is numbered",
      isinstance(r, dict) and r["rasters"] == [camp_ca, camp_or] and not arcpy.Exists(os.path.join(names_gdb, "MTBS_CAMP_2019_severity"))
      and not arcpy.Exists(os.path.join(names_gdb, "MTBS_CAMP_2019_severity_2")), repr(r))
check("names: the perimeters' raster field holds the name that was used, each fire its own",
      rows_.get("CA3982012144020190608", {}).get("raster") == camp_ca and rows_.get("OR4400012100020190608", {}).get("raster") == camp_or,
      [(k, v.get("raster")) for k, v in rows_.items()])
check("names: the run says which rasters were named with the fire ID, and why",
      m.has("2 rasters were named with the fire's ID, in the form MTBS_name_year_fireID_product")
      and m.has("MTBS_CAMP_2019_CA3982012144020190608_severity (another fire of this run has the same name and year)"), m.lines)
check("names: each raster's metadata gives its own fire ID, which is what a later run reads",
      B.fire_id_in(camp_ca) == "CA3982012144020190608" and B.fire_id_in(camp_or) == "OR4400012100020190608"
      and B.fire_id_in(os.path.join(names_gdb, "not_there")) == "", (B.fire_id_in(camp_ca), B.fire_id_in(camp_or)))
# a later run that finds only ONE of them goes on using that fire's raster: it writes no second one
was_or = hectares(camp_or)
portal = fresh()
portal.fires = twins[:1]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=names_gdb)
check("names: a later run that finds only one of the two goes on using the raster under its fire ID (a fire never ends "
      "with two), says so, and leaves the other fire's raster alone",
      isinstance(r, dict) and r["rasters"] == [camp_ca] and not arcpy.Exists(os.path.join(names_gdb, "MTBS_CAMP_2019_severity"))
      and m.has("MTBS_CAMP_2019_CA3982012144020190608_severity (the fire already had a raster under this name, which was replaced)")
      and hectares(camp_or) == was_or, (repr(r), m.lines))
# a raster of the plain name that is ANOTHER fire's is left alone (before: the later run replaced it)
other_gdb = arcpy.management.CreateFileGDB(work, "other_fire.gdb")[0]
portal = fresh()
portal.fires = twins[:1]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=other_gdb)
plain = os.path.join(other_gdb, "MTBS_CAMP_2019_severity")
check("names: a fire alone in its run has the plain name, and the run says nothing of fire IDs",
      isinstance(r, dict) and r["rasters"] == [plain] and not m.has("named with the fire's ID"), (repr(r), m.lines))
was_plain = (hectares(plain), summary_of(plain))
portal = fresh()
portal.fires = twins[1:2]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=other_gdb)
or_named = os.path.join(other_gdb, "MTBS_CAMP_2019_OR4400012100020190608_severity")
check("names: a later run of ANOTHER fire of that name and year does not replace the first fire's raster: its own is named "
      "with its fire ID, and the run says why",
      isinstance(r, dict) and r["rasters"] == [or_named] and (hectares(plain), summary_of(plain)) == was_plain
      and "CA3982012144020190608" in summary_of(plain) and "OR4400012100020190608" in summary_of(or_named)
      and m.has("1 raster was named with the fire's ID") and m.has("a raster of the plain name was already there, made for another fire"),
      (repr(r), m.lines, summary_of(plain)))
portal = fresh()
portal.fires = twins[:1]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=other_gdb)
check("names: a later run of the SAME fire replaces its raster of the plain name, as before",
      isinstance(r, dict) and r["rasters"] == [plain] and not m.has("named with the fire's ID")
      and not arcpy.Exists(os.path.join(other_gdb, "MTBS_CAMP_2019_CA3982012144020190608_severity")), (repr(r), m.lines))
# a raster of the plain name whose metadata gives no fire ID (the user's own, perhaps) is left alone too
md_ = arcpy.metadata.Metadata(plain)
md_.summary = "A raster of my own."
md_.save()
was_plain = hectares(plain)
portal = fresh()
portal.fires = twins[:1]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=other_gdb)
check("names: a raster of the plain name whose metadata gives no fire ID is left as it was, and the fire's raster is named "
      "with its ID",
      isinstance(r, dict) and r["rasters"] == [os.path.join(other_gdb, "MTBS_CAMP_2019_CA3982012144020190608_severity")]
      and summary_of(plain) == "A raster of my own." and hectares(plain) == was_plain, (repr(r), summary_of(plain)))
# ... and the same in a folder of GeoTIFFs
names_dir = os.path.join(work, "names_as_files")
os.makedirs(names_dir)
portal = fresh()
portal.fires = twins[:1]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=names_dir)
plain_tif = os.path.join(names_dir, "MTBS_CAMP_2019_severity.tif")
was_tif = bytes_of(plain_tif) if os.path.isfile(plain_tif) else None
portal = fresh()
portal.fires = twins[1:2]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=names_dir)
check("names, in a folder: another fire's GeoTIFF of the plain name is left byte for byte, and this fire's is named with its ID",
      isinstance(r, dict) and r["rasters"] == [os.path.join(names_dir, "MTBS_CAMP_2019_OR4400012100020190608_severity.tif")]
      and was_tif is not None and bytes_of(plain_tif) == was_tif, (repr(r), os.listdir(names_dir)))

# ---- one fire, one request -------------------------------------------------------------------------------
# the catalog lists a fire once for each assessment; the service can be asked only for a rectangle and a year
one_gdb = arcpy.management.CreateFileGDB(work, "one_request.gdb")[0]
portal = fresh()
portal.fires = [fire(1, asmt_type="Initial"), fire(2, asmt_type="Extended")]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=one_gdb)
both = os.path.join(one_gdb, "MTBS_WOODBURY_2019_severity")
rows_ = table(o) if isinstance(r, dict) else []
check("one fire, two assessments with one perimeter: the raster service is asked ONCE (before: once for each row)",
      isinstance(r, dict) and n_raster_requests() == 1, (repr(r), n_raster_requests()))
check("one fire, two assessments with one perimeter: ONE raster, which both rows of the perimeters name (before: the same "
      "cells twice, the second as ..._2)",
      isinstance(r, dict) and r["rasters"] == [both] and r["written"] == 2 and [x["raster"] for x in rows_] == [both, both]
      and sorted(x["assessment"] for x in rows_) == ["Extended", "Initial"]
      and not arcpy.Exists(both + "_2"), (repr(r), [x["raster"] for x in rows_]))
check("one fire, two assessments: the run says that the service was asked once, that it holds one raster for the year and "
      "does not say which assessment its cells show, and never calls that raster a map",
      m.has("1 of these fires is in the catalog more than once, a row for each assessment (Initial and Extended, for example): "
            "WOODBURY 2019 (2 assessments).")
      and m.has("The image service was asked ONCE for each such fire and product, because it holds one raster for a fire's year, "
                "a mosaic of the year's fires, and does not say which assessment its cells show.")
      and m.has("their rows of the perimeters name the one raster (1 raster)")
      and m.has("A fire's data bundle may hold each assessment's own raster.")
      and not [t for t in m.lines + m.warnings if " map of " in t or "one map" in t], m.lines)
check("one fire, two assessments: the raster's metadata says so, with the map IDs of the rows that name it",
      "does not say which fire a cell was classified for, nor, for a fire the catalog lists more than once (Initial and Extended), "
      "which assessment its cells show" in description_of(both)
      and "the perimeters of 2 of its assessments (map IDs 10016001, 10016002) keep the same cells" in description_of(both),
      description_of(both))
check("one fire, two assessments: the one raster is the fire's whole raster", abs(hectares(both) - sum(want.values()) / 1e4) < 1e-6,
      hectares(both))
# two assessments whose perimeters differ: still one request, for the rectangle that holds both; each row its own cut
diff_gdb = arcpy.management.CreateFileGDB(work, "two_perimeters.gdb")[0]
portal = fresh()
portal.fires = [fire(1, asmt_type="Initial"), fire(2, asmt_type="Extended", cols=(CX + 10, CX + 60))]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=diff_gdb)
first_cut = os.path.join(diff_gdb, "MTBS_WOODBURY_2019_severity")
later_cut = os.path.join(diff_gdb, "MTBS_WOODBURY_2019_10016002_severity")
rows_ = dict((x["assessment"], x) for x in table(o)) if isinstance(r, dict) else {}
wide = sum(true_areas(range(CX + 10, CX + 61), ROWS).values())
box_ = portal.boxes[0] if portal.boxes else (0, 0, 0, 0)
check("one fire, two assessments with DIFFERENT perimeters: still one request, for the rectangle that holds both perimeters",
      isinstance(r, dict) and n_raster_requests() == 1 and box_[0] <= (CX + 10) * CELL and box_[2] >= (CX + 61) * CELL,
      (repr(r), n_raster_requests(), box_))
check("one fire, two assessments with different perimeters: each row has its own raster, cut by its own perimeter, the "
      "later one named with its map ID",
      isinstance(r, dict) and r["rasters"] == [first_cut, later_cut]
      and rows_.get("Initial", {}).get("raster") == first_cut and rows_.get("Extended", {}).get("raster") == later_cut
      and abs(hectares(first_cut) - sum(want.values()) / 1e4) < 1e-6 and abs(hectares(later_cut) - wide / 1e4) < 1e-6,
      (repr(r), [(k, v.get("raster")) for k, v in rows_.items()]))
check("one fire, two assessments with different perimeters: the run names the raster that has the map ID in its name, and "
      "each raster's metadata says whose perimeter cut it",
      m.has("Where they keep different cells, each row has its own raster, cut by its own perimeter, and the later one has "
            "its map ID in its name: MTBS_WOODBURY_2019_10016002_severity.")
      and "the perimeter of the assessment with map ID 10016001" in description_of(first_cut)
      and "the perimeter of the assessment with map ID 10016002" in description_of(later_cut), m.lines)
# two products of one fire with two rows: one request for each product
portal = fresh()
portal.fires = [fire(1, asmt_type="Initial", map_prog="RAVG"), fire(2, asmt_type="Extended", map_prog="RAVG")]
r, o, m = run(program="RAVG", year_from=2019, products=[B.PRODUCT_BA7, B.PRODUCT_CBI4], raster_workspace=one_gdb)
check("one fire, two assessments, two products: one request for each PRODUCT, and one raster of each",
      isinstance(r, dict) and n_raster_requests() == 2 and len(r["rasters"]) == 2
      and all(len(str(x["raster"]).split("; ")) == 2 for x in table(o)), (repr(r), n_raster_requests()))

# ---- a raster that covers a small part of its fire, and whose cells may be another fire's ----------------------
near_gdb = arcpy.management.CreateFileGDB(work, "neighbours.gdb")[0]
tunnel = fire(7, name="TUNNEL", event="AZ3525711155220190417", cols=(CX + 2, CX + 16), rows=(CY + 0, CY + 30))
elsewhere = fire(8, name="ELSEWHERE", event="AZ3400011000020190501", cols=(CX + 12, CX + 30), rows=(CY + 0, CY + 30))
portal = fresh()
portal.fires = [f0]
portal.near = [tunnel, elsewhere, fire(9, asmt_type="Initial")]       # (the last is the fire itself, in another row)
portal.wcs, portal.image = "none", "partial"                             # cells in 4 of the fire's 31 columns only
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=near_gdb)
small_ = os.path.join(near_gdb, "MTBS_WOODBURY_2019_severity")
asked_near = [q for q in web.asked("/geoserver/wfs") if "BBOX(" in (q.one("cql_filter") or "")]
check("a small part of its fire, every cell inside ANOTHER fire's perimeter: the warning names that fire, with its year and "
      "fire ID, and says the cells may be that fire's",
      isinstance(r, dict) and m.warned("WOODBURY 2019 (severity): %d of %d hectares, %d percent, every cell inside the perimeter of "
                                       "the TUNNEL fire of 2019 (fire ID AZ3525711155220190417)" % (
                                           round(part / 1e4), round(B.area_of(f0) / 1e4), round(100.0 * part / B.area_of(f0))))
      and m.warned("they may be the cells of that fire: the image service holds one raster for a year, a mosaic of the year's "
                   "fires, and does not say which fire a cell was classified for")
      and m.warned("No cell was changed or left out."), (repr(r), m.warnings))
check("a small part of its fire: a fire that holds only some of the cells is not named, nor is the fire's own other row",
      not m.warned("ELSEWHERE") and not m.warned("the WOODBURY fire of 2019"), m.warnings)
check("a small part of its fire: the warning no longer calls the raster 'a map of the whole fire'",
      m.warned("so the raster does not cover the whole fire, and its percentages are of the part with classified cells alone.")
      and not [t for t in m.warnings if "map of the whole" in t], m.warnings)
check("a small part of its fire: the catalog is asked ONCE for the fires near it, for the fire's year and rectangle",
      len(asked_near) == 1 and "ig_date >= '2019-01-01'" in asked_near[0].one("cql_filter")
      and "ig_date <= '2019-12-31'" in asked_near[0].one("cql_filter"), [q.one("cql_filter") for q in asked_near])
check("a small part of its fire: NO cell is changed or left out (the same cells as without a neighbour)",
      isinstance(r, dict) and r["rasters"] == [small_] and abs(hectares(small_) - part / 1e4) < 1e-6, (repr(r), hectares(small_)))
check("a small part of its fire: the raster's own metadata says the same",
      "This raster covers only a small part of its fire" in description_of(small_)
      and "Every one of its cells lies inside the perimeter of the TUNNEL fire of 2019 (fire ID AZ3525711155220190417), so these "
          "may be the cells of that fire. No cell was changed or left out." in description_of(small_), description_of(small_))
portal = fresh()
portal.fires = [f0]
portal.near = [elsewhere]
portal.wcs, portal.image = "none", "partial"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=near_gdb)
check("a small part of its fire, no other fire holding all its cells: the general warning, with no fire named and no word "
      "of another fire's cells",
      isinstance(r, dict) and m.warned("1 of the rasters covers only a small part of its fire: WOODBURY 2019 (severity): %d of %d "
                                       "hectares, %d percent. The image service holds classified cells for that part of the fire "
                                       "only" % (round(part / 1e4), round(B.area_of(f0) / 1e4), round(100.0 * part / B.area_of(f0))))
      and not m.warned("every cell inside") and not m.warned("may be the cells of that fire")
      and "Every one of its cells" not in description_of(small_), (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.near_fails = True
portal.wcs, portal.image = "none", "partial"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=near_gdb)
check("a small part of its fire, and the catalog fails when asked for the fires near it: the run goes on with the general "
      "warning", isinstance(r, dict) and r["rasters"] == [small_] and m.warned("1 of the rasters covers only a small part of its fire")
      and not m.warned("every cell inside"), (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.near = [tunnel]
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=near_gdb)
check("a raster that covers its whole fire: the catalog is NOT asked for the fires near it",
      isinstance(r, dict) and m.warnings == [] and not [q for q in web.asked("/geoserver/wfs") if "BBOX(" in (q.one("cql_filter") or "")],
      (repr(r), m.warnings))

# ---- the project's geoprocessing environments do not change the copied rasters
#      (independent review, 2026-12-25: with an Extent, Cell Size or Output Coordinate System set, Copy Raster clipped,
#      resampled or reprojected the cells, while the attribute table went on describing the original)
env_gdb = arcpy.management.CreateFileGDB(work, "with_environments.gdb")[0]
portal = fresh()
portal.fires = [f0]
x_mid, y_mid = (CX + 20) * CELL, (CY + 12) * CELL
try:
    arcpy.env.extent = arcpy.Extent(x_mid, y_mid, x_mid + 5 * CELL, y_mid + 5 * CELL)
    arcpy.env.cellSize = 90
    arcpy.env.outputCoordinateSystem = arcpy.SpatialReference(5070)
    r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=env_gdb)
    kept = (arcpy.env.cellSize, arcpy.env.outputCoordinateSystem.factoryCode, arcpy.env.extent is not None)
finally:
    arcpy.env.extent = None
    arcpy.env.cellSize = None
    arcpy.env.outputCoordinateSystem = None
ras_env = os.path.join(env_gdb, "MTBS_WOODBURY_2019_severity")
d0, d1 = arcpy.Describe(ras1), arcpy.Describe(ras_env) if arcpy.Exists(ras_env) else None
check("an Extent, a Cell Size and an Output Coordinate System set in the project: the raster is copied as it is, the same "
      "cells in the same coordinate system as with none of them set, and they are as they were after the run",
      isinstance(r, dict) and d1 is not None and (d1.width, d1.height, d1.meanCellWidth, d1.spatialReference.factoryCode)
      == (d0.width, d0.height, 30.0, 3857) and kept == ("90", 5070, True),
      (repr(r), d1 and (d1.width, d1.height, d1.meanCellWidth, d1.spatialReference.factoryCode), (d0.width, d0.height), kept))

# ---- an assessment the catalog lists more than once is written once
#      (independent review, 2026-12-25: a RAVG fire of 80,866 acres was written three times, 242,598 acres)
portal = fresh()
portal.fires = [fire(1), fire(7, map_id=10016001, comment="The same assessment, listed again"), fire(8, map_id=10016001),
                fire(2, name="O'NEIL EAST", event="AZ3300011100020200601", year=2020)]
r, o, m = run(year_from=2019)
check("the catalog lists one assessment three times: it is written once, from the first of its rows, with its acres counted "
      "once, and the run says how many rows it left out",
      isinstance(r, dict) and r["written"] == 2 and sorted(x["fire_name"] for x in table(o)) == ["O'NEIL EAST", "WOODBURY"]
      and [x["comment"] for x in table(o) if x["fire_name"] == "WOODBURY"] == [None]
      and m.has("2 repeated rows were left out") and m.has("2,001 acres in all"), (repr(r), m.lines))
portal = fresh()
portal.fires = [fire(1), fire(2, asmt_type="Initial")]
r, o, m = run(year_from=2019)
check("two assessments of one fire are not repeats: both are written, and nothing is said of repeated rows",
      isinstance(r, dict) and r["written"] == 2 and not m.has("repeated row"), (repr(r), m.lines))

# ---- the analyst's comment is written whole
#      (independent review, 2026-12-25: cut at 255 characters without a word; 1,006 of 1,789 RAVG comments are longer)
long_comment = "Mapped with the Southwest model. " + "x" * 1800 + " THE END"
portal = fresh()
portal.fires = [fire(1, comment=long_comment)]
r, o, m = run(year_from=2019)
check("a comment of 1,841 characters is written whole, and nothing is said of cut text",
      isinstance(r, dict) and table(o)[0]["comment"] == long_comment and not m.warned("was cut to fit"),
      len(table(o)[0]["comment"] or "") if isinstance(r, dict) else repr(r))
portal = fresh()
portal.fires = [fire(1, comment="y" * 2300), fire(2, name="O'NEIL EAST", event="AZ3300011100020200601", year=2020, comment="z" * 2001)]
r, o, m = run(year_from=2019)
check("text longer than its field is cut to fit, and the run SAYS so, with the field and how many values",
      isinstance(r, dict) and sorted(len(x["comment"]) for x in table(o)) == [2000, 2000]
      and m.warned("Some text was longer than its field holds and was cut to fit: 2 values in comment (the field holds "
                   "2,000 characters)."), m.warnings)

# the bundles when the portal does not take the request
portal = fresh()
portal.fires = [f0]
portal.queue = {"success": False, "message": "The queue is full."}
r, o, m = run(year_from=2019, bundle_email=EMAIL)
check("the portal refuses the bundle request: a warning with its reason, and the rest of the run goes on",
      isinstance(r, dict) and r["written"] == 1 and r["bundle_message"] == ""
      and m.warned("THE REQUEST FOR THE DATA BUNDLES WAS NOT MADE: The portal did not accept the bundle request: The queue is full.")
      and not m.warned("THE DATA BUNDLES WERE NOT DOWNLOADED"), (repr(r), m.warnings))
portal = fresh()
web.forget()
web.answer("/queue", status=503, body="busy", method="POST")
portal = FakePortal(web)
portal.fires = [f0]
r, o, m = run(year_from=2019, bundle_email=EMAIL)
check("the portal is busy: the bundle request is sent ONCE (a second would ask for the bundles twice), and the run goes on",
      isinstance(r, dict) and len([a for a in web.requests if a.path == "/queue"]) == 1 and m.warned("THE REQUEST FOR THE DATA BUNDLES WAS NOT MADE"),
      (len([a for a in web.requests if a.path == "/queue"]), m.warnings))
refused("more fires than the portal takes in one bundle request (500)",
        lambda: B.request_bundles(EMAIL, [fire(i) for i in range(501)], ["x"]), "The portal takes at most 500 fires in one bundle request, and 501 were found.")
portal = fresh()
r, o, m = run(year_from=2019, bundle_email=EMAIL)
check("no fire matches: an empty output, a warning, and no bundle request",
      isinstance(r, dict) and r["written"] == 0 and arcpy.Exists(o) and m.warned("No MTBS fire matches, so the output is empty.")
      and m.has("No bundle was requested, because no fire matched.") and portal.queued == [], (repr(r), m.lines))
# a fire with no raster: the advice to ask for its bundle, in a run that has just asked (Jeff's run of
# 27 December 2026: the run asked the portal for 18 bundles and then advised giving an address to ask)
portal = fresh()
portal.fires = [f0]
portal.wcs, portal.image = "none", "empty"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb, bundle_email=EMAIL)
check("a fire with no raster, in a run that asked for the bundles: the run says the bundle has been asked for, and "
      "does not advise giving an address", isinstance(r, dict) and r["bundle_message"] != ""
      and m.warned("has its rasters only in its data bundle, which this run has asked the Burn Severity Portal to "
                   "send by email.") and not m.warned("give an email address"), (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0]
portal.wcs, portal.image = "none", "empty"
r, o, m = run(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=ras_gdb)
check("a fire with no raster, in a run that did not ask: the advice to give an address stays",
      isinstance(r, dict) and m.warned("give an email address to this tool to ask for it.")
      and not m.warned("this run has asked"), (repr(r), m.warnings))
this_year = datetime.date.today().year
portal = fresh()
portal.fires = [f0]
r, o, m = run(year_from=2019, year_to=9999)
check("a last year in the future is taken as 'through the latest': warned of, and asked through this year",
      isinstance(r, dict) and m.warned("Fires were asked for through 9999") and ("ig_date <= '%d-12-31'" % this_year) in web.asked("/geoserver/wfs")[0].one("cql_filter"),
      m.warnings)

# ---- what is refused before anything is asked
portal = fresh()
for name, kw, words in (
        ("a program that is not one of the three", dict(program="NIFC", year_from=2019), "The program must be MTBS, RAVG or BAER."),
        ("nothing to search by", dict(), "Give at least a fire name, a year, a study area or a fire ID."),
        ("a product of another program", dict(year_from=2019, products=[B.PRODUCT_SBS], raster_workspace=ras_gdb),
         'MTBS has no product named "Soil burn severity (4 classes)". Its products: Thematic burn severity (6 classes).'),
        ("rasters asked for with nowhere to put them", dict(year_from=2019, products=[B.PRODUCT_MTBS]), "Give a folder or a file geodatabase for the classified rasters."),
        ("a place for the rasters that is not there", dict(year_from=2019, products=[B.PRODUCT_MTBS], raster_workspace=os.path.join(work, "nowhere")), "does not exist."),
        ("an email address that is not one", dict(year_from=2019, bundle_email="maria at home"),
         "The email address for the data bundles does not look like an email address (name@place.org)."),
        ("a first year before the programs began", dict(year_from=1970), "The first year must be between 1984 and this year."),
        ("years the wrong way round", dict(year_from=2020, year_to=2019), "The first year is after the last year.")):
    r, o, m = run(**kw)
    check("refused: %s" % name, isinstance(r, B.FireError) and words in str(r) and not arcpy.Exists(o), repr(r))
r, o, m = run(year_from=2019, bundle_email="maria at home")
check("refused: an address that is not one is not repeated in the refusal, which says the pane shows it as dots",
      isinstance(r, B.FireError) and "maria at home" not in str(r) and "shows the address as dots" in str(r), repr(r))
check("refused: the portal's own refusal of an address does not repeat it either",
      "maria at home" not in str(error_of(lambda: B.request_bundles("maria at home", [f0], ["x"]))),
      error_of(lambda: B.request_bundles("maria at home", [f0], ["x"])))
r, o, m = run(year_from=2019, out=os.path.join(work, "fires.shp"))
check("refused: an output outside a geodatabase, with an example named for the program",
      isinstance(r, B.FireError) and "MTBS_fires" in str(r) and "GBIF" not in str(r), repr(r))
check("refused: none of those asked any service anything", web.requests == [], web.requests)

# =========================================================================================================
#  7. the minor faults of the independent review (25 December 2026)
# =========================================================================================================
# ---- fire IDs, and the names of rasters
check("fire IDs: commas and spaces separate them as semicolons and line ends do, and a space beside the colon of a map "
      "ID is allowed",
      B.split_fire_ids("AZ1, az2 AZ3;AZ4 : 7\nAZ5,") == (["AZ1", "AZ2", "AZ3", "AZ4", "AZ5"], {"AZ4": {7}}),
      B.split_fire_ids("AZ1, az2 AZ3;AZ4 : 7\nAZ5,"))
long_fire = "CALKR COMPLEX OF THE NORTH FORK AND THE SOUTH FORK AND MORE"          # 59 characters
long_name = B.raster_name("RAVG", long_fire, 2021, "cbi4")
check("a raster's name: a long fire name is shortened, and the year and the product stay at the end",
      len(long_name) <= 60 and long_name.endswith("_2021_cbi4") and long_name.startswith("RAVG_CALKR_COMPLEX"), long_name)
check("... and a name that fits is as it always was",
      B.raster_name("MTBS", "O'NEIL EAST", 2020, "severity") == "MTBS_O_NEIL_EAST_2020_severity"
      and B.raster_name("MTBS", "X", None, "severity") == "MTBS_X_severity"
      and B.raster_name("BAER", "2 MILE", 2019, "sbs") == "BAER_2_MILE_2019_sbs"
      and B.raster_name("MTBS", None, 2019, "severity") == "MTBS_fire_2019_severity",
      (B.raster_name("MTBS", "O'NEIL EAST", 2020, "severity"), B.raster_name("MTBS", "X", None, "severity"),
       B.raster_name("BAER", "2 MILE", 2019, "sbs"), B.raster_name("MTBS", None, 2019, "severity")))

# ---- a server that says no, or that asks for time
portal = fresh()
with pointed(B, PAUSE=0.0):
    web.answer("/geoserver/limit", status=429, body="slow down", headers={"Retry-After": "120"})
    e = error_of(lambda: B._read(web.url + "geoserver/limit"))
    check("a server that says requests are limited (429) is not asked again, and the error gives the time it asks for",
          isinstance(e, B.FireError) and e.status == 429 and "limiting requests" in str(e) and "2 minutes" in str(e)
          and len(web.asked("/geoserver/limit")) == 1 and clock.slept == [],
          (repr(e), len(web.asked("/geoserver/limit")), clock.slept))
    web.forget()
    del clock.slept[:]
    web.answer("/geoserver/wait", status=503, body="busy", headers={"Retry-After": "30"}, times=1)
    web.answer("/geoserver/wait", body="ok")
    check("a busy server that asks for 30 seconds is given them before it is asked again",
          B._read(web.url + "geoserver/wait")[0] == b"ok" and clock.slept == [30.0], clock.slept)
    web.forget()
    del clock.slept[:]
    web.answer("/geoserver/hour", status=503, body="busy", headers={"Retry-After": "3600"})
    e = error_of(lambda: B._read(web.url + "geoserver/hour"))
    check("a busy server that asks for an hour is not waited for and not asked again: the error gives the time",
          isinstance(e, B.FireError) and len(web.asked("/geoserver/hour")) == 1 and clock.slept == [] and "60 minutes" in str(e),
          (repr(e), len(web.asked("/geoserver/hour")), clock.slept))
with pointed(B, PAUSE=0.5):
    web.forget()
    del clock.slept[:]
    B._last[0] = 0.0

    def slow(q):
        clock.now += 3.0                       # as if the answer took three seconds
        return 200, {}, "pong"

    web.answer("/geoserver/slow", handler=slow)
    B._read(web.url + "geoserver/slow")
    B._read(web.url + "geoserver/slow")
    check("the half second between two requests is counted from the END of an answer: an answer that took three seconds "
          "is still followed by the pause", len(clock.slept) == 1 and 0.45 <= clock.slept[0] <= 0.5, clock.slept)
notes_w = []
del clock.slept[:]
state = getattr(B, "_RUN", None)
if state is not None:
    state.update(cancelled=lambda: len(clock.slept) >= 2, warn=notes_w.append)
e = error_of(lambda: B._wait(30.0, "the.server"))
check("a wait for a busy server during a run: said in a warning, taken a second at a time, and ended by Cancel",
      isinstance(e, B.Cancelled) and clock.slept == [1.0, 1.0] and any("30 seconds" in n and "Cancel" in n for n in notes_w),
      (repr(e), clock.slept, notes_w))
if state is not None:
    state.update(cancelled=None, warn=None)

# ---- whole runs
portal = fresh()
portal.fires = [f0, other]
r, o, m = run(fire_ids="AZ3525811164320190721, AZ3300011100020200601")
check("a run with two fire IDs separated by a comma finds both fires", isinstance(r, dict) and r["written"] == 2,
      (repr(r), m.warnings))
portal = fresh()
portal.fires = [f0, other]
r, o, m = run(fire_ids="AZ3525811164320190721; AZ9999911100020200601")
check("a fire ID that the catalog does not hold: the run goes on with the other, and a warning names the one that "
      "brought no fire",
      isinstance(r, dict) and r["written"] == 1
      and any("AZ9999911100020200601" in w and "AZ3525811164320190721" not in w for w in m.warnings), m.warnings)
portal = fresh()
portal.fires = [f0]
r, o, m = run(fire_ids="AZ9999911100020200601")
check("no fire for the fire ID given: the warning speaks of the ID, not of the size of fires",
      isinstance(r, dict) and r["written"] == 0 and m.warned("No MTBS fire matches, so the output is empty.")
      and not m.warned("1,000 acres") and m.warned("AZ9999911100020200601"), m.warnings)
check("after a run the engine keeps no hold on the run's Cancel or its messages, nor on what a server said",
      getattr(B, "_RUN", None) == {"cancelled": None, "warn": None, "refused": None}, getattr(B, "_RUN", None))
portal = fresh()
r, o, m = run(year_from=this_year + 1, year_to=this_year + 1)
check("a first year of next year: the run says that the catalog holds no fire of that year yet, and does not give the "
      "years the wrong way round",
      isinstance(r, dict) and r["written"] == 0 and m.warned("is later than this year")
      and not any("%d to %d" % (this_year + 1, this_year) in s for s in m.lines + m.warnings), (m.lines, m.warnings))
portal = fresh()
portal.fires = [fire(7, name="HAYWIRE", event="AZ3530011150020220612", year=2022, map_prog="BAER", mod_t=999,
                     incgreen_t=999, low_t=-999, high_t=110)]
r, o, m = run(program="BAER", year_from=2022)
h7 = table(o)[0] if isinstance(r, dict) and r["written"] else {}
check("the catalog's other marks for 'no value' in a threshold (999 and -999) are left empty, as 9999 is, and a real "
      "threshold stays",
      [h7.get(k) for k in ("greenness_t", "low_t", "moderate_t", "high_t")] == [None, None, 110, None],
      [h7.get(k) for k in ("greenness_t", "low_t", "moderate_t", "high_t")])
portal = fresh()
flames = "\U0001F525" * 40                      # 40 characters, and 80 of the units a geodatabase counts
portal.fires = [fire(8, name="EMBER", event="AZ3530011150020230612", year=2023, irwinid=flames)]
r, o, m = run(year_from=2023)
t8 = table(o)[0] if isinstance(r, dict) and r["written"] else {}
check("text that fits its field by characters and not by the units a geodatabase counts: cut to fit and said, not a "
      "failed run", isinstance(r, dict) and t8.get("irwin_id") == "\U0001F525" * 30 and m.warned("1 value in irwin_id"),
      (repr(r), t8.get("irwin_id"), m.warnings))

# a study area across 180 degrees of longitude
portal = fresh()
portal.fires = [f0]
r, o, m = run(extent=arcpy.Extent(170.0, 50.0, 190.0, 60.0, spatial_reference=arcpy.SpatialReference(4326)), year_from=2019)
asked_b = sorted(re.search(r"BBOX\(geom,([-\d.]+),[-\d.]+,([-\d.]+),", a.one("cql_filter")).groups()
                 for a in web.asked("/geoserver/wfs") if "BBOX(" in (a.one("cql_filter") or ""))
check("a study area across 180 degrees of longitude: the catalog is asked for its two parts, not for the whole band of "
      "latitude round the world",
      isinstance(r, dict) and asked_b == [("-180.000000", "-170.000000"), ("170.000000", "180.000000")], (repr(r), asked_b))

# the image service says that requests are limited
web.forget()
del clock.slept[:]
B._last[0] = 0.0
web.answer("/images/", status=429, body="slow down", headers={"Retry-After": "600"})
portal = FakePortal(web)
portal.fires = [fire(i, name="LIMIT %d" % i, event="CA%017d" % i, year=2020, map_prog="RAVG") for i in (21, 22, 23)]
r, o, m = run(program="RAVG", year_from=2020, products=[list(B.PROGRAMS["RAVG"]["products"])[0]], raster_workspace=ras_gdb)
asked_i = len(web.asked("/images/"))
check("the image service says that requests are limited (429): it is asked ONCE in the run and not again for every "
      "raster, and the perimeters are still written",
      isinstance(r, dict) and r["written"] == 3 and r["rasters"] == [] and asked_i == 1, (repr(r), asked_i))
check("... and the run says so, with the time the service asks for and how many rasters were not asked for",
      m.warned("limiting requests") and m.warned("10 minutes") and m.warned("2 more rasters were not asked for"), m.warnings)
web.forget()
web.answer("/geoserver/wfs", status=429, body="slow down")
portal = FakePortal(web)
r, o, m = run(year_from=2019)
check("the catalog says that requests are limited: the run stops in the words for a limit, after one request",
      isinstance(r, B.FireError) and "limiting requests" in str(r) and len(web.asked("/geoserver/wfs")) == 1,
      (repr(r), len(web.asked("/geoserver/wfs"))))

# ---- the portal's own words, when they repeat the address
portal = fresh()
portal.fires = [f0]
portal.queue = {"success": False, "message": "No mail can be sent to %s (given as %s)." % (
    EMAIL.upper(), B.urllib.parse.quote(EMAIL, safe=""))}
r, o, m = run(year_from=2019, bundle_email=EMAIL)
said_all = " | ".join(m.lines + m.warnings).lower()
check("the portal's refusal repeats the address, in capitals and URL-encoded: the warning gives its words without the "
      "address", isinstance(r, dict) and m.warned("THE REQUEST FOR THE DATA BUNDLES WAS NOT MADE")
      and m.warned("No mail can be sent to the address you gave (given as the address you gave).")
      and "your_location" not in said_all and "your_address" not in said_all, m.warnings)
portal = fresh()
portal.fires = [f0]
portal.queue = {"success": False, "message": "Rejected: your_address (at) your_location.com"}
r, o, m = run(year_from=2019, bundle_email=EMAIL)
said_all = " | ".join(m.lines + m.warnings).lower()
check("... and when the address is there in a form the tool does not know, the portal's words are not shown at all",
      isinstance(r, dict) and m.warned("THE REQUEST FOR THE DATA BUNDLES WAS NOT MADE") and m.warned("because they repeat the address")
      and "your_location" not in said_all, m.warnings)

check("at the end: every request found an answer prepared", web.unanswered == [], web.unanswered)
# ---- the rasters of a run in group layers, fire by fire (Jeff, 27 December 2026) -----------------------
class FakeLayer:
    def __init__(self, name, source=None, group=False, parent=None, broken=False):
        self.name, self._source, self.isGroupLayer, self._broken = name, source, group, broken
        self.longName = parent + "\\" + name if parent else name

    def supports(self, what):
        return what == "DATASOURCE" and self._source is not None

    @property
    def dataSource(self):
        if self._broken:
            raise RuntimeError("the layer's source cannot be read")
        return self._source


class FakeMap:
    """What a Map of arcpy.mp does when a layer file is put into it, as far as show_plan uses it. The layer
    file itself is read by ArcGIS (arcpy.mp.LayerFile), so the file this tool writes is one ArcGIS takes.
    (The engine was also run against ArcGIS itself, on maps made for it in a copy of a project, on
    27 December 2026.)"""
    def __init__(self, layers, refuse_insert=False, takes="all", late=0, refuse_remove=False):
        # takes: "all"; "nothing" (the layer file is taken without an error and nothing is put in); or the
        # name of a group whose rasters are not put in. late: the layers are there only at that listing
        # after the file was taken.
        self.layers, self.calls, self.refuse_insert = list(layers), [], refuse_insert
        self.takes, self.late, self.pending, self.refuse_remove, self.name = takes, late, [], refuse_remove, "stand-in"

    def listLayers(self):
        if self.pending:
            self.late -= 1
            if self.late <= 0:
                for reference, new in self.pending:
                    at = self.layers.index(reference) if reference in self.layers else 0
                    self.layers[at:at] = new
                self.pending = []
        return list(self.layers)

    def _put(self, reference, layer_file, how):
        sources = dict((x.name, x._source) for x in self.layers if x._source and "\\" not in x.longName)
        new = []
        for x in layer_file.listLayers():
            name = x.longName.split("\\")[-1]
            new.append(FakeLayer(name, None if x.isGroupLayer else sources.get(name), group=x.isGroupLayer,
                                 parent="\\".join(x.longName.split("\\")[:-1])))
        if self.takes == "nothing":
            new = []
        elif self.takes != "all":
            new = [x for x in new if ("\\" + self.takes + "\\") not in ("\\" + x.longName)]
        self.calls.append((how, [x.longName for x in new]))
        if self.late > 0:
            self.pending.append((reference, new))
        else:
            at = self.layers.index(reference) if reference is not None else 0
            self.layers[at:at] = new

    def insertLayer(self, reference, layer_file, position="BEFORE"):
        if self.refuse_insert:
            raise RuntimeError("insertLayer refused")
        self._put(reference, layer_file, "insert " + position)

    def addLayer(self, layer_file, position="AUTO_ARRANGE"):
        self._put(None, layer_file, "add " + position)

    def removeLayer(self, lyr):
        if self.refuse_remove:
            raise RuntimeError("removeLayer refused")
        self.layers.remove(lyr)
        self.calls.append(("remove", lyr.name))


def fake_definition(lyr):
    """A raster layer as a layer file holds one, as far as ArcGIS needs it to list the layer."""
    folder, name = os.path.split(lyr.dataSource)
    return {"type": "CIMRasterLayer", "name": lyr.name, "uRI": "CIMPATH=map/" + lyr.name.lower() + ".json",
            "expanded": True, "layerType": "Operational", "showLegends": True, "visibility": True,
            "dataConnection": {"type": "CIMStandardDataConnection", "workspaceConnectionString": "DATABASE=" + folder,
                               "workspaceFactory": "FileGDB", "dataset": name, "datasetType": "esriDTRasterDataset"}}


OUT = r"C:\out\fires.gdb"


def fire_rasters(name, year, products):
    return [os.path.join(OUT, "RAVG_%s_%d_%s" % (name, year, p)) for p in products]


DAY = datetime.date(2026, 12, 27)
GROUP = "RAVG Download 27 Dec 2026"
check("group name: the two names Jeff gave, word for word",
      B.group_name("RAVG", B.DOWNLOAD, DAY) == GROUP
      and B.group_name("RAVG", B.EXTRACTION, DAY) == "RAVG Bundle Extraction 27 Dec 2026",
      (B.group_name("RAVG", B.DOWNLOAD, DAY), B.group_name("RAVG", B.EXTRACTION, DAY)))
check("group name: the day has no leading zero, the month is in English, a run of no single program is named "
      "'Burn Severity', and with no day given it is today",
      B.group_name("MTBS", B.DOWNLOAD, datetime.date(2027, 1, 5)) == "MTBS Download 5 Jan 2027"
      and B.group_name("", B.EXTRACTION, datetime.date(2027, 8, 9)) == "Burn Severity Bundle Extraction 9 Aug 2027"
      and B.group_name("BAER", B.DOWNLOAD) == B.group_name("BAER", B.DOWNLOAD, datetime.date.today()),
      B.group_name("", B.EXTRACTION, datetime.date(2027, 8, 9)))
check("the program of a run's rasters: the one whose name begins every raster's name (not a folder's), in a "
      "geodatabase or a folder; 'Burn Severity' for several programs, for a name of none, and for no raster",
      B.program_of([r"C:\a\x.gdb\RAVG_A_2014_ba7", "C:/a/ravg_b_2015_cc5.tif"]) == "RAVG"
      and B.program_of([r"C:\RAVG\MTBS_A_2019_dnbr6.tif"]) == "MTBS"
      and B.program_of([r"C:\a\MTBS_A_2019_dnbr6.tif", r"C:\a\RAVG_A_2014_ba7.tif"]) == "Burn Severity"
      and B.program_of([r"C:\a\RAVG_A_2014_ba7.tif", r"C:\a\zones.tif"]) == "Burn Severity"
      and B.program_of([]) == "Burn Severity",
      [B.program_of(x) for x in (["C:/a/ravg_b_2015_cc5.tif"], [r"C:\RAVG\MTBS_A_2019_dnbr6.tif"], [])])
VOL = fire_rasters("VOLUNTEER", 2023, ["dnbr", "dnbr_ba7", "dnbr_cc5"])
SPR = fire_rasters("SPRINGS", 2015, ["dnbr", "dnbr_cc5"])
BOLT = fire_rasters("BOLT", 2011, ["dnbr"])
ENTRIES = ([("AZ3", "VOLUNTEER", 2023, p) for p in VOL] + [("AZ2", "SPRINGS", 2015, p) for p in SPR]
           + [("AZ1", "BOLT", 2011, p) for p in BOLT])
G3 = B.rasters_by_fire(ENTRIES)
check("the rasters of a run by fire: one entry for each fire, named for the fire and its year, in the order of the "
      "names, each with its rasters in the run's order",
      G3 == [("BOLT 2011", BOLT), ("SPRINGS 2015", SPR), ("VOLUNTEER 2023", VOL)], G3)
check("by fire: two assessments of one fire are one fire (it is told by its ID, in any letters), a raster named twice "
      "is there once, and two fires of one name and year each have their ID in the label; a fire with no year or no "
      "name still has a label",
      B.rasters_by_fire([("ca1", "CAMP", 2019, "a"), ("CA1", "CAMP", 2019, "b"), ("CA1", "CAMP", 2019, "a"),
                     ("OR9", "camp", 2019, "c"), ("", "LONE", None, "d"), ("NV5", "", 2020, "e"), ("NV6", None, None, "f")])
      == [("2020", ["e"]), ("CAMP 2019 (CA1)", ["a", "b"]), ("camp 2019 (OR9)", ["c"]), ("LONE", ["d"]), ("NV6", ["f"])]
      and B.rasters_by_fire([]) == [] and B.rasters_by_fire(None) == [],
      B.rasters_by_fire([("ca1", "CAMP", 2019, "a"), ("CA1", "CAMP", 2019, "b"), ("CA1", "CAMP", 2019, "a"),
                     ("OR9", "camp", 2019, "c"), ("", "LONE", None, "d"), ("NV5", "", 2020, "e"), ("NV6", None, None, "f")]))
P3 = B.layer_plan(G3, GROUP)
check("the plan, more than 2 fires: one group for the whole run, named for the tool and the day; inside it a group "
      "for each fire with several rasters (the last raster on top, as ArcGIS stacks a run's outputs) and the single "
      "raster of a fire that has only one",
      B.GROUP_FIRES_OVER == 2 and P3 == {"outer": GROUP, "items": [("layer", BOLT[0]), ("group", "SPRINGS 2015", SPR[::-1]),
                                                                   ("group", "VOLUNTEER 2023", VOL[::-1])]}, P3)
check("the plan, 2 fires or 1: no group for the run; a fire with several rasters has its group, and the single raster "
      "of a fire is left as ArcGIS adds it",
      B.layer_plan(G3[1:], GROUP) == {"outer": None, "items": [("group", "SPRINGS 2015", SPR[::-1]),
                                                               ("group", "VOLUNTEER 2023", VOL[::-1])]}
      and B.layer_plan(G3[:2], GROUP) == {"outer": None, "items": [("group", "SPRINGS 2015", SPR[::-1])]}
      and B.layer_plan(G3[2:], GROUP) == {"outer": None, "items": [("group", "VOLUNTEER 2023", VOL[::-1])]},
      (B.layer_plan(G3[1:], GROUP), B.layer_plan(G3[:2], GROUP)))
ONES = [("F%d 2019" % i, [os.path.join(OUT, "MTBS_F%d_2019_severity" % i)]) for i in range(4)]
check("the plan, fires of one raster each: 3 or more go into the group of the run as single layers; 1 or 2 are left "
      "alone, and so is a run with no raster",
      B.layer_plan(ONES[:3], "x") == {"outer": "x", "items": [("layer", p[0]) for _l, p in ONES[:3]]}
      and B.layer_plan(ONES[:2], "x") is None and B.layer_plan(ONES[:1], "x") is None
      and B.layer_plan([], "x") is None and B.layer_plan(None, "x") is None, B.layer_plan(ONES[:3], "x"))
DEFS = dict((B._same_path(p), fake_definition(FakeLayer(os.path.basename(p), p))) for p in VOL + SPR + BOLT)
docs, used = B.layer_documents(P3, DEFS, {"version": "3.8.0", "build": 4371}, taken=())
doc = docs[0][1] if docs else {}
by_uri = dict((d["uRI"], d) for d in doc.get("layerDefinitions", []))
top = by_uri.get((doc.get("layers") or [None])[0], {})
kids = [by_uri[u] for u in top.get("layers", [])]
check("the layer file, more than 2 fires: ONE document with one layer at its top, the group of the run, open and "
      "visible; under it the fires' groups, CLOSED and visible, and the single raster; every layer has an address of "
      "its own, and every raster of the plan is in it once",
      len(docs) == 1 and docs[0][0] == GROUP and doc.get("type") == "CIMLayerDocument" and doc.get("version") == "3.8.0"
      and doc.get("build") == 4371 and len(doc["layers"]) == 1 and top.get("type") == "CIMGroupLayer"
      and top.get("name") == GROUP and top.get("expanded") is True and top.get("visibility") is True
      and [(k["type"], k["name"], k.get("expanded"), k.get("visibility")) for k in kids]
      == [("CIMRasterLayer", "RAVG_BOLT_2011_dnbr", True, True), ("CIMGroupLayer", "SPRINGS 2015", False, True),
          ("CIMGroupLayer", "VOLUNTEER 2023", False, True)]
      and [by_uri[u]["name"] for u in kids[2]["layers"]] == [os.path.basename(p) for p in VOL[::-1]]
      and len(by_uri) == len(doc["layerDefinitions"]) == 9 and sorted(used) == sorted(VOL + SPR + BOLT),
      (docs and docs[0][0], [(k.get("type"), k.get("name"), k.get("expanded")) for k in kids], len(by_uri)))
check("the layer file: the definition of the map's own layer is not changed by it (the copy gets the new address)",
      all(d["uRI"].startswith("CIMPATH=map/") for d in DEFS.values()), [d["uRI"] for d in DEFS.values()][:2])
docs2, used2 = B.layer_documents(B.layer_plan(G3[1:], GROUP), DEFS, {"version": "3.8.0"}, taken=())
check("the layer file, 2 fires: one document for each fire's group, each with the fire's group at its top",
      [n for n, _d in docs2] == ["SPRINGS 2015", "VOLUNTEER 2023"]
      and all(len(d["layers"]) == 1 and [x for x in d["layerDefinitions"] if x["uRI"] == d["layers"][0]][0]["expanded"]
              is False for _n, d in docs2) and sorted(used2) == sorted(VOL + SPR), ([n for n, _d in docs2], used2))
fewer = dict((k, v) for k, v in DEFS.items() if k not in [B._same_path(p) for p in SPR + VOL[:1]])
docs3, used3 = B.layer_documents(P3, fewer, {"version": "3.8.0"}, taken=(GROUP, GROUP + " (2)"))
tree3 = dict((d["uRI"], d) for d in docs3[0][1]["layerDefinitions"])
check("the layer file: a raster the map does not hold is left out, a fire's group that would be empty is not made, "
      "and a group of the run whose name is taken gets the next number",
      docs3[0][0] == GROUP + " (3)" and sorted(used3) == sorted(VOL[1:] + BOLT)
      and sorted(d["name"] for d in tree3.values() if d["type"] == "CIMGroupLayer") == [GROUP + " (3)", "VOLUNTEER 2023"],
      (docs3[0][0], used3))
check("the layer file: with no raster of the plan in the map there is no document",
      B.layer_documents(P3, {}, {"version": "3.8.0"}) == ([], []), B.layer_documents(P3, {}, {"version": "3.8.0"}))

# the map: show_plan against a stand-in map; the layer file is read by ArcGIS itself
REAL_DEFINITION, REAL_HEAD = B._definition_of, B._document_head
B._definition_of, B._document_head = fake_definition, (lambda: {"version": "3.8.0", "build": 4371})
NOTES = os.path.join(work, "layer notes")
os.makedirs(NOTES)
REAL_WAIT, B.NOTE_FOLDER, B.WAIT_FOR_LAYERS = B.WAIT_FOR_LAYERS, NOTES, 0.0


def notes():
    """(the note of the last run, the names of the notes of runs that went wrong)"""
    last = os.path.join(NOTES, B.NOTE_NAME + "last.txt")
    return ((open(last, encoding="utf-8").read() if os.path.exists(last) else ""),
            sorted(n for n in os.listdir(NOTES) if n != B.NOTE_NAME + "last.txt"))


def single_layers(paths, other_slashes=False):
    # (ArcGIS may give a path in other letters and with other slashes than the tool wrote it in)
    return [FakeLayer(os.path.basename(p), p.upper().replace("\\", "/") if other_slashes else p) for p in paths]


def top_names(fm):
    return [x.longName for x in fm.layers if "\\" not in x.longName]


PERIM = FakeLayer("RAVG_fires", os.path.join(OUT, "RAVG_fires"))
OTHER = FakeLayer("other raster", r"C:\elsewhere\dem.tif")
fm = FakeMap([PERIM] + single_layers(BOLT) + single_layers(SPR[::-1], True) + single_layers(VOL[::-1])
             + [OTHER, FakeLayer("My fires", group=True), FakeLayer("RAVG_VOLUNTEER_2023_dnbr", VOL[0], parent="My fires"),
                FakeLayer("World Topographic Map"), FakeLayer("broken", VOL[1], broken=True)])
B.keep_plan(G3, GROUP)
got = B.show_plan(the_map=fm)
check("in the map, more than 2 fires: the group of the run stands where ArcGIS had put the first of the rasters "
      "(under the perimeters), with the fires' groups and the single raster in it; the single layers are gone; the "
      "perimeters, a raster of another run, a layer the user keeps in a group of their own, a layer with no data "
      "source and one whose source cannot be read stay where they are",
      got == [GROUP] and [x.longName for x in fm.layers]
      == ["RAVG_fires", GROUP, GROUP + "\\RAVG_BOLT_2011_dnbr", GROUP + "\\SPRINGS 2015"]
      + [GROUP + "\\SPRINGS 2015\\" + os.path.basename(p) for p in SPR[::-1]] + [GROUP + "\\VOLUNTEER 2023"]
      + [GROUP + "\\VOLUNTEER 2023\\" + os.path.basename(p) for p in VOL[::-1]]
      + ["other raster", "My fires", "My fires\\RAVG_VOLUNTEER_2023_dnbr", "World Topographic Map", "broken"],
      (got, [x.longName for x in fm.layers]))
check("in the map: the layer file goes in in ONE step, before the single layers are removed (so a file that ArcGIS "
      "does not take leaves the map as it was)",
      [c[0] for c in fm.calls] == ["insert BEFORE"] + ["remove"] * 6 and len(fm.calls[0][1]) == 9, fm.calls)
check("in the map: the plan is used once; a second call does nothing", B.PLAN is None and B.show_plan(the_map=fm) is None
      and len(fm.calls) == 7, fm.calls[7:])
fm2 = FakeMap([PERIM] + single_layers(BOLT) + single_layers(SPR[::-1]) + single_layers(VOL[::-1]))
B.keep_plan(G3[1:], GROUP)
got = B.show_plan(the_map=fm2)
check("in the map, 2 fires: each fire's group at the top of the map, side by side in the order of their names, with no "
      "group for the run", got == ["SPRINGS 2015", "VOLUNTEER 2023"]
      and top_names(fm2) == ["RAVG_fires", "RAVG_BOLT_2011_dnbr", "SPRINGS 2015", "VOLUNTEER 2023"]
      and [c[0] for c in fm2.calls] == ["insert BEFORE"] * 2 + ["remove"] * 5, (got, top_names(fm2), fm2.calls))
fm3 = FakeMap([PERIM, OTHER])
B.keep_plan(G3, GROUP)
check("in the map: where ArcGIS has added none of the run's rasters (its option to add outputs is off), the tool "
      "adds none either", B.show_plan(the_map=fm3) is None and fm3.calls == [] and B.PLAN is None, fm3.calls)
fm4 = FakeMap([FakeLayer(GROUP, group=True)] + single_layers(BOLT + SPR + VOL), refuse_insert=True)
B.keep_plan(G3, GROUP)
got = B.show_plan(the_map=fm4)
check("in the map: a second run on the same day gets a group of its own, named (2); and where the layer file cannot "
      "be put at the rasters' place it is added at the top", got == [GROUP + " (2)"]
      and top_names(fm4) == [GROUP + " (2)", GROUP] and fm4.calls[0][0] == "add TOP", (got, top_names(fm4), fm4.calls[:1]))
fm5 = FakeMap(single_layers(BOLT + SPR + VOL))
B.keep_plan(ONES[:2], GROUP)
check("in the map: a run whose rasters need no group (2 fires of one raster each) changes nothing, and a run that "
      "kept no plan changes nothing", B.PLAN is None and B.show_plan(the_map=fm5) is None and fm5.calls == [], fm5.calls)
check("in the map: a run that went as planned writes the note of the last run only, and it says what was seen",
      notes()[1] == [] and "rasters seen inside the groups: 6 of 6, after 0.0 s" in notes()[0]
      and "single layers removed: 6" in notes()[0] and "thread: " in notes()[0] and "layers now: " in notes()[0],
      (notes()[1], notes()[0][-700:]))
# What Jeff saw in ArcGIS Pro on 27 December 2026: after the first of two runs the rasters were not in the map
# at all, neither as single layers nor in a group. The cause is not known; a run must not lose a layer by it.
fm6 = FakeMap([PERIM] + single_layers(BOLT + SPR + VOL), takes="nothing")
B.keep_plan(G3, GROUP)
got = B.show_plan(the_map=fm6)
check("in the map: a layer file that the map takes without an error and without putting anything in costs NO layer: "
      "every single layer stays where ArcGIS put it, none is removed, and the tool writes down what it saw in a "
      "note of that run's own",
      got is None and top_names(fm6) == ["RAVG_fires"] + [os.path.basename(p) for p in BOLT + SPR + VOL]
      and [c[0] for c in fm6.calls] == ["insert BEFORE"] and len(notes()[1]) == 1
      and "rasters seen inside the groups: 0 of 6" in notes()[0] and "single layers removed: 0" in notes()[0],
      (got, top_names(fm6), fm6.calls, notes()[1], notes()[0][-500:]))
fm7 = FakeMap([PERIM] + single_layers(BOLT + SPR + VOL), takes="SPRINGS 2015")
B.keep_plan(G3, GROUP)
got = B.show_plan(the_map=fm7)
check("in the map: where only part of the layer file arrives (one fire's rasters do not), the single layers of the "
      "rasters that are seen in their groups are removed and the others stay",
      got == [GROUP] and top_names(fm7) == ["RAVG_fires", GROUP] + [os.path.basename(p) for p in SPR]
      and [c for c in fm7.calls if c[0] == "remove"] == [("remove", os.path.basename(p)) for p in BOLT + VOL[::-1]]
      and "rasters seen inside the groups: 4 of 6" in notes()[0],
      (got, top_names(fm7), fm7.calls[1:], notes()[0][-400:]))
fm8 = FakeMap([PERIM] + single_layers(BOLT + SPR + VOL), late=2)
B.keep_plan(G3, GROUP)
B.WAIT_FOR_LAYERS = 1.0
before = len(notes()[1])
got = B.show_plan(the_map=fm8)
B.WAIT_FOR_LAYERS = 0.0
check("in the map: layers that arrive a moment after the file was taken are waited for, and then the single layers "
      "are removed as planned", got == [GROUP] and top_names(fm8) == ["RAVG_fires", GROUP]
      and len(notes()[1]) == before and "rasters seen inside the groups: 6 of 6, after 0.25 s" in notes()[0],
      (got, top_names(fm8), notes()[0][-400:]))
fm9 = FakeMap([PERIM] + single_layers(BOLT + SPR + VOL), refuse_remove=True)
B.keep_plan(G3, GROUP)
try:
    got = B.show_plan(the_map=fm9)
except RuntimeError as e:
    got = e
check("in the map: an error on the way is handed on (the tool swallows it) and is in the note of that run",
      isinstance(got, RuntimeError) and len(notes()[1]) == before + 1 and "removeLayer refused" in notes()[0]
      and "Traceback" in notes()[0], (got, notes()[1], notes()[0][-300:]))
B._definition_of, B._document_head = REAL_DEFINITION, REAL_HEAD
B.NOTE_FOLDER, B.WAIT_FOR_LAYERS = None, REAL_WAIT
check("the version of a layer file is that of this ArcGIS Pro, with a 0 for its third number, and its build is a number",
      re.match(r"^\d+\.\d+\.0$", B._document_head().get("version", "")) is not None
      and isinstance(B._document_head().get("build"), int), B._document_head())

check("at the end: nothing tried to reach another computer", guard.attempts == [], guard.attempts)
point.__exit__(None, None, None)
B.PAUSE = 0.5
check("at the end: the engine's own addresses are put back", B.GEOSERVER == "https://edcintl.cr.usgs.gov/geoserver/"
      and B.QUEUE == "https://burnseverity.cr.usgs.gov/downloads/addQueue.php")
web.close()
guard.stop()

print("\n%d passed, %d failed%s" % (passed, failed, " (and %d known faults not yet fixed)" % known if known else ""))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
