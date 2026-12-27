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

"""GBIF Species Occurrences (gbif_occurrences.py): all three methods, a
direct fetch, a requested download and an existing download. Nothing here
touches GBIF, any account or the internet. A stand-in service on this
computer (stand_in_service.py) answers in GBIF's form with made-up records;
a guard stops any attempt to reach another computer; the stored sign-in is
replaced by a made-up one ("maria"), so Windows Credential Manager is never
read; and the engine's waits run against a clock of the test's own.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" gbif_occurrences_test.py
"""
import base64
import io
import json
import math
import os
import random
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
import arcpy  # noqa: E402
import gbif_occurrences as G  # noqa: E402
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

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
    except Exception as e:                                            # noqa: BLE001
        return e


def refused(name, fn, has, status=None):
    e = error_of(fn)
    check(name, isinstance(e, G.GbifError) and has in str(e) and (status is None or e.status == status),
          "%s: %s" % (type(e).__name__, e))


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

    def everything(self):
        return "\n".join(self.lines + self.warnings)


class Clock:
    """Stands in for the engine's ``time``: sleeping takes no time and is written down."""

    def __init__(self):
        self.now = 5000.0
        self.slept = []

    def time(self):
        self.now += 0.001
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(float(seconds), 3))
        self.now += float(seconds)


USER, PASSWORD = "maria", "not-a-real-password-7Q"
BASIC = "Basic " + base64.b64encode(("%s:%s" % (USER, PASSWORD)).encode()).decode()
KEY = "0012345-260101123456789"
DOI = "10.15468/dl.abc123"
DS1, DS2 = "50c9509d-22c7-4a22-a47d-8c48425ef4a7", "8a863029-f435-446a-821e-275f4f641165"
TITLES = {DS1: "iNaturalist Research-grade Observations", DS2: "Museum of Northern Arizona & Friends"}


def record(i, lat=35.2, lon=-111.6, ds=DS1, **over):
    """One record as GBIF's search service gives it (numbers are numbers there)."""
    o = {"key": 4011000000 + i, "datasetKey": ds, "scientificName": "Antilocapra americana (Ord, 1815)",
         "species": "Antilocapra americana", "taxonRank": "SPECIES", "kingdom": "Animalia", "phylum": "Chordata",
         "class": "Mammalia", "order": "Artiodactyla", "family": "Antilocapridae", "genus": "Antilocapra",
         "taxonKey": 2440902, "speciesKey": 2440902, "eventDate": "2023-06-14T09:12:00", "year": 2023, "month": 6,
         "day": 14, "decimalLatitude": lat, "decimalLongitude": lon, "coordinateUncertaintyInMeters": 25.0,
         "elevation": 2100.5, "individualCount": 2, "basisOfRecord": "HUMAN_OBSERVATION", "occurrenceStatus": "DETECTED",
         "countryCode": "US", "stateProvince": "Arizona", "county": "Coconino", "locality": "north of Flagstaff",
         "recordedBy": "Maria Lopez|J. Smith", "identifiedBy": "Maria Lopez", "license": "CC_BY_NC_4_0",
         "datasetName": "the record's own name for its source", "iucnRedListCategory": "LC",
         "issues": ["COORDINATE_ROUNDED", "CONTINENT_DERIVED_FROM_COORDINATES"],
         "media": [{"type": "Sound", "identifier": "https://example.org/a.mp3"},
                   {"type": "StillImage", "identifier": "https://example.org/photo_%d.jpg" % i}],
         "extensions": {"something": [1, 2]}, "isSequenced": False, "lastInterpreted": "2024-01-01T00:00:00"}
    if lat is None:
        del o["decimalLatitude"], o["decimalLongitude"]
    o.update(over)
    return o


def asked_keys(pred):
    """The taxon keys that a predicate asks for."""
    if not isinstance(pred, dict):
        return []
    if pred.get("key") == "TAXON_KEY":
        return [pred["value"]] if "value" in pred else list(pred.get("values") or [])
    return [k for p in pred.get("predicates") or [] for k in asked_keys(p)]


class FakeGbif:
    """What the stand-in answers."""

    def __init__(self, web):
        self.web = web
        self.records = []
        self.says_count = None
        self.count_of = {}               # taxon key -> what a count that asks for that key ALONE says
        self.statuses = ["SUCCEEDED"]    # what the download's status is, poll after poll (the last one stays)
        self.polls = 0
        self.zip_bytes = b""
        self.account_ok = True
        self.requested = []
        self.cancelled = []
        self.format = "DWCA"
        web.answer("/v1/occurrence/search/predicate", handler=self.search, method="POST")
        web.answer("/v2/taxon/", handler=self.taxon)
        web.answer("/v2/species/match", handler=self.match)
        web.answer("/v1/dataset/", handler=self.dataset)
        web.answer("/v1/occurrence/download/request/", handler=self.cancel, method="DELETE")
        web.answer(lambda q: q.path == "/v1/occurrence/download/request", handler=self.request, method="POST")
        web.answer(lambda q: q.path.endswith("/citation"), handler=self.cite)
        web.answer(lambda q: q.path.endswith("/datasets"), handler=self.datasets)
        web.answer("/files/", handler=lambda q: (200, {"Content-Type": "application/zip"}, self.zip_bytes))
        web.answer("/v1/occurrence/download/", handler=self.status)

    def search(self, q):
        b = q.json()
        limit, offset = int(b["limit"]), int(b["offset"])
        total = len(self.records) if self.says_count is None else self.says_count
        keys = asked_keys(b.get("predicate"))
        if limit == 0 and len(keys) == 1 and keys[0] in self.count_of:
            total = self.count_of[keys[0]]
        return {"offset": offset, "limit": limit, "endOfRecords": offset + limit >= len(self.records), "count": total,
                "results": self.records[offset:offset + limit]}

    def taxon(self, q):
        key = q.path.rsplit("/", 1)[1]
        if key == "2440902":
            return {"key": 2440902, "scientificName": "Antilocapra americana (Ord, 1815)", "taxonRank": "SPECIES"}
        if key == "359":
            return {"key": 359, "scientificName": "Mammalia", "taxonRank": "CLASS"}
        if key == "2435104":                       # GBIF's own answer for this key, 25 December 2026
            return {"taxonID": "2435104", "scientificName": "Felis concolor", "scientificNameAuthorship": "Linnaeus, 1771",
                    "taxonRank": "SPECIES", "label": "<i>Felis concolor</i> Linnaeus, 1771", "datasetKey": G.BACKBONE,
                    "acceptedNameUsageID": "2435099", "taxonomicStatus": "SYNONYM", "nomenclaturalCode": "ZOOLOGICAL"}
        if key == "2435099":
            return {"taxonID": "2435099", "scientificName": "Puma concolor", "scientificNameAuthorship": "(Linnaeus, 1771)",
                    "taxonRank": "SPECIES", "datasetKey": G.BACKBONE, "taxonomicStatus": "ACCEPTED"}
        return 404, {}, "Entity not found"

    def match(self, q):
        name = (q.one("scientificName") or "").lower()
        if name == "antilocapra americana":
            return {"usage": {"key": 2440902, "name": "Antilocapra americana (Ord, 1815)",
                              "canonicalName": "Antilocapra americana", "rank": "SPECIES"},
                    "diagnostics": {"matchType": "EXACT"}}
        if name == "antilocapra americanna":
            return {"usage": {"key": 2440902, "canonicalName": "Antilocapra americana", "rank": "SPECIES"},
                    "diagnostics": {"matchType": "FUZZY"}}
        puma = {"key": "2435099", "name": "Puma concolor (Linnaeus, 1771)", "canonicalName": "Puma concolor",
                "authorship": "(Linnaeus, 1771)", "rank": "SPECIES", "status": "ACCEPTED"}
        if name == "felis concolor":               # as GBIF answered the reviewers on 23 December 2026
            return {"usage": {"key": "2435104", "name": "Felis concolor Linnaeus, 1771", "canonicalName": "Felis concolor",
                              "authorship": "Linnaeus, 1771", "rank": "SPECIES", "status": "SYNONYM"},
                    "acceptedUsage": dict(puma), "diagnostics": {"matchType": "EXACT", "confidence": 98}, "synonym": True}
        if name in ("puma concolor", "puma concolor (linnaeus, 1771)", "puma concolor, antilocapra americana"):
            # (two names between a comma: GBIF reads the first and calls it an exact match)
            return {"usage": dict(puma), "diagnostics": {"matchType": "EXACT"}, "synonym": False}
        if name == "aus bus":                      # MADE UP: a status GBIF's taxonomy lists, an answer never seen
            return {"usage": {"key": "9000001", "name": "Aus bus Smith, 1900", "canonicalName": "Aus bus",
                              "authorship": "Smith, 1900", "rank": "SPECIES", "status": "PROPARTE_SYNONYM"},
                    "acceptedUsage": dict(puma), "diagnostics": {"matchType": "EXACT"}, "synonym": True}
        if name == "cus dus":                      # MADE UP: called a synonym, with no accepted name given
            return {"usage": {"key": "9000002", "canonicalName": "Cus dus", "rank": "SPECIES", "status": "SYNONYM"},
                    "diagnostics": {"matchType": "EXACT"}, "synonym": True}
        if name == "morus":                        # as GBIF answered during the independent review
            return {"diagnostics": {"matchType": "NONE", "note": "Multiple equal matches for Morus"}}
        if name == "antilocapra nonsensica":
            return {"usage": {"key": 2440901, "canonicalName": "Antilocapra", "rank": "GENUS"},
                    "diagnostics": {"matchType": "HIGHERRANK"}}
        return {"diagnostics": {"matchType": "NONE"}}

    def dataset(self, q):
        key = q.path.rsplit("/", 1)[1]
        return {"key": key, "title": TITLES[key]} if key in TITLES else (404, {}, "Entity not found")

    def request(self, q):
        if q.headers.get("authorization") != BASIC or not self.account_ok:
            return 401, {}, ""
        self.requested.append(q.json())
        return 201, {"Content-Type": "application/json"}, KEY

    def cancel(self, q):
        self.cancelled.append(q.path.rsplit("/", 1)[1])
        return 204, {}, ""

    def status(self, q):
        key = q.path.rsplit("/", 1)[1]
        if key != KEY:
            return 404, {}, "Download not found"
        st = self.statuses[min(self.polls, len(self.statuses) - 1)]
        self.polls += 1
        return {"key": KEY, "doi": DOI, "status": st, "totalRecords": 4, "numberDatasets": 2, "size": len(self.zip_bytes),
                "downloadLink": self.web.url + "files/" + KEY + ".zip", "request": {"format": self.format}}

    def cite(self, q):
        return 200, {"Content-Type": "text/plain"}, "GBIF.org (23 November 2026) GBIF Occurrence Download https://doi.org/%s\n" % DOI

    def datasets(self, q):
        return {"offset": 0, "limit": 100, "endOfRecords": True,
                "results": [{"datasetKey": k, "datasetTitle": t} for k, t in TITLES.items()]}


work = tempfile.mkdtemp(prefix="gbif_test_")
arcpy.env.overwriteOutput = True
gdb = arcpy.management.CreateFileGDB(work, "t.gdb")[0]
web = StandIn()
clock = Clock()
account = [(USER, PASSWORD)]             # what the made-up credential store holds; [None] is "no sign-in stored"
env_before = dict((k, os.environ.pop(k, None)) for k in ("GBIF_USER", "GBIF_PWD"))


def fresh():
    web.forget()
    del clock.slept[:]
    account[0] = (USER, PASSWORD)
    return FakeGbif(web)


point = pointed(G, V1=web.url + "v1/", V2=web.url + "v2/", time=clock,
                _read_windows_credential=lambda target: account[0] if target == G.CREDENTIAL_TARGET else None)
point.__enter__()

# =========================================================================================================
#  1. small pieces
# =========================================================================================================
check("numbers in words", (G.n0(1234567), G.span(45), G.span(600), G.span(7200), G.size_words(900), G.size_words(2048),
                           G.size_words(5 * 1024 ** 2), G.size_words(3 * 1024 ** 3))
      == ("1,234,567", "45 seconds", "10 minutes", "2.0 hours", "900 bytes", "2 KB", "5.0 MB", "3.00 GB"))
check("a time of one second is singular, and no other time is (24 December 2026: 'worked out in 1 seconds')",
      (G.span(0.2), G.span(0.6), G.span(1), G.span(1.4), G.span(1.6), G.span(2), G.span(89), G.span(90), G.span(5369),
       G.span(5370))
      == ("0 seconds", "1 second", "1 second", "1 second", "2 seconds", "2 seconds", "89 seconds", "2 minutes",
          "89 minutes", "1.5 hours")
      and not any(G.span(x / 4.0).startswith(("1 seconds", "1 minutes", "1.0 hours", "1 hours"))
                  for x in range(0, 120000)),
      [G.span(v) for v in (0.2, 0.6, 1, 1.4, 1.6, 2, 89, 90, 5369, 5370)])
check("coordinates are written to six decimals of a degree, without trailing zeros",
      [G._num(v) for v in (-111.6, 35, 35.1234567, 0.0000001, 180.0, -0.5)] == ["-111.6", "35", "35.123457", "0", "180", "-0.5"],
      [G._num(v) for v in (-111.6, 35, 35.1234567, 0.0000001, 180.0, -0.5)])
check("a list typed into a box: semicolons and new lines, quotes and blanks dropped",
      G.split_list(' "Antilocapra americana" ; 2440902\n\n ;Puma ') == ["Antilocapra americana", "2440902", "Puma"])
check("several people in one field are separated the same way whichever route the record came by",
      G.people_list("Maria Lopez|J. Smith") == "Maria Lopez; J. Smith" and G.people_list("A ; B;C") == "A; B; C"
      and G.people_list("Just One") == "Just One")
check("a license is given as its web address, whichever form GBIF sent",
      G.normalize("license", "CC_BY_4_0") == "http://creativecommons.org/licenses/by/4.0/legalcode"
      and G.normalize("license", "http://creativecommons.org/publicdomain/zero/1.0/legalcode")
      == "http://creativecommons.org/publicdomain/zero/1.0/legalcode" and G.normalize("locality", "CC_BY_4_0") == "CC_BY_4_0")
check("licenses in words", (G.license_short("http://creativecommons.org/publicdomain/zero/1.0/legalcode"),
                           G.license_short("http://creativecommons.org/licenses/by/4.0/legalcode"),
                           G.license_short("http://creativecommons.org/licenses/by-nc/4.0/legalcode"), G.license_short(None))
      == ("CC0 (no restriction)", "CC BY (credit required)", "CC BY-NC (credit required, non-commercial use only)", "(not stated)"))
check("text that is a number, and text that is not",
      [G._to_float(t) for t in ("35.5", " -111.25 ", "1e3", ".5", "abc", "", None, "nan", "inf", "12,5")]
      == [35.5, -111.25, 1000.0, 0.5, None, None, None, None, None, None])
wr = G.WriteResult()
check("values are fitted to their fields: whole numbers, decimals, and text cut to length (and counted)",
      (G._convert("I", 0, "2023", wr), G._convert("I", 0, "2.0", wr), G._convert("I", 0, "many", wr),
       G._convert("I", 0, "99999999999", wr), G._convert("D", 0, "25.5", wr), G._convert("D", 0, "about 25", wr),
       G._convert("T", 5, "abcdefgh", wr), G._convert("T", 5, "abc", wr), G._convert("T", 5, "", wr), wr.truncated)
      == (2023, 2, None, None, 25.5, None, "abcde", "abc", None, 1))
check("kinds of record: the default three; none or all of them is no filter",
      G.kinds_to_codes(G.RECORD_KIND_DEFAULT) == ["HUMAN_OBSERVATION", "OBSERVATION", "MACHINE_OBSERVATION", "OCCURRENCE",
                                                  "PRESERVED_SPECIMEN", "MATERIAL_SAMPLE", "MATERIAL_CITATION"]
      and G.kinds_to_codes([]) == [] and G.kinds_to_codes(G.RECORD_KIND_NAMES) == [] and G.kinds_to_codes(["Fossils"]) == ["FOSSIL_SPECIMEN"])
check("errors in words", G.explain(401, "").startswith("GBIF did not accept the user name and password")
      and G.explain(429, "").startswith("GBIF is limiting requests") and G.explain(420, "").startswith("GBIF is limiting requests")
      and G.explain(503, "<html>x</html>") == "GBIF is busy or unavailable right now. Try again in a few minutes."
      and G.explain(400, "Unknown predicate key FOO") == "GBIF returned an error (400). Unknown predicate key FOO"
      and G.explain(413, "") == "GBIF refused the request as too large.")
check("a download's status in words", (G.status_words("SUSPENDED"), G.status_words("KILLED"), G.status_words("FILE_ERASED"),
                                       G.status_words(None), G.status_words("NEW_ONE"))
      == ("waiting its turn", "stopped by GBIF", "erased by GBIF", "unknown", "new_one"))
check("a download's key has GBIF's form", bool(G.KEY_RE.match(KEY)) and not G.KEY_RE.match("12345-26") and not G.KEY_RE.match(KEY + "x"))
check("the output must be a feature class directly in a file geodatabase, with a plain name",
      G.check_output(os.path.join(gdb, "points")) is None and "inside a file geodatabase" in G.check_output(r"C:\data\points.shp")
      and "not inside a feature dataset" in G.check_output(os.path.join(gdb, "fds", "points"))
      and "must start with a letter" in G.check_output(os.path.join(gdb, "2 points")) and G.check_output("") is not None)
check("the fields: 48, each named once, each with a description",
      len(G.FIELDS) == 48 == len(set(G.FIELD_NAMES)) and all(f[1] and f[6] and f[2] in "TID" for f in G.FIELDS))

# ---- rings, hulls and the point-in-polygon test
check("a ring is closed, and a repeated corner dropped",
      G.close_ring([(0, 0), (4, 0), (4, 0), (4, 3)]) == [(0, 0), (4, 0), (4, 3), (0, 0)])
check("signed area: counterclockwise is positive", G.signed_area([(0, 0), (4, 0), (4, 3)]) == 6.0
      and G.signed_area([(0, 0), (4, 3), (4, 0)]) == -6.0)
check("convex hull of a square with points inside and on its sides: the four corners, counterclockwise",
      G.convex_hull([(0, 0), (2, 0), (4, 0), (4, 4), (0, 4), (2, 2), (1, 3), (4, 2), (0, 0)]) == [(0, 0), (4, 0), (4, 4), (0, 4)],
      G.convex_hull([(0, 0), (2, 0), (4, 0), (4, 4), (0, 4), (2, 2), (1, 3), (4, 2), (0, 0)]))
circle = [(-111.0 + 0.5 * math.cos(2 * math.pi * k / 400), 35.0 + 0.5 * math.sin(2 * math.pi * k / 400)) for k in range(400)]
poly, how = G.enclosing_polygon(circle, 40)


def in_convex(poly_, p, tol=1e-9):
    n = len(poly_)
    return all((poly_[(k + 1) % n][0] - poly_[k][0]) * (p[1] - poly_[k][1])
               - (poly_[(k + 1) % n][1] - poly_[k][1]) * (p[0] - poly_[k][0]) >= -tol for k in range(n))


check("a hull of 400 corners cut down to at most 40: a convex polygon that still holds every corner of the hull",
      how == "edges" and 3 <= len(poly) <= 40 and all(in_convex(poly, p) for p in circle), (how, len(poly)))
check("and is only a little larger than the hull (under 3 percent)",
      0 < abs(G.signed_area(poly)) / abs(G.signed_area(circle)) - 1.0 < 0.03, abs(G.signed_area(poly)) / abs(G.signed_area(circle)))
check("a hull that is small enough is used as it is", G.enclosing_polygon(circle[:30], 40) == (circle[:30], "hull"))

HOLED = [[[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)], [(4.0, 4.0), (6.0, 4.0), (6.0, 6.0), (4.0, 6.0)]],
         [[(20.0, 0.0), (25.0, 0.0), (22.5, 7.0)]]]


def plain_inside(polys, x, y):
    """Even-odd, every edge of every ring, each polygon by itself."""
    for rings in polys:
        inside = False
        for ring in rings:
            j = len(ring) - 1
            for i in range(len(ring)):
                (ax, ay), (bx, by) = ring[i], ring[j]
                j = i
                if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                    inside = not inside
        if inside:
            return True
    return False


rnd = random.Random(4)
pts = [(rnd.uniform(-2, 27), rnd.uniform(-2, 12)) for _ in range(20000)]
index = G.PolygonIndex(HOLED)
check("inside or outside: the fast test agrees with the plain one for 20,000 random points, hole and all",
      all(index.contains(x, y) == plain_inside(HOLED, x, y) for x, y in pts))
check("inside or outside: known places", (index.contains(1, 1), index.contains(5, 5), index.contains(22.5, 3),
                                           index.contains(15, 5), index.contains(22.5, 9)) == (True, False, True, False, False))
f = G.GbifFilter()
check("with no study area every place is kept", f.contains(0, 0) is True)

# ---- the filter as GBIF's predicate
f = G.GbifFilter()
check("filter: with nothing chosen, only records that have coordinates",
      f.predicate() == {"type": "equals", "key": "HAS_COORDINATE", "value": "true"}, f.predicate())
f.include_no_coordinates = True
check("filter: records without coordinates wanted too: no condition at all", f.predicate() is None)
f = G.GbifFilter()
f.taxon_keys = ["2440902"]
p1 = f.predicate()
f.taxon_keys = ["2440902", "359"]
p2 = f.predicate()
check("filter: one species is 'equals', several are 'in'",
      p1["predicates"][0] == {"type": "equals", "key": "TAXON_KEY", "value": "2440902"}
      and p2["predicates"][0] == {"type": "in", "key": "TAXON_KEY", "values": ["2440902", "359"]}, (p1, p2))
f = G.GbifFilter()
f.polygons = [[[(0, 0), (0, 10), (10, 10), (10, 0)], [(4, 4), (6, 4), (6, 6), (4, 6)]]]       # outer clockwise, hole counterclockwise
check("filter: the study area as WKT: closed rings, the outer one counterclockwise and the hole clockwise, as GBIF wants",
      f.to_wkt() == "POLYGON((0 0,10 0,10 10,0 10,0 0),(4 4,4 6,6 6,6 4,4 4))", f.to_wkt())
check("filter: a study area is a 'within' condition, and then no separate condition on coordinates",
      f.predicate() == {"type": "within", "geometry": "POLYGON((0 0,10 0,10 10,0 10,0 0),(4 4,4 6,6 6,6 4,4 4))"}, f.predicate())
f.include_no_coordinates = True
check("filter: study area, and records without coordinates too: inside the area OR without coordinates",
      f.predicate() == {"type": "or", "predicates": [{"type": "within", "geometry": f.to_wkt()},
                                                     {"type": "equals", "key": "HAS_COORDINATE", "value": "false"}]})
f.polygons.append([[(20, 0), (25, 0), (22.5, 7)]])
check("filter: two polygons are one MULTIPOLYGON", f.to_wkt().startswith("MULTIPOLYGON(((0 0,") and f.to_wkt().endswith(",((20 0,25 0,22.5 7,20 0)))"),
      f.to_wkt())
check("filter: the outline's corners are counted as GBIF will count them", f.polygon_point_count() == 5 + 5 + 4 and f.polygon_fits_download())
f = G.GbifFilter()
f.country, f.state_province, f.year_from, f.year_to, f.months = "US", "Arizona", 2015, 2024, [6, 7, 7]
f.basis_of_record, f.licenses = ["HUMAN_OBSERVATION"], ["CC0_1_0", "CC_BY_4_0"]
f.exclude_geospatial_issues = f.exclude_centroids = f.present_only = f.images_only = True
f.max_uncertainty_m, f.excluded_dataset_keys = 100, [DS2]
got = dict((json.dumps(c, sort_keys=True), 1) for c in f.predicate()["predicates"])
want = [{"type": "equals", "key": "HAS_COORDINATE", "value": "true"}, {"type": "equals", "key": "COUNTRY", "value": "US"},
        {"type": "equals", "key": "STATE_PROVINCE", "value": "Arizona"},
        {"type": "greaterThanOrEquals", "key": "YEAR", "value": "2015"}, {"type": "lessThanOrEquals", "key": "YEAR", "value": "2024"},
        {"type": "in", "key": "MONTH", "values": ["6", "7"]}, {"type": "in", "key": "BASIS_OF_RECORD", "values": ["HUMAN_OBSERVATION"]},
        {"type": "in", "key": "LICENSE", "values": ["CC0_1_0", "CC_BY_4_0"]},
        {"type": "equals", "key": "HAS_GEOSPATIAL_ISSUE", "value": "false"},
        {"type": "not", "predicate": {"type": "in", "key": "DATASET_KEY", "values": [DS2]}},
        {"type": "isNull", "parameter": "DISTANCE_FROM_CENTROID_IN_METERS"},
        {"type": "equals", "key": "OCCURRENCE_STATUS", "value": "DETECTED"},
        {"type": "lessThanOrEquals", "key": "COORDINATE_UNCERTAINTY_IN_METERS", "value": "100"},
        {"type": "equals", "key": "MEDIA_TYPE", "value": "StillImage"}]
check("filter: every other choice, each as GBIF's condition, all joined by 'and'",
      f.predicate()["type"] == "and" and len(got) == len(want) and all(json.dumps(c, sort_keys=True) in got for c in want),
      [c for c in want if json.dumps(c, sort_keys=True) not in got])

# =========================================================================================================
#  2. talking to GBIF
# =========================================================================================================
gbif = fresh()
web.answer("/v1/ping", json={"ok": True})
G._json(web.url + "v1/ping")
a = web.asked("/v1/ping")[0]
check("requests say who is asking; a plain request carries no sign-in",
      a.headers.get("user-agent") == G.USER_AGENT and a.headers.get("accept") == "application/json"
      and "authorization" not in a.headers and "@" not in G.USER_AGENT, a.headers)
# GBIF's API reference: "we highly recommend you set the HTTP User-Agent to a URL or email address. We can then
# contact you if there is a problem."
check("requests give GBIF a web address to reach the tool's author at, and name the add-in",
      a.headers.get("user-agent") == "WildlifeTools-AddIn (Jenness Enterprises; ArcGIS Pro; https://www.jennessent.com)",
      a.headers.get("user-agent"))
client_cs = open(os.path.join(HERE, "..", "WildlifeTools", "OnlineData", "Gbif", "GbifClient.cs"), encoding="utf-8").read()
check("the add-in's window names itself to GBIF in the same words as the geoprocessing tool",
      '"%s"' % G.USER_AGENT in client_cs and "GbifClient(string userAgent = UserAgent)" in client_cs)
web.forget()
web.answer("/v1/busy", status=503, body="<html>busy</html>", times=2)
web.answer("/v1/busy", json={"ok": 1})
check("busy twice, then an answer: asked three times, after waits of 2 and 5 seconds",
      G._json(web.url + "v1/busy") == {"ok": 1} and len(web.asked("/v1/busy")) == 3 and clock.slept == [2.0, 5.0], clock.slept)
web.forget()
web.answer("/v1/down", status=503, body="busy")
refused("busy every time: given up, in words a user can act on", lambda: G._json(web.url + "v1/down"),
        "GBIF is busy or unavailable right now. Try again in a few minutes.", 503)
for status, words in ((429, "GBIF is limiting requests"), (400, "GBIF returned an error (400). the reason"),
                      (404, "GBIF returned an error (404)."), (401, "GBIF did not accept the user name and password.")):
    web.forget()
    web.answer("/v1/no", status=status, body="the reason")
    refused("status %d: reported at once with GBIF's own reason" % status, lambda: G._json(web.url + "v1/no"), words, status)
    check("status %d: asked once only" % status, len(web.asked("/v1/no")) == 1, len(web.asked("/v1/no")))
web.forget()
web.answer("/v1/page", body="<html>Maintenance</html>")
refused("a web page in place of data: reported for what it is", lambda: G._json(web.url + "v1/page"),
        "GBIF returned something that is not the expected data.")
web.forget()
web.fail("/v1/gone", "refuse")
e = error_of(lambda: G._json(web.url + "v1/gone"))
check("a connection that is dropped: a failure to reach GBIF or to get its answer, not a crash",
      isinstance(e, G.GbifError) and ("could not be reached" in str(e)
                                      or "broke off the connection or its answer" in str(e)), repr(e))
check("a connection that is dropped is not said to be an answer that came too late (tracker entry 53)",
      "did not answer in time" not in str(e), repr(e))
web.forget()
web.answer("/v1/post", status=503, body="busy")
e = error_of(lambda: G._json(web.url + "v1/post", data=b"{}"))
check("a request that changes something at GBIF (it has a body) is sent ONCE, even when GBIF is busy",
      isinstance(e, G.GbifError) and len(web.asked("/v1/post")) == 1, len(web.asked("/v1/post")))
e = error_of(lambda: G._json(web.url + "v1/post", data=b"{}", repeatable=True))
check("unless it only reads (a search): then it is repeated like any other", len(web.asked("/v1/post")) > 2, len(web.asked("/v1/post")))
check("numbers can be kept as the text GBIF sent, so no digit is lost",
      (lambda: (web.forget(), web.answer("/v1/n", body='{"key": 4011223344556677889, "lat": 35.123456789012345}'),
                G._json(web.url + "v1/n", raw_numbers=True))[2])() == {"key": "4011223344556677889", "lat": "35.123456789012345"})

# the sign-in
check("the stored sign-in is read from the place the window keeps it", G.stored_account() == (USER, PASSWORD)
      and G.stored_user_name() == USER and G.CREDENTIAL_TARGET == "JennessWildlifeTools.GBIF")
account[0] = None
check("no sign-in stored: none, and no error", G.stored_account() is None and G.stored_user_name() is None)
os.environ["GBIF_USER"], os.environ["GBIF_PWD"] = "robot", "robot-pwd"
check("no sign-in stored: the environment variables GBIF_USER and GBIF_PWD are used instead", G.stored_account() == ("robot", "robot-pwd"))
del os.environ["GBIF_USER"], os.environ["GBIF_PWD"]
account[0] = (USER, PASSWORD)

# names
gbif = fresh()
said = []
keys = G.resolve_taxa("Antilocapra americana; 359; Pronghorn (2440902)\nantilocapra americanna", said.append)
check("species: by name, by key, by name with its key; a repeat is taken once", keys == ["2440902", "359"], keys)
check("species: each is reported; a name GBIF had to read as another is said to be so",
      said[0] == "Species or group: Antilocapra americana (species; GBIF taxon key 2440902)."
      and said[1] == "Species or group: Mammalia (class; GBIF taxon key 359)."
      and said[3].endswith('The name given was "antilocapra americanna"; GBIF read it as this one.'), said)
refused("species: a name GBIF can place only to a higher rank is refused, and the rank it found is named",
        lambda: G.resolve_taxa("Antilocapra nonsensica", said.append),
        'GBIF does not know the name "Antilocapra nonsensica" (the closest it has is the genus Antilocapra).')
refused("species: a name GBIF does not know", lambda: G.resolve_taxa("Unicornus", said.append), 'GBIF does not know the name "Unicornus".')
refused("species: a key that is not in GBIF's backbone", lambda: G.resolve_taxa("999", said.append),
        "999 is not a taxon key in the GBIF backbone taxonomy.")
check("species: a key is looked up in the backbone taxonomy",
      any(a.path == "/v2/taxon/%s/359" % G.BACKBONE for a in web.asked("/v2/taxon/")), [a.path for a in web.asked("/v2/taxon/")])
# (independent review, 25 December 2026) a synonym was searched under its own key without a word; names between commas
# lost every name after the first
# Jeff, 25 December 2026: a synonym is searched under the ACCEPTED key, which returns the records filed under either
# name, and the run says so; names between commas STOP the run.
said, warned, labels = [], [], []
keys = G.resolve_taxa("Felis concolor", said.append, warned.append, labels)
check("synonym, by name: the search is made under the ACCEPTED key, and the run says which name it is an older name of",
      keys == ["2435099"] and labels == ["Puma concolor"] and len(warned) == 1 and warned[0] ==
      "GBIF treats Felis concolor as an older name (a synonym) of Puma concolor (GBIF taxon key 2435099). The search is "
      "made under Puma concolor, which returns the records filed under either name.", (keys, labels, warned))
said, warned, labels = [], [], []
keys = G.resolve_taxa("Mountain lion (2435104)", said.append, warned.append, labels)
check("synonym, by key: a KEY that is a synonym is searched under the accepted key as well, its name read from GBIF",
      keys == ["2435099"] and labels == ["Puma concolor"] and len(warned) == 1
      and "as an older name (a synonym) of Puma concolor (GBIF taxon key 2435099)" in warned[0]
      and any(a.path.endswith("/2435099") for a in web.asked("/v2/taxon/")), (keys, labels, warned))
said, warned, labels = [], [], []
keys = G.resolve_taxa("Felis concolor; Puma concolor; 2435104", said.append, warned.append, labels)
check("synonym: an older name, its current name and the older name's key are ONE key, searched once",
      keys == ["2435099"] and labels == ["Puma concolor"], (keys, labels))
said, warned = [], []
keys = G.resolve_taxa("Aus bus", said.append, warned.append)
check("synonym: a status that says the name has been used for more than one species is said, with GBIF's page for the name",
      keys == ["2435099"] and len(warned) == 1 and 'GBIF\'s status for Aus bus is "proparte synonym": the name has been used '
      'for more than one species' in warned[0] and warned[0].endswith("https://www.gbif.org/species/9000001"), (keys, warned))
said, warned = [], []
keys = G.resolve_taxa("Cus dus", said.append, warned.append)
check("synonym: when GBIF does not say which name is the accepted one, the key given is used and the run says what that finds",
      keys == ["9000002"] and len(warned) == 1 and "does not say of which name" in warned[0]
      and "finds only the records that GBIF files under that name" in warned[0], (keys, warned))
refused("names between a comma: the run STOPS, names what would not have been searched for, and shows the entry with semicolons",
        lambda: G.resolve_taxa("Puma concolor, Antilocapra americana", said.append, warned.append),
        '"Puma concolor, Antilocapra americana" seems to hold more than one name.')
e_ = error_of(lambda: G.resolve_taxa("Puma concolor, Antilocapra americana", said.append, warned.append))
check("names between a comma: the words of the refusal",
      '"Antilocapra americana" would not have been searched for' in str(e_)
      and 'such as "Puma concolor; Antilocapra americana"' in str(e_) and str(e_).endswith("Nothing was fetched."), str(e_))
e_ = error_of(lambda: G.resolve_taxa("Unicornus alpha, Unicornus beta", said.append))
check("names between a comma that GBIF cannot place at all: the refusal adds that names take semicolons",
      isinstance(e_, G.GbifError) and str(e_).endswith("If this is more than one name, separate the names with semicolons, "
                                                       "not commas."), str(e_))
said, warned = [], []
keys = G.resolve_taxa("Puma concolor (Linnaeus, 1771); Antilocapra americana; 2435099", said.append, warned.append)
check("names: an accepted name, a comma before the year of an authorship, and names between semicolons bring no warning",
      keys == ["2435099", "2440902"] and warned == [], (keys, warned))
check("names: what follows a comma is a further name unless it is the author and year GBIF gives",
      G.names_after_commas("Ursus americanus, Ursus arctos, Canis lupus", "Pallas, 1780") == ["Ursus arctos", "Canis lupus"]
      and G.names_after_commas("Aus bus Smith, Jones & Brown, 1990", "Smith, Jones & Brown, 1990") == []
      and G.names_after_commas("Felis concolor Linnaeus, 1771", "Linnaeus, 1771") == [])

# =========================================================================================================
#  3. the direct fetch, page by page
# =========================================================================================================
def fetch(n, says=None, total=None, cancel_at=None):
    gbif = fresh()
    gbif.records = [record(i) for i in range(n)]
    gbif.says_count = says
    f = G.GbifFilter()
    f.taxon_keys = ["2440902"]
    said, steps = [], []
    got = G.fetch_search(f, n if total is None else total, said.append, lambda p, t: steps.append(t),
                         lambda: cancel_at is not None and len(web.asked("/v1/occurrence/search/predicate")) >= cancel_at)
    return got, said, steps, f


f = G.GbifFilter()
f.taxon_keys = ["2440902"]
gbif = fresh()
gbif.records = [record(i) for i in range(7)]
check("the count is asked for with the filter and for no records",
      G.count_records(f) == 7 and web.asked("/v1/occurrence/search/predicate")[0].json()
      == {"predicate": f.predicate(), "limit": 0, "offset": 0}, web.asked("/v1/occurrence/search/predicate")[0].json())
got, said, steps, f = fetch(650)
pages = [a.json() for a in web.asked("/v1/occurrence/search/predicate")]
check("650 records: three requests, of 300, 300 and the 50 that are left",
      len(got) == 650 and [(p["limit"], p["offset"]) for p in pages] == [(300, 0), (300, 300), (50, 600)],
      [(p["limit"], p["offset"]) for p in pages])
check("pages: each carries the filter", all(p["predicate"] == f.predicate() for p in pages))
check("pages: the records are in order and none is repeated", [o["key"] for o in got] == [str(4011000000 + i) for i in range(650)])
check("pages: only what the output needs is kept of each record",
      "extensions" not in got[0] and "lastInterpreted" not in got[0] and "media" in got[0] and "issues" in got[0])
check("pages: a short pause between requests, and the total at the end",
      clock.slept.count(0.15) >= 2 and said[-1].startswith("Fetched 650 records in "), (clock.slept, said[-1:]))
got, said, steps, f = fetch(100000, total=100000)
last = web.asked("/v1/occurrence/search/predicate")[-1].json()
check("100,000 records, the most GBIF's search will give: the last page ends exactly there",
      len(got) == 100000 and last["offset"] + last["limit"] == 100000, (len(got), last["offset"], last["limit"]))
got, said, steps, f = fetch(40, total=500)
check("GBIF gives fewer than it counted (40 of 500): the fetch ends with what there is", len(got) == 40, len(got))
e = error_of(lambda: fetch(2000, cancel_at=2))
check("cancelled after two pages: the fetch stops there", isinstance(e, G.Cancelled)
      and len(web.asked("/v1/occurrence/search/predicate")) == 2, repr(e))


def fetch_with_trouble(status, times, n=650):
    gbif = fresh()
    web.forget()
    web.answer("/v1/occurrence/search/predicate", status=status, body="trouble", times=times, method="POST")
    gbif = FakeGbif(web)
    gbif.records = [record(i) for i in range(n)]
    f = G.GbifFilter()
    said = []
    try:
        return G.fetch_search(f, n, said.append, lambda p, t: None, lambda: False), said
    except Exception as e:                                            # noqa: BLE001
        return e, said


got, said = fetch_with_trouble(429, 2)
check("asked to slow down twice: 30 seconds' wait each time, said in the messages, and then everything is fetched",
      not isinstance(got, Exception) and len(got) == 650
      and said[:2] == ["GBIF asked this computer to slow down; waiting 30 seconds (1 of 5).",
                       "GBIF asked this computer to slow down; waiting 30 seconds (2 of 5)."]
      and 59.0 <= sum(s for s in clock.slept if s >= 0.5) <= 61.0, (repr(got)[:80], said[:2], sum(clock.slept)))
got, said = fetch_with_trouble(429, 6)
check("asked to slow down six times in a row: given up after five waits",
      isinstance(got, G.GbifError) and got.status == 429 and len(said) == 5, (repr(got), said))
got, said = fetch_with_trouble(400, 1)
check("a request GBIF refuses outright (400): reported at once, with no waiting",
      isinstance(got, G.GbifError) and got.status == 400 and said == [], (repr(got), said))

# one search record into one row
row = next(G.records_from_search([json.loads(json.dumps(record(5)), parse_float=str, parse_int=str)]))
lon, lat, has, v = row
check("search record: the place", (lon, lat, has) == (-111.6, 35.2, True), (lon, lat, has))
check("search record: what, when and where",
      (v["gbifID"], v["scientificName"], v["species"], v["taxonRank"], v["class_"], v["order_"], v["taxonKey"], v["eventDate"],
       v["year"], v["month"], v["day"], v["countryCode"], v["stateProvince"], v["county"])
      == ("4011000005", "Antilocapra americana (Ord, 1815)", "Antilocapra americana", "SPECIES", "Mammalia", "Artiodactyla",
          "2440902", "2023-06-14T09:12:00", "2023", "6", "14", "US", "Arizona", "Coconino"), v)
check("search record: GBIF's flags are joined; the first photograph (not the sound) is given",
      (v["issues"], v["mediaType"], v["photoURL"]) == ("COORDINATE_ROUNDED;CONTINENT_DERIVED_FROM_COORDINATES", "StillImage",
                                                       "https://example.org/photo_5.jpg"), (v["issues"], v["mediaType"], v["photoURL"]))
bare = next(G.records_from_search([{"key": "9", "media": [{"type": "Sound", "identifier": "x"}], "issues": [],
                                    "recordedBy": ["a list", "is not a value"], "isSequenced": True}]))
check("search record: no coordinates is said to be so; a record with only a sound has no photograph; a list is not a value",
      bare[2] is False and bare[3]["mediaType"] is None and bare[3]["photoURL"] is None and bare[3]["recordedBy"] is None
      and bare[3]["issues"] == "", bare)

# =========================================================================================================
#  4. a download's file
# =========================================================================================================
COLS = [f_[5] for f_ in G.FIELDS if f_[5]] + ["extraColumn"]


def dwca_row(i, lat="35.2", lon="-111.6", ds=DS1, **over):
    r = dict((c, "") for c in COLS)
    r.update({"gbifID": str(4011000000 + i), "scientificName": "Antilocapra americana (Ord, 1815)",
              "species": "Antilocapra americana", "taxonRank": "SPECIES", "kingdom": "Animalia", "class": "Mammalia",
              "order": "Artiodactyla", "genus": "Antilocapra", "taxonKey": "2440902", "eventDate": "2023-06-14",
              "year": "2023", "month": "6", "day": "14", "decimalLatitude": lat, "decimalLongitude": lon,
              "coordinateUncertaintyInMeters": "25.0", "basisOfRecord": "HUMAN_OBSERVATION", "countryCode": "US",
              "recordedBy": "Maria Lopez|J. Smith", "datasetKey": ds, "datasetName": "the record's own name",
              "license": "CC_BY_4_0", "mediaType": "StillImage", "sex": "FEMALE", "lifeStage": "ADULT",
              "issue": "COORDINATE_ROUNDED"})
    r.update(over)
    return "\t".join(r[c] for c in COLS)


def make_zip(path, rows, simple=False, metadata=True, multimedia=True, titles=True, bom=False):
    table = ("\ufeff" if bom else "") + "\t".join(COLS) + "\n" + "\n".join(rows) + "\n"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        if simple:
            z.writestr(KEY + ".csv", table)
            return path
        z.writestr("occurrence.txt", table)
        z.writestr("verbatim.txt", "gbifID\n1\n")
        if metadata:
            z.writestr("metadata.xml", "<eml><dataset><title>GBIF Occurrence Download %s</title></dataset></eml>" % KEY)
        if multimedia:
            z.writestr("multimedia.txt", "gbifID\ttype\tformat\tidentifier\n"
                       "4011000001\tSound\taudio/mp3\thttps://example.org/1.mp3\n"
                       "4011000001\tStillImage\timage/jpeg\thttps://example.org/1a.jpg\n"
                       "4011000001\tStillImage\timage/jpeg\thttps://example.org/1b.jpg\n"
                       "4011000002\t\timage/jpeg\thttps://example.org/2.jpg\n"
                       "4011000003\tStillImage\timage/jpeg\thttps://example.org/" + "x" * 600 + ".jpg\n"
                       "short line\n")
        if titles:
            z.writestr("dataset/%s.xml" % DS1, "<eml><dataset><title>%s</title></dataset></eml>" % TITLES[DS1])
            z.writestr("dataset/%s.xml" % DS2, "<eml><dataset><title xml:lang=\"en\">Museum of Northern Arizona &amp; Friends</title></dataset></eml>")
    return path


FOUR = [dwca_row(1), dwca_row(2, ds=DS2, license="CC0_1_0"), dwca_row(3, lat="", lon=""), dwca_row(4, lat="0.0", lon="0.0")]
zpath = make_zip(os.path.join(work, "dwca.zip"), FOUR + ["4011000009\ttoo\tshort", ""], bom=True)
t = G.DownloadFile(zpath)
check("download file: the records' table is found, and a mark at the start of the file does not spoil the first column",
      t.table_name == "occurrence.txt" and t.columns[0] == COLS[0] and t.has_coordinates, (t.table_name, t.columns[:2]))
recs = list(t.records())
check("download file: every row is read; a short row is filled out and an empty line passed over", len(recs) == 5, len(recs))
check("download file: a row's place and values", recs[0][:3] == (-111.6, 35.2, True) and recs[0][3]["gbifID"] == "4011000001"
      and recs[0][3]["class_"] == "Mammalia" and recs[0][3]["sex"] == "FEMALE" and recs[0][3]["issues"] == "COORDINATE_ROUNDED", recs[0])
check("download file: a row with no coordinates is said to have none", recs[2][2] is False and recs[3][:3] == (0.0, 0.0, True))
check("download file: each record's first photograph, from the table of media (a sound is passed over, an address too "
      "long for its field left out)", [r[3]["photoURL"] for r in recs[:4]] == ["https://example.org/1a.jpg", "https://example.org/2.jpg", None, None],
      [r[3]["photoURL"] for r in recs[:4]])
check("download file: which download it is, and its sources' names (with '&' read properly)",
      t.download_key() == KEY and t.dataset_titles() == TITLES, (t.download_key(), t.dataset_titles()))
t.close()
t = G.DownloadFile(make_zip(os.path.join(work, "simple.zip"), FOUR, simple=True))
recs = list(t.records())
check("a download in GBIF's Simple form: read the same way; it is known by its file's name and carries no photographs",
      t.table_name == KEY + ".csv" and len(recs) == 4 and t.download_key() == KEY and t.images_absent
      and recs[0][3]["photoURL"] is None and t.dataset_titles() == {}, (t.table_name, len(recs)))
t.close()
open(os.path.join(work, "broken.zip"), "wb").write(b"PK\x03\x04 this is not a whole zip file")
refused("a file that is not a whole zip", lambda: G.DownloadFile(os.path.join(work, "broken.zip")), "cannot be read as a zip file")
with zipfile.ZipFile(os.path.join(work, "other.zip"), "w") as z:
    z.writestr("readme.txt", "nothing here")
refused("a zip with no table of records", lambda: G.DownloadFile(os.path.join(work, "other.zip")),
        "The GBIF download does not contain a table this tool can read.")

# =========================================================================================================
#  5. writing the points
# =========================================================================================================
N_RUN = [0]


def out_fc():
    N_RUN[0] += 1
    return os.path.join(gdb, "gbif_%02d" % N_RUN[0])


def table(fc):
    return [dict(zip(["shape"] + G.FIELD_NAMES, r)) for r in arcpy.da.SearchCursor(fc, ["SHAPE@"] + G.FIELD_NAMES)]


t = G.DownloadFile(zpath)
o = out_fc()
r = G.write_points(o, t.records(), dataset_titles=t.dataset_titles())
t.close()
rows_ = table(o)
check("writing: points in WGS 84 with the engine's fields in order",
      arcpy.Describe(o).spatialReference.factoryCode == 4326 and [f_.name for f_ in arcpy.ListFields(o)][2:] == G.FIELD_NAMES)
check("writing: the two records without coordinates (one of them the short row), and the one at 0, 0, are left "
      "out and counted apart",
      (r.written, r.skipped_no_coordinates, r.skipped_zero_zero) == (2, 2, 1) and [x["gbifID"] for x in rows_] == ["4011000001", "4011000002"],
      (r.written, r.skipped_no_coordinates, r.skipped_zero_zero))
x = rows_[0]
check("writing: a row's point and values, with numbers as numbers",
      abs(x["shape"].firstPoint.X - -111.6) < 1e-9 and abs(x["shape"].firstPoint.Y - 35.2) < 1e-9
      and (x["year"], x["month"], x["day"], x["decimalLatitude"], x["coordUncert_m"], x["individualCount"]) == (2023, 6, 14, 35.2, 25.0, None), x)
check("writing: several people are separated by semicolons; the license is its web address; the record's page is given",
      (x["recordedBy"], x["license"], x["recordURL"]) == ("Maria Lopez; J. Smith", "http://creativecommons.org/licenses/by/4.0/legalcode",
                                                         "https://www.gbif.org/occurrence/4011000001"), (x["recordedBy"], x["license"], x["recordURL"]))
check("writing: each row gets GBIF's own title of its source, not the name the record carried",
      (rows_[0]["datasetName"], rows_[1]["datasetName"]) == (TITLES[DS1], TITLES[DS2]) and r.dataset_names == TITLES
      and r.by_dataset == {DS1: 1, DS2: 1}, (rows_[0]["datasetName"], r.by_dataset))
check("writing: the licenses are counted", r.by_license == {"http://creativecommons.org/licenses/by/4.0/legalcode": 1,
                                                            "http://creativecommons.org/publicdomain/zero/1.0/legalcode": 1}, r.by_license)
t = G.DownloadFile(zpath)
o = out_fc()
r = G.write_points(o, t.records(), keep_unlocated=True)
t.close()
rows_ = table(o)
check("writing, records without coordinates kept: they are rows with NO point, never a point at 0, 0",
      (r.written, r.written_without_location) == (5, 3) and [x["shape"] is None for x in rows_] == [False, False, True, True, True]
      and rows_[2]["gbifID"] == "4011000003" and rows_[3]["gbifID"] == "4011000004", (r.written, r.written_without_location, [x["shape"] is None for x in rows_]))
t = G.DownloadFile(zpath)
o = out_fc()
r = G.write_points(o, t.records(), keep=lambda lon, lat: False)
t.close()
check("writing, cut to a study area: records outside it are left out and counted", (r.written, r.skipped_outside_area) == (0, 2),
      (r.written, r.skipped_outside_area))
many = [(-111.0, 35.0, True, {"gbifID": str(i), "license": "CC0_1_0"}) for i in range(1200)]
half = out_fc()
e = error_of(lambda: G.write_points(half, iter(many), cancelled=lambda: True))
check("cancelled while writing: the writing stops", isinstance(e, G.Cancelled), repr(e))
left = int(arcpy.management.GetCount(half)[0]) if arcpy.Exists(half) else None
check("cancelled while writing: no half-written feature class is left under the output's name", left is None,
      "an empty or part-written feature class (%s rows) is left" % left)

# =========================================================================================================
#  6. whole runs
# =========================================================================================================
SR84 = arcpy.SpatialReference(4326)
BOX = arcpy.Extent(-112.0, 35.0, -111.0, 36.0, spatial_reference=SR84)


def run(gbif_setup=None, **kw):
    m = Msgs()
    o = kw.pop("out", None) or out_fc()
    try:
        r = G.run(o, messages=m, **kw)
    except BaseException as e:                                        # noqa: BLE001  (Cancelled too)
        r = e
    return r, o, m


# ---- fetch directly
gbif = fresh()
gbif.records = [record(i, ds=DS1 if i % 3 else DS2) for i in range(650)] + [record(900, lat=None), record(901, lat=0.0, lon=0.0)]
r, o, m = run(taxa="Antilocapra americana", extent=BOX, year_from=2015, year_to=2024, max_uncertainty_m=100)
check("fetch: it returns the number written, and no download", r == {"written": 650, "download_key": None, "doi": None, "download_file": None}, r)
first = web.asked("/v1/occurrence/search/predicate")[0].json()
conds = dict((c.get("key") or c.get("type"), c) for c in first["predicate"]["predicates"])
check("fetch: the count carries the choices: species, rectangle, years, the three default kinds, presence, no flagged or centered places",
      first["limit"] == 0 and conds["TAXON_KEY"]["value"] == "2440902"
      and conds["within"]["geometry"] == "POLYGON((-112 35,-111 35,-111 36,-112 36,-112 35))"
      and conds["BASIS_OF_RECORD"]["values"] == G.kinds_to_codes(G.RECORD_KIND_DEFAULT) and "OCCURRENCE_STATUS" in conds
      and "HAS_GEOSPATIAL_ISSUE" in conds and "isNull" in conds and conds["COORDINATE_UNCERTAINTY_IN_METERS"]["value"] == "100",
      first["predicate"])
check("fetch: the messages give the count, what was written and what was left out",
      m.has("GBIF has 652 records that match.") and m.has("Wrote 650 points to " + o)
      and m.has("Left out 1 without usable coordinates.") and m.has("Left out 1 at latitude 0, longitude 0"), m.lines)
check("fetch: the sources are looked up by name and listed with their counts",
      m.has("The records come from 2 sources (name, GBIF dataset key, records):")
      and m.has("    %s   [%s]   433" % (TITLES[DS1], DS1)) and m.has("    %s   [%s]   217" % (TITLES[DS2], DS2)),
      [s for s in m.lines if "[" in s])
check("fetch: it says that no file is kept and that a direct fetch has no DOI",
      m.has("A direct fetch creates no zip file to keep") and m.has("GBIF issues no DOI for that"), m.lines)
md = arcpy.metadata.Metadata(o)
check("fetch: the output's metadata says how it was fetched, with the choices and the licenses",
      "Fetched directly from GBIF's occurrence search service (no DOI is issued for a direct fetch). Choices: species or "
      "groups: Antilocapra americana; study area: a polygon layer or rectangle; years: 2015 to 2024" in (md.summary or "")
      and "650 records written" in (md.summary or "") and "CC BY-NC (credit required, non-commercial use only): 650" in (md.summary or ""),
      md.summary)
check("fetch: no sign-in is sent with any request of a direct fetch", all("authorization" not in a.headers for a in web.requests))
gbif = fresh()
gbif.says_count = 100001
r, o, m = run(taxa="2440902")
check("fetch: more than 100,000 records is refused, with the method to use instead, and nothing is fetched",
      isinstance(r, G.GbifError) and 'There are 100,001 records, more than the 100,000 that can be fetched directly. Choose the '
      'method "Request a GBIF download" instead.' in str(r) and len(web.asked("/v1/occurrence/search/predicate")) == 1
      and not arcpy.Exists(o), repr(r))
gbif = fresh()
r, o, m = run(taxa="2440902")
check("fetch: nothing found: an empty feature class and a warning", isinstance(r, dict) and r["written"] == 0 and arcpy.Exists(o)
      and m.has("GBIF has no records that match.") and m.warned("No records matched"), (r, m.warnings))
gbif = fresh()
gbif.records = [record(1), record(2, lat=None)]
r, o, m = run(taxa="2440902", include_no_coordinates=True)
check("fetch, records without coordinates wanted: they are written as rows without a point, and the run says where to look",
      isinstance(r, dict) and r["written"] == 2 and m.has("Wrote 2 records to") and m.has("1 of them have no coordinates and "
                                                                                           "are rows without a point"), m.lines)

# ---- the independent review of 25 December 2026: a synonym, and a study area of separate buffer circles
gbif = fresh()
gbif.records = [record(i) for i in range(3)]
OLD_NAME = dict(scientificName="Felis concolor Linnaeus, 1771", acceptedScientificName="Puma concolor (Linnaeus, 1771)",
                species="Puma concolor", taxonKey=2435104, acceptedTaxonKey=2435099, speciesKey=2435099,
                taxonomicStatus="SYNONYM")            # the name fields of a record filed under an older name, as GBIF
NOW_NAME = dict(scientificName="Puma concolor (Linnaeus, 1771)", acceptedScientificName="Puma concolor (Linnaeus, 1771)",
                species="Puma concolor", taxonKey=2435099, acceptedTaxonKey=2435099, speciesKey=2435099,
                taxonomicStatus="ACCEPTED")           # gave them for Dendroica coronata on 25 December 2026
gbif.records = [record(0, **OLD_NAME), record(1, **OLD_NAME), record(2, **NOW_NAME)]
r, o, m = run(taxa="Felis concolor", extent=BOX)
asked_ = web.asked("/v1/occurrence/search/predicate")[0].json()
check("synonym: a run through the tool searches under the accepted key and says so among its warnings",
      isinstance(r, dict) and r["written"] == 3 and m.warned("GBIF treats Felis concolor as an older name (a synonym) of Puma concolor")
      and [c_["value"] for c_ in asked_["predicate"]["predicates"] if c_.get("key") == "TAXON_KEY"] == ["2435099"],
      (repr(r)[:120], m.warnings))
ALERT = ("2 of the 3 records written are filed at GBIF under an older name (a synonym) of their species or group: Felis "
         "concolor Linnaeus, 1771 (2 records; now Puma concolor (Linnaeus, 1771)). In each record the scientificName field "
         "holds the name the record is filed under and the species field holds the name GBIF now uses for its species")
check("older names: after the fetch the run alerts the user to the records filed under an older name, with the names and "
      "the two fields that tell them apart", m.warned(ALERT), m.warnings)
md_ = arcpy.metadata.Metadata(o)
check("older names: the output's metadata says the same, and its link for the species is to the name searched",
      "Records filed under older names." in (md_.description or "") and "2 of the 3 records written" in (md_.description or "")
      and "https://www.gbif.org/species/2435099" in (md_.description or "") and ">Puma concolor<" in (md_.description or ""),
      (md_.description or "")[:600])
check("older names: the two name fields are kept as GBIF gave them",
      sorted((x_["scientificName"], x_["species"]) for x_ in table(o)) ==
      [("Felis concolor Linnaeus, 1771", "Puma concolor")] * 2 + [("Puma concolor (Linnaeus, 1771)", "Puma concolor")],
      [(x_["scientificName"], x_["species"]) for x_ in table(o)])
gbif = fresh()
gbif.records = [record(i, **NOW_NAME) for i in range(3)] + [record(7)]
r, o, m = run(taxa="Puma concolor; Antilocapra americana", extent=BOX)
check("older names: a run whose records are all under current names says nothing of older names",
      isinstance(r, dict) and r["written"] == 4 and not m.warned("older name") and not m.has("older name")
      and "older names" not in (arcpy.metadata.Metadata(o).description or ""), m.warnings)
# a Simple download says of no record which name is the accepted one: the two name fields decide
check("older names, by the two name fields alone: an older name, a current name, a subspecies, a hybrid sign, no species",
      [G.filed_under_older_name(v_) for v_ in (
          {"scientificName": "Dendroica coronata (Linnaeus, 1766)", "species": "Setophaga coronata"},
          {"scientificName": "Setophaga coronata (Linnaeus, 1766)", "species": "Setophaga coronata"},
          {"scientificName": "Sciurus aberti kaibabensis Merriam, 1904", "species": "Sciurus aberti"},
          {"scientificName": "Quercus \u00d7 undulata Torr.", "species": "Quercus undulata"},
          {"scientificName": "Dendroica Gray, 1842", "species": ""})] ==
      [(True, "Setophaga coronata"), (False, "Setophaga coronata"), (False, "Sciurus aberti"), (False, "Quercus undulata"),
       (False, "")])
check("older names: GBIF's own statement on a record wins over the name fields",
      G.filed_under_older_name({"scientificName": "Puma concolor couguar", "species": "Puma concolor", "_older": True,
                                "_now": "Puma concolor (Linnaeus, 1771)"}) == (True, "Puma concolor (Linnaeus, 1771)")
      and G.filed_under_older_name({"scientificName": "Felis concolor", "species": "Puma concolor", "_older": False}) ==
      (False, "Puma concolor"))
SYN_ROWS = [dwca_row(1, scientificName="Felis concolor Linnaeus, 1771", species="Puma concolor", taxonKey="2435104"),
            dwca_row(2, scientificName="Puma concolor (Linnaeus, 1771)", species="Puma concolor", taxonKey="2435099"),
            dwca_row(3)]
t_ = G.DownloadFile(make_zip(os.path.join(work, "syn_simple.zip"), SYN_ROWS, simple=True))
r_ = G.write_points(out_fc(), t_.records())
t_.close()
check("older names, a download file: the records filed under an older name are counted with their names",
      r_.written == 3 and r_.filed_under_older == 1 and r_.older == {("Felis concolor Linnaeus, 1771", "Puma concolor"): 1}
      and G.older_words(r_).startswith("1 of the 3 records written is filed at GBIF under an older name (a synonym) of its "
                                       "species or group: Felis concolor Linnaeus, 1771 (1 record; now Puma concolor)."),
      (r_.written, r_.filed_under_older, r_.older, G.older_words(r_)[:200]))
r, o, m = run(method=G.METHOD_LOAD, existing_download=os.path.join(work, "syn_simple.zip"))
check("older names, a download file loaded through the tool: the alert is among the warnings",
      isinstance(r, dict) and r["written"] == 3 and m.warned("1 of the 3 records written is filed at GBIF under an older name"),
      (repr(r)[:200], m.warnings))
many_ = G.WriteResult()
many_.written, many_.filed_under_older = 100, 12
many_.older = dict((("Old name %02d" % i_, "New name"), 1 if i_ else 3) for i_ in range(10))
check("older names: a long list gives the eight names with most records, then how many more",
      G.older_words(many_).count("; now New name)") == 8 and "Old name 00 (3 records; now New name); Old name 01 (1 record;"
      in G.older_words(many_) and "; and 2 more names. In each record" in G.older_words(many_), G.older_words(many_))
# Buffer in a geodatabase makes true curves; two such circles in Web Mercator, straightened and unprojected, could not be
# merged (arcpy's union raised ValueError), and the tool stopped with an "unexpected error" report.
WM = arcpy.SpatialReference(3857)
circle_pts = arcpy.management.CreateFeatureclass(gdb, "circle_pts", "POINT", spatial_reference=WM)[0]
with arcpy.da.InsertCursor(circle_pts, ["SHAPE@XY"]) as cur_:
    for xy_ in ((-12410000.0, 4185000.0), (-12409700.0, 4185200.0), (-12400000.0, 4190000.0)):   # the first two overlap
        cur_.insertRow([xy_])
circles = arcpy.analysis.Buffer(circle_pts, os.path.join(gdb, "circles"), "500 Meters", dissolve_option="NONE")[0]
check("buffer circles: the test's study area is three true-curve circles",
      [g_.hasCurves for (g_,) in arcpy.da.SearchCursor(circles, ["SHAPE@"])] == [True, True, True])
try:
    got_ = G.study_area_polygons(layer=circles)
except Exception as e_:                                                # noqa: BLE001
    got_ = e_
check("buffer circles: a study area of separate buffer circles is read, the two that overlap merged into one",
      isinstance(got_, list) and len(got_) == 2 and all(len(rings_[0]) > 50 for rings_ in got_),
      repr(got_)[:200] if not isinstance(got_, list) else [len(rings_[0]) for rings_ in got_])
gbif = fresh()
gbif.records = [record(i) for i in range(3)]
r, o, m = run(taxa="Antilocapra americana", study_area=circles)
check("buffer circles: and the tool runs on it", isinstance(r, dict), repr(r)[:300])

# ---- a projected study area of many vertices with one long straight side (independent review, 2026-12-25) ----------
# 400 km wide in UTM zone 12, 604 vertices, 600 of them along the south side: the straight north side bows north
# when it is unprojected. Shapes of 400 vertices or more were not given vertices along their sides before.
utm12_ = arcpy.SpatialReference(26912)
many_ = arcpy.Polygon(arcpy.Array([arcpy.Point(300000, 4000000), arcpy.Point(700000, 4000000)]
                                  + [arcpy.Point(700000 - 400000.0 * i_ / 600, 3960000) for i_ in range(601)]), utm12_)
mid_ = arcpy.PointGeometry(arcpy.Point(500000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
end_ = arcpy.PointGeometry(arcpy.Point(300000, 4000000), utm12_).projectAs(arcpy.SpatialReference(4326)).firstPoint
top_ = G._to_wgs84(many_).extent.YMax
check("study area: a projected polygon of 604 vertices with a straight side 400 km long keeps the place of that side "
      "when it is unprojected (its middle lies %.4f degrees north of its ends)" % (mid_.Y - end_.Y),
      mid_.Y - end_.Y > 0.005 and top_ >= mid_.Y - 1e-4, (top_, mid_.Y, end_.Y))

# ---- one of several names has no record that matches (tracker entry 90; Jeff, 27 December 2026)
ONE = ("GBIF has no records of Puma concolor that match the other choices of this run (the study area, the dates and the "
       "rest). All of the records are of the other one asked for.")
check("names with nothing: the words for one name and for several; none when every name, or no name, has nothing",
      G.none_of_words(["Puma concolor"], 2) == ONE
      and G.none_of_words(["Aus bus", "Cus dus"], 5) == "GBIF has no records of 2 of the 5 species or groups asked for that "
      "match the other choices of this run (the study area, the dates and the rest): Aus bus; Cus dus. All of the records "
      "are of the other 3." and G.none_of_words([], 3) is None and G.none_of_words(["a", "b"], 2) is None,
      G.none_of_words(["Aus bus", "Cus dus"], 5))


def busy(k):
    raise G.GbifError("GBIF is busy (503).")


said = []
never = lambda: False                                                 # noqa: E731
check("names with nothing: a count that fails ends the check with a message and not the run; one name, a run that "
      "found nothing, and more than 50 names ask nothing; a cancelled run stops",
      G.names_without(["a", "b"], busy, 5, never, said.append) is None and len(said) == 1
      and "could not ask GBIF which of the species or groups have no records that match (GBIF is busy (503))" in said[0]
      and G.names_without(["a"], busy, 5, never, said.append) is None
      and G.names_without(["a", "b"], busy, 0, never, said.append) is None and len(said) == 1
      and G.names_without(["n%d" % k for k in range(51)], busy, 5, never, said.append) is None
      and "With more than 50, the tool does not ask GBIF" in said[1]
      and isinstance(error_of(lambda: G.names_without(["a", "b"], busy, 5, lambda: True, said.append)), G.Cancelled), said)
gbif = fresh()
gbif.records = [record(k) for k in range(5)]
gbif.count_of = {"2440902": 5, "2435099": 0}
r, o, m = run(taxa="Antilocapra americana; Puma concolor", extent=BOX)
counts = [asked_keys(q.json()["predicate"]) for q in web.asked("/v1/occurrence/search/predicate") if q.json()["limit"] == 0]
check("fetch, several names, one with nothing that matches: a warning names it, after one count for each name",
      isinstance(r, dict) and r["written"] == 5 and counts == [["2440902", "2435099"], ["2440902"], ["2435099"]] and m.warned(ONE),
      (r, counts, m.warnings))
gbif = fresh()
gbif.records = [record(k) for k in range(5)]
gbif.count_of = {"2440902": 3, "2435099": 2}
r, o, m = run(taxa="Antilocapra americana; Puma concolor", extent=BOX)
n_two = len([q for q in web.asked("/v1/occurrence/search/predicate") if q.json()["limit"] == 0])
r1, o1, m1 = run(taxa="Antilocapra americana", extent=BOX)
n_one = len([q for q in web.asked("/v1/occurrence/search/predicate") if q.json()["limit"] == 0]) - n_two
gbif = fresh()
r0, o0, m0 = run(taxa="Antilocapra americana; Puma concolor", extent=BOX)
n_none = len([q for q in web.asked("/v1/occurrence/search/predicate") if q.json()["limit"] == 0])
check("fetch: several names that each have some bring three counts and no warning; one name, or several that find "
      "nothing at all, one count as before",
      (n_two, n_one, n_none) == (3, 1, 1) and not m.warned("has no records of") and not m1.warned("has no records of")
      and not m0.warned("has no records of"), (n_two, n_one, n_none, m.warnings))

# ---- request a download
gbif = fresh()
gbif.records = [record(i) for i in range(4)]
gbif.statuses = ["PREPARING", "RUNNING", "RUNNING", "SUCCEEDED"]
gbif.zip_bytes = open(zpath, "rb").read()
r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="Antilocapra americana", extent=BOX)
kept = os.path.join(work, G.DOWNLOADS_FOLDER, os.path.basename(o) + ".zip")
check("download: it returns what was written, the download's key, its DOI and where GBIF's file is kept",
      r == {"written": 2, "download_key": KEY, "doi": DOI, "download_file": kept}, r)
check("download: GBIF's own file is kept, whole, in Data_Downloads beside the geodatabase, named for the output",
      os.path.isfile(kept) and open(kept, "rb").read() == gbif.zip_bytes and not os.path.exists(kept + ".part"), kept)
check("download: asked of GBIF once, as the stored account, in the full (Darwin Core) form, with no e-mail notice",
      len(gbif.requested) == 1 and gbif.requested[0]["creator"] == USER and gbif.requested[0]["format"] == "DWCA"
      and gbif.requested[0]["sendNotification"] is False and gbif.requested[0]["predicate"]["type"] == "and", gbif.requested)
check("download: the run waits while GBIF prepares it, asking every 15 seconds", gbif.polls >= 4 and 44.0 <= sum(clock.slept) <= 76.0,
      (gbif.polls, sum(clock.slept)))
check("download: the messages name the account, the key, the citation and the file",
      m.has('Requesting the download on the GBIF account "maria".') and m.has("GBIF accepted the request: download " + KEY)
      and m.has("Cite this download as: GBIF.org (23 November 2026) GBIF Occurrence Download https://doi.org/" + DOI)
      and m.has("GBIF's original zip file is kept at " + kept), m.lines)
check("download: the password is in no message, no web address and no request's text",
      PASSWORD not in m.everything() and all(PASSWORD not in a.target and PASSWORD.encode() not in a.body for a in web.requests))
with_auth = [a for a in web.requests if "authorization" in a.headers]
check("download: the sign-in is sent with the request for the download and with nothing else",
      [(a.method, a.path) for a in with_auth] == [("POST", "/v1/occurrence/download/request")] and with_auth[0].headers["authorization"] == BASIC,
      [(a.method, a.path) for a in with_auth])
md = arcpy.metadata.Metadata(o)
check("download: the metadata carries the key, the DOI and the citation",
      ("GBIF download %s, DOI %s" % (KEY, DOI)) in (md.summary or "") and DOI in (md.credits or ""), (md.summary, md.credits))
rows_ = table(o)
check("download: the points are written with the sources' names and the photographs' addresses",
      [x["gbifID"] for x in rows_] == ["4011000001", "4011000002"] and rows_[1]["datasetName"] == TITLES[DS2]
      and rows_[0]["photoURL"] == "https://example.org/1a.jpg", [x["gbifID"] for x in rows_])

gbif = fresh()
gbif.records = [record(1)]
account[0] = None
r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
check("download, no sign-in stored: refused with where to sign in, and GBIF is asked for nothing",
      isinstance(r, G.GbifError) and "no sign-in is stored on this computer" in str(r) and gbif.requested == []
      and web.asked("/v1/occurrence/search/predicate") == [], repr(r))
gbif = fresh()
gbif.records = [record(1)]
gbif.account_ok = False
r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
check("download, GBIF does not accept the stored sign-in: said plainly, naming the account and never the password",
      isinstance(r, G.GbifError) and r.status == 401 and 'GBIF did not accept the stored sign-in for the account "maria"' in str(r)
      and PASSWORD not in str(r) and PASSWORD not in m.everything(), repr(r))
gbif = fresh()
r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
check("download, nothing matches: no download is asked of GBIF, and the feature class is empty",
      isinstance(r, dict) and r["written"] == 0 and gbif.requested == [] and m.warned("no download was requested from GBIF"), (r, m.warnings))
gbif = fresh()
gbif.records = [record(1)]
gbif.statuses = ["RUNNING"]
r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902", max_wait_minutes=2)
check("download, GBIF not finished within the longest wait: the run stops and says how to load it later",
      isinstance(r, G.GbifError) and ("GBIF had not finished download %s after" % KEY) in str(r) and "The request is still running "
      "at GBIF and stays on the account" in str(r) and G.METHOD_LOAD in str(r) and gbif.cancelled == [], repr(r))
for bad in ("FAILED", "KILLED", "CANCELLED"):
    gbif = fresh()
    gbif.records = [record(1)]
    gbif.statuses = ["RUNNING", bad]
    r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
    check("download, GBIF reports it %s: said in words" % bad.lower(),
          isinstance(r, G.GbifError) and ("GBIF did not finish download %s (status: %s)." % (KEY, G.status_words(bad))) in str(r), repr(r))

# cancelling during the wait: the request is cancelled at GBIF too
gbif = fresh()
gbif.records = [record(1)]
gbif.statuses = ["RUNNING"]


def cancel_now(seconds, cancelled):
    raise G.Cancelled()


with pointed(G, _sleep=cancel_now):
    r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
dels = [a for a in web.requests if a.method == "DELETE"]
check("cancelled while GBIF prepares the download: the request is cancelled at GBIF as well, with the sign-in, and the run says so",
      isinstance(r, G.Cancelled) and ("The request was cancelled at GBIF as well (download %s)." % KEY) in str(r)
      and gbif.cancelled == [KEY] and len(dels) == 1 and dels[0].headers.get("authorization") == BASIC, (repr(r), gbif.cancelled))
gbif = fresh()
web.forget()
web.answer("/v1/occurrence/download/request/", status=500, body="no", method="DELETE")
gbif = FakeGbif(web)
gbif.records = [record(1)]
gbif.statuses = ["RUNNING"]
with pointed(G, _sleep=cancel_now):
    r, o, m = run(method=G.METHOD_DOWNLOAD, taxa="2440902")
check("cancelled, and GBIF cannot be told: the run says the download is still being prepared there, and where to cancel it",
      isinstance(r, G.Cancelled) and "the request could not be cancelled at GBIF" in str(r) and KEY in str(r), repr(r))

# a study area too detailed for GBIF's download service
gbif = fresh()
gbif.records = [record(1)]
gbif.statuses = ["SUCCEEDED"]
star = arcpy.management.CreateFeatureclass(gdb, "star", "POLYGON", spatial_reference=SR84)[0]
n_pts = 12000
ring = [arcpy.Point(-111.5 + (0.4 if k % 2 else 0.2) * math.cos(2 * math.pi * k / n_pts),
                    35.5 + (0.4 if k % 2 else 0.2) * math.sin(2 * math.pi * k / n_pts)) for k in range(n_pts)]
with arcpy.da.InsertCursor(star, ["SHAPE@"]) as c:
    c.insertRow((arcpy.Polygon(arcpy.Array(ring + [ring[0]]), SR84),))
gbif.zip_bytes = open(make_zip(os.path.join(work, "star.zip"), [
    dwca_row(1, lat="35.5", lon="-111.5"),                       # at the middle of the star: inside it
    dwca_row(2, lat="35.5", lon="-111.15"),                      # between two points of the star: in its hull only
    dwca_row(3, lat="35.5", lon="-111.21")]), "rb").read()       # the same
r, o, m = run(method=G.METHOD_DOWNLOAD, study_area=star)
wkt = gbif.requested[0]["predicate"]["geometry"] if gbif.requested and "geometry" in gbif.requested[0]["predicate"] else \
    [c for c in (gbif.requested[0]["predicate"].get("predicates") or []) if c.get("type") == "within"][0]["geometry"] if gbif.requested else ""
check("a study area of 12,000 corners: GBIF is asked for a simpler shape of no more than 10,000, and the run explains",
      isinstance(r, dict) and 3 < wkt.count(",") + 1 <= 10000 and m.has("The study area polygon is very detailed: its outline has 12,001 vertices"),
      (repr(r)[:100], wkt.count(",") + 1, m.lines[:3]))
check("a study area of 12,000 corners: the records are then cut to the true study area",
      isinstance(r, dict) and r["written"] == 1 and m.has("Left out 2 outside the true study area.")
      and m.has("including the 2 outside the true study area that were left out of the feature class"), (repr(r)[:100], m.lines))

# ---- load an existing download
gbif = fresh()
gbif.zip_bytes = open(zpath, "rb").read()
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
check("existing download, by its key: fetched from GBIF, kept and loaded, with no sign-in",
      isinstance(r, dict) and r["written"] == 2 and r["download_key"] == KEY and r["doi"] == DOI and os.path.isfile(r["download_file"])
      and m.has("Loading GBIF download %s (DOI %s)." % (KEY, DOI)) and all("authorization" not in a.headers for a in web.requests),
      (repr(r), m.lines[:3]))
check("existing download: the run says that the other choices are not applied again",
      m.has("The other choices (species, dates, kinds of record and so on) were applied by GBIF when the download was made"))
# (independent review, 25 December 2026) the kept file of ANOTHER download, under the same name, was replaced without a word
OTHER = "0099999-260101123456789"
dl_dir = os.path.join(work, G.DOWNLOADS_FOLDER)
theirs = os.path.join(dl_dir, "Pronghorn.zip")
with zipfile.ZipFile(theirs, "w") as z_:
    z_.writestr("occurrence.txt", "\t".join(COLS) + "\n" + dwca_row(7) + "\n")
    z_.writestr("metadata.xml", "<eml><dataset><title>GBIF Occurrence Download %s</title></dataset></eml>" % OTHER)
before_ = open(theirs, "rb").read()
check("kept zip: no file of that name, or the file of this same download: the name is the output's",
      G.kept_zip_path(dl_dir, "No_Such_Name", KEY) == (os.path.join(dl_dir, "No_Such_Name.zip"), None)
      and G.kept_zip_path(dl_dir, "Pronghorn", OTHER) == (theirs, None), G.kept_zip_path(dl_dir, "Pronghorn", OTHER))
check("kept zip: the file of another download stays, and this download's file has its key in its name",
      G.kept_zip_path(dl_dir, "Pronghorn", KEY) == (os.path.join(dl_dir, "Pronghorn_%s.zip" % KEY),
                                                    "the file of another GBIF download (%s)" % OTHER),
      G.kept_zip_path(dl_dir, "Pronghorn", KEY))
open(os.path.join(dl_dir, "Notes.zip"), "w").write("not a zip at all")
check("kept zip: a file of that name that is no GBIF download stays too",
      G.kept_zip_path(dl_dir, "Notes", KEY) == (os.path.join(dl_dir, "Notes_%s.zip" % KEY), "which is not the file of this download"),
      G.kept_zip_path(dl_dir, "Notes", KEY))
gbif = fresh()
gbif.zip_bytes = open(zpath, "rb").read()
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY, out=os.path.join(gdb, "Pronghorn"))
check("kept zip: a run whose output has the name of another download's kept file leaves that file as it was, keeps its own "
      "beside it, and says so",
      isinstance(r, dict) and open(theirs, "rb").read() == before_
      and r["download_file"] == os.path.join(dl_dir, "Pronghorn_%s.zip" % KEY) and os.path.isfile(r["download_file"])
      and open(r["download_file"], "rb").read() == gbif.zip_bytes
      and m.has("already holds a file named Pronghorn.zip, the file of another GBIF download (%s), and it was kept as it is. "
                "The file of this download is named Pronghorn_%s.zip." % (OTHER, KEY)), (repr(r)[:200], m.lines[:6]))
gbif = fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download=' "%s" ' % zpath, extent=arcpy.Extent(-112, 35, -111, 36, spatial_reference=SR84))
check("existing download, by its file: loaded from the file where it is, and cut to the rectangle given",
      isinstance(r, dict) and r["download_file"] == zpath and r["download_key"] == KEY and r["written"] == 2
      and m.has("The records of the download are cut to the study area given here.") and m.has("GBIF's original zip file is at " + zpath)
      and web.asked("/files/") == [], (repr(r), m.lines))
gbif = fresh()
web.forget()                             # GBIF cannot be reached at all: nothing is prepared, so every request gets 404
nokey = make_zip(os.path.join(work, "nokey.zip"), FOUR, metadata=False)
r, o, m = run(method=G.METHOD_LOAD, existing_download=nokey)
check("existing download, a file that does not say which download it is, with GBIF out of reach: still loaded, with a warning",
      isinstance(r, dict) and r["written"] == 2 and r["download_key"] is None and r["doi"] is None
      and m.warned("The zip file does not say which GBIF download it is"), (repr(r), m.warnings))
web.forget()
gbif = fresh()
for st, words in (("FILE_ERASED", "GBIF has erased the file of download %s" % KEY), ("FAILED", "Download %s cannot be loaded (status: failed)." % KEY)):
    gbif = fresh()
    gbif.statuses = [st]
    r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
    check("existing download that GBIF reports as %s: said in words" % G.status_words(st), isinstance(r, G.GbifError) and words in str(r), repr(r))
gbif = fresh()
gbif.format = "SPECIES_LIST"
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
check("existing download that is a list of species: refused, since it has no places", isinstance(r, G.GbifError)
      and "A species-list download has no coordinates" in str(r), repr(r))
gbif = fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download="0099999-260101123456789")
check("existing download, a key GBIF does not have", isinstance(r, G.GbifError) and "GBIF has no download with the key 0099999-260101123456789." in str(r), repr(r))
r, o, m = run(method=G.METHOD_LOAD, existing_download=os.path.join(work, "no_such.zip"))
check("existing download, neither a key nor a file", isinstance(r, G.GbifError) and "is neither a GBIF download key" in str(r), repr(r))

# a download that is cut off on its way here
gbif = fresh()
web.forget()
big = open(zpath, "rb").read()
web.fail("/files/", "cut", body=big)
gbif = FakeGbif(web)
gbif.zip_bytes = big
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
kept = os.path.join(work, G.DOWNLOADS_FOLDER, os.path.basename(o) + ".zip")
check("a download cut off on its way: the run fails, and does not load half a file as if it were whole",
      isinstance(r, Exception) and not arcpy.Exists(o), repr(r))
check("a download cut off on its way: the message says that the file was cut off, how much came, and what to do",
      isinstance(r, G.GbifError) and "The file of download %s was cut off on its way from GBIF, twice (" % KEY in str(r)
      and "so it was not kept" in str(r) and 'run the tool again with the method "%s" and that key' % G.METHOD_LOAD in str(r), "it says: %s" % r)
check("a download cut off on its way: it is tried a second time, and not a third", len(web.asked("/files/")) == 2, len(web.asked("/files/")))
folder_ = os.path.dirname(kept)
check("a download cut off on its way: no broken file, and no working file, is left in Data_Downloads",
      not os.path.exists(kept) and not [n for n in (os.listdir(folder_) if os.path.isdir(folder_) else []) if n.endswith(".part")],
      "left: %s" % (os.listdir(folder_) if os.path.isdir(folder_) else None))
gbif = fresh()
web.forget()
web.fail("/files/", "cut", body=big, times=1)
gbif = FakeGbif(web)
gbif.zip_bytes = big
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
kept = os.path.join(work, G.DOWNLOADS_FOLDER, os.path.basename(o) + ".zip")
check("a download cut off once and whole the second time: the run goes on, and the file kept is the whole one",
      isinstance(r, dict) and arcpy.Exists(o) and len(web.asked("/files/")) == 2 and os.path.isfile(kept) and open(kept, "rb").read() == big,
      repr(r))
gbif = fresh()
web.forget()
web.fail("/files/", "cut stream", body=big)
gbif = FakeGbif(web)
gbif.zip_bytes = big
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY)
kept = os.path.join(work, G.DOWNLOADS_FOLDER, os.path.basename(o) + ".zip")
check("a download sent in pieces with no length promised, and cut off: refused in the same words, and nothing kept",
      isinstance(r, G.GbifError) and "was cut off on its way from GBIF, twice" in str(r) and not arcpy.Exists(o) and not os.path.exists(kept),
      repr(r))

# ---- what is refused before GBIF is asked anything
gbif = fresh()
for name, kw, words in (
        ("a method that is not one of the three", dict(method="Guess", taxa="2440902"), "The method must be one of: Fetch directly; Request a GBIF download; Load an existing GBIF download."),
        ("loading, with no download named", dict(method=G.METHOD_LOAD), "Give the existing download: its GBIF key"),
        ("a download named, with another method", dict(taxa="2440902", existing_download=KEY), "An existing download is named, so choose the method"),
        ("a study area and a rectangle together", dict(study_area=star, extent=BOX), "Give a study area layer or a rectangle, not both."),
        ("nothing chosen at all", dict(), "Choose at least one species or group, a study area, or a country."),
        ("years the wrong way round", dict(taxa="2440902", year_from=2024, year_to=2020), "The first year is later than the last year."),
        ("an uncertainty of zero", dict(taxa="2440902", max_uncertainty_m=0), "The coordinate uncertainty must be a number of meters greater than zero")):
    r, o, m = run(**kw)
    check("refused: %s" % name, isinstance(r, G.GbifError) and words in str(r) and not arcpy.Exists(o), repr(r))
check("refused: none of those asked GBIF for records or for a download",
      [a for a in web.requests if "search/predicate" in a.path or "download" in a.path] == [])
r, o, m = run(taxa="2440902", out=os.path.join(work, "points.shp"))
check("refused: an output outside a geodatabase, with an example of the right form",
      isinstance(r, G.GbifError) and "GBIF_occurrences (the field names are too long for a shapefile)" in str(r), repr(r))

# =========================================================================================================
#  7. the minor faults of the independent review (25 December 2026)
# =========================================================================================================
def tried(fn):
    try:
        return fn(), None
    except BaseException as e__:                                      # noqa: BLE001
        return None, e__


# ---- a taxon key that GBIF's taxon service (version 2) does not list and its species service (version 1) knows.
# The species service's answers here are MADE UP in the form of GBIF's documented name usage: none was seen.
def species_v1(q):
    key_ = q.path.rsplit("/", 1)[1]
    if key_ == "2440902":
        return {"key": 2440902, "nubKey": 2440902, "datasetKey": G.BACKBONE, "rank": "SPECIES",
                "scientificName": "Antilocapra americana (Ord, 1815)", "canonicalName": "Antilocapra americana",
                "taxonomicStatus": "ACCEPTED", "synonym": False}
    if key_ == "2435104":
        return {"key": 2435104, "nubKey": 2435104, "datasetKey": G.BACKBONE, "rank": "SPECIES",
                "scientificName": "Felis concolor Linnaeus, 1771", "canonicalName": "Felis concolor",
                "taxonomicStatus": "SYNONYM", "synonym": True, "acceptedKey": 2435099,
                "accepted": "Puma concolor (Linnaeus, 1771)"}
    if key_ == "100000001":                        # a name of another checklist, not of the backbone
        return {"key": 100000001, "nubKey": 2440902, "datasetKey": "00000000-0000-0000-0000-00000000abcd",
                "scientificName": "Antilocapra americana", "rank": "SPECIES", "taxonomicStatus": "ACCEPTED"}
    return 404, {}, "Entity not found"


def v2_lost(status=404):
    fresh()
    web.forget()
    web.answer("/v2/taxon/", status=status, body="Entity not found" if status == 404 else "busy")
    web.answer("/v1/species/", handler=species_v1)
    return FakeGbif(web)


gbif = v2_lost()
said, warned = [], []
got_, e_ = tried(lambda: G.resolve_taxa("Antilocapra americana (2440902)", said.append, warned.append))
check("taxon key: a key that the taxon service does not list and the species service knows is used, with a warning",
      got_ == ["2440902"] and len(warned) == 1 and "taxon service did not list the key 2440902" in warned[0]
      and "The search goes on with the key" in warned[0]
      and said == ["Species or group: Antilocapra americana (Ord, 1815) (species; GBIF taxon key 2440902)."],
      (got_, repr(e_), said, warned))
said, warned = [], []
got_, e_ = tried(lambda: G.resolve_taxa("2435104", said.append, warned.append))
check("taxon key: an older name known only to the species service is still searched under its accepted name",
      got_ == ["2435099"] and any("GBIF treats Felis concolor Linnaeus, 1771 as an older name (a synonym) of Puma concolor "
                                   "(Linnaeus, 1771) (GBIF taxon key 2435099)" in w_ for w_ in warned),
      (got_, repr(e_), warned))
e_ = error_of(lambda: G.resolve_taxa("100000001", [].append, [].append))
check("taxon key: a key of another checklist, which the species service knows, is refused as no key of the backbone",
      isinstance(e_, G.GbifError) and "100000001 is not a taxon key in the GBIF backbone taxonomy." in str(e_), repr(e_))
e_ = error_of(lambda: G.resolve_taxa("999", [].append, [].append))
check("taxon key: a key that neither service knows is refused",
      isinstance(e_, G.GbifError) and "999 is not a taxon key in the GBIF backbone taxonomy." in str(e_), repr(e_))
gbif = v2_lost()
gbif.records = [record(i) for i in range(3)]
r, o, m = run(taxa="2440902")
check("taxon key: a whole run goes on with such a key, and the warning is among its warnings",
      isinstance(r, dict) and r["written"] == 3 and m.warned("taxon service did not list the key 2440902"),
      (repr(r)[:200], m.warnings))
gbif = v2_lost(503)
e_ = error_of(lambda: G.resolve_taxa("2440902", [].append, [].append))
check("taxon key: a taxon service in trouble (503) is reported as that, and the species service is not asked",
      isinstance(e_, G.GbifError) and e_.status == 503 and web.asked("/v1/species/") == [], (repr(e_), web.asked("/v1/species/")))

# ---- a name that GBIF knows in more than one group
gbif = fresh()
e_ = error_of(lambda: G.resolve_taxa("Morus", [].append))
check("names: a name GBIF has more than once is said to be that, with the taxon key as the cure, not a misspelling",
      isinstance(e_, G.GbifError) and "more than one taxon named \"Morus\"" in str(e_) and "taxon key" in str(e_)
      and "does not know the name" not in str(e_), repr(e_))


# ---- the pages of a direct fetch are added up
def fetch_pages(records_, total_):
    gbif_ = fresh()
    gbif_.records = records_
    f_ = G.GbifFilter()
    f_.taxon_keys = ["2440902"]
    said_, warned_ = [], []
    got__, e__ = tried(lambda: G.fetch_search(f_, total_, said_.append, lambda p_, t_: None, lambda: False,
                                              warn=warned_.append))
    return got__, e__, said_, warned_


got_, e_, said, warned = fetch_pages([record(i) for i in range(300)] + [record(i) for i in range(295, 695)], 700)
check("pages: a record that comes twice (GBIF's holdings changed between two pages) is kept once",
      got_ is not None and len(got_) == 695 and len(set(o_["key"] for o_ in got_)) == 695, (repr(e_), got_ and len(got_)))
check("pages: and the run warns of it, with the counts and the method that gives a fixed set",
      len(warned) == 1 and "GBIF counted 700 records that match, and its pages held 695 different records, with 5 of them "
      "sent twice (each is written once)." in warned[0] and 'use the method "Request a GBIF download"' in warned[0], warned)
got_, e_, said, warned = fetch_pages([record(i) for i in range(40)], 500)
check("pages: fewer than GBIF counted (40 of 500) is warned of",
      got_ is not None and len(got_) == 40 and len(warned) == 1
      and "GBIF counted 500 records that match, and its pages held 40 different records." in warned[0]
      and "sent twice" not in warned[0], (repr(e_), warned))
got_, e_, said, warned = fetch_pages([record(i) for i in range(650)], 650)
check("pages: a fetch whose pages add up to the count warns of nothing", got_ is not None and len(got_) == 650 and warned == [],
      (repr(e_), warned))
gbif = fresh()
gbif.records = [record(i) for i in range(300)]
gbif.says_count = 1000
r, o, m = run(taxa="2440902")
check("pages: a whole run that got 300 of the 1,000 GBIF counted writes the 300 and warns",
      isinstance(r, dict) and r["written"] == 300
      and m.warned("GBIF counted 1,000 records that match, and its pages held 300 different records."), (repr(r)[:200], m.warnings))

# ---- a server that asks to be left alone
ra_ = getattr(G, "retry_after", None)
check("the pause a server asks for: seconds, a date, or nothing",
      ra_ is not None and (ra_({"Retry-After": "120"}), ra_({"Retry-After": "soon"}), ra_({}), ra_(None),
                           ra_({"Retry-After": "Thu, 01 Jan 1970 00:10:00 GMT"}, now=0.0)) == (120.0, None, None, None, 600.0))


def fetch_refused(after, times, n=10):
    fresh()
    web.forget()
    web.answer("/v1/occurrence/search/predicate", status=429, body="slow down", headers={"Retry-After": after},
               times=times, method="POST")
    gbif_ = FakeGbif(web)
    gbif_.records = [record(i) for i in range(n)]
    f_ = G.GbifFilter()
    said_ = []
    got__, e__ = tried(lambda: G.fetch_search(f_, n, said_.append, lambda p_, t_: None, lambda: False))
    return got__, e__, said_


got_, e_, said = fetch_refused("120", 1)
check("asked to wait two minutes: the fetch waits what was asked, not 30 seconds, and says so",
      got_ is not None and len(got_) == 10 and said[:1] == ["GBIF asked this computer to slow down; waiting 2 minutes (1 of 5)."]
      and 119.0 <= sum(s_ for s_ in clock.slept if s_ >= 0.5) <= 122.0, (repr(e_), said[:1], sum(clock.slept)))
got_, e_, said = fetch_refused("3600", None)
check("asked to wait an hour: the fetch stops at once, asks nothing more, and says how long GBIF asked for",
      isinstance(e_, G.GbifError) and "no more requests for 60 minutes" in str(e_)
      and len(web.asked("/v1/occurrence/search/predicate")) == 1, (repr(e_), len(web.asked("/v1/occurrence/search/predicate"))))
fresh()
web.forget()
web.answer("/v1/dataset/", status=429, body="slow down")
gbif = FakeGbif(web)
titles_, e_ = tried(lambda: G.source_titles(["%08d-0000-0000-0000-000000000000" % i_ for i_ in range(60)], lambda: False))
check("names of the sources: after GBIF refuses a request for one, it is not asked for the other 59",
      titles_ == {} and e_ is None and len(web.asked("/v1/dataset/")) <= 4, (repr(e_), len(web.asked("/v1/dataset/"))))


# ---- trouble at GBIF while a download is waited for, or fetched
def is_status(q):
    return q.path == "/v1/occurrence/download/" + KEY


def download_run(prepare, **kw):
    fresh()
    web.forget()
    prepare()
    gbif_ = FakeGbif(web)
    gbif_.records = [record(i) for i in range(4)]
    gbif_.zip_bytes = open(zpath, "rb").read()
    r__, o__, m__ = run(method=G.METHOD_DOWNLOAD, taxa="2440902", **kw)
    return gbif_, r__, o__, m__


gbif, r, o, m = download_run(lambda: web.answer(is_status, status=502, body="bad gateway", times=3))
check("download: three failed answers in a row to the question about it do not end the run",
      isinstance(r, dict) and r["written"] == 2 and r["download_key"] == KEY and len(gbif.requested) == 1
      and m.has("GBIF could not be asked about download " + KEY), (repr(r)[:300], m.lines[-6:]))
gbif, r, o, m = download_run(lambda: web.answer(is_status, status=502, body="bad gateway"), max_wait_minutes=2)
asked_ = len(web.asked(is_status))
check("download: trouble that lasts past the longest wait stops the run with the key, the way to load it, and a caution "
      "against asking twice",
      isinstance(r, G.GbifError) and KEY in str(r) and G.METHOD_LOAD in str(r) and "second download" in str(r)
      and len(gbif.requested) == 1 and gbif.cancelled == [], repr(r))
check("download: during the trouble GBIF is asked at growing intervals, a handful of times in two minutes",
      1 <= asked_ <= 6, asked_)
gbif, r, o, m = download_run(lambda: web.answer("/files/", status=503, body="busy", times=1))
check("download: a 503 to the first request for the file is waited out",
      isinstance(r, dict) and r["written"] == 2 and m.has("GBIF did not send the file of download " + KEY)
      and len(web.asked("/files/")) == 2, (repr(r)[:300], len(web.asked("/files/"))))
gbif, r, o, m = download_run(lambda: web.answer("/files/", status=503, body="busy"))
check("download: a file GBIF goes on refusing: given up after five waits, with the key and the way to load it later",
      isinstance(r, G.GbifError) and KEY in str(r) and G.METHOD_LOAD in str(r) and len(web.asked("/files/")) == 6,
      (repr(r), len(web.asked("/files/"))))
gbif, r, o, m = download_run(lambda: web.answer("/files/", status=404, body="gone"))
check("download: a file GBIF does not have (404) is reported at once, with the key",
      isinstance(r, G.GbifError) and KEY in str(r) and len(web.asked("/files/")) == 1, (repr(r), len(web.asked("/files/"))))
gbif, r, o, m = download_run(lambda: web.answer(lambda q: q.path == "/v1/occurrence/download/request", status=429, body="",
                                                method="POST"))
check("download: GBIF refuses the request itself (429): the message is about the account's downloads, not about a fetch",
      isinstance(r, G.GbifError) and r.status == 429 and "Wait until a download on the account has finished" in str(r)
      and "request a download instead" not in str(r), repr(r))

# ---- a redirection of the request that carries the sign-in
other = StandIn()
other.answer(None, body='"0099999-260101123456789"')
gbif, r, o, m = download_run(lambda: web.answer(lambda q: q.path == "/v1/occurrence/download/request", status=302, body="",
                                                headers={"Location": other.url + "v1/occurrence/download/request"},
                                                method="POST"))
leaked_ = [a_ for a_ in other.requests if "authorization" in a_.headers]
check("sign-in: a redirection of the download request to another server is not followed, and the sign-in is not sent there",
      isinstance(r, G.GbifError) and "another address" in str(r) and leaked_ == [] and PASSWORD not in str(r),
      (repr(r), other.requests))
other.close()

# ---- a file that is not a whole zip, with no fault of the transfer to show it
fresh()
web.forget()
web.answer("/files/", body=big[:len(big) // 2], headers={"Content-Type": "application/zip"})
gbif = FakeGbif(web)
gbif.zip_bytes = big
o_ = out_fc()
kept_ = os.path.join(work, G.DOWNLOADS_FOLDER, os.path.basename(o_) + ".zip")
open(kept_, "wb").write(big)                 # the good file an earlier run kept for this download
r, o, m = run(method=G.METHOD_LOAD, existing_download=KEY, out=o_)
check("a file that came with no fault of transfer and is not a whole zip: not kept, and the earlier file of that name stays",
      isinstance(r, G.GbifError) and "is not a whole zip file" in str(r) and KEY in str(r)
      and open(kept_, "rb").read() == big and not os.path.exists(kept_ + ".part"), repr(r))

# ---- a load that writes nothing, and a load with GBIF out of reach
fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download=make_zip(os.path.join(work, "none.zip"), []))
check("existing download with no records: an empty feature class, with a warning",
      isinstance(r, dict) and r["written"] == 0 and m.warned("The download holds no records, so the output feature class is empty"),
      (repr(r)[:200], m.warnings))
fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download=zpath, extent=arcpy.Extent(10, 10, 11, 11, spatial_reference=SR84))
check("existing download with no record inside the study area given: an empty feature class, with a warning that says why",
      isinstance(r, dict) and r["written"] == 0 and m.warned("so the output feature class is empty")
      and m.warned("2 outside the study area given here"), (repr(r)[:200], m.warnings))
fresh()
web.forget()                                 # GBIF out of reach: every request gets 404
r, o, m = run(method=G.METHOD_LOAD, existing_download=zpath)
check("existing download loaded with GBIF out of reach: the run warns that its DOI and citation are missing, with its page",
      isinstance(r, dict) and r["download_key"] == KEY and r["doi"] is None and m.warned("DOI and citation")
      and m.warned("https://www.gbif.org/occurrence/download/" + KEY), (repr(r)[:200], m.warnings))
fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download=zpath)
check("existing download loaded with GBIF in reach: no such warning", isinstance(r, dict) and r["doi"] == DOI
      and not m.warned("DOI and citation"), m.warnings)

# ---- GBIF's Simple format: its 50 columns (GBIF's documentation of SIMPLE_CSV), and the fields they leave empty
SIMPLE_COLS = ("gbifID datasetKey occurrenceID kingdom phylum class order family genus species infraspecificEpithet "
               "taxonRank scientificName verbatimScientificName verbatimScientificNameAuthorship countryCode locality "
               "stateProvince occurrenceStatus individualCount publishingOrgKey decimalLatitude decimalLongitude "
               "coordinateUncertaintyInMeters coordinatePrecision elevation elevationAccuracy depth depthAccuracy eventDate "
               "day month year taxonKey speciesKey basisOfRecord institutionCode collectionCode catalogNumber recordNumber "
               "identifiedBy dateIdentified license rightsHolder recordedBy typeStatus establishmentMeans lastInterpreted "
               "mediaType issue").split()
NINE = "infoWithheld, dataGeneralized, sex, lifeStage, reproCondition, behavior, county, iucnRedList and photoURL"
rows_ = []
for i_ in range(3):
    v_ = dict((c_, "") for c_ in SIMPLE_COLS)
    v_.update({"gbifID": str(4011000000 + i_), "datasetKey": DS1, "species": "Antilocapra americana",
               "scientificName": "Antilocapra americana (Ord, 1815)", "decimalLatitude": "35.2",
               "decimalLongitude": "-111.6", "license": "CC_BY_4_0", "mediaType": "StillImage"})
    rows_.append("\t".join(v_[c_] for c_ in SIMPLE_COLS))
simple50 = os.path.join(work, "simple50.zip")
with zipfile.ZipFile(simple50, "w") as z_:
    z_.writestr(KEY + ".csv", "\t".join(SIMPLE_COLS) + "\n" + "\n".join(rows_) + "\n")
check("Simple format: the test's file has GBIF's 50 columns", len(SIMPLE_COLS) == 50 == len(set(SIMPLE_COLS)))
got_, e_ = tried(lambda: G.fields_without_column(SIMPLE_COLS))
check("Simple format: eight of the tool's fields have no column in it (the first photograph is the ninth)",
      got_ == NINE.replace(" and photoURL", "").split(", "), (got_, repr(e_)))
fresh()
r, o, m = run(method=G.METHOD_LOAD, existing_download=simple50)
check("Simple format: the run names all nine fields that are empty",
      isinstance(r, dict) and r["written"] == 3 and m.has("9 fields are empty (" + NINE + ")"),
      (repr(r)[:200], [s_ for s_ in m.lines if "Simple" in s_]))
fresh()
web.forget()                                 # GBIF out of reach: no titles of the sources can be had
r, o, m = run(method=G.METHOD_LOAD, existing_download=simple50)
check("Simple format with GBIF out of reach: the name of the source is the tenth field named as empty",
      isinstance(r, dict) and r["written"] == 3 and m.has("10 fields are empty (") and m.has("county, datasetName, "),
      (repr(r)[:200], [s_ for s_ in m.lines if "Simple" in s_]))

# ---- text is cut by the units a geodatabase counts (a character outside the Basic Multilingual Plane is two)
EMOJI = "\U0001F600"
LOC = [f_[3] for f_ in G.FIELDS if f_[0] == "locality"][0]
wr_ = G.WriteResult()
cut_ = [G._convert("T", 500, t_, wr_) for t_ in ("x" * 499 + EMOJI, "x" * 250 + EMOJI + "y" * 400, "x" * 498 + EMOJI)]
check("text: cut to its field by UTF-16 units, never through the middle of a character",
      cut_ == ["x" * 499, "x" * 250 + EMOJI + "y" * 248, "x" * 498 + EMOJI] and wr_.truncated == 2
      and all(len(s_.encode("utf-16-le")) // 2 <= 500 for s_ in cut_), [len(s_) for s_ in cut_])
o_ = out_fc()
r_, e_ = tried(lambda: G.write_points(o_, iter([(-111.6, 35.2, True, {"gbifID": "1", "locality": "x" * (LOC - 1) + EMOJI})])))
check("text: a value as long as its field that holds an emoji is written (it stopped the run: 'Field length exceeded')",
      e_ is None and r_ is not None and r_.written == 1 and r_.truncated == 1, repr(e_))


# ---- a rectangle across 180 degrees of longitude
def spans_(polys_):
    return sorted((round(min(p_[0] for p_ in poly_[0]), 9), round(max(p_[0] for p_ in poly_[0]), 9))
                  for poly_ in polys_)


for name_, ext_ in (("170 to 190, no coordinate system", arcpy.Extent(170, 50, 190, 60)),
                    ("170 to 190, WGS 84", arcpy.Extent(170, 50, 190, 60, spatial_reference=SR84)),
                    ("-190 to -170, WGS 84", arcpy.Extent(-190, 50, -170, 60, spatial_reference=SR84))):
    got_, e_ = tried(lambda: G.study_area_polygons(extent=ext_))
    check("rectangle counted past 180 degrees (%s): taken in its two pieces on either side of 180" % name_,
          got_ is not None and spans_(got_) == [(-180.0, -170.0), (170.0, 180.0)], (repr(e_), got_ and spans_(got_)))
ww_ = getattr(G, "wide_rectangle_words", lambda e__: "no such function")
wide_ = ww_(arcpy.Extent(-170, 50, 170, 60))
check("rectangle more than 180 degrees wide: the words say how wide it is and how to give the one across 180",
      isinstance(wide_, str) and "340 degrees of longitude wide" in wide_ and "170 to 190" in wide_, wide_)
check("rectangle: no such words for an ordinary one, one past 180, or one in a projected coordinate system",
      ww_(BOX) is None and ww_(arcpy.Extent(170, 50, 190, 60)) is None
      and ww_(arcpy.Extent(300000, 3900000, 700000, 4100000, spatial_reference=utm12_)) is None)
gbif = fresh()
gbif.records = [record(i) for i in range(3)]
r, o, m = run(taxa="2440902", extent=arcpy.Extent(170, 50, 190, 60, spatial_reference=SR84))
asked_ = web.asked("/v1/occurrence/search/predicate")
geom_ = [c_["geometry"] for c_ in asked_[0].json()["predicate"]["predicates"] if c_.get("type") == "within"] if asked_ else []
check("rectangle 170 to 190 through the tool: GBIF is asked for the two pieces, with no longitude past 180",
      isinstance(r, dict) and len(geom_) == 1 and geom_[0].startswith("MULTIPOLYGON") and "190" not in geom_[0]
      and "-180 50" in geom_[0] and "180 60" in geom_[0], (repr(r)[:200], geom_))
gbif = fresh()
gbif.records = [record(i) for i in range(3)]
r, o, m = run(taxa="2440902", extent=arcpy.Extent(-170, 50, 170, 60, spatial_reference=SR84))
check("rectangle -170 to 170 through the tool (what ArcGIS makes of 170 to -170): the run warns of its width",
      isinstance(r, dict) and m.warned("340 degrees of longitude wide"), (repr(r)[:200], m.warnings))

check("at the end: nothing tried to reach another computer", guard.attempts == [], guard.attempts)
point.__exit__(None, None, None)
check("at the end: the engine's own addresses are put back", G.V1 == "https://api.gbif.org/v1/" and G.V2 == "https://api.gbif.org/v2/")
for k, v in env_before.items():
    if v is not None:
        os.environ[k] = v
web.close()
guard.stop()

print("\n%d passed, %d failed%s" % (passed, failed, " (and %d known faults not yet fixed)" % known if known else ""))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
