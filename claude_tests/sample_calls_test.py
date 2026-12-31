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

"""The Python samples of the help, read against the parameters the tools really have.

Every arcpy.jenness.<Tool>(...) call in a tool's help file (.pyt.xml) and on its web page is parsed, and each
argument name must be a parameter of that tool; no parameter may be given twice (once by position and once by
name), and no more values by position than the tool has inputs. The help file must also name the same parameters
as the toolbox. Written on 30 December 2026, when it found an argument on two pages that the tools did not have,
and derived outputs that two help files did not list.

The toolbox is loaded as a plain module: nothing is run and no help file is touched. The web pages are read from
the website's folder when it is there (D:\\ArcGIS_stuff\\Jennessent_Website); without it, only the help files.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B sample_calls_test.py
"""
import ast
import html
import importlib.machinery
import importlib.util
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
SITE = r"D:\ArcGIS_stuff\Jennessent_Website"

sys.path.insert(0, TOOLBOXES)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_read", os.path.join(TOOLBOXES, "JennessEnterprisesTools.pyt"))
spec = importlib.util.spec_from_loader("jenness_pyt_read", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)

passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % (detail,)) if (detail != "" and not cond) else ""))


tools = {c.__name__: c for c in pyt.Toolbox().tools}
params = {}
for name, cls in tools.items():
    ps = cls().getParameterInfo()
    params[name] = ([p.name for p in ps], [p.name for p in ps if p.parameterType != "Derived"])


def jenness_calls(code):
    """The arcpy.jenness calls of a sample, or None when the sample is not plain Python."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and isinstance(n.func.value, ast.Attribute) and n.func.value.attr == "jenness"]


no_file, other_names, wrong_calls, no_tool, not_python = [], [], [], [], []
calls_read = pages_read = 0
have_site = os.path.isdir(SITE)
for name in tools:
    names, inputs = params[name]
    samples = []
    side_path = os.path.join(TOOLBOXES, "JennessEnterprisesTools.%s.pyt.xml" % name)
    if not os.path.exists(side_path):
        no_file.append(name)
    else:
        root = ET.parse(side_path).getroot()
        side = [p.get("name") for p in root.iter("param")]
        if set(side) != set(names) or len(side) != len(names):
            other_names.append("%s: only in the toolbox %s, only in the help file %s" % (
                name, [n for n in names if n not in side], [n for n in side if n not in names]))
        samples += [("help file", html.unescape(c.text or "")) for c in root.iter("code")]
    page = pyt._HELP_PAGES.get(name)
    if have_site and page and os.path.exists(os.path.join(SITE, page)):
        pages_read += 1
        text = io.open(os.path.join(SITE, page), encoding="utf-8").read()
        for m in re.findall(r"<pre[^>]*><code[^>]*>(.*?)</code></pre>", text, re.S):
            code = html.unescape(re.sub(r"</?[A-Za-z][^>]*>", "", m))
            if "arcpy.jenness." in code:
                samples.append(("page", code))
    for where, code in samples:
        found = jenness_calls(code)
        if found is None:
            not_python.append("%s (%s)" % (name, where))
            continue
        for n in found:
            owner = n.func.attr
            if owner not in params:
                no_tool.append("%s (%s): %s" % (name, where, owner))
                continue
            own_names, own_inputs = params[owner]
            calls_read += 1
            kws = [k.arg for k in n.keywords if k.arg]
            unknown = [k for k in kws if k not in own_names]
            twice = [own_inputs[i] for i in range(min(len(n.args), len(own_inputs))) if own_inputs[i] in kws]
            if unknown or twice or len(n.args) > len(own_inputs) or len(kws) != len(set(kws)):
                wrong_calls.append("%s (%s) %s: not a parameter %s, given twice %s, %d values by position of %d" % (
                    name, where, owner, unknown, twice, len(n.args), len(own_inputs)))

check("every tool has a help file", not no_file, no_file)
check("each help file names the parameters the tool has", not other_names, other_names)
check("every tool called in a sample is a tool of the toolbox", not no_tool, no_tool)
check("every argument of every sample call is a parameter of the tool called", not wrong_calls, wrong_calls)
check("samples were read", calls_read > 100, calls_read)
print("     tools: %d | pages read: %d%s | sample calls read: %d | samples that are not plain Python, not read: %d %s" % (
    len(tools), pages_read, "" if have_site else " (the website's folder is not here)", calls_read,
    len(not_python), not_python if not_python else ""))
print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
