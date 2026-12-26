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

"""An output named as another dataset in its folder, asked of EVERY tool of the toolbox.

A dBASE table NAME.dbf is also the attribute file of a shapefile NAME.shp, so the two cannot both be in a folder:
  - an output TABLE named as a shapefile that is there: ArcGIS deletes the whole shapefile before the tool's code
    starts, and only the new table is left;
  - an output SHAPEFILE named as a table that stands on its own there: ArcGIS deletes the table and then fails.
Jeff's rule of 25 December 2026: every tool that writes a table or a shapefile to a folder refuses such a name, in
its dialog and again at the start of the run. The toolbox does it once for all its tools (Toolbox.__init__ wraps
each tool's updateMessages and execute), so this suite walks the toolbox's own list of tools and asks each output
parameter that a user fills in. A tool added later is asked without a line here.

Nothing here runs a tool's engine: the refusal comes before it, and that it does is one of the checks. Nothing here
touches a service. A COPY of the toolbox is loaded, as in every test that loads it.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B output_name_guard_test.py
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
sys.path.insert(0, HERE)
from stand_in_service import no_internet  # noqa: E402

guard = no_internet()
import arcpy  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="name_guard_")
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import mahalanobis as M  # noqa: E402    (the copy's)

clash = getattr(M, "output_name_clash", None) or (lambda path, kinds=None: None)
mirror = getattr(M, "table_beside_shapefile", None) or (lambda path: None)


class Msgs(object):
    def __init__(self):
        self.err, self.warn, self.info = [], [], []

    def addErrorMessage(self, text):
        self.err.append(str(text))

    def addWarningMessage(self, text):
        self.warn.append(str(text))

    def addMessage(self, text):
        self.info.append(str(text))

    addGPMessages = lambda self: None  # noqa: E731


# ---- the two datasets that are in the way -----------------------------------------------------------------------
gdb = arcpy.management.CreateFileGDB(work, "t.gdb")[0]
pts = arcpy.management.CreateFeatureclass(gdb, "pts", "POINT", spatial_reference=arcpy.SpatialReference(4326))[0]
arcpy.management.AddField(pts, "Name", "TEXT", field_length=20)
with arcpy.da.InsertCursor(pts, ["SHAPE@XY", "Name"]) as cur_:
    for i_ in range(3):
        cur_.insertRow([(-111.0 - i_, 35.0), "p%d" % i_])


def folder_with_shapefile(tag):
    """A folder that holds the shapefile transects.shp (three points)."""
    f = os.path.join(work, tag)
    os.makedirs(f)
    arcpy.management.CopyFeatures(pts, os.path.join(f, "transects.shp"))
    return f


def folder_with_table(tag):
    """A folder that holds the table sites.dbf, standing on its own (five rows)."""
    f = os.path.join(work, tag)
    os.makedirs(f)
    t = arcpy.management.CreateTable(f, "sites.dbf")[0]
    arcpy.management.AddField(t, "Note", "TEXT", field_length=30)
    with arcpy.da.InsertCursor(t, ["Note"]) as c_:
        for k_ in range(5):
            c_.insertRow(["my own row %d" % k_])
    return f


def files(folder, stem):
    return sorted(n.lower() for n in os.listdir(folder) if n.lower().startswith(stem))


def rows(path):
    return int(arcpy.management.GetCount(path)[0])


# ---- the shared check itself ------------------------------------------------------------------------------------
with_shp = folder_with_shapefile("shared_shp")
with_dbf = folder_with_table("shared_dbf")
T, F = "Table", "Feature Class"
why_t = clash(os.path.join(with_shp, "transects.dbf"), T)
check("the check: a table transects.dbf beside the shapefile transects.shp is refused, and the sentence says what "
      "would be lost and that nothing has been changed",
      bool(why_t) and "holds the shapefile transects.shp" in why_t and "would destroy the shapefile" in why_t
      and "(transects.shp, .shx, .dbf and .prj)" in why_t and why_t.endswith("Nothing has been changed."), why_t)
check("the check: the same with no ending on the table's name, which a folder makes a .dbf",
      clash(os.path.join(with_shp, "transects"), T) == why_t, clash(os.path.join(with_shp, "transects"), T))
why_f = clash(os.path.join(with_dbf, "sites.shp"), F)
check("the mirror: a shapefile sites.shp where the table sites.dbf stands on its own is refused, and the sentence "
      "says what would be lost and that nothing has been changed",
      bool(why_f) and "holds the dBASE table sites.dbf, which stands on its own" in why_f
      and "would destroy the table" in why_f and why_f.endswith("Nothing has been changed."), why_f)
check("the mirror: the same with no ending on the name, which a folder makes a .shp",
      clash(os.path.join(with_dbf, "sites"), F) == why_f, clash(os.path.join(with_dbf, "sites"), F))
check("the mirror: the name is compared without regard to case, and a separator typed after it is taken off",
      bool(clash(os.path.join(with_dbf, "SITES.SHP") + "\\", F)) and bool(clash(os.path.join(with_shp, "Transects.DBF"), T)))
check("the mirror does NOT speak of a shapefile's own .dbf: writing over a shapefile that is there is ordinary "
      "overwriting", clash(os.path.join(with_shp, "transects.shp"), F) is None and mirror(os.path.join(with_shp, "transects")) is None,
      clash(os.path.join(with_shp, "transects.shp"), F))
check("the check does not speak of a table written over a table that is there",
      clash(os.path.join(with_dbf, "sites.dbf"), T) is None, clash(os.path.join(with_dbf, "sites.dbf"), T))
check("another name in the same folders is taken",
      clash(os.path.join(with_shp, "other.dbf"), T) is None and clash(os.path.join(with_dbf, "other.shp"), F) is None)
check("a geodatabase and the memory workspace are not folders: nothing is said of a name in them",
      clash(os.path.join(gdb, "transects"), T) is None and clash(os.path.join(gdb, "sites"), F) is None
      and clash("memory\\sites", F) is None and clash("memory\\transects", T) is None)
check("an output of another kind (a raster, a file) is not asked",
      clash(os.path.join(with_dbf, "sites"), "Raster Dataset") is None and clash(os.path.join(with_shp, "transects"), "File") is None)
check("an output that can be a table or a feature class is asked by its ending, and not at all without one",
      bool(clash(os.path.join(with_shp, "transects.dbf"), [F, T])) and bool(clash(os.path.join(with_dbf, "sites.shp"), [F, T]))
      and clash(os.path.join(with_dbf, "sites"), [F, T]) is None)
check("a table as comma-separated text beside a shapefile is no clash", clash(os.path.join(with_shp, "transects.csv"), T) is None)

# ---- every tool of the toolbox ----------------------------------------------------------------------------------
tools = pyt.Toolbox().tools
check("the toolbox lists its tools", len(tools) >= 90, len(tools))
asked, silent, kinds_seen, own_words = [], [], set(), []
for cls in tools:
    name = cls.__name__
    try:
        params = cls().getParameterInfo()
    except Exception as e_:
        check("{}: its parameters can be read".format(name), False, repr(e_)[:200])
        continue
    for p in params:
        if p.direction != "Output" or p.parameterType == "Derived":
            continue
        kinds = p.datatype if isinstance(p.datatype, (list, tuple)) else [p.datatype]
        table = any(k in ("Table", "dBASE Table") for k in kinds)
        feats = any(k in ("Feature Class", "Shapefile") for k in kinds)
        if not (table or feats):
            continue
        kinds_seen.update(kinds)
        cases = []
        if table:
            cases.append(("table", "transects.dbf", folder_with_shapefile, "transects", "would destroy the shapefile"))
        if feats:
            cases.append(("shapefile", "sites.shp", folder_with_table, "sites", "would destroy the table"))
        for what, given, make, stem, words in cases:
            tag = "{}_{}_{}".format(name, p.name, what)
            folder = make(tag)
            before = files(folder, stem)
            tool = cls()
            ps = tool.getParameterInfo()
            mine = [q for q in ps if q.name == p.name][0]
            mine.value = os.path.join(folder, given)
            try:
                tool.updateMessages(ps)
                said = mine.message if mine.hasError() else None
            except Exception as e_:
                said = "updateMessages raised " + repr(e_)[:200]
            # (a tool that takes no output in a folder at all has said so already, in its own words: GBIF,
            #  Movebank, iNaturalist and the burn severity tools write to a geodatabase only. That is a refusal
            #  too, and the run's own refusal below is still asked of them.)
            own = bool(said) and "file geodatabase" in said and "raised" not in said
            ok_dialog = own or (bool(said) and words in said and said.endswith("Nothing has been changed."))
            if own:
                own_words.append((name, p.name))
            m = Msgs()
            try:
                tool.execute(ps, m)
                ran = "ran"
            except arcpy.ExecuteError:
                ran = "refused"
            except Exception as e_:
                ran = "raised " + repr(e_)[:200]
            ok_run = ran == "refused" and any(words in t for t in m.err)
            ok_kept = files(folder, stem) == before and rows(os.path.join(folder, stem + (".shp" if what == "table" else ".dbf"))) == (3 if what == "table" else 5)
            asked.append((name, p.name, what))
            if not (ok_dialog and ok_run and ok_kept):
                silent.append((name, p.name, what, ok_dialog, ok_run, ok_kept))
            check("{}, {}: an output {} named as a dataset in its folder is refused in the dialog".format(name, p.name, what),
                  ok_dialog, said)
            check("{}, {}: and again at the start of the run, before the tool's own code".format(name, p.name),
                  ok_run, (ran, m.err[:1]))
            check("{}, {}: the dataset that was in the way is as it was".format(name, p.name), ok_kept, (before, files(folder, stem)))
print("asked: {} output parameters of {} tools ({} of them tables, {} feature classes)".format(
    len(set((a, b) for a, b, _ in asked)), len(set(a for a, _, _ in asked)),
    len([1 for _, _, w in asked if w == "table"]), len([1 for _, _, w in asked if w == "shapefile"])))
print("refused in the tool's own words (it takes no output in a folder at all): {}".format(
    ", ".join("{} {}".format(a, b) for a, b in own_words)))
check("every table and feature-class output that a user fills in was asked, in many tools",
      len(set(a for a, _, _ in asked)) >= 45 and len([1 for _, _, w in asked if w == "table"]) >= 20
      and len([1 for _, _, w in asked if w == "shapefile"]) >= 50, len(asked))
check("the tools that refuse a folder in their own words are the online tools that write to a geodatabase only",
      0 < len(own_words) <= 12 and all(a in ("GBIFSpeciesOccurrences", "MovebankAnimalTracks", "INaturalistObservations",
                                             "MTBSBurnSeverity", "RAVGBurnSeverity", "BAERBurnSeverity",
                                             "LoadBurnSeverityBundle") for a, _ in own_words), own_words)

# ---- names that a tool works out itself ---------------------------------------------------------------------------
# The dialog cannot ask about a name the user did not give, so the engines ask: the table writer every tool goes
# through, and the two tools that name shapefiles after their inputs.
def refused(call, words):
    try:
        call()
        return "ran"
    except arcpy.ExecuteError as e_:
        return "refused" if words in str(e_) else "another error: " + str(e_)[:200]
    except Exception as e_:
        return "raised " + repr(e_)[:200]


eng_shp = folder_with_shapefile("engine_shp")
for given_ in ("transects.dbf", "transects"):
    got_ = refused(lambda: M.TableTarget(os.path.join(eng_shp, given_)), "would destroy the shapefile")
    check("the table writer every tool goes through refuses {} beside transects.shp".format(given_), got_ == "refused", got_)
check("the table writer: the shapefile is as it was", files(eng_shp, "transects") == files(with_shp, "transects")
      and rows(os.path.join(eng_shp, "transects.shp")) == 3, files(eng_shp, "transects"))
check("the table writer takes another name in that folder, and comma-separated text under the shapefile's name",
      refused(lambda: M.TableTarget(os.path.join(eng_shp, "other.dbf")), "x") == "ran"
      and refused(lambda: M.TableTarget(os.path.join(eng_shp, "transects.csv")), "x") == "ran")
getattr(M, "discard_unfinished_tables", lambda: None)()

polys = arcpy.management.CreateFeatureclass(gdb, "blocks", "POLYGON", spatial_reference=arcpy.SpatialReference(26912))[0]
with arcpy.da.InsertCursor(polys, ["SHAPE@"]) as cur_:
    sr_ = arcpy.SpatialReference(26912)
    cur_.insertRow([arcpy.Polygon(arcpy.Array([arcpy.Point(400000, 3900000), arcpy.Point(400000, 3905000),
                                               arcpy.Point(405000, 3905000), arcpy.Point(405000, 3900000)]), sr_)])


def table_named(folder, name):
    t = arcpy.management.CreateTable(folder, name)[0]
    arcpy.management.AddField(t, "Note", "TEXT", field_length=30)
    with arcpy.da.InsertCursor(t, ["Note"]) as c_:
        for k_ in range(5):
            c_.insertRow(["my own row %d" % k_])
    return t


import clip_tools as CT  # noqa: E402
import fill_corridor_holes as FH  # noqa: E402

fh_dir = os.path.join(work, "engine_fill")
os.makedirs(fh_dir)
fh_name = "blocks" + FH.DEFAULT_SUFFIX
table_named(fh_dir, fh_name + ".dbf")
before_ = files(fh_dir, fh_name.lower())
got_ = refused(lambda: FH.run_fill_corridor_holes([polys], 1.0, FH.DEFAULT_UNITS, fh_dir, messages=Msgs()),
               "would destroy the table")
check("Fill Corridor Holes: an output it names itself ({}.shp) where a table of that name stands on its own is refused "
      "before anything is written".format(fh_name), got_ == "refused", got_)
check("Fill Corridor Holes: the table is as it was", files(fh_dir, fh_name.lower()) == before_
      and os.path.exists(os.path.join(fh_dir, fh_name + ".dbf")) and rows(os.path.join(fh_dir, fh_name + ".dbf")) == 5,
      (before_, files(fh_dir, fh_name.lower())))

cd_dir = os.path.join(work, "engine_clip")
os.makedirs(cd_dir)
table_named(cd_dir, "pts.dbf")
before_ = files(cd_dir, "pts")
got_ = refused(lambda: CT.run_clip_data([pts], polys, cd_dir, messages=Msgs()), "would destroy the table")
check("Clip Data: an output it names itself (pts.shp) where a table of that name stands on its own is refused before "
      "anything is written", got_ == "refused", got_)
check("Clip Data: the table is as it was", files(cd_dir, "pts") == before_ and os.path.exists(os.path.join(cd_dir, "pts.dbf"))
      and rows(os.path.join(cd_dir, "pts.dbf")) == 5, (before_, files(cd_dir, "pts")))
got_ = refused(lambda: CT.run_clip_data([pts], polys, cd_dir, prefix="clip_", messages=Msgs()), "would destroy the table")
check("Clip Data: with a name prefix the same folder is taken, and the table is still as it was",
      got_ == "ran" and os.path.exists(os.path.join(cd_dir, "clip_pts.shp")) and rows(os.path.join(cd_dir, "pts.dbf")) == 5, got_)

# ---- what the guard leaves alone ----------------------------------------------------------------------------------
tool = pyt.SummarizePRISMData()
ps = tool.getParameterInfo()
out_ = [q for q in ps if q.name == "out_table"][0]
out_.value = os.path.join(with_shp, "other.dbf")
tool.updateMessages(ps)
check("another name in the folder of a shapefile brings no such error in a tool's dialog",
      not (out_.hasError() and "would destroy" in (out_.message or "")), out_.message)
wrapped = pyt.Toolbox().tools
check("the toolbox wraps each tool once, however many times it is opened",
      all(t.__dict__.get("_names_guarded") is True for t in wrapped)
      and pyt.Toolbox().tools[0].updateMessages is wrapped[0].updateMessages)
ps = pyt.CenterlineAndWidth().getParameterInfo()
outs_ = [q for q in ps if q.direction == "Output" and q.parameterType != "Derived" and "Feature Class" in (
    q.datatype if isinstance(q.datatype, (list, tuple)) else [q.datatype])]
outs_[0].value = "%scratchFolder%\\sites.shp"
check("a name with a model's variable in it is left to the running tool",
      pyt._output_name_clashes(ps) == [] if hasattr(pyt, "_output_name_clashes") else False)

shutil.rmtree(work, ignore_errors=True)
print("%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
