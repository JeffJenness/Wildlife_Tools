# -*- coding: utf-8 -*-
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

"""Movebank Animal Tracks: animal tracking data published in the Movebank
Data Repository, as points and as one track line per animal.

The Movebank Data Repository (https://datarepository.movebank.org) holds
tracking datasets that their owners have published: each has a DOI, a
license and a citation, and its files can be had without an account. A
published dataset ("data package") holds one or more data files in
Movebank's CSV format (one row per event, most of them location fixes),
usually a reference-data file that describes the animals, tags and
deployments, and a README.

This is the engine behind the geoprocessing tool, and behind the last
step of the Movebank Animal Tracks window. Only the Python standard
library and arcpy are used.
"""

import array
import csv
import datetime
import html
import http.client
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

import gbif_occurrences as G

REPO = "https://datarepository.movebank.org/server/api/"
REPO_SITE = "https://datarepository.movebank.org"
USER_AGENT = "WildlifeTools-AddIn (Jenness Enterprises; ArcGIS Pro)"
DOWNLOADS_FOLDER = "Data_Downloads"
LARGE_FETCH = 500 * 1024 * 1024     # bytes still to fetch above which the run warns before it starts fetching
PEEK_BYTES = 65536                  # how much of a zipped data file is read to learn its columns
PEEK_PAUSE = 0.5                    # seconds between two such looks

OUT_BOTH = "Points and track lines"
OUT_POINTS = "Points"
OUT_LINES = "Track lines"
OUTPUTS = [OUT_BOTH, OUT_POINTS, OUT_LINES]

# The columns every Movebank data file has, and the two that hold the
# location. Output field = the column's name with "-" and ":" as "_".
CORE = ["event-id", "visible", "timestamp", "location-long", "location-lat", "sensor-type",
        "individual-taxon-canonical-name", "tag-local-identifier", "individual-local-identifier",
        "study-name"]
REQUIRED = ["timestamp", "individual-local-identifier"]
POSITIONS = ["location-long", "location-lat"]

CORE_DESCRIPTIONS = {
    "event_id": "Movebank's identifier of the event (one sensor measurement, here a location fix).",
    "visible": "false when the data owner or Movebank flagged the fix as an outlier; otherwise true.",
    "timestamp": "Date and time of the fix, in UTC, to the whole second: a fraction of a second is dropped, and "
                 "the timestamp_text field keeps it.",
    "timestamp_text": "The date and time exactly as the data file gives it, in UTC, with its milliseconds.",
    "location_long": "Longitude of the fix in decimal degrees, WGS 84.",
    "location_lat": "Latitude of the fix in decimal degrees, WGS 84.",
    "sensor_type": "The kind of sensor that made the fix (gps, argos-doppler-shift, radio-transmitter, ...).",
    "individual_taxon_canonical_name": "Scientific name of the animal's species or other taxon.",
    "tag_local_identifier": "The data owner's identifier of the tag.",
    "individual_local_identifier": "The data owner's identifier of the animal.",
    "study_name": "Name of the Movebank study the data come from.",
}
LINE_FIELDS = [
    ("individual_local_identifier", "Animal", "TEXT", 255, "The data owner's identifier of the animal."),
    ("individual_taxon_canonical_name", "Taxon", "TEXT", 255, "Scientific name of the animal's species or other taxon."),
    ("tag_local_identifiers", "Tags", "TEXT", 255, "The tags the animal's fixes came from, separated by semicolons."),
    ("sensor_types", "Sensor types", "TEXT", 255, "The kinds of sensor the fixes came from, separated by semicolons."),
    ("study_name", "Study", "TEXT", 255, "Name of the Movebank study the data come from."),
    ("fix_count", "Number of fixes", "LONG", None, "Number of location fixes the track line passes through."),
    ("first_fix", "First fix (UTC)", "DATE", None,
     "Date and time of the first fix on the line, in UTC, to the whole second (a fraction of a second is dropped)."),
    ("last_fix", "Last fix (UTC)", "DATE", None,
     "Date and time of the last fix on the line, in UTC, to the whole second (a fraction of a second is dropped)."),
    ("duration_days", "Duration (days)", "DOUBLE", None, "Time from the first fix to the last, in days."),
    ("length_km", "Length (km)", "DOUBLE", None,
     "Length of the line in kilometers, measured as geodesic distance between successive fixes. "
     "It is the shortest path through the fixes as they were recorded. Between two fixes the animal may have "
     "travelled farther. Error in the fixes adds length that the animal did not travel, most of all where the "
     "fixes are frequent or imprecise, or the animal was at rest."),
    ("animal_sex", "Sex", "TEXT", 60, "Sex of the animal, from the dataset's reference data."),
    ("animal_life_stage", "Life stage", "TEXT", 120, "Life stage of the animal when tagged, from the dataset's reference data."),
]


class MovebankError(Exception):
    """A failure the user can act on; shown without a traceback. ``status`` is the HTTP status of the answer
    that caused it (0 when there was none), and ``retry_after`` the seconds the server asked to be left alone
    (None when it did not say)."""

    def __init__(self, message="", status=0, retry_after=None):
        Exception.__init__(self, message)
        self.status, self.retry_after = status, retry_after


class Cancelled(Exception):
    """The user cancelled the tool."""


# numbers, sizes, times and lists in words: the one copy, shared with the other Online Data engines
n0 = G.n0
size_words = G.size_words
span = G.span
split_list = G.split_list


# ---------------------------------------------------------------------------
#  the repository
# ---------------------------------------------------------------------------
_RUN = {"cancelled": None, "warn": None}      # the run under way: its "was it cancelled?" and its warnings


def _wait(seconds):
    """The wait between two tries. During a run it is taken a second at a time, and Cancel ends it: a busy
    server may ask for as much as five minutes (``G.LONGEST_PAUSE``)."""
    asked = _RUN["cancelled"]
    if asked is None:
        time.sleep(seconds)
        return
    left = float(seconds)
    while left > 0:
        if asked():
            raise Cancelled()
        time.sleep(min(1.0, left))
        left -= 1.0


def pause_words(who, status, seconds):
    """The message for a server that asks to be left alone: a 429 (too many requests), or a busy server
    that names a wait longer than ``G.LONGEST_PAUSE``."""
    return ("{} asks for a pause before more requests ({}{}). The tool stopped there and asked nothing more. "
            "Run it again {}.".format(who, status, ": it asks for {}".format(span(seconds)) if seconds else "",
                                      "after that time" if seconds else "in a few minutes"))


def _open(url, accept="application/json", timeout=120):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        wait = G.retry_after(e.headers)
        if e.code == 404:
            raise MovebankError("The Movebank Data Repository has nothing at {}.".format(url), 404)
        if e.code in (401, 403):
            # (said of every request, also of a search and of a list of files: "The file may be ..." was
            # advice for one of them only; tracker entry 96)
            raise MovebankError("The Movebank Data Repository refused the request ({}). What was asked for may "
                                "be under embargo or restricted by its owner.".format(e.code), e.code)
        if e.code == 429:
            raise MovebankError(pause_words("The Movebank Data Repository", 429, wait), 429, wait)
        raise MovebankError("The Movebank Data Repository returned an error ({}).".format(e.code), e.code, wait)
    except urllib.error.URLError as e:
        raise MovebankError("The Movebank Data Repository could not be reached ({}). Check the internet "
                            "connection.".format(getattr(e, "reason", e)))
    except (TimeoutError, OSError) as e:
        raise MovebankError(G.silence_words("The Movebank Data Repository", e))


def _json(url, tries=3):
    """The JSON that an address of the repository answers with. A failure that may pass (no answer, an answer
    cut off on its way, a server in trouble) is tried again, up to ``tries`` times, with a wait between the
    tries and none after the last. An answer that asking again will not change (nothing there, a refusal, a
    429, any other 4xx) is not asked for again: until 2026-12-25 a 429 with Retry-After 120 was asked again
    after 2 and after 5 seconds. A busy server's Retry-After is kept when it is no longer than
    ``G.LONGEST_PAUSE``; a longer one ends the run. (Independent review, 2026-12-25.)"""
    last = None
    for attempt in range(tries):
        pause = 2 + 3 * attempt
        try:
            resp = _open(url)
            try:
                return json.loads(resp.read().decode("utf-8", "replace"))
            finally:
                resp.close()
        except MovebankError as e:
            last = e
            if 400 <= e.status < 500:
                raise
            if e.retry_after is not None:
                if e.retry_after > G.LONGEST_PAUSE:
                    raise MovebankError(pause_words("The Movebank Data Repository", e.status, e.retry_after),
                                        e.status, e.retry_after)
                pause = max(pause, e.retry_after)
        except ValueError:
            last = MovebankError("The Movebank Data Repository returned something that is not the expected data.")
            pause = 2
        except (http.client.HTTPException, OSError) as e:
            # cut off or reset while it was read: IncompleteRead and ConnectionResetError passed both of the
            # handlers above, were not tried again, and ended in the unexpected-error report
            last = MovebankError("The Movebank Data Repository's answer was cut off on its way ({}). Check the "
                                 "internet connection and run the tool again.".format(str(e) or type(e).__name__))
        if attempt + 1 < tries:
            if pause > 10 and _RUN["warn"] is not None:
                _RUN["warn"]("The Movebank Data Repository is busy and asks for {}. The tool waits that long and "
                             "then asks again. Cancel ends the wait.".format(span(pause)))
            _wait(pause)
    raise last


def _first(md, key):
    v = md.get(key) or []
    return v[0].get("value") if v else None


def _all(md, key):
    return [v.get("value") for v in (md.get(key) or []) if v.get("value")]


def _plain(text):
    """Text with HTML tags and entities removed."""
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def bare_doi(text):
    """A DOI as the bare identifier, from "10." on: the repository's records write it as "doi:10.5441/001/1.x",
    and 15 of 449 (the newest, in December 2026) as "https://doi.org/10.5441/001/1.x". Taken with only "doi:"
    removed, those never equalled the DOI asked for, so the datasets could not be loaded by DOI or from the
    window, and their link became https://doi.org/https://doi.org/... (independent review, 2026-12-25)."""
    text = (text or "").strip()
    m = re.search(r"10\.\d{4,9}/[^\s\"<>]+", text)
    return m.group(0).rstrip(".,;)") if m else text.replace("doi:", "").strip()


def publication_address(value):
    """A related publication of a dataset's record, as an address. The records write one as
    "doi:10.1111/x", as "url:https://..." or as a bare DOI (all three are in the repository's catalogue of
    December 2026); the last two were printed as they stood."""
    v = (value or "").strip()
    if v.lower().startswith("url:"):
        return v[4:].strip()
    if v.lower().startswith("doi:"):
        return "https://doi.org/" + v[4:].strip()
    if re.match(r"^10\.\d{4,9}/\S+$", v):
        return "https://doi.org/" + v
    return v


def describe_item(item):
    """A data package as a plain dict. ``papers`` holds every publication the record says the data belong to
    (91 of the 449 records named more than one in December 2026, and only the first was reported)."""
    md = item.get("metadata", {})
    papers = []
    for v in _all(md, "dc.relation.isreferencedby"):
        v = publication_address(v)
        if v and v not in papers:
            papers.append(v)
    doi = bare_doi(_first(md, "dc.identifier.doi") or "")
    cite = _plain(_first(md, "mdr.citation.CSE") or "")
    return {
        "uuid": item.get("uuid") or item.get("id"),
        "title": _first(md, "dc.title") or "",
        "doi": doi,
        "doi_url": "https://doi.org/" + doi if doi else "",
        "page": _first(md, "dc.identifier.uri") or "",
        "license": _first(md, "dc.rights") or "",
        "license_url": _first(md, "dc.rights.uri") or "",
        "citation": cite,
        "taxa": _all(md, "dwc.ScientificName"),
        "sensors": _all(md, "sensor.name"),
        "authors": _all(md, "dc.contributor.author"),
        "issued": _first(md, "dc.date.issued") or "",
        "animals": _first(md, "mdr.animal.count") or "",
        "locations": _first(md, "mdr.location.count") or "",
        "study_id": _first(md, "mdr.study.id") or "",
        "abstract": _first(md, "dc.description.abstract") or "",
        "paper": papers[0] if papers else "",
        "papers": papers,
        "_links": item.get("_links", {}),
    }


# TEXT A USER TYPED IS ONLY EVER TEXT. Jeff, 26 December 2026: "I can see no circumstance where search text
# from our tools should be used as commands." The repository's search reads its query in a language of its
# own, in which the characters below are commands (a field's name before a colon, a phrase between quotation
# marks, a range between brackets, wildcards, groups), a + or a - at the start of a word means "must" or
# "must not", and so do the words AND, OR and NOT in capitals. None of that is sent: each of the characters
# goes as a space, so the words on either side of it are still searched for; a word loses the + or - it
# starts with; and the three words go in small letters. Before that day the text went as typed: a bracket
# or a quotation mark without its partner stopped the search (422), and a title pasted whole ("Data from:
# Study ...") found nothing (both in a reviewer's recorded searches).
_SEARCH_SIGNS = '\\!():^[]"{}~*?|&/'


def search_words(text):
    """The typed search text as the words to search for, and nothing else."""
    plain = "".join(" " if c in _SEARCH_SIGNS else c for c in str(text or ""))
    words = (w.lstrip("+-") for w in plain.split())
    return " ".join(w.lower() if w in ("AND", "OR", "NOT") else w for w in words if w)


def search(text=None, taxon=None, sensor=None, page=0, size=25):
    """Published data packages that match. Returns (list of dicts, total)."""
    q = ["dsoType=ITEM", "f.entityType=Datapackage,equals", "size={}".format(int(size)),
         "page={}".format(int(page)), "sort=dc.date.accessioned,DESC"]
    words = search_words(text)
    if words:
        q.append("query=" + urllib.parse.quote(words))
    if taxon and taxon.strip():
        q.append("f.scientificName=" + urllib.parse.quote(taxon.strip()) + ",contains")
    if sensor and sensor.strip():
        q.append("f.sensorName=" + urllib.parse.quote(sensor.strip()) + ",equals")
    try:
        r = _json(REPO + "discover/search/objects?" + "&".join(q))
    except MovebankError as e:
        if e.status == 422 and words:
            # before search_words, a bracket or a quotation mark without its partner did this
            raise MovebankError("The Movebank Data Repository could not read the search text (422). Search "
                                "for fewer or plainer words.", 422)
        raise
    res = r["_embedded"]["searchResult"]
    objs = res.get("_embedded", {}).get("objects", [])
    return ([describe_item(o["_embedded"]["indexableObject"]) for o in objs],
            int(res.get("page", {}).get("totalElements", len(objs))))


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
# no quotation mark and no backslash: find_package puts the DOI between quotation marks in a query
_DOI = re.compile(r"10\.\d{4,9}/[^\s\"<>\\]+")


def find_package(dataset):
    """The data package named by a DOI (with or without doi: or
    https://doi.org/), a repository address or an item identifier."""
    s = (dataset or "").strip().strip('"')
    m = _UUID.search(s)
    if m and "doi" not in s.lower():
        return describe_item(_json(REPO + "core/items/" + m.group(0).lower()))
    h = re.search(r"handle/(\d+/[A-Za-z0-9_.\-]+)", s)
    if h:
        r = _json(REPO + "discover/search/objects?dsoType=ITEM&f.entityType=Datapackage,equals&size=5&query="
                  + urllib.parse.quote('"' + h.group(1) + '"'))
        for o in r["_embedded"]["searchResult"].get("_embedded", {}).get("objects", []):
            d = describe_item(o["_embedded"]["indexableObject"])
            if d["page"].endswith(h.group(1)):
                return d
        raise MovebankError("The Movebank Data Repository has no dataset at {}.".format(s))
    m = _DOI.search(s)
    if not m:
        raise MovebankError(
            "\"{}\" is not a DOI of a dataset in the Movebank Data Repository (such as "
            "10.5441/001/1.74pf3n2p), an address in the repository, or a folder or data file on "
            "disk.".format(s))
    doi = m.group(0).rstrip(".,;)")
    # a file's DOI is the dataset's DOI with /1, /2 ... added
    parts = doi.split("/")
    candidates = [doi] + (["/".join(parts[:-1])] if len(parts) > 3 and parts[-1].isdigit() else [])
    for d in candidates:
        r = _json(REPO + "discover/search/objects?dsoType=ITEM&f.entityType=Datapackage,equals&size=10&query="
                  + urllib.parse.quote('"doi:' + d + '"'))
        for o in r["_embedded"]["searchResult"].get("_embedded", {}).get("objects", []):
            pk = describe_item(o["_embedded"]["indexableObject"])
            if pk["doi"].lower() == d.lower():
                return pk
    raise MovebankError("The Movebank Data Repository has no dataset with the DOI {}. Only datasets "
                        "published in that repository can be loaded this way.".format(doi))


def list_files(package):
    """The files of a data package: dicts with name, size, url, kind
    ("data", "zipped" (a data file as .csv.zip), "reference", "readme" or
    "other")."""
    files, seen, repeated = [], set(), []
    bundles = _json(package["_links"]["bundles"]["href"])
    for b in bundles.get("_embedded", {}).get("bundles", []):
        if b.get("name") != "ORIGINAL":
            continue
        url = b["_links"]["bitstreams"]["href"] + "?size=100"
        listed, counted = 0, None
        while url:
            r = _json(url)
            n = (r.get("page") or {}).get("totalElements") if isinstance(r.get("page"), dict) else None
            if isinstance(n, int) and not isinstance(n, bool):
                counted = n
            for bs in r.get("_embedded", {}).get("bitstreams", []):
                listed += 1
                name = bs.get("name") or ""
                low = name.lower()
                kind = ("readme" if "readme" in low and not low.endswith(".zip")
                        else "reference" if low.endswith(".csv") and "reference-data" in low
                        else "data" if low.endswith(".csv")
                        else "zipped" if low.endswith(".csv.zip") else "other")
                size = int(bs.get("sizeBytes") or 0)
                # The repository lists some files twice (10.5441/001/1.p1m75qn1: one data file under two
                # entries, the same name, size and MD5). Taken as two files, every fix was loaded twice:
                # 89,522 points of 44,761 events, without a word (independent review, 2026-12-25).
                if (name, size) in seen:
                    repeated.append(name)
                    continue
                seen.add((name, size))
                check = bs.get("checkSum") if isinstance(bs.get("checkSum"), dict) else {}
                md5 = str(check.get("value") or "").strip().lower()
                if str(check.get("checkSumAlgorithm") or "").upper() != "MD5" or not re.fullmatch(r"[0-9a-f]{32}", md5):
                    md5 = ""                                 # the repository's own checksum of the file, if it gives one
                files.append({"name": name, "size": size, "md5": md5,
                              "url": bs["_links"]["content"]["href"], "kind": kind})
            url = r.get("_links", {}).get("next", {}).get("href")
        if counted is not None and listed < counted:
            # the repository's own count of the files, against the files it listed (never compared until
            # 2026-12-26): a list that stops short would be loaded as the whole dataset
            raise MovebankError("The Movebank Data Repository listed {} of the {} files of this dataset and "
                                "then stopped. Nothing was loaded. Try again in a few minutes.".format(
                                    listed, counted))
    if isinstance(package, dict):
        package["repeated_files"] = repeated
    return files


def zip_head_columns(head):
    """The column names of the CSV file a zip file begins with, from the zip file's first bytes; None when
    they cannot be read from them. A zip file begins with its first member: a header of 30 bytes, the
    member's name, an extra field, and then the member's data, deflated. The first 64 KB of a Movebank
    .csv.zip unpack to about a megabyte, far more than the first row."""
    if len(head) < 30 or head[:4] != b"PK\x03\x04":
        return None
    method = int.from_bytes(head[8:10], "little")
    n_name = int.from_bytes(head[26:28], "little")
    n_extra = int.from_bytes(head[28:30], "little")
    name = head[30:30 + n_name].decode("utf-8", "replace")
    body = head[30 + n_name + n_extra:]
    if not name.lower().endswith(".csv"):
        return None
    try:
        if method == 8:
            text = zlib.decompressobj(-15).decompress(body, 1 << 21)
        elif method == 0:
            text = body
        else:
            return None
    except zlib.error:
        return None
    if b"\n" not in text:
        return None                    # the first row is not whole
    try:
        row = next(csv.reader([text.split(b"\n", 1)[0].decode("utf-8-sig").rstrip("\r")]), [])
    except (UnicodeDecodeError, csv.Error):
        return None
    return [c.strip() for c in row] or None


def peek_columns(f):
    """The column names of a zipped data file in the repository, read from its first 64 KB (one small
    request for a range of bytes), so that a file of several hundred megabytes with no locations in it is
    not fetched to find that out. None when they cannot be learned this way."""
    req = urllib.request.Request(f["url"], headers={"User-Agent": USER_AGENT, "Accept": "*/*",
                                                    "Range": "bytes=0-{}".format(PEEK_BYTES - 1)})
    try:
        resp = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            # asked to pause: the file is not then fetched whole, as one that "could not be looked into"
            wait = G.retry_after(e.headers)
            raise MovebankError(pause_words("The Movebank Data Repository", 429, wait), 429, wait)
        return None
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError):
        return None
    try:
        head = resp.read(PEEK_BYTES)   # a server that sends the whole file all the same is read no further
    except (http.client.HTTPException, TimeoutError, OSError):
        return None
    finally:
        resp.close()
    return zip_head_columns(head)


def has_positions(columns):
    """True when a data file's columns include the two that hold a location."""
    cols = set(columns or [])
    return all(c in cols for c in REQUIRED + POSITIONS) and "animal-id" not in cols


def files_words(files, most=20):
    """Files named with their sizes: "a.csv.zip (245 MB); b.pdf (1.2 MB)"."""
    names = ["{} ({})".format(f["name"], size_words(f["size"])) for f in files[:most]]
    return "; ".join(names) + ("; and {} more".format(n0(len(files) - most)) if len(files) > most else "")


def folder_ident(package):
    """The part of a download folder's name that says which dataset it holds: a published dataset's DOI
    without its "10.5441/001/" (1_4192t2j4 for 10.5441/001/1.4192t2j4), a study's ID. Only letters, digits
    and underscores: a period in a folder's name is avoided, and a folder's name must never end in one or in
    ".gdb"."""
    package = package or {}
    if package.get("source") == "study":
        text = str(package.get("study_id") or "")
    else:
        doi = package.get("doi") or ""
        text = re.sub(r"^10\.\d{4,9}/(001/)?", "", doi) if doi else (package.get("uuid") or "")[:8]
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")


def _safe_name(name):
    return re.sub(r'[<>:"/\\|?*]+', "_", name).strip() or "file"


def md5_of(path, cancelled=None):
    """The MD5 checksum of a file, in small letters; None where this computer does not allow MD5."""
    import hashlib
    try:
        h = hashlib.md5(usedforsecurity=False)
    except (ValueError, TypeError):
        return None
    with open(path, "rb") as src:
        while True:
            if cancelled is not None and cancelled():
                raise Cancelled()
            buf = src.read(1 << 20)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def download_file(f, folder, step, cancelled, base, width):
    """Saves one file (through a .part file). A file already there is not
    fetched again when it has the size the repository lists and, where the
    repository gives the file's MD5 checksum, that checksum too (the size
    alone was taken for the file until 2026-12-26). A transfer that is cut
    off part way, or whose bytes do not have the repository's checksum, is
    tried once more; a file that has not come whole is never kept (see
    ``gbif_occurrences.promised_length``). Returns its path."""
    path = os.path.join(folder, _safe_name(f["name"]))
    listed = f.get("md5") or ""
    if os.path.isfile(path) and f["size"] and os.path.getsize(path) == f["size"]:
        if not listed or md5_of(path, cancelled) in (None, listed):
            return path, False
    tmp = path + ".part"

    def drop():
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass

    cut = None
    for _attempt in range(2):
        resp = _open(f["url"], accept="*/*", timeout=300)
        cut = None
        try:
            promised = G.promised_length(resp)
            total = int(promised or f["size"] or 0)
            done = 0
            with open(tmp, "wb") as dst:
                while True:
                    if cancelled():
                        raise Cancelled()
                    buf = resp.read(1 << 18)
                    if not buf:
                        break
                    dst.write(buf)
                    done += len(buf)
                    step(base + (width * done / total if total else 0),
                         "Fetching {}: {}{}".format(f["name"], size_words(done),
                                                    " of " + size_words(total) if total else ""))
            if promised is not None and done < promised:
                cut = "{} of {} came".format(size_words(done), size_words(promised))
        except (http.client.HTTPException, TimeoutError, ConnectionError) as e:
            cut = str(e) or type(e).__name__
        except BaseException:
            drop()
            raise
        finally:
            resp.close()
        try:
            wrong = cut is None and bool(listed) and md5_of(tmp, cancelled) not in (None, listed)
        except BaseException:                                # Cancel while the checksum is taken
            drop()
            raise
        if cut is None and not wrong:
            try:
                os.replace(tmp, path)
            except OSError as e:
                # a kept file of that name that a program holds open (this ended in the unexpected-error report)
                drop()
                raise MovebankError("{} could not be put in the folder {} ({}). A file of that name is there, "
                                    "most likely open in another program. Close it and run the tool "
                                    "again.".format(f["name"], folder, e))
            return path, True
        drop()
    if cut is None:
        raise MovebankError("{} came from the Movebank Data Repository twice with bytes that do not have the "
                            "checksum the repository lists for it, so it was not kept. Run the tool again in a "
                            "few minutes.".format(f["name"]))
    raise MovebankError("{} was cut off on its way from the Movebank Data Repository, twice ({}), so it was not "
                        "kept. Run the tool again.".format(f["name"], cut))


def downloads_folder(anchor_fc, name, ident=""):
    """Data_Downloads\\<name>_<ident> in the project's home folder; beside
    the output geodatabase when the tool runs outside a project. The
    folder is named for the output AND the dataset (see ``folder_ident``).
    Named for the output alone, as it was until 2026-12-25, a second
    dataset loaded under the same output name put its files beside the
    first one's and wrote its README over theirs, and that folder, loaded
    from disk, gave the fixes of both under the citation of one."""
    import arcpy
    import mahalanobis

    home = None
    try:
        home = arcpy.mp.ArcGISProject("CURRENT").homeFolder
    except Exception:                                            # noqa: BLE001
        home = None
    if not home or not os.path.isdir(home):
        ws = os.path.dirname(anchor_fc)
        if mahalanobis.is_memory_workspace(ws):
            home = arcpy.env.scratchFolder
        else:
            home = os.path.dirname(ws.rstrip("\\/"))
    folder = os.path.join(home, DOWNLOADS_FOLDER, _safe_name(name) + ("_" + ident if ident else ""))
    os.makedirs(folder, exist_ok=True)
    return folder


# ---------------------------------------------------------------------------
#  Movebank's data files
# ---------------------------------------------------------------------------
# A number as a field holds it without changing it: no sign but a minus, no leading zero, no exponent. Until
# 2026-12-25 "007" was written 7, "12E3" 12000.0 and "+5" 5, and a column of decimals with one identifier of
# 20 digits in it was rounded, though the help said that nothing is lost (independent review).
_INT_RE = re.compile(r"^(0|-?[1-9]\d*)$")
_FLOAT_RE = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")


def _whole(v):
    """True when ``v`` is a whole number that a LONG field holds as it is written (up to 9 digits)."""
    return bool(_INT_RE.match(v)) and len(v.lstrip("-")) <= 9


def _decimal(v):
    """True when ``v`` is a number that a DOUBLE field holds without losing a digit (up to 15 significant
    digits)."""
    return bool(_FLOAT_RE.match(v)) and len(v.lstrip("-").replace(".", "").lstrip("0")) <= 15


def _units(text):
    """The length of ``text`` as a geodatabase counts it for a text field: in UTF-16 units."""
    return len(text) if text.isascii() else len(text.encode("utf-16-le", "surrogatepass")) // 2


def not_utf8(path):
    """True when the start of a file on disk (its first megabyte of text) cannot be read as UTF-8."""
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            f.read(1 << 20)
    except UnicodeDecodeError:
        return True
    except OSError:
        return False
    return False


def not_utf8_words(names):
    """The sentence for files that are not UTF-8 text."""
    return ("{} not UTF-8 text, the encoding of Movebank's files. A file that another program has saved again "
            "may be in another encoding: save {} again as UTF-8, or fetch the file anew.".format(
                "{} is".format(names[0]) if len(names) == 1 else "{} are".format("; ".join(names)),
                "it" if len(names) == 1 else "them"))


def field_name(column):
    """A data-file column as a field name: eobs:battery-voltage ->
    eobs_battery_voltage."""
    s = re.sub(r"[^A-Za-z0-9_]+", "_", column.strip()).strip("_")
    if not s or not (s[0].isalpha() or s[0] == "_"):
        s = "f_" + s
    return s[:64]


def parse_time(text):
    """'2017-11-14 09:03:00.000' (UTC) -> datetime, or None."""
    t = (text or "").strip()
    if len(t) < 19:
        return None
    try:
        micro = 0
        if len(t) > 20 and t[19] == ".":
            frac = re.match(r"\d+", t[20:])
            if frac:
                micro = int((frac.group(0) + "000000")[:6])
        return datetime.datetime(int(t[0:4]), int(t[5:7]), int(t[8:10]), int(t[11:13]), int(t[14:16]),
                                 int(t[17:19]), micro)
    except ValueError:
        return None


class ZipMember(object):
    """A CSV file inside a zip file. It is read where it is and never unpacked to disk: a Movebank
    .csv.zip unpacks to about 25 times its size."""

    def __init__(self, path, member, size):
        self.path, self.member, self.size = path, member, size


class _ZipText(object):
    """An open ZipMember: what ``_reader`` returns in place of a file."""

    def __init__(self, text, raw, container):
        self.text, self.buffer, self.container = text, raw, container

    def close(self):
        try:
            self.text.close()
        finally:
            self.container.close()


def zip_members(path):
    """The CSV files inside a zip file, as ZipMember. A zip file that cannot be opened stops the run: its
    fixes would be missing from the output without a word."""
    try:
        with zipfile.ZipFile(path) as z:
            return [ZipMember(path, i.filename, i.file_size) for i in z.infolist()
                    if not i.is_dir() and i.filename.lower().endswith(".csv")
                    and not i.filename.startswith("__MACOSX")]
    except (zipfile.BadZipFile, OSError, EOFError) as e:
        raise MovebankError(
            "{} cannot be opened as a zip file ({}), so the run stopped: whatever fixes it holds would be "
            "missing from the output. Delete it from {} and run the tool again to fetch it anew, or, for "
            "files of your own, move it out of the folder to load the rest.".format(
                os.path.basename(path), e, os.path.dirname(path)))


def source_name(src):
    """A data file's name for the messages."""
    if isinstance(src, ZipMember):
        outer, inner = os.path.basename(src.path), os.path.basename(src.member)
        return outer if outer.lower() == (inner + ".zip").lower() else "{} ({})".format(outer, inner)
    return os.path.basename(src)


def source_size(src):
    """The number of bytes of text in a data file (unpacked, for one inside a zip file)."""
    return src.size if isinstance(src, ZipMember) else os.path.getsize(src)


def _reader(src):
    if isinstance(src, ZipMember):
        container = zipfile.ZipFile(src.path)
        try:
            raw = container.open(src.member)
        except BaseException:
            container.close()
            raise
        text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
        return _ZipText(text, raw, container), csv.reader(text)
    f = open(src, "r", encoding="utf-8-sig", newline="")
    return f, csv.reader(f)


_DAMAGE = (zipfile.BadZipFile, zlib.error, EOFError)


def damaged_words(src, error):
    """The message for a zipped data file that cannot be read to its end."""
    path = src.path if isinstance(src, ZipMember) else src
    return ("{} is damaged: it could not be read to its end ({}), so the run stopped. Delete it from {} and run "
            "the tool again to fetch it anew.".format(os.path.basename(path), error, os.path.dirname(path)))


def columns_of(src, strict=False):
    """The column names of a data file (its first row); [] when it cannot be read. With ``strict``, a
    zipped file that is damaged raises its error: taken as a file with no columns, it would be passed
    over as one that holds no locations."""
    try:
        f, rd = _reader(src)
        try:
            header = next(rd, [])
        finally:
            f.close()
    except _DAMAGE:
        if strict:
            raise
        return []
    except (OSError, UnicodeDecodeError, KeyError, csv.Error):
        return []
    return [c.strip() for c in header]


def is_data_file(path):
    """True when a CSV file has the columns of a Movebank data file."""
    cols = set(columns_of(path))
    # A reference-data file is not a data file: it has an animal-id column. (A tag-id column does not tell
    # them apart: the study files this tool fetches from Movebank have one too.)
    return all(c in cols for c in REQUIRED) and "animal-id" not in cols


def located_members(path):
    """The members of a zip file that are Movebank data files with location columns."""
    try:
        return [m for m in zip_members(path) if has_positions(columns_of(m, strict=True))]
    except _DAMAGE as e:
        raise MovebankError(damaged_words(path, e))


def read_references(paths):
    """animal-id -> {sex, life_stage} from every reference-data file of a dataset: some datasets have several,
    and read from the first alone, the animals described in the others had no sex and no life stage
    (independent review, 2026-12-25). Where two files describe one animal, the first value that is not empty
    stands."""
    out = {}
    for path in paths or []:
        for animal, d in read_reference(path).items():
            have = out.setdefault(animal, {"sex": "", "life_stage": ""})
            for key in ("sex", "life_stage"):
                if d.get(key) and not have[key]:
                    have[key] = d[key]
    return out


def read_reference(path):
    """animal-id -> {sex, life_stage} from a reference-data file."""
    out = {}
    try:
        f, rd = _reader(path)
    except OSError:
        return out
    try:
        header = [c.strip() for c in next(rd, [])]
        idx = {c: i for i, c in enumerate(header)}
        if "animal-id" not in idx:
            return out
        for row in rd:
            if len(row) <= idx["animal-id"]:
                continue
            a = row[idx["animal-id"]].strip()
            if not a:
                continue
            d = out.setdefault(a, {"sex": "", "life_stage": ""})
            for key, col in (("sex", "animal-sex"), ("life_stage", "animal-life-stage")):
                i = idx.get(col)
                if i is not None and i < len(row) and row[i].strip() and not d[key]:
                    d[key] = row[i].strip()
    finally:
        f.close()
    return out


class Scan(object):
    """What a first pass over the data files found."""

    def __init__(self):
        self.columns = []           # every column, in first-seen order
        self.types = {}             # extra column -> [every value a whole number a LONG holds as written,
        #                             every value a number a DOUBLE holds as written, longest value in UTF-16
        #                             units, any value]
        self.rows = 0
        self.located = 0
        self.flagged = 0
        self.animals = {}           # animal -> number of located fixes
        self.by_study = {}          # animal -> the study names (those not empty) that its located fixes carry
        self.no_animal = 0          # located fixes whose individual-local-identifier is empty
        self.studies = {}           # study-name -> number of located fixes
        self.first = None
        self.last = None

    def shared(self):
        """The animal identifiers whose fixes carry more than one study name. Nothing in the files says that
        such animals are one animal: an owl "1" and a stork "1" of two studies became one track line of
        56,632 km (independent review, 2026-12-25). Each is kept apart by its study."""
        return set(a for a, names in self.by_study.items() if len(names) > 1)

    def animal_count(self):
        """The number of animals with a located fix: an identifier shared by studies counts once for each."""
        return sum(max(1, len(self.by_study.get(a, ()))) for a in self.animals)


def scan_files(paths, step, cancelled, base, width):
    """First pass: the columns, the type each extra column can hold
    without losing anything, and what the files contain."""
    sc = Scan()
    total_bytes = sum(source_size(p) for p in paths) or 1
    done_bytes = 0
    for path in paths:
        f, rd = _reader(path)
        try:
            header = [c.strip() for c in next(rd, [])]
            missing = [c for c in REQUIRED if c not in header]
            if missing:
                raise MovebankError("{} is not a Movebank data file: it has no {} column.".format(
                    source_name(path), " or ".join(missing)))
            for c in header:
                if c not in sc.columns:
                    sc.columns.append(c)
            idx = {c: i for i, c in enumerate(header)}
            extra = [(c, i) for c, i in idx.items() if c not in CORE]
            for c, _i in extra:
                sc.types.setdefault(c, [True, True, 0, False])
            ilat, ilon, ivis = idx.get("location-lat"), idx.get("location-long"), idx.get("visible")
            ianimal, itime = idx["individual-local-identifier"], idx["timestamp"]
            istudy = idx.get("study-name")
            n = len(header)
            for row in rd:
                sc.rows += 1
                if sc.rows % 50000 == 0:
                    if cancelled():
                        raise Cancelled()
                    step(base + width * min(1.0, (done_bytes + f.buffer.tell()) / float(total_bytes)),
                         "Reading the data: {} rows".format(n0(sc.rows)))
                if len(row) < n:
                    row = row + [""] * (n - len(row))
                for c, i in extra:
                    v = row[i]
                    if v == "":
                        continue
                    t = sc.types[c]
                    t[3] = True
                    if t[0] and not _whole(v):
                        t[0] = False
                    if t[1] and not _decimal(v):
                        t[1] = False
                    if len(v) > t[2] or not v.isascii():
                        t[2] = max(t[2], _units(v))
                if ilat is None or ilon is None or row[ilat] == "" or row[ilon] == "":
                    continue
                sc.located += 1
                if ivis is not None and row[ivis].strip().lower() == "false":
                    sc.flagged += 1
                a = row[ianimal]
                if a.strip():
                    sc.animals[a] = sc.animals.get(a, 0) + 1
                    if istudy is not None and row[istudy].strip():
                        sc.by_study.setdefault(a, set()).add(row[istudy].strip())
                else:
                    sc.no_animal += 1           # a fix of no animal is no animal (see the track lines)
                if istudy is not None and row[istudy].strip():
                    sc.studies[row[istudy].strip()] = sc.studies.get(row[istudy].strip(), 0) + 1
                ts = row[itime]
                if ts:
                    if sc.first is None or ts < sc.first:
                        sc.first = ts
                    if sc.last is None or ts > sc.last:
                        sc.last = ts
        except _DAMAGE as e:
            raise MovebankError(damaged_words(path, e))
        except UnicodeDecodeError:
            # a file in another encoding ended in the unexpected-error report
            raise MovebankError(not_utf8_words([source_name(path)]) + " The run stopped there.")
        finally:
            done_bytes += source_size(path)
            f.close()
    return sc


def extra_fields(sc):
    """(column, field name, type, length) for the columns beyond the
    core ones. A column is a whole number or a decimal number only when
    every value in it is one AND the field holds every value as the file
    writes it, so nothing is lost: whole numbers of up to 9 digits are a
    LONG field, numbers of up to 15 significant digits a DOUBLE (which
    holds them exactly), and anything else stays TEXT: an identifier of
    20 digits, a code with leading zeros ("007"), with a plus sign or
    with an exponent ("12E3"). A column with no values at all is left
    out."""
    out, used = [], set(field_name(c) for c in CORE) | {"timestamp_text"}
    for c in sc.columns:
        if c in CORE:
            continue
        all_int, all_float, maxlen, any_value = sc.types.get(c, [False, False, 0, False])
        if not any_value:
            continue
        name = field_name(c)
        base, k = name, 2
        while name.lower() in (u.lower() for u in used):
            name = "{}_{}".format(base[:60], k)
            k += 1
        used.add(name)
        if all_int:
            out.append((c, name, "LONG", None))
        elif all_float:
            out.append((c, name, "DOUBLE", None))
        else:
            out.append((c, name, "TEXT", max(8, min(4000, maxlen))))
    return out


def _meridian_latitude(lon1, lat1, lon2, lat2, lon):
    """The latitude at which the great circle through two points meets the meridian ``lon`` (degrees; the
    longitudes unwrapped and less than 180 degrees apart). Next to a pole, where the formula has no answer,
    the straight line in degrees is used."""
    if lon2 == lon1:
        return lat1
    if abs(lat1) > 89.9 or abs(lat2) > 89.9:
        return lat1 + (lon - lon1) / (lon2 - lon1) * (lat2 - lat1)
    rad = math.radians
    y = ((math.tan(rad(lat1)) * math.sin(rad(lon2 - lon)) + math.tan(rad(lat2)) * math.sin(rad(lon - lon1)))
         / math.sin(rad(lon2 - lon1)))
    return max(-90.0, min(90.0, math.degrees(math.atan(y))))


def _split_dateline(points):
    """A track's points as one or more parts that never jump across the
    180th meridian: a segment that crosses it is cut there, at the
    latitude where the great circle through its two fixes meets the
    meridian. Until 2026-12-25 the cut was put on the straight line in
    degrees, which made a long step across the meridian longer than the
    geodesic between its fixes (2,167 km for 2,134 km from 170 E 70 N to
    150 W 60 N: independent review)."""
    parts, cur = [], []
    prev = None
    for lon, lat in points:
        if prev is not None and abs(lon - prev[0]) > 180:
            # the short way round crosses the 180th meridian
            lon2 = lon + 360 if lon < prev[0] else lon - 360
            if lon2 == prev[0]:
                # from exactly 180 to exactly -180, or back: one meridian under its two names. The step
                # runs along it, so it stays in the part that ends here, and the next part starts at the
                # fix itself. (An edge point of the other sign was added, and each part then ran right
                # round the world.)
                if lat != prev[1]:
                    cur.append((prev[0], lat))
                if len(cur) >= 2:
                    parts.append(cur)
                cur = []
            else:
                edge = 180.0 if lon2 > prev[0] else -180.0
                ylat = _meridian_latitude(prev[0], prev[1], lon2, lat, edge)
                cur.append((edge, ylat))
                if len(cur) >= 2:
                    parts.append(cur)
                cur = [(-edge, ylat)]
        cur.append((lon, lat))
        prev = (lon, lat)
    if len(cur) >= 2:
        parts.append(cur)
    return parts


def animals_asked(animals, known):
    """(the animals asked for, as a set of the files' names with the spaces at their ends removed; the names
    asked for that the files do not have). ``animals`` is the text of the dialog (names separated by
    semicolons or line breaks) or a list of names, and ``known`` holds the files' own names. Names are
    compared with the spaces at their ends removed on both sides, and the text is matched against the files'
    names before it is cut at its semicolons: an animal named "Wolf 7; F" or " F12 ", or one with quotation
    marks of its own, could not be asked for until 2026-12-25 (independent review)."""
    have = set(a.strip() for a in known)
    found, unknown = set(), []

    def one(name):
        """The files' name that ``name`` stands for, or None."""
        name = name.strip()
        if name in have:
            return name
        bare = name.strip("'\"").strip()
        return bare if bare in have else None

    if not isinstance(animals, str):
        for a in animals or []:
            a = str(a).strip()
            if a:
                got = one(a)
                if got is None:
                    unknown.append(a)
                else:
                    found.add(got)
        return found, unknown
    tokens = re.split(r"([;\r\n]+)", animals)
    names = tokens[0::2]
    i = 0
    while i < len(names):
        if not names[i].strip():
            i += 1
            continue
        for j in range(len(names), i, -1):
            # the longest run of pieces that is one of the files' names: "Wolf 7; F" before "Wolf 7" and "F"
            got = one("".join(tokens[2 * i:2 * j - 1]))
            if got is not None:
                found.add(got)
                i = j
                break
        else:
            bare = names[i].strip().strip("'\"").strip()
            if bare and bare not in unknown:
                unknown.append(bare)
            i += 1
    return found, unknown


def cancel_words(dataset):
    """What to say after Cancel, by the kind of dataset. (One sentence served all three, and told the user
    of a study that its files would not be fetched again, which holds for a published dataset only.)"""
    import movebank_account as _acct

    src = (dataset or "").strip().strip('"')
    if os.path.isdir(src) or os.path.isfile(src):
        return "Cancelled. No output was written, and the files on disk are as they were."
    if _acct.parse_study(src):
        return ("Cancelled. No output was written. A study is fetched anew from Movebank at every run, so its "
                "file will be asked for again next time; a file that had not come whole was not kept.")
    return "Cancelled. Files already fetched stay in the download folder and are not fetched again next time."


def _day(d):
    """A date asked for, in words: the day, and the time when one was given."""
    if isinstance(d, datetime.datetime) and (d.hour or d.minute or d.second):
        return d.strftime("%Y-%m-%d %H:%M:%S")
    return d.strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
#  the tool
# ---------------------------------------------------------------------------
def check_output(path):
    """None when the output path can be written, else the reason."""
    import mahalanobis

    p = str(path or "").strip().replace("/", "\\").rstrip("\\")
    ws, name = os.path.split(p)
    if not name or not ws:
        return "Give the output as a feature class inside a file geodatabase."
    if not mahalanobis.is_gdb_workspace(ws):
        if mahalanobis.in_gdb_container(ws):
            return "Put the output directly in the geodatabase, not inside a feature dataset."
        return ("The output must be a feature class inside a file geodatabase (Movebank's field names "
                "are too long for a shapefile).")
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        return "The feature class name must start with a letter and hold only letters, digits and underscores."
    return None


def run(dataset, **kwargs):
    """Runs the tool (see ``_run``). Returns a dict: points, lines,
    doi, citation, folder."""
    import arcpy

    try:
        before = arcpy.env.autoCancelling
    except Exception:                                            # noqa: BLE001
        before = None
    made = []                          # the outputs this run has begun to write
    try:
        return _run(dataset, _made=made, **kwargs)
    except BaseException:
        # cancelled or failed while writing: half a set of points, or points without their lines, would
        # pass for the finished result, so what this run began is removed
        for path in made:
            G.discard_output(path)
        raise
    finally:
        _RUN["cancelled"] = _RUN["warn"] = None
        if before is not None:
            try:
                arcpy.env.autoCancelling = before
            except Exception:                                    # noqa: BLE001
                pass


def _run(dataset, output=OUT_BOTH, out_points=None, out_lines=None, animals=None, date_from=None,
         date_to=None, include_flagged=False, messages=None, accept_terms=False, fetch_other=False,
         _made=None):
    import arcpy
    import mahalanobis

    def say(text):
        if messages is not None:
            messages.addMessage(text)

    def warn(text):
        if messages is not None:
            messages.addWarningMessage(text)

    def step(percent, text):
        try:
            arcpy.SetProgressorLabel(text)
            arcpy.SetProgressorPosition(int(max(0, min(100, percent))))
        except Exception:                                        # noqa: BLE001
            pass

    def cancelled():
        try:
            return bool(arcpy.env.isCancelled)
        except Exception:                                        # noqa: BLE001
            return False

    _RUN["cancelled"], _RUN["warn"] = cancelled, warn
    output = output or OUT_BOTH
    if output not in OUTPUTS:
        raise MovebankError("The output must be one of: {}.".format("; ".join(OUTPUTS)))
    want_points = output in (OUT_BOTH, OUT_POINTS)
    want_lines = output in (OUT_BOTH, OUT_LINES)
    for want, path, what in ((want_points, out_points, "points"), (want_lines, out_lines, "track lines")):
        if want:
            if not path:
                raise MovebankError("Give the output feature class for the {}.".format(what))
            why = check_output(path)
            if why:
                raise MovebankError(why)
    if want_points and want_lines and str(out_points).lower() == str(out_lines).lower():
        raise MovebankError("The points and the track lines need different output names.")
    out_points = str(out_points).strip().replace("/", "\\").rstrip("\\") if want_points else None
    out_lines = str(out_lines).strip().replace("/", "\\").rstrip("\\") if want_lines else None
    if date_from and date_to and date_from > date_to:
        raise MovebankError("The first date is later than the last date.")
    only = set()                       # the animals asked for, as the files name them: set after the first pass

    try:
        arcpy.env.autoCancelling = False
    except Exception:                                            # noqa: BLE001
        pass
    arcpy.SetProgressor("step", "Finding the dataset...", 0, 100, 1)

    # ---- the files ---------------------------------------------------------
    src = (dataset or "").strip().strip('"')
    if not src:
        raise MovebankError("Name the dataset: the DOI of a dataset in the Movebank Data Repository, a "
                            "Movebank study (study 433126, which needs a Movebank sign-in), or a folder or "
                            "data file already on disk.")
    package = None
    references = []                    # every reference-data file of the dataset
    passed_over = []                   # files of the dataset that were not loaded, as (name, why)
    readme_path = None                 # the README fetched or written in this run
    disk = None                        # what the README beside files already on disk says they are
    import movebank_account as _acct
    study_id = None if (os.path.isdir(src) or os.path.isfile(src)) else _acct.parse_study(src)
    if study_id:
        # ---- a study in Movebank itself, read with the user's own account ----
        session = _acct.Session()
        rec = _acct.study_record(session, study_id)
        title = rec.get("name") or "study {}".format(study_id)
        say("Movebank study: {}".format(title))
        say("Study ID {}; license: {}; read with the Movebank account {}. Study page: {}".format(
            study_id, _acct.license_name(rec), session.user, _acct.STUDY_PAGE.format(study_id)))
        if rec.get("i_have_download_access") != "true":
            raise MovebankError(
                "The Movebank account {} may not download this study{}. Its owner decides who may: ask through "
                "the study's page, {}".format(
                    session.user, ", though it may see it" if rec.get("i_can_see_data") == "true" else "",
                    _acct.STUDY_PAGE.format(study_id)))
        try:
            n_fixes = int(float(rec.get("number_of_deployed_locations") or 0))
        except ValueError:
            n_fixes = 0
        say("Movebank lists {} animals and {} location fixes for it{}.".format(
            rec.get("number_of_individuals") or "?", n0(n_fixes) if n_fixes else "?",
            ", from {} to {}".format((rec.get("timestamp_first_deployed_location") or "")[:10],
                                     (rec.get("timestamp_last_deployed_location") or "")[:10])
            if rec.get("timestamp_first_deployed_location") else ""))
        if n_fixes > _acct.LARGE_STUDY and not (date_from or date_to):
            warn("That is a large study: the file of its {} fixes will be about {}, and fetching it can take a "
                 "long time. The tool can be cancelled at any time. A range of dates makes the request "
                 "smaller.".format(n0(n_fixes), size_words(n_fixes * _acct.BYTES_PER_FIX)))
        step(1, "Reading the study's license terms...")
        terms_raw = _acct.license_terms(session, study_id)
        terms_text = _acct.plain(terms_raw) if terms_raw else None
        if terms_raw:
            if not accept_terms:
                raise MovebankError(
                    "THE STUDY'S LICENSE TERMS HAVE NOT BEEN ACCEPTED, so nothing was fetched. Movebank hands "
                    "over a study only after the account has accepted its terms. Read them, and if you accept "
                    "them, check \"I have read and accept the study's license terms\" and run the tool again. "
                    "The terms:\n\n{}".format(terms_text))
            if not _acct.accept_terms(session, study_id, terms_raw):
                raise MovebankError("Movebank did not confirm that the study's license terms were accepted. "
                                    "Accept them on the study's page ({}) by starting a download there, then "
                                    "run the tool again.".format(_acct.STUDY_PAGE.format(study_id)))
            # the terms are printed with the acceptance: a run from a script, or from a dialog whose box
            # was checked beforehand, has otherwise accepted terms that nothing ever showed
            say("The study's license terms were accepted in the name of the Movebank account {}, as you "
                "asked. Movebank remembers that, and will not ask again unless the owner changes the "
                "terms. The terms that were accepted:\n\n{}".format(session.user, terms_text))
        anchor = out_points or out_lines
        folder = downloads_folder(anchor, os.path.basename(anchor),
                                  folder_ident({"source": "study", "study_id": study_id}))
        say("Fetching the study into {}.".format(folder))
        got = _acct.fetch_study(session, rec, folder, date_from, date_to, step, cancelled, say, terms_text)
        data_paths = [got["data"]]
        references = [got["reference"]] if got["reference"] else []
        readme_path = got["readme"]
        if not got.get("sensors_known", True):
            warn("Movebank's table of sensor types could not be read, so the sensor_type field, and the "
                 "sensor-type column of the file kept in the folder, hold Movebank's own number for each kind "
                 "of sensor in place of its name. Run the tool again later to have the names.")
        cite_study = _acct.citation(rec)
        package = {"source": "study", "study_id": study_id, "title": title, "doi": "",
                   "license": _acct.license_name(rec),
                   "license_url": _acct.LICENSE_URLS.get(rec.get("license_type") or "", ""),
                   "issued": "", "animals": rec.get("number_of_individuals") or "",
                   "locations": str(n_fixes) if n_fixes else "", "citation": cite_study, "paper": "", "papers": [],
                   "page": _acct.STUDY_PAGE.format(study_id),
                   # the investigator and the contact person are often the same: say it once
                   "owner": "; ".join(x for x in (
                       _acct.plain(rec.get("principal_investigator_name") or ""),
                       ("contact person " + _acct.plain(rec.get("contact_person_name") or ""))
                       if rec.get("contact_person_name") and _acct.plain(rec.get("contact_person_name") or "")
                       != _acct.plain(rec.get("principal_investigator_name") or "") else "") if x)}
        # The reference data are a second request, and the run goes on when it fails. The message named them
        # as kept all the same, and nothing said why sex and life stage were empty (tracker entries 111, 117).
        say("The study's data are kept in {} as Movebank sent them ({}), with {}a README that holds the study's "
            "terms of use.".format(folder, size_words(os.path.getsize(got["data"])),
                                   "the reference data about the animals and " if got["reference"] else ""))
        if not got["reference"]:
            warn("Movebank did not give the reference data about the study's animals when the tool asked for "
                 "them, so what comes from them (such as an animal's sex and life stage) is empty in the output. "
                 "The fixes are whole. Run the tool again later to have the reference data.")
    elif os.path.isdir(src) or os.path.isfile(src):
        folder = src if os.path.isdir(src) else os.path.dirname(src)
        if os.path.isdir(src):
            names = sorted(os.listdir(src))
            csvs = [os.path.join(src, n) for n in names if n.lower().endswith(".csv")]
            zips = [os.path.join(src, n) for n in names if n.lower().endswith(".csv.zip")]
            data_paths = [p for p in csvs if is_data_file(p)]
            refs = [p for p in csvs if "reference-data" in os.path.basename(p).lower()]
        else:
            zips = [src] if src.lower().endswith(".zip") else []
            data_paths = [src] if not zips and is_data_file(src) else []
            refs = [os.path.join(folder, n) for n in os.listdir(folder)
                    if n.lower().endswith(".csv") and "reference-data" in n.lower()]
        # A zipped data file (.csv.zip) is read inside the zip file. One with no location columns
        # (accelerometer data, say) is passed over: read to count its rows, it would take as long as the rest.
        for z in zips:
            inside = located_members(z)
            data_paths += inside
            if not inside:
                passed_over.append((os.path.basename(z), "a zip file with no Movebank data file that has "
                                                         "location columns"))
        if not data_paths:
            # a file in another encoding cannot be read at all, and was refused without a word of why
            odd = [os.path.basename(p) for p in (csvs if os.path.isdir(src) else [src])
                   if p.lower().endswith(".csv") and not_utf8(p)]
            raise MovebankError("{} holds no data file in Movebank's format (a CSV file, or a zipped one "
                                "named .csv.zip, with timestamp and individual-local-identifier "
                                "columns){}.{}".format(
                                    src, ": its zipped data {} no location columns".format(
                                        "file has" if len(passed_over) == 1 else "files have")
                                    if passed_over else "", " " + not_utf8_words(odd) if odd else ""))
        references = sorted(refs)
        say("Loading Movebank data already on disk: {}.{}".format(
            "; ".join(source_name(p) for p in data_paths),
            " A zipped file is read inside its zip file, without being unpacked."
            if any(isinstance(p, ZipMember) for p in data_paths) else ""))
        if passed_over:
            say("{} in the folder {} no location columns and {} not loaded: {}.".format(
                "1 zipped data file" if len(passed_over) == 1 else "{} zipped data files".format(len(passed_over)),
                "has" if len(passed_over) == 1 else "have", "was" if len(passed_over) == 1 else "were",
                "; ".join(n for n, _why in passed_over)))
        # The data files do not say which dataset they are. The README beside them does, when it is one
        # this tool wrote for a study or one the Movebank Data Repository publishes with a dataset.
        disk = describe_readme(read_readme(folder))
        readmes = readme_files(folder)
        if len(readmes) > 1:
            warn("The folder holds {} README files ({}), so it may hold the files of more than one dataset. What "
                 "the output's metadata say of the dataset (its description, its citation and its terms of use) "
                 "is read from the first of them by name, {}. If the data files are of another dataset, keep "
                 "each dataset in a folder of its own.".format(
                     n0(len(readmes)), "; ".join(readmes[:6]) + (" and more" if len(readmes) > 6 else ""),
                     readmes[0]))
        if disk and disk["kind"] == "study":
            say("The README beside {} says what {}: the Movebank study \"{}\" (study ID {}){}. A study is not "
                "a published dataset: its owner may have added to it or corrected it since.".format(
                    "it" if len(data_paths) == 1 else "them", "it is" if len(data_paths) == 1 else "they are",
                    disk["name"], disk["study_id"],
                    ", as this tool fetched it on {}".format(disk["fetched"]) if disk["fetched"] else ""))
        elif disk:
            say("The README beside {} says what {}: a dataset published in the Movebank Data Repository{}.".format(
                "it" if len(data_paths) == 1 else "them", "it is" if len(data_paths) == 1 else "they are",
                " (DOI {})".format(disk["doi"]) if disk["doi"] else ""))
        else:
            warn("No README beside the files says which dataset they are, so the output's metadata carries no "
                 "DOI or citation. Cite the dataset as its owner asks.")
    else:
        package = find_package(src)
        say("Dataset: {}".format(package["title"]))
        say("DOI {}; license: {}; published {}.".format(
            package["doi"] or "(none)", package["license"] or "(not stated)", package["issued"] or "(date not given)"))
        if package["animals"] or package["locations"]:
            say("The repository lists {} animals and {} locations for it.".format(
                package["animals"] or "?", n0(package["locations"]) if package["locations"].isdigit() else "?"))
        files = list_files(package)
        if package.get("repeated_files"):
            say("The repository lists {} of the dataset's files twice ({}). Each is loaded once.".format(
                n0(len(package["repeated_files"])), "; ".join(sorted(set(package["repeated_files"])))))
        data = [f for f in files if f["kind"] == "data"]
        # Zipped data files (.csv.zip). Until 2026-12-25 none was fetched, so a dataset that keeps its fixes
        # zipped could not be loaded (27 of the 449 published datasets) or was loaded in part. Each is looked
        # into first, by its first 64 KB: one with location columns is fetched and read inside the zip file;
        # one without (accelerometer data, mostly: 21.6 GB of them in the repository) is fetched only when
        # the user asks for the dataset's other files, and is named with its size otherwise.
        located, unlocated, unseen = [], [], []
        for i, f in enumerate(f for f in files if f["kind"] == "zipped"):
            if cancelled():
                raise Cancelled()
            step(1, "Looking into {}...".format(f["name"]))
            if i:
                time.sleep(PEEK_PAUSE)
            columns = peek_columns(f)
            if columns is None:
                unseen.append(f)
            (unlocated if columns is not None and not has_positions(columns) else located).append(f)
        if located:
            say("{} of the dataset's files {} with location columns{}: {}. {} fetched and read inside the zip "
                "file, without being unpacked.".format(
                    n0(len(located)), "is a zipped data file" if len(located) == 1 else "are zipped data files",
                    "" if not unseen else " or could not be looked into before fetching ({})".format(
                        "; ".join(f["name"] for f in unseen)),
                    files_words(located), "It is" if len(located) == 1 else "They are"))
        other = unlocated + [f for f in files if f["kind"] == "other"]
        why_not = dict((f["name"], "zipped data with no location columns") for f in unlocated)
        loadable = data + located
        if not loadable and not (fetch_other and other):
            raise MovebankError(
                "This dataset has no data file with locations to load: no CSV file in Movebank's format, and no "
                "zipped one with location columns. Its files are: {}.{}".format(
                    files_words(files) or "none",
                    " To fetch them all the same, check \"Also fetch the dataset's other files\"." if other else ""))
        wanted = loadable + [f for f in files if f["kind"] in ("reference", "readme")] + (other if fetch_other else [])
        anchor = out_points or out_lines
        folder = downloads_folder(anchor, os.path.basename(anchor), folder_ident(package))
        total = sum(f["size"] for f in wanted) or 1
        to_fetch = sum(f["size"] for f in wanted
                       if not (f["size"] and os.path.isfile(os.path.join(folder, _safe_name(f["name"])))
                               and os.path.getsize(os.path.join(folder, _safe_name(f["name"]))) == f["size"]))
        if to_fetch > LARGE_FETCH:
            warn("THIS IS A LARGE DATASET: {} are to be fetched{}. Fetching and reading it can take a long time. "
                 "The tool can be cancelled at any time: files that have come whole stay in the folder and are "
                 "not fetched again.".format(
                     size_words(to_fetch),
                     ", most of it zipped, and a zipped data file unpacks to many times its size as it is read"
                     if sum(f["size"] for f in located) * 2 > to_fetch else ""))
        say("Fetching {} ({}) into {}.".format(
            "1 file" if len(wanted) == 1 else "{} files".format(len(wanted)), size_words(total), folder))
        if other and not fetch_other:
            passed_over += [(f["name"], "not fetched: " + why_not[f["name"]]) for f in unlocated]
            say("{} of the dataset's files {} NOT fetched, because {} no locations to load: {}. Check \"Also "
                "fetch the dataset's other files\" to have {} in the folder too.{}".format(
                    n0(len(other)), "was" if len(other) == 1 else "were",
                    "it holds" if len(other) == 1 else "they hold",
                    "; ".join("{} ({}{})".format(f["name"], size_words(f["size"]),
                                                 ", " + why_not[f["name"]] if f["name"] in why_not else "")
                              for f in other[:20])
                    + ("; and {} more".format(n0(len(other) - 20)) if len(other) > 20 else ""),
                    "it" if len(other) == 1 else "them",
                    " The dataset's page: {}".format(package.get("page") or package.get("doi_url"))
                    if package.get("page") or package.get("doi_url") else ""))
        done = 0
        data_paths = []
        zip_paths = []
        kept = []
        for f in wanted:
            path, fetched = download_file(f, folder, step, cancelled, 2 + 28.0 * done / total, 28.0 * f["size"] / total)
            done += f["size"]
            if not fetched:
                say("{} is already in that folder at its full size, so it was not fetched again.".format(f["name"]))
            if f["kind"] == "data":
                data_paths.append(path)
            elif f in located:
                zip_paths.append((f, path))
            elif f["kind"] == "reference":
                references.append(path)
            elif f["kind"] == "readme":
                if readme_path is None:
                    readme_path = path
            else:
                kept.append(f)
        if kept:
            passed_over += [(f["name"], "kept in the folder, not loaded: " + why_not[f["name"]])
                            for f in kept if f["name"] in why_not]
            say("{} other {} of the dataset {} fetched as you asked and {} kept in the folder, not loaded: "
                "{}.".format(n0(len(kept)), "file" if len(kept) == 1 else "files",
                             "was" if len(kept) == 1 else "were", "is" if len(kept) == 1 else "are",
                             files_words(kept)))
        # A dataset can hold a CSV file that is no tracking file (a table of a paper's results, say). Until
        # 2026-12-25 one such file stopped the whole dataset, after its files had been fetched ("... is not a
        # Movebank data file"), while the same folder loaded from disk, where the files are chosen by their
        # columns. They are chosen by their columns here too, and the files passed over are named.
        others = [q for q in data_paths if not is_data_file(q)]
        if others:
            data_paths = [q for q in data_paths if q not in others]
            passed_over += [(os.path.basename(q), "a CSV file that is not a Movebank data file") for q in others]
            say("{} of the dataset's CSV files {} not in Movebank's data format (no timestamp and "
                "individual-local-identifier columns) and {} not loaded: {}. {} kept in the folder with the "
                "others.".format(n0(len(others)), "is" if len(others) == 1 else "are",
                                 "was" if len(others) == 1 else "were",
                                 "; ".join(os.path.basename(q) for q in others),
                                 "It is" if len(others) == 1 else "They are"))
        for f, path in zip_paths:
            inside = located_members(path)
            data_paths += inside
            if not inside:
                passed_over.append((f["name"], "a zip file with no Movebank data file that has location columns"))
                say("{} holds no Movebank data file with location columns and was not loaded. It is kept in "
                    "the folder with the others.".format(f["name"]))
        if not data_paths:
            raise MovebankError(
                "The dataset's files were fetched into {}, but none of them is a data file in Movebank's format "
                "(a CSV file with timestamp and individual-local-identifier columns, or a zipped one that also "
                "has location-long and location-lat columns), so no feature class was written. Its files are: "
                "{}.".format(folder, "; ".join(f["name"] for f in files)))
        if readme_path:
            say("The dataset's original files are kept in {}: the data, {}the README, which describes the "
                "study and its terms of use.".format(folder, "the reference data about the animals and tags, "
                                                     if references else ""))
        else:
            # said of every dataset, and one without a README was told to read it
            say("The dataset's original files are kept in {}: the data{}. The dataset has no README. Its page "
                "in the repository: {}".format(
                    folder, " and the reference data about the animals and tags" if references else "",
                    package.get("page") or package.get("doi_url") or REPO_SITE))

    # ---- first pass ---------------------------------------------------------
    sc = scan_files(data_paths, step, cancelled, 32, 23)
    say("The data {} {} rows: {} location fixes of {} animals{}{}.".format(
        "file holds" if len(data_paths) == 1 else "files hold", n0(sc.rows), n0(sc.located), n0(sc.animal_count()),
        ", from {} to {} (UTC)".format(sc.first[:10], sc.last[:10]) if sc.first and sc.last else "",
        "; {} rows are measurements without a location and are not loaded".format(n0(sc.rows - sc.located))
        if sc.rows > sc.located else ""))
    if sc.located == 0:
        raise MovebankError("The {} no location fixes, so there is nothing to load.{}".format(
            "files that were loaded hold" if passed_over else "dataset holds",
            " Not loaded: {}.".format("; ".join("{} ({})".format(n, why) for n, why in passed_over))
            if passed_over else ""))
    # Files on disk that come from more than one study: a folder made before 2026-12-25 can hold two
    # datasets loaded under one output name, and a folder of the user's own can hold anything. Every
    # Movebank data file names its study in each row.
    several = sorted(sc.studies.items(), key=lambda kv: (-kv[1], kv[0])) if package is None else []
    if len(several) > 1:
        warn("THE FILES COME FROM {} MOVEBANK STUDIES, loaded here as one dataset: {}. The README beside them "
             "describes one dataset, so the citation and the terms of use recorded with the output may not "
             "hold for all of the fixes. Put each study's files in a folder of its own and load them one at "
             "a time. The study_name field tells the fixes apart.".format(
                 n0(len(several)), "; ".join("{} ({} fixes)".format(nm, n0(k)) for nm, k in several[:12])
                 + ("; and {} more".format(n0(len(several) - 12)) if len(several) > 12 else "")))
    only, unknown = animals_asked(animals, sc.animals)
    if unknown:
        raise MovebankError("The dataset has no animal named {}. Its animals are: {}.".format(
            ", ".join(unknown), "; ".join(sorted(sc.animals))[:1500]))
    shared = sc.shared()
    if shared:
        names = sorted(shared)
        warn("{} animal {} in more than one of the studies ({}). Nothing in the files says that these are the "
             "same animals, so each is kept apart by its study{}. The study_name field tells them apart.".format(
                 n0(len(names)), "identifier occurs" if len(names) == 1 else "identifiers occur",
                 "; ".join(names[:20]) + ("; and {} more".format(n0(len(names) - 20)) if len(names) > 20 else ""),
                 ": one track line for each, with no sex or life stage, because the reference data do not "
                 "name the study of the animal they describe" if want_lines else ""))
    extras = extra_fields(sc)
    ref = read_references(references)

    # ---- the outputs ---------------------------------------------------------
    sr = mahalanobis.clean_sr(arcpy.SpatialReference(4326))
    core_fields = [(c, field_name(c)) for c in CORE]
    point_cursor = None
    point_names = []
    if want_points:
        if arcpy.Exists(out_points):
            arcpy.management.Delete(out_points)
        arcpy.management.CreateFeatureclass(os.path.dirname(out_points), os.path.basename(out_points), "POINT",
                                            has_m="DISABLED", has_z="DISABLED", spatial_reference=sr)
        if _made is not None:
            _made.append(out_points)
        spec = []
        for c, name in core_fields:
            if c == "timestamp":
                spec.append([name, "DATE", "Time of the fix (UTC)", None])
                spec.append(["timestamp_text", "TEXT", "Time of the fix (UTC), as text", 30])
            elif c in ("location-long", "location-lat"):
                spec.append([name, "DOUBLE", None, None])
            elif c == "visible":
                spec.append([name, "TEXT", "Visible (false = flagged as an outlier)", 5])
            else:
                spec.append([name, "TEXT", None, 40 if c == "event-id" else 255])
        for c, name, ftype, length in extras:
            spec.append([name, ftype, c, length])
        arcpy.management.AddFields(out_points, spec)
        point_names = [s[0] for s in spec]
        point_cursor = arcpy.da.InsertCursor(out_points, ["SHAPE@XY"] + point_names)

    tracks = {}                  # (study, animal) -> [times array, lons array, lats array, tags, sensors, taxon,
    #                              study]; the study is "" but for an identifier that studies share
    written = skipped_flag = skipped_animal = skipped_date = bad = flagged_written = 0
    animals_written = set()      # the animals of the fixes that were written, keyed as the tracks are
    first_when = last_when = None
    cut = [0]                    # text values shortened to fit their fields
    core_len = dict((c, 40 if c == "event-id" else 5 if c == "visible" else 255) for c in CORE)

    def fit(text, length):
        """``text`` made to fit a text field, and counted when it had to be cut. (A core value longer than its
        field, a study name of 300 characters, ended in the unexpected-error report; and a length counted in
        characters is too short for text beyond the Basic Multilingual Plane.)"""
        text, was_cut = G.fit_text(text, length)
        if was_cut:
            cut[0] += 1
        return text

    t_from = date_from if isinstance(date_from, datetime.datetime) else (
        datetime.datetime.combine(date_from, datetime.time.min) if date_from else None)
    t_to = _acct.end_of_day(date_to) if date_to else None
    epoch = datetime.datetime(1970, 1, 1)
    try:
        seen = 0
        for path in data_paths:
            f, rd = _reader(path)
            try:
                header = [c.strip() for c in next(rd, [])]
                idx = {c: i for i, c in enumerate(header)}
                n = len(header)
                ilat, ilon = idx.get("location-lat"), idx.get("location-long")
                if ilat is None or ilon is None:
                    continue
                ivis, ianimal, itime = idx.get("visible"), idx["individual-local-identifier"], idx["timestamp"]
                itag, isens = idx.get("tag-local-identifier"), idx.get("sensor-type")
                itax, istudy = idx.get("individual-taxon-canonical-name"), idx.get("study-name")
                core_idx = [idx.get(c) for c, _n in core_fields]
                extra_idx = [(idx.get(c), ftype, length) for c, _nm, ftype, length in extras]
                for row in rd:
                    seen += 1
                    if seen % 20000 == 0:
                        if cancelled():
                            raise Cancelled()
                        step(55 + 35.0 * seen / max(1, sc.rows), "Writing the fixes: {} of {} rows".format(
                            n0(seen), n0(sc.rows)))
                    if len(row) < n:
                        row = row + [""] * (n - len(row))
                    if row[ilat] == "" or row[ilon] == "":
                        continue
                    animal = row[ianimal]
                    if only and animal.strip() not in only:
                        skipped_animal += 1
                        continue
                    flagged = ivis is not None and row[ivis].strip().lower() == "false"
                    if flagged and not include_flagged:
                        skipped_flag += 1
                        continue
                    try:
                        lon, lat = float(row[ilon]), float(row[ilat])
                    except ValueError:
                        bad += 1
                        continue
                    when = parse_time(row[itime])
                    if when is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
                        bad += 1
                        continue
                    if (t_from and when < t_from) or (t_to and when > t_to):
                        skipped_date += 1
                        continue
                    if point_cursor is not None:
                        vals = [(lon, lat)]
                        for (c, _nm), i in zip(core_fields, core_idx):
                            v = row[i] if i is not None else ""
                            if c == "timestamp":
                                # the whole second: a geodatabase rounds a fraction, and 23:59:59.600 was
                                # written as the next day
                                vals.append(when.replace(microsecond=0))
                                vals.append(fit(v, 30) or None)
                            elif c == "location-long":
                                vals.append(lon)
                            elif c == "location-lat":
                                vals.append(lat)
                            else:
                                vals.append(fit(v, core_len[c]) or None)
                        for i, ftype, length in extra_idx:
                            v = row[i] if i is not None else ""
                            if v == "":
                                vals.append(None)
                            elif ftype == "LONG":
                                vals.append(int(v))
                            elif ftype == "DOUBLE":
                                vals.append(float(v))
                            else:
                                vals.append(fit(v, length))
                        point_cursor.insertRow(vals)
                    # what was written: its animals, its first and last time, its flagged fixes (the metadata
                    # and the warning gave those of the whole file, whatever animals and dates were asked for)
                    key = ((row[istudy].strip() if istudy is not None else "") if animal in shared else "", animal)
                    if animal.strip():
                        animals_written.add(key)
                    if first_when is None or when < first_when:
                        first_when = when
                    if last_when is None or when > last_when:
                        last_when = when
                    if flagged:
                        flagged_written += 1
                    # A fix whose animal is not named belongs to no track. Until 2026-12-25 all such fixes,
                    # of whatever tags, were joined into ONE line with an empty name (27,280 km in the
                    # reviewers' case) and counted as an animal. They stay among the points.
                    if want_lines and animal.strip():
                        t = tracks.get(key)
                        if t is None:
                            t = tracks[key] = [array.array("d"), array.array("d"), array.array("d"),
                                               [], [], "", ""]
                        t[0].append(round((when - epoch).total_seconds(), 3))
                        t[1].append(lon)
                        t[2].append(lat)
                        if itag is not None and row[itag] and row[itag] not in t[3]:
                            t[3].append(row[itag])
                        if isens is not None and row[isens] and row[isens] not in t[4]:
                            t[4].append(row[isens])
                        if itax is not None and row[itax] and not t[5]:
                            t[5] = row[itax]
                        if istudy is not None and row[istudy] and not t[6]:
                            t[6] = row[istudy]
                    written += 1
            finally:
                f.close()
    finally:
        if point_cursor is not None:
            del point_cursor

    # ---- the track lines ---------------------------------------------------------
    n_lines = single = 0
    if want_lines:
        step(91, "Building the track lines...")
        if arcpy.Exists(out_lines):
            arcpy.management.Delete(out_lines)
        arcpy.management.CreateFeatureclass(os.path.dirname(out_lines), os.path.basename(out_lines), "POLYLINE",
                                            has_m="DISABLED", has_z="DISABLED", spatial_reference=sr)
        if _made is not None:
            _made.append(out_lines)
        arcpy.management.AddFields(out_lines, [[nm, ft, alias, ln] for nm, alias, ft, ln, _d in LINE_FIELDS])
        wgs = arcpy.SpatialReference(4326)
        with arcpy.da.InsertCursor(out_lines, ["SHAPE@"] + [x[0] for x in LINE_FIELDS]) as cur:
            for k, key in enumerate(sorted(tracks, key=lambda sa: (sa[1], sa[0]))):
                if cancelled():
                    raise Cancelled()
                animal = key[1]
                times, lons, lats, tags, sensors, taxon, study = tracks[key]
                order = sorted(range(len(times)), key=times.__getitem__)
                pts, last = [], None
                for i in order:
                    p = (lons[i], lats[i])
                    if p != last:                       # repeated fixes at one spot add nothing to a line
                        pts.append(p)
                        last = p
                if len(pts) < 2:
                    single += 1
                    continue
                parts = _split_dateline(pts)
                if not parts:
                    single += 1
                    continue
                geom = arcpy.Polyline(arcpy.Array([arcpy.Array([arcpy.Point(x, y) for x, y in part])
                                                   for part in parts]), wgs)
                try:
                    km = geom.getLength("GEODESIC", "KILOMETERS")
                except Exception:                                # noqa: BLE001
                    km = None
                t0, t1 = times[order[0]], times[order[-1]]
                # the reference data name an animal with the spaces at its ends removed, and do not name its
                # study: an identifier that studies share gets no sex or life stage of an animal that may
                # be another
                info = {} if animal in shared else ref.get(animal.strip(), {})
                cur.insertRow([geom, fit(animal, 255), fit(taxon, 255) or None, fit("; ".join(tags), 255) or None,
                               fit("; ".join(sensors), 255) or None, fit(study, 255) or None, len(order),
                               epoch + datetime.timedelta(seconds=math.floor(t0)),
                               epoch + datetime.timedelta(seconds=math.floor(t1)),
                               (t1 - t0) / 86400.0, km, fit(info.get("sex") or "", 60) or None,
                               fit(info.get("life_stage") or "", 120) or None])
                n_lines += 1
                step(91 + 7.0 * (k + 1) / max(1, len(tracks)), "Building the track lines: {} of {}".format(
                    k + 1, len(tracks)))

    if _made is not None:
        del _made[:]                   # the outputs are whole: nothing that follows may remove them

    # ---- the report ---------------------------------------------------------
    left = []
    if skipped_flag:
        left.append("{} flagged as outliers by the data owner".format(n0(skipped_flag)))
    if skipped_animal:
        left.append("{} of animals that were not asked for".format(n0(skipped_animal)))
    if skipped_date:
        left.append("{} outside the dates asked for".format(n0(skipped_date)))
    if bad:
        left.append("{} whose coordinates or time could not be read".format(n0(bad)))
    if want_points:
        say("Wrote {} points to {}.".format(n0(written), out_points))
    if want_lines:
        say("Wrote {} track {} to {}, one for each animal, through its fixes in order of time.{}".format(
            n0(n_lines), "line" if n_lines == 1 else "lines", out_lines,
            " {} with fewer than two different locations {} no line.".format(
                "1 animal" if single == 1 else "{} animals".format(single), "has" if single == 1 else "have")
            if single else ""))
    if left:
        say("Left out: {}.".format("; ".join(left)))
    # A plain CSV file of a study, or one that other software wrote, can lack columns that Movebank's published
    # files have. Their fields were empty and nothing said so (tracker entry 99, as GBIF's Simple format).
    without = [field_name(c) for c in CORE if c not in sc.columns and c not in POSITIONS]
    if without and want_points and written:
        say("The data {} no column for {} of the standard fields, so {} empty in the points: {}.".format(
            "file has" if len(data_paths) == 1 else "files have", n0(len(without)),
            "it is" if len(without) == 1 else "they are", ", ".join(without)))
    if include_flagged and flagged_written:
        # counted as they are written: the count of the whole file was given, whatever was asked for
        warn("{} that the data owner flagged as {} included. {} \"visible\" field is false.".format(
            "1 fix" if flagged_written == 1 else "{} fixes".format(n0(flagged_written)),
            "an outlier was" if flagged_written == 1 else "outliers were",
            "Its" if flagged_written == 1 else "Their"))
    if cut[0]:
        warn("{} longer than {} and {} shortened to fit.".format(
            "1 text value was" if cut[0] == 1 else "{} text values were".format(n0(cut[0])),
            "its field" if cut[0] == 1 else "their fields", "was" if cut[0] == 1 else "were"))
    if sc.no_animal:
        warn("{} location {} no animal (the individual-local-identifier is empty). {} among the "
             "points{}, and {} not counted as an animal.".format(
                 n0(sc.no_animal), "fix names" if sc.no_animal == 1 else "fixes name",
                 "It is" if sc.no_animal == 1 else "They are",
                 ", in no track line" if want_lines else "", "is" if sc.no_animal == 1 else "are")
             if not only else
             "{} location {} no animal (the individual-local-identifier is empty). With animals named, {} "
             "left out.".format(n0(sc.no_animal), "fix names" if sc.no_animal == 1 else "fixes name",
                                "it was" if sc.no_animal == 1 else "they were"))
    if written == 0:
        # by what was left out: "No fixes matched the animals and dates asked for" was said of a file in
        # which no time could be read, with nothing asked for
        warn("No fix was written, so the output is empty: every location fix was left out ({}).{}".format(
            "; ".join(left), " Movebank writes a time as 2017-11-14 09:03:00.000 and a coordinate in decimal "
                             "degrees; a file that another program has saved again may write them otherwise."
            if bad else ""))
    cite = package["citation"] if package else ((disk or {}).get("citation") or None)
    if package:
        say("License: {}{}.".format(package["license"] or "not stated",
                                    " ({})".format(package["license_url"]) if package["license_url"] else ""))
        if cite:
            say("Cite this dataset as: " + cite)
        if package.get("source") == "study":
            say("Movebank strongly encourages users to make a reasonable attempt to contact a study's owner about "
                "the intended use of its data, and to offer co-authorship or other credit as appropriate.{} The "
                "study's page: {}".format(
                    " This study's owner: {}.".format(package["owner"]) if package.get("owner") else "",
                    package["page"]))
        if not cite and package.get("source") == "study":
            warn("The study gives no citation. Its page says who owns it and how to reach them: {} Movebank "
                 "asks that the owner be contacted about the intended use, and credited.".format(package["page"]))
        papers = package.get("papers") or []
        if len(papers) == 1:
            say("The data belong to the publication {}, which should be cited as well.".format(papers[0]))
        elif papers:
            say("The data belong to these publications, which should be cited as well: {}.".format(
                "; ".join(papers)))
        say("All use of Movebank data is subject to the dataset's license and to Movebank's general "
            "terms of use.{}".format(" Read the README in the download folder before using the data."
                                     if readme_path else ""))
    elif disk:
        if disk.get("license"):
            say("License, as the README gives it: {}.".format(disk["license"]))
        if cite:
            say("The README gives this citation for the data: " + cite)
        say("All use of Movebank data is subject to the dataset's license and to Movebank's general "
            "terms of use. Read the README in the folder before using the data.")

    # ---- metadata ---------------------------------------------------------
    asked = []
    if only:
        some = sorted(only)
        asked.append("the animal{} {}{}".format("" if len(some) == 1 else "s", "; ".join(some[:20]),
                                                "; and {} more".format(n0(len(some) - 20)) if len(some) > 20 else ""))
    if date_from or date_to:
        asked.append("fixes {}".format(
            "from {} to {}".format(_day(date_from), _day(date_to)) if date_from and date_to
            else "from {} on".format(_day(date_from)) if date_from else "up to {}".format(_day(date_to))))
    # the animals and the dates of what was written: those of the whole file were given, so that points of
    # 2 animals over 10 days were described as "of 9 animals, 2008-03-17 to 2010-05-19"
    summary = ("Created {} by the Movebank Animal Tracks tool from {}. {} location {} of {} {}{}. "
               "{}{}{}{}{}{}".format(
                   datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                   # (the account that read it is not named: Jeff, 27 December 2026)
                   ("the Movebank study \"{}\" (study ID {}; license {}; {}), read with a Movebank account. "
                    "A study is not a published dataset: its owner can change it".format(
                        package["title"], package["study_id"], package["license"], package["page"])
                    if package and package.get("source") == "study" else
                    "the published dataset \"{}\" (DOI {}; license {}) in the Movebank Data Repository".format(
                       package["title"], package["doi"] or "none", package["license"] or "not stated")
                    if package else "Movebank data files on disk ({}){}{}".format(
                        "; ".join(source_name(p) for p in data_paths),
                        ", which come from {} Movebank studies ({})".format(
                            n0(len(several)), "; ".join(nm for nm, _k in several[:12])) if len(several) > 1 else "",
                        "" if not disk
                        else ", which the README beside them names as the Movebank study \"{}\" (study ID {}{})".format(
                            disk["name"], disk["study_id"], "; fetched " + disk["fetched"] if disk["fetched"] else "")
                        if disk["kind"] == "study"
                        else ", which the README beside them names as a dataset published in the Movebank Data "
                             "Repository{}".format(" (DOI {})".format(disk["doi"]) if disk["doi"] else ""))),
                   n0(written), "fix" if written == 1 else "fixes",
                   n0(len(animals_written)), "animal" if len(animals_written) == 1 else "animals",
                   ", {} to {} (UTC)".format(first_when.strftime("%Y-%m-%d"), last_when.strftime("%Y-%m-%d"))
                   if first_when and last_when else "",
                   "Asked for: {}. ".format("; ".join(asked)) if asked else "",
                   "Left out: {}. ".format("; ".join(left)) if left else "",
                   "Fixes flagged as outliers were included ({}). ".format(n0(flagged_written))
                   if include_flagged and flagged_written else "",
                   "Files of the dataset that were NOT loaded: {}. ".format(
                       "; ".join("{} ({})".format(n, why) for n, why in passed_over)) if passed_over else "",
                   "{} of the fixes name no animal{}. ".format(
                       n0(sc.no_animal), " and are in no track line" if want_lines else "")
                   if sc.no_animal and not only else "",
                   "Original files: {}.".format(folder)))
    credits = cite or ("Movebank study \"{}\" ({}).".format(package["title"], package["page"])
                       if package and package.get("source") == "study" else "Movebank (https://www.movebank.org).")
    # The README of THIS dataset: the one fetched or written in this run. The download folder is named
    # for the output feature class, so it can also hold the README of a dataset loaded there earlier, and
    # that one must not lend its description and terms of use to this output. Only for files already on
    # disk, which name no README, is the folder searched.
    if package:
        readme = read_text_file(readme_path) if readme_path else None
    else:
        readme = read_readme(folder) if folder else None
    if readme:
        # no account's user name in the metadata, also from a README that an earlier version wrote
        import movebank_account as _acct_names
        readme = _acct_names.without_account(readme)
    terms = readme_terms(readme)
    limits = None
    if package or terms:
        limits = text_as_html(
            ("License: {}{}.\n\n".format(package["license"] or "not stated",
                                        " ({})".format(package["license_url"]) if package["license_url"] else "")
             if package else "")
            + ("Terms of use, from the dataset's README:\n\n" + terms + "\n\n" if terms else "")
            + "All use of data from Movebank is also subject to Movebank's general terms of use "
              "(https://www.movebank.org/cms/movebank-content/general-movebank-terms-of-use).")
    readme_html = ""
    if readme:
        # whose README it is: the one this tool writes for a study, the one the repository publishes with a
        # dataset, or (for files on disk whose README is neither) simply the one that was found
        kind = ("study" if package and package.get("source") == "study" else "published" if package
                else disk["kind"] if disk else "found")
        readme_html = ({"study": "<p><b>The README this tool wrote from the study's record at Movebank, with the "
                                 "study's terms of use:</b></p>",
                        "published": "<p><b>The dataset's README, as the Movebank Data Repository published "
                                     "it:</b></p>",
                        "found": "<p><b>The README found beside the files:</b></p>"}[kind]
                       + text_as_html(readme))
        say("The {} is recorded in the metadata of the output{}: the whole of it under "
            "Description, and its terms of use under Use Limitations. Right-click the layer and choose "
            "View Metadata to read it.".format(
                {"study": "README this tool wrote for the study, with its terms of use,",
                 "published": "dataset's README", "found": "README found beside the files"}[kind],
                "s" if want_points and want_lines else ""))
    if want_points:
        _stamp(out_points, "<p>Animal location fixes from Movebank. Each point is one fix: where a tagged "
               "animal was at one time, as its tag recorded it. The fields are the columns of Movebank's "
               "data file, described in the Movebank Attribute Dictionary. Coordinates are WGS 84 and "
               "times are UTC.</p>" + readme_html, summary, credits,
               [{"name": nm, "description": CORE_DESCRIPTIONS.get(nm, "")} for nm in point_names
                if CORE_DESCRIPTIONS.get(nm)]
               + [{"name": nm, "description": "The Movebank attribute \"{}\", as the data file gives it. See the "
                   "Movebank Attribute Dictionary for its definition.".format(c)} for c, nm, _t, _l in extras],
               messages, limits)
    if want_lines:
        _stamp(out_lines, "<p>Animal track lines from Movebank. Each line joins one animal's location fixes "
               "in order of time. A line shows the order of the fixes, not the path the animal took "
               "between them. Coordinates are WGS 84 and times are UTC.</p>" + readme_html, summary, credits,
               [{"name": nm, "description": d} for nm, _a, _t, _l, d in LINE_FIELDS], messages, limits)
    step(100, "Done: {} fixes{}.".format(n0(written), ", {} track lines".format(n0(n_lines)) if want_lines else ""))
    return {"points": out_points, "lines": out_lines, "written": written, "line_count": n_lines,
            "doi": package["doi"] if package else (disk or {}).get("doi", ""), "citation": cite or "",
            "folder": folder, "study_id": (package or {}).get("study_id", "") or (disk or {}).get("study_id", ""),
            "not_loaded": [n for n, _why in passed_over], "no_animal": sc.no_animal}


def describe_readme(text):
    """What a README beside Movebank files says the files are, or None when
    it does not say (or there is no README).

    Two READMEs are known. The one this tool writes beside a study it
    fetched gives {"kind": "study", "name", "study_id", "page", "fetched",
    "license", "citation"}. The one the Movebank Data Repository publishes
    with a dataset gives {"kind": "published", "citation", "doi"}."""
    if not text:
        return None
    m = re.match(r"\s*Movebank study: (.*)\nMovebank study ID: (\d+)\nStudy page: (\S+)", text)
    if m:
        when = re.search(r"^Fetched (\d{4}-\d{2}-\d{2})", text, flags=re.M)
        lic = re.search(r"^License: (.+)$", text, flags=re.M)
        cit = re.search(r"^Citation: (.*?)(?=^(?:Acknowledgements|Grants used|Taxa|Sensors|Study objective): "
                        r"|^-{5,}|\Z)", text, flags=re.M | re.S)
        return {"kind": "study", "name": m.group(1).strip(), "study_id": m.group(2), "page": m.group(3),
                "fetched": when.group(1) if when else "", "license": lic.group(1).strip() if lic else "",
                "citation": " ".join(cit.group(1).split()) if cit else "", "doi": ""}
    m = re.search(r"^Data package citation:[ \t]*\n(.+?)(?:\n[ \t]*\n|\Z)", text, flags=re.M | re.S)
    if m and "Movebank Data Repository" in text[:800]:
        citation = " ".join(m.group(1).split())
        # the repository's older READMEs write "doi:10.5441/..." where the newer write the address: read
        # by the address alone, their files on disk were reported without the DOI their README gives
        doi = re.search(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)(10\.5441/[^\s]+)", citation, flags=re.I)
        return {"kind": "published", "citation": citation, "doi": doi.group(1).rstrip(".") if doi else "",
                "license": ""}
    return None


def readme_files(folder):
    """The names of the README files in a folder that hold text, sorted. More than one means that the folder
    may hold more than one dataset: the first is read, and the run says so (the pass of 26 December 2026;
    until then the others were passed over without a word)."""
    try:
        names = sorted(n for n in os.listdir(folder)
                       if "readme" in n.lower() and not n.lower().endswith(".zip")
                       and os.path.isfile(os.path.join(folder, n)))
    except OSError:
        return []
    return [n for n in names if read_text_file(os.path.join(folder, n))]


def read_readme(folder):
    """The text of the dataset's README in a folder of Movebank files, or
    None when there is none (a folder of files downloaded by hand may
    have none). The first by name of those that hold text."""
    names = readme_files(folder)
    return read_text_file(os.path.join(folder, names[0])) if names else None


def read_text_file(path):
    """The text of a README file, or None."""
    try:
        with open(path, "rb") as f:
            text = f.read(400000).decode("utf-8", "replace")
    except OSError:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n").strip() or None


def readme_terms(text):
    """The Terms of Use section of a Movebank README, or None."""
    m = re.search(r"^[ \t]*Terms of Use[ \t]*\n(.*?)(?=\n[ \t]*-{5,}|\Z)", text or "", flags=re.S | re.M | re.I)
    terms = m.group(1).strip() if m else ""
    return terms or None


def text_as_html(text):
    """Plain text as the paragraphs of a metadata element: blank lines
    separate paragraphs, and single line breaks are kept."""
    import html as _html

    paras = [p.strip("\n") for p in re.split(r"\n[ \t]*\n", text) if p.strip()]
    return "".join("<p>{}</p>".format(_html.escape(p, quote=False).replace("\n", "<br/>")) for p in paras)


def _stamp(fc, description, summary, credits, fields, messages, limits=None):
    """Never raises: metadata is a courtesy, not the result."""
    try:
        import arcpy
        import tool_metadata

        md = arcpy.metadata.Metadata(fc)
        md.title = os.path.basename(fc)
        md.tags = "Movebank, animal tracking, telemetry, animal movement, Wildlife and Forestry Tools"
        md.summary = summary
        md.description = description
        md.credits = credits
        if limits:
            md.accessConstraints = limits
        md.save()
        tool_metadata.set_entity_and_fields(fc, entity="Movebank animal tracking data.", fields=fields,
                                            messages=messages)
    except Exception as e:                                       # noqa: BLE001
        if messages is not None:
            try:
                messages.addWarningMessage("Could not write the output's metadata: {}".format(e))
            except Exception:                                    # noqa: BLE001
                pass
