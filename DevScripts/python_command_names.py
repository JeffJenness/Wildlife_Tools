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

"""Writes WildlifeTools/PythonCommandNames.cs: the parameter names of the
tools that the add-in's own windows run, in each tool's own order, for the
Copy Python button of those windows (PythonCommand.cs, PythonCopy.cs).

The names are read from the toolbox itself (each tool's getParameterInfo),
from a copy of the Toolboxes folder in a temporary folder, so that nothing in
the add-in's own folder is touched. A derived output, which a call from
Python does not give, is written with a star before its name.

Run with Pro's Python after a change to the parameters of one of the tools
below, or after a window is given the button for another tool:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" python_command_names.py
With --check it writes nothing and ends with 1 when the file is not what it
would write (claude_tests/python_command_test.py does this).
"""
import importlib.machinery
import importlib.util
import io
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ADDIN = os.path.join(HERE, "..", "WildlifeTools")
TOOLBOXES = os.path.join(ADDIN, "Toolboxes")
TARGET = os.path.normpath(os.path.join(ADDIN, "PythonCommandNames.cs"))

# The tools that a window of the add-in runs itself. A tool that only opens
# in the Geoprocessing pane has ArcGIS Pro's own menu beside its Run button.
TOOLS = [
    "BAERBurnSeverity",
    "BottleneckAnalysis",
    "ConvertFieldUnits",
    "CreateArrayAlongAxes",
    "ERA5ClimateData",
    "GBIFSpeciesOccurrences",
    "GriddedWindData",
    "INaturalistObservations",
    "MTBSBurnSeverity",
    "MovebankAnimalTracks",
    "PlotDesigner",
    "RAVGBurnSeverity",
    "RepeatingShapes",
    "WeatherStationData",
]

HEAD = """// Wildlife and Forestry Tools for ArcGIS Pro
// Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version, together with the additional terms
// in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
// Memorial Award notice, marking of modified versions, use of names,
// and an additional permission to link with ArcGIS Pro).
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

// WRITTEN BY DevScripts/python_command_names.py FROM THE TOOLBOX. Do not
// edit it by hand: change the tool, then run that script again.

using System;
using System.Collections.Generic;

namespace WildlifeTools
{
    internal static partial class PythonCommand
    {
        /// <summary>The parameters of the tools that the add-in's own windows
        /// run, in each tool's own order. A star marks a derived output,
        /// which a call from Python does not give.</summary>
        private static readonly Dictionary<string, string[]> ParameterNames =
            new Dictionary<string, string[]>(StringComparer.Ordinal)
        {
"""

TAIL = """        };
    }
}
"""


def parameter_names():
    """{tool: [name, ...]} read from a copy of the toolbox."""
    work = tempfile.mkdtemp(prefix="python_command_names_")
    try:
        copy_dir = os.path.join(work, "Toolboxes_copy")
        shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
        sys.path.insert(0, copy_dir)
        try:
            loader = importlib.machinery.SourceFileLoader(
                "jenness_pyt_names", os.path.join(copy_dir, "JennessEnterprisesTools.pyt"))
            spec = importlib.util.spec_from_loader("jenness_pyt_names", loader)
            pyt = importlib.util.module_from_spec(spec)
            loader.exec_module(pyt)
            out = {}
            for tool in TOOLS:
                names = []
                for p in getattr(pyt, tool)().getParameterInfo():
                    names.append(("*" if p.parameterType == "Derived" else "") + p.name)
                out[tool] = names
            return out
        finally:
            sys.path.remove(copy_dir)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def text_for(names):
    lines = [HEAD]
    for tool in sorted(names):
        lines.append('            ["%s"] = new[]\n            {\n' % tool)
        row = "                "
        for name in names[tool]:
            piece = '"%s", ' % name
            if len(row) + len(piece) > 110:
                lines.append(row.rstrip() + "\n")
                row = "                "
            row += piece
        lines.append(row.rstrip() + "\n            },\n")
    lines.append(TAIL)
    return "".join(lines)


def current():
    if not os.path.isfile(TARGET):
        return None
    with io.open(TARGET, encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def main(argv):
    wanted = text_for(parameter_names())
    if "--check" in argv:
        same = current() == wanted
        print("PythonCommandNames.cs is %s" % ("as the toolbox gives it" if same else "NOT as the toolbox gives it: "
                                                "run DevScripts/python_command_names.py"))
        return 0 if same else 1
    with io.open(TARGET, "w", encoding="utf-8", newline="") as fh:
        fh.write(wanted.replace("\n", "\r\n"))             # the add-in's C# files have Windows line endings
    print("wrote %s (%d tools)" % (os.path.relpath(TARGET, os.path.join(HERE, "..")), len(TOOLS)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
