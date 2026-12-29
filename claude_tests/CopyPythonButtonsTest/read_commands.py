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

"""Reads the Python commands that the Copy Python button of the add-in's
windows would put on the clipboard, as Python itself reads them, and says
what is in each. NOTHING IS RUN: each command is only parsed (ast), and no
arcpy is imported.

Called by Program.cs with the path of a JSON file holding a list of command
texts. Prints a JSON list, one entry for each command:
  fault       what is wrong with it, or null. A command is right when it is
              exactly three statements: "import arcpy", the call of
              arcpy.ImportToolbox with the toolbox's path as its one value,
              and the call of arcpy.jenness.<tool> whose values are all text.
  tool        the name of the tool called
  toolbox     the path given to ImportToolbox
  args        the values given by name
  positional  the values given without a name
  comments    the comment lines, without the "#"
"""
import ast
import json
import sys


def dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return None


def is_text(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


def read(text):
    out = {"fault": None, "tool": None, "toolbox": None, "args": {}, "positional": [],
           "comments": [line.strip()[1:].strip() for line in text.splitlines() if line.strip().startswith("#")]}
    try:
        body = ast.parse(text).body
    except SyntaxError as e:
        out["fault"] = "Python cannot read it: %s" % e
        return out
    if len(body) != 3:
        out["fault"] = "%d statements, not 3" % len(body)
        return out
    first, second, third = body
    if not (isinstance(first, ast.Import) and len(first.names) == 1 and first.names[0].name == "arcpy"
            and first.names[0].asname is None):
        out["fault"] = "the first statement is not 'import arcpy'"
        return out
    calls = []
    for node in (second, third):
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
            out["fault"] = "a statement that is not a call"
            return out
        calls.append(node.value)
    box, tool = calls
    if not (dotted(box.func) == "arcpy.ImportToolbox" and len(box.args) == 1 and not box.keywords
            and is_text(box.args[0])):
        out["fault"] = "the second statement is not arcpy.ImportToolbox with one path"
        return out
    out["toolbox"] = box.args[0].value
    name = dotted(tool.func) or ""
    if not name.startswith("arcpy.jenness.") or name.count(".") != 2:
        out["fault"] = "the third statement calls %s, not a tool of arcpy.jenness" % name
        return out
    out["tool"] = name.split(".")[2]
    for a in tool.args:
        if not is_text(a):
            out["fault"] = "a value that is not plain text"
            return out
        out["positional"].append(a.value)
    for k in tool.keywords:
        if k.arg is None or not is_text(k.value):
            out["fault"] = "a named value that is not plain text"
            return out
        if k.arg in out["args"]:
            out["fault"] = "the name %s is given twice" % k.arg
            return out
        out["args"][k.arg] = k.value.value
    return out


with open(sys.argv[1], encoding="utf-8") as fh:
    texts = json.load(fh)
sys.stdout.reconfigure(encoding="utf-8")
print(json.dumps([read(t) for t in texts]))
