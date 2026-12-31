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

"""The parameter that lets a Python script pass the "Large Raster" question by.

A raster of more than 2,000,000,000 cells brings a Yes/No question before the work begins
(hillshade._confirm_large). A script is asked too, and one left to run on its own would wait there. Jeff,
30 December 2026: a last, optional parameter, set only from Python, that skips the warning. Each tool that can ask
the question takes skip_large_raster_warning as its LAST parameter; it is never enabled, so ArcGIS Pro's
Geoprocessing pane does not show it.

What is checked here:
  1. which tools can ask the question, traced from the code, against the toolbox's own list;
  2. the parameter on each of them, and on no other tool; the tool's own code is handed what it always was;
  3. the function that asks: it asks, or it says the size and goes on, and the mark does not outlive a run;
  4. real runs through arcpy, by name and by position, with a size limit lowered in a COPY of the toolbox.

No real box is ever shown: the Windows function that shows it is replaced before anything can call it.
Everything is made in a temporary folder, which is removed at the end.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B skip_large_raster_test.py
"""
import ast
import ctypes
import importlib
import importlib.machinery
import importlib.util
import inspect
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")

# ---- no real box, ever -------------------------------------------------------------------------------------
box = {"calls": [], "answer": 6}                 # 6 = Yes, 7 = No


def fake_box(hwnd, text, caption, flags):
    box["calls"].append((caption, text))
    return box["answer"]


ctypes.windll.user32.MessageBoxW = fake_box
assert ctypes.windll.user32.MessageBoxW is fake_box, "the message box was not replaced: stopping before a real one"

import arcpy  # noqa: E402
import numpy as np  # noqa: E402
from osgeo import gdal, osr  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="skip_large_")
passed = failed = 0
NAME = "skip_large_raster_warning"


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % (detail,)) if (detail != "" and not cond) else ""))


class Msgs(object):
    def __init__(self):
        self.lines, self.warnings, self.errors = [], [], []

    def addMessage(self, s):
        self.lines.append(s)

    def addWarningMessage(self, s):
        self.warnings.append(s)

    def addErrorMessage(self, s):
        self.errors.append(s)


# ---- 1. which tools can ask, traced from the code ------------------------------------------------------------
# Every function and class of the engine modules and of the toolbox is a node with the names it calls; a call
# through an import alias is followed into the module it names. A tool can ask when its class calls, through
# any chain, a node that calls _confirm_large. A call that passes check_size=False is not followed. A tool made
# from another class (the three burn severity tools) can ask when the class it is made from can.
def tools_that_can_ask(folder):
    trees = {}
    for f in os.listdir(folder):
        if f.endswith(".py") or f.endswith(".pyt"):
            mod = "PYT" if f.endswith(".pyt") else f[:-3]
            trees[mod] = ast.parse(io.open(os.path.join(folder, f), encoding="utf-8").read())
    aliases = {}
    for mod, tree in trees.items():
        al = {}
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                for a in n.names:
                    if a.name in trees:
                        al[a.asname or a.name] = a.name
            elif isinstance(n, ast.ImportFrom) and n.module in trees:
                for a in n.names:
                    al[a.asname or a.name] = (n.module, a.name)
        aliases[mod] = al

    def calls_in(body, mod):
        out = []
        for n in ast.walk(body):
            if not isinstance(n, ast.Call):
                continue
            off = any(k.arg == "check_size" and isinstance(k.value, ast.Constant) and k.value.value is False
                      for k in n.keywords)
            fn = n.func
            if isinstance(fn, ast.Name):
                out.append((None, fn.id, off))
            elif isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
                target = aliases[mod].get(fn.value.id)
                if isinstance(target, str):
                    out.append((target, fn.attr, off))
        return out

    nodes = {}
    for mod, tree in trees.items():
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                nodes[(mod, n.name)] = calls_in(n, mod)

    def resolve(mod, target, name):
        if target is None:
            a = aliases[mod].get(name)
            if isinstance(a, tuple):
                return [a]
            return [(mod, name)] if (mod, name) in nodes else []
        return [(target, name)] if (target, name) in nodes else []

    reach = {("hillshade", "_confirm_large")}
    changed = True
    while changed:
        changed = False
        for key, calls in nodes.items():
            if key in reach:
                continue
            for target, name, off in calls:
                if off:
                    continue
                if any(hit in reach for hit in resolve(key[0], target, name)):
                    reach.add(key)
                    changed = True
                    break
    return set(name for mod, name in reach if mod == "PYT")


reaching = tools_that_can_ask(TOOLBOXES)             # classes and functions of the toolbox, by name

# ---- a COPY of the toolbox, with the size limit lowered so that a small raster is "very large" ---------------
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
hs_path = os.path.join(copy_dir, "hillshade.py")
hs_text = io.open(hs_path, encoding="utf-8", newline="").read()
LIMIT_LINE = "_WARN_RASTER_CELLS = 2_000_000_000\n"
check("the copy: the size limit is where this test lowers it", hs_text.count(LIMIT_LINE) == 1)
io.open(hs_path, "w", encoding="utf-8", newline="").write(hs_text.replace(LIMIT_LINE, "_WARN_RASTER_CELLS = 1000\n"))

pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import hillshade as HS  # noqa: E402    (the copy's)

listed = sorted(pyt._LARGE_RASTER_TOOLS)
all_tools = pyt.Toolbox().tools
can_ask = sorted(c.__name__ for c in all_tools if any(k.__name__ in reaching for k in c.__mro__))
check("1. the toolbox's list is the tools that the code shows can ask", listed == can_ask,
      "listed only: %s | can ask, not listed: %s" % (sorted(set(listed) - set(can_ask)),
                                                     sorted(set(can_ask) - set(listed))))
check("1. no tool is listed twice", len(listed) == len(set(listed)))
check("1. every listed name is a tool of the toolbox",
      set(listed) <= set(c.__name__ for c in all_tools))
print("     tools that can ask: %d of %d" % (len(can_ask), len(all_tools)))

# ---- 2. the parameter on each tool -------------------------------------------------------------------------
wrong_last, wrong_kind, wrong_own, not_hidden, raised, extra = [], [], [], [], [], []
for cls in pyt.Toolbox().tools:
    name = cls.__name__
    try:
        tool = cls()
        params = tool.getParameterInfo()
    except Exception as e:
        raised.append("%s: %s" % (name, e))
        continue
    names = [p.name for p in params]
    if name not in listed:
        if NAME in names:
            extra.append(name)
        continue
    if names.count(NAME) != 1 or names[-1] != NAME:
        wrong_last.append(name)
        continue
    p = params[-1]
    if not (p.datatype in ("Boolean", "GPBoolean") and p.parameterType == "Optional" and p.direction == "Input"
            and p.value in (False, None) and str(p.valueAsText or "false").lower() == "false"):
        wrong_kind.append("%s: %s %s %s %r" % (name, p.datatype, p.parameterType, p.direction, p.value))
    if p.enabled:
        not_hidden.append(name + " (as made)")
    own = inspect.unwrap(cls.getParameterInfo)(tool)
    if [q.name for q in own] != names[:-1]:
        wrong_own.append(name)
    try:
        tool.updateParameters(params)
        tool.updateMessages(params)
    except Exception as e:
        raised.append("%s, dialog code: %s" % (name, e))
    if params[-1].enabled:
        not_hidden.append(name + " (after the dialog code)")
    if any(params[-1].hasError() for _i in (0,)):
        raised.append(name + ": the new parameter carries an error")
check("2. each tool that can ask has the parameter once, and LAST", not wrong_last, wrong_last)
check("2. it is an optional Boolean input that begins False", not wrong_kind, wrong_kind)
check("2. it is never enabled, so the dialog does not show it", not not_hidden, not_hidden)
check("2. the tool's own parameters are as they were, in their order", not wrong_own, wrong_own)
check("2. no other tool has it", not extra, extra)
check("2. nothing raised", not raised, raised)

# the help file of each: the parameter is described, last, and every call of the tool in its Python sample
# gives it. (A tool added to the list needs the same on its web page: a row in the Parameters table, the
# argument in the sample, and the short paragraph after the sample.)
import html  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

no_param, no_arg = [], []
for name in listed:
    root = ET.parse(os.path.join(TOOLBOXES, "JennessEnterprisesTools.%s.pyt.xml" % name)).getroot()
    described = list(root.iter("param"))
    last = described[-1] if described else None
    if not (last is not None and last.get("name") == NAME and last.get("type") == "Optional"
            and last.get("datatype") == "Boolean" and last.get("direction") == "Input"
            and "hidden in the dialog" in "".join(last.itertext())
            and [d_.get("name") for d_ in described].count(NAME) == 1):
        no_param.append(name)
    calls = 0
    for code in root.iter("code"):
        for n in ast.walk(ast.parse(html.unescape(code.text or ""))):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in listed
                    and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "jenness"):
                calls += 1
                if not n.keywords or n.keywords[-1].arg != NAME:
                    no_arg.append("%s (line %d of its sample)" % (name, n.lineno))
    if not calls:
        no_arg.append(name + " (no call in its sample)")
check("2. each tool's help file describes the parameter, last, as hidden in the dialog", not no_param, no_param)
check("2. each call in the help files' Python samples gives it, last", not no_arg, no_arg)


# the tool's own code is handed what it always was; the mark lives for the run and no longer
class Dummy(object):
    seen = {}

    def getParameterInfo(self):
        a = arcpy.Parameter(displayName="A", name="a", datatype="GPString", parameterType="Optional",
                            direction="Input")
        return [a]

    def updateParameters(self, parameters):
        Dummy.seen["update"] = [p.name for p in parameters]

    def updateMessages(self, parameters):
        Dummy.seen["messages"] = [p.name for p in parameters]

    def execute(self, parameters, messages):
        Dummy.seen["execute"] = [p.name for p in parameters]
        Dummy.seen["mark"] = HS._skip_large_question
        if Dummy.seen.get("reload"):
            importlib.reload(HS)
            Dummy.seen["mark after a reload"] = HS._skip_large_question
        if Dummy.seen.get("raise"):
            raise RuntimeError("the tool failed")
        return "done"

    def postExecute(self, parameters):
        Dummy.seen["post"] = [p.name for p in parameters]


pyt._script_can_skip_large_raster(Dummy)
pyt._script_can_skip_large_raster(Dummy)                  # a second marking changes nothing
d = Dummy()
ps = d.getParameterInfo()
check("2. a marked tool: one new parameter, however often it is marked", [p.name for p in ps] == ["a", NAME])
d.updateParameters(ps)
d.updateMessages(ps)
d.postExecute(ps)
check("2. the tool's own dialog code is handed its own parameters only",
      Dummy.seen["update"] == ["a"] and Dummy.seen["messages"] == ["a"] and Dummy.seen["post"] == ["a"], Dummy.seen)
for text, want in ((True, True), (False, False), ("true", True), ("false", False), (None, False)):
    ps = d.getParameterInfo()
    ps[-1].value = text
    HS.skip_large_question(False)
    got = d.execute(ps, Msgs())
    check("2. given %r: the run %s the question, and the mark is off again afterwards" % (
        text, "skips" if want else "is asked"),
        got == "done" and Dummy.seen["execute"] == ["a"] and Dummy.seen["mark"] is want
        and HS._skip_large_question is False, (Dummy.seen, HS._skip_large_question))
ps = d.getParameterInfo()
ps[-1].value = True
Dummy.seen["raise"] = True
try:
    d.execute(ps, Msgs())
    check("2. a run that fails", False, "nothing was raised")
except RuntimeError:
    check("2. a run that fails: the mark is off again", Dummy.seen["mark"] is True and HS._skip_large_question is False)
Dummy.seen["raise"] = False
Dummy.seen["reload"] = True
d.execute(ps, Msgs())
check("2. a tool that reloads the module during its run keeps the mark, and it is off again afterwards",
      Dummy.seen["mark after a reload"] is True and HS._skip_large_question is False,
      (Dummy.seen.get("mark after a reload"), HS._skip_large_question))
Dummy.seen["reload"] = False
HS.skip_large_question(True)
d.execute(d.getParameterInfo()[:-1], Msgs())                  # handed its own parameters only: nothing is set
check("2. a call without the parameter leaves the mark alone", Dummy.seen["mark"] is True
      and HS._skip_large_question is True)
HS.skip_large_question(False)

# ---- 3. the function that asks -------------------------------------------------------------------------------
LIMIT = HS._WARN_RASTER_CELLS
check("3. the copy's limit is the lowered one", LIMIT == 1000, LIMIT)
box["calls"][:] = []
m = Msgs()
HS._confirm_large("small.tif", 10, 100, m, part=False)                       # exactly the limit: not asked
check("3. a raster at the limit: no question, no message", not box["calls"] and not m.warnings and not m.lines)

box["answer"] = 6
m = Msgs()
HS._confirm_large("big.tif", 40, 30, m, part=False)
whole = ("The raster big.tif is very large (40 x 30 = 1,200 cells). Processing may take a long time and use a "
         "large amount of memory, depending on the tool. Continue?")
check("3. asked, answered Yes: one question, with the words it has always had",
      box["calls"] == [("Large Raster", whole)], box["calls"])
check("3. asked: the warning is the question", m.warnings == [whole], m.warnings)
check("3. asked: one more line names the parameter for scripts",
      len(m.lines) == 1 and "skip_large_raster_warning=True" in m.lines[0] and "Python script" in m.lines[0], m.lines)

box["calls"][:] = []
box["answer"] = 7
m = Msgs()
try:
    HS._confirm_large("big.tif", 40, 30, m, part=True)
    check("3. asked, answered No: the run stops", False, "nothing was raised")
except arcpy.ExecuteError as e:
    check("3. asked, answered No: the run stops",
          str(e) == "Cancelled: big.tif exceeds the 1,000-cell size check and continuing was not confirmed.", str(e))
part = ("The part of the raster big.tif covering the analysis area is very large (40 x 30 = 1,200 cells). "
        "Processing may take a long time and use a large amount of memory. Continue?")
check("3. the question about a part of a raster", box["calls"] == [("Large Raster", part)], box["calls"])

for is_part, said in ((False, whole), (True, part)):
    box["calls"][:] = []
    m = Msgs()
    HS.skip_large_question(True)
    try:
        HS._confirm_large("big.tif", 40, 30, m, part=is_part)
        raised_here = False
    except Exception:
        raised_here = True
    HS.skip_large_question(False)
    want = said[:-len(" Continue?")] + " The tool goes on without asking, because skip_large_raster_warning is True."
    check("3. skipped (%s): no question, even with No as the answer, and the run goes on" % (
        "a part" if is_part else "the whole raster"), not box["calls"] and not raised_here)
    check("3. skipped: the size is still said, with the reason nothing was asked",
          m.warnings == [want] and not m.lines, m.warnings)
before = HS.skip_large_question(True)
check("3. setting the mark hands back what it was", before is False and HS.skip_large_question(False) is True)

# ---- 4. real runs through arcpy ------------------------------------------------------------------------------
dem = os.path.join(work, "dem.tif")
rows, cols = 50, 60                                       # 3,000 cells: over the copy's limit of 1,000
yy, xx = np.mgrid[0:rows, 0:cols]
z = (1500.0 + 40.0 * np.sin(xx / 7.0) + 30.0 * np.cos(yy / 5.0) + 0.8 * xx).astype(np.float32)
ds = gdal.GetDriverByName("GTiff").Create(dem, cols, rows, 1, gdal.GDT_Float32)
ds.SetGeoTransform((440000.0, 30.0, 0.0, 3900000.0, 0.0, -30.0))
srs = osr.SpatialReference()
srs.ImportFromEPSG(26912)
ds.SetProjection(srs.ExportToWkt())
ds.GetRasterBand(1).WriteArray(z)
ds.FlushCache()
ds = None

arcpy.ImportToolbox(pyt_copy)
RILEY = "Riley et al. 1999 (root of summed squared differences)"


def run(tool, *args, **kwargs):
    """(succeeded, all the messages)"""
    try:
        result = getattr(arcpy.jenness, tool)(*args, **kwargs)
        return True, result.getMessages()
    except arcpy.ExecuteError:
        return False, arcpy.GetMessages()


def out(name):
    return os.path.join(work, name + ".tif")


# an older script: the parameter is not given, and the question is asked as it always was
box["calls"][:] = []
box["answer"] = 7
ok, text = run("TRI", in_raster=dem, out_raster=out("tri_no"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters")
check("4. not given, answered No: asked once, the run stops, nothing is written",
      not ok and len(box["calls"]) == 1 and "Cancelled" in text and not os.path.exists(out("tri_no")),
      (ok, len(box["calls"]), text[-300:]))

box["answer"] = 6
ok, text = run("TRI", in_raster=dem, out_raster=out("tri_yes"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters")
check("4. not given, answered Yes: asked once more, the raster is written",
      ok and len(box["calls"]) == 2 and os.path.exists(out("tri_yes")), (ok, len(box["calls"]), text[-300:]))
check("4. the run's messages name the parameter for scripts", "skip_large_raster_warning=True" in text)

# given by name: not asked, even though the answer waiting is No
box["answer"] = 7
ok, text = run("TRI", in_raster=dem, out_raster=out("tri_skip"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters", skip_large_raster_warning=True)
check("4. True by name: not asked, the raster is written",
      ok and len(box["calls"]) == 2 and os.path.exists(out("tri_skip")), (ok, len(box["calls"]), text[-300:]))
check("4. True by name: the messages say the size and that nothing was asked",
      "is very large (60 x 50 = 3,000 cells)" in text
      and "goes on without asking, because skip_large_raster_warning is True" in text, text[-600:])

# the same numbers with and without the question
a = arcpy.RasterToNumPyArray(out("tri_yes"))
b = arcpy.RasterToNumPyArray(out("tri_skip"))
check("4. the raster is the same whether the question was asked or skipped", a.shape == b.shape and np.array_equal(a, b))

# one run does not answer for the next
ok, text = run("TRI", in_raster=dem, out_raster=out("tri_after"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters")
check("4. the next run without it is asked again", not ok and len(box["calls"]) == 3, (ok, len(box["calls"])))

ok, text = run("TRI", in_raster=dem, out_raster=out("tri_false"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters", skip_large_raster_warning=False)
check("4. False by name: asked", not ok and len(box["calls"]) == 4, (ok, len(box["calls"])))

ok, text = run("TRI", in_raster=dem, out_raster=out("tri_text"), method=RILEY, radius=1.5, radius_units="Cells",
               elev_units="Meters", skip_large_raster_warning="true")
check("4. the text 'true' by name: not asked", ok and len(box["calls"]) == 4, (ok, len(box["calls"]), text[-300:]))

# by position: it is the LAST positional input (TRI has six of its own)
ok, text = run("TRI", dem, out("tri_pos"), RILEY, 1.5, "Cells", "Meters", True)
check("4. True as the seventh positional value: not asked", ok and len(box["calls"]) == 4 and os.path.exists(out("tri_pos")),
      (ok, len(box["calls"]), text[-300:]))
ok, text = run("TRI", dem, out("tri_pos6"), RILEY, 1.5, "Cells", "Meters")
check("4. an older script with six positional values: asked, as it always was", not ok and len(box["calls"]) == 5,
      (ok, len(box["calls"])))

# a tool that reloads the module that asks, in the middle of its own run
ok, text = run("MDOWHillshade", in_raster=dem, out_raster=out("mdow_skip"), elev_units="Meters",
               skip_large_raster_warning=True)
check("4. MDOW Hillshade, True by name: not asked, the raster is written",
      ok and len(box["calls"]) == 5 and os.path.exists(out("mdow_skip")), (ok, len(box["calls"]), text[-400:]))
ok, text = run("MDOWHillshade", in_raster=dem, out_raster=out("mdow_asked"), elev_units="Meters")
check("4. MDOW Hillshade without it: asked", not ok and len(box["calls"]) == 6, (ok, len(box["calls"]), text[-300:]))
check("4. every question was the Large Raster one", all(c[0] == "Large Raster" for c in box["calls"]),
      sorted(set(c[0] for c in box["calls"])))

# ---- the real toolbox was not touched ------------------------------------------------------------------------
real = io.open(os.path.join(TOOLBOXES, "hillshade.py"), encoding="utf-8", newline="").read()
check("the real toolbox still has its limit of 2,000,000,000 cells", real.count(LIMIT_LINE) == 1)

try:
    arcpy.management.ClearWorkspaceCache()
except Exception:
    pass
shutil.rmtree(work, ignore_errors=True)
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
