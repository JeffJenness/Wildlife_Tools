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

"""Movebank Animal Tracks, the tool's dialog (the class MovebankAnimalTracks of the toolbox).

Two things of the independent review of 25 December 2026 live in the dialog and not in the engine:

  * The box "I have read and accept the study's license terms" stayed checked when another study was named,
    so the next run accepted terms that nothing had shown. The box is now cleared when the dataset changes,
    unless the dataset and the acceptance were given together (a script, or a run opened from the history).
  * The new box "Also fetch the dataset's other files" is the last of the inputs, and the run passes it on.

The tool is then run by ArcGIS itself, from a COPY of the toolbox whose engine is pointed at a web server on
this computer (the tool reloads its engine before every run, so the copy's engine file itself gives the
address). Nothing reaches Movebank or any other computer: the suite stops with a failure if anything tries. No
sign-in is read, and no license terms are accepted anywhere. The engine has its own suite,
movebank_tracks_test.py.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B movebank_dialog_test.py
"""
import csv
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import StandIn, no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="movebank_dialog_")
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


# ---- the stand-in: one published dataset with a data file, a zipped file of accelerometer data, a README and a PDF
def csv_bytes(head, rows):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\n")
    w.writerow(head)
    w.writerows(rows)
    return b.getvalue().encode("utf-8")


def zipped(name, body):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, body)
    return b.getvalue()


DOI = "10.5441/001/1.abc123"
UUID = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
HEAD = ["event-id", "visible", "timestamp", "location-long", "location-lat", "sensor-type",
        "individual-taxon-canonical-name", "tag-local-identifier", "individual-local-identifier", "study-name"]
DATA = csv_bytes(HEAD, [[str(i), "true", "2024-05-01 %02d:00:00.000" % i, "-111.0", "%.2f" % (35.0 + i / 100.0), "gps",
                         "Antilocapra americana", "T1", "A1", "Pronghorn movements near Flagstaff"] for i in range(5)])
ACC = zipped("Pronghorn-acc.csv", csv_bytes(
    ["event-id", "visible", "timestamp", "eobs:accelerations-raw", "sensor-type", "individual-taxon-canonical-name",
     "tag-local-identifier", "individual-local-identifier", "study-name"],
    [[str(100 + i), "true", "2024-05-01 00:%02d:00.000" % i, "1 2 3", "acceleration", "Antilocapra americana", "T1", "A1",
      "Pronghorn movements near Flagstaff"] for i in range(10)]))
README = b"Movebank Data Repository\n\nPronghorn movements near Flagstaff\n"
FILES = [("Pronghorn.csv", DATA), ("Pronghorn-acc.csv.zip", ACC), ("README.txt", README), ("methods.pdf", b"%PDF not really")]

web = StandIn()
api = web.url + "server/api/"
ITEM = {"uuid": UUID,
        "metadata": {"dc.title": [{"value": "Data from: Pronghorn movements near Flagstaff"}],
                     "dc.identifier.doi": [{"value": "doi:" + DOI}], "dc.rights": [{"value": "CC0 1.0"}],
                     "mdr.citation.CSE": [{"value": "Lopez M. 2024. Data from: Pronghorn movements near Flagstaff."}]},
        "_links": {"bundles": {"href": api + "core/items/%s/bundles" % UUID}}}


def content(q):
    body = FILES[int(q.path.rsplit("/", 1)[1])][1]
    asked = q.headers.get("range") or ""
    if asked.startswith("bytes="):
        first, last = asked[6:].split("-")
        piece = body[int(first):int(last) + 1]
        return 206, {"Content-Range": "bytes %s-%d/%d" % (first, int(first) + len(piece) - 1, len(body))}, piece
    return 200, {"Content-Type": "application/octet-stream"}, body


web.answer("/server/api/discover/search/objects", json={"_embedded": {"searchResult": {
    "_embedded": {"objects": [{"_embedded": {"indexableObject": ITEM}}]}, "page": {"totalElements": 1}}}})
web.answer("/server/api/core/items/%s/bundles" % UUID, json={"_embedded": {"bundles": [
    {"name": "ORIGINAL", "_links": {"bitstreams": {"href": api + "core/bundles/orig/bitstreams"}}}]}})
web.answer("/server/api/core/bundles/orig/bitstreams", json={"_embedded": {"bitstreams": [
    {"name": n, "sizeBytes": len(b), "_links": {"content": {"href": web.url + "content/%d" % i}}}
    for i, (n, b) in enumerate(FILES)]}, "_links": {}})
web.answer("/content/", handler=content)

# ---- a copy of the toolbox whose engine asks the stand-in
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
with io.open(os.path.join(copy_dir, "movebank_tracks.py"), "a", encoding="utf-8", newline="\n") as fh:
    fh.write("\n\n# (added by movebank_dialog_test.py to its own copy: the stand-in's address)\n"
             "REPO = %r\nPEEK_PAUSE = 0.0\n" % api)
sys.path.insert(0, copy_dir)
pyt_path = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_path)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)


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
    """The tool's dialog: ``change`` is one pass in which the named boxes were changed by the user."""

    def __init__(self):
        self.tool = pyt.MovebankAnimalTracks()
        self.params = [Pass(p_, False, False) for p_ in self.tool.getParameterInfo()]
        self.P = {p_.name: p_ for p_ in self.params}

    def change(self, **values):
        for p_ in self.params:
            if p_.name in values:
                p_.hasBeenValidated = False
        for name_, value_ in values.items():
            self.P[name_].value = value_
            self.P[name_].altered = value_ is not None
        self.tool.updateParameters(self.params)
        for p_ in self.params:
            p_.hasBeenValidated = True
        return self


# ---- 1. the parameters
names = [p.name for p in pyt.MovebankAnimalTracks().getParameterInfo()]
check("the parameters: those there were keep their places, and the new box is the last of the inputs",
      names == ["dataset", "output", "out_points", "out_lines", "animals", "date_from", "date_to", "include_flagged",
                "accept_terms", "fetch_other", "dataset_doi", "download_folder"], names)
d = Dialog()
check("the new box is off unless it is checked", "fetch_other" in d.P and not d.P["fetch_other"].value,
      "fetch_other" in d.P and d.P["fetch_other"].value)

# ---- 2. the acceptance box belongs to one study
d = Dialog().change(dataset="study 433126")
d.change(accept_terms=True)
check("the box, checked for the study that is named, stays checked", d.P["accept_terms"].value is True, d.P["accept_terms"].value)
d.change(animals="A1")
check("another box changed: the acceptance stays", d.P["accept_terms"].value is True, d.P["accept_terms"].value)
d.change(dataset="study 999001")
check("ANOTHER STUDY NAMED: the box is cleared, so its terms are not accepted unread",
      not d.P["accept_terms"].value, d.P["accept_terms"].value)
d.change(accept_terms=True)
d.change(dataset=DOI)
check("a published dataset named in place of the study: the box is cleared as well", not d.P["accept_terms"].value,
      d.P["accept_terms"].value)
d = Dialog().change(dataset="study 433126", accept_terms=True)
check("the dataset and the acceptance given together, as a script or a run opened from the history gives them: the "
      "acceptance stays", d.P["accept_terms"].value is True, d.P["accept_terms"].value)
d = Dialog().change(accept_terms=True)
d.change(dataset="study 433126")
check("the box checked BEFORE any study was named: cleared when the study is named (its terms have not been shown)",
      not d.P["accept_terms"].value, d.P["accept_terms"].value)

# ---- 3. the tool itself, run by ArcGIS
gdb = arcpy.management.CreateFileGDB(work, "out.gdb")[0]
arcpy.ImportToolbox(pyt_path)


def run(**kw):
    try:
        result = arcpy.MovebankAnimalTracks_jenness(DOI, "Points and track lines", **kw)
        return result, result.getMessages()
    except Exception as e:                                            # noqa: BLE001
        return None, "FAILED: %r\n%s" % (e, arcpy.GetMessages())


result, said = run(out_points=os.path.join(gdb, "p1"), out_lines=os.path.join(gdb, "l1"))
folder = os.path.join(work, "Data_Downloads", "p1_1_abc123")
check("run: the tool ran, from the copy's engine and the stand-in, and wrote the 5 fixes",
      result is not None and arcpy.Exists(os.path.join(gdb, "p1")) and int(arcpy.management.GetCount(os.path.join(gdb, "p1"))[0]) == 5,
      said[:1500])
check("run: the folder of original files is named for the output and the dataset, and the tool returns it",
      result is not None and os.path.isdir(folder) and os.path.normcase(result.getOutput(3)) == os.path.normcase(folder),
      (result is not None and result.getOutput(3), os.listdir(os.path.join(work, "Data_Downloads"))
       if os.path.isdir(os.path.join(work, "Data_Downloads")) else None))
check("run, the new box left alone: the zipped file with no locations and the PDF are named with their sizes and not fetched",
      os.path.isdir(folder) and sorted(os.listdir(folder)) == ["Pronghorn.csv", "README.txt"]
      and "2 of the dataset's files were NOT fetched" in said and "Pronghorn-acc.csv.zip (" in said and "methods.pdf (15 bytes)" in said,
      (os.path.isdir(folder) and os.listdir(folder), said[:1500]))
result, said = run(out_points=os.path.join(gdb, "p2"), out_lines=os.path.join(gdb, "l2"), fetch_other=True)
folder = os.path.join(work, "Data_Downloads", "p2_1_abc123")
check("run, the new box checked: the dialog passes it to the engine, and the other files are in the folder",
      result is not None and os.path.isdir(folder)
      and sorted(os.listdir(folder)) == ["Pronghorn-acc.csv.zip", "Pronghorn.csv", "README.txt", "methods.pdf"]
      and int(arcpy.management.GetCount(os.path.join(gdb, "p2"))[0]) == 5,
      (os.path.isdir(folder) and os.listdir(folder), said[:1500]))

check("every request found an answer prepared", web.unanswered == [], web.unanswered)
check("no request left this computer", guard.attempts == [], guard.attempts)
web.close()
guard.stop()
arcpy.management.ClearWorkspaceCache()
shutil.rmtree(work, ignore_errors=True)
print("{} passed, {} failed".format(passed, failed))
sys.exit(1 if failed else 0)
