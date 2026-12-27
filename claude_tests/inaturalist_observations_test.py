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

"""iNaturalist Observations (inaturalist_observations.py). Nothing here
touches iNaturalist or the internet: a stand-in service on this computer
(stand_in_service.py) answers in iNaturalist's form with made-up
observations, and a guard stops any attempt to reach another computer. The
engine's waits (a second between requests, a minute when asked to slow down)
run against a clock of the test's own, so the suite takes seconds.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" inaturalist_observations_test.py
"""
import datetime
import glob
import os
import shutil
import sys
import tempfile
import time as real_time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
import arcpy  # noqa: E402
import gbif_occurrences as G  # noqa: E402
import inaturalist_observations as I  # noqa: E402
from stand_in_service import StandIn, no_internet, pointed  # noqa: E402

guard = no_internet()                    # from here on, nothing may reach another computer
# spool files that were in the temporary folder before the suite began are another program's, and no fault of a run
SPOOLS_BEFORE = set(glob.glob(os.path.join(tempfile.gettempdir(), "inaturalist_*.jsonl.gz")))


def spools_left():
    return sorted(set(glob.glob(os.path.join(tempfile.gettempdir(), "inaturalist_*.jsonl.gz"))) - SPOOLS_BEFORE)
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


def error_of(fn, kind=Exception):
    try:
        fn()
        return None
    except kind as e:
        return e


def refused(name, fn, has, status=None):
    e = error_of(fn)
    check(name, isinstance(e, I.INatError) and has in str(e) and (status is None or e.status == status),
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


class Clock:
    """Stands in for the engine's ``time``: sleeping takes no time and is written down."""

    def __init__(self):
        self.now = 1000.0
        self.slept = []

    def time(self):
        self.now += 0.001                # a request takes a moment
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(float(seconds), 3))
        self.now += float(seconds)


# ---------------------------------------------------------------------------------------------------------
#  a made-up iNaturalist
# ---------------------------------------------------------------------------------------------------------
NAMES = {1: ("kingdom", "Animalia"), 2: ("phylum", "Chordata"), 40151: ("class", "Mammalia"),
         152870: ("order", "Artiodactyla"), 42427: ("family", "Antilocapridae"), 42428: ("genus", "Antilocapra"),
         42429: ("species", "Antilocapra americana"), 42158: ("family", "Cervidae"), 42219: ("genus", "Odocoileus"),
         5000: ("species", "Odocoileus hemionus"), 5001: ("subspecies", "Odocoileus hemionus eremicus"),
         355675: ("subphylum", "Vertebrata")}
ANCESTORS = {42429: [1, 2, 355675, 40151, 152870, 42427, 42428], 42428: [1, 2, 355675, 40151, 152870, 42427],
             5000: [1, 2, 355675, 40151, 152870, 42158, 42219], 5001: [1, 2, 355675, 40151, 152870, 42158, 42219, 5000]}
COMMON = {42429: "Pronghorn", 5000: "Mule Deer", 5001: "Burro Mule Deer"}


def taxon(tid, **over):
    t = {"id": tid, "name": NAMES[tid][1], "rank": NAMES[tid][0], "preferred_common_name": COMMON.get(tid),
         "iconic_taxon_name": "Mammalia", "ancestor_ids": ANCESTORS[tid], "threatened": False, "introduced": False,
         "native": True, "endemic": False}
    t.update(over)
    return t


def obs(i, lat=35.2, lon=-111.6, tid=42429, **over):
    o = {"id": i, "uri": "https://www.inaturalist.org/observations/%d" % i, "quality_grade": "research",
         "captive": False, "observed_on": "2024-05-17", "time_observed_at": "2024-05-17T08:30:00-07:00",
         "created_at": "2024-05-18T10:00:00-07:00",
         "observed_on_details": {"year": 2024, "month": 5, "day": 17, "hour": 8},
         "location": None if lat is None else "%s,%s" % (lat, lon), "positional_accuracy": 12,
         "public_positional_accuracy": 12, "obscured": False, "geoprivacy": None, "taxon_geoprivacy": "open",
         "place_guess": "Flagstaff, AZ, USA", "species_guess": "Pronghorn", "description": None,
         "license_code": "cc-by-nc", "identifications_count": 3, "num_identification_agreements": 2,
         "num_identification_disagreements": 0, "user": {"login": "maria", "name": "Maria Lopez"},
         "taxon": taxon(tid), "annotations": [], "photos": [], "sounds": []}
    o.update(over)
    return o


TERMS = [{"id": 1, "label": "Life Stage", "values": [{"id": 2, "label": "Adult"}, {"id": 8, "label": "Juvenile"}]},
         {"id": 9, "label": "Sex", "values": [{"id": 10, "label": "Female"}, {"id": 11, "label": "Male"}]},
         {"id": 22, "label": "Evidence of Presence", "values": [{"id": 24, "label": "Organism"}, {"id": 26, "label": "Track"}]},
         {"id": 17, "label": "Alive or Dead", "values": [{"id": 18, "label": "Alive"}, {"id": 19, "label": "Dead"}]}]
PLACES = [{"id": 40, "name": "Arizona", "display_name": "Arizona, US", "admin_level": 10},
          {"id": 2764, "name": "Arizona", "display_name": "Arizona, Atl\u00e1ntida, HN", "admin_level": 20},
          # the three places named Georgia, with the center and rectangle iNaturalist gave the reviewers for the first
          # two (23 December 2026); the town's rectangle is made up, and given as text as some answers give it
          {"id": 8857, "name": "Georgia", "display_name": "Georgia", "admin_level": 0,
           "location": "42.1859747148,43.4699940734", "bounding_box_geojson": {"type": "Polygon", "coordinates": [[
               [40.0102, 41.0385], [40.0102, 43.5845], [46.7214, 43.5845], [46.7214, 41.0385], [40.0102, 41.0385]]]}},
          {"id": 23, "name": "Georgia", "display_name": "Georgia, US", "admin_level": 10,
           "location": "32.6386108576,-83.4271400062", "bounding_box_geojson": {"type": "Polygon", "coordinates": [[
               [-85.605165, 30.355757], [-85.605165, 35.000659], [-80.751429, 35.000659], [-80.751429, 30.355757],
               [-85.605165, 30.355757]]]}},
          {"id": 9218, "name": "Georgia", "display_name": "Georgia, US, VT", "admin_level": 30, "location": "44.72,-73.13",
           "bounding_box_geojson": '{"type": "Polygon", "coordinates": [[[-73.2, 44.68], [-73.2, 44.77], [-73.06, 44.77], '
                                   '[-73.06, 44.68], [-73.2, 44.68]]]}'},
          {"id": 900, "name": "Coconino", "display_name": "Coconino County, US, AZ", "admin_level": 20},
          {"id": 901, "name": "Kaibab", "display_name": "Kaibab National Forest, AZ, US", "admin_level": None},
          {"id": 902, "name": "Kaibab", "display_name": "Kaibab Plateau, AZ, US", "admin_level": None}]


class FakeINat:
    """What the stand-in answers: a list of observations and a count that may differ from it on purpose."""

    def __init__(self, web):
        self.web = web
        self.observations = []
        self.says_total = None           # what the count says, when not the true number
        self.by_box = False              # True: a count and a page hold only what lies in the rectangle asked for
        self.by_taxon = False            # True: ... and only the taxa asked for (a taxon and what is under it)
        web.answer("/v1/controlled_terms", json={"results": TERMS})
        web.answer("/v1/taxa/", handler=self.taxon_by_id)
        web.answer("/v1/taxa", handler=self.taxa_by_name)
        web.answer("/v1/places/autocomplete", handler=self.places_by_name)
        web.answer("/v1/places/", handler=self.place_by_id)
        web.answer("/v1/observations", handler=self.count)
        web.answer("/v2/observations", handler=self.page)
        web.answer("/v2/taxa/", handler=self.ancestors)

    def taxon_by_id(self, q):
        tid = q.path.rsplit("/", 1)[1]
        if not tid.isdigit() or int(tid) not in ANCESTORS:
            return 404, {}, {"error": "Not found", "status": 404}
        return {"results": [taxon(int(tid))]}

    def taxa_by_name(self, q):
        low = (q.one("q") or "").lower()
        hits = [taxon(t) for t in ANCESTORS if low in NAMES[t][1].lower() or low in (COMMON.get(t) or "").lower()]
        return {"results": hits}

    def places_by_name(self, q):
        low = (q.one("q") or "").lower()
        return {"results": [p for p in PLACES if low in p["name"].lower() or low in p["display_name"].lower()]}

    def place_by_id(self, q):
        pid = q.path.rsplit("/", 1)[1]
        hits = [p for p in PLACES if str(p["id"]) == pid]
        return {"results": hits} if hits else (404, {}, {"error": "Not found", "status": 404})

    def in_box(self, q):
        some = list(self.observations)
        if self.by_taxon and q.one("taxon_id"):
            asked = set(int(x) for x in q.one("taxon_id").split(","))
            some = [o for o in some if asked & set([o["taxon"]["id"]] + list(o["taxon"].get("ancestor_ids") or []))]
        if not self.by_box or q.one("swlng") is None:
            return some
        w, s, e, n = (float(q.one(k)) for k in ("swlng", "swlat", "nelng", "nelat"))
        out = []
        for o in some:
            if o.get("location"):
                lat, lon = (float(x) for x in o["location"].split(","))
                if s <= lat <= n and w <= lon <= e:
                    out.append(o)
        return out

    def count(self, q):
        return {"total_results": len(self.in_box(q)) if self.says_total is None else self.says_total,
                "page": 1, "per_page": 0, "results": []}

    def page(self, q):
        above = int(q.one("id_above") or 0)
        left = [o for o in self.in_box(q) if o["id"] > above]
        return {"results": left[:int(q.one("per_page") or 30)]}

    def ancestors(self, q):
        ids = [int(x) for x in q.path.rsplit("/", 1)[1].split(",")]
        return {"results": [{"id": t, "ancestors": [{"id": a, "name": NAMES[a][1], "rank": NAMES[a][0]}
                                                     for a in ANCESTORS.get(t, [])]} for t in ids]}


work = tempfile.mkdtemp(prefix="inat_test_")
arcpy.env.overwriteOutput = True
gdb = arcpy.management.CreateFileGDB(work, "t.gdb")[0]
web = StandIn()
clock = Clock()
waits = []                               # the long waits the engine asks the shared helper for


def long_wait(seconds, cancelled):
    waits.append(seconds)
    if cancelled():
        raise I.Cancelled()


def fresh():
    web.forget()
    del waits[:]
    del clock.slept[:]
    I._last_request[0] = 0.0
    return FakeINat(web)


point_engine = pointed(I, API=web.url + "v2/", API1=web.url + "v1/", time=clock)
point_engine.__enter__()
point_wait = pointed(G, _sleep=long_wait)
point_wait.__enter__()

# =========================================================================================================
#  1. what is asked: the choices as the service's parameters
# =========================================================================================================
q = I.Query()
check("choices: with nothing changed, research-grade observations only", q.params() == {"quality_grade": "research"}, q.params())
q.grades = list(I.GRADES)
check("choices: all three grades ask for no grade at all, and then captive organisms are left out by a "
      "parameter of their own", q.params() == {"captive": "false"}, q.params())
q.exclude_captive = False
check("choices: all three grades, captive organisms included: nothing is asked", q.params() == {}, q.params())
q.grades = [I.GRADE_CASUAL, I.GRADE_RESEARCH]
q.exclude_captive = True
check("choices: two grades are named in iNaturalist's own words and order",
      q.params() == {"quality_grade": "research,casual", "captive": "false"}, q.params())
q = I.Query()
q.taxon_ids, q.place_id, q.box = ["42429", "5000"], "40", (-112.123456789, 34.5, -110.0, 36.25)
check("choices: species, place and rectangle (corners to six decimals of a degree)",
      dict((k, v) for k, v in q.params().items() if k != "quality_grade")
      == {"taxon_id": "42429,5000", "place_id": "40", "swlng": "-112.123457", "swlat": "34.5", "nelng": "-110",
          "nelat": "36.25"}, q.params())
q = I.Query()
q.date_from, q.date_to, q.months = "2020-01-01", "2024-12-31", [7, 6, 6, 8]
check("choices: dates and months", (q.params().get("d1"), q.params().get("d2"), q.params().get("month"))
      == ("2020-01-01", "2024-12-31", "6,7,8"), q.params())
q.months = list(range(1, 13))
check("choices: all twelve months is no choice of months", "month" not in q.params())
q = I.Query()
q.open_license_only = True
lic_open = q.params().get("license")
q.exclude_noncommercial = True
check("choices: licenses: open ones, or only those that allow commercial use",
      lic_open == "cc0,cc-by,cc-by-nc,cc-by-sa,cc-by-nd,cc-by-nc-sa,cc-by-nc-nd"
      and q.params().get("license") == "cc0,cc-by,cc-by-sa,cc-by-nd", (lic_open, q.params().get("license")))
q = I.Query()
q.photos_only, q.max_uncertainty_m, q.exclude_obscured = True, 100.0, True
q.establishment, q.observer, q.project = I.ESTABLISHMENT_NATIVE, "maria", "arizona-mammals"
p = q.params()
check("choices: photographs, accuracy, obscured, native, observer and project",
      (p.get("photos"), p.get("acc_below"), p.get("geoprivacy"), p.get("taxon_geoprivacy"), p.get("native"),
       p.get("user_id"), p.get("project_id"), "introduced" in p)
      == ("true", "101", "open", "open", "true", "maria", "arizona-mammals", False), p)
# (independent review, 2026-12-25: the limit itself was sent as acc_below, which takes accuracies LESS than it, so
# the observations stating exactly the limit were left out under the label "no more than")
check("choices: 'accuracy no more than' sends the next whole number above the limit, so that the limit itself is kept",
      [I.acc_below(v) for v in (5, 5.0, 5.5, 31, 0.5, 250)] == ["6", "6", "6", "32", "1", "251"],
      [I.acc_below(v) for v in (5, 5.0, 5.5, 31, 0.5, 250)])
q.establishment = I.ESTABLISHMENT_INTRODUCED
check("choices: introduced", q.params().get("introduced") == "true" and "native" not in q.params())

# small things
check("names: a name with its id, an id alone, a name alone",
      (I._name_and_id("Pronghorn (42429)"), I._name_and_id("Pronghorn [42429]"), I._name_and_id("42429"),
       I._name_and_id("Antilocapra americana"))
      == (("Pronghorn", "42429"), ("Pronghorn", "42429"), ("", "42429"), ("Antilocapra americana", None)))
check("dates: read in the forms a dialog and a script give them",
      [I._date(v, "first") for v in ("2024-05-17", "2024-05-17 00:00:00", "5/17/2024", "5/17/2024 12:00:00 AM",
                                     "2024-05-17T08:00:00", datetime.date(2024, 5, 17),
                                     datetime.datetime(2024, 5, 17, 9, 30), None, "")]
      == ["2024-05-17"] * 7 + [None, None])
refused("dates: one that cannot be read is refused, with the form to use", lambda: I._date("17 May", "first"),
        'The first date "17 May" could not be read. Write it as YYYY-MM-DD.')
check("time: 200 observations a request at about 2.2 seconds each", abs(I.seconds_to_fetch(100000) - 1100.0) < 1e-9,
      I.seconds_to_fetch(100000))
check("limits: one run stops at 1,900,000 observations, which are 9,500 of iNaturalist's 10,000 requests a day "
      "(Jeff, 27 December 2026)",
      (I.PAGE, I.DAILY_REQUESTS, I.MAX_OBSERVATIONS, I.PAUSE) == (200, 10000, 1900000, 1.0)
      and I.MAX_OBSERVATIONS // I.PAGE == 9500)
check("errors in words: asked to slow down, busy, and anything else with the service's own reason",
      I.explain(429, "").startswith("iNaturalist is limiting requests from this computer")
      and I.explain(503, "<html>").startswith("iNaturalist is busy or unavailable right now")
      and I.explain(422, '{"errors": [{"message": "Unknown user"}, {"message": "Try again"}]}')
      == "iNaturalist returned an error (422). Unknown user; Try again"
      and I.explain(400, '{"error": "bad request"}') == "iNaturalist returned an error (400). bad request")
q = I.Query()
q.date_from = "2020-01-01"
check("citation: in the form iNaturalist gives for exported records",
      I.citation(["Antilocapra americana"], "Arizona, US", None, q, "2026-11-23")
      == "iNaturalist community. Observations of Antilocapra americana from Arizona, US observed between 2020-01-01 "
         "and 2026-11-23. Exported from https://www.inaturalist.org on 2026-11-23."
      and I.citation([], None, None, I.Query(), "2026-11-23")
      == "iNaturalist community. Observations of all taxa from the whole world. Exported from "
         "https://www.inaturalist.org on 2026-11-23.")

# =========================================================================================================
#  2. talking to the service
# =========================================================================================================
inat = fresh()
web.answer("/v1/ping", json={"ok": True})
with pointed(I, PAUSE=1.0):
    for _ in range(4):
        I._json(web.url + "v1/ping")
asked = web.asked("/v1/ping")
check("requests: each says who is asking and that it wants JSON",
      len(asked) == 4 and all(a.headers.get("user-agent") == I.USER_AGENT and a.headers.get("accept") == "application/json"
                              for a in asked), [a.headers for a in asked[:1]])
check("requests: no more than one a second (three waits of about a second for four requests)",
      len(clock.slept) == 3 and all(0.95 <= s <= 1.0 for s in clock.slept), clock.slept)
check("requests: the add-in names itself and no person", "WildlifeTools" in I.USER_AGENT and "@" not in I.USER_AGENT)

inat = fresh()
web.forget()
web.answer("/v1/busy", status=503, body="<html>Service Unavailable</html>", times=2)
web.answer("/v1/busy", json={"ok": 1})
with pointed(I, PAUSE=0.0):
    got = I._json(web.url + "v1/busy")
check("busy twice, then an answer: asked three times in all, after waits of 3 and 7 seconds",
      got == {"ok": 1} and len(web.asked("/v1/busy")) == 3 and clock.slept == [3.0, 7.0], (got, clock.slept))
web.forget()
del clock.slept[:]
web.answer("/v1/down", status=503, body="busy")
with pointed(I, PAUSE=0.0):
    refused("busy every time: given up after three tries, in words a user can act on",
            lambda: I._json(web.url + "v1/down"), "iNaturalist is busy or unavailable right now. Try again in a few minutes.", 503)
check("busy every time: three requests were made", len(web.asked("/v1/down")) == 3, len(web.asked("/v1/down")))
for status, words in ((429, "iNaturalist is limiting requests from this computer"), (404, "iNaturalist returned an error (404)."),
                      (400, "iNaturalist returned an error (400)."), (422, "iNaturalist returned an error (422).")):
    web.forget()
    web.answer("/v1/no", status=status, json={"error": "said the service"})
    with pointed(I, PAUSE=0.0):
        refused("status %d: reported at once, with the service's own reason, and not asked again" % status,
                lambda: I._json(web.url + "v1/no"), words, status)
    check("status %d: one request only" % status, len(web.asked("/v1/no")) == 1 and "said the service" in str(
        error_of(lambda: I._json(web.url + "v1/no"))), len(web.asked("/v1/no")))
web.forget()
web.answer("/v1/page", body="<html><body>Maintenance</body></html>", headers={"Content-Type": "text/html"})
with pointed(I, PAUSE=0.0):
    refused("a web page in place of data: asked again, then reported for what it is",
            lambda: I._json(web.url + "v1/page"), "iNaturalist returned something that is not the expected data.")
check("a web page in place of data: three tries", len(web.asked("/v1/page")) == 3)
web.forget()
web.fail("/v1/gone", "refuse")
with pointed(I, PAUSE=0.0):
    e = error_of(lambda: I._json(web.url + "v1/gone"))
check("a connection that is dropped: reported as a failure to reach iNaturalist or to get its answer, after three tries",
      isinstance(e, I.INatError) and ("could not be reached" in str(e)
                                      or "broke off the connection or its answer" in str(e))
      and "did not answer in time" not in str(e)             # only a time-out is said so (tracker entry 53)
      and len(web.asked("/v1/gone")) == 3, repr(e))
web.forget()
web.fail("/v1/cut", "cut", body='{"results": [' + "1," * 3000 + "1]}")
with pointed(I, PAUSE=0.0):
    e = error_of(lambda: I._json(web.url + "v1/cut"))
check("an answer cut short: never taken as a whole answer", isinstance(e, I.INatError), repr(e))
web.forget()
# (the standing rule asks for both forms of a cut answer; this suite had the first alone: tracker entry 113)
web.fail("/v1/cutstream", "cut stream", body='{"results": [' + "1," * 3000 + "1]}")
with pointed(I, PAUSE=0.0):
    e = error_of(lambda: I._json(web.url + "v1/cutstream"))
check("an answer sent in pieces with no length promised, and cut short: never taken as a whole answer",
      isinstance(e, I.INatError), repr(e))
web.forget()
web.fail("/v1/quiet", "silence", seconds=4.0)
real_open = urllib.request.urlopen
with pointed(I, PAUSE=0.0), pointed(urllib.request, urlopen=lambda req, timeout=None: real_open(req, timeout=0.4)):
    t0 = real_time.monotonic()
    e = error_of(lambda: I._json(web.url + "v1/quiet", tries=2))
check("silence: the wait ends, and the message says iNaturalist did not answer",
      isinstance(e, I.INatError) and ("did not answer in time" in str(e) or "could not be reached" in str(e))
      and real_time.monotonic() - t0 < 4.0, (repr(e), real_time.monotonic() - t0))

# =========================================================================================================
#  3. names of species and places
# =========================================================================================================
inat = fresh()
said = []
with pointed(I, PAUSE=0.0):
    ids, labels = I.resolve_taxa("Pronghorn (42429); antilocapra AMERICANA\n5001; mule deer", said.append)
check("species: by id, by scientific name in any case, by common name; a repeat is taken once",
      ids == ["42429", "5001", "5000"] and labels == ["Antilocapra americana", "Odocoileus hemionus eremicus",
                                                      "Odocoileus hemionus"], (ids, labels))
check("species: each is reported with its common name, rank and id",
      said[0] == "Species or group: Antilocapra americana [Pronghorn] (species; iNaturalist taxon id 42429)."
      and len(said) == 4, said)
byname = web.asked(lambda r: r.path == "/v1/taxa")
check("species: a name is looked up among active taxa, 30 at most",
      len(byname) == 2 and byname[0].one("q") == "antilocapra AMERICANA" and byname[0].one("is_active") == "true"
      and byname[0].one("per_page") == "30", [(b.one("q"), b.query) for b in byname])
with pointed(I, PAUSE=0.0):
    refused("species: an id iNaturalist does not have", lambda: I.resolve_taxa("999999", said.append),
            "iNaturalist answered that it has no taxon with the ID 999999. Check the number. If it is right, try again later.")
    refused("species: a name that fits several taxa is not guessed at; the candidates are listed",
            lambda: I.resolve_taxa("odocoileus", said.append), 'iNaturalist has no taxon named exactly "odocoileus". '
            "The closest are: Odocoileus hemionus (species, Mule Deer, id 5000)")
    refused("species: a name that fits none", lambda: I.resolve_taxa("unicornus", said.append),
            'iNaturalist has no taxon named exactly "unicornus". Give the scientific name')
    check("species: nothing asked for is nothing to look up", I.resolve_taxa("", said.append) == ([], [])
          and I.resolve_taxa(None, said.append) == ([], []))
    said = []
    check("places: by id", I.resolve_place("900", said.append) == ("900", "Coconino County, US, AZ")
          and said == ["Place: Coconino County, US, AZ (iNaturalist place id 900): county."], said)
    check("places: by the name iNaturalist displays", I.resolve_place("'Kaibab Plateau, AZ, US'", said.append)[0] == "902")
    # Jeff, 25 December 2026: a name that several places bear STOPS the tool, and each is listed with what tells it
    # from the others (until then it went to the place of the highest administrative level, with a warning)
    refused("places: a name that three places bear stops the tool",
            lambda: I.resolve_place("Georgia", said.append),
            'iNaturalist has 3 places named "Georgia", so the tool cannot tell which one is meant, and nothing was fetched.')
    e_ = error_of(lambda: I.resolve_place("Georgia", said.append))
    lines_ = str(e_).split("\n")
    check("places: each place of that name is listed as it is to be given, with its kind, its center and its rough size",
          lines_[1:] == ["Georgia (8857): country; center 42.19 N, 43.47 E; about 550 km east to west and 280 km north to south",
                         "Georgia, US (23): state or province; center 32.64 N, 83.43 W; about 450 km east to west and 520 km "
                         "north to south",
                         "Georgia, US, VT (9218): town; center 44.72 N, 73.13 W; about 11 km east to west and 10 km north to south"]
          and lines_[0].endswith("Give one of them as it is written at the start of its line here, with its id in brackets:"),
          lines_)
    said = []
    check("places: each line of that list, given back to the tool, is the place of that line",
          [I.resolve_place(l_.split(":")[0], said.append) for l_ in lines_[1:]] ==
          [("8857", "Georgia"), ("23", "Georgia, US"), ("9218", "Georgia, US, VT")]
          and said[1] == "Place: Georgia, US (iNaturalist place id 23): state or province; center 32.64 N, 83.43 W; about 450 "
                         "km east to west and 520 km north to south.", said)
    check("places: the full name that only one of them bears is taken without a stop",
          I.resolve_place("Georgia, US", said.append) == ("23", "Georgia, US")
          and I.resolve_place("georgia, us, vt", said.append)[0] == "9218")
    refused("places: a state's bare name that a county elsewhere bears as well stops the tool too",
            lambda: I.resolve_place("Arizona", said.append), 'iNaturalist has 2 places named "Arizona"')
    e_ = error_of(lambda: I.resolve_place("Arizona", said.append))
    check("places: a place for which iNaturalist gives no center or rectangle is listed with its kind alone",
          str(e_).split("\n")[1:] == ["Arizona, US (40): state or province", "Arizona, Atl\u00e1ntida, HN (2764): county"], str(e_))
    check("places: the full name of the state is taken", I.resolve_place("Arizona, US", said.append) == ("40", "Arizona, US"))
    warned_ = []
    check("places: a name that one place bears, and a place id, warn of nothing",
          I.resolve_place("Coconino", said.append, warned_.append)[0] == "900"
          and I.resolve_place("40", said.append, warned_.append)[0] == "40" and warned_ == [], warned_)
    refused("places: two of the same name that are neither country, state, county nor town: both are listed",
            lambda: I.resolve_place("Kaibab", said.append), 'iNaturalist has 2 places named "Kaibab"')
    check("places: such a place is called an other kind of place",
          "Kaibab National Forest, AZ, US (901): other kind of place" in str(error_of(lambda: I.resolve_place("Kaibab", said.append))))
    refused("places: a name that fits none", lambda: I.resolve_place("Atlantis", said.append),
            'iNaturalist has no place named exactly "Atlantis".')
    e_ = error_of(lambda: I.resolve_place("Kaib", said.append))
    check("places: a name that fits none exactly lists the closest, each as it is to be given",
          'iNaturalist has no place named exactly "Kaib". The closest are:' in str(e_)
          and "\nKaibab Plateau, AZ, US (902): other kind of place\n" in str(e_), str(e_))
    check("places: the rough size is rounded to what it is worth",
          [I._rough_km(v_) for v_ in (553.4, 46.2, 9.84, 0.4)] == ["550", "46", "9.8", "less than 1"])
    refused("places: an id iNaturalist does not have", lambda: I.resolve_place("123456", said.append),
            "iNaturalist answered that it has no place with the ID 123456. Check the number. If it is right, try again later.")
    check("places: none asked for", I.resolve_place("  ", said.append) == (None, None))
    labels_ = I.annotation_labels()
check("annotations: the values' names are read from the service",
      labels_.get((1, 2)) == "Adult" and labels_.get((9, 11)) == "Male" and labels_.get((22, 26)) == "Track"
      and len(labels_) == 8, labels_)

# =========================================================================================================
#  4. fetching every page
# =========================================================================================================
def fetch_all(n, says=None, cancel_after=None, per_page=None):
    inat = fresh()
    inat.observations = [obs(1000 + i * 3) for i in range(n)]
    inat.says_total = says
    spool = os.path.join(work, "spool_%d.gz" % len(os.listdir(work)))
    said, steps = [], []
    calls = [0]

    def cancelled():
        calls[0] += 1
        return cancel_after is not None and len(web.asked("/v2/observations")) >= cancel_after

    q = I.Query()
    q.taxon_ids = ["42429"]
    with pointed(I, PAUSE=1.0):
        got = I.fetch(q, n if says is None else says, said.append, lambda p, t: steps.append((p, t)), cancelled, spool)
    return got, spool, said, steps


(n_got, taxa_found), spool, said, steps = fetch_all(450)
pages = web.asked("/v2/observations")
check("450 observations: three requests, of 200, 200 and 50", n_got == 450 and len(pages) == 3, (n_got, len(pages)))
check("pages: 200 at a time, in order of id, each starting after the last id of the one before",
      [(p.one("per_page"), p.one("order_by"), p.one("order"), p.one("id_above")) for p in pages]
      == [("200", "id", "asc", None), ("200", "id", "asc", str(1000 + 199 * 3)), ("200", "id", "asc", str(1000 + 399 * 3))],
      [(p.one("per_page"), p.one("id_above")) for p in pages])
check("pages: every request carries the choices and asks for the engine's list of fields",
      all(p.one("taxon_id") == "42429" and p.one("quality_grade") == "research" and p.one("fields") == I.OBSERVATION_FIELDS
          for p in pages))
check("pages: the requests are a second apart", clock.slept.count(1.0) + sum(1 for s in clock.slept if 0.95 <= s < 1.0) >= 2,
      clock.slept)
back = list(I.spooled(spool))
check("the observations are kept on disk, all of them and in order",
      [o["id"] for o in back] == [1000 + i * 3 for i in range(450)])
check("the taxa among them are noted once each", list(taxa_found) == [42429]
      and taxa_found[42429]["ancestor_ids"] == ANCESTORS[42429], taxa_found)
check("progress is reported as it goes, and the total at the end",
      steps and steps[0][1].startswith("Fetched 200 of 450 observations") and said[-1].startswith("Fetched 450 observations in "),
      (steps[:1], said[-1:]))
(n_got, _t), spool, said, steps = fetch_all(400)
check("exactly two full pages: a third request finds nothing, and the fetch ends with all 400",
      n_got == 400 and len(web.asked("/v2/observations")) == 3, (n_got, len(web.asked("/v2/observations"))))
(n_got, _t), spool, said, steps = fetch_all(0)
check("none at all: one request, nothing fetched", n_got == 0 and len(web.asked("/v2/observations")) == 1)
(n_got, _t), spool, said, steps = fetch_all(5000, says=100)
check("a service that keeps giving more than it counted (100): the fetch stops by itself, at 2,200",
      n_got == 2200 and len(web.asked("/v2/observations")) == 11, (n_got, len(web.asked("/v2/observations"))))
e = error_of(lambda: fetch_all(1000, cancel_after=2))
check("cancelled after two pages: the fetch stops there", isinstance(e, I.Cancelled) and len(web.asked("/v2/observations")) == 2,
      (repr(e), len(web.asked("/v2/observations"))))


# (independent review, 2026-12-25: a short, empty or odd answer in the middle of a fetch ended it, and the part
# fetched was written as a finished result with no warning: 400 of 5,000, or 599 after an answer of 199)
def fetch_odd(odd, n=1000, has=None):
    """A fetch of ``n`` counted observations in which the THIRD request for observations gets the answer ``odd``
    (a function of the request and of the service). ``has``: how many the service really has, when fewer."""
    fresh()
    web.forget()
    seen = {"n": 0}
    holder = {}

    def page(qr):
        seen["n"] += 1
        if odd is not None and seen["n"] == 3:
            return odd(qr, holder["inat"])
        return holder["inat"].page(qr)

    web.answer("/v2/observations", handler=page)
    holder["inat"] = FakeINat(web)
    holder["inat"].observations = [obs(1000 + i) for i in range(n if has is None else has)]
    said = []
    q = I.Query()
    q.taxon_ids = ["42429"]
    spool = os.path.join(work, "odd_%d.gz" % len(os.listdir(work)))
    with pointed(I, PAUSE=0.0):
        try:
            got = I.fetch(q, n, said.append, lambda p, t: None, lambda: False, spool)
        except Exception as e:                                        # noqa: BLE001
            return e, [], said
    return got[0], [o["id"] for o in I.spooled(spool)], said


WHOLE = list(range(1000, 2000))
n_got, ids_, said = fetch_odd(lambda qr, inat: {"results": []})
check("an EMPTY list of results in the middle of a fetch does not end it: it is asked again, and all 1,000 are fetched",
      n_got == 1000 and ids_ == WHOLE and waits == [], (n_got, len(ids_), waits))
n_got, ids_, said = fetch_odd(lambda qr, inat: {"results": inat.page(qr)["results"][:199]})
check("an answer of 199 in the middle of a fetch is not taken for the last: all 1,000 are fetched, none twice",
      n_got == 1000 and ids_ == WHOLE and waits == [], (n_got, len(ids_), waits))
n_got, ids_, said = fetch_odd(lambda qr, inat: (200, {"Content-Type": "application/json"}, b""))
check("an answer with NOTHING in it is a request that failed: a minute's wait, asked again, all 1,000 fetched",
      n_got == 1000 and ids_ == WHOLE and waits == [60]
      and said[:1] == ["iNaturalist did not answer; waiting 60 seconds and asking again (1 of 5)."], (n_got, waits, said[:1]))
n_got, ids_, said = fetch_odd(lambda qr, inat: {"error": "Internal error", "status": 500})
check("an ERROR sent as a good answer (no list of results) is a request that failed: waited for, asked again, all fetched",
      n_got == 1000 and ids_ == WHOLE and waits == [60], (n_got, waits))
n_got, ids_, said = fetch_odd(None, has=400)
check("a service that has 400 of the 1,000 it counted: asked once more for the rest, then the fetch ends with the 400",
      n_got == 400 and ids_ == list(range(1000, 1400)) and len(web.asked("/v2/observations")) == 4,
      (n_got, len(web.asked("/v2/observations"))))
check("... and the run is to WARN that 600 are not in the output",
      "counted 1,000 observations that match, and its answers ended after 400: 600 are NOT in the output"
      in (I.short_words(400, 1000) or "") and "1 is NOT in the output" in (I.short_words(999, 1000) or ""),
      I.short_words(400, 1000))
check("... a fetch of as many as were counted warns of nothing; one stopped well past the count says so",
      I.short_words(450, 450) is None and I.short_words(451, 450) is None
      and (I.short_words(2200, 100) or "").startswith("The fetch was stopped at 2,200 observations, well past the 100"),
      (I.short_words(450, 450), I.short_words(2200, 100)))

# the count itself: an answer with no count in it is not "nothing matches"
inat = fresh()
web.forget()
web.answer("/v1/observations", body=b"", times=1)
inat = FakeINat(web)
inat.observations = [obs(1), obs(2)]
q = I.Query()
q.taxon_ids = ["42429"]
with pointed(I, PAUSE=0.0):
    n_counted = I.count(q)
check("the count: an answer with nothing in it is asked for again, and the count is then read",
      n_counted == 2 and len(web.asked("/v1/observations")) == 2, (n_counted, len(web.asked("/v1/observations"))))
inat = fresh()
web.forget()
web.answer("/v1/observations", json={"error": "Internal error"})
with pointed(I, PAUSE=0.0):
    e = error_of(lambda: I.count(q))
check("the count: an answer that never holds a count is an error after three tries, and not 'no observations match'",
      isinstance(e, I.INatError) and "held no count. Nothing was fetched." in str(e)
      and len(web.asked("/v1/observations")) == 3, (repr(e), len(web.asked("/v1/observations"))))


def fetch_with_trouble(rules, n=450):
    inat = fresh()
    web.forget()
    for kind, status, times in rules:
        if kind == "status":
            web.answer("/v2/observations", status=status, json={"error": "trouble"}, times=times)
    inat = FakeINat(web)                 # the working answers come after the trouble
    inat.observations = [obs(1000 + i) for i in range(n)]
    said = []
    q = I.Query()
    q.taxon_ids = ["42429"]
    with pointed(I, PAUSE=0.0):
        try:
            got = I.fetch(q, n, said.append, lambda p, t: None, lambda: False, os.path.join(work, "trouble.gz"))
        except Exception as e:                                        # noqa: BLE001
            got = e
    return got, said


got, said = fetch_with_trouble([("status", 429, 2)])
check("asked to slow down twice: a minute's wait each time, said in the messages, and then everything is fetched",
      not isinstance(got, Exception) and got[0] == 450 and waits == [60, 60]
      and said[:2] == ["iNaturalist asked this computer to slow down; waiting 60 seconds (1 of 5).",
                       "iNaturalist asked this computer to slow down; waiting 60 seconds (2 of 5)."], (got, waits, said[:3]))
got, said = fetch_with_trouble([("status", 429, 6)])
check("asked to slow down six times in a row: given up after five waits",
      isinstance(got, I.INatError) and got.status == 429 and waits == [60] * 5, (repr(got), waits))
got, said = fetch_with_trouble([("status", 503, 3)])
check("busy for three requests (one round of tries): one wait of a minute, then everything is fetched",
      not isinstance(got, Exception) and got[0] == 450 and waits == [60]
      and said[0] == "iNaturalist did not answer; waiting 60 seconds and asking again (1 of 5).", (got, waits, said[:1]))
got, said = fetch_with_trouble([("status", 400, 1)])
check("a request the service refuses outright (400): reported at once, with no waiting",
      isinstance(got, I.INatError) and got.status == 400 and waits == [], (repr(got), waits))
got, said = fetch_with_trouble([("status", 429, 1)], n=450)
inat = fresh()
web.forget()
state = {"n": 0}


def trouble_between_pages(qr):
    state["n"] += 1
    if state["n"] in (2, 4):             # trouble before the second page, and again before the third
        return 429, {}, {"error": "slow down"}
    above = int(qr.one("id_above") or 0)
    return {"results": [obs(i) for i in range(above + 1, min(above + 201, 451))]}


web.answer("/v2/observations", handler=trouble_between_pages)
said = []
q = I.Query()
q.taxon_ids = ["42429"]
with pointed(I, PAUSE=0.0):
    n_got, _t = I.fetch(q, 450, said.append, lambda p, t: None, lambda: False, os.path.join(work, "between.gz"))
check("trouble between pages: no observation is lost or fetched twice",
      n_got == 450 and [o["id"] for o in I.spooled(os.path.join(work, "between.gz"))] == list(range(1, 451)), n_got)
check("trouble between pages: each stretch of trouble is counted from one again",
      [s for s in said if "slow down" in s] == ["iNaturalist asked this computer to slow down; waiting 60 seconds (1 of 5)."] * 2,
      said)

# the classification: asked for the deepest taxa first, and not at all for taxa whose ancestors are known by then
inat = fresh()
four = dict((t, {"id": t, "rank": NAMES[t][0], "name": NAMES[t][1], "ancestor_ids": ANCESTORS[t]}) for t in (42429, 5000, 5001, 42428))
with pointed(I, PAUSE=0.0, TAXA_PER_REQUEST=2):
    lines, n_taxa, n_asked = I.lineages(four, lambda p, t: None, lambda: False)
check("classification: kingdom to species for each taxon, from the names of its ancestors",
      lines[42429] == {"kingdom": "Animalia", "phylum": "Chordata", "class": "Mammalia", "order": "Artiodactyla",
                       "family": "Antilocapridae", "genus": "Antilocapra", "species": "Antilocapra americana"}
      and lines[5001] == {"kingdom": "Animalia", "phylum": "Chordata", "class": "Mammalia", "order": "Artiodactyla",
                          "family": "Cervidae", "genus": "Odocoileus", "species": "Odocoileus hemionus"}, (lines[42429], lines[5001]))
check("classification: an identification to genus has no species", "species" not in lines[42428]
      and lines[42428].get("genus") == "Antilocapra", lines[42428])

check("classification: four taxa cost one request, because the other two's ancestors were known by then",
      (n_taxa, n_asked) == (4, 1) and len(web.asked("/v2/taxa/")) == 1
      and web.asked("/v2/taxa/")[0].path == "/v2/taxa/5001,42429", (n_asked, [a.path for a in web.asked("/v2/taxa/")]))


# (independent review, 2026-12-25: one refusal while the classification was read threw away the whole fetch)
def lineages_with_trouble(times, first_ok=0):
    """The classification of the four taxa, a taxon to a request, with ``times`` refusals (429) after the first
    ``first_ok`` requests were answered."""
    fresh()
    web.forget()
    if first_ok:
        web.answer("/v2/taxa/", handler=lambda qr: FakeINat.ancestors(None, qr), times=first_ok)
    web.answer("/v2/taxa/", status=429, json={"error": "slow down"}, times=times)
    FakeINat(web)
    said = []
    with pointed(I, PAUSE=0.0, TAXA_PER_REQUEST=1):
        try:
            return I.lineages(four, lambda p, t: None, lambda: False, say=said.append), said
        except Exception as e:                                        # noqa: BLE001
            return e, said


got, said = lineages_with_trouble(2)
check("classification: asked to slow down twice: a minute's wait each time, said in the messages, and then it is read whole",
      not isinstance(got, Exception) and got[0][42429].get("family") == "Antilocapridae" and waits == [60, 60]
      and said == ["iNaturalist asked this computer to slow down; waiting 60 seconds (1 of 5).",
                   "iNaturalist asked this computer to slow down; waiting 60 seconds (2 of 5)."], (repr(got)[:120], waits, said))
got, said = lineages_with_trouble(6, first_ok=1)
check("classification: refused six times in a row: given up after five waits, with what was read by then and the number "
      "of taxa that lack ranks", isinstance(got, I.LineagesLost) and got.status == 429 and waits == [60] * 5
      and got.lacking == 2 and got.partial[1:] == (4, 1)
      and got.partial[0][5001] == {"kingdom": "Animalia", "phylum": "Chordata", "class": "Mammalia",
                                   "order": "Artiodactyla", "family": "Cervidae", "genus": "Odocoileus",
                                   "species": "Odocoileus hemionus"}
      and got.partial[0][42429] == {"kingdom": "Animalia", "phylum": "Chordata", "class": "Mammalia",
                                    "order": "Artiodactyla", "genus": "Antilocapra",
                                    "species": "Antilocapra americana"},        # (its family was never read)
      (repr(got)[:160], waits, getattr(got, "lacking", None), getattr(got, "partial", None)))

# =========================================================================================================
#  5. one observation into one row
# =========================================================================================================
LABELS = dict(((c["id"], v["id"]), v["label"]) for c in TERMS for v in c["values"])
LINE = {42429: {"kingdom": "Animalia", "phylum": "Chordata", "class": "Mammalia", "order": "Artiodactyla",
                "family": "Antilocapridae", "genus": "Antilocapra", "species": "Antilocapra americana"}}
rich = obs(7001, lat=35.123456, lon=-111.654321, description="Two does\r\nand a fawn. ", obscured=True, geoprivacy="obscured",
           taxon_geoprivacy="obscured", public_positional_accuracy=28583, positional_accuracy=8, license_code=None,
           quality_grade="needs_id", captive=False,
           annotations=[{"controlled_attribute_id": 1, "controlled_value_id": 2, "vote_score": 1},
                        {"controlled_attribute_id": 9, "controlled_value_id": 10, "vote_score": 0},
                        {"controlled_attribute_id": 9, "controlled_value_id": 11, "vote_score": -1},
                        {"controlled_attribute_id": 22, "controlled_value_id": 24, "vote_score": 0},
                        {"controlled_attribute_id": 22, "controlled_value_id": 26, "vote_score": 2},
                        {"controlled_attribute_id": 22, "controlled_value_id": 26, "vote_score": 2},
                        {"controlled_attribute_id": 99, "controlled_value_id": 1, "vote_score": 5}],
           photos=[{"id": 1, "url": "https://static.inaturalist.org/photos/1/square.jpg", "license_code": None,
                    "attribution": "(c) Maria Lopez, all rights reserved"},
                   {"id": 2, "url": "https://static.inaturalist.org/photos/2/square.jpg", "license_code": "cc-by"}],
           sounds=[{"id": 5}], user={"login": "maria", "name": "Mar\u00eda L\u00f3pez"})
lon, lat, has, v = next(I.rows([rich], LINE, LABELS))
check("row: the place, as longitude and latitude from the service's 'latitude,longitude'",
      (lon, lat, has, v["decimalLatitude"], v["decimalLongitude"]) == (-111.654321, 35.123456, True, 35.123456, -111.654321))
check("row: what it is", (v["inatID"], v["scientificName"], v["commonName"], v["taxonRank"], v["iconicTaxon"], v["taxonID"])
      == ("7001", "Antilocapra americana", "Pronghorn", "species", "Mammalia", "42429"), v)
check("row: its classification", [v[f] for f in ("kingdom", "phylum", "class_", "order_", "family", "genus", "species")]
      == ["Animalia", "Chordata", "Mammalia", "Artiodactyla", "Antilocapridae", "Antilocapra", "Antilocapra americana"])
check("row: when", (v["eventDate"], v["eventTime"], v["year"], v["month"], v["day"], v["createdAt"])
      == ("2024-05-17", "2024-05-17T08:30:00-07:00", 2024, 5, 17, "2024-05-18T10:00:00-07:00"))
check("row: how well the place is known, and that it is obscured",
      (v["coordUncert_m"], v["statedAccuracy_m"], v["obscured"], v["geoprivacy"], v["taxonGeoprivacy"])
      == (28583, 8, "Yes", "obscured", "obscured"))
check("row: grade and identifications", (v["qualityGrade"], v["captive"], v["idCount"], v["idAgree"], v["idDisagree"])
      == ("needs_id", "No", 3, 2, 0))
check("row: annotations by name; one voted down is left out, a repeat is given once, two values are both given, "
      "an attribute the tool does not carry is ignored",
      (v.get("lifeStage"), v.get("sex"), v.get("evidence"), v.get("aliveOrDead")) == ("Adult", "Female", "Organism; Track", None),
      (v.get("lifeStage"), v.get("sex"), v.get("evidence")))
check("row: the observer, with accents kept", (v["recordedBy"], v["observerLogin"]) == ("Mar\u00eda L\u00f3pez", "maria"))
check("row: no license given is 'all rights reserved', for the observation and for its first photograph",
      (v["license"], v["photoLicense"]) == ("all rights reserved", "all rights reserved"))
check("row: photographs and sounds are counted, and the first photograph is given at a useful size with its credit",
      (v["photoCount"], v["soundCount"], v["photoURL"], v["photoCredit"])
      == (2, 1, "https://static.inaturalist.org/photos/1/medium.jpg", "(c) Maria Lopez, all rights reserved"))
check("row: the notes keep their lines and lose the space at the ends", v["description"] == "Two does\nand a fawn.", repr(v["description"]))
check("row: its page on iNaturalist, and where the taxon is native",
      (v["recordURL"], v["native"], v["introduced"], v["endemic"], v["threatened"])
      == ("https://www.inaturalist.org/observations/7001", "Yes", "No", "No", "No"))
plain = obs(7002, taxon=None, species_guess="some antelope", user={"login": "maria", "name": None}, lat=None,
            observed_on=None, time_observed_at=None, observed_on_details=None)
lon, lat, has, v = next(I.rows([plain], LINE, LABELS))
check("row, bare: no location is no coordinates", (lon, lat, has) == (None, None, False))
check("row, bare: with no identification the observer's own guess is the name, and nothing is said of where it is native",
      (v["scientificName"], v["taxonID"], v["native"], v["species"], v["recordedBy"], v["eventDate"], v["year"])
      == ("some antelope", None, None, None, "maria", None, None), v)
check("row: a location that is not two numbers is no coordinates",
      [next(I.rows([obs(1, location=x)], LINE, LABELS))[2] for x in ("35.1", "north,west", "", 35.1, "35.1,-111.2")]
      == [False, False, False, False, True])
check("row: every field of the output has a description, and field names are unique",
      len(set(I.FIELD_NAMES)) == len(I.FIELD_NAMES) == 53 and all(f[4] and f[1] for f in I.FIELDS)
      and all(f[2] in "TID" for f in I.FIELDS), len(I.FIELD_NAMES))

# =========================================================================================================
#  6. whole runs
# =========================================================================================================
SR84 = arcpy.SpatialReference(4326)
BOX = arcpy.Extent(-112.0, 35.0, -111.0, 36.0, spatial_reference=SR84)
N_RUN = [0]


def out_fc():
    N_RUN[0] += 1
    return os.path.join(gdb, "inat_%02d" % N_RUN[0])


def table(fc):
    return [dict(zip(["xy"] + I.FIELD_NAMES, r)) for r in arcpy.da.SearchCursor(fc, ["SHAPE@XY"] + I.FIELD_NAMES)]


def run(**kw):
    m = Msgs()
    o = kw.pop("out", None) or out_fc()
    with pointed(I, PAUSE=0.0):
        try:
            r = I.run(o, messages=m, **kw)
        except Exception as e:                                        # noqa: BLE001
            r = e
    return r, o, m


inat = fresh()
inat.observations = [
    rich,
    obs(7003, lat=35.5, lon=-111.5, tid=5001, license_code="cc0", description="x" * 1500),
    obs(7004, lat=35.6, lon=-111.4, tid=42428, quality_grade="casual", captive=True, license_code="cc-by-nc"),
    obs(7005, lat=None),                                              # the observer keeps the place private
    obs(7006, lat=0, lon=0),                                          # a place of 0, 0 is no place
]
r, o, m = run(taxa="Pronghorn (42429); 5001; 42428", extent=BOX, quality_grades=list(I.GRADES), exclude_captive=False,
              date_from="2020-01-01", date_to=datetime.date(2024, 12, 31))
check("run: it returns what matched and what was written", r == {"written": 3, "matched": 5}, r)
rows_ = table(o) if arcpy.Exists(o) else []
by_id = dict((x["inatID"], x) for x in rows_)
check("run: the points are written in WGS 84, with the engine's fields in order",
      arcpy.Describe(o).spatialReference.factoryCode == 4326 and arcpy.Describe(o).shapeType == "Point"
      and [f.name for f in arcpy.ListFields(o)][2:] == I.FIELD_NAMES, [f.name for f in arcpy.ListFields(o)][:6])
check("run: an observation with no place, and one at 0, 0, are left out and counted",
      sorted(by_id) == ["7001", "7003", "7004"] and m.has("Left out 2 without coordinates"), (sorted(by_id), m.lines))
x = by_id.get("7001", {})
check("run: a row holds its point and its values",
      x.get("xy") and abs(x["xy"][0] - -111.654321) < 1e-9 and abs(x["xy"][1] - 35.123456) < 1e-9
      and (x["scientificName"], x["genus"], x["lifeStage"], x["evidence"], x["obscured"], x["license"], x["year"],
           x["coordUncert_m"], x["recordedBy"])
      == ("Antilocapra americana", "Antilocapra", "Adult", "Organism; Track", "Yes", "all rights reserved", 2024, 28583.0,
          "Mar\u00eda L\u00f3pez"), x)
check("run: a subspecies has its species, a genus has none",
      (by_id["7003"]["species"], by_id["7003"]["taxonRank"], by_id["7004"]["species"], by_id["7004"]["genus"])
      == ("Odocoileus hemionus", "subspecies", None, "Antilocapra"))
check("run: text too long for its field is shortened, and that is said",
      len(by_id["7003"]["description"]) == 1000 and m.has("1 long text values were shortened to fit their fields."), m.lines)
cnt = web.asked("/v1/observations")
check("run: the count is asked with the choices and for no observations, and then once for each of the three names, "
      "with every other choice as it was (since 27 December 2026)",
      len(cnt) == 4 and [c.one("taxon_id") for c in cnt] == ["42429,5001,42428", "42429", "5001", "42428"]
      and all(c.one("per_page") == "0"
              and (c.one("swlng"), c.one("swlat"), c.one("nelng"), c.one("nelat")) == ("-112", "35", "-111", "36")
              and (c.one("d1"), c.one("d2")) == ("2020-01-01", "2024-12-31") and c.one("quality_grade") is None
              and c.one("captive") is None for c in cnt), [c.query for c in cnt])
check("run: the messages give the count, the grades and the licenses in words",
      m.has("iNaturalist has 5 observations that match.") and m.has("They are of 3 taxa. Quality grades: ")
      and m.has("CC0 (no restriction): 1") and m.has("all rights reserved (no license given: ask the observer before "
                                                    "reusing the record): 1"), m.lines)
check("run: warnings for points not of research grade and for obscured locations",
      m.warned("2 of the points are not research grade") and m.warned("1 of the points have an OBSCURED location"), m.warnings)
today = datetime.date.today().strftime("%Y-%m-%d")
cite = ("iNaturalist community. Observations of Antilocapra americana; Odocoileus hemionus eremicus; Antilocapra from a "
        "rectangle (longitude -112 to -111, latitude 35 to 36) observed between 2020-01-01 and 2024-12-31. Exported "
        "from https://www.inaturalist.org on %s." % today)
check("run: the citation iNaturalist asks for is given", m.has("iNaturalist asks that records exported from it be cited "
                                                            "in this form: " + cite), [s for s in m.lines if "cited" in s])
md = arcpy.metadata.Metadata(o)
check("metadata: the credit is that citation; the summary says what was asked and what came",
      md.credits == cite and "fetched directly from iNaturalist.org. Choices: species or groups: Antilocapra americana"
      in (md.summary or "") and "5 observations matched; 3 points written, 1 of them with an obscured location"
      in (md.summary or ""), (md.credits, md.summary))
check("metadata: the description explains obscured places and links to each species asked for",
      "random point within about 0.2 degrees" in (md.description or "") and "https://www.inaturalist.org/taxa/42429"
      in (md.description or "") and "How to cite them." in (md.description or ""), (md.description or "")[:200])
check("metadata: the licenses are in the use limitations",
      "CC0 (no restriction): 1" in (md.accessConstraints or "") and "https://www.inaturalist.org/terms"
      in (md.accessConstraints or ""), md.accessConstraints)
check("run: nothing is left in the temporary folder", spools_left() == [], spools_left())
check("run: every request found an answer prepared, and none went to another computer",
      web.unanswered == [] and guard.attempts == [], (web.unanswered, guard.attempts))

# a study area of polygons: asked for by its rectangle, cut to the polygon
UTM = arcpy.SpatialReference(26912)
tri = arcpy.management.CreateFeatureclass(gdb, "study_area", "POLYGON", spatial_reference=UTM)[0]
with arcpy.da.InsertCursor(tri, ["SHAPE@"]) as c:                     # a triangle: its rectangle has room outside it
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(430000, 3900000), arcpy.Point(430000, 3950000),
                                            arcpy.Point(480000, 3900000)]), UTM),))
tri_wgs = [r[0].projectAs(SR84) for r in arcpy.da.SearchCursor(tri, ["SHAPE@"])][0]
e_ = tri_wgs.extent
inside_pt = arcpy.PointGeometry(arcpy.Point(440000, 3910000), UTM).projectAs(SR84).firstPoint
outside_pt = arcpy.PointGeometry(arcpy.Point(475000, 3945000), UTM).projectAs(SR84).firstPoint       # in the rectangle only
inat = fresh()
inat.observations = [obs(8001, lat=inside_pt.Y, lon=inside_pt.X), obs(8002, lat=outside_pt.Y, lon=outside_pt.X)]
r, o, m = run(study_area=tri)
cnt = web.asked("/v1/observations")
# (to within 0.00003 degree, about 3 m: the engine moves the polygon from NAD 83 to WGS 84 with the datum shift
# of about a meter, which the plain projection used here for comparison leaves out)
check("polygons: the service is asked for the rectangle around them, in longitude and latitude",
      len(cnt) == 1 and abs(float(cnt[0].one("swlng")) - e_.XMin) < 3e-5 and abs(float(cnt[0].one("swlat")) - e_.YMin) < 3e-5
      and abs(float(cnt[0].one("nelng")) - e_.XMax) < 3e-5 and abs(float(cnt[0].one("nelat")) - e_.YMax) < 3e-5,
      (cnt and cnt[0].query, (e_.XMin, e_.YMin, e_.XMax, e_.YMax)))
check("polygons: the observation outside the polygon is left out, and the run says why and how many",
      r == {"written": 1, "matched": 2} and [x["inatID"] for x in table(o)] == ["8001"]
      and m.has("iNaturalist searches by rectangle, not by polygon.") and m.has("Left out 1 outside the study area's polygons.")
      and m.has("iNaturalist has 2 observations that match in the rectangle around the study area."), (r, m.lines))
inat = fresh()
inat.observations = [obs(8001, lat=inside_pt.Y, lon=inside_pt.X)]
r, o, m = run(extent=arcpy.Extent(430000, 3900000, 480000, 3950000, spatial_reference=UTM))
check("a rectangle in a projection: the run says that it leans, and asks for the rectangle of longitude and latitude "
      "around it", isinstance(r, dict) and m.has("The rectangle is not square to the lines of longitude and latitude"), m.lines[:2])
inat = fresh()
inat.observations = [obs(8001)]
r, o, m = run(place="Arizona, US", observer=" maria ", project="arizona-mammals", months=[5, 6], photos_only=True,
              max_uncertainty_m=250, exclude_obscured=True, establishment=I.ESTABLISHMENT_NATIVE, open_license_only=True)
c0 = web.asked("/v1/observations")[0]
check("place, observer, project and the other choices all reach the service",
      (c0.one("place_id"), c0.one("user_id"), c0.one("project_id"), c0.one("month"), c0.one("photos"), c0.one("acc_below"),
       c0.one("geoprivacy"), c0.one("native"), c0.one("quality_grade"))
      == ("40", "maria", "arizona-mammals", "5,6", "true", "251", "open", "true", "research")
      and m.has("Place: Arizona, US (iNaturalist place id 40): state or province."), c0.query)
n_before_ = len(web.asked("/v1/observations"))
r, o, m = run(place="Arizona")
check("a place name that two places bear: a run through the tool STOPS before any observation is asked for, and writes "
      "nothing", isinstance(r, I.INatError) and 'iNaturalist has 2 places named "Arizona"' in str(r)
      and "Arizona, US (40): state or province" in str(r) and len(web.asked("/v1/observations")) == n_before_
      and not arcpy.Exists(o), repr(r)[:300])

# (independent review, 2026-12-25) a fetch that ends short of the count; a classification that cannot be read
inat = fresh()
inat.observations = [obs(9000 + i, lat=35.5, lon=-111.5) for i in range(3)]
inat.says_total = 9
r, o, m = run(taxa="42429")
check("a run whose fetch ends short of the count: the points are written, and a WARNING says how many are not there",
      isinstance(r, dict) and r.get("written") == 3
      and m.warned("counted 9 observations that match, and its answers ended after 3: 6 are NOT in the output"),
      (r, m.warnings))
inat = fresh()
inat.observations = [obs(9050 + i, lat=35.5, lon=-111.5) for i in range(3)]
r, o, m = run(taxa="42429")
check("a run that fetches as many as were counted warns of no shortfall",
      isinstance(r, dict) and r.get("written") == 3 and not m.warned("NOT in the output"), (r, m.warnings))
fresh()
web.forget()
web.answer("/v2/taxa/", status=429, json={"error": "slow down"})
inat = FakeINat(web)
inat.observations = [obs(9100 + i, lat=35.5, lon=-111.5) for i in range(3)]
r, o, m = run(taxa="42429")
rows_ = table(o) if isinstance(r, dict) else []
check("a run whose classification cannot be read: the points are WRITTEN all the same, with a warning; the species of "
      "each is there and the higher ranks are empty", isinstance(r, dict) and r.get("written") == 3 and len(rows_) == 3
      and m.warned("iNaturalist's classification of the taxa could not be read to its end")
      and m.warned("for 1 of the 1 taxa the fields of the ranks")
      and [t["species"] for t in rows_] == ["Antilocapra americana"] * 3 and not any(t["family"] for t in rows_)
      and spools_left() == [], (repr(r)[:200], m.warnings, [(t.get("species"), t.get("family")) for t in rows_]))

# nothing found; a great many; too many
inat = fresh()
r, o, m = run(taxa="42429")
check("nothing found: an empty feature class, a warning, and no request for observations",
      r == {"written": 0, "matched": 0} and arcpy.Exists(o) and int(arcpy.management.GetCount(o)[0]) == 0
      and m.has("iNaturalist has no observations that match.") and m.warned("No observations matched")
      and web.asked("/v2/observations") == [], (r, m.lines, m.warnings))
inat = fresh()
inat.observations = [obs(8001)]
inat.says_total = 150000
r, o, m = run(taxa="42429")
check("a large request (150,000): warned beforehand, with the time it will take (about 28 minutes)",
      m.warned("That is a large request: 150,000 observations") and m.warned("will take about 28 minutes"), m.warnings[:1])
inat = fresh()
inat.says_total = 1900001
r, o, m = run(taxa="42429")
check("more than 1,900,000: refused, with the reasons and what to do, and nothing is fetched",
      isinstance(r, I.INatError) and "this tool does not fetch more than 1,900,000 in one run. Nothing was fetched." in str(r)
      and "At 200 observations a request, 1,900,000 observations take 9,500 requests" in str(r)
      and web.asked("/v2/observations") == [] and not arcpy.Exists(o), repr(r)[:200])
inat = fresh()
inat.says_total = 1900000
r, o, m = run(taxa="42429")
check("exactly 1,900,000: not refused", "does not fetch more than" not in str(r) and len(web.asked("/v2/observations")) >= 1,
      repr(r)[:200])

# ---- one of several names has no observation that matches (tracker entry 90; Jeff, 27 December 2026)
inat = fresh()
inat.by_taxon = True
inat.observations = [obs(8100 + k) for k in range(3)]                 # every one a pronghorn (42429)
r, o, m = run(taxa="42429; 5000", extent=BOX)
counted = [q.one("taxon_id") for q in web.asked("/v1/observations")]
check("several names, one with nothing that matches: a warning names it, after one count for each name",
      r == {"written": 3, "matched": 3} and counted == ["42429,5000", "42429", "5000"]
      and m.warned("iNaturalist has no observations of Odocoileus hemionus that match the other choices of this run (the "
                   "study area, the dates and the rest). All of the observations are of the other one asked for."),
      (r, counted, m.warnings))
inat = fresh()
inat.by_taxon = True
inat.observations = [obs(8200), obs(8201, tid=5000)]
r, o, m = run(taxa="42429; 5000", extent=BOX)
check("several names, each with some: three counts, and no warning",
      r == {"written": 2, "matched": 2} and len(web.asked("/v1/observations")) == 3 and not m.warned("has no observations of"),
      (r, m.warnings))
r, o, m = run(taxa="42429", extent=BOX)
n_one = len(web.asked("/v1/observations")) - 3
inat = fresh()
inat.by_taxon = True
r2, o2, m2 = run(taxa="42429; 5000", extent=BOX)
check("one name, or several that find nothing at all: one count, as before",
      n_one == 1 and r2 == {"written": 0, "matched": 0} and len(web.asked("/v1/observations")) == 1
      and not m2.warned("has no observations of"), (n_one, r2, len(web.asked("/v1/observations"))))
inat = fresh()
inat.observations = [obs(8000 + i) for i in range(6000)]
r, o, m = run(taxa="42429")
check("6,000 observations: the run says how long it will take, makes 31 requests and writes them all",
      r == {"written": 6000, "matched": 6000} and m.has("At 200 observations a request this will take about 66 seconds.")
      and len(web.asked("/v2/observations")) == 31, (r, len(web.asked("/v2/observations"))))

# trouble during a run
inat = fresh()
web.forget()
web.answer("/v1/controlled_terms", status=500, json={"error": "boom"})
inat = FakeINat(web)
inat.observations = [rich]
r, o, m = run(taxa="42429", quality_grades=[I.GRADE_NEEDS_ID])
check("the list of annotation values cannot be read: the points are written, the annotation fields are empty, "
      "and the run says so", isinstance(r, dict) and r["written"] == 1 and table(o)[0]["lifeStage"] is None
      and m.warned("iNaturalist's list of annotation values could not be read"), (r, m.warnings))
inat = fresh()
web.forget()
web.answer("/v2/observations", status=400, json={"errors": [{"message": "Unknown field"}]})
inat = FakeINat(web)
inat.observations = [obs(1)]
before = out_fc()
arcpy.management.CreateFeatureclass(gdb, os.path.basename(before), "POINT", spatial_reference=SR84)
r, o, m = run(taxa="42429", out=before)
check("the service refuses the request for observations: the error carries its reason, and nothing is left in the "
      "temporary folder", isinstance(r, I.INatError) and "iNaturalist returned an error (400). Unknown field" in str(r)
      and spools_left() == [], repr(r))
check("the service refuses the request for observations: a feature class already there is left as it was",
      arcpy.Exists(before) and "inatID" not in [f.name for f in arcpy.ListFields(before)])
inat = fresh()
web.forget()
web.answer("/v1/observations", status=422, json={"error": "Unprocessable"})
inat = FakeINat(web)
r, o, m = run(observer="nobody_by_this_name")
check("an observer iNaturalist does not know: said plainly",
      isinstance(r, I.INatError) and 'iNaturalist does not know the observer "nobody_by_this_name". Check the spelling.' in str(r),
      repr(r))

# cancelling while the points are written
inat = fresh()
recs = list(I.rows([obs(9000 + i) for i in range(1200)], LINE, LABELS))
half = out_fc()
e = error_of(lambda: I.write_points(half, iter(recs), cancelled=lambda: True))
left = int(arcpy.management.GetCount(half)[0]) if arcpy.Exists(half) else None
check("cancelled while writing: the writing stops", isinstance(e, I.Cancelled), repr(e))
check("cancelled while writing: no half-written feature class is left under the output's name",
      left is None, "a feature class with %s of 1,200 points is left, looking like a finished result" % left)

# what is refused before anything is asked
inat = fresh()
for name, kw, words in (
        ("nothing chosen at all", {}, "Choose at least one species or group, a study area, an iNaturalist place"),
        ("a study area and a rectangle together", dict(study_area=tri, extent=BOX), "Give a study area layer or a rectangle, not both."),
        ("a grade that is not one of the three", dict(taxa="42429", quality_grades=["Excellent"]), "The quality grades are: Research grade; Needs ID; Casual."),
        ("dates the wrong way round", dict(taxa="42429", date_from="2024-06-01", date_to="2024-05-01"), "The first date is later than the last date."),
        ("an accuracy of zero", dict(taxa="42429", max_uncertainty_m=0), "The accuracy must be a number of meters greater than zero"),
        ("an unknown choice of native or introduced", dict(taxa="42429", establishment="Feral"), "Native or introduced must be one of: Any; Native; Introduced.")):
    r, o, m = run(**kw)
    check("refused: %s" % name, isinstance(r, I.INatError) and words in str(r) and not arcpy.Exists(o), repr(r))
check("refused: none of those asked the service for observations", web.asked("/v2/observations") == [])
r, o, m = run(taxa="42429", out=os.path.join(work, "points.shp"))
check("refused: an output outside a geodatabase, with an example of the right form",
      isinstance(r, I.INatError) and "must be a feature class inside a file geodatabase" in str(r)
      and "iNaturalist_observations" in str(r) and "GBIF" not in str(r), repr(r))
r, o, m = run(taxa="42429", out=os.path.join(gdb, "2024 points"))
check("refused: an output name a geodatabase cannot hold", isinstance(r, I.INatError) and "must start with a letter" in str(r), repr(r))

# =========================================================================================================
#  7. the minor faults of the independent review (25 December 2026)
# =========================================================================================================
def tried(fn):
    try:
        return fn(), None
    except BaseException as e__:                                      # noqa: BLE001
        return None, e__


# ---- a scientific name that several taxa bear (the names, ranks and ids iNaturalist gave for "Quercus" in the
# reviewers' recorded run: a genus with a subgenus, a section and a subsection of the same name)
fresh()
web.forget()
web.answer("/v1/taxa", json={"results": [
    {"id": 47851, "name": "Quercus", "rank": "genus"}, {"id": 861029, "name": "Quercus", "rank": "subgenus"},
    {"id": 861033, "name": "Quercus", "rank": "section"}, {"id": 1709094, "name": "Quercus", "rank": "subsection"}]})
FakeINat(web)
with pointed(I, PAUSE=0.0):
    e_ = error_of(lambda: I.resolve_taxa("Quercus", [].append))
check("species: a scientific name that several taxa bear: the ids are listed and the advice is the id alone",
      isinstance(e_, I.INatError) and 'iNaturalist has more than one taxon named "Quercus".' in str(e_)
      and "Quercus (genus, id 47851); Quercus (subgenus, id 861029)" in str(e_)
      and "Give the iNaturalist taxon id of the one you mean" in str(e_) and "Give the scientific name" not in str(e_), repr(e_))

# ---- what the fields say they hold
desc_ = dict((f_[0], f_[4]) for f_ in I.FIELDS)
check("fields: the scientific name's description says what the field holds for an observation nobody has identified",
      "observer's own words" in desc_["scientificName"], desc_["scientificName"])
check("fields: the species field's description names the hybrid, which has no species", "hybrid" in desc_["species"],
      desc_["species"])

# ---- the citation
q_ = I.Query()
check("citation: a place and a study area given together are both named",
      "Observations of all taxa from the polygons of ranch within Arizona, US. Exported from"
      in I.citation([], "Arizona, US", "the polygons of ranch", q_, "2026-12-25"),
      I.citation([], "Arizona, US", "the polygons of ranch", q_, "2026-12-25"))
check("citation: a place alone, a study area alone and neither read as before",
      (" from Arizona, US. " in I.citation([], "Arizona, US", None, q_, "2026-12-25"),
       " from the polygons of ranch. " in I.citation([], None, "the polygons of ranch", q_, "2026-12-25"),
       " from the whole world. " in I.citation([], None, None, q_, "2026-12-25")) == (True, True, True))
inat = fresh()
inat.observations = [obs(9101, lat=35.5, lon=-111.5)]
r, o, m = run(taxa="42429", extent=BOX, area_words="a rectangle")
md_ = arcpy.metadata.Metadata(o) if arcpy.Exists(o) else None
check("a rectangle: its longitudes and latitudes are in the citation and in the metadata, not only in a message",
      isinstance(r, dict) and m.has("from a rectangle (longitude -112 to -111, latitude 35 to 36). Exported from")
      and md_ is not None and "study area: a rectangle (longitude -112 to -111, latitude 35 to 36)" in (md_.summary or "")
      and "a rectangle (longitude -112 to -111, latitude 35 to 36)" in (md_.credits or ""),
      (repr(r), [s_ for s_ in m.lines if "cited" in s_], md_ and md_.summary))
inat = fresh()
inat.observations = [obs(9102, lat=inside_pt.Y, lon=inside_pt.X)]
r, o, m = run(taxa="42429", extent=arcpy.Extent(430000, 3900000, 480000, 3950000, spatial_reference=UTM))
check("a rectangle in a projection: the citation says so, with the longitudes and latitudes it lies inside",
      isinstance(r, dict) and m.has("from a rectangle in a projected coordinate system (inside longitude -111.7"),
      (repr(r), [s_ for s_ in m.lines if "cited" in s_]))

# ---- the warning for points that are not of research grade
inat = fresh()
inat.observations = [obs(9111, quality_grade="needs_id"), obs(9112)]
r, o, m = run(taxa="42429", quality_grades=list(I.GRADES))
check("not research grade: the warning says the community has not yet agreed, not that nobody has confirmed",
      m.warned("1 of the points are not research grade: the community has not yet agreed on their identification, or they "
               "lack what is needed to check it.") and not m.warned("nobody has confirmed"), m.warnings)

# ---- the classification: the root of iNaturalist's taxonomy is in every list of ancestors and in no answer
ROOT = 48460
rooted = dict((t_, {"id": t_, "rank": NAMES[t_][0], "name": NAMES[t_][1], "ancestor_ids": [ROOT] + ANCESTORS[t_]})
              for t_ in (42429, 5000, 5001, 42428))
fresh()
with pointed(I, PAUSE=0.0, TAXA_PER_REQUEST=1):
    got_, e_ = tried(lambda: I.lineages(rooted, lambda p_, t_: None, lambda: False))
asked_ = len(web.asked("/v2/taxa/"))
check("classification: an ancestor that no answer names does not make every taxon cost a request (2 for these 4, not 4)",
      got_ is not None and asked_ == 2 and got_[2] == 2 and got_[0][42428].get("family") == "Antilocapridae"
      and got_[0][5000].get("genus") == "Odocoileus", (repr(e_), asked_, got_ and got_[1:]))

# ---- text is cut by the units a geodatabase counts (an emoji is two of them)
EMOJI = "\U0001F600"
o_ = out_fc()
r_, e_ = tried(lambda: I.write_points(o_, iter([(-111.6, 35.2, True, {"inatID": "1", "description": "x" * 999 + EMOJI})])))
check("text: notes as long as their field that hold an emoji are written (they stopped the run: 'Field length exceeded')",
      e_ is None and r_ is not None and r_.written == 1 and r_.truncated == 1
      and table(o_)[0]["description"] == "x" * 999, repr(e_))


# ---- a server that asks to be left alone
def fetch_refused(after, times, n=450):
    fresh()
    web.forget()
    web.answer("/v2/observations", status=429, json={"error": "slow down"}, headers={"Retry-After": after}, times=times)
    inat_ = FakeINat(web)
    inat_.observations = [obs(1000 + i_) for i_ in range(n)]
    said_ = []
    qq_ = I.Query()
    qq_.taxon_ids = ["42429"]
    with pointed(I, PAUSE=0.0):
        got__, e__ = tried(lambda: I.fetch(qq_, n, said_.append, lambda p_, t_: None, lambda: False,
                                           os.path.join(work, "refused.gz")))
    return got__, e__, said_


got_, e_, said = fetch_refused("120", 1)
check("asked to wait two minutes: the fetch waits what was asked, not one minute, and says so",
      got_ is not None and got_[0] == 450 and waits == [120]
      and said[:1] == ["iNaturalist asked this computer to slow down; waiting 2 minutes (1 of 5)."], (repr(e_), waits, said[:1]))
got_, e_, said = fetch_refused("3600", None)
check("asked to wait an hour: the fetch stops at once, asks nothing more, and says how long iNaturalist asked for",
      isinstance(e_, I.INatError) and "no more requests for 60 minutes" in str(e_) and waits == []
      and len(web.asked("/v2/observations")) == 1, (repr(e_), waits, len(web.asked("/v2/observations"))))
fresh()
web.forget()
web.answer("/v2/observations", status=503, json={"error": "busy"}, headers={"Retry-After": "3600"})
FakeINat(web)
with pointed(I, PAUSE=0.0):
    e_ = error_of(lambda: I._json(I.API + "observations?per_page=1"))
check("a busy server (503) that asks for an hour is not asked the same thing twice more",
      isinstance(e_, I.INatError) and e_.status == 503 and len(web.asked("/v2/observations")) == 1,
      (repr(e_), len(web.asked("/v2/observations"))))

# ---- a study area on both sides of 180 degrees of longitude
bf_ = getattr(I, "boxes_for", None)
sq_ = lambda w_, s_, e__, n_: [[(w_, s_), (w_, n_), (e__, n_), (e__, s_), (w_, s_)]]        # noqa: E731
check("rectangles to ask for: one around a study area that is all on one side",
      bf_ is not None and bf_([sq_(-112, 35, -111, 36), sq_(-100, 30, -99, 31)]) == [(-112, 30, -99, 36)],
      bf_ and bf_([sq_(-112, 35, -111, 36), sq_(-100, 30, -99, 31)]))
check("rectangles to ask for: two, one on each side, for a study area that lies across 180 degrees",
      bf_ is not None and bf_([sq_(172, 52, 175, 53), sq_(-135, 55, -130, 58), sq_(176, 51, 178, 52)])
      == [(172, 51, 178, 53), (-135, 55, -130, 58)],
      bf_ and bf_([sq_(172, 52, 175, 53), sq_(-135, 55, -130, 58), sq_(176, 51, 178, 52)]))
check("rectangles to ask for: one, when the way across 180 degrees is no shorter",
      bf_ is not None and bf_([sq_(-80, 0, -70, 10), sq_(70, 0, 80, 10)]) == [(-80, 0, 80, 10)],
      bf_ and bf_([sq_(-80, 0, -70, 10), sq_(70, 0, 80, 10)]))
alaska = arcpy.management.CreateFeatureclass(gdb, "across_180", "POLYGON", spatial_reference=SR84)[0]
with arcpy.da.InsertCursor(alaska, ["SHAPE@"]) as c:
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(172, 52), arcpy.Point(172, 53), arcpy.Point(175, 52)]), SR84),))
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(-135, 55), arcpy.Point(-135, 58), arcpy.Point(-130, 58),
                                            arcpy.Point(-130, 55)]), SR84),))
inat = fresh()
inat.by_box = True
inat.observations = [obs(9201, lat=52.2, lon=172.5), obs(9202, lat=56, lon=-132), obs(9203, lat=56, lon=0),
                     obs(9204, lat=52.9, lon=174.5)]           # 9203: far away; 9204: in the rectangle, outside the triangle
r, o, m = run(study_area=alaska, taxa="42429")
cnt = web.asked("/v1/observations")
boxes_ = [tuple(c_.one(k_) for k_ in ("swlng", "swlat", "nelng", "nelat")) for c_ in cnt]
check("across 180 degrees: iNaturalist is asked for a rectangle on each side, not for the whole band round the world",
      boxes_ == [("172", "52", "175", "53"), ("-135", "55", "-130", "58")], boxes_)
check("across 180 degrees: what the two rectangles hold is fetched and cut to the polygons, and the run says so",
      r == {"written": 2, "matched": 3} and sorted(x_["inatID"] for x_ in table(o)) == ["9201", "9202"]
      and m.has("iNaturalist has 3 observations that match in the two rectangles around the study area.")
      and m.has("lies on both sides of 180 degrees of longitude") and m.has("Fetched 3 observations in")
      and m.has("Left out 1 outside the study area's polygons."), (r, m.lines))
inat = fresh()
inat.by_box = True
inat.observations = [obs(9211, lat=55, lon=175), obs(9212, lat=55, lon=-175), obs(9213, lat=55, lon=0)]
r, o, m = run(taxa="42429", extent=arcpy.Extent(170, 50, 190, 60, spatial_reference=SR84))
cnt = web.asked("/v1/observations")
boxes_ = [tuple(c_.one(k_) for k_ in ("swlng", "swlat", "nelng", "nelat")) for c_ in cnt]
check("a rectangle typed as 170 to 190: asked for in its two parts, and written whole",
      boxes_ == [("170", "50", "180", "60"), ("-180", "50", "-170", "60")] and r == {"written": 2, "matched": 2}
      and not m.has("projected coordinate system") and m.has("The rectangle lies across 180 degrees of longitude"),
      (boxes_, r, m.lines[:4]))
check("a rectangle typed as 170 to 190: the citation gives it as it lies",
      m.has("from a rectangle (longitude 170 across 180 degrees to -170, latitude 50 to 60). Exported from"),
      [s_ for s_ in m.lines if "cited" in s_])
inat = fresh()
inat.observations = [obs(9221)]
r, o, m = run(taxa="42429", extent=arcpy.Extent(-170, 50, 170, 60, spatial_reference=SR84))
check("a rectangle -170 to 170 (what ArcGIS makes of 170 to -170): the run warns of its width",
      isinstance(r, dict) and m.warned("340 degrees of longitude wide"), (repr(r), m.warnings))

# ---- a study area layer with no coordinate system
nocs = arcpy.management.CreateFeatureclass(gdb, "no_cs_meters", "POLYGON")[0]
with arcpy.da.InsertCursor(nocs, ["SHAPE@"]) as c:
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(430000, 3900000), arcpy.Point(430000, 3950000),
                                            arcpy.Point(480000, 3900000)])),))
inat = fresh()
inat.observations = [obs(9231)]
r, o, m = run(study_area=nocs, taxa="42429")
check("a layer with no coordinate system whose numbers are not degrees: refused, and iNaturalist is asked nothing "
      "(it was asked for 'longitude 430000 to 180' and the run said that nothing matched)",
      isinstance(r, I.INatError) and "has no coordinate system" in str(r) and web.asked("/v1/observations") == []
      and not arcpy.Exists(o), (repr(r), [c_.query for c_ in web.asked("/v1/observations")]))
nocs2 = arcpy.management.CreateFeatureclass(gdb, "no_cs_degrees", "POLYGON")[0]
with arcpy.da.InsertCursor(nocs2, ["SHAPE@"]) as c:
    c.insertRow((arcpy.Polygon(arcpy.Array([arcpy.Point(-112, 35), arcpy.Point(-112, 36), arcpy.Point(-111, 36),
                                            arcpy.Point(-111, 35)])),))
inat = fresh()
inat.observations = [obs(9232, lat=35.5, lon=-111.5)]
r, o, m = run(study_area=nocs2, taxa="42429")
check("a layer with no coordinate system whose numbers are degrees is read as degrees, as before",
      r == {"written": 1, "matched": 1}, repr(r))

# ---- the spool file of a run that fails while the points are written (the judging of 25 December 2026 met one
# left in the temporary folder; the file was still open when the run tried to remove it)
inat = fresh()
inat.observations = [obs(9301 + i_) for i_ in range(5)]


def stops_part_way(out_fc_, rows__, **kw_):
    next(iter(rows__))
    raise RuntimeError("the output is locked")


before_ = spools_left()
with pointed(I, write_points=stops_part_way):
    r, o, m = run(taxa="42429")
left_ = [p_ for p_ in spools_left() if p_ not in before_]
check("a run that fails while the points are written leaves no spool file in the temporary folder",
      isinstance(r, RuntimeError) and left_ == [], (repr(r), left_))
r = None
import gc                                                         # noqa: E402
gc.collect()
for p_ in left_:                                                  # (this check's own file, when it fails)
    try:
        os.remove(p_)
    except OSError:
        pass

check("at the end: every request found an answer prepared", web.unanswered == [], web.unanswered)
check("at the end: nothing tried to reach another computer", guard.attempts == [], guard.attempts)
point_wait.__exit__(None, None, None)
point_engine.__exit__(None, None, None)
check("at the end: the engine's own addresses are put back", I.API == "https://api.inaturalist.org/v2/" and I.PAUSE == 1.0)
web.close()
guard.stop()

print("\n%d passed, %d failed%s" % (passed, failed, " (and %d known faults not yet fixed)" % known if known else ""))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
