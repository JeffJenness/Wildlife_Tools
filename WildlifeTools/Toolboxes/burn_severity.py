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

"""Fire severity from three programs of the United States Government:
MTBS, RAVG and BAER. One engine for the three tools.

  MTBS  Monitoring Trends in Burn Severity (USGS and USDA Forest
        Service): every large fire since 1984, six thematic classes
        that an analyst sets for each fire from dNBR.
  RAVG  Rapid Assessment of Vegetation Condition after Wildfire (USDA
        Forest Service): percent basal area loss, percent canopy cover
        loss and the composite burn index, modelled from RdNBR.
  BAER  Burned Area Emergency Response imagery support: soil burn
        severity, checked in the field by the BAER team.

What a program can do without an account, and what this engine does:

  * FIND fires by name, year and place in the catalog the Burn Severity
    Portal's own viewer uses (a USGS GeoServer feature service), and
    write their perimeters.
  * FETCH each fire's CLASSIFIED raster from the public image services,
    cut to the fire's perimeter. These rasters are the services' Web
    Mercator copies of the programs' national mosaics: right for
    looking and for overlay, not the original cells of the fire's own
    data bundle.
  * REQUEST the fires' DATA BUNDLES (the continuous dNBR and RdNBR, the
    images, the metadata). The portal prepares bundles and emails a
    link; nothing comes back to this tool.

Only the Python standard library, arcpy, numpy and GDAL are used.
"""

import datetime
import http.client
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import gbif_occurrences as G

GEOSERVER = "https://edcintl.cr.usgs.gov/geoserver/"
CATALOG = "mtbs:fire_polygons"
IMAGERY = "https://imagery.geoplatform.gov/iipp/rest/services/Fire_Aviation/"
QUEUE = "https://burnseverity.cr.usgs.gov/downloads/addQueue.php"
PORTAL = "https://burnseverity.cr.usgs.gov/"
USER_AGENT = "WildlifeTools-AddIn (Jenness Enterprises; ArcGIS Pro)"
PAUSE = 0.5
PAGE = 500
MAX_BUNDLE_FIRES = 500              # the portal's own limit for one request
MANY_RASTERS = 100                  # above this the run says how long it will take
IDS_PER_REQUEST = 100               # more fire IDs than this in one request make a web address the catalog's
#                                     server refuses (HTTP 414 at about 8,000 characters; 100 IDs are 3,500)
MAX_FAILS = 5                       # this many raster requests failing in a row: the service is down, stop asking

n0 = G.n0
span = G.span
Cancelled = G.Cancelled


class FireError(Exception):
    """A failure the user can act on; shown without a traceback. ``status``
    is the HTTP status when a service refused a request (None otherwise),
    ``detail`` the start of what it sent with the refusal, and
    ``retry_after`` the seconds it asked to be left alone (its Retry-After
    header), or None."""

    def __init__(self, message, status=None, detail="", retry_after=None):
        Exception.__init__(self, message)
        self.status = status
        self.detail = detail
        self.retry_after = retry_after


def _c(value, name, r, g, b, mask=False):
    """A class of a classified raster. ``mask`` marks cells the program could not assess (cloud,
    smoke, developed land): they are named and measured, and left out of the percentages."""
    return {"value": value, "name": name, "color": [r, g, b], "mask": mask}


# The classes of each classified raster. Colors follow the programs' own legends.
MTBS_CLASSES = [
    _c(1, "Unburned to Low", 0, 100, 0), _c(2, "Low", 127, 255, 212), _c(3, "Moderate", 255, 255, 0),
    _c(4, "High", 255, 0, 0), _c(5, "Increased Greenness", 127, 255, 0),
    _c(6, "Non-Processing Area Mask", 255, 255, 255, True)]
BA7_CLASSES = [
    _c(1, "0% basal area loss", 0, 100, 0), _c(2, ">0% to <10%", 85, 170, 0), _c(3, "10% to <25%", 170, 213, 0),
    _c(4, "25% to <50%", 255, 255, 0), _c(5, "50% to <75%", 255, 170, 0), _c(6, "75% to <90%", 255, 85, 0),
    _c(7, "90% to 100%", 200, 0, 0), _c(9, "Masked", 200, 200, 200, True)]
CC5_CLASSES = [
    _c(1, "0% canopy cover loss", 0, 100, 0), _c(2, ">0% to <25%", 150, 200, 0), _c(3, "25% to <50%", 255, 255, 0),
    _c(4, "50% to <75%", 255, 140, 0), _c(5, "75% to 100%", 200, 0, 0), _c(9, "Masked", 200, 200, 200, True)]
CBI4_CLASSES = [
    _c(1, "Unchanged (CBI 0 to <0.1)", 0, 100, 0), _c(2, "Low (CBI 0.1 to <1.25)", 127, 255, 212),
    _c(3, "Moderate (CBI 1.25 to <2.25)", 255, 255, 0), _c(4, "High (CBI 2.25 to 3.0)", 255, 0, 0),
    _c(9, "Masked", 200, 200, 200, True)]
SBS_CLASSES = [
    _c(1, "Unburned to very low", 0, 100, 0), _c(2, "Low", 127, 255, 212), _c(3, "Moderate", 255, 255, 0),
    _c(4, "High", 255, 0, 0), _c(5, "Masked (developed)", 200, 200, 200, True)]

PRODUCT_MTBS = "Thematic burn severity (6 classes)"
PRODUCT_BA7 = "Basal area loss (7 classes)"
PRODUCT_CC5 = "Canopy cover loss (5 classes)"
PRODUCT_CBI4 = "Composite burn index (4 classes)"
PRODUCT_SBS = "Soil burn severity (4 classes)"

# program -> what it is, and its classified products:
#   label -> (short name for file names, classes, how to fetch)
PROGRAMS = {
    "MTBS": {
        "name": "Monitoring Trends in Burn Severity",
        "agency": "U.S. Geological Survey and USDA Forest Service",
        "home": "https://www.mtbs.gov/",
        "products": {PRODUCT_MTBS: ("severity", MTBS_CLASSES, ("wcs", None))},
        "bundle_products": ["Burned area boundary", "6 - Class thematic severity", "Continuous severity (i.e dnbr)",
                            "Relative continuous severity (i.e rdnbr)", "Non-processing mask"],
    },
    "RAVG": {
        "name": "Rapid Assessment of Vegetation Condition after Wildfire",
        "agency": "USDA Forest Service",
        "home": PORTAL + "ravg/",
        "products": {
            PRODUCT_BA7: ("ba7", BA7_CLASSES, ("image", "USFS_EDW_RAVG_BasalAreaPercentChange")),
            PRODUCT_CC5: ("cc5", CC5_CLASSES, ("image", "USFS_EDW_RAVG_CanopyCoverPercentChange")),
            PRODUCT_CBI4: ("cbi4", CBI4_CLASSES, ("image", "USFS_EDW_RAVG_CompositeBurnIndex")),
        },
        "bundle_products": ["Burned area boundary", "7 - Class basal area loss", "5 - Class canopy cover loss",
                            "4 - Class composite burn index", "Continuous basal area loss",
                            "Continuous canopy cover loss", "Continuous composite burn index",
                            "Continuous severity (i.e dnbr)", "Relative continuous severity (i.e rdnbr)",
                            "Non-processing mask"],
    },
    "BAER": {
        "name": "Burned Area Emergency Response imagery support",
        "agency": "USDA Forest Service and U.S. Geological Survey",
        "home": PORTAL + "baer/",
        "products": {PRODUCT_SBS: ("sbs", SBS_CLASSES, ("image", "USFS_EDW_BAER_SoilBurnSeverityClassification"))},
        "bundle_products": ["Burned area boundary", "Soil burn severity", "Continuous severity (i.e dnbr)",
                            "Non-processing mask"],
    },
}
BUNDLE_IMAGES = ["Pre-fire reflectance", "Post-fire reflectance"]
REQUEST_ORIGIN = "'External'"        # how a bundle request names where it came from (see request_bundles)
PROJECTIONS = ["UTM", "Albers"]

# the perimeter feature class: (field, alias, type, length, catalog property, description)
FIELDS = [
    ("program", "Program", "TEXT", 20, "map_prog", "The mapping program that made this assessment: MTBS, RAVG or BAER."),
    ("fire_name", "Fire name", "TEXT", 120, "incid_name", "The name of the fire as the program records it."),
    ("fire_id", "Fire ID", "TEXT", 40, "event_id",
     "The program's identifier of the fire: the state, the latitude and longitude of the fire's center and the "
     "ignition date. The same fire has the same identifier in every program."),
    ("ignition_date", "Ignition date", "DATE", None, "ig_date", "The date the fire started, as the program records it."),
    ("fire_year", "Year", "LONG", None, None, "The year of the ignition date."),
    ("fire_type", "Fire type", "TEXT", 40, "incid_type",
     "Wildfire, Prescribed Fire, Wildland Fire Use, Unknown or Other, as the program records it."),
    ("assessment", "Assessment type", "TEXT", 40, "asmt_type",
     "Initial (from an image taken soon after the fire), Extended (from an image taken at the peak of the next "
     "growing season) or Emergency (a BAER assessment made within days)."),
    ("acres", "Acres", "DOUBLE", None, "burnbndac", "The area inside the mapped perimeter, in acres, as the program reports it."),
    ("center_lat", "Center latitude", "DOUBLE", None, "burnbndlat", "Latitude of the center of the burned area."),
    ("center_lon", "Center longitude", "DOUBLE", None, "burnbndlon", "Longitude of the center of the burned area."),
    ("postfire_date", "Post-fire image date", "DATE", None, "postfire_date",
     "The date of the satellite image taken after the fire, where the catalog gives it."),
    ("dnbr_offset", "dNBR offset", "LONG", None, "dnbr_offst",
     "The mean dNBR of unburned land outside the fire, which the analyst subtracts so that unchanged land reads zero."),
    ("dnbr_stddev", "dNBR standard deviation", "LONG", None, "dnbr_stddv",
     "The standard deviation of dNBR over that unburned land."),
    ("greenness_t", "Increased greenness threshold", "LONG", None, "incgreen_t",
     "The dNBR value below which the analyst classed a cell as increased greenness."),
    ("low_t", "Low threshold", "LONG", None, "low_t",
     "The dNBR value at which the analyst set the start of the low class for this fire."),
    # In the portal's all-programs catalog the two columns are the other way round: mod_t holds the
    # start of the HIGH class and high_t the start of the MODERATE class (checked against MTBS's own
    # layer for six fires, 2026-11-15), so they are read crosswise here.
    ("moderate_t", "Moderate threshold", "LONG", None, "high_t",
     "The dNBR value at which the analyst set the start of the moderate class for this fire."),
    ("high_t", "High threshold", "LONG", None, "mod_t",
     "The dNBR value at which the analyst set the start of the high class for this fire."),
    # (2,000 characters. Measured on the whole catalog, 2026-12-25: the longest comment is 1,899 characters
    # (RAVG; 615 in MTBS, 597 in BAER), and 1,006 of the 1,789 RAVG assessments had a comment longer than the
    # 255 of the first releases, which cut it without a word, in 30 of them before the words that name the
    # model used. A value longer than its field is still cut, and now the run says so: see cut_note.)
    ("comment", "Comment", "TEXT", 2000, "comment", "The analyst's comment on the assessment."),
    # "Map ID" is the programs' "Mapping ID (ID for a specific mapping activity)": said in full here because
    # a reader of ArcGIS Pro takes "map" for one of its maps (Jeff, 26 December 2026).
    ("map_id", "Map ID", "LONG", None, "map_id",
     "The Burn Severity Portal's number for this mapping of the fire, meaning this assessment of the fire by "
     "this program. A map ID has nothing to do with a map in ArcGIS Pro."),
    ("irwin_id", "IRWIN ID", "TEXT", 60, "irwinid", "The fire's identifier in the interagency IRWIN system, where it has one."),
    ("portal_url", "On the Burn Severity Portal", "TEXT", 200, None,
     "The Burn Severity Portal's interactive viewer for this program, where the fire's data bundle can be asked for."),
    ("raster", "Classified raster", "TEXT", 1000, None,
     "The classified raster or rasters this tool fetched for the fire, separated by semicolons; empty when none was asked for or none exists."),
]


# ---------------------------------------------------------------------------
#  talking to the services
# ---------------------------------------------------------------------------
_last = [0.0]                         # when the last answer ENDED (see _open)
# The run that is going on: how it looks for Cancel, how it warns, and the
# servers that have said in this run that requests are limited ({host: the
# error}). All None outside a run: _run sets them and run empties them.
_RUN = {"cancelled": None, "warn": None, "refused": None}


def limit_words(host, seconds=None):
    """What is said of a server that answers that requests are limited
    (429), with the time it asks for when it names one."""
    return ("The service at {} is limiting requests from this connection just now (error 429{}). It was not "
            "asked again. Wait {} and run the tool again.".format(
                host, "; it asks for {}".format(span(seconds)) if seconds else "",
                "that long" if seconds else "a few minutes"))


def _wait(seconds, host=""):
    """A wait before a request is made again. Outside a run it is one
    plain sleep. During a run a wait of more than ten seconds is said in a
    warning, and Cancel is looked at every second and ends the wait."""
    cancelled, warn = _RUN["cancelled"], _RUN["warn"]
    if cancelled is None:
        time.sleep(seconds)
        return
    if seconds > 10 and warn is not None:
        warn("The service at {} asked for {} before the next request. The tool waits that long and then asks "
             "again; Cancel ends the wait.".format(host, span(seconds)))
    left = float(seconds)
    while left > 0:
        if cancelled():
            raise Cancelled()
        time.sleep(min(1.0, left))
        left -= 1.0


def _open(url, data=None, timeout=180, headers=None):
    # The pause is counted from the END of the last answer, not from when it
    # was asked for: an answer that took longer than the pause was followed
    # by the next request with no pause at all (independent review,
    # 2026-12-25). _read stamps the time again when the body has been read.
    wait = PAUSE - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    try:
        resp = urllib.request.urlopen(req, timeout=timeout)
        _last[0] = time.time()
        return resp
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4000).decode("utf-8", "replace")
        except Exception:                                        # noqa: BLE001
            detail = ""
        _last[0] = time.time()
        raise FireError("The service returned an error ({}) for {}.".format(e.code, url.split("?")[0]),
                        e.code, detail, G.retry_after(e.headers))
    except (urllib.error.URLError, OSError) as e:
        _last[0] = time.time()
        raise FireError("The service at {} could not be reached ({}). Check the internet connection, or try "
                        "again in a few minutes.".format(urllib.parse.urlsplit(url).netloc, getattr(e, "reason", e)))


def _read(url, data=None, timeout=180, headers=None, tries=3):
    """The body and headers of a response. A request that failed for a
    reason that may pass (the network, a 5xx or 408) is repeated up to
    ``tries`` times, after 2 and then 5 seconds, or after the time the
    server asks for (Retry-After) when that is longer; when it asks for
    more than G.LONGEST_PAUSE the request is not repeated. Any other
    refusal is raised at once.

    A server that says requests are limited (429) is NOT asked again: it
    was asked three times within seven seconds, without a look at the time
    it named (independent review, 2026-12-25). During a run no further
    request goes to that server either: the refusal it gave is raised in
    the request's place."""
    host = urllib.parse.urlsplit(url).netloc
    refused = _RUN["refused"]
    if refused is not None and host in refused:
        raise refused[host]
    last = None
    for attempt in range(tries):
        try:
            resp = _open(url, data=data, timeout=timeout, headers=headers)
            try:
                return resp.read(), dict(resp.headers)
            finally:
                resp.close()
                _last[0] = time.time()
        except FireError as e:
            last = e
            if e.status == 429:
                limit = FireError(limit_words(host, e.retry_after), 429, e.detail, e.retry_after)
                if refused is not None:
                    refused[host] = limit
                raise limit
            if e.status is not None and 400 <= e.status < 500 and e.status != 408:
                raise
        except (http.client.HTTPException, OSError) as e:        # the answer broke off part way
            _last[0] = time.time()
            last = FireError("The service at {} stopped answering part way ({}). Try again in a few "
                             "minutes.".format(host, e))
        if attempt + 1 < tries:
            asked = last.retry_after or 0
            if asked > G.LONGEST_PAUSE:
                raise FireError("The service at {} is in trouble (error {}) and asks for {} before the next request, "
                                "which is longer than this tool waits. Run the tool again after that time.".format(
                                    host, last.status, span(asked)), last.status, last.detail, asked)
            _wait(max(2 + 3 * attempt, asked), host)
    raise last


def _quote(text):
    return str(text).replace("'", "''")


# TEXT A USER TYPED IS ONLY EVER TEXT. Jeff, 26 December 2026: "I can see no circumstance where search text
# from our tools should be used as commands." The catalog's filter is written in its server's own filter
# language, and typed text is kept from being read as part of that language in two ways.
# (1) It always stands between quotation marks with its own quotation marks doubled (_quote). That is the
#     whole rule of the language for a text value ("To include a single quote in the string use two
#     single-quotes", the ECQL reference of GeoServer, read that day), so the text cannot end its own
#     quotation and add words to the filter.
# (2) In the pattern of a name search the server reads % and _ as wildcards (seen in a reviewer's log:
#     M_SEUM found MUSEUM), and its reference names no way to write either as itself. So neither is sent as
#     typed, nor is a backslash, which many servers read as a sign of their own: each goes as "any one
#     character", by the tool's choice, and the fires that come back are checked HERE against the typed
#     text (name_matches). What is left are the fires whose name holds the text as it was typed.
# Until that day the two wildcards were the user's to use, and the help said so.
_PATTERN_SIGNS = "%_\\"


def name_words(name):
    """The names in a fire-name text: separated by semicolons."""
    return [w for w in re.split(r"\s*;\s*", str(name or "").strip()) if w]


def name_checked_here(name):
    """True when a typed name holds a character that the catalog would read as a sign of its own."""
    return any(c in w for w in name_words(name) for c in _PATTERN_SIGNS)


def name_matches(fire_name, name):
    """True when the fire's name holds one of the typed names as typed, capitals and small letters alike."""
    words = name_words(name)
    have = str(fire_name or "").casefold()
    return not words or any(w.casefold() in have for w in words)


def _pattern_text(word):
    """A typed name as the text that goes between the tool's own two % signs in the catalog's pattern."""
    if any(c in word for c in _PATTERN_SIGNS):
        if sum(1 for c in word if c not in _PATTERN_SIGNS and not c.isspace()) < 2:
            # "any one character" with nothing beside it would ask the catalog for every fire it has
            raise FireError("The fire name \"{}\" cannot be searched for. In a fire name the characters %, _ and "
                            "\\ are searched for as themselves and are not wildcards, and a name that holds "
                            "one of them needs at least two other characters. Leave the fire name empty to "
                            "list the fires of any name.".format(word))
    return _quote("".join("_" if c in _PATTERN_SIGNS else c for c in word))


def catalog_filter(program, name=None, year_from=None, year_to=None, box=None, fire_ids=None):
    """The CQL filter of a search of the catalog."""
    parts = ["map_prog='{}'".format(_quote(program))]
    if fire_ids:
        parts.append("event_id IN ({})".format(", ".join("'{}'".format(_quote(i)) for i in fire_ids)))
    words = name_words(name)
    if words:
        parts.append("(" + " OR ".join("incid_name ILIKE '%{}%'".format(_pattern_text(w)) for w in words) + ")")
    if year_from:
        parts.append("ig_date >= '{:04d}-01-01'".format(int(year_from)))
    if year_to:
        parts.append("ig_date <= '{:04d}-12-31'".format(int(year_to)))
    if box:
        parts.append("BBOX(geom,{:.6f},{:.6f},{:.6f},{:.6f},'EPSG:4326')".format(*box))
    return " AND ".join(parts)


def split_fire_ids(text):
    """(fire IDs, {fire ID: set of map IDs}) from the Fire IDs text. An
    entry is a fire's event identifier, which stands for every assessment of
    the fire, or an identifier, a colon and a map ID
    (AZ3525811164320190721:10016328), which stands for that one assessment.
    A fire named both ways has all its assessments.

    The entries are separated by semicolons, commas, spaces or line ends.
    Only semicolons and line ends were, so two IDs with a comma between
    them were read as ONE ID, which found nothing (independent review,
    2026-12-25); no fire ID or map ID holds a comma or a space."""
    ids, maps, whole = [], {}, set()
    text = re.sub(r"\s*:\s*", ":", str(text or ""))                # "AZ...: 10016328" is one entry
    for entry in (e.strip().strip("'\"") for e in re.split(r"[;,\s]+", text)):
        if not entry:
            continue
        event, sep, map_id = entry.partition(":")
        event, map_id = event.strip().upper(), map_id.strip()
        if not event:
            continue
        if event not in maps and event not in whole:
            ids.append(event)
        if sep and map_id:
            if not re.match(r"^\d+$", map_id):
                raise FireError("The fire ID entry \"{}\" could not be read. Give a fire ID, or a fire ID, a colon "
                                "and a map ID, such as AZ3525811164320190721:10016328.".format(entry))
            maps.setdefault(event, set()).add(int(map_id))
        else:
            whole.add(event)
            maps.setdefault(event, set())
    return ids, dict((e, m) for e, m in maps.items() if e not in whole and m)


def _id_batches(criteria):
    """The criteria of a search as one or more sets of criteria, none of
    which names more than IDS_PER_REQUEST fire IDs."""
    ids = list(dict.fromkeys(criteria.get("fire_ids") or []))
    if len(ids) <= IDS_PER_REQUEST:
        return [dict(criteria, fire_ids=ids or None)]
    return [dict(criteria, fire_ids=ids[k:k + IDS_PER_REQUEST]) for k in range(0, len(ids), IDS_PER_REQUEST)]


def _catalog_order(fire):
    """Oldest first, then in the catalog's own order: what sortBy=ig_date,id gives."""
    p = fire.get("properties") or {}
    tail = re.search(r"(\d+)$", str(p.get("id") if p.get("id") is not None else fire.get("id") or ""))
    return str(p.get("ig_date") or ""), int(tail.group(1)) if tail else 0


def count(program, **criteria):
    """How many fires of the program match."""
    if name_checked_here(criteria.get("name")):
        # the catalog's own count would take in fires whose name only resembles the typed text
        return len(search(program, with_geometry=False, **criteria))
    total = 0
    for batch in _id_batches(criteria):
        url = (GEOSERVER + "wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=" + CATALOG
               + "&resultType=hits&cql_filter=" + urllib.parse.quote(catalog_filter(program, **batch)))
        body, _h = _read(url)
        m = re.search(r'numberMatched="(\d+)"', body.decode("utf-8", "replace"))
        if not m:
            raise FireError("The fire catalog did not answer as expected.")
        total += int(m.group(1))
    return total


def search(program, cancelled=None, with_geometry=True, limit=None, **criteria):
    """The fires of the program that match, as GeoJSON features (WGS 84),
    oldest first. A long list of fire IDs is asked for in several
    requests."""
    batches = _id_batches(criteria)
    if len(batches) == 1:
        return _search(program, cancelled, with_geometry, limit, **batches[0])
    fires = []
    for batch in batches:
        fires.extend(_search(program, cancelled, with_geometry, None, **batch))
    fires.sort(key=_catalog_order)
    return fires[:limit] if limit else fires


def _search(program, cancelled=None, with_geometry=True, limit=None, **criteria):
    cql = catalog_filter(program, **criteria)
    name = criteria.get("name")
    checked = name_checked_here(name)             # the catalog read part of the name as "any one character"
    fires = []
    start = 0
    seen = set()                 # the catalog's own id of each fire: one that comes again is not kept twice
    counted = None               # how many fires the catalog says match, where its answer says so
    again = False
    props = "" if with_geometry else "&propertyName=" + ",".join(
        f[4] for f in FIELDS if f[4]) + ",nonstandard"
    while True:
        if cancelled is not None and cancelled():
            raise Cancelled()
        url = (GEOSERVER + "wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=" + CATALOG
               + "&outputFormat=application/json&srsName=EPSG:4326&sortBy=ig_date,id&count={}&startIndex={}".format(
                   PAGE, start) + props + "&cql_filter=" + urllib.parse.quote(cql))
        body, _h = _read(url, timeout=300)
        try:
            answer = json.loads(body.decode("utf-8", "replace"))
            page = answer.get("features") or []
        except (ValueError, AttributeError):
            raise FireError("The fire catalog did not answer as expected.")
        for key in ("numberMatched", "totalFeatures"):
            n = answer.get(key)
            if isinstance(n, int) and not isinstance(n, bool) and n >= 0:
                counted = n
                break
        got = len(page)
        fresh = []
        for f in page:
            fid = f.get("id") if isinstance(f, dict) else None
            if fid is not None:
                if fid in seen:
                    continue                                # the same fire on two pages
                seen.add(fid)
            fresh.append(f)
        page = fresh
        if checked:
            page = [f for f in page if name_matches((f.get("properties") or {}).get("incid_name"), name)]
        fires.extend(page)
        start += got
        if limit and len(fires) >= limit:
            break
        if got >= PAGE:
            again = False
            continue
        # A short answer is the last one, unless the catalog counted more fires than have come. Until
        # 2026-12-26 it was always taken for the last, and the count was never looked at (the pass of the
        # unchecked lines; entries 35 and 93 of the list of faults in other tools).
        if counted is None or start >= counted:
            break
        if got:
            again = False
            continue
        if again:
            raise FireError("The fire catalog sent {} of the {} fires that match and then no more, so the list "
                            "of fires is not whole. The tool stopped. Run it again in a few minutes.".format(
                                n0(start), n0(counted)))
        again = True                                        # an empty answer is asked for once more
    return fires[:limit] if limit else fires


def year_of(fire):
    d = (fire.get("properties") or {}).get("ig_date") or ""
    m = re.match(r"(\d{4})", str(d))
    return int(m.group(1)) if m else None


def _date(text):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(text or ""))
    if not m:
        return None
    try:
        return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def rings_of(fire):
    """[polygon][ring][(lon, lat)] of a catalog feature."""
    g = fire.get("geometry") or {}
    c = g.get("coordinates") or []
    if g.get("type") == "Polygon":
        c = [c]
    return [[[(float(p[0]), float(p[1])) for p in ring] for ring in poly] for poly in c]


def box_of(fire):
    xs = [p[0] for poly in rings_of(fire) for ring in poly for p in ring]
    ys = [p[1] for poly in rings_of(fire) for ring in poly for p in ring]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def copy_raster_in(src, final, tries=3):
    """Copy Raster of ``src`` to ``final``, replacing a raster of that name. Returns ``final``.

    Inside ArcGIS Pro this copy has stopped with "ERROR 160333: The table was not found" when the
    perimeter feature class of an earlier run, of the same name, was still a layer in the map (Jeff,
    2026-11-18). The rasters themselves were replaced without trouble in the next run, which differed
    only in the perimeters' name, so the error is not about the raster. It may therefore arrive after
    the raster has in fact been written: the raster is looked for before the copy is tried again, and
    a cleared workspace cache and a short wait come between tries. A copy that still will not go
    through raises a FireError that says what to do, in place of the bare geodatabase error.

    The copy is the raster AS IT IS. Copy Raster obeys the geoprocessing environments, so a project's
    Extent, Cell Size, Snap Raster or Output Coordinate System would clip, resample or reproject the
    cells here, and a lossy Compression would change their values, while the attribute table, the
    summary and the messages went on describing the original (independent review, 2026-12-25). Those
    environments are therefore set aside for this one call and are as they were after it."""
    import arcpy

    def there():
        try:
            return bool(arcpy.Exists(final)) and int(getattr(arcpy.Describe(final), "width", 0) or 0) > 0
        except Exception:                                        # noqa: BLE001
            return False

    last = None
    for attempt in range(max(1, tries)):
        gone = False
        try:
            if arcpy.Exists(final):
                arcpy.management.Delete(final)
            gone = not arcpy.Exists(final)
            with arcpy.EnvManager(extent=None, cellSize=None, snapRaster=None, outputCoordinateSystem=None,
                                  mask=None, compression="LZ77"):
                arcpy.management.CopyRaster(src, final)
            return final
        except Exception as e:                                   # noqa: BLE001
            last = e
            if gone and there():
                return final                                     # written: the error came from elsewhere
            try:
                arcpy.management.ClearWorkspaceCache()
            except Exception:                                    # noqa: BLE001
                pass
            time.sleep(1.5 * (attempt + 1))
    raise FireError("ArcGIS Pro would not write the raster {} ({}). This has happened when an output of an "
                    "earlier run, of the same name, was still in the map. Give the fire perimeters a new "
                    "name, or remove the earlier run's layers from the map, and run the tool again.".format(
                        os.path.basename(final), " ".join(str(last).split())[:300]))


def held_open(path):
    """True when Windows will not let the file ``path`` be replaced, which is what it answers while ArcGIS
    Pro or another program holds the file open. (Renaming a file to its own name changes nothing and is
    refused in that case.)"""
    try:
        os.rename(path, path)
        return False
    except OSError:
        return True


class _StillOpen(Exception):
    """A raster of an earlier run could not be replaced in its folder: a program holds it open."""


class _NotWritten(Exception):
    """A finished raster could not be copied into the user's folder (no room, no permission)."""


def put_in_folder(cut, final):
    """Puts the finished GeoTIFF ``cut`` in place as ``final`` in the user's folder, with the .aux.xml
    that holds its statistics and attribute table, replacing a raster of that name from an earlier run.

    The earlier raster is replaced only by a whole new one: the new file is first copied into the
    folder under another name and then put in the earlier one's place in a single step. Until that
    step nothing of the earlier run has been touched, so a run that fetches nothing, and a run whose
    copy fails, leave the earlier raster exactly as it was. (Before 2026-12-25 the raster was cut
    straight into the folder, and a run in which the image service failed deleted the earlier one.)
    Raises _StillOpen, with the earlier raster untouched, when Windows will not let the file be
    replaced, which is what it answers while ArcGIS Pro or another program has it open; and
    _NotWritten when the new file could not be copied into the folder at all."""
    import shutil

    temp = "{}.new{}".format(final, os.getpid())

    def drop():
        try:
            os.remove(temp)
        except OSError:
            pass

    try:
        shutil.copyfile(cut, temp)
    except OSError as e:
        drop()
        raise _NotWritten(str(e))
    try:
        os.replace(temp, final)
    except OSError as e:
        drop()
        raise _StillOpen(str(e))
    # what the earlier raster kept beside it describes the earlier cells: none of it may stay
    for suffix in (".aux.xml", ".vat.dbf", ".vat.cpg", ".ovr", ".xml"):
        try:
            if os.path.exists(final + suffix):
                os.remove(final + suffix)
        except OSError:
            pass
    try:
        if os.path.exists(cut + ".aux.xml"):
            shutil.copyfile(cut + ".aux.xml", final + ".aux.xml")
    except OSError:
        pass                              # name_classes then builds the table with the geoprocessing tools
    return final


def cut_note(cut):
    """The warning for text that was longer than its field and was cut, or None. ``cut`` is
    {field name: [how many values, the field's length]}."""
    if not cut:
        return None
    return "Some text was longer than its field holds and was cut to fit: {}.".format("; ".join(
        "{} in {} (the field holds {} characters)".format(
            "1 value" if n == 1 else "{} values".format(n0(n)), name, n0(length))
        for name, (n, length) in sorted(cut.items())))


def area_of(fire):
    """The area inside a catalog feature's perimeter, in square meters,
    on a sphere of the Earth's equal-area radius (good to a fraction of a
    percent, which is all the check of a raster's cover needs)."""
    r2 = 6371007.2 ** 2
    total = 0.0
    for poly in rings_of(fire):
        for k, ring in enumerate(poly):
            s = 0.0
            for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
                s += math.radians(x2 - x1) * (2.0 + math.sin(math.radians(y1)) + math.sin(math.radians(y2)))
            total += (1.0 if k == 0 else -1.0) * abs(s) * r2 / 2.0     # the first ring is the outline, the rest holes
    return total


PARTIAL = 0.5                       # a raster that covers less than this share of its fire is reported


# ---------------------------------------------------------------------------
#  the classified rasters
# ---------------------------------------------------------------------------
R_MERC = 6378137.0
E2_WGS84 = 0.00669437999014             # the square of the WGS 84 ellipsoid's first eccentricity


def merc(lon, lat):
    lat = max(-85.0, min(85.0, lat))
    return (math.radians(lon) * R_MERC,
            math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0)) * R_MERC)


def region_of(fire):
    """The MTBS mosaic a fire is in: CONUS, AK, HI or PR."""
    p = fire.get("properties") or {}
    try:
        lat, lon = float(p.get("burnbndlat")), float(p.get("burnbndlon"))
    except (TypeError, ValueError):
        b = box_of(fire)
        lat, lon = (b[1] + b[3]) / 2.0, (b[0] + b[2]) / 2.0
    if lat > 50.0:
        return "AK"
    if lon < -150.0 and lat < 30.0:
        return "HI"
    if lon > -70.0 and lat < 20.0:
        return "PR"
    return "CONUS"


def _snap(box_m, cell=30.0, pad=1):
    """A Web Mercator rectangle grown to whole cells of the services' grid."""
    x0 = math.floor(box_m[0] / cell) * cell - pad * cell
    y0 = math.floor(box_m[1] / cell) * cell - pad * cell
    x1 = math.ceil(box_m[2] / cell) * cell + pad * cell
    y1 = math.ceil(box_m[3] / cell) * cell + pad * cell
    return x0, y0, x1, y1


def _is_tiff(body):
    return body[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")


def _refusal(body):
    """What a service said in place of a raster, shortened. (The image
    services answer some failures with HTTP 200, the content type of a
    TIFF, and a message.)"""
    text = body[:600].decode("utf-8", "replace").strip()
    try:
        err = json.loads(body.decode("utf-8", "replace"))
        err = err.get("error") if isinstance(err, dict) else None
        if isinstance(err, dict):
            text = "{} (code {})".format(str(err.get("message") or "").strip() or "no reason given", err.get("code"))
    except ValueError:
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()
    return text[:300] or "nothing"


def fetch_classes(fire, how, tif, cell=30.0, attempt=0, box=None):
    """Saves the classified cells in the rectangle around a fire as a
    GeoTIFF (Web Mercator, the service's own grid). ``box`` is another
    rectangle to ask for, in longitude and latitude: the one that holds
    every perimeter of a fire the catalog lists more than once. False when the
    service has no raster for the fire's year; None when there is no
    such ``attempt``. MTBS has two sources: the U.S. Geological
    Survey's server (attempt 0), which lacks some years, and the Forest
    Service's image service of the same mosaics (attempt 1).

    A service that FAILS is not a service that has no raster: only the
    answers that mean "nothing here" return False (the map server's
    NoSuchCoverage and InvalidSubsetting; an image service answers such a
    request with an empty raster, which the caller finds). Any other
    refusal, and anything that is not a TIFF, raises FireError."""
    b = box if box is not None else box_of(fire)
    year = year_of(fire)
    if b is None or year is None:
        return False
    x0, y0 = merc(b[0], b[1])
    x1, y1 = merc(b[2], b[3])
    kind, service = how
    where = "beginyear <= {0} AND endyear >= {0}".format(year)
    sort = "zorder"
    if kind == "wcs" and attempt == 1:
        kind, service = "image", "USFS_EDW_MTBS_" + region_of(fire)
        where, sort = "year = {}".format(year), "year"
    elif attempt > 0:
        return None
    if kind == "wcs":
        x0, y0, x1, y1 = _snap((x0, y0, x1, y1), 30.0)
        url = (GEOSERVER + "wcs?service=WCS&version=2.0.1&request=GetCoverage&coverageId=mtbs__mtbs_{}_{}"
               "&format=image/geotiff&subset=X({:.1f},{:.1f})&subset=Y({:.1f},{:.1f})".format(
                   region_of(fire), year, x0, x1, y0, y1))
        try:
            body, h = _read(url, timeout=600)
        except FireError as e:
            if e.status == 404 and ("NoSuchCoverage" in e.detail or "InvalidSubsetting" in e.detail):
                return False                      # no mosaic for that region and year, or the fire is outside it
            raise
        if not _is_tiff(body):
            raise FireError("The U.S. Geological Survey's map server sent no raster. It answered: {}".format(
                _refusal(body)))
    else:
        x0, y0, x1, y1 = _snap((x0, y0, x1, y1), cell)
        w, hgt = int(round((x1 - x0) / cell)), int(round((y1 - y0) / cell))
        q = {"bbox": "{:.1f},{:.1f},{:.1f},{:.1f}".format(x0, y0, x1, y1), "bboxSR": 3857, "imageSR": 3857,
             "size": "{},{}".format(w, hgt), "format": "tiff", "pixelType": "U8", "noData": 0,
             "interpolation": "RSP_NearestNeighbor", "renderingRule": json.dumps({"rasterFunction": "None"}),
             "mosaicRule": json.dumps({"mosaicMethod": "esriMosaicAttribute", "sortField": sort, "where": where}),
             "f": "image"}
        body, h = _read(IMAGERY + service + "/ImageServer/exportImage?" + urllib.parse.urlencode(q), timeout=600)
        if not _is_tiff(body):
            raise FireError("The image service {} sent no raster for a request of {} by {} cells. It answered: "
                            "{}".format(service, n0(w), n0(hgt), _refusal(body)))
    with open(tif, "wb") as f:
        f.write(body)
    return True


def perimeter_cells(fire, width, height, gt):
    """True for the cells of a Web Mercator grid (``width`` by ``height``
    cells, geotransform ``gt``) that a fire's perimeter touches."""
    from osgeo import gdal, ogr, osr

    sr = osr.SpatialReference()
    sr.ImportFromEPSG(3857)
    # "MEM" is the driver's name from GDAL 3.11 on; "Memory", its older name, now brings a deprecation warning
    mem = (ogr.GetDriverByName("MEM") or ogr.GetDriverByName("Memory")).CreateDataSource("fire")
    lyr = mem.CreateLayer("p", sr, ogr.wkbMultiPolygon)
    multi = ogr.Geometry(ogr.wkbMultiPolygon)
    for poly in rings_of(fire):
        g = ogr.Geometry(ogr.wkbPolygon)
        for ring in poly:
            r = ogr.Geometry(ogr.wkbLinearRing)
            for lon, lat in ring:
                r.AddPoint_2D(*merc(lon, lat))
            r.CloseRings()
            g.AddGeometry(r)
        multi.AddGeometry(g)
    feat = ogr.Feature(lyr.GetLayerDefn())
    feat.SetGeometry(multi)
    lyr.CreateFeature(feat)
    mask_ds = gdal.GetDriverByName("MEM").Create("", width, height, 1, gdal.GDT_Byte)
    mask_ds.SetGeoTransform(gt)
    mask_ds.SetProjection(sr.ExportToWkt())
    gdal.RasterizeLayer(mask_ds, [1], lyr, burn_values=[1], options=["ALL_TOUCHED=TRUE"])
    return mask_ds.GetRasterBand(1).ReadAsArray() == 1


def cells_of(tif):
    """(the cells of a one-band raster as an array, its geotransform)."""
    from osgeo import gdal

    gdal.UseExceptions()
    ds = gdal.Open(tif)
    a = ds.GetRasterBand(1).ReadAsArray()
    gt = ds.GetGeoTransform()
    ds = None
    return a, gt


# ---------------------------------------------------------------------------
#  which rows are one fire, and what a fire's raster is named
# ---------------------------------------------------------------------------
def fire_key(fire, index):
    """What makes rows of the catalog one fire: its fire ID and year. A
    row without a fire ID is a fire of its own."""
    event = str((fire.get("properties") or {}).get("event_id") or "").strip().upper()
    return (event, year_of(fire)) if event else ("", index)


def fire_groups(program, fires):
    """([(key, [indexes of the fire's rows])] in the order of each fire's
    first row, the keys of the fires that share a name and a year with
    another fire of the list). The catalog lists a fire once for each
    assessment of it (Initial, Extended), so one fire can have several
    rows; two FIRES of one name and year are another thing, and both get
    their fire ID in the names of their rasters."""
    groups, where = [], {}
    for i, f in enumerate(fires):
        key = fire_key(f, i)
        if key not in where:
            where[key] = len(groups)
            groups.append((key, []))
        groups[where[key]][1].append(i)
    by_name = {}
    for key, rows in groups:
        f = fires[rows[0]]
        plain = raster_name(program, (f.get("properties") or {}).get("incid_name"), year_of(f), "x").lower()
        by_name.setdefault(plain, []).append(key)
    shared = set(k for keys in by_name.values() if len(keys) > 1 for k in keys)
    return groups, shared


def raster_name(program, fire_name, year, short, ids=(), most=60):
    """program_name_year_product, the name of a fire's raster; with
    ``ids`` (a fire ID, a map ID) program_name_year_ID_product. A plain
    name of up to ``most`` characters is as it always was. In a longer
    one, and in a name with IDs, only the fire's NAME is cut, to the room
    it has in the plain name: the year, the IDs and the product are never
    cut. (A longer plain name was cut at its END, so the rasters of a fire
    with a long name lost their product, or their year and product, and
    were told apart only by _2, _3: independent review, 2026-12-25.)"""
    ids = [re.sub(r"[^A-Za-z0-9]+", "", str(x)) for x in ids if x not in (None, "")]
    ids = [x for x in ids if x]
    tail = re.sub(r"[^A-Za-z0-9]+", "_", "{}_{}".format(year or "", short)).strip("_")
    if not ids:
        whole = safe_name("{}_{}_{}_{}".format(program, fire_name or "fire", year or "", short), 10 ** 6)
        if len(whole) <= most:
            return whole
        return "{}_{}".format(safe_name("{}_{}".format(program, fire_name or "fire"),
                                        max(len(str(program)) + 2, most - len(tail) - 1)), tail)
    head = safe_name("{}_{}".format(program, fire_name or "fire"), max(len(str(program)) + 2, most - len(tail) - 1))
    return re.sub(r"_+", "_", "_".join([head] + ([str(year)] if year else []) + ids + [
        re.sub(r"[^A-Za-z0-9]+", "_", str(short)).strip("_")])).strip("_")


def raster_path(ws, name, in_gdb):
    return os.path.join(ws, name if in_gdb else name + ".tif")


def raster_there(ws, name, in_gdb):
    path = raster_path(ws, name, in_gdb)
    if not in_gdb:
        return os.path.isfile(path)
    try:
        import arcpy

        return bool(arcpy.Exists(path))
    except Exception:                                            # noqa: BLE001
        return False


def fire_id_in(raster):
    """The fire ID a raster's metadata gives, in upper case: both burn
    severity tools write "(fire ID ...)" into the summary of every raster
    they make. "" when the metadata gives none or cannot be read."""
    try:
        import arcpy

        text = arcpy.metadata.Metadata(raster).summary or ""
    except Exception:                                            # noqa: BLE001
        return ""
    m = re.search(r"\(fire ID ([A-Za-z0-9_\-]+)", text)
    return m.group(1).upper() if m and m.group(1).lower() != "unknown" else ""


NAMED_SHARED = "shared"             # another fire of the run has the same name and year
NAMED_BEFORE = "before"             # the fire already had a raster under its ID in the workspace
NAMED_OTHER = "other"               # a raster of the plain name is there for another fire, or says no fire ID


def choose_raster_name(ws, in_gdb, program, fire_name, year, short, event, shared, used, extra=None):
    """(the name of a fire's raster, why it carries the fire ID or None).

    The plain name, program_name_year_product, is the name in the
    ordinary case. Two fires of one name and year had the same plain
    name, and the second was written as ..._2, which said nothing of
    which fire it was and, in a later run that found only that fire,
    replaced the OTHER fire's raster (independent review, 2026-12-25).
    The fire ID goes into the name (Jeff, 2026-12-25: "Fire ID.") when:
      - another fire of this run has the same name and year (``shared``):
        both get it;
      - the fire already has a raster under its ID name in the workspace:
        it goes on being used, so that a fire never ends with two;
      - a raster of the plain name is already there and its metadata
        gives another fire's ID, or none: that raster is left alone.
    ``extra`` is a map ID, for the later of two rasters of ONE fire.
    ``used`` holds the names this run has given, in lower case; a name
    that is still taken (a fire without an ID) is numbered as before."""
    event = re.sub(r"[^A-Za-z0-9]+", "", str(event or "")).upper()
    more = [extra] if extra not in (None, "") else []
    plain = raster_name(program, fire_name, year, short, more)
    why = None
    name = plain
    if event:
        with_id = raster_name(program, fire_name, year, short, [event] + more)
        if shared:
            why = NAMED_SHARED
        elif raster_there(ws, with_id, in_gdb):
            why = NAMED_BEFORE
        elif raster_there(ws, plain, in_gdb) and fire_id_in(raster_path(ws, plain, in_gdb)) != event:
            why = NAMED_OTHER
        if why:
            name = with_id
    base, k = name, 2
    while name.lower() in used:
        name = "{}_{}".format(base, k)
        k += 1
    used.add(name.lower())
    return name, why


def named_with_id_words(named, program, most=12):
    """What a run says of the rasters whose names carry the fire ID.
    ``named`` is [(raster name, why)]."""
    if not named:
        return None
    reasons = {NAMED_SHARED: "another fire of this run has the same name and year",
               NAMED_BEFORE: "the fire already had a raster under this name, which was replaced",
               NAMED_OTHER: "a raster of the plain name was already there, made for another fire or with no fire ID "
                            "in its metadata, and it was left as it was"}
    return ("{} named with the fire's ID, in the form {}_name_year_fireID_product, so that {} cannot be taken for "
            "another fire's: {}{}. The raster field of the perimeters holds the name that was used.".format(
                "1 raster was" if len(named) == 1 else "{} rasters were".format(n0(len(named))), program,
                "it" if len(named) == 1 else "they",
                "; ".join("{} ({})".format(n, reasons.get(w, w)) for n, w in named[:most]),
                " and {} more".format(n0(len(named) - most)) if len(named) > most else ""))


def fires_holding(program, fire, tif, cancelled=None, others=None):
    """(the other fires of the program and the fire's year whose perimeter
    holds EVERY classified cell of ``tif``, the raster cut for ``fire``;
    the catalog's fires that were looked at, to be given again as
    ``others`` for the fire's next raster).

    A raster that covers a small part of its fire may hold the cells of
    another fire: the image service holds one raster for a year, a mosaic
    of the year's fires, and this tool keeps the cells inside the fire's
    perimeter, so where two perimeters overlap it keeps the neighbour's
    cells (independent review, 2026-12-25: all 863 cells of BAER's
    Haywire 2022 lie inside Tunnel's perimeter and equal Tunnel's). It
    cannot be shown which fire a cell was classified for, and a fire can
    be in several pieces, so no cell is changed: the run names the other
    fire (Jeff, 2026-12-25: "Leave cells in, but warn user."). The
    catalog is asked ONCE for a fire, one page, for the fires of that
    year whose rectangles meet the fire's. Never raises: no fire is named
    when the catalog cannot be asked."""
    if others is None:
        others = []
        try:
            year = year_of(fire)
            b = box_of(fire)
            if year and b:
                me = fire_key(fire, -1)[0]
                seen = set()
                for o in search(program, cancelled=cancelled, limit=PAGE, year_from=year, year_to=year, box=b):
                    ev = fire_key(o, -1)[0]
                    if ev and ev != me and ev not in seen and rings_of(o):
                        seen.add(ev)
                        others.append(o)
        except Cancelled:
            raise
        except Exception:                                        # noqa: BLE001
            others = []
    holders = []
    try:
        a, gt = cells_of(tif)
        mine = a > 0
        if mine.any():
            for o in others:
                inside = perimeter_cells(o, a.shape[1], a.shape[0], gt)
                if not (mine & ~inside).any():
                    holders.append(o)
    except Exception:                                            # noqa: BLE001
        holders = []
    return holders, others


def fire_words(fire):
    """'the TUNNEL fire of 2022 (fire ID AZ...)'."""
    p = fire.get("properties") or {}
    return "the {} fire{} (fire ID {})".format(
        str(p.get("incid_name") or "").strip() or "unnamed",
        " of {}".format(year_of(fire)) if year_of(fire) else "", p.get("event_id") or "unknown")


ONE_RASTER = ("The image service holds one raster for a year, a mosaic of the year's fires, and this tool keeps the "
              "cells inside the fire's perimeter. The service does not say which fire a cell was classified for, nor, "
              "for a fire the catalog lists more than once (Initial and Extended), which assessment its cells show.")


def cut_to_fire(src_tif, fire, out_tif, classes, keep_outside=False):
    """Writes the cells of ``src_tif`` that lie inside the fire's
    perimeter as a compressed GeoTIFF with a color table. Returns
    {class value: square meters on the ground} for the cells kept, or
    None when no burned-area cell is there. The raster is in Web
    Mercator, whose cells are not their nominal size on the ground. On
    a sphere a cell at latitude phi would cover (cell size times cos
    phi) squared. On the WGS 84 ellipsoid, which is the ground, it covers
    that times (1 - e2) / (1 - e2 sin2 phi) squared: 0.26 percent less at
    33.5 N, 0.55 percent less in Hawaii, the same at 45 N (the sphere
    alone was used until 2026-11-23; ArcGIS's own geodesic area agrees
    with this formula to 0.01 percent). The areas are summed row by row
    with each row's own latitude."""
    import numpy as np
    from osgeo import gdal, ogr, osr

    gdal.UseExceptions()
    ds = gdal.Open(src_tif)
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray()
    gt = ds.GetGeoTransform()
    sr = osr.SpatialReference()
    sr.ImportFromEPSG(3857)
    if not keep_outside:
        inside = perimeter_cells(fire, ds.RasterXSize, ds.RasterYSize, gt)
        a = np.where(inside, a, 0).astype(np.uint8)
    else:
        a = a.astype(np.uint8)
    known = set(c["value"] for c in classes)
    a[~np.isin(a, list(known))] = 0
    values = np.unique(a[a > 0])
    if values.size == 0:
        return None
    y_center = gt[3] + (np.arange(ds.RasterYSize) + 0.5) * gt[5]
    lat = 2.0 * np.arctan(np.exp(y_center / R_MERC)) - np.pi / 2.0
    row_m2 = (abs(gt[1] * gt[5]) * np.cos(lat) ** 2                # ground area of one cell, by row
              * (1.0 - E2_WGS84) / (1.0 - E2_WGS84 * np.sin(lat) ** 2) ** 2)
    areas = {}
    for v in values.tolist():
        areas[int(v)] = float(((a == v).sum(axis=1) * row_m2).sum())
    out = gdal.GetDriverByName("GTiff").Create(out_tif, ds.RasterXSize, ds.RasterYSize, 1, gdal.GDT_Byte,
                                               options=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=IF_SAFER"])
    out.SetGeoTransform(gt)
    out.SetProjection(sr.ExportToWkt())
    ob = out.GetRasterBand(1)
    ob.SetNoDataValue(0)
    # NO color table: a Byte raster's color table has all 256 entries, so ArcGIS Pro would draw the
    # raster with Colormap symbology and list some 250 black boxes without names. The colors go into
    # the attribute table instead (name_classes), and Pro then draws Unique Values.
    ob.WriteArray(a)
    ob.FlushCache()
    out = None
    ds = None
    return areas


def drop_color_table(tif):
    """Rewrites a one-band GeoTIFF without its color table (and so as a
    plain gray band). A Byte raster's color table has all 256 entries, and
    ArcGIS Pro draws a raster that has one with Colormap symbology: a legend
    of some 250 black boxes without names. Without it, Pro draws Unique
    Values from the attribute table. Does nothing to a raster that has no
    color table. Never raises."""
    from osgeo import gdal

    try:
        gdal.UseExceptions()
        ds = gdal.Open(tif)
        band = ds.GetRasterBand(1)
        if band.GetColorTable() is None:
            ds = None
            return
        mem = gdal.GetDriverByName("MEM").Create("", ds.RasterXSize, ds.RasterYSize, 1, band.DataType)
        mem.SetGeoTransform(ds.GetGeoTransform())
        mem.SetProjection(ds.GetProjection())
        mb = mem.GetRasterBand(1)
        if band.GetNoDataValue() is not None:
            mb.SetNoDataValue(band.GetNoDataValue())
        mb.WriteArray(band.ReadAsArray())
        ds = None
        for old in (tif, tif + ".aux.xml"):
            if os.path.exists(old):
                os.remove(old)
        gdal.GetDriverByName("GTiff").CreateCopy(
            tif, mem, options=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=IF_SAFER"])
        mem = None
    except Exception:                                            # noqa: BLE001
        pass


def write_statistics(tif, also_nodata=None):
    """Computes a GeoTIFF's statistics and histogram from its own cells and
    stores them with it, so that Copy Raster carries them into the output
    and ArcGIS Pro never has to calculate them. (Pro's Calculate
    Statistics tool is slow on geodatabase rasters and has hung inside
    this toolbox.) ``also_nodata`` names a second value to leave out, and
    makes it the raster's declared "no data" value. Returns the
    statistics, or None for a raster with no values."""
    import numpy as np
    from osgeo import gdal

    gdal.UseExceptions()
    ds = gdal.Open(tif, gdal.GA_Update)
    band = ds.GetRasterBand(1)
    a = band.ReadAsArray()
    nodata = band.GetNoDataValue()
    valid = np.ones(a.shape, bool)
    if nodata is not None:
        valid &= a != nodata
    if also_nodata is not None:
        valid &= a != also_nodata
        band.SetNoDataValue(float(also_nodata))
    if a.dtype.kind == "f":
        valid &= np.isfinite(a) & (a > -1e30)
    vals = a[valid].astype("float64")
    stats = None
    if vals.size:
        mn, mx = float(vals.min()), float(vals.max())
        stats = {"min": mn, "max": mx, "mean": float(vals.mean()), "std": float(vals.std()), "count": int(vals.size)}
        band.SetStatistics(mn, mx, stats["mean"], stats["std"])
        if mx > mn:
            counts = np.histogram(vals, bins=256, range=(mn, mx))[0]
            band.SetDefaultHistogram(mn, mx, [int(c) for c in counts])
    band.FlushCache()
    ds = None
    return stats


def write_class_table(tif, classes, areas=None, cell_m2=None):
    """Writes a classified GeoTIFF's attribute table INTO THE FILE (GDAL
    keeps it in the .aux.xml beside it), before the raster is copied to
    where it is going: Copy Raster carries the table along, into a
    geodatabase as well. Building the table afterwards with the
    geoprocessing tools (Build Raster Attribute Table and seven Add Field
    calls for every raster) took several times longer than fetching the
    raster. The fields and their meaning are those of ``name_classes``,
    which checks the table once the raster is in place. A mask class's
    percent is -999 here (the file cannot hold "no value"). Returns True
    when the table was written. Never raises."""
    import numpy as np
    from osgeo import gdal

    try:
        gdal.UseExceptions()
        ds = gdal.Open(tif, gdal.GA_Update)
        band = ds.GetRasterBand(1)
        a = band.ReadAsArray()
        nodata = band.GetNoDataValue()
        valid = np.ones(a.shape, bool) if nodata is None else (a != nodata)
        vals, counts = np.unique(a[valid], return_counts=True)
        if vals.size == 0:
            band = None
            ds = None
            return False
        names = dict((int(c["value"]), c["name"]) for c in classes)
        masks = set(int(c["value"]) for c in classes if c.get("mask"))
        colors = dict((int(c["value"]), list(c.get("color") or [156, 156, 156])) for c in classes)

        def area_of(v, n):
            if areas is not None:
                return areas.get(v)
            return n * cell_m2 if cell_m2 else None

        rows = [(int(v), float(n)) for v, n in zip(vals.tolist(), counts.tolist())]
        total = sum((area_of(v, n) if (areas is not None or cell_m2) else n) or 0.0
                    for v, n in rows if v not in masks)
        rat = gdal.RasterAttributeTable()
        for nm, ft, fu in (("Value", gdal.GFT_Integer, gdal.GFU_MinMax), ("Count", gdal.GFT_Real, gdal.GFU_PixelCount),
                           ("Class_Name", gdal.GFT_String, gdal.GFU_Generic),
                           ("Hectares", gdal.GFT_Real, gdal.GFU_Generic), ("Acres", gdal.GFT_Real, gdal.GFU_Generic),
                           ("Percent", gdal.GFT_Real, gdal.GFU_Generic), ("Red", gdal.GFT_Integer, gdal.GFU_Generic),
                           ("Green", gdal.GFT_Integer, gdal.GFU_Generic), ("Blue", gdal.GFT_Integer, gdal.GFU_Generic)):
            rat.CreateColumn(nm, ft, fu)
        rat.SetRowCount(len(rows))
        for i, (v, n) in enumerate(rows):
            m2 = area_of(v, n)
            share = m2 if m2 is not None else n
            rgb = colors.get(v, [156, 156, 156])
            rat.SetValueAsInt(i, 0, v)
            rat.SetValueAsDouble(i, 1, n)
            rat.SetValueAsString(i, 2, names.get(v, str(v)))
            rat.SetValueAsDouble(i, 3, m2 / 10000.0 if m2 is not None else -999.0)
            rat.SetValueAsDouble(i, 4, m2 / 4046.8564224 if m2 is not None else -999.0)
            rat.SetValueAsDouble(i, 5, -999.0 if v in masks or not total else 100.0 * share / total)
            for k in range(3):
                rat.SetValueAsInt(i, 6 + k, int(rgb[k]))
        band.SetDefaultRAT(rat)
        band.FlushCache()
        band = None
        ds = None
        return True
    except Exception:                                            # noqa: BLE001
        return False


def _table_is_complete(raster, classes):
    """True when the raster already has the attribute table of
    ``write_class_table``, with a name for every value."""
    import arcpy

    try:
        have = set(f.name for f in arcpy.ListFields(raster))
        if not {"Value", "Class_Name", "Hectares", "Acres", "Percent", "Red", "Green", "Blue"} <= have:
            return False
        named = dict((int(v), n) for v, n in arcpy.da.SearchCursor(raster, ["Value", "Class_Name"]))
        return bool(named) and not [v for v, n in named.items() if not n or n == str(v)]
    except Exception:                                            # noqa: BLE001
        return False


def name_classes(raster, classes, messages=None, areas=None, cell_m2=None):
    """Gives a classified raster its attribute table: the NAME of each
    class (Class_Name), and its area in hectares and acres and its share
    of the fire in percent. ``areas`` is {value: square meters}; without
    it the area is the cell count times ``cell_m2``. Mask classes (cells
    the program could not assess) have an area and no percent, and are
    left out of the total the percentages are taken of. Also writes a
    layer file beside the raster with the program's colors.

    A raster that already carries the table (``write_class_table`` wrote
    it into the scratch GeoTIFF, and Copy Raster brought it along) is only
    checked and finished here, which is fast; the table is built with the
    geoprocessing tools only when it is missing."""
    import arcpy
    import mahalanobis as _mh

    try:
        if _table_is_complete(raster, classes):
            masks = [int(c["value"]) for c in classes if c.get("mask")]
            if masks and _mh.in_gdb_container(raster):
                # in a geodatabase a mask class has NO percent, not the file's -999
                try:
                    with arcpy.da.UpdateCursor(raster, ["Value", "Percent", "Hectares", "Acres"]) as cur:
                        for v, pct, ha, ac in cur:
                            if pct == -999.0 or ha == -999.0:
                                cur.updateRow([v, None if pct == -999.0 else pct,
                                               None if ha == -999.0 else ha, None if ac == -999.0 else ac])
                except Exception:                                # noqa: BLE001
                    pass                                         # -999 stays: still not a percentage
            return _mh.default_unique_value_lyrx(raster, classes, field="Class_Name", messages=messages)
        arcpy.management.BuildRasterAttributeTable(raster, "Overwrite")
        have = [f.name for f in arcpy.ListFields(raster)]
        for nm, kind, length in (("Class_Name", "TEXT", 60), ("Hectares", "DOUBLE", None),
                                 ("Acres", "DOUBLE", None), ("Percent", "DOUBLE", None),
                                 ("Red", "SHORT", None), ("Green", "SHORT", None), ("Blue", "SHORT", None)):
            if nm not in have:
                arcpy.management.AddField(raster, nm, kind, field_length=length)
        names = dict((int(c["value"]), c["name"]) for c in classes)
        masks = set(int(c["value"]) for c in classes if c.get("mask"))
        rows = [(int(v), float(n)) for v, n in arcpy.da.SearchCursor(raster, ["Value", "Count"])]

        def area_of(v, n):
            if areas is not None:
                return areas.get(v)
            return n * cell_m2 if cell_m2 else None

        total = sum((area_of(v, n) if (areas is not None or cell_m2) else n) or 0.0
                    for v, n in rows if v not in masks)
        # Red, Green and Blue are the fields ArcGIS Pro reads the colors of a raster's Unique Values
        # symbology from, when the raster has an attribute table and no color table
        colors = dict((int(c["value"]), list(c.get("color") or [156, 156, 156])) for c in classes)
        # a raster in a folder keeps its attribute table in a .dbf, which cannot hold "no value":
        # there a mask class's percent is -999
        empty = None if _mh.in_gdb_container(raster) else -999.0
        with arcpy.da.UpdateCursor(raster, ["Value", "Count", "Class_Name", "Hectares", "Acres", "Percent",
                                            "Red", "Green", "Blue"]) as cur:
            for row in cur:
                v, n = int(row[0]), row[1]
                m2 = area_of(v, float(n))
                share = (m2 if m2 is not None else float(n))
                rgb = colors.get(v, [156, 156, 156])
                cur.updateRow([v, n, names.get(v, str(v)),
                               m2 / 10000.0 if m2 is not None else empty,
                               m2 / 4046.8564224 if m2 is not None else empty,
                               empty if v in masks or not total else 100.0 * share / total,
                               int(rgb[0]), int(rgb[1]), int(rgb[2])])
        # read the table back: a raster must never leave this tool with numbers and no names
        named = dict((int(v), n) for v, n in arcpy.da.SearchCursor(raster, ["Value", "Class_Name"]))
        unnamed = [v for v, n in named.items() if not n or n == str(v)]
        if not named or unnamed:
            raise RuntimeError("no name for the values {}".format(unnamed or "in the table"))
        return _mh.default_unique_value_lyrx(raster, classes, field="Class_Name", messages=messages)
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            messages.addWarningMessage(
                "THE CLASS NAMES OF {} COULD NOT BE WRITTEN TO ITS ATTRIBUTE TABLE ({}). Its values mean: {}.".format(
                    raster, e, "; ".join("{} = {}".format(c["value"], c["name"]) for c in classes)))
        return None


def join_paths(paths, most):
    """Paths joined with "; ": as many whole paths as fit in ``most``
    characters. A path is never cut."""
    out = ""
    for path in paths:
        longer = path if not out else out + "; " + path
        if len(longer) > most:
            break
        out = longer
    return out


def safe_name(text, most=40):
    s = re.sub(r"[^A-Za-z0-9]+", "_", str(text or "")).strip("_")
    if not s or not s[0].isalpha():
        s = "fire_" + s
    return s[:most].rstrip("_")


# ---------------------------------------------------------------------------
#  asking the portal for data bundles
# ---------------------------------------------------------------------------
# The address is NEVER printed and never written into an output (Jeff, 2026-12-25: "Remove it."). The tool's
# parameter is a hidden string, which ArcGIS shows as dots and writes as asterisks into the geoprocessing
# history and the outputs' metadata; the messages say "the address you gave".
BAD_ADDRESS = ("The email address for the data bundles does not look like an email address (name@place.org). Type "
               "it again: the Geoprocessing pane shows the address as dots, so a slip cannot be seen there.")


def valid_email(text):
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", str(text or "").strip()))


def without_address(text, email):
    """``text``, the portal's own words, with the email address taken out
    of it. The address is never printed (see BAD_ADDRESS), and the portal's
    answer to a request it does not take may repeat it; that answer went
    into a warning as it came (found while the burn severity tools were
    read for the independent review's entry on secrets in messages,
    2026-12-25). The address is replaced in the forms it is known to take:
    as typed, in any case, and URL-encoded. If the place after the @ is
    still there after that, the address is there in a form this tool does
    not know, and the words are not shown at all."""
    out = str(text or "")
    e = str(email or "").strip()
    if not e or not out:
        return out
    for form in (e, urllib.parse.quote(e, safe=""), urllib.parse.quote_plus(e)):
        out = re.sub(re.escape(form), "the address you gave", out, flags=re.I)
    place = e.partition("@")[2]
    if place and place.lower() in out.lower():
        return "(its words are not shown here, because they repeat the address)"
    return out


def bundle_request(fires, products, projection):
    """The body the portal's own viewer sends for a bundle request."""
    ids = []
    bundles = []
    for f in fires:
        p = f.get("properties") or {}
        if p.get("map_id") is None:
            continue
        if p.get("nonstandard") in (True, "True", "true"):
            bundles.append(["{}/{}/{}.zip".format(str(p.get("map_prog") or "").lower(), year_of(f), p.get("event_id")),
                            p.get("map_id")])
        else:
            ids.append(p.get("map_id"))
    return {"download_type": "mapping_products", "mapping_bundles": bundles, "mapping_ids": ids,
            "mapping_products": list(products), "projection": projection, "mosaics": []}


def request_bundles(email, fires, products, projection="UTM"):
    """Asks the Burn Severity Portal to prepare the fires' data bundles
    and to email a download link to ``email``. Returns the portal's
    message. Nothing is downloaded: the bundles arrive by email."""
    if not valid_email(email):
        raise FireError(BAD_ADDRESS)
    if len(fires) > MAX_BUNDLE_FIRES:
        raise FireError("The portal takes at most {} fires in one bundle request, and {} were found. Narrow the "
                        "years, the area or the name.".format(n0(MAX_BUNDLE_FIRES), n0(len(fires))))
    body = bundle_request(fires, products, projection)
    if not body["mapping_ids"] and not body["mapping_bundles"]:
        raise FireError("None of the fires has a data bundle on the portal.")
    # The origin is 'External' at the request of the portal's web team (FS-MTBS to Jeff Jenness, 2 December
    # 2026: "To help us keep track of requests from your tool, please change the 'request_origin' field to
    # 'External'"). The portal's viewer sends 'viewer' here, written with these single quotes, and its
    # Direct Download page sends "website"; only the word is changed, the form is the viewer's.
    data = ("products=" + urllib.parse.quote(json.dumps(body)) + "&email=" + urllib.parse.quote(email.strip())
            + "&request_origin=" + REQUEST_ORIGIN).encode("utf-8")
    # No Referer is sent (Jeff, 27 December 2026: the request is to say what it is). Until then it named the
    # portal's viewer page as the page it came from, as the viewer's own request does. The request says what
    # it is by its User-Agent and by the origin above. TRIED by Jeff the same day, in ArcGIS Pro (build
    # 1.127.126.15): the portal accepted a request for the bundles of seven MTBS fires without the header,
    # and its e-mail brought one zip file with a folder for each of the seven.
    raw, _h = _read(QUEUE, data=data, timeout=120, tries=1,
                    headers={"Content-type": "application/x-www-form-urlencoded; charset=UTF-8"})
    text = raw.decode("utf-8", "replace")
    try:
        r = json.loads(text)
    except ValueError:
        raise FireError("The portal did not confirm the bundle request. It answered: {}".format(
            without_address(text[:300], email)))
    message = str(r.get("message") or "")
    if r.get("success") is True or "successfully" in message:
        return without_address(message, email) or "The request was accepted."
    raise FireError("The portal did not accept the bundle request: {}".format(
        without_address(message or text[:300], email)))


# ---------------------------------------------------------------------------
#  the run
# ---------------------------------------------------------------------------
def check_workspace(path):
    """None when classified rasters can be written to ``path`` (a folder
    or a file geodatabase), else the reason."""
    import mahalanobis as _mh

    p = str(path or "").strip().replace("/", "\\").rstrip("\\")
    if not p:
        return "Give a folder or a file geodatabase for the classified rasters."
    if _mh.is_memory_workspace(p):
        return "Rasters cannot be written to the memory workspace. Give a folder or a file geodatabase."
    # (a GeoPackage that IS there was said not to exist: it is a file, not a folder)
    refused = _mh.refused_output_place(p)
    if refused:
        return refused
    if not os.path.isdir(p):
        return "{} does not exist. Give an existing folder or file geodatabase.".format(p)
    if p.lower().endswith(".sde"):
        return "Give a folder or a file geodatabase, not an enterprise geodatabase."
    return None


def _work_folder(arcpy):
    """The folder, inside ArcGIS's scratch folder, in which this run cuts its rasters before one of them
    goes to the user's folder or geodatabase. ``run`` removes it however the run ends."""
    return os.path.join(arcpy.env.scratchFolder, "burn_cut_{}".format(os.getpid()))


def run(out_perimeters, **kwargs):
    """See ``_run``. Returns a dict: found, written, rasters (a list of
    paths), bundle_message."""
    import arcpy
    import shutil

    try:
        auto = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        auto = None
    try:
        if auto is not None:
            arcpy.env.autoCancelling = False
        return _run(out_perimeters, **kwargs)
    finally:
        _RUN.update(cancelled=None, warn=None, refused=None)
        # A failure inside GDAL leaves the rasters it had open in the frames of the traceback, and Windows
        # removes no file that is open: the working folder, which is named for this process, would stay in
        # the scratch folder for good. The frames are emptied first (as naip_imagery does; tracker entry 101).
        import gc
        import sys
        import traceback

        failed = sys.exc_info()[1]
        if failed is not None:
            try:
                traceback.clear_frames(failed.__traceback__)
            except Exception:                                    # noqa: BLE001
                pass
            gc.collect()
        try:
            shutil.rmtree(_work_folder(arcpy), ignore_errors=True)   # also after a failed or cancelled run
        except Exception:                                        # noqa: BLE001
            pass
        if auto is not None:
            try:
                arcpy.env.autoCancelling = auto
            except Exception:                                    # noqa: BLE001
                pass


def _run(out_perimeters, program="MTBS", fire_name=None, year_from=None, year_to=None, study_area=None,
         extent=None, fire_ids=None, products=None, raster_workspace=None, bundle_email=None,
         bundle_images=False, bundle_projection="UTM", messages=None, area_words=None):
    import arcpy
    import mahalanobis as _mh

    def say(text):
        if messages is not None:
            messages.addMessage(text)

    def warn(text):
        if messages is not None:
            messages.addWarningMessage(text)

    def step(percent, text):
        try:
            arcpy.SetProgressor("step", text, 0, 100, 1)
            arcpy.SetProgressorPosition(int(max(0, min(100, percent))))
        except Exception:                                        # noqa: BLE001
            pass

    def cancelled():
        try:
            return bool(arcpy.env.isCancelled)
        except Exception:                                        # noqa: BLE001
            return False

    # what the requests of this run go by (see _read and _wait); run empties it
    _RUN.update(cancelled=cancelled, warn=warn, refused={})
    program = str(program or "").upper()
    if program not in PROGRAMS:
        raise FireError("The program must be MTBS, RAVG or BAER.")
    info = PROGRAMS[program]
    why = G.check_output(out_perimeters)
    if why:
        raise FireError(why.replace("GBIF_occurrences", program + "_fires"))
    products = [p for p in (products or []) if p]
    for p in products:
        if p not in info["products"]:
            raise FireError("{} has no product named \"{}\". Its products: {}.".format(
                program, p, "; ".join(info["products"])))
    if products:
        why = check_workspace(raster_workspace)
        if why:
            raise FireError(why)
    if bundle_email and not valid_email(bundle_email):
        raise FireError(BAD_ADDRESS)
    this_year = datetime.date.today().year
    if year_from not in (None, "") and not (1984 <= int(year_from) <= this_year + 1):
        raise FireError("The first year must be between 1984 and this year.")
    if year_to not in (None, "") and int(year_to) < 1984:
        raise FireError("The last year must be 1984 or later.")
    year_from = int(year_from) if year_from not in (None, "") else None
    year_to = int(year_to) if year_to not in (None, "") else None
    if year_from and year_to and year_from > year_to:
        raise FireError("The first year is after the last year.")
    # A FIRST year later than this one (next year is accepted, above) cannot
    # bring a fire. It was asked for all the same, and the messages gave the
    # years the wrong way round, "2027 to 2026" (independent review,
    # 2026-12-25). The run now says so, asks nothing and writes an empty
    # output.
    late = bool(year_from and year_from > this_year)
    if late:
        warn("The first year, {0}, is later than this year, so no fire of it can be in the {1} catalog yet. The "
             "catalog is not asked, and the output is empty.".format(year_from, program))
        year_to = year_from
    # A last year later than this one is accepted (9999 is the easy way to say
    # "through the latest fires"): it is clamped, and the years that were not
    # available are named.
    if year_to and year_to > this_year and not late:
        warn("Fires were asked for through {0}, but {1} not in the {2} catalog yet. The request is made "
             "through {3}.".format(
                 year_to,
                 "the year {} is".format(this_year + 1) if year_to == this_year + 1
                 else "the years {} to {} are".format(this_year + 1, year_to),
                 program, this_year))
        year_to = this_year

    # ---- where ---------------------------------------------------------------
    polygons = None
    box = None
    boxes = [None]
    area_geoms = None
    if study_area is not None or extent is not None:
        try:
            polygons = G.study_area_polygons(study_area, extent)
        except G.GbifError as e:
            raise FireError(str(e))
        # The catalog is searched by rectangle. One rectangle around a study area that lies across 180
        # degrees of longitude runs from -180 to 180, the whole band of latitude round the world, so such
        # a study area is asked for as two rectangles, one on each side (independent review, 2026-12-25).
        import inaturalist_observations as _inat

        boxes = _inat.boxes_for(polygons)
        box = boxes[0]
        if extent is not None and polygons and area_words == "a rectangle":
            area_words = G.rectangle_words(polygons)     # with its numbers, for the messages and the metadata
        if extent is not None and G.wide_rectangle_words(extent):
            warn(G.wide_rectangle_words(extent))
        wgs = arcpy.SpatialReference(4326)
        area_geoms = [arcpy.Polygon(arcpy.Array([arcpy.Array([arcpy.Point(x, y) for x, y in ring]) for ring in poly]), wgs)
                      for poly in polygons]
    ids, only_maps = split_fire_ids(fire_ids) if fire_ids else (None, {})
    if not (fire_name and str(fire_name).strip()) and not ids and box is None and not (year_from or year_to):
        raise FireError("Give at least a fire name, a year, a study area or a fire ID. With none of them the "
                        "request is every fire {} has mapped.".format(program))

    say("{} ({}), a program of the {}. It maps fires in the United States and its territories only.".format(
        program, info["name"], info["agency"]))
    criteria = dict(name=fire_name, year_from=year_from, year_to=year_to, fire_ids=ids)
    step(1, "Searching the fire catalog...")
    fires = []
    if not late:
        got = set()
        for b in boxes:
            for f in search(program, cancelled=cancelled, box=b, **criteria):
                fid = str(f.get("id") or id(f))
                if fid not in got:                               # a fire on both sides of 180 degrees comes twice
                    got.add(fid)
                    fires.append(f)
        if len(boxes) > 1:
            fires.sort(key=_catalog_order)
            say("The study area lies across 180 degrees of longitude, so the catalog was asked for the fires of "
                "its two parts: {}.".format(" and ".join(
                    "longitude {} to {}".format(G._num(b[0]), G._num(b[2])) for b in boxes)))
    # The catalog lists some assessments two or three times, in rows that differ only in the comment
    # (seen for two RAVG fires, 2026-12-25). Each would be written, fetched and counted in the acres that
    # many times, so one row of each is kept, the catalog's first, as the window's list does (FireRow.Key).
    seen, once = set(), []
    for f in fires:
        fp = f.get("properties") or {}
        key = (str(fp.get("event_id") or "").upper(), str(fp.get("map_id") or ""), str(fp.get("asmt_type") or ""),
               str(fp.get("ig_date") or ""))
        if key[0] and key[1] not in ("", "0", "None") and key in seen:
            continue
        seen.add(key)
        once.append(f)
    repeats = len(fires) - len(once)
    fires = once
    where_words = area_words or ("the study area" if study_area is not None else "the rectangle" if box else None)
    if area_geoms:
        # the catalog searches by rectangle: keep the fires whose perimeter touches the study area itself
        kept = []
        wgs = arcpy.SpatialReference(4326)
        for f in fires:
            touches = False
            for poly in rings_of(f):
                try:
                    g = arcpy.Polygon(arcpy.Array([arcpy.Array([arcpy.Point(x, y) for x, y in ring]) for ring in poly]), wgs)
                    if any(not g.disjoint(a) for a in area_geoms):
                        touches = True
                        break
                except Exception:                                # noqa: BLE001
                    touches = True
                    break
            if touches:
                kept.append(f)
        fires = kept
    # A fire ID that brought no fire was passed over in silence, and the count of fires was followed by the
    # whole list of IDs (independent review, 2026-12-25).
    no_fire = []
    if ids and not late:
        have = set(str((f.get("properties") or {}).get("event_id") or "").upper() for f in fires)
        no_fire = [i for i in ids if i not in have]
        others = [w for w in ("the name" if fire_name and str(fire_name).strip() else None,
                              "the years" if (year_from or year_to) else None,
                              "the study area" if box is not None else None) if w]
        if no_fire:
            warn("{} brought no {} fire: {}{}. Check {} for a slip. The list is of the fires {} has mapped, so a "
                 "fire that only another program mapped is not in it{}.".format(
                     "1 of the fire IDs" if len(no_fire) == 1 and len(ids) > 1
                     else "The fire ID" if len(ids) == 1
                     else "{} of the {} fire IDs".format(n0(len(no_fire)), n0(len(ids))),
                     program, ", ".join(no_fire[:20]),
                     " and {} more".format(n0(len(no_fire) - 20)) if len(no_fire) > 20 else "",
                     "it" if len(no_fire) == 1 else "them", program,
                     "; and a fire must also match {} given with the IDs".format(
                         " and ".join([", ".join(others[:-1])] + others[-1:]) if len(others) > 1 else others[0])
                     if others else ""))
    left_out = 0
    if only_maps:
        # an entry "fire ID:map ID" asks for that one assessment of the fire, not for all of them
        kept, found_maps = [], set()
        for f in fires:
            p = f.get("properties") or {}
            event = str(p.get("event_id") or "").upper()
            try:
                map_id = int(p.get("map_id"))
            except (TypeError, ValueError):
                map_id = None
            if event not in only_maps or map_id in only_maps[event]:
                kept.append(f)
                found_maps.add((event, map_id))
            else:
                left_out += 1
        fires = kept
        absent = ["{}:{}".format(e, m) for e in sorted(only_maps) for m in sorted(only_maps[e])
                  if (e, m) not in found_maps]
        if absent:
            warn("The {} catalog has no assessment for {}: {}.".format(
                program, "this entry" if len(absent) == 1 else "these entries", ", ".join(absent[:20])
                + (" and {} more".format(n0(len(absent) - 20)) if len(absent) > 20 else "")))
    chosen = "; ".join(x for x in (
        "name contains \"{}\"".format(fire_name) if fire_name and str(fire_name).strip() else None,
        "fire IDs {}".format(", ".join(ids)) if ids else None,
        ("{}".format(year_from) if year_from == year_to else "{} to {}".format(year_from or "the start", year_to or "now"))
        if (year_from or year_to) else None,
        "perimeters that touch {}".format(where_words) if where_words else None) if x)
    say("{} {} {} ({}).".format(n0(len(fires)), program, "fire matches" if len(fires) == 1 else "fires match", chosen))
    if repeats:
        say("The {} catalog lists {} more than once ({}), in rows that differ at most in the comment. Each "
            "is written once, from the first of its rows.".format(
                program, "1 of these assessments" if repeats == 1 else "some of these assessments",
                "1 repeated row was left out" if repeats == 1 else "{} repeated rows were left out".format(n0(repeats))))
    if left_out:
        # A fire asked for by ONE of its assessments still gets the image service's one raster, and the run
        # said so only when two rows of the fire were in it (Jeff's run of the Prisoner Lake fire of 2012,
        # Initial alone, 26 December 2026: the raster's metadata said it, the messages did not).
        say("{} of these fires {} left out: the fire IDs name particular assessments (a fire ID, a colon "
            "and a map ID), and only those were asked for.{}".format(
                "1 other assessment" if left_out == 1 else "{} other assessments".format(n0(left_out)),
                "was" if left_out == 1 else "were",
                " The perimeters are those of the assessments asked for. The classified rasters come from the "
                "image service, which holds one raster for a fire's year, a mosaic of the year's fires, and "
                "does not say which assessment its cells show. The data bundle of an assessment holds that "
                "assessment's own rasters." if products and fires else ""))
    if area_geoms and fires:
        say("The study area only selects the fires. Each fire that touches it is written whole, with the parts "
            "of it that lie outside the study area; nothing is clipped.")
    if not fires and ids and not late:
        # (the advice about the size of fires said nothing of a mistyped ID)
        warn("No {} fire matches, so the output is empty. The request named {}, and {} brought no fire: see the "
             "warning before this one.".format(
                 program, "a fire ID" if len(ids) == 1 else "fire IDs", "it" if len(ids) == 1 else "none of them"))
    elif not fires and not late:
        warn("No {} fire matches, so the output is empty. MTBS maps fires of at least 1,000 acres in the West "
             "and 500 acres in the East; RAVG and BAER map far fewer fires. Try a shorter part of the name, "
             "more years or a larger area.".format(program))

    # ---- the data bundles: asked for FIRST -----------------------------------
    # The portal takes a minute or more to prepare the bundles, so the request goes out before anything
    # is fetched: the portal works while this tool does. A request that fails is a warning, not the end
    # of the run: the perimeters and the rasters are still worth having.
    bundle_message = ""
    if bundle_email and fires:
        wanted = list(info["bundle_products"]) + (BUNDLE_IMAGES if bundle_images else [])
        step(3, "Asking the Burn Severity Portal for the data bundles...")
        try:
            bundle_message = request_bundles(bundle_email, fires, wanted, bundle_projection or "UTM") or "requested"
            say("The request for the data {} of {} {} was sent to the Burn Severity Portal at {}, and the portal "
                "accepted it. The portal is preparing {} now, while this tool goes on, and will send an email "
                "with a link to the address you gave.".format(
                    "bundle" if len(fires) == 1 else "bundles", n0(len(fires)),
                    "fire" if len(fires) == 1 else "fires", datetime.datetime.now().strftime("%H:%M:%S"),
                    "it" if len(fires) == 1 else "them"))
        except FireError as e:
            warn("THE REQUEST FOR THE DATA BUNDLES WAS NOT MADE: {} The rest of the run goes on; run the tool "
                 "again with the email address to ask once more.".format(e))
    elif bundle_email:
        say("No bundle was requested, because no fire matched.")

    # ---- the classified rasters --------------------------------------------
    rasters = {}                                   # index of the fire -> [paths]
    all_rasters = []
    if products and fires:
        # ONE request for a fire, a year and a product. The catalog lists a fire once for each assessment
        # of it (Initial, Extended), and a request can name only a rectangle and a year, so every row of
        # the fire was sent the same cells and wrote them twice (independent review, 2026-12-25:
        # RAVG_RAMSEY_2012_cbi4 and ..._cbi4_2 differed in 0 of 8,902 cells). The service is now asked
        # once, for the rectangle that holds every one of the fire's perimeters; each row keeps the cells
        # inside its own perimeter; rows whose cells are the same name ONE raster.
        groups, shared_names = fire_groups(program, fires)
        todo = len(groups) * len(products)
        if todo > MANY_RASTERS:
            warn("{} classified rasters will be fetched, one request each, which will take about {}. The tool "
                 "can be cancelled at any time.".format(n0(todo), span(todo * 4.0)))
        ws = str(raster_workspace).strip().replace("/", "\\").rstrip("\\")
        in_gdb = _mh.is_gdb_workspace(ws)
        scratch = arcpy.env.scratchFolder
        # Every raster is cut in a folder of this run's own, inside the scratch folder, and reaches the
        # user's folder or geodatabase only when it is whole (see put_in_folder).
        work = _work_folder(arcpy)
        os.makedirs(work, exist_ok=True)

        def drop(path):
            for old in (path, path + ".vat.dbf", path + ".aux.xml", path + ".ovr"):
                try:
                    if os.path.exists(old):
                        os.remove(old)
                except OSError:
                    pass

        used = set()
        missing = []
        partial = []
        failed = []
        still_open = []
        with_id = []                               # (raster name, why its name carries the fire ID)
        several = []                               # the fires this run has more than one row of
        one_for_all = 0                            # rasters that more than one row names
        own_cut = []                               # the later rasters of one fire, named with their map ID
        why_failed = ""
        in_a_row = 0
        limited = False                            # every source of a raster has said that requests are limited
        done = 0
        today = datetime.date.today().strftime("%Y-%m-%d")
        for key, idxs in groups:
            if in_a_row >= MAX_FAILS or limited:
                break
            f = fires[idxs[0]]
            p = f["properties"]
            boxes = [b for b in (box_of(fires[i]) for i in idxs) if b]
            box = ((min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                    max(b[3] for b in boxes)) if boxes else None)
            if len(idxs) > 1:
                several.append("{} {} ({} assessments)".format(p.get("incid_name"), year_of(f), n0(len(idxs))))
            others = None                              # the catalog's other fires near this one: asked for once
            for label in products:
                if cancelled():
                    raise Cancelled()
                if in_a_row >= MAX_FAILS or limited:
                    break
                short, classes, how = info["products"][label]
                done += 1
                step(5 + 80.0 * done / todo, "Fetching {} of {}: {} {}".format(
                    n0(done), n0(todo), p.get("incid_name") or p.get("event_id"), year_of(f)))
                entry = "{} {} ({})".format(p.get("incid_name"), year_of(f), short)
                raw = os.path.join(scratch, "fire_raw_{}.tif".format(os.getpid()))
                cuts = []                              # (row, scratch file, areas) from the source that answered
                trouble = None
                try:
                    for attempt in (0, 1):
                        try:
                            got = fetch_classes(f, how, raw, attempt=attempt, box=box)
                        except FireError as e:
                            trouble = e                   # this source failed: the other one may still answer
                            continue
                        if got is None:
                            break
                        if not got:
                            continue
                        for _i, part, _a in cuts:
                            drop(part)
                        cuts = []
                        try:
                            for i in idxs:
                                part = os.path.join(work, "cut_{}_{}.tif".format(os.getpid(), i))
                                drop(part)
                                cuts.append((i, part, cut_to_fire(raw, fires[i], part, classes)))
                        except Exception as e:                   # noqa: BLE001  (a raster that broke off part way)
                            trouble = FireError("The raster the service sent could not be read ({}).".format(e))
                            for i in idxs:
                                drop(os.path.join(work, "cut_{}_{}.tif".format(os.getpid(), i)))
                            cuts = []
                            continue
                        if any(a is not None for _i, _c, a in cuts):
                            break
                finally:
                    try:
                        os.remove(raw)
                    except OSError:
                        pass
                for i, part, areas in cuts:
                    if areas is None:
                        drop(part)                     # this run's own scratch files, nothing else
                kept = [c for c in cuts if c[2] is not None]
                if not kept:
                    # a service that failed is not a service that has no raster: the two are reported apart
                    if trouble is not None:
                        failed.append(entry)
                        why_failed = str(trouble)
                        in_a_row += 1
                        # A service that says requests are limited is not asked again in this run (_read).
                        # When every source of this product has said so, the rasters that are left could
                        # only fail without a request: the run stops asking and says how many are left.
                        hosts = [urllib.parse.urlsplit(u).netloc
                                 for u in ([GEOSERVER, IMAGERY] if how[0] == "wcs" else [IMAGERY])]
                        if all(h in _RUN["refused"] for h in hosts):
                            limited = True
                    else:
                        missing.append(entry)
                        in_a_row = 0
                    continue
                in_a_row = 0
                for i, _part, areas in cuts:
                    if areas is None:                  # this assessment's perimeter holds none of the cells
                        missing.append("{} {} ({}; the assessment with map ID {})".format(
                            p.get("incid_name"), year_of(f), short, fires[i]["properties"].get("map_id")))
                # the rows whose perimeters keep the same cells have ONE raster
                outs = []                              # [cells, scratch file, areas, [rows]]
                for i, part, areas in kept:
                    cells = cells_of(part)[0]
                    same = next((o for o in outs if o[0].shape == cells.shape and bool((o[0] == cells).all())), None)
                    if same is not None:
                        same[3].append(i)
                        drop(part)
                    else:
                        outs.append([cells, part, areas, [i]])
                for n, (_cells, part, areas, rows_) in enumerate(outs):
                    fi = fires[rows_[0]]
                    pi = fi["properties"]
                    name, why = choose_raster_name(ws, in_gdb, program, pi.get("incid_name"), year_of(fi), short,
                                                   key[0], key in shared_names, used,
                                                   extra=pi.get("map_id") if n else None)
                    cut = os.path.join(work, name + ".tif")
                    drop(cut)
                    os.replace(part, cut)
                    write_statistics(cut)
                    write_class_table(cut, classes, areas=areas)     # Copy Raster carries the table along
                    whole = area_of(fi)
                    have = sum(areas.values())
                    small = None
                    notes = []
                    if whole > 0 and have < PARTIAL * whole:
                        share = "{} of {} hectares, {}".format(
                            n0(round(have / 10000.0)), n0(round(whole / 10000.0)),
                            "less than 1 percent" if have < 0.01 * whole
                            else "{} percent".format(int(round(100.0 * have / whole))))
                        holders, others = fires_holding(program, fi, cut, cancelled, others)
                        inside = ("every cell inside the perimeter of {}".format(
                            " and of ".join(fire_words(o) for o in holders[:3])) if holders else "")
                        small = "{} {} ({}): {}{}".format(pi.get("incid_name"), year_of(fi), short, share,
                                                          ", " + inside if inside else "")
                        notes.append(
                            "This raster covers only a small part of its fire ({}): the image service holds "
                            "classified cells for that part of the fire only, and the percentages are of that "
                            "part alone.{}".format(
                                share, " Every one of its cells lies inside the perimeter of {}, so these may be "
                                       "the cells of that fire. No cell was changed or left out.".format(
                                           " and of ".join(fire_words(o) for o in holders[:3])) if holders else ""))
                    if len(rows_) > 1:
                        notes.append(
                            "The catalog lists this fire more than once, and the perimeters of {} of its assessments "
                            "(map IDs {}) keep the same cells, so the rows of those assessments name this one "
                            "raster.".format(n0(len(rows_)), ", ".join(
                                str(fires[i]["properties"].get("map_id")) for i in rows_)))
                    elif len(outs) > 1:
                        notes.append(
                            "The catalog lists this fire more than once. This raster holds the cells inside the "
                            "perimeter of the assessment with map ID {}.".format(pi.get("map_id")))
                    replaced = True
                    try:
                        final = raster_path(ws, name, in_gdb)
                        if in_gdb:
                            copy_raster_in(cut, final)
                        else:
                            try:
                                put_in_folder(cut, final)
                            except _StillOpen:
                                # the earlier run's raster stays exactly as it was, and the run goes on
                                replaced = False
                                still_open.append(os.path.basename(final))
                            except _NotWritten as e:
                                failed.append("{} {} ({})".format(pi.get("incid_name"), year_of(fi), short))
                                why_failed = "The raster could not be written to {} ({}).".format(ws, e)
                                continue
                    finally:
                        drop(cut)
                    if replaced:
                        name_classes(final, classes, messages, areas=areas)
                        stamp_raster(final, program, label, fi, today, notes)
                        all_rasters.append(final)
                        if small:
                            partial.append(small)
                        if why:
                            with_id.append((os.path.basename(final), why))
                        if len(rows_) > 1:
                            one_for_all += 1
                        if n:
                            own_cut.append(os.path.basename(final))
                    for i in rows_:
                        rasters.setdefault(i, []).append(final)
        say("Fetched {} classified {} into {}.".format(
            n0(len(all_rasters)), "raster" if len(all_rasters) == 1 else "rasters", ws))
        if several:
            say("{} in the catalog more than once, a row for each assessment (Initial and Extended, for example): "
                "{}{}. The image service was asked ONCE for each such fire and product, because it holds one "
                "raster for a fire's year, a mosaic of the year's fires, and does not say which assessment its "
                "cells show.{}{} A fire's data bundle may hold each assessment's own raster.".format(
                    "1 of these fires is" if len(several) == 1 else "{} of these fires are".format(n0(len(several))),
                    "; ".join(several[:12]),
                    " and {} more".format(n0(len(several) - 12)) if len(several) > 12 else "",
                    " Where the perimeters of a fire's assessments keep the same cells, their rows of the "
                    "perimeters name the one raster ({}).".format(
                        "1 raster" if one_for_all == 1 else "{} rasters".format(n0(one_for_all)))
                    if one_for_all else "",
                    " Where they keep different cells, each row has its own raster, cut by its own perimeter, "
                    "and the later one has its map ID in its name: {}{}.".format(
                        "; ".join(own_cut[:12]),
                        " and {} more".format(n0(len(own_cut) - 12)) if len(own_cut) > 12 else "")
                    if own_cut else ""))
        if named_with_id_words(with_id, program):
            say(named_with_id_words(with_id, program))
        if still_open:
            warn("{} of an earlier run could not be replaced, most likely because {} open in ArcGIS Pro or in "
                 "another program: {}{}. {} left exactly as {}, and the perimeters name {}. To replace {}, remove "
                 "{} from the map (or close the other program) and run the tool again.".format(
                     "1 raster" if len(still_open) == 1 else "{} rasters".format(n0(len(still_open))),
                     "it is" if len(still_open) == 1 else "they are",
                     "; ".join(still_open[:12]),
                     " and {} more".format(n0(len(still_open) - 12)) if len(still_open) > 12 else "",
                     "It was" if len(still_open) == 1 else "They were",
                     "it was" if len(still_open) == 1 else "they were",
                     "it" if len(still_open) == 1 else "them",
                     "it" if len(still_open) == 1 else "them",
                     "it" if len(still_open) == 1 else "them"))
        if failed:
            not_asked = todo - done if (in_a_row >= MAX_FAILS or limited) else 0
            warn("{} COULD NOT BE FETCHED, because the image service failed or refused the request: {}{}. The "
                 "last reason given: {} This is not the same as a fire that has no raster: run the tool again "
                 "later for {}.{}".format(
                     "1 raster" if len(failed) == 1 else "{} rasters".format(n0(len(failed))),
                     "; ".join(failed[:12]),
                     " and {} more".format(n0(len(failed) - 12)) if len(failed) > 12 else "",
                     why_failed, "this fire" if len(failed) == 1 else "these fires",
                     " The service said that requests are limited, so the tool stopped asking, and {} more {} "
                     "not asked for.".format(n0(not_asked), "raster was" if not_asked == 1 else "rasters were")
                     if not_asked and limited else
                     " After {} requests in a row had failed the tool stopped asking, so {} more {} not "
                     "asked for.".format(MAX_FAILS, n0(not_asked), "raster was" if not_asked == 1 else "rasters were")
                     if not_asked else ""))
        if partial:
            named = any("every cell inside the perimeter of" in x for x in partial)
            warn("{} only a small part of {} fire: {}{}. The image service holds classified cells for that part of "
                 "the fire only, so {} not cover the whole fire, and {} percentages are of the part with "
                 "classified cells alone.{} The fire's data bundle may hold a complete raster, or none.".format(
                     "1 of the rasters covers" if len(partial) == 1
                     else "{} of the rasters cover".format(n0(len(partial))),
                     "its" if len(partial) == 1 else "their",
                     "; ".join(partial[:12]),
                     " and {} more".format(n0(len(partial) - 12)) if len(partial) > 12 else "",
                     "the raster does" if len(partial) == 1 else "these rasters do",
                     "its" if len(partial) == 1 else "their",
                     " Where every cell of a raster lies inside another fire's perimeter, as said above, they may "
                     "be the cells of that fire: the image service holds one raster for a year, a mosaic of the "
                     "year's fires, and does not say which fire a cell was classified for, so cells where two "
                     "perimeters of one year overlap cannot be given to one fire. No cell was changed or left "
                     "out." if named else ""))
        if missing:
            fires_missing = len({m.rsplit(" (", 1)[0] for m in missing})   # one entry for each raster
            warn("The image services hold no classified raster for {} of the fires{}: {}{}. {} {}".format(
                     n0(fires_missing),
                     "" if len(missing) == fires_missing else " ({} rasters)".format(n0(len(missing))),
                     "; ".join(missing[:12]),
                     " and {} more".format(n0(len(missing) - 12)) if len(missing) > 12 else "",
                     "The services carry MTBS's yearly national mosaics, and a fire mapped after its year's "
                     "mosaic was made is not in it yet." if program == "MTBS"
                     else "The image service carries RAVG's yearly mosaics for 2012 to 2023 only."
                     if program == "RAVG"
                     else "The image service carries the soil burn severity the Forest Service has published, "
                          "from 2017, and not for every fire.",
                     "A fire's data bundle may have what the service lacks, and it is the only other source, but "
                     "it does not always hold a soil burn severity raster: for some fires none was published, "
                     "and the bundles of fires before 2017 are in an older form with the first classification (BARC) "
                     "and no soil burn severity. The Burn Severity Portal sends bundles by email" + (
                         ", and this run has asked it for them." if bundle_message
                         else ": give an email address to this tool to ask for them.") if program == "BAER"
                     else "Such a fire has its rasters only in its data bundle, which " + (
                         "this run has asked the Burn Severity Portal to send by email." if bundle_message
                         else "the Burn Severity Portal sends by email: give an email address to this tool to "
                              "ask for it.")))
        if all_rasters:
            say("These rasters are the image services' copies of {}'s national mosaics, in the Web Mercator "
                "coordinate system with cells of 30 map units, cut to each fire's perimeter. They are right "
                "for looking and for overlay. A cell is not 30 meters on the ground (Web Mercator stretches "
                "distance with latitude), so do not count cells to measure area: use a tool that measures "
                "true area, or the fire's data bundle, which holds the original cells. Each raster's "
                "attribute table gives the true area of each class in its Hectares and Acres fields, and "
                "its share of the fire in Percent.".format(program))

    # ---- the perimeters ------------------------------------------------------
    step(88, "Writing the perimeters...")
    gdb, fc_name = os.path.split(out_perimeters)
    if arcpy.Exists(out_perimeters):
        arcpy.management.Delete(out_perimeters)
    wgs = arcpy.SpatialReference(4326)
    arcpy.management.CreateFeatureclass(gdb, fc_name, "POLYGON", spatial_reference=_mh.clean_sr(wgs))
    # all the fields in ONE call: Add Field once for each of them took most of the time of this step
    arcpy.management.AddFields(out_perimeters, [[name, kind, alias, length if kind == "TEXT" else None]
                                                for name, alias, kind, length, _prop, _d in FIELDS])
    written = 0
    acres = 0.0
    was_cut = {}
    with arcpy.da.InsertCursor(out_perimeters, ["SHAPE@"] + [f[0] for f in FIELDS]) as cur:
        for i, f in enumerate(fires):
            p = f["properties"]
            parts = arcpy.Array()
            for poly in rings_of(f):
                for ring in poly:
                    parts.add(arcpy.Array([arcpy.Point(x, y) for x, y in ring]))
            if parts.count == 0:
                continue
            row = [arcpy.Polygon(parts, wgs)]
            for name, _a, kind, length, prop, _d in FIELDS:
                if name == "fire_year":
                    v = year_of(f)
                elif name == "portal_url":
                    v = PORTAL + "viewer/?product=" + program
                elif name == "raster":
                    v = join_paths(rasters.get(i, []), length)
                else:
                    v = p.get(prop)
                    if kind == "DATE":
                        v = _date(v)
                    elif kind in ("LONG", "DOUBLE"):
                        try:
                            v = float(v) if kind == "DOUBLE" else int(v)
                        except (TypeError, ValueError):
                            v = None
                        if v is not None and kind == "LONG" and name != "map_id" and abs(v) >= 9999:
                            v = None                             # the catalog's "no value" (a map ID is eight digits)
                        elif v is not None and name.endswith("_t") and abs(v) == 999:
                            # its other mark, in the thresholds (independent review, 2026-12-25: BAER's
                            # Haywire 2022 had a high threshold of 999 and a greenness threshold of 999)
                            v = None
                    elif v in (None, "None", "NULL"):
                        v = None
                    else:
                        # (a geodatabase counts a text field's length in UTF-16 units, not in characters: text
                        # that fitted by characters failed the whole run with "Field length exceeded")
                        v, cut_ = G.fit_text(str(v), length)
                        if cut_:
                            was_cut.setdefault(name, [0, length])[0] += 1
                row.append(v)
            cur.insertRow(row)
            written += 1
            try:
                acres += float(p.get("burnbndac") or 0)
            except (TypeError, ValueError):
                pass
    if written:
        say("Wrote {} {} to {}: {} acres in all, as {} reports them.".format(
            n0(written), "perimeter" if written == 1 else "perimeters", out_perimeters, n0(round(acres)), program))
    if cut_note(was_cut):
        warn(cut_note(was_cut))

    # ---- the data bundles: the reminder (the request went out first, above) --
    if bundle_message:
        warn("THE DATA BUNDLES WERE NOT DOWNLOADED. The portal prepares the bundles and sends an email with a link "
             "to the address you gave, usually within minutes. Open that email and download the zip file "
             "yourself; the link works for 30 days. Then run the Load Burn Severity Bundle tool on the zip file. "
             "The bundles hold what the image services do not: {}{}, in the {} projection.".format(
                 "the continuous dNBR and RdNBR with each fire's true 30-meter cells, the rasters of fires too "
                 "recent for the national mosaics, and each fire's thresholds in its perimeter"
                 if program == "MTBS"
                 else "the continuous dNBR and the continuous percent basal area loss, percent canopy cover loss "
                      "and composite burn index, with each fire's true cells, for every fire and not only those "
                      "of 2012 to 2023" if program == "RAVG"
                 else "the continuous dNBR, and the soil burn severity with its true cells where one was "
                      "published (the bundles of fires before 2017 hold the first classification of the fire, BARC, "
                      "instead)",
                 ", and the pre-fire and post-fire images" if bundle_images else "",
                 bundle_projection or "UTM"))

    # ---- metadata ------------------------------------------------------------
    today = datetime.date.today().strftime("%Y-%m-%d")
    summary = ("Created {} by the {} Burn Severity tool from the fire catalog of the Burn Severity Portal "
               "(U.S. Geological Survey and USDA Forest Service). Choices: {}. {} perimeters written{}{}.".format(
                   datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), program, chosen, n0(written),
                   "; {} classified rasters fetched into {}".format(n0(len(all_rasters)), raster_workspace)
                   if all_rasters else "",
                   "; data bundles requested by email" if bundle_message else ""))
    stamp_metadata(out_perimeters, program, summary, today, all_rasters, messages)
    step(100, "Done: {} fires.".format(n0(written)))
    by_fire = [(fires[i]["properties"].get("event_id"), fires[i]["properties"].get("incid_name"), year_of(fires[i]), p)
               for i in sorted(rasters) for p in rasters[i]]
    return {"found": len(fires), "written": written, "rasters": all_rasters, "bundle_message": bundle_message,
            "groups": rasters_by_fire(by_fire)}


DESCRIPTIONS = {
    "MTBS": "Perimeters of fires mapped by Monitoring Trends in Burn Severity (MTBS), a program of the U.S. "
            "Geological Survey and the USDA Forest Service. MTBS maps every fire of at least 1,000 acres in the "
            "western United States and 500 acres in the east, on all ownerships, since 1984, from Landsat and "
            "Sentinel-2 images taken before and after the fire. Its burn severity classes are set for each fire "
            "by an analyst from the differenced Normalized Burn Ratio (dNBR), so a class does not mean the same "
            "thing in every fire or every region. The thresholds the analyst chose are in the low_t, moderate_t "
            "and high_t fields.",
    "RAVG": "Perimeters of fires mapped by Rapid Assessment of Vegetation Condition after Wildfire (RAVG), a "
            "program of the USDA Forest Service. RAVG maps fires that burn at least 1,000 acres of forested "
            "National Forest System land (500 acres in the Eastern and Southern regions since 2016), about 45 "
            "days after containment. It estimates percent basal area loss, percent canopy cover loss and the "
            "composite burn index from the Relative differenced Normalized Burn Ratio (RdNBR) with regression "
            "models built from field plots. The models are not calibrated for vegetation that is not forest.",
    "BAER": "Perimeters of fires assessed for Burned Area Emergency Response (BAER) teams by the BAER imagery "
            "support program of the USDA Forest Service and the U.S. Geological Survey. Within days of "
            "containment the program makes a Burned Area Reflectance Classification (BARC) from dNBR; the BAER "
            "team then checks it in the field and produces the final soil burn severity, which describes the "
            "fire's effect on the soil and ground cover, not on the vegetation canopy.",
}


def stamp_raster(raster, program, product, fire, today, notes=None):
    """Title, summary, description and credits for one fetched raster, so
    that the raster says where it came from when it is found on its own.
    ``notes`` are sentences about this raster alone (it covers a small
    part of its fire; several rows of the perimeters name it). The
    summary gives the fire ID in the words fire_id_in() reads.
    Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy

        info = PROGRAMS[program]
        p = fire.get("properties") or {}
        fire_words = "{} fire{}".format(
            str(p.get("incid_name") or "").strip() or "unnamed",
            " of {}".format(year_of(fire)) if year_of(fire) else "")
        md = arcpy.metadata.Metadata(raster)
        md.title = os.path.basename(raster)
        md.tags = "{}, burn severity, fire severity, wildfire, Wildlife and Forestry Tools".format(program)
        md.summary = ("{} of the {} (fire ID {}), fetched on {} by the {} Burn Severity tool from the public map "
                      "services of the USDA Forest Service and the U.S. Geological Survey.".format(
                          product, fire_words, p.get("event_id") or "unknown", today, program))
        md.description = (
            "<p>" + G.html_text(
                "{} from {} ({}), a program of the {}, for the {}. The values are classes: the raster's "
                "attribute table names each class and gives its true area in the Hectares and Acres fields "
                "and its share of the fire in Percent.".format(product, info["name"], program, info["agency"],
                                                              fire_words)) + "</p>"
            "<p>" + G.html_text(
                "This raster is the image service's copy of the program's national mosaic, in the Web Mercator "
                "coordinate system with cells of 30 map units, cut to the fire's perimeter. It is right for "
                "looking and for overlay. A cell is not 30 meters on the ground (Web Mercator stretches distance "
                "with latitude), so do not count cells to measure area. The original cells are in the fire's "
                "data bundle, which the Burn Severity Portal sends by email.") + "</p>"
            "<p>" + G.html_text(ONE_RASTER) + "</p>"
            + "".join("<p>" + G.html_text(n) + "</p>" for n in (notes or []))
            + "<p>These data are produced by the United States Government and cover the United States and its "
            "territories only.</p>"
            "<p><b>Links to the sources:</b></p>" + G.html_list([
                "The program: " + G.html_link(info["home"], "{} ({})".format(info["name"], program)),
                "The Burn Severity Portal: " + G.html_link(PORTAL)]))
        md.credits = ("{} ({}), {}. Burn Severity Portal, {}. Accessed on {}.".format(
            info["name"], program, info["agency"], PORTAL, today))
        md.accessConstraints = "<p>Produced by agencies of the United States Government.</p>"
        md.save()
    except Exception:                                            # noqa: BLE001
        pass


def stamp_metadata(fc, program, summary, today, rasters, messages=None):
    """Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy
        import tool_metadata

        info = PROGRAMS[program]
        links = [
            "The program: " + G.html_link(info["home"], "{} ({})".format(info["name"], program)),
            "The Burn Severity Portal's interactive viewer for {}, where each fire's data bundle can be asked "
            "for: ".format(program) + G.html_link(PORTAL + "viewer/?product=" + program),
            "The portal's direct downloads (national perimeters, fire points and mosaics): "
            + G.html_link(PORTAL + "direct-download?product=" + program),
            "The Burn Severity Portal: " + G.html_link(PORTAL),
        ]
        md = arcpy.metadata.Metadata(fc)
        md.title = os.path.basename(fc)
        md.tags = "{}, burn severity, fire severity, wildfire, fire perimeter, Wildlife and Forestry Tools".format(program)
        md.summary = summary
        md.description = (
            "<p>" + G.html_text(DESCRIPTIONS[program]) + "</p>"
            "<p>These data are produced by the United States Government and cover the United States and its "
            "territories only.</p>"
            "<p><b>Where these perimeters came from.</b> The fire catalog of the Burn Severity Portal, read on "
            + today + " from the U.S. Geological Survey's map server."
            + (" The classified rasters named in the raster field came from the public image services of the "
               "USDA Forest Service and the U.S. Geological Survey: they are Web Mercator copies of the "
               "program's national mosaics, cut to each perimeter." if rasters else "") + "</p>"
            "<p>A number that the catalog marks as having no value (9999, or 999 in a threshold) is empty "
            "here.</p>"
            "<p><b>Links to the sources:</b></p>" + G.html_list(links))
        md.credits = ("{} ({}), {}. Burn Severity Portal, {}. Accessed on {}.".format(
            info["name"], program, info["agency"], PORTAL, today))
        md.accessConstraints = "<p>Produced by agencies of the United States Government.</p>"
        md.save()
        tool_metadata.set_entity_and_fields(
            fc, entity="{} fire perimeters, one row per assessment of a fire.".format(program),
            fields=[{"name": f[0], "description": f[5]} for f in FIELDS], messages=messages)
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the output's metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass


# ---------------------------------------------------------------------------
#  the map: the rasters of a run in group layers
# ---------------------------------------------------------------------------
# Jeff, 27 December 2026 (his second word on it, after he had seen the first form in ArcGIS Pro): "When multiple
# datasets are loaded for a single fire, let's put all those datasets into their own group layer, with the group
# layer named after the fire name. Each single-fire group layer should load set to visible and closed ... If
# more than 2 fires ... then let's put all the new single-fire group layers into a larger group layer with the
# larger group layer named after the tool and date ("RAVG Download 27 Dec 2026", "RAVG Bundle Extraction 27 Dec
# 2026", for example). This larger containing group layer should load both visible and open." And on the way:
# "make the group layer first, and then insert each layer into that group layer, and then add that final full
# group layer to the map."
#
# How it is done. ArcGIS itself adds a tool's output rasters to the map, one by one, when ``execute`` is
# complete; a tool cannot turn that off for outputs it declares as datasets. So ``execute`` only keeps the
# plan (keep_plan), and ``postExecute`` (show_plan) takes the definition of each layer ArcGIS has just made,
# builds the groups OFF the map as one layer file, puts that file into the map in ONE step, and removes the
# single layers. The first form of that day made an empty group in the map and moved the layers into it one
# at a time; in ArcGIS Pro the layers then showed no legend until they were closed and opened again.
GROUP_FIRES_OVER = 2          # more fires than this in one run: one group layer for the whole run
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DOWNLOAD = "Download"
EXTRACTION = "Bundle Extraction"
NO_PROGRAM = "Burn Severity"
PLAN = None                   # what the last run wants in the map, from keep_plan until show_plan has used it
WAIT_FOR_LAYERS = 2.0         # seconds show_plan waits to see the rasters in their groups before it gives up
NOTE_FOLDER = None            # where show_plan writes what it saw; None is the temporary folder
NOTE_NAME = "JennessTools_burn_layers_"


def group_name(program, what, day=None):
    """'RAVG Download 27 Dec 2026'. The month is in English whatever the language of the computer."""
    d = day or datetime.date.today()
    return "{} {} {} {} {}".format(program or NO_PROGRAM, what, d.day, MONTHS[d.month - 1], d.year)


def program_of(rasters):
    """The one program whose name begins the name of every raster (MTBS_..., RAVG_..., BAER_...), or 'Burn
    Severity' where the rasters are of several programs or of none that is known."""
    found = set()
    for p in rasters or ():
        head = os.path.basename(str(p).replace("/", "\\").rstrip("\\")).split("_")[0].upper()
        found.add(head if head in PROGRAMS else "")
    return found.pop() if len(found) == 1 and "" not in found else NO_PROGRAM


def _same_path(path):
    return os.path.normcase(os.path.normpath(str(path or "").strip().strip("'\"")))


def rasters_by_fire(entries):
    """The rasters of a run, fire by fire. ``entries`` = [(fire ID, fire name, year, raster path), ...] in the
    run's order. Returns [(label, [paths]), ...] in the order of the labels, so that a fire is easy to find in
    the Contents pane. A fire is told by its ID, so two assessments of one fire, or its rasters of two
    programs, are one fire. The label is the fire's name and year, as the tools name a fire everywhere else
    ('VOLUNTEER 2023'); where two fires of the run have the same name and year, each has its ID as well."""
    fires, order = {}, []
    for fire_id, name, year, path in entries or ():
        ident = str(fire_id or "").strip().upper()
        label = " ".join(x for x in (str(name or "").strip(), str(year or "").strip()) if x) or ident or "Fire"
        key = ident or label.lower()
        if key not in fires:
            fires[key] = {"id": ident, "label": label, "paths": []}
            order.append(key)
        if path and path not in fires[key]["paths"]:
            fires[key]["paths"].append(path)
    count = {}
    for key in order:
        count[fires[key]["label"].lower()] = count.get(fires[key]["label"].lower(), 0) + 1
    out = []
    for key in order:
        f = fires[key]
        if f["paths"]:
            twice = count[f["label"].lower()] > 1 and f["id"]
            out.append(("{} ({})".format(f["label"], f["id"]) if twice else f["label"], f["paths"]))
    return sorted(out, key=lambda g: g[0].lower())


def layer_plan(groups, name):
    """What a run wants in the map, top to bottom, or None when its rasters stay as ArcGIS adds them.

    ``{"outer": name or None, "items": [("group", label, [paths]) or ("layer", path), ...]}``. A fire with
    more than one raster gets a group of its own. With more than GROUP_FIRES_OVER fires, everything of the
    run (the fires' groups, and the single raster of a fire that has only one) goes into one group named
    ``name``. With that many fires or fewer there is no such group, and the single raster of a fire is left
    alone. Inside a fire's group the rasters stand as ArcGIS stacks a run's outputs, the last one on top."""
    groups = [(label, list(paths)) for label, paths in groups or () if paths]
    many = len(groups) > GROUP_FIRES_OVER
    items = []
    for label, paths in groups:
        if len(paths) > 1:
            items.append(("group", label, paths[::-1]))
        elif many:
            items.append(("layer", paths[0]))
    if not items:
        return None
    return {"outer": name if many else None, "items": items}


def keep_plan(groups, name):
    """For ``execute``: keeps what ``postExecute`` is to do with the run's rasters. No ArcGIS is used here."""
    global PLAN
    PLAN = layer_plan(groups, name)
    return PLAN


def _group_definition(name, uri, children, expanded):
    """A group layer as ArcGIS Pro 3.8 saves one in a layer file, without its description, its link to
    metadata and its elevation surface, which a group made here does not have."""
    return {"type": "CIMGroupLayer", "name": name, "uRI": uri, "sourceModifiedTime": {"type": "TimeInstant"},
            "useSourceMetadata": True, "expanded": bool(expanded), "layerType": "Operational",
            "showLegends": True, "visibility": True, "displayCacheType": "Permanent", "maxDisplayCacheAge": 5,
            "showPopups": True, "serviceLayerID": -1, "refreshRate": -1,
            "refreshRateUnit": "esriTimeUnitsSeconds", "blendingMode": "Alpha",
            "allowDrapingOnIntegratedMesh": True, "sublayerVisibilityMode": "Independent",
            "layers": list(children)}


def layer_documents(plan, definitions, head, taken=()):
    """The layer files of a plan, as [(top name, document), ...], and the raster paths that are in them.

    ``definitions`` = {path as _same_path gives it: the layer's definition}. A raster with no definition is
    left out (it stays where it is in the map), and so is a group that would be empty. Each document has ONE
    layer at its top: the group of the whole run, or, where there is none, one fire's group. A group of the
    whole run whose name a layer of the map already has (``taken``: a second run on the same day) gets
    " (2)". A fire's group is closed and visible; the group of the run is open and visible. A raster that
    stands directly in the group of the run (the one raster of a fire that has only one) has its legend
    closed, so that a run of many such fires takes one line a fire in the Contents pane, as a fire's group
    does (Jeff, 27 December 2026); a raster inside a fire's group keeps the legend ArcGIS gave it."""
    counter = [0]

    def uri():
        counter[0] += 1
        return "CIMPATH=burn_severity_layers/layer_{}.json".format(counter[0])

    used = []

    def raster(path, defs, closed=False):
        d = definitions.get(_same_path(path))
        if d is None:
            return None
        d = json.loads(json.dumps(d))                # the map's own layer keeps its definition
        d["uRI"] = uri()
        if closed:
            d["expanded"] = False
        defs.append(d)
        used.append(path)
        return d["uRI"]

    def fire(label, paths, defs):
        own = []
        kids = [u for u in (raster(p, own) for p in paths) if u]
        if not kids:
            return None
        g = _group_definition(label, uri(), kids, False)
        defs.append(g)
        defs.extend(own)
        return g["uRI"]

    def document(top, defs):
        doc = dict(head)
        doc.update({"type": "CIMLayerDocument", "layers": [top], "layerDefinitions": defs})
        return doc

    out = []
    if plan.get("outer"):
        inner, kids = [], []
        for item in plan["items"]:
            u = fire(item[1], item[2], inner) if item[0] == "group" else raster(item[1], inner, closed=True)
            if u:
                kids.append(u)
        if kids:
            label, k = plan["outer"], 1
            while label in taken:
                k += 1
                label = "{} ({})".format(plan["outer"], k)
            g = _group_definition(label, uri(), kids, True)
            out.append((label, document(g["uRI"], [g] + inner)))
    else:
        for item in plan["items"]:
            defs = []
            u = fire(item[1], item[2], defs) if item[0] == "group" else None
            if u:
                out.append((item[1], document(u, defs)))
    return out, used


def _definition_of(lyr):
    """The definition ArcGIS has given a layer of the map, as a dict."""
    import arcpy
    return json.loads(arcpy.cim.GetJSONForCIMObject(lyr.getDefinition("V3"), "V3"))


def _document_head():
    """The version and build a layer file of this ArcGIS Pro carries ("3.8.0", 4371)."""
    import arcpy
    info = arcpy.GetInstallInfo()
    head = {"version": ".".join((str(info.get("Version") or "3.0").split(".") + ["0"])[:2]) + ".0"}
    try:
        head["build"] = int(info.get("BuildNumber"))
    except (TypeError, ValueError):
        pass
    return head


def _copies_in(the_map, labels, want):
    """The rasters of ``want`` (as _same_path gives them) that stand in the map INSIDE a group whose topmost
    group is named in ``labels``."""
    found = set()
    for lyr in the_map.listLayers():
        try:
            if lyr.isGroupLayer or lyr.longName == lyr.name or not lyr.supports("DATASOURCE"):
                continue
            if lyr.longName.split("\\")[0] in labels:
                key = _same_path(lyr.dataSource)
                if key in want:
                    found.add(key)
        except Exception:                                        # noqa: BLE001
            continue
    return found


def _note(seen, the_map, trouble):
    """Writes what show_plan saw to a text file in the temporary folder: always the file of the last run
    (one file, written over each time), and, for a run whose rasters did not all reach their groups, a file
    of its own as well. TEMPORARY, while the groups are tried in ArcGIS Pro (27 December 2026): the file of
    the last run is to go before a release. Never fails; the path written last, or None."""
    try:
        import tempfile
        import threading
        lines = ["Jenness Enterprises Tools, burn severity layers in the map, "
                 + datetime.datetime.now().isoformat(" ", "seconds"),
                 "thread: {} (main thread: {})".format(threading.current_thread().name,
                                                      threading.current_thread() is threading.main_thread())]
        lines += [str(s) for s in seen]
        try:
            lines.append("map: {}".format(the_map.name))
            lines.append("layers now: " + " | ".join(x.longName for x in the_map.listLayers())[:8000])
        except Exception as e:                                   # noqa: BLE001
            lines.append("the map could not be listed: {!r}".format(e))
        folder = NOTE_FOLDER or tempfile.gettempdir()
        if not NOTE_FOLDER and os.path.basename(folder.rstrip("\\/")).lower().startswith("arcgisprotemp"):
            # ArcGIS Pro gives itself a temporary folder of its own (seen 27 December 2026:
            # ...\Temp\ArcGISProTemp9408), and that folder may go when ArcGIS Pro closes
            folder = os.path.dirname(folder.rstrip("\\/"))
        names = [NOTE_NAME + "last.txt"]
        if trouble:
            names.append(NOTE_NAME + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".txt")
        path = None
        for name in names:
            path = os.path.join(folder, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        return path
    except Exception:                                            # noqa: BLE001
        return None


def show_plan(the_map=None):
    """For ``postExecute``, which ArcGIS calls once ``execute`` is complete and the outputs are in the
    Contents pane of the active map (Esri's help, "Postprocessing validation in a Python toolbox"): puts the
    run's rasters into the groups of the plan. The names of the groups put at the top of the map, or None
    when nothing was done.

    Only layers at the top of the map are taken: that is where ArcGIS puts a tool's outputs, and a layer the
    user keeps in a group of their own stays there. Where ArcGIS has added none of the run's rasters (the
    option that adds a tool's outputs to the map is off), the tool adds none either. The layer file goes in
    at the place of the topmost single layer, so the groups stand where ArcGIS had put the rasters. A
    single layer is removed only when its raster is SEEN in a group of this run: in ArcGIS Pro, on
    27 December 2026, the first of two runs lost its rasters from the map (the single layers were gone and
    no group was there; the second run was right, and the cause is not known). A run that cannot see them
    leaves the rasters as ArcGIS added them and writes down what it saw (_note). Outside ArcGIS Pro there
    is no map: the caller swallows the error."""
    global PLAN
    plan, PLAN = PLAN, None
    if not plan:
        return None
    import shutil
    import tempfile
    import arcpy
    if the_map is None:
        the_map = arcpy.mp.ArcGISProject("CURRENT").activeMap
    if the_map is None:
        return None
    want = set()
    for item in plan["items"]:
        want.update(_same_path(p) for p in (item[2] if item[0] == "group" else [item[1]]))
    single, order, names = {}, [], set()
    for lyr in the_map.listLayers():
        try:
            names.add(lyr.name)
            if lyr.isGroupLayer or lyr.longName != lyr.name or not lyr.supports("DATASOURCE"):
                continue
            key = _same_path(lyr.dataSource)
            if key in want and key not in single:
                single[key] = lyr
                order.append(key)
        except Exception:                                        # noqa: BLE001
            continue
    if not single:
        return None
    definitions = {}
    for key in order:
        try:
            definitions[key] = _definition_of(single[key])
        except Exception:                                        # noqa: BLE001
            continue
    documents, used = layer_documents(plan, definitions, _document_head(), names)
    if not documents:
        return None
    folder = tempfile.mkdtemp(prefix="burn_layers_")
    labels = [label for label, _doc in documents]
    keys = [_same_path(p) for p in used]
    seen = ["rasters of the run: {}; single layers found at the top of the map: {}; definitions read: {}; "
            "rasters in the layer file: {}; groups for the top of the map: {}".format(
                len(want), len(single), len(definitions), len(keys), labels)]
    inside, trouble = set(), True
    try:
        first = single[order[0]]
        for n, (label, doc) in enumerate(documents):
            path = os.path.join(folder, "layers_{}.lyrx".format(n))
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            layer_file = arcpy.mp.LayerFile(path)
            try:
                back = the_map.insertLayer(first, layer_file, "BEFORE")
                seen.append("insertLayer of '{}' handed back {!r}".format(label, getattr(back, "longName", back)))
            except Exception as e:                               # noqa: BLE001
                seen.append("insertLayer of '{}' failed: {!r}".format(label, e))
                back = the_map.addLayer(layer_file, "TOP")
                seen.append("addLayer of '{}' handed back {!r}".format(label, getattr(back, "longName", back)))
        inside = _copies_in(the_map, labels, set(keys))
        waited = 0.0
        while len(inside) < len(keys) and waited < WAIT_FOR_LAYERS:
            time.sleep(0.25)
            waited += 0.25
            inside = _copies_in(the_map, labels, set(keys))
        seen.append("rasters seen inside the groups: {} of {}, after {} s".format(len(inside), len(keys), waited))
        removed = 0
        for key in keys:
            if key in inside:
                the_map.removeLayer(single[key])
                removed += 1
        seen.append("single layers removed: {}".format(removed))
        trouble = len(inside) < len(keys)
    except Exception:
        import traceback
        seen.append(traceback.format_exc())
        raise
    finally:
        _note(seen, the_map, trouble)
        shutil.rmtree(folder, ignore_errors=True)
    return labels if inside else None
