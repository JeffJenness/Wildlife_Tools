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

"""The fire tools' group layers in the map (burn_severity.py: group_name,
program_of, rasters_by_fire, layer_plan, layer_documents, show_plan): which
rasters go into which group, what the layer file holds, and what is done in
the map. Nothing here touches the internet or a project of ArcGIS Pro: the
map is a stand-in, and the layer files the tool writes are read by ArcGIS's
own LayerFile.

These checks were part of burn_severity_test.py until 27 December 2026. They
are a suite of their own so that a change to this part of the engine is
checked in seconds, without the downloads and rasters of that suite. (The
engine was also run against ArcGIS itself, on maps made for it in a copy of
a project, on that day.)

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" burn_severity_layers_test.py
"""
import datetime
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))
import arcpy  # noqa: E402,F401
import burn_severity as B  # noqa: E402

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


work = tempfile.mkdtemp(prefix="burn_layers_test_")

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
      "visible; under it the fires' groups, CLOSED and visible, and the single raster of a fire, visible with its "
      "legend CLOSED; a raster inside a fire's group keeps its legend open; every layer has an address of its own, "
      "and every raster of the plan is in it once",
      len(docs) == 1 and docs[0][0] == GROUP and doc.get("type") == "CIMLayerDocument" and doc.get("version") == "3.8.0"
      and doc.get("build") == 4371 and len(doc["layers"]) == 1 and top.get("type") == "CIMGroupLayer"
      and top.get("name") == GROUP and top.get("expanded") is True and top.get("visibility") is True
      and [(k["type"], k["name"], k.get("expanded"), k.get("visibility")) for k in kids]
      == [("CIMRasterLayer", "RAVG_BOLT_2011_dnbr", False, True), ("CIMGroupLayer", "SPRINGS 2015", False, True),
          ("CIMGroupLayer", "VOLUNTEER 2023", False, True)]
      and [by_uri[u]["name"] for u in kids[2]["layers"]] == [os.path.basename(p) for p in VOL[::-1]]
      and all(by_uri[u]["expanded"] is True and by_uri[u]["visibility"] is True for k in kids[1:] for u in k["layers"])
      and len(by_uri) == len(doc["layerDefinitions"]) == 9 and sorted(used) == sorted(VOL + SPR + BOLT),
      (docs and docs[0][0], [(k.get("type"), k.get("name"), k.get("expanded")) for k in kids], len(by_uri)))
check("the layer file: the definition of the map's own layer is not changed by it (the copy gets the new address "
      "and the closed legend)", all(d["uRI"].startswith("CIMPATH=map/") and d["expanded"] is True for d in DEFS.values()),
      [(d["uRI"], d["expanded"]) for d in DEFS.values()][:2])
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
# In ArcGIS Pro the temporary folder is one of ArcGIS Pro's own, named ArcGISProTemp and the process number
# (seen in Jeff's run of 27 December 2026); the note goes beside that folder, not into it.
pro_temp = os.path.join(work, "users temp", "ArcGISProTemp9408")
os.makedirs(pro_temp)
real_tempdir, tempfile.tempdir, B.NOTE_FOLDER = tempfile.tempdir, pro_temp, None
try:
    fm10 = FakeMap([PERIM] + single_layers(BOLT + SPR + VOL))
    B.keep_plan(G3, GROUP)
    got = B.show_plan(the_map=fm10)
finally:
    tempfile.tempdir, B.NOTE_FOLDER = real_tempdir, NOTES
check("the note: where the temporary folder is ArcGIS Pro's own (ArcGISProTemp and a number), the note is written "
      "beside it, in the user's temporary folder, and nothing of the run is left in ArcGIS Pro's folder",
      got == [GROUP] and os.listdir(os.path.dirname(pro_temp)) == ["ArcGISProTemp9408", B.NOTE_NAME + "last.txt"]
      and os.listdir(pro_temp) == [], (got, os.listdir(os.path.dirname(pro_temp)), os.listdir(pro_temp)))
B._definition_of, B._document_head = REAL_DEFINITION, REAL_HEAD
B.NOTE_FOLDER, B.WAIT_FOR_LAYERS = None, REAL_WAIT
check("the version of a layer file is that of this ArcGIS Pro, with a 0 for its third number, and its build is a number",
      re.match(r"^\d+\.\d+\.0$", B._document_head().get("version", "")) is not None
      and isinstance(B._document_head().get("build"), int), B._document_head())

print("\n%d passed, %d failed" % (passed, failed))
shutil.rmtree(work, ignore_errors=True)
sys.exit(1 if failed else 0)
