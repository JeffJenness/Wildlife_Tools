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

"""Reads back the Python commands that the Copy Python button would put on
the clipboard, as Python itself reads them. NOTHING IS RUN: each command is
only parsed (ast), and no arcpy is imported.

A command is right when it is exactly three statements: "import arcpy", the
call of arcpy.ImportToolbox with the toolbox's path as its one value, and the
call of arcpy.jenness.<tool> whose values are text and are, one for one, the
values the window would give. Anything else in it (a fourth statement, a
value that is not plain text, a value that came back changed) is a fault:
that is how text typed into a window would show if it could ever be read as
code.

Called by Program.cs with the path of a JSON file of cases
[{"text", "tool", "toolbox", "names" (or null), "values"}]; prints one line
for each case, "ok" or what is wrong.
"""
import ast
import io
import json
import sys


def fault(case):
    try:
        tree = ast.parse(case["text"])
    except SyntaxError as e:
        return "Python cannot read it: %s" % e
    body = tree.body
    if len(body) != 3:
        return "%d statements, not 3" % len(body)
    first = body[0]
    if not (isinstance(first, ast.Import) and len(first.names) == 1 and first.names[0].name == "arcpy"
            and first.names[0].asname is None):
        return "the first statement is not 'import arcpy'"

    def call_of(node, dotted):
        if not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)):
            return None
        f, parts = node.value.func, []
        while isinstance(f, ast.Attribute):
            parts.append(f.attr)
            f = f.value
        if not isinstance(f, ast.Name):
            return None
        parts.append(f.id)
        return node.value if ".".join(reversed(parts)) == dotted else None

    def text_of(node):
        return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None

    imp = call_of(body[1], "arcpy.ImportToolbox")
    if imp is None or imp.keywords or len(imp.args) != 1 or text_of(imp.args[0]) != case["toolbox"]:
        return "the second statement does not import the toolbox by its path"
    call = call_of(body[2], "arcpy.jenness." + case["tool"])
    if call is None:
        return "the third statement is not the call of arcpy.jenness.%s" % case["tool"]
    names, values = case["names"], case["values"]
    if names is None:
        if call.keywords or len(call.args) != len(values):
            return "values without names were expected, %d of them" % len(values)
        got = [text_of(a) for a in call.args]
    else:
        if call.args or [k.arg for k in call.keywords] != names:
            return "the names are %r, not %r" % ([k.arg for k in call.keywords], names)
        got = [text_of(k.value) for k in call.keywords]
    for i, (g, v) in enumerate(zip(got, values)):
        if g is None:
            return "value %d is not plain text" % i
        if g != v:
            return "value %d came back as %r, not %r" % (i, g, v)
    return None


def main(path):
    with io.open(path, encoding="utf-8") as fh:
        cases = json.load(fh)
    for case in cases:
        why = fault(case)
        print("ok" if why is None else "FAULT " + why.replace("\n", " "))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
