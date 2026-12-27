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

"""Movebank Animal Tracks (movebank_tracks.py and movebank_account.py): a
dataset published in the Movebank Data Repository, files already on disk,
and a study read with a Movebank account. Nothing here touches Movebank, any
account or the internet. A stand-in service on this computer answers in
Movebank's two forms with made-up animals; a guard stops any attempt to
reach another computer; the stored sign-in is replaced by a made-up one
("maria"), so Windows Credential Manager is never read. The fixes are laid
out so that every count, time and length is known beforehand.

In particular: a study's LICENSE TERMS are never accepted unless the caller
says the user has read and accepted them. The stand-in records every
request, and the suite checks that no request ever carries an acceptance
that was not asked for.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" movebank_tracks_test.py
"""
import base64
import datetime
import hashlib
import io
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
sys.path.insert(0, HERE)
import arcpy  # noqa: E402
import gbif_occurrences as G  # noqa: E402
import movebank_account as A  # noqa: E402
import movebank_tracks as M  # noqa: E402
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
    except BaseException as e:                                        # noqa: BLE001
        return e


def refused(name, fn, has):
    e = error_of(fn)
    check(name, isinstance(e, M.MovebankError) and has in str(e), "%s: %s" % (type(e).__name__, e))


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
    def __init__(self):
        self.now, self.slept = 9000.0, []

    def time(self):
        self.now += 0.001
        return self.now

    def sleep(self, seconds):
        self.slept.append(round(float(seconds), 3))
        self.now += float(seconds)


USER, PASSWORD = "maria", "not-a-real-password-9Z"
BASIC = "Basic " + base64.b64encode(("%s:%s" % (USER, PASSWORD)).encode()).decode()
UUID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
DOI = "10.5441/001/1.abc123"
HANDLE = "10255/move.1234"
CITE = "Lopez M. 2024. Data from: Pronghorn movements near Flagstaff. Movebank Data Repository. https://doi.org/" + DOI

# ---------------------------------------------------------------------------------------------------------
#  the made-up animals
# ---------------------------------------------------------------------------------------------------------
HEAD = ["event-id", "visible", "timestamp", "location-long", "location-lat", "eobs:battery-voltage", "gps:hdop", "comments",
        "empty-col", "argos:long-number", "sensor-type", "individual-taxon-canonical-name", "tag-local-identifier",
        "individual-local-identifier", "study-name"]


def fix(n, animal, tag, when, lon, lat, visible="true", volt="3700", hdop="1.5", note="", sensor="gps", long_no="12345678901234567890"):
    return [str(n), visible, when, str(lon), str(lat), volt, hdop, note, "", long_no, sensor, "Antilocapra americana", tag,
            animal, "Pronghorn movements near Flagstaff"]


# A1 walks north along the meridian of 111 W, from 35.00 N to 35.10 N, in half a day. The rows are out of order.
# One of its fixes was flagged as an outlier by the data's owner; one repeats the place of the fix before it.
FIXES = [
    fix(4, "A1", "T1", "2024-05-01 12:00:00.000", -111.0, 35.10, volt="3650", note="at the fence"),
    fix(1, "A1", "T1", "2024-05-01 00:00:00.000", -111.0, 35.00),
    fix(2, "A1", "T1", "2024-05-01 06:00:00.500", -111.0, 35.05),
    fix(3, "A1", "T1", "2024-05-01 09:00:00.000", -111.0, 35.05),
    fix(5, "A1", "T1", "2024-05-01 03:00:00.000", -111.0, 36.50, visible="false"),
    # B2 crosses the 180th meridian eastward, and carries two tags in turn
    fix(6, "B2", "T2", "2024-05-02 00:00:00.000", 179.5, 10.0),
    fix(7, "B2", "T3", "2024-05-02 01:00:00.000", -179.5, 10.0),
    fix(8, "B2", "T3", "2024-05-02 02:00:00.000", -179.0, 10.0),
    fix(9, "B2", "T3", "2024-05-02 01:30:00.000", "", "", sensor="acceleration"),          # a measurement with no place
    # C3 has one fix only
    fix(10, "C3", "T4", "2024-05-03 00:00:00.000", -111.5, 35.5),
    # three rows that cannot be read: a latitude of 95, a latitude that is not a number, a time that is missing
    fix(11, "A1", "T1", "2024-05-01 13:00:00.000", -111.0, 95.0),
    fix(12, "A1", "T1", "2024-05-01 14:00:00.000", -111.0, "north"),
    fix(13, "A1", "T1", "", -111.0, 35.2),
]


def csv_text(head, rows):
    import csv
    import io
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(head)
    w.writerows(rows)
    return b.getvalue()


DATA = csv_text(HEAD, FIXES).encode("utf-8")
REFERENCE = csv_text(["tag-id", "animal-id", "animal-taxon", "animal-sex", "animal-life-stage"],
                     [["T1", "A1", "Antilocapra americana", "f", "adult"], ["T2", "B2", "Antilocapra americana", "m", ""],
                      ["T3", "B2", "Antilocapra americana", "", "yearling"]]).encode("utf-8")
README = ("Movebank Data Repository\n\nPronghorn movements near Flagstaff\n\nData package citation:\n" + CITE + "\n\n"
          "-----------\nTerms of Use\nThis data file is licensed by the Creative Commons Zero (CC0 1.0) license.\n"
          "Please cite the data package.\n-----------\nData Attributes\nevent-id: An identifier.\n").encode("utf-8")
MERIDIAN_KM_0_1_DEGREE = 11.094          # a tenth of a degree of latitude at 35 N (110.94 km to the degree)
TERMS_HTML = (b"<html><body><p>License Terms for the study</p><p>You may use these data for research only &amp; must contact "
              b"the owner before publishing.</p></body></html>")


class FakeMovebank:
    """Both of Movebank's services: the Data Repository (no account) and direct-read (an account)."""

    def __init__(self, web):
        self.web = web
        api = web.url + "server/api/"
        self.item = {
            "uuid": UUID,
            "metadata": {"dc.title": [{"value": "Data from: Pronghorn movements near Flagstaff"}],
                         "dc.identifier.doi": [{"value": "doi:" + DOI}],
                         "dc.identifier.uri": [{"value": "https://datarepository.movebank.org/handle/" + HANDLE}],
                         "dc.rights": [{"value": "CC0 1.0"}],
                         "dc.rights.uri": [{"value": "http://creativecommons.org/publicdomain/zero/1.0/"}],
                         "mdr.citation.CSE": [{"value": CITE.replace("Movebank Data Repository", "<i>Movebank Data Repository</i>")}],
                         "dwc.ScientificName": [{"value": "Antilocapra americana"}], "sensor.name": [{"value": "GPS"}],
                         "dc.contributor.author": [{"value": "Lopez, M"}], "dc.date.issued": [{"value": "2024-03-01"}],
                         "mdr.animal.count": [{"value": "3"}], "mdr.location.count": [{"value": "12"}],
                         "mdr.study.id": [{"value": "433126"}], "dc.relation.isreferencedby": [{"value": "doi:10.1111/ecog.01234"}]},
            "_links": {"bundles": {"href": api + "core/items/%s/bundles" % UUID}}}
        self.files = [("Pronghorn movements near Flagstaff.csv", DATA), ("Pronghorn movements near Flagstaff-reference-data.csv", REFERENCE),
                      ("README.txt", README), ("map.pdf", b"%PDF not really")]
        self.found = [self.item]
        self.ranges = True                     # False: the whole file is sent whatever range is asked for
        self.peek_fails = False                # True: a request for a range of bytes is answered with an error
        web.answer("/server/api/discover/search/objects", handler=self.search)
        web.answer("/server/api/core/items/%s/bundles" % UUID, json={"_embedded": {"bundles": [
            {"name": "LICENSE", "_links": {"bitstreams": {"href": api + "core/bundles/lic/bitstreams"}}},
            {"name": "ORIGINAL", "_links": {"bitstreams": {"href": api + "core/bundles/orig/bitstreams"}}}]}})
        web.answer("/server/api/core/bundles/orig/bitstreams", handler=self.bitstreams)
        web.answer("/server/api/core/items/", handler=lambda q: self.item if q.path.endswith(UUID) else (404, {}, ""))
        web.answer("/content/", handler=self.content)
        # ---- direct-read
        self.terms_accepted = True
        self.access = "true"
        self.study = {"id": "433126", "name": "Pronghorn movements near Flagstaff", "license_type": "CUSTOM",
                      "license_terms": "Research use only.", "i_have_download_access": "true", "i_can_see_data": "true",
                      "number_of_deployed_locations": "12", "number_of_individuals": "3",
                      "timestamp_first_deployed_location": "2024-05-01 00:00:00.000",
                      "timestamp_last_deployed_location": "2024-05-03 00:00:00.000",
                      "principal_investigator_name": "Maria Lopez", "contact_person_name": "Maria Lopez",
                      "citation": "Lopez M (2024) Pronghorn movements. &lt;i&gt;Movebank&lt;/i&gt; study 433126.",
                      "acknowledgements": "", "grants_used": "", "taxon_ids": "Antilocapra americana", "sensor_type_ids": "GPS",
                      "study_objective": "To see where they go."}
        web.answer("/movebank/service/direct-read", handler=self.direct)

    def search(self, q):
        return {"_embedded": {"searchResult": {"_embedded": {"objects": [{"_embedded": {"indexableObject": i}} for i in self.found]},
                                               "page": {"totalElements": len(self.found)}}}}

    def bitstreams(self, q):
        page = int(q.one("page") or 0)                # two to a page, to see that every page is read
        some = self.files[page * 2:page * 2 + 2]
        out = {"_embedded": {"bitstreams": [{"name": n, "sizeBytes": len(b), "_links": {"content": {
            "href": self.web.url + "content/%d" % self.files.index((n, b))}}} for n, b in some]}, "_links": {}}
        if page * 2 + 2 < len(self.files):
            out["_links"]["next"] = {"href": self.web.url + "server/api/core/bundles/orig/bitstreams?size=100&page=%d" % (page + 1)}
        return out

    def content(self, q):
        body = self.files[int(q.path.rsplit("/", 1)[1])][1]
        asked = q.headers.get("range") or ""
        if asked and self.peek_fails:
            return 500, {}, ""
        if asked.startswith("bytes=") and self.ranges:
            first, last = asked[6:].split("-")
            piece = body[int(first):int(last) + 1]
            return 206, {"Content-Type": "application/octet-stream", "Accept-Ranges": "bytes",
                         "Content-Range": "bytes %s-%d/%d" % (first, int(first) + len(piece) - 1, len(body))}, piece
        return 200, {"Content-Type": "application/octet-stream"}, body

    def direct(self, q):
        if q.headers.get("authorization") != BASIC:
            return 401, {}, ""
        kind = q.one("entity_type")
        if kind == "study":
            rec = dict(self.study, i_have_download_access=self.access)
            return 200, {"Content-Type": "text/csv"}, csv_text(list(rec), [list(rec.values())]) if q.one("study_id") == "433126" \
                else "id,name\n"
        if kind == "tag_type":
            return 200, {}, "id,external_id,name\n653,gps,GPS\n2365683,acceleration,Acceleration\n"
        if kind == "individual":
            return 200, {}, ("id,local_identifier,taxon_canonical_name,sex,nick_name,ring_id,comments\n"
                             "1,A1,Antilocapra americana,f,Alba,,\n2,B2,Antilocapra americana,m,,,\n3,C3,Antilocapra americana,,,,\n")
        if kind == "deployment":
            return 200, {}, "id,animal_life_stage\nd1,adult\nd2,yearling\n"
        if kind == "event":
            if q.one("license-md5"):
                if q.one("license-md5") == hashlib.md5(TERMS_HTML).hexdigest():
                    self.terms_accepted = True
            if not self.terms_accepted:
                return 200, {"accept-license": "true", "Content-Type": "text/html"}, TERMS_HTML
            if q.one("attributes") == "timestamp":
                return 200, {}, "timestamp\n"
            head = ["event_id", "visible", "timestamp", "location_long", "location_lat", "sensor_type_id",
                    "individual_taxon_canonical_name", "tag_local_identifier", "individual_local_identifier", "deployment_id",
                    "eobs_battery_voltage"]
            rows = [[r[0], r[1], r[2], r[3], r[4], "2365683" if r[10] == "acceleration" else "653", r[11], r[12], r[13],
                     {"A1": "d1", "B2": "d2", "C3": "d3"}[r[13]], r[5]] for r in FIXES]
            return 200, {"Content-Type": "text/csv"}, csv_text(head, rows)
        return 400, {}, "unknown entity"


work = tempfile.mkdtemp(prefix="movebank_test_")
arcpy.env.overwriteOutput = True
gdb = arcpy.management.CreateFileGDB(work, "t.gdb")[0]
web = StandIn()
clock = Clock()
account = [(USER, PASSWORD)]
env_before = dict((k, os.environ.pop(k, None)) for k in ("MOVEBANK_USER", "MOVEBANK_PASSWORD"))


def fresh():
    web.forget()
    del clock.slept[:]
    account[0] = (USER, PASSWORD)
    return FakeMovebank(web)


points = [pointed(M, REPO=web.url + "server/api/", time=clock),
          pointed(A, SERVICE=web.url + "movebank/service/direct-read?"),
          pointed(G, _read_windows_credential=lambda target: account[0] if target == A.CREDENTIAL_TARGET else None)]
for p in points:
    p.__enter__()

# =========================================================================================================
#  1. small pieces
# =========================================================================================================
check("a column of Movebank's file as a field name",
      [M.field_name(c) for c in ("eobs:battery-voltage", "location-long", "3d-fix", "  gps:hdop ", "a" * 80)]
      == ["eobs_battery_voltage", "location_long", "f_3d_fix", "gps_hdop", "a" * 64])
check("a time as Movebank writes it, with its milliseconds; anything else is no time",
      (M.parse_time("2017-11-14 09:03:00.000"), M.parse_time("2017-11-14 09:03:00.250"), M.parse_time("2017-11-14 09:03:00"),
       M.parse_time("2017-11-14"), M.parse_time("2017-13-14 09:03:00.000"), M.parse_time(""), M.parse_time(None))
      == (datetime.datetime(2017, 11, 14, 9, 3), datetime.datetime(2017, 11, 14, 9, 3, 0, 250000),
          datetime.datetime(2017, 11, 14, 9, 3), None, None, None, None))
# (the cut is where the great circle through the two fixes meets the meridian, since 2026-12-25: to three decimal
# places of a degree it is where the straight line in degrees meets it, for steps as short as these)


def rounded(parts_):
    return [[(x_, round(y_, 3)) for x_, y_ in p_] for p_ in parts_]


def detour(a_, cut_, b_):
    """How much longer, in meters, the way from a_ to b_ through the cut point is than the geodesic between them."""
    def g(p_):
        return arcpy.PointGeometry(arcpy.Point(p_[0], p_[1]), arcpy.SpatialReference(4326))
    return (g(a_).angleAndDistanceTo(g(cut_), "GEODESIC")[1] + g(cut_).angleAndDistanceTo(g(b_), "GEODESIC")[1]
            - g(a_).angleAndDistanceTo(g(b_), "GEODESIC")[1])


parts = M._split_dateline([(179.5, 10.0), (-179.5, 10.0), (-179.0, 10.0)])
check("a track that crosses the 180th meridian is cut there, at the latitude where it crosses",
      rounded(parts) == [[(179.5, 10.0), (180.0, 10.0)], [(-180.0, 10.0), (-179.5, 10.0), (-179.0, 10.0)]]
      and parts[0][1][1] == parts[1][0][1], parts)
check("the cut point lies on the geodesic between the two fixes (the way through it is less than a centimeter longer)",
      len(parts) == 2 and abs(detour((179.5, 10.0), parts[0][-1], (-179.5, 10.0))) < 0.01,
      len(parts) == 2 and detour((179.5, 10.0), parts[0][-1], (-179.5, 10.0)))
parts = M._split_dateline([(-179.0, 0.0), (179.0, 2.0)])
check("and the other way round, with the crossing halfway between the two fixes",
      rounded(parts) == [[(-179.0, 0.0), (-180.0, 1.0)], [(180.0, 1.0), (179.0, 2.0)]]
      and len(parts) == 2 and abs(detour((-179.0, 0.0), parts[0][-1], (179.0, 2.0))) < 0.01, parts)
check("a track that does not cross it is one part", M._split_dateline([(10.0, 0.0), (20.0, 1.0)]) == [[(10.0, 0.0), (20.0, 1.0)]])
check("a study named in the ways people write it",
      [A.parse_study(s) for s in ("study 433126", "Study: 433126", "movebank study id=433126", "433126", "1234",
                                  "https://www.movebank.org/cms/webapp?gwt_fragment=page=studies,path=study433126", DOI, "")]
      == ["433126", "433126", "433126", "433126", None, "433126", None, None])
check("Movebank's answer in HTML as plain text, with what was escaped twice read properly",
      A.plain(TERMS_HTML) == "License Terms for the study\nYou may use these data for research only & must contact the owner "
                             "before publishing."
      and A.plain("Lopez M (2024) Tracks. &lt;i&gt;Movebank&lt;/i&gt; study.") == "Lopez M (2024) Tracks. Movebank study.", A.plain(TERMS_HTML))
check("a last date covers its whole day; a time of day is taken as given",
      A.end_of_day(datetime.date(2024, 5, 1)) == datetime.datetime(2024, 5, 1, 23, 59, 59, 999999)
      and A.end_of_day(datetime.datetime(2024, 5, 1)) == datetime.datetime(2024, 5, 1, 23, 59, 59, 999999)
      and A.end_of_day(datetime.datetime(2024, 5, 1, 6, 30)) == datetime.datetime(2024, 5, 1, 6, 30)
      and A._stamp(datetime.date(2024, 5, 1)) == "20240501000000000")
check("licenses in words", (A.license_name({"license_type": "CC_0"}), A.license_name({"license_type": "CUSTOM"}),
                           A.license_name({}), A.license_name({"license_type": "NEW"}))
      == ("CC0 1.0 Universal", "the owner's own terms", "not stated", "NEW"))
check("the output must be a feature class directly in a file geodatabase",
      M.check_output(os.path.join(gdb, "tracks")) is None and "Movebank's field names are too long for a shapefile" in M.check_output(r"C:\x\t.shp")
      and "must start with a letter" in M.check_output(os.path.join(gdb, "1 track")))
check("the terms-of-use section of a README is found, and stops at the line of dashes",
      M.readme_terms(README.decode()) == "This data file is licensed by the Creative Commons Zero (CC0 1.0) license.\nPlease cite the data package."
      and M.readme_terms("nothing of the kind") is None and M.readme_terms(None) is None, M.readme_terms(README.decode()))
check("the repository's README says which dataset the files are",
      M.describe_readme(README.decode()) == {"kind": "published", "citation": CITE, "doi": DOI, "license": ""}
      and M.describe_readme("just some notes") is None and M.describe_readme(None) is None, M.describe_readme(README.decode()))
check("plain text as paragraphs of metadata, with its own '<' kept as text",
      M.text_as_html("One\nline two\n\nTwo <b>") == "<p>One<br/>line two</p><p>Two &lt;b&gt;</p>", M.text_as_html("One\nline two\n\nTwo <b>"))

# files
disk = os.path.join(work, "on_disk")
os.makedirs(disk)
data_path = os.path.join(disk, "Pronghorn movements near Flagstaff.csv")
ref_path = os.path.join(disk, "Pronghorn movements near Flagstaff-reference-data.csv")
open(data_path, "wb").write(b"\xef\xbb\xbf" + DATA)                   # with the mark some programs put at the start
open(ref_path, "wb").write(REFERENCE)
open(os.path.join(disk, "notes.csv"), "w").write("a,b\n1,2\n")
check("which files are Movebank data files: the data, not the reference data, not another table",
      (M.is_data_file(data_path), M.is_data_file(ref_path), M.is_data_file(os.path.join(disk, "notes.csv")),
       M.is_data_file(os.path.join(disk, "none.csv"))) == (True, False, False, False))
check("the reference data: each animal's sex and life stage, the first one given",
      M.read_reference(ref_path) == {"A1": {"sex": "f", "life_stage": "adult"}, "B2": {"sex": "m", "life_stage": "yearling"}}
      and M.read_reference(os.path.join(disk, "none.csv")) == {}, M.read_reference(ref_path))
sc = M.scan_files([data_path], lambda p, t: None, lambda: False, 0, 1)
check("first reading of the data: 13 rows, 12 with a place, 1 flagged, three animals, first and last time",
      (sc.rows, sc.located, sc.flagged, sc.animals, sc.first, sc.last)
      == (13, 12, 1, {"A1": 8, "B2": 3, "C3": 1}, "2024-05-01 00:00:00.000", "2024-05-03 00:00:00.000"),
      (sc.rows, sc.located, sc.flagged, sc.animals, sc.first, sc.last))
extras = dict((c, (nm, ft, ln)) for c, nm, ft, ln in M.extra_fields(sc))
check("the other columns: whole numbers, decimals and text each get a field of their kind; an empty column gets none",
      extras.get("eobs:battery-voltage") == ("eobs_battery_voltage", "LONG", None) and extras.get("gps:hdop") == ("gps_hdop", "DOUBLE", None)
      and extras.get("comments") == ("comments", "TEXT", 12) and "empty-col" not in extras, extras)
check("the other columns: a whole number of 20 digits is not put in a field that cannot hold all its digits",
      extras.get("argos:long-number", ("", "", 0))[1] == "TEXT", "it becomes a %s field" % extras.get("argos:long-number", ("", "?"))[1])
bad = os.path.join(disk, "bad.csv")
open(bad, "w").write("timestamp,location-long,location-lat\n2024-01-01 00:00:00.000,1,2\n")
refused("a file without the animals' column is not a Movebank data file", lambda: M.scan_files([bad], lambda p, t: None, lambda: False, 0, 1),
        "bad.csv is not a Movebank data file: it has no individual-local-identifier column.")
os.remove(bad)

# =========================================================================================================
#  2. the Data Repository (no account)
# =========================================================================================================
mb = fresh()
found, total = M.search(text="pronghorn", taxon="Antilocapra", sensor="GPS", page=2, size=10)
q = web.asked("/server/api/discover/search/objects")[0]
check("search: only published data packages, with the words, the taxon, the sensor, the page and the size",
      (q.one("dsoType"), q.one("f.entityType"), q.one("query"), q.one("f.scientificName"), q.one("f.sensorName"), q.one("page"), q.one("size"))
      == ("ITEM", "Datapackage,equals", "pronghorn", "Antilocapra,contains", "GPS,equals", "2", "10")
      and q.headers.get("user-agent") == M.USER_AGENT and "authorization" not in q.headers, q.query)
d = found[0]
check("search: a data package as plain facts, the citation without its HTML",
      total == 1 and (d["uuid"], d["title"], d["doi"], d["doi_url"], d["license"], d["citation"], d["animals"], d["locations"], d["issued"])
      == (UUID, "Data from: Pronghorn movements near Flagstaff", DOI, "https://doi.org/" + DOI, "CC0 1.0", CITE, "3", "12", "2024-03-01"), d)
for form in (DOI, "doi:" + DOI, "https://doi.org/" + DOI, DOI + "/1", '"%s."' % DOI, UUID,
             "https://datarepository.movebank.org/handle/" + HANDLE):
    mb = fresh()
    check("a dataset named as %s is found" % form, M.find_package(form)["uuid"] == UUID)
mb = fresh()
mb.found = []
refused("a DOI the repository does not have", lambda: M.find_package("10.5441/001/1.zzz999"),
        "The Movebank Data Repository has no dataset with the DOI 10.5441/001/1.zzz999.")
refused("something that is no dataset at all", lambda: M.find_package("my tracks"), '"my tracks" is not a DOI of a dataset')
mb = fresh()
files = M.list_files(M.describe_item(mb.item))
check("the files of a dataset: every page of the list is read, and each file is known for what it is",
      [(f["name"], f["kind"], f["size"]) for f in files]
      == [("Pronghorn movements near Flagstaff.csv", "data", len(DATA)),
          ("Pronghorn movements near Flagstaff-reference-data.csv", "reference", len(REFERENCE)),
          ("README.txt", "readme", len(README)), ("map.pdf", "other", 15)], files)
dl = os.path.join(work, "dl")
os.makedirs(dl)
path, fetched = M.download_file(files[0], dl, lambda p, t: None, lambda: False, 0, 1)
check("a file is fetched whole, with no working file left", fetched and open(path, "rb").read() == DATA and os.listdir(dl) == [os.path.basename(path)])
n_before = len(web.asked("/content/"))
path, fetched = M.download_file(files[0], dl, lambda p, t: None, lambda: False, 0, 1)
check("a file already there at its full size is not fetched again", fetched is False and len(web.asked("/content/")) == n_before)
e = error_of(lambda: M.download_file(files[2], dl, lambda p, t: None, lambda: True, 0, 1))
check("cancelled while a file is fetched: no part of it is left", isinstance(e, M.Cancelled) and os.listdir(dl) == [os.path.basename(path)], os.listdir(dl))
for status, words in ((404, "The Movebank Data Repository has nothing at"), (403, "What was asked for may be under embargo or restricted by its owner."),
                      (500, "The Movebank Data Repository returned an error (500).")):
    web.forget()
    web.answer("/content/", status=status, body="no")
    refused("a file the repository answers %d for: said in words" % status,
            lambda: M.download_file(dict(files[2], url=web.url + "content/2"), dl, lambda p, t: None, lambda: False, 0, 1), words)
web.forget()
web.fail("/content/", "cut", body=DATA)
e = error_of(lambda: M.download_file(dict(files[0], name="cut.csv", url=web.url + "content/0"), dl, lambda p, t: None, lambda: False, 0, 1))
got = os.path.getsize(os.path.join(dl, "cut.csv")) if os.path.exists(os.path.join(dl, "cut.csv")) else None
check("a file cut off on its way is not kept as if it were whole: an error that says so, after a second try",
      isinstance(e, M.MovebankError) and "cut.csv was cut off on its way from the Movebank Data Repository, twice (" in str(e)
      and got is None and len(web.asked("/content/")) == 2 and os.listdir(dl) == [os.path.basename(path)],
      (repr(e), "%s of %s bytes were saved under the file's own name" % (got, len(DATA)), os.listdir(dl)))
web.forget()
web.fail("/content/", "cut", body=DATA, times=1)
web.answer("/content/", body=DATA)
cut_path, fetched = M.download_file(dict(files[0], name="cut.csv", url=web.url + "content/0"), dl, lambda p, t: None, lambda: False, 0, 1)
check("a file cut off once and whole the second time: the whole file is kept",
      fetched and open(cut_path, "rb").read() == DATA and len(web.asked("/content/")) == 2, len(web.asked("/content/")))
os.remove(cut_path)
web.forget()
web.fail("/content/", "cut stream", body=DATA)
e = error_of(lambda: M.download_file(dict(files[0], name="cut.csv", url=web.url + "content/0"), dl, lambda p, t: None, lambda: False, 0, 1))
check("a file sent in pieces with no length promised, and cut off: refused in the same words, and nothing kept",
      isinstance(e, M.MovebankError) and "was cut off on its way" in str(e) and os.listdir(dl) == [os.path.basename(path)], (repr(e), os.listdir(dl)))

# ---- a whole run from a DOI
N_RUN = [0]


def outs():
    N_RUN[0] += 1
    return os.path.join(gdb, "fixes_%02d" % N_RUN[0]), os.path.join(gdb, "tracks_%02d" % N_RUN[0])


def run(dataset, **kw):
    m = Msgs()
    op, ol = outs()
    kw.setdefault("out_points", op)
    kw.setdefault("out_lines", ol)
    try:
        r = M.run(dataset, messages=m, **kw)
    except BaseException as e:                                        # noqa: BLE001
        r = e
    return r, kw["out_points"], kw["out_lines"], m


def table(fc, fields):
    return [dict(zip(fields, row)) for row in arcpy.da.SearchCursor(fc, fields)]


def ls(folder):
    """The names in a folder; none when the folder is not there (a check then fails, and the suite goes on)."""
    return os.listdir(folder) if folder and os.path.isdir(folder) else []


def content(path, mode="rb", **kw):
    """A file's content; empty when the file is not there."""
    if not os.path.isfile(path):
        return b"" if "b" in mode else ""
    with open(path, mode, **kw) as f:
        return f.read()


mb = fresh()
r, op, ol, m = run("https://doi.org/" + DOI)
folder = os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_1_abc123")
check("published dataset: the run returns the outputs, the counts, the DOI, the citation and the folder of original files",
      isinstance(r, dict) and (r["points"], r["lines"], r["written"], r["line_count"], r["doi"], r["citation"], r["folder"])
      == (op, ol, 8, 2, DOI, CITE, folder), r)
check("published dataset: the data, the reference data and the README are kept; the file of another kind is not fetched",
      sorted(ls(folder)) == sorted(["Pronghorn movements near Flagstaff.csv", "Pronghorn movements near Flagstaff-reference-data.csv",
                                            "README.txt"]) and content(os.path.join(folder, "README.txt")) == README, ls(folder))
check("published dataset: the messages name it, its DOI, license and date, and what the file holds",
      m.has("Dataset: Data from: Pronghorn movements near Flagstaff") and m.has("DOI %s; license: CC0 1.0; published 2024-03-01." % DOI)
      and m.has("The data file holds 13 rows: 12 location fixes of 3 animals, from 2024-05-01 to 2024-05-03 (UTC); 1 rows are "
                "measurements without a location and are not loaded."), m.lines[:6])
check("published dataset: what was written and what was left out, and why",
      m.has("Wrote 8 points to " + op) and m.has("Wrote 2 track lines to " + ol) and m.has("1 animal with fewer than two different locations has no line.")
      and m.has("Left out: 1 flagged as outliers by the data owner; 3 whose coordinates or time could not be read."), m.lines)
check("published dataset: how to cite it, its license, and the publication it belongs to",
      m.has("Cite this dataset as: " + CITE) and m.has("License: CC0 1.0 (http://creativecommons.org/publicdomain/zero/1.0/).")
      and m.has("The data belong to the publication https://doi.org/10.1111/ecog.01234, which should be cited as well."), m.lines)
pf = ["SHAPE@XY", "event_id", "visible", "timestamp", "timestamp_text", "location_long", "location_lat", "sensor_type",
      "individual_local_identifier", "tag_local_identifier", "eobs_battery_voltage", "gps_hdop", "comments"]
pts = dict((x["event_id"], x) for x in table(op, pf))
check("points: the eight good fixes, each at its place (WGS 84)", sorted(pts, key=int) == ["1", "2", "3", "4", "6", "7", "8", "10"]
      and abs(pts["4"]["SHAPE@XY"][0] - -111.0) < 1e-8 and abs(pts["4"]["SHAPE@XY"][1] - 35.1) < 1e-8
      and arcpy.Describe(op).spatialReference.factoryCode == 4326, (sorted(pts, key=int), pts.get("4", {}).get("SHAPE@XY")))
x = pts.get("2", {})
# (a geodatabase's date field keeps whole seconds, so 06:00:00.500 is held there to the nearest second; the text
# field beside it is what keeps the file's own digits)
check("points: the time as a date field (to the second) AND as the file's own text, so the milliseconds are not lost",
      x.get("timestamp") is not None and abs((x["timestamp"] - datetime.datetime(2024, 5, 1, 6, 0, 0, 500000)).total_seconds()) <= 0.5
      and x.get("timestamp_text") == "2024-05-01 06:00:00.500", (x.get("timestamp"), x.get("timestamp_text")))
check("points: the other columns come through in fields of their kind",
      (pts["4"]["eobs_battery_voltage"], pts["4"]["gps_hdop"], pts["4"]["comments"], pts["1"]["comments"], pts["6"]["tag_local_identifier"])
      == (3650, 1.5, "at the fence", None, "T2") and "empty_col" not in [f.name for f in arcpy.ListFields(op)], pts["4"])
lf = ["SHAPE@", "individual_local_identifier", "tag_local_identifiers", "sensor_types", "fix_count", "first_fix", "last_fix",
      "duration_days", "length_km", "animal_sex", "animal_life_stage", "study_name"]
lines = dict((x["individual_local_identifier"], x) for x in table(ol, lf))
a1, b2 = lines.get("A1", {}), lines.get("B2", {})
check("lines: one for each animal with two places or more", sorted(lines) == ["A1", "B2"], sorted(lines))
check("lines: A1's fixes are joined in order of time, though the file had them out of order (south to north)",
      a1 and [round(p.Y, 2) for p in a1["SHAPE@"].getPart(0)] == [35.0, 35.05, 35.1] and a1["fix_count"] == 4,
      a1 and ([round(p.Y, 2) for p in a1["SHAPE@"].getPart(0)], a1["fix_count"]))
check("lines: A1's first and last fix, its half day, and its length over the ground (11.094 km, to 0.1 percent)",
      a1 and (a1["first_fix"], a1["last_fix"]) == (datetime.datetime(2024, 5, 1), datetime.datetime(2024, 5, 1, 12))
      and abs(a1["duration_days"] - 0.5) < 1e-9 and abs(a1["length_km"] - MERIDIAN_KM_0_1_DEGREE) < 0.011,
      a1 and (a1["first_fix"], a1["last_fix"], a1["duration_days"], a1["length_km"]))
check("lines: sex and life stage from the reference data; tags and sensors listed",
      a1 and (a1["animal_sex"], a1["animal_life_stage"], a1["tag_local_identifiers"], a1["sensor_types"]) == ("f", "adult", "T1", "gps")
      and (b2["animal_sex"], b2["animal_life_stage"], b2["tag_local_identifiers"]) == ("m", "yearling", "T2; T3"), (a1, b2))
check("lines: B2's line is in two parts, cut at the 180th meridian, and is 1.5 degrees of longitude long at 10 N (about 164 km)",
      b2 and b2["SHAPE@"].partCount == 2 and abs(b2["length_km"] - 1.5 * 111.32 * 0.98481) < 1.0, b2 and (b2["SHAPE@"].partCount, b2["length_km"]))
md = arcpy.metadata.Metadata(op)
check("metadata: the summary names the dataset; the credit is its citation; the README is in the description, its terms "
      "of use under Use Limitations", 'from the published dataset "Data from: Pronghorn movements near Flagstaff" (DOI %s; license CC0 1.0)' % DOI
      in (md.summary or "") and md.credits == CITE and "Data package citation:" in (md.description or "")
      and "Terms of use, from the dataset's README:" in (md.accessConstraints or "")
      and "Please cite the data package." in (md.accessConstraints or ""), (md.summary, md.credits))
check("published dataset: no sign-in is read or sent for a published dataset", all("authorization" not in a.headers for a in web.requests))
n_content = len(web.asked("/content/"))
r2, _op, _ol, m2 = run("doi:" + DOI, out_points=op, out_lines=ol, animals="A1; B2", include_flagged=True,
                       date_from=datetime.datetime(2024, 5, 1), date_to=datetime.datetime(2024, 5, 1))
check("a second run into the same outputs: the files are not fetched again, and the run says so",
      isinstance(r2, dict) and len(web.asked("/content/")) == n_content and m2.has("is already in that folder at its full size, so it was not fetched again."),
      (repr(r2)[:80], m2.lines[4:8]))
check("animals, dates and flagged fixes: only A1's fixes of the first of May (the whole day), the flagged one included and warned of",
      isinstance(r2, dict) and r2["written"] == 5 and r2["line_count"] == 1
      and m2.has("Left out: 1 of animals that were not asked for; 3 outside the dates asked for; 3 whose coordinates or time could not be read.")
      and m2.warned("1 fix that the data owner flagged as an outlier was included."), (repr(r2)[:120], m2.lines, m2.warnings))
r3, _a, _b, m3 = run(DOI, animals="A1; Z9")
check("an animal the dataset does not have: refused, with the animals it does have",
      isinstance(r3, M.MovebankError) and "The dataset has no animal named Z9. Its animals are: A1; B2; C3." in str(r3), repr(r3))
r4, op4, ol4, m4 = run(DOI, output=M.OUT_POINTS, out_lines=None)
check("points only: no lines are made", isinstance(r4, dict) and r4["lines"] is None and arcpy.Exists(op4) and r4["line_count"] == 0, repr(r4)[:120])

# ---- the independent review of 25 December 2026 (each of these failed on the engine as it was)
check("a DOI is read from the repository's record however the record writes it",
      [M.bare_doi(t) for t in ("doi:" + DOI, "https://doi.org/" + DOI, "http://dx.doi.org/" + DOI + ".", DOI, "", None)]
      == [DOI, DOI, DOI, DOI, "", ""], [M.bare_doi(t) for t in ("doi:" + DOI, "https://doi.org/" + DOI)])
mb = fresh()
mb.item["metadata"]["dc.identifier.doi"] = [{"value": "https://doi.org/" + DOI}]
d = M.describe_item(mb.item)
check("a record that writes its DOI as an address: the DOI is the bare one, and the link is not doubled",
      (d["doi"], d["doi_url"]) == (DOI, "https://doi.org/" + DOI), (d["doi"], d["doi_url"]))
r, op, ol, m = run(DOI)
check("a record that writes its DOI as an address: the dataset is found by its DOI and loaded",
      isinstance(r, dict) and r["written"] == 8 and r["doi"] == DOI and m.has("DOI %s; license: CC0 1.0" % DOI), repr(r)[:200])

mb = fresh()
mb.files.append(mb.files[0])                         # the repository lists the data file twice: same name, same size
r, op, ol, m = run(DOI)
ids = [x["event_id"] for x in table(op, ["event_id"])] if isinstance(r, dict) else []
check("a data file that the repository lists twice is loaded once: 8 points of 8 events, and the run says so",
      isinstance(r, dict) and r["written"] == 8 and len(ids) == 8 == len(set(ids))
      and m.has("The repository lists 1 of the dataset's files twice (Pronghorn movements near Flagstaff.csv). Each is loaded once."),
      (repr(r)[:120], len(ids), len(set(ids))))
check("a data file listed twice: fetched once", len(web.asked("/content/0")) == 1, len(web.asked("/content/0")))

mb = fresh()
mb.files.append(("Lopez_2024_stopovers.csv", b"site,days\nNorth,3\nSouth,5\n"))     # a table of a paper's results
r, op, ol, m = run(DOI)
check("a dataset with a CSV file that is no tracking file: the tracking file is loaded, and the other is named and kept",
      isinstance(r, dict) and r["written"] == 8 and r["not_loaded"] == ["Lopez_2024_stopovers.csv"]
      and m.has("1 of the dataset's CSV files is not in Movebank's data format (no timestamp and individual-local-identifier "
                "columns) and was not loaded: Lopez_2024_stopovers.csv. It is kept in the folder with the others.")
      and isinstance(r, dict) and os.path.isfile(os.path.join(r["folder"], "Lopez_2024_stopovers.csv")), (repr(r)[:200], m.lines[3:7]))
check("a CSV file that is no tracking file: the output's metadata names the file that was not loaded",
      isinstance(r, dict) and "Files of the dataset that were NOT loaded: Lopez_2024_stopovers.csv (a CSV file that is not a "
      "Movebank data file)." in (arcpy.metadata.Metadata(op).summary or ""), isinstance(r, dict) and arcpy.metadata.Metadata(op).summary)
mb = fresh()
mb.files = [("Lopez_2024_stopovers.csv", b"site,days\nNorth,3\n"), mb.files[2]]
r, op, ol, m = run(DOI)
check("a dataset whose only CSV file is no tracking file: refused in words that say so, and no output is left",
      isinstance(r, M.MovebankError) and "but none of them is a data file in Movebank's format" in str(r)
      and "Lopez_2024_stopovers.csv" in str(r) and not arcpy.Exists(op) and not arcpy.Exists(ol), repr(r)[:300])

REF_A = csv_text(["tag-id", "animal-id", "animal-sex", "animal-life-stage"], [["T1", "A1", "f", "adult"], ["T2", "B2", "", ""]]).encode("utf-8")
REF_B = csv_text(["tag-id", "animal-id", "animal-sex", "animal-life-stage"], [["T3", "B2", "m", "yearling"], ["T1", "A1", "m", "juvenile"]]).encode("utf-8")
mb = fresh()
mb.files[1] = ("Pronghorn movements near Flagstaff-reference-data.csv", REF_A)
mb.files.append(("Pronghorn movements near Flagstaff part 2-reference-data.csv", REF_B))
r, op, ol, m = run(DOI)
got = dict((x["individual_local_identifier"], (x["animal_sex"], x["animal_life_stage"]))
           for x in table(ol, ["individual_local_identifier", "animal_sex", "animal_life_stage"])) if isinstance(r, dict) else {}
check("two reference-data files: an animal described in the second has its sex and life stage; where both describe an "
      "animal, the first stands", got == {"A1": ("f", "adult"), "B2": ("m", "yearling")}, got)
two = os.path.join(work, "two_refs")
os.makedirs(two)
for name, body in (("tracks.csv", DATA), ("b-reference-data.csv", REF_B), ("a-reference-data.csv", REF_A)):
    open(os.path.join(two, name), "wb").write(body)
r, op, ol, m = run(two)
got = dict((x["individual_local_identifier"], (x["animal_sex"], x["animal_life_stage"]))
           for x in table(ol, ["individual_local_identifier", "animal_sex", "animal_life_stage"])) if isinstance(r, dict) else {}
check("two reference-data files in a folder on disk: both are read, in the order of their names",
      got == {"A1": ("f", "adult"), "B2": ("m", "yearling")}, got)

# ---- zipped data files (.csv.zip): looked into first, read inside the zip file, never unpacked (decision of 25 December 2026)
def zipped(name, body, method=zipfile.ZIP_DEFLATED):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", method) as z:
        z.writestr(name, body)
    return b.getvalue()


def many_fixes(n, animal="Z9", study="Pronghorn movements near Flagstaff"):
    """n fixes of one more animal, at places that do not repeat, so that the file does not shrink to nothing when zipped."""
    rows, k = [], 12345
    for i in range(n):
        k = (k * 1103515245 + 12345) % 2147483648
        lon = -112.0 + (k % 1000000) / 1000000.0
        k = (k * 1103515245 + 12345) % 2147483648
        lat = 34.0 + (k % 1000000) / 1000000.0
        row = fix(1000 + i, animal, "T9", "2024-06-%02d %02d:%02d:00.000" % (1 + i // 1440, (i // 60) % 24, i % 60), "%.6f" % lon, "%.6f" % lat)
        row[-1] = study
        rows.append(row)
    return rows


N_BIG = 12000
BIG = csv_text(HEAD, many_fixes(N_BIG)).encode("utf-8")
BIG_ZIP = zipped("Pronghorn movements near Flagstaff part 2.csv", BIG)
ACC_HEAD = ["event-id", "visible", "timestamp", "eobs:accelerations-raw", "sensor-type", "individual-taxon-canonical-name",
            "tag-local-identifier", "individual-local-identifier", "study-name"]
ACC = csv_text(ACC_HEAD, [[str(5000 + i), "true", "2024-05-01 00:%02d:00.000" % i, "1 2 3 4 5 6", "acceleration", "Antilocapra americana",
                           "T1", "A1", "Pronghorn movements near Flagstaff"] for i in range(40)]).encode("utf-8")
ACC_ZIP = zipped("Pronghorn movements near Flagstaff-acc.csv", ACC)
GPS_NAME, ACC_NAME = "Pronghorn movements near Flagstaff part 2.csv.zip", "Pronghorn movements near Flagstaff-acc.csv.zip"
check("the made-up zipped file is larger than the 64 KB that are looked into", len(BIG_ZIP) > 2 * 65536, len(BIG_ZIP))
check("a zip file's first 64 KB give the columns of the data file inside",
      getattr(M, "zip_head_columns", lambda h: None)(BIG_ZIP[:65536]) == HEAD, getattr(M, "zip_head_columns", lambda h: None)(BIG_ZIP[:65536]))
check("the columns of a data file that was stored in the zip file without being deflated",
      getattr(M, "zip_head_columns", lambda h: None)(zipped("a.csv", DATA, zipfile.ZIP_STORED)[:65536]) == HEAD)
check("bytes that are no zip file, a zip file that begins with another kind of file, and a piece too short for the first "
      "row give no columns, and no error",
      [M.zip_head_columns(x) for x in (b"PK\x03\x04 not really a zip file", b"", zipped("notes.txt", b"a,b\n1,2\n"),
                                       zipped("a.csv", DATA, zipfile.ZIP_STORED)[:60])] == [None, None, None, None]
      if hasattr(M, "zip_head_columns") else False)
check("a file has locations when it has the two location columns, and is no reference-data file",
      hasattr(M, "has_positions") and M.has_positions(HEAD) and not M.has_positions(ACC_HEAD) and not M.has_positions(None)
      and not M.has_positions(HEAD + ["animal-id"]))

mb = fresh()
mb.files.append((GPS_NAME, BIG_ZIP))
r, op, ol, m = run(DOI)
peeks = [a for a in web.asked("/content/4") if a.headers.get("range")]
check("a dataset with a zipped data file beside its CSV file: the zipped fixes are loaded with the others",
      isinstance(r, dict) and r["written"] == 8 + N_BIG and r["line_count"] == 3 and r["not_loaded"] == [], repr(r)[:200])
check("a zipped data file: the run says that it is fetched and read inside the zip file",
      m.has("1 of the dataset's files is a zipped data file with location columns: %s (%s). It is fetched and read inside the zip "
            "file, without being unpacked." % (GPS_NAME, G.size_words(len(BIG_ZIP)))), [x[:200] for x in m.lines if "zip" in x])
check("a zipped data file: it was looked into with ONE request for its first 64 KB, and then fetched once",
      len(peeks) == 1 and peeks[0].headers.get("range") == "bytes=0-65535" and len(web.asked("/content/4")) == 2,
      [a.headers.get("range") for a in web.asked("/content/4")])
check("a zipped data file: it is kept as it came and is NOT unpacked on disk",
      isinstance(r, dict) and sorted(ls(r["folder"])) == sorted([GPS_NAME, "Pronghorn movements near Flagstaff.csv",
                                                                           "Pronghorn movements near Flagstaff-reference-data.csv", "README.txt"])
      and content(os.path.join(r["folder"], GPS_NAME)) == BIG_ZIP, isinstance(r, dict) and ls(r["folder"]))
mb = fresh()
mb.files = [("Pronghorn movements near Flagstaff.csv.zip", zipped("Pronghorn movements near Flagstaff.csv", DATA)), mb.files[1], mb.files[2]]
r, op, ol, m = run(DOI)
check("a dataset that keeps its fixes in a zipped file only: loaded (it was refused before)",
      isinstance(r, dict) and r["written"] == 8 and r["line_count"] == 2
      and m.has("The data file holds 13 rows: 12 location fixes of 3 animals"), (repr(r)[:300], m.lines[:6]))

mb = fresh()
mb.files.append((ACC_NAME, ACC_ZIP))
r, op, ol, m = run(DOI)
check("a zipped data file with NO location columns: it is not fetched (one look at its first bytes, no more), and the run "
      "names it with its size and says how to have it",
      isinstance(r, dict) and r["written"] == 8 and r["not_loaded"] == [ACC_NAME] and len(web.asked("/content/4")) == 1
      and m.has("2 of the dataset's files were NOT fetched, because they hold no locations to load: %s (%s, zipped data with no "
                "location columns); map.pdf (15 bytes). Check \"Also fetch the dataset's other files\" to have them in the folder too."
                % (ACC_NAME, G.size_words(len(ACC_ZIP)))) and not m.warnings
      and isinstance(r, dict) and not os.path.exists(os.path.join(r["folder"], ACC_NAME)), (repr(r)[:200], [x[:300] for x in m.lines if "NOT" in x], m.warnings))
check("a zipped data file that was not fetched: the output's metadata names it, and not the PDF",
      isinstance(r, dict) and "Files of the dataset that were NOT loaded: %s (not fetched: zipped data with no location columns). " % ACC_NAME
      in (arcpy.metadata.Metadata(op).summary or ""), isinstance(r, dict) and arcpy.metadata.Metadata(op).summary)
mb = fresh()
mb.files.append((ACC_NAME, ACC_ZIP))
r, op, ol, m = run(DOI, fetch_other=True)
check("with the dataset's other files asked for: the zipped file without locations and the PDF are fetched and kept, and "
      "the fixes are loaded as before",
      isinstance(r, dict) and r["written"] == 8 and r["not_loaded"] == [ACC_NAME]
      and content(os.path.join(r["folder"], ACC_NAME)) == ACC_ZIP and os.path.isfile(os.path.join(r["folder"], "map.pdf"))
      and m.has("2 other files of the dataset were fetched as you asked and are kept in the folder, not loaded:"),
      (repr(r)[:300], [x[:200] for x in m.lines if "other" in x]))
mb = fresh()
mb.files = [(ACC_NAME, ACC_ZIP), mb.files[2]]
r, op, ol, m = run(DOI)
check("a dataset with no file that has locations: refused before anything is fetched, naming the files and their sizes, "
      "and saying how to fetch them all the same",
      isinstance(r, M.MovebankError) and "This dataset has no data file with locations to load" in str(r) and ACC_NAME in str(r)
      and "To fetch them all the same, check \"Also fetch the dataset's other files\"." in str(r)
      and [a for a in web.asked("/content/") if not a.headers.get("range")] == [] and not arcpy.Exists(op), repr(r)[:400])
r, op, ol, m = run(DOI, fetch_other=True)
there = os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_1_abc123")
check("the same dataset with its other files asked for: the files are fetched and kept, the run says that none holds "
      "locations, and no feature class is left",
      isinstance(r, M.MovebankError) and "The dataset's files were fetched into %s, but none of them is a data file" % there in str(r)
      and os.path.isfile(os.path.join(there, ACC_NAME)) and os.path.isfile(os.path.join(there, "README.txt"))
      and not arcpy.Exists(op) and not arcpy.Exists(ol), repr(r)[:400])

mb = fresh()
mb.files.append((GPS_NAME, BIG_ZIP))
mb.ranges = False
r, op, ol, m = run(DOI)
check("a repository that sends the whole file whatever range is asked for: the columns are still read, and the file loaded",
      isinstance(r, dict) and r["written"] == 8 + N_BIG, repr(r)[:200])
mb = fresh()
mb.files += [(GPS_NAME, BIG_ZIP), (ACC_NAME, ACC_ZIP)]
mb.peek_fails = True
r, op, ol, m = run(DOI)
check("zipped files that cannot be looked into beforehand: they are fetched to find out; the one with fixes is loaded, "
      "the one without is kept and named",
      isinstance(r, dict) and r["written"] == 8 + N_BIG and r["not_loaded"] == [ACC_NAME]
      and m.has("or could not be looked into before fetching (%s; %s)" % (GPS_NAME, ACC_NAME))
      and m.has("%s holds no Movebank data file with location columns and was not loaded. It is kept in the folder with the others." % ACC_NAME),
      (repr(r)[:300], [x[:260] for x in m.lines if "zip" in x]))
mb = fresh()
mb.files += [(GPS_NAME, BIG_ZIP), (ACC_NAME, ACC_ZIP), ("Pronghorn movements near Flagstaff-mag.csv.zip", ACC_ZIP)]
r, op, ol, m = run(DOI)
check("three zipped files: the looks into them are spaced, half a second apart", clock.slept.count(0.5) == 2, clock.slept)

mb = fresh()
mb.files.append((GPS_NAME, BIG_ZIP))
big = pointed(M, LARGE_FETCH=100000)
big.__enter__()
r, op, ol, m = run(DOI)
check("a fetch above the limit: the run WARNS before it fetches, and says that it can be cancelled",
      isinstance(r, dict) and m.warned("THIS IS A LARGE DATASET: %s are to be fetched, most of it zipped" % G.size_words(sum(len(b) for n, b in mb.files[:3]) + len(BIG_ZIP)))
      and m.warned("The tool can be cancelled at any time: files that have come whole stay in the folder and are not fetched again."), m.warnings)
r2, op2, ol2, m2 = run(DOI, out_points=op, out_lines=ol)
check("the same dataset again, its files already in the folder: no warning of a large fetch",
      isinstance(r2, dict) and not m2.warned("THIS IS A LARGE DATASET"), m2.warnings)
big.__exit__(None, None, None)

# ---- zipped data files in a folder on disk
zdisk = os.path.join(work, "zipped_on_disk")
os.makedirs(zdisk)
open(os.path.join(zdisk, "tracks.csv.zip"), "wb").write(zipped("tracks.csv", DATA))
open(os.path.join(zdisk, "README.txt"), "wb").write(README)
mb = fresh()
r, op, ol, m = run(zdisk)
check("a folder on disk whose data file is zipped: loaded, with nothing asked of Movebank and nothing unpacked",
      isinstance(r, dict) and r["written"] == 8 and web.requests == [] and sorted(os.listdir(zdisk)) == ["README.txt", "tracks.csv.zip"]
      and m.has("Loading Movebank data already on disk: tracks.csv.zip. A zipped file is read inside its zip file, without being unpacked."),
      (repr(r)[:200], m.lines[:2]))
r, op, ol, m = run(os.path.join(zdisk, "tracks.csv.zip"))
check("one zipped data file named as the dataset: loaded", isinstance(r, dict) and r["written"] == 8, repr(r)[:200])
open(os.path.join(zdisk, "acc.csv.zip"), "wb").write(ACC_ZIP)
r, op, ol, m = run(zdisk)
check("a folder with a zipped file that has no location columns beside the fixes: the fixes are loaded and the other is named",
      isinstance(r, dict) and r["written"] == 8 and r["not_loaded"] == ["acc.csv.zip"]
      and m.has("1 zipped data file in the folder has no location columns and was not loaded: acc.csv.zip."), (repr(r)[:200], m.lines[:3]))
only_acc = os.path.join(work, "only_acc")
os.makedirs(only_acc)
open(os.path.join(only_acc, "acc.csv.zip"), "wb").write(ACC_ZIP)
r, op, ol, m = run(only_acc)
check("a folder whose only data file is zipped and has no location columns: refused in words that say so",
      isinstance(r, M.MovebankError) and "holds no data file in Movebank's format" in str(r)
      and "its zipped data file has no location columns" in str(r), repr(r)[:300])
broken = os.path.join(work, "broken_zip")
os.makedirs(broken)
open(os.path.join(broken, "tracks.csv"), "wb").write(DATA)
open(os.path.join(broken, "more.csv.zip"), "wb").write(b"PK\x03\x04 not really a zip file")
r, op, ol, m = run(broken)
check("a zipped data file that cannot be opened: the run STOPS and names it, and leaves no output without its fixes",
      isinstance(r, M.MovebankError) and "more.csv.zip cannot be opened as a zip file" in str(r)
      and "whatever fixes it holds would be missing from the output" in str(r) and not arcpy.Exists(op), repr(r)[:300])
stored = bytearray(zipped("tracks.csv", DATA, zipfile.ZIP_STORED))
at = stored.index(b"2024-05-03 00:00:00.000") + 3
stored[at] = ord("5")                                # one character of the stored text changed: the file's check sum no longer fits
spoiled = os.path.join(work, "spoiled_zip")
os.makedirs(spoiled)
open(os.path.join(spoiled, "tracks.csv.zip"), "wb").write(bytes(stored))
r, op, ol, m = run(spoiled)
check("a zipped data file that is damaged inside: the run stops and names it, with no traceback and no output (it is not "
      "passed over as a file with no locations)",
      isinstance(r, M.MovebankError) and "tracks.csv.zip is damaged: it could not be read to its end" in str(r)
      and not arcpy.Exists(op) and not arcpy.Exists(ol), repr(r)[:300])
late = bytearray(BIG_ZIP)
for k in range(len(late) * 3 // 4, len(late) * 3 // 4 + 40):
    late[k] ^= 0xFF                                  # forty bytes spoiled three quarters of the way through
spoiled2 = os.path.join(work, "spoiled_late")
os.makedirs(spoiled2)
open(os.path.join(spoiled2, "tracks.csv.zip"), "wb").write(bytes(late))
r, op, ol, m = run(spoiled2)
check("a zipped data file whose damage lies far inside: found while the fixes are read, the run stops and names it",
      isinstance(r, M.MovebankError) and "tracks.csv.zip is damaged: it could not be read to its end" in str(r)
      and not arcpy.Exists(op) and not arcpy.Exists(ol), repr(r)[:300])

# ---- the folder of original files is named for the output AND the dataset
check("the part of the folder's name that says which dataset: the DOI without its 10.5441/001/, a study's ID, never a period",
      hasattr(M, "folder_ident") and [M.folder_ident(x) for x in (
          {"doi": "10.5441/001/1.4192t2j4"}, {"doi": "10.5441/001/1.4192t2j4_2"}, {"doi": "10.5441/001/1.5631hv19/2"},
          {"source": "study", "study_id": "433126"}, {"doi": "", "uuid": UUID}, {"doi": "10.1234/abc.def"})]
      == ["1_4192t2j4", "1_4192t2j4_2", "1_5631hv19_2", "433126", "0a1b2c3d", "abc_def"])
mb = fresh()
r, op, ol, m = run(DOI)
first = isinstance(r, dict) and r["folder"]
DOI2 = "10.5441/001/1.owls77"
OWL_FIXES = many_fixes(6, animal="OWL1", study="Owls of the Mogollon Rim")
README2 = README.replace(b"Pronghorn movements near Flagstaff", b"Owls of the Mogollon Rim").replace(DOI.encode(), DOI2.encode())
mb = fresh()
mb.item["metadata"]["dc.identifier.doi"] = [{"value": "doi:" + DOI2}]
mb.item["metadata"]["dc.title"] = [{"value": "Data from: Owls of the Mogollon Rim"}]
mb.files = [("Owls of the Mogollon Rim.csv", csv_text(HEAD, OWL_FIXES).encode("utf-8")), ("README.txt", README2)]
r2, op2, ol2, m2 = run(DOI2, out_points=op, out_lines=ol)
check("a second dataset loaded under the same output name: it has a folder of its own, named for the output and the dataset",
      isinstance(r2, dict) and first and r2["folder"] != first and os.path.basename(r2["folder"]) == os.path.basename(op) + "_1_owls77"
      and os.path.basename(first) == os.path.basename(op) + "_1_abc123", (first, isinstance(r2, dict) and r2["folder"]))
check("the first dataset's folder is as it was: its own data, and its own README",
      first and sorted(ls(first)) == sorted(["Pronghorn movements near Flagstaff.csv", "Pronghorn movements near Flagstaff-reference-data.csv",
                                                     "README.txt"]) and content(os.path.join(first, "README.txt")) == README,
      first and ls(first))
r3, op3, ol3, m3 = run(first) if first else (None, None, None, Msgs())
check("the first dataset's folder, loaded from disk: its own 8 fixes under its own DOI, and no warning of several studies",
      isinstance(r3, dict) and r3["written"] == 8 and r3["doi"] == DOI and not m3.warned("MOVEBANK STUDIES"), (repr(r3)[:200], m3.warnings))

# ---- a folder on disk whose files come from more than one study
mixed = os.path.join(work, "mixed")
os.makedirs(mixed)
open(os.path.join(mixed, "Pronghorn movements near Flagstaff.csv"), "wb").write(DATA)
open(os.path.join(mixed, "Owls of the Mogollon Rim.csv"), "wb").write(csv_text(HEAD, OWL_FIXES).encode("utf-8"))
open(os.path.join(mixed, "README.txt"), "wb").write(README2)
r, op, ol, m = run(mixed)
check("a folder whose files come from two studies: loaded, with a WARNING that names the studies and their fixes",
      isinstance(r, dict) and r["written"] == 14
      and m.warned("THE FILES COME FROM 2 MOVEBANK STUDIES, loaded here as one dataset: Pronghorn movements near Flagstaff (12 fixes); "
                   "Owls of the Mogollon Rim (6 fixes).")
      and m.warned("Put each study's files in a folder of its own and load them one at a time."), (repr(r)[:200], m.warnings))
check("a folder of two studies: the output's metadata says it",
      isinstance(r, dict) and "which come from 2 Movebank studies (Pronghorn movements near Flagstaff; Owls of the Mogollon Rim)"
      in (arcpy.metadata.Metadata(op).summary or ""), isinstance(r, dict) and arcpy.metadata.Metadata(op).summary)

# two fixes that name no animal, of two tags that were not on an animal, far from each other and from the rest
LOOSE = FIXES + [fix(14, "", "TB", "2024-05-04 00:00:00.000", -100.0, 30.0), fix(15, "  ", "TC", "2024-05-04 01:00:00.000", -90.0, 45.0)]
loose = os.path.join(work, "loose")
os.makedirs(loose)
open(os.path.join(loose, "tracks.csv"), "wb").write(csv_text(HEAD, LOOSE).encode("utf-8"))
r, op, ol, m = run(loose)
names = sorted((x["individual_local_identifier"] or "") for x in table(ol, ["individual_local_identifier"])) if isinstance(r, dict) else []
check("fixes that name no animal make no track line and are not counted as an animal; they stay among the points",
      isinstance(r, dict) and names == ["A1", "B2"] and r["line_count"] == 2 and r["written"] == 10 and r["no_animal"] == 2
      and m.has("The data file holds 15 rows: 14 location fixes of 3 animals"), (repr(r)[:200], names, m.lines[1:3]))
check("fixes that name no animal: the run warns of them, and the metadata says it",
      m.warned("2 location fixes name no animal (the individual-local-identifier is empty). "
               "They are among the points, in no track line, and are not counted as an animal.")
      and isinstance(r, dict) and "2 of the fixes name no animal and are in no track line." in (arcpy.metadata.Metadata(ol).summary or ""),
      m.warnings)
r, op, ol, m = run(loose, animals="A1")
check("fixes that name no animal, with animals named: left out with the other animals', and said",
      isinstance(r, dict) and r["line_count"] == 1 and m.warned("2 location fixes name no animal (the individual-local-identifier is empty). "
                                                               "With animals named, they were left out."), (repr(r)[:160], m.warnings))

# ---- files already on disk
open(os.path.join(disk, "README.txt"), "wb").write(README)
mb = fresh()
r, op, ol, m = run(disk)
check("files on disk, a folder: loaded with nothing asked of Movebank, and the README says which dataset they are",
      isinstance(r, dict) and r["written"] == 8 and r["doi"] == DOI and r["citation"] == CITE and web.requests == []
      and m.has("Loading Movebank data already on disk: Pronghorn movements near Flagstaff.csv.")
      and m.has("The README beside it says what it is: a dataset published in the Movebank Data Repository (DOI %s)." % DOI)
      and m.has("The README gives this citation for the data: " + CITE), (repr(r)[:150], m.lines[:4]))
# A README that this tool wrote for a study before 27 December 2026 names the account in two sentences. It can
# still be in a download folder, and it goes whole into the metadata of an output made from that folder.
OLD_README = ("Movebank study: Pronghorn movements near Flagstaff\nMovebank study ID: 433126\n"
              "Fetched 2026-12-01 10:15 with the Movebank account maria by the Movebank Animal Tracks tool of the Wildlife "
              "and Forestry Tools add-in for ArcGIS Pro, through Movebank's direct-read service.\nRows fetched: 13\n\n"
              "----------------------------------------------------------------------\nTerms of Use\n"
              "License: the owner's own terms\n"
              "The account maria accepted this study's license terms at Movebank before this download.\n"
              "----------------------------------------------------------------------\n")
bare = A.without_account(OLD_README)
check("an older README of a study: the account's name is taken out of its two sentences, and nothing else is changed",
      USER not in bare and "Fetched 2026-12-01 10:15 by the Movebank Animal Tracks tool of the Wildlife" in bare
      and "\nThe account that fetched the study accepted this study's license terms at Movebank before this download.\n" in bare
      and bare.count("\n") == OLD_README.count("\n") and A.without_account(README.decode()) == README.decode()
      and A.without_account(None) is None and A.without_account("") == "", bare)
old_folder = os.path.join(work, "older_readme")
os.makedirs(old_folder)
shutil.copy(data_path, old_folder)
open(os.path.join(old_folder, "README_study.txt"), "w", encoding="utf-8", newline="\n").write(OLD_README)
mb = fresh()
r, op, ol, m = run(old_folder)
md = arcpy.metadata.Metadata(op) if isinstance(r, dict) else None
held = ((md.description or "") + (md.accessConstraints or "") + (md.summary or "")) if md else ""
check("files on disk beside such an older README: the metadata holds the README and its terms, without the account's name",
      isinstance(r, dict) and r["written"] == 8 and USER not in held and "Movebank study ID: 433126" in held
      and "The account that fetched the study accepted this study's license terms" in (md.accessConstraints or "")
      and USER in content(os.path.join(old_folder, "README_study.txt"), "r", encoding="utf-8"),
      (repr(r)[:120], [s for s in held.split("<") if USER in s][:3]))
os.remove(os.path.join(disk, "README.txt"))
r, op, ol, m = run(' "%s" ' % data_path)
check("files on disk, one file and no README: loaded, with a warning that the output carries no DOI or citation",
      isinstance(r, dict) and r["written"] == 8 and r["doi"] == "" and m.warned("No README beside the files says which dataset they are")
      and arcpy.metadata.Metadata(op).credits == "Movebank (https://www.movebank.org).", (repr(r)[:150], m.warnings))
empty = os.path.join(work, "no_data")
os.makedirs(empty)
open(os.path.join(empty, "notes.csv"), "w").write("a,b\n1,2\n")
r, op, ol, m = run(empty)
check("a folder with no Movebank data file: refused", isinstance(r, M.MovebankError) and "holds no data file in Movebank's format" in str(r), repr(r))

# =========================================================================================================
#  3. a study, read with an account
# =========================================================================================================
mb = fresh()
account[0] = None
r, op, ol, m = run("study 433126")
check("study, no sign-in stored: refused with how to sign in, and Movebank is asked nothing",
      isinstance(r, M.MovebankError) and "needs a Movebank sign-in, and none is stored" in str(r) and web.requests == [], repr(r))
os.environ["MOVEBANK_USER"], os.environ["MOVEBANK_PASSWORD"] = "robot", "robot-pw"
check("no sign-in stored: the environment variables MOVEBANK_USER and MOVEBANK_PASSWORD are used instead", A.sign_in() == ("robot", "robot-pw"))
del os.environ["MOVEBANK_USER"], os.environ["MOVEBANK_PASSWORD"]

mb = fresh()
mb.terms_accepted = False
r, op, ol, m = run("study 433126")
check("study whose terms the account has not accepted: NOTHING is fetched, and the terms are shown to be read",
      isinstance(r, M.MovebankError) and "THE STUDY'S LICENSE TERMS HAVE NOT BEEN ACCEPTED, so nothing was fetched." in str(r)
      and "You may use these data for research only & must contact the owner before publishing." in str(r)
      and not arcpy.Exists(op) and not os.path.isdir(os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op)))
      and not os.path.isdir(os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_433126")), repr(r)[:200])
check("study whose terms are not accepted: no request carried an acceptance, and none asked for the data",
      all(a.one("license-md5") is None for a in web.requests) and mb.terms_accepted is False
      and not any(a.one("attributes") == "all" for a in web.requests), [a.query_text for a in web.requests])
r, op, ol, m = run("study 433126", accept_terms=True)
accepts = [a for a in web.requests if a.one("license-md5")]
check("study, with the user's acceptance given: the terms are accepted once, by the sum of the very text Movebank sent, "
      "and the run says in whose name", isinstance(r, dict) and len(accepts) == 1
      and accepts[0].one("license-md5") == hashlib.md5(TERMS_HTML).hexdigest()
      and m.has("The study's license terms were accepted in the name of the Movebank account maria, as you asked."),
      (repr(r)[:120], [a.query_text for a in accepts], m.lines[:5]))
check("study, with the user's acceptance given: the run PRINTS THE TERMS IT ACCEPTED, as Movebank sent them",
      m.has("The terms that were accepted:") and m.has("You may use these data for research only & must contact the owner "
                                                         "before publishing."), [x[:200] for x in m.lines if "accepted" in x])
folder = os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_433126")
stem = "Pronghorn_movements_near_Flagstaff_study_433126"
check("study: its data are written as a file in the form of Movebank's own, with reference data and a README",
      sorted(ls(folder)) == sorted([stem + ".csv", stem + "-reference-data.csv", "README_" + stem + ".txt"]), ls(folder))
head = content(os.path.join(folder, stem + ".csv"), "r", encoding="utf-8").split("\n")[0].strip().split(",")
check("study: the file's columns are named as in Movebank's files, with the sensor's name and the study's name added",
      head[:5] == ["event-id", "visible", "timestamp", "location-long", "location-lat"] and head[-2:] == ["sensor-type", "study-name"]
      and M.is_data_file(os.path.join(folder, stem + ".csv")), head)
check("study: the same fixes, lines and counts as from the published files",
      isinstance(r, dict) and (r["written"], r["line_count"], r["study_id"], r["doi"]) == (8, 2, "433126", ""), repr(r)[:200])
lines = dict((x["individual_local_identifier"], x) for x in table(ol, lf))
check("study: sex from the animals' records, life stage from their deployments, the sensor by name",
      (lines["A1"]["animal_sex"], lines["A1"]["animal_life_stage"], lines["A1"]["sensor_types"], lines["B2"]["animal_life_stage"])
      == ("f", "adult", "gps", "yearling"), lines.get("A1"))
readme = content(os.path.join(folder, "README_" + stem + ".txt"), "r", encoding="utf-8")
check("study: the README says what the study is, when and how it was fetched, and holds the terms that were accepted",
      readme.startswith("Movebank study: Pronghorn movements near Flagstaff\r\nMovebank study ID: 433126\r\n".replace("\r\n", "\n"))
      and "with the Movebank account of the person who ran the tool." in readme and "Rows fetched: 13" in readme
      and "You may use these data for research only & must contact the owner before publishing." in readme
      and "Citation: Lopez M (2024) Pronghorn movements. Movebank study 433126." in readme, readme[:300])
md = arcpy.metadata.Metadata(op)
check("study: the metadata names the study, and carries the terms under Use Limitations",
      'the Movebank study "Pronghorn movements near Flagstaff" (study ID 433126; license the owner\'s own terms;' in (md.summary or "")
      and "read with a Movebank account." in (md.summary or "")
      and "must contact the owner before publishing" in (md.accessConstraints or ""), md.summary)
kept_text = readme + (md.summary or "") + (md.description or "") + (md.accessConstraints or "") + (md.credits or "")
check("study: the account's user name is in the messages only: not in the README, not in the metadata (Jeff, 27 December 2026)",
      USER not in kept_text and "Pronghorn movements near Flagstaff" in (md.description or "")
      and m.has("The study's license terms were accepted in the name of the Movebank account maria, as you asked."),
      [s for s in kept_text.split("\n") if USER in s][:3])
check("study: the messages ask that the owner be contacted, and name the owner once",
      m.has("Movebank strongly encourages users to make a reasonable attempt to contact a study's owner")
      and m.has("This study's owner: Maria Lopez."), [s for s in m.lines if "owner" in s])
everything_written = m.everything() + readme + (md.summary or "") + (md.description or "") + (md.accessConstraints or "") + (md.credits or "")
check("study: the password is in no message, no file, no metadata, no web address",
      PASSWORD not in everything_written and all(PASSWORD not in a.target for a in web.requests)
      and PASSWORD not in content(os.path.join(folder, stem + ".csv"), "r", encoding="utf-8"))
check("study: every request to Movebank carried the sign-in, and went nowhere but Movebank's service",
      web.requests != [] and all(a.headers.get("authorization") == BASIC and a.path == "/movebank/service/direct-read" for a in web.requests),
      set(a.path for a in web.requests))

mb = fresh()
r, op, ol, m = run("433126", date_from=datetime.datetime(2024, 5, 2), date_to=datetime.datetime(2024, 5, 2))
ev = [a for a in web.requests if a.one("attributes") == "all"]
check("study with dates: Movebank is asked for those days only, the last one to its last moment; terms already accepted are not asked for again",
      isinstance(r, dict) and len(ev) == 1 and (ev[0].one("timestamp_start"), ev[0].one("timestamp_end")) == ("20240502000000000", "20240502235959999")
      and all(a.one("license-md5") is None for a in web.requests), [a.query_text for a in ev])
mb = fresh()
mb.access = "false"
r, op, ol, m = run("study 433126")
check("study the account may see but not download: refused, with where to ask",
      isinstance(r, M.MovebankError) and "The Movebank account maria may not download this study, though it may see it." in str(r)
      and A.STUDY_PAGE.format("433126") in str(r), repr(r))
mb = fresh()
r, op, ol, m = run("study 999999")
check("a study Movebank does not show the account", isinstance(r, M.MovebankError) and "Movebank has no study with the ID 999999 that the account maria can see." in str(r), repr(r))
mb = fresh()
account[0] = (USER, "wrong")
r, op, ol, m = run("study 433126")
check("Movebank does not accept the sign-in: said plainly, naming the account and not the password",
      isinstance(r, M.MovebankError) and "Movebank did not accept the sign-in of maria (401)." in str(r) and "wrong" not in str(r), repr(r))
mb = fresh()
mb.study["number_of_deployed_locations"] = "3000000"
r, op, ol, m = run("study 433126")
check("a large study with no dates given: warned of its size beforehand (3,000,000 fixes, about 544 MB)",
      m.warned("That is a large study: the file of its 3,000,000 fixes will be about 543.6 MB"), m.warnings)
mb = fresh()
web.forget()
half = csv_text(["event_id", "timestamp", "location_long", "location_lat", "individual_local_identifier"],
                [[str(i), "2024-05-01 00:%02d:00.000" % (i % 60), "-111.0", "35.0", "A1"] for i in range(400)]).encode()
web.fail(lambda q: q.one("attributes") == "all", "cut", body=half)
mb = FakeMovebank(web)
r, op, ol, m = run("study 433126")
folder = os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_433126")
kept = [n for n in (ls(folder) if os.path.isdir(folder) else []) if n.endswith(".csv") and "reference" not in n]
check("a study cut off on its way: the run does not load the part that came as if it were the whole study",
      isinstance(r, M.MovebankError) and "Movebank stopped sending the study part way" in str(r) and "so nothing was kept" in str(r)
      and not arcpy.Exists(op) and not arcpy.Exists(ol) and kept == [],
      "the run ended with %s, having written %s points; files kept: %s" % (
          repr(r) if isinstance(r, BaseException) else "no error", r.get("written") if isinstance(r, dict) else "no", kept))
mb = fresh()
web.forget()
web.fail(lambda q: q.one("attributes") == "all", "cut stream", body=half)
mb = FakeMovebank(web)
r, op, ol, m = run("study 433126")
folder = os.path.join(work, M.DOWNLOADS_FOLDER, os.path.basename(op) + "_433126")
kept = [n for n in (ls(folder) if os.path.isdir(folder) else []) if n.endswith(".csv") and "reference" not in n]
check("a study sent in pieces with no length promised, and cut off: refused in words, and nothing kept or loaded",
      isinstance(r, M.MovebankError) and "Movebank stopped sending the study after" in str(r) and "so nothing was kept" in str(r)
      and not arcpy.Exists(op) and not arcpy.Exists(ol) and kept == [], (repr(r), kept))


# cancelled, or failed, while the outputs are written: the points were whole, the lines were not begun
def stop_here(_pts):
    raise M.Cancelled()


mb = fresh()
with pointed(M, _split_dateline=stop_here):
    r, op, ol, m = run("https://doi.org/" + DOI)
check("cancelled while the track lines are built: no output is left under either name, the points included",
      isinstance(r, M.Cancelled) and not arcpy.Exists(op) and not arcpy.Exists(ol), (repr(r), arcpy.Exists(op), arcpy.Exists(ol)))

# ---- what is refused before anything is asked
mb = fresh()
for name, kw, words in (
        ("no dataset named", dict(dataset=""), "Name the dataset: the DOI of a dataset in the Movebank Data Repository"),
        ("an output that is not one of the three", dict(dataset=DOI, output="Everything"), "The output must be one of: Points and track lines; Points; Track lines."),
        ("dates the wrong way round", dict(dataset=DOI, date_from=datetime.datetime(2024, 6, 1), date_to=datetime.datetime(2024, 5, 1)),
         "The first date is later than the last date.")):
    ds = kw.pop("dataset")
    r, op, ol, m = run(ds, **kw)
    check("refused: %s" % name, isinstance(r, M.MovebankError) and words in str(r), repr(r))
m_ = Msgs()
e = error_of(lambda: M.run(DOI, out_points=os.path.join(gdb, "same"), out_lines=os.path.join(gdb, "SAME"), messages=m_))
check("refused: the same name for the points and the lines", isinstance(e, M.MovebankError) and "need different output names" in str(e), repr(e))
e = error_of(lambda: M.run(DOI, out_points=None, out_lines=os.path.join(gdb, "t"), messages=m_))
check("refused: no output named for the points", isinstance(e, M.MovebankError) and "Give the output feature class for the points." in str(e), repr(e))
check("refused: none of those asked Movebank anything", web.requests == [], web.requests)

# =========================================================================================================
#  4. the minor faults of the independent review (25 December 2026)
# =========================================================================================================
def tried(fn):
    try:
        return fn(), None
    except BaseException as e__:                                      # noqa: BLE001
        return None, e__


def fresh_with(register):
    """A clean stand-in with special answers: they are registered first, because the first answer that fits wins."""
    web.forget()
    del clock.slept[:]
    account[0] = (USER, PASSWORD)
    register()
    return FakeMovebank(web)


def folder_of(name, files):
    d = os.path.join(work, name)
    os.makedirs(d)
    for fname, body in files.items():
        with open(os.path.join(d, fname), "wb") as f_:
            f_.write(body if isinstance(body, bytes) else body.encode("utf-8"))
    return d


def summary_of(fc):
    return (arcpy.metadata.Metadata(fc).summary or "") if fc and arcpy.Exists(fc) else ""


SEARCH = "/server/api/discover/search/objects"
minor = folder_of("minor", {"Pronghorn movements near Flagstaff.csv": DATA, "README.txt": README})

# ---- the metadata's summary, with animals or dates asked for
fresh()
r, op, ol, m = run(minor)
s = summary_of(op)
check("metadata, nothing asked for: the fixes written, their animals and their dates",
      isinstance(r, dict) and "8 location fixes of 3 animals, 2024-05-01 to 2024-05-03 (UTC)." in s and "Asked for" not in s, s)
r, op, ol, m = run(minor, output="Points", animals="A1")
s = summary_of(op)
check("metadata, an animal asked for, points only: the animals and the dates of the points that were written, not of the whole file",
      isinstance(r, dict) and "4 location fixes of 1 animal, 2024-05-01 to 2024-05-01 (UTC)." in s and "Asked for: the animal A1." in s, s)
r, op, ol, m = run(minor, date_from=datetime.datetime(2024, 5, 2), date_to=datetime.datetime(2024, 5, 2))
s = summary_of(op)
check("metadata, dates asked for: the animals and the dates of what was written, for the points and for the lines",
      isinstance(r, dict) and "3 location fixes of 1 animal, 2024-05-02 to 2024-05-02 (UTC)." in s
      and "Asked for: fixes from 2024-05-02 to 2024-05-02." in s and summary_of(ol) == s, s)

# ---- the warning of flagged fixes counts those that were written
r, op, ol, m = run(minor, animals="B2", include_flagged=True)
check("flagged fixes asked for, none among the animal's own: no warning that any was included",
      isinstance(r, dict) and not m.warned("flagged as"), m.warnings)
r, op, ol, m = run(minor, animals="A1", include_flagged=True)
check("flagged fixes asked for: the warning counts the ones in the output",
      isinstance(r, dict) and m.warned('1 fix that the data owner flagged as an outlier was included. Its "visible" field is false.'), m.warnings)

# ---- animals of two studies that share an identifier
OWL_A1 = many_fixes(6, animal="A1", study="Owls of the Mogollon Rim")
two = folder_of("two_studies", {"Pronghorn movements near Flagstaff.csv": DATA, "Owls of the Mogollon Rim.csv": csv_text(HEAD, OWL_A1),
                                "Pronghorn movements near Flagstaff-reference-data.csv": REFERENCE})
r, op, ol, m = run(two)
rows = table(ol, ["individual_local_identifier", "study_name", "fix_count", "animal_sex"]) if isinstance(r, dict) else []
a1s = sorted((x["study_name"], x["fix_count"], x["animal_sex"]) for x in rows if x["individual_local_identifier"] == "A1")
check("two studies with an animal of the same identifier: a track line for each study's animal, never one line through both",
      a1s == [("Owls of the Mogollon Rim", 6, None), ("Pronghorn movements near Flagstaff", 4, None)]
      and isinstance(r, dict) and r["line_count"] == 3, (a1s, repr(r)[:160]))
check("two studies with an animal of the same identifier: the run names the identifier, counts the animals by study, "
      "and gives the shared one no sex from reference data that do not say whose it is",
      m.warned("1 animal identifier occurs in more than one of the studies (A1).") and m.has("location fixes of 4 animals")
      and [x["animal_sex"] for x in rows if x["individual_local_identifier"] == "B2"] == ["m"]
      and "location fixes of 4 animals" in summary_of(op), (m.warnings, m.lines[:3], summary_of(op)[:300]))

# ---- an answer that is cut off while it is read
import json as json_                                                  # noqa: E402
nothing_found = json_.dumps({"_embedded": {"searchResult": {"_embedded": {"objects": []}, "page": {"totalElements": 0}}}}).encode()
mb = fresh_with(lambda: web.fail(SEARCH, "cut", body=nothing_found + b" " * 600, times=1))
got, e = tried(lambda: M.find_package(DOI))
check("an answer of the repository cut off part way: asked again, and the dataset is found",
      e is None and bool(got) and got["doi"] == DOI and len(web.asked(SEARCH)) == 2, (repr(e), len(web.asked(SEARCH))))
mb = fresh_with(lambda: web.fail(SEARCH, "cut", body=nothing_found + b" " * 600))
got, e = tried(lambda: M.find_package(DOI))
check("an answer of the repository cut off every time: three tries, then words about it, and no wait after the last try",
      isinstance(e, M.MovebankError) and "was cut off" in str(e) and len(web.asked(SEARCH)) == 3 and clock.slept == [2.0, 5.0],
      (repr(e), len(web.asked(SEARCH)), clock.slept))
mb = fresh_with(lambda: web.fail(lambda q: q.one("entity_type") == "study", "cut", body=b"id,name\n433126,Pronghorn\n" + b" " * 600))
r, op, ol, m = run("study 433126")
check("an answer of Movebank's own service cut off part way: said in words, not left as an unexpected error",
      isinstance(r, M.MovebankError) and "Movebank stopped answering" in str(r), repr(r))

# ---- a server that asks for a pause, or is in trouble
mb = fresh_with(lambda: web.answer(SEARCH, status=429, body="slow down", headers={"Retry-After": "120"}))
got, e = tried(lambda: M.find_package(DOI))
check("the repository asks for a pause (429, for 120 seconds): not asked again, no wait, and the time it asks for is said",
      isinstance(e, M.MovebankError) and "asks for a pause" in str(e) and "2 minutes" in str(e) and len(web.requests) == 1
      and clock.slept == [], (repr(e), len(web.requests), clock.slept))
mb = fresh_with(lambda: web.answer(SEARCH, status=500, body="no"))
got, e = tried(lambda: M.find_package(DOI))
check("the repository in trouble (500) every time: three tries, and no wait after the last",
      isinstance(e, M.MovebankError) and "returned an error (500)" in str(e) and len(web.requests) == 3 and clock.slept == [2.0, 5.0],
      (repr(e), len(web.requests), clock.slept))
mb = fresh_with(lambda: web.answer(SEARCH, status=503, body="busy", headers={"Retry-After": "30"}, times=1))
got, e = tried(lambda: M.find_package(DOI))
check("the repository busy (503) and asking for 30 seconds: the tool waits what is asked, then finds the dataset",
      e is None and bool(got) and got["doi"] == DOI and clock.slept == [30.0], (repr(e), clock.slept))
mb = fresh_with(lambda: web.answer(SEARCH, status=503, body="busy", headers={"Retry-After": "3600"}))
got, e = tried(lambda: M.find_package(DOI))
check("the repository busy and asking for an hour: the tool stops there and asks nothing more",
      isinstance(e, M.MovebankError) and "asks for a pause" in str(e) and len(web.requests) == 1 and clock.slept == [],
      (repr(e), len(web.requests), clock.slept))
mb = fresh_with(lambda: web.answer(SEARCH, status=503, body="busy", headers={"Retry-After": "30"}, times=1))
r, op, ol, m = run(DOI)
check("a busy repository that asks for 30 seconds, during a run: the run says that it waits, waits a second at a time so that "
      "Cancel can end the wait, and then goes on",
      isinstance(r, dict) and m.warned("is busy and asks for 30 seconds") and clock.slept.count(1.0) >= 30,
      (repr(r)[:160], m.warnings, clock.slept[:5]))
state_, wait_ = getattr(M, "_RUN", None), getattr(M, "_wait", None)
check("after a run the engine keeps no hold on the run's Cancel or its messages",
      state_ is not None and state_["cancelled"] is None and state_["warn"] is None, state_)
e = None
if state_ is not None and wait_ is not None:
    state_["cancelled"] = lambda: True
    e = error_of(lambda: wait_(30))
    state_["cancelled"] = None
check("Cancel during such a wait ends it", isinstance(e, M.Cancelled), repr(e))
mb = fresh_with(lambda: web.answer(SEARCH, status=422, body="{}"))
got, e = tried(lambda: M.search("Pronghorn (Antilocapra"))
check("a search text the repository cannot read (422): said in words that can be acted on, and not asked again",
      isinstance(e, M.MovebankError) and "could not read the search text" in str(e) and len(web.requests) == 1 and clock.slept == [],
      (repr(e), len(web.requests), clock.slept))
# ---- text a user typed is only ever text (Jeff, 26 December 2026)
typed = ('Data from: Study "Pronghorn [ID 12]" -migration +GPS AND (Antilocapra*) black-backed OR 10.5441/001\\x '
         'NOT ~2 a&&b c||d ^3 {e} what?')
check("search text: the search's own signs go as spaces, a word loses the + or - it starts with, AND OR NOT go in small letters",
      M.search_words(typed) == "Data from Study Pronghorn ID 12 migration GPS and Antilocapra black-backed or 10.5441 001 x "
                               "not 2 a b c d 3 e what", M.search_words(typed))
check("search text: plain words go as typed, and text of signs alone is no text",
      M.search_words("  Swainson's hawk, 2019  ") == "Swainson's hawk, 2019" and M.search_words('*** "" (-) +') == ""
      and M.search_words(None) == "", (M.search_words("  Swainson's hawk, 2019  "), M.search_words('*** "" (-) +')))
mb = fresh()
M.search(text=typed)
sent = web.asked(SEARCH)[0].one("query")
check("search: the text that is sent holds none of the search's signs", sent == M.search_words(typed)
      and not any(c in sent for c in '\\!():^[]"{}~*?|&/') and not any(w in sent.split() for w in ("AND", "OR", "NOT")), sent)
mb = fresh()
M.search(text='*** ""')
check("search: text of signs alone sends no query at all", web.asked(SEARCH)[0].one("query") is None, web.asked(SEARCH)[0].query)
check("a DOI is cut at a quotation mark or a backslash, so neither can end the quotation its lookup puts it between",
      M._DOI.search('10.5441/001/1.ab\\"cd').group(0) == "10.5441/001/1.ab"
      and M._DOI.search('10.5441/001/1.ab"cd').group(0) == "10.5441/001/1.ab")


def pause_at_the_look():
    web.answer(lambda q: q.path.startswith("/content/") and bool(q.headers.get("range")), status=429, body="slow down",
               headers={"Retry-After": "60"})


mb = fresh_with(pause_at_the_look)
mb.files = [("Pronghorn movements near Flagstaff part 2.csv.zip", BIG_ZIP), ("README.txt", README)]
r, op, ol, m = run(DOI)
check("the repository asks for a pause when a zipped file is looked into: the run stops there, and the file is not fetched",
      isinstance(r, M.MovebankError) and "asks for a pause" in str(r) and len(web.asked("/content/")) == 1,
      (repr(r)[:200], len(web.asked("/content/"))))
mb = fresh_with(lambda: web.answer("/movebank/service/direct-read", status=429, body="slow down", headers={"Retry-After": "120"}))
r, op, ol, m = run("study 433126")
check("Movebank's own service asks for a pause (429): said, with the time it asks for, and asked once",
      isinstance(r, M.MovebankError) and "Movebank asks for a pause" in str(r) and "2 minutes" in str(r) and len(web.requests) == 1,
      (repr(r), len(web.requests)))

# ---- the publications a dataset belongs to (the three forms the repository's records write them in)
mb = fresh()
mb.item["metadata"]["dc.relation.isreferencedby"] = [{"value": "doi:10.1111/ecog.01234"}, {"value": "url:https://example.org/thesis/15454"},
                                                     {"value": "10.9999/made.up.5"}]
d = M.describe_item(mb.item)
papers = ["https://doi.org/10.1111/ecog.01234", "https://example.org/thesis/15454", "https://doi.org/10.9999/made.up.5"]
check("related publications: every one is kept, each as an address", d.get("papers") == papers, d.get("papers"))
r, op, ol, m = run(DOI)
check("related publications: the run names them all",
      m.has("The data belong to these publications, which should be cited as well: " + "; ".join(papers) + "."),
      [x for x in m.lines if "publication" in x])

# ---- the DOI in an older README
d = M.describe_readme(README.decode("utf-8").replace("https://doi.org/" + DOI, "doi:" + DOI))
check("an older README, which writes the DOI as doi:10.5441/...: the DOI is read", bool(d) and d.get("doi") == DOI, d)

# ---- a redirection of a request that carries the sign-in
other = StandIn()
other.answer(None, body="id,name\n433126,Pronghorn movements near Flagstaff\n")
mb = fresh_with(lambda: web.answer("/movebank/service/direct-read", status=302, body="",
                                   headers={"Location": other.url + "movebank/service/direct-read?entity_type=study"}))
r, op, ol, m = run("study 433126")
check("sign-in: a redirection of a request to Movebank to another server is not followed, and the sign-in is not sent there",
      isinstance(r, M.MovebankError) and "another address" in str(r) and other.requests == [] and PASSWORD not in str(r),
      (repr(r), [dict(a_.headers) for a_ in other.requests]))
other.close()

# ---- Movebank's table of sensor types cannot be read
mb = fresh_with(lambda: web.answer(lambda q: q.one("entity_type") == "tag_type", status=503, body="busy"))
r, op, ol, m = run("study 433126")
kinds = sorted(set(x["sensor_type"] for x in table(op, ["sensor_type"]))) if isinstance(r, dict) else None
check("study, the table of sensor types cannot be read: the run warns, and writes Movebank's number of each sensor type",
      isinstance(r, dict) and kinds == ["653"] and m.warned("Movebank's table of sensor types could not be read"),
      (repr(r)[:120], kinds, m.warnings))

# ---- an answer in HTML that is not license terms
mb = fresh_with(lambda: web.answer(lambda q: q.one("entity_type") == "event" and q.one("attributes") == "timestamp",
                                   body="<p>No data available.</p>", headers={"Content-Type": "text/html"}))
r, op, ol, m = run("study 433126")
check("study: an answer in HTML without Movebank's accept-license mark is not shown as license terms to accept",
      isinstance(r, M.MovebankError) and "Movebank answered: No data available." in str(r) and "LICENSE TERMS" not in str(r), repr(r))

# ---- extra columns keep their values, and the date fields hold whole seconds
VHEAD = ["event-id", "visible", "timestamp", "location-long", "location-lat", "code:zeros", "code:exp", "code:plus", "big:decimal",
         "ok:int", "ok:float", "neg:int", "sensor-type", "individual-taxon-canonical-name", "tag-local-identifier",
         "individual-local-identifier", "study-name"]
VROWS = [["1", "true", "2024-05-01 23:59:59.600", "-111.0", "35.0", "007", "12E3", "+5", "1.5", "7", "1.50", "-3", "gps", "Canis lupus",
          "T1", "Z1", "Wolves"],
         ["2", "true", "2024-05-01 00:00:00.998", "-111.1", "35.1", "012", "5E2", "+6", "12345678901234567890", "12", "-2.25", "4", "gps",
          "Canis lupus", "T1", "Z1", "Wolves"]]
values = folder_of("values", {"wolves.csv": csv_text(VHEAD, VROWS)})
fresh()
r, op, ol, m = run(values)
types = dict((f_.name, f_.type) for f_ in arcpy.ListFields(op)) if isinstance(r, dict) else {}
extra_names = ["code_zeros", "code_exp", "code_plus", "big_decimal", "ok_int", "ok_float", "neg_int"]
check("extra columns: a column is a number only when every value in it survives as the file writes it",
      [types.get(n_) for n_ in extra_names] == ["String", "String", "String", "String", "Integer", "Double", "Integer"],
      [(n_, types.get(n_)) for n_ in extra_names])
pts = dict((x["event_id"], x) for x in table(op, ["event_id", "timestamp", "timestamp_text"] + extra_names)) \
    if isinstance(r, dict) and all(n_ in types for n_ in extra_names) else {}
p1, p2 = pts.get("1", {}), pts.get("2", {})
check("extra columns: the values are as the file writes them",
      (p1.get("code_zeros"), p1.get("code_exp"), p1.get("code_plus"), p2.get("big_decimal"), p1.get("ok_int"), p2.get("ok_float"),
       p1.get("neg_int")) == ("007", "12E3", "+5", "12345678901234567890", 7, -2.25, -3), (p1, p2))
check("times: the date field holds the whole second, the fraction dropped and never rounded up into the next second or day",
      p1.get("timestamp") == datetime.datetime(2024, 5, 1, 23, 59, 59) and p2.get("timestamp") == datetime.datetime(2024, 5, 1)
      and p1.get("timestamp_text") == "2024-05-01 23:59:59.600", (p1.get("timestamp"), p2.get("timestamp"), p1.get("timestamp_text")))
ln = table(ol, ["first_fix", "last_fix"]) if isinstance(r, dict) else []
check("times: the first and the last fix of a track line likewise",
      ln == [{"first_fix": datetime.datetime(2024, 5, 1), "last_fix": datetime.datetime(2024, 5, 1, 23, 59, 59)}], ln)

# ---- animals asked for by names that hold a semicolon, a quotation mark, or a space at either end
NROWS = [fix(1, "Wolf 7; F", "T1", "2024-05-01 00:00:00.000", -111.0, 35.0), fix(2, "Wolf 7; F", "T1", "2024-05-01 01:00:00.000", -111.1, 35.1),
         fix(3, "Bella ", "T2", "2024-05-01 00:00:00.000", -110.0, 36.0), fix(4, "Bella ", "T2", "2024-05-01 01:00:00.000", -110.1, 36.1),
         fix(5, " F12 ", "T3", "2024-05-01 00:00:00.000", -109.0, 37.0), fix(6, '"Quoted"', "T4", "2024-05-01 00:00:00.000", -108.0, 38.0)]
named = folder_of("named", {"named.csv": csv_text(HEAD, NROWS),
                            "named-reference-data.csv": csv_text(["tag-id", "animal-id", "animal-sex", "animal-life-stage"],
                                                                 [["T2", "Bella", "f", "adult"]])})
for asked_, n_ in (("Wolf 7; F", 2), ("Bella", 2), (" F12 ", 1), ("F12; Bella", 3), ('"Quoted"', 1), ("Wolf 7; F; Bella", 4)):
    r, op, ol, m = run(named, animals=asked_)
    check("animals asked for: %r is found, with its %d fixes" % (asked_, n_), isinstance(r, dict) and r["written"] == n_, repr(r)[:200])
r, op, ol, m = run(named)
sexes = dict((x["individual_local_identifier"].strip(), x["animal_sex"])
             for x in table(ol, ["individual_local_identifier", "animal_sex"])) if isinstance(r, dict) else {}
check("an animal whose identifier ends in a space is still given its reference data", sexes.get("Bella") == "f", sexes)
r, op, ol, m = run(named, animals="Nobody; Bella")
check("animals asked for: one the files do not have is still refused, by its name",
      isinstance(r, M.MovebankError) and "has no animal named Nobody." in str(r), repr(r))

# ---- the 180th meridian
parts = M._split_dateline([(179.0, 10.0), (180.0, 10.0), (-180.0, 10.0), (-179.0, 10.0)])
check("two fixes in a row at exactly 180 and -180 degrees: two short parts, neither of them round the world",
      parts == [[(179.0, 10.0), (180.0, 10.0)], [(-180.0, 10.0), (-179.0, 10.0)]], parts)
parts = M._split_dateline([(179.0, 10.0), (180.0, 10.0), (-180.0, 12.0), (-179.0, 12.0)])
check("the same with a change of latitude: the step along the meridian stays in the line",
      parts == [[(179.0, 10.0), (180.0, 10.0), (180.0, 12.0)], [(-180.0, 12.0), (-179.0, 12.0)]], parts)
wgs_ = arcpy.SpatialReference(4326)
parts = M._split_dateline([(170.0, 70.0), (-150.0, 60.0)])
line_ = arcpy.Polyline(arcpy.Array([arcpy.Array([arcpy.Point(x_, y_) for x_, y_ in p_]) for p_ in parts]), wgs_)
direct_ = arcpy.PointGeometry(arcpy.Point(170.0, 70.0), wgs_).angleAndDistanceTo(
    arcpy.PointGeometry(arcpy.Point(-150.0, 60.0), wgs_), "GEODESIC")[1] / 1000.0
km_ = line_.getLength("GEODESIC", "KILOMETERS")
check("a long step across the 180th meridian (170 E 70 N to 150 W 60 N): the line is as long as the geodesic between the two fixes, "
      "within 0.05 per cent", abs(km_ - direct_) / direct_ < 0.0005, "line %.2f km, geodesic %.2f km" % (km_, direct_))

# ---- text longer than its field
LROWS = [fix(1, "L1", "T1", "2024-05-01 00:00:00.000", -111.0, 35.0, note="\U0001F43A" * 9),
         fix(2, "L1", "T1", "2024-05-01 01:00:00.000", -111.1, 35.1)]
for row_ in LROWS:
    row_[-1] = "S" * 300
longs = folder_of("longs", {"long.csv": csv_text(HEAD, LROWS)})
r, op, ol, m = run(longs)
got = table(op, ["event_id", "study_name", "comments"]) if isinstance(r, dict) else []
check("a study name longer than its field: shortened to fit, and said; not an unexpected error",
      isinstance(r, dict) and r["written"] == 2 and all(len(x["study_name"]) == 255 for x in got)
      and m.warned("text values were longer than their fields and were shortened to fit"), (repr(r)[:300], m.warnings))
check("text beyond the Basic Multilingual Plane in an extra column: its field is long enough for it, and it is kept whole",
      [x["comments"] for x in got if x["event_id"] == "1"] == ["\U0001F43A" * 9], [x.get("comments") for x in got])

# ---- an empty output, and a file that is not UTF-8
EROWS = [fix(1, "E1", "T1", "5/1/2024 0:00", -111.0, 35.0), fix(2, "E1", "T1", "5/1/2024 1:00", -111.1, 35.1)]
excel = folder_of("excel_times", {"e.csv": csv_text(HEAD, EROWS)})
r, op, ol, m = run(excel)
check("no time in the file can be read: the empty output is laid to that, not to animals and dates that nobody asked for",
      isinstance(r, dict) and r["written"] == 0 and m.warned("No fix was written, so the output is empty")
      and m.warned("2 whose coordinates or time could not be read") and not m.warned("matched the animals and dates"), m.warnings)
r, op, ol, m = run(minor, date_from=datetime.datetime(2030, 1, 1))
check("dates that no fix has: the empty output is laid to the dates",
      isinstance(r, dict) and r["written"] == 0 and m.warned("No fix was written, so the output is empty")
      and m.warned("outside the dates asked for"), m.warnings)
latin = folder_of("latin", {"l.csv": csv_text(HEAD, [fix(1, "U1", "T1", "2024-05-01 00:00:00.000", -111.0, 35.0, note="caf\u00e9"),
                                                     fix(2, "U1", "T1", "2024-05-01 01:00:00.000", -111.1, 35.1)]).encode("cp1252")})
r, op, ol, m = run(latin)
check("a data file that is not UTF-8 text: refused in words that say so, and name the file",
      isinstance(r, M.MovebankError) and "UTF-8" in str(r) and "l.csv" in str(r), repr(r))

# ---- the words after Cancel
words_ = getattr(M, "cancel_words", None)
check("the words after Cancel fit the kind of dataset: a study is fetched anew, a published dataset's whole files are kept, "
      "files on disk were not fetched at all",
      words_ is not None and "fetched anew" in words_("study 433126") and "not fetched again" not in words_("study 433126")
      and "not fetched again" in words_(DOI) and "fetched" not in words_(minor),
      words_ and (words_("study 433126"), words_(DOI), words_(minor)))

# ---- a published dataset that has no README
mb = fresh()
mb.files = [("Pronghorn movements near Flagstaff.csv", DATA)]
r, op, ol, m = run(DOI)
check("a published dataset with no README: the run does not say that a README is kept, or tell the user to read one",
      isinstance(r, dict) and not m.has("the README, which describes") and not m.has("Read the README in the download folder")
      and m.has("The dataset has no README"), m.lines)

# ---- the fields' definitions
desc_ = dict((x[0], x[4]) for x in M.LINE_FIELDS)
check("field definitions: length_km says that error in the fixes adds length; the date fields say that they hold whole seconds",
      "rror in the fixes" in desc_["length_km"] and "at least this far" not in desc_["length_km"]
      and "whole second" in M.CORE_DESCRIPTIONS["timestamp"] and "whole second" in desc_["first_fix"]
      and "whole second" in desc_["last_fix"], (desc_["length_km"], M.CORE_DESCRIPTIONS["timestamp"]))


check("at the end: nothing tried to reach another computer", guard.attempts == [], guard.attempts)
for p in reversed(points):
    p.__exit__(None, None, None)
check("at the end: the engines' own addresses are put back",
      M.REPO == "https://datarepository.movebank.org/server/api/" and A.SERVICE == "https://www.movebank.org/movebank/service/direct-read?")
for k, v in env_before.items():
    if v is not None:
        os.environ[k] = v
web.close()
guard.stop()

print("\n%d passed, %d failed%s" % (passed, failed, " (and %d known faults not yet fixed)" % known if known else ""))
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
