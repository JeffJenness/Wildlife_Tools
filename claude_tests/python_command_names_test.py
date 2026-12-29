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

"""The Copy Python button of the add-in's windows names each value by the
tool's own parameter name. The names are kept in
WildlifeTools/PythonCommandNames.cs, which DevScripts/python_command_names.py
writes from the toolbox. This checks that the file is what the toolbox gives
now: a parameter added to one of those tools, or renamed, without the file
being written again, fails here. (Where the two disagree the button still
copies a command that is right: it gives the values without names.)

Nothing is run and nothing in the add-in's folder is touched: the toolbox is
read from a copy in a temporary folder.

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" python_command_names_test.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "DevScripts"))
import python_command_names as N  # noqa: E402

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL  %s  %s" % (name, detail))


names = N.parameter_names()
check("every tool a window runs is read from the toolbox, with parameters", sorted(names) == sorted(N.TOOLS)
      and all(len(v) > 0 for v in names.values()), sorted(names))
check("PythonCommandNames.cs is what the toolbox gives now (if not: run DevScripts/python_command_names.py)",
      N.current() == N.text_for(names))
fewer = dict(names)
fewer["ERA5ClimateData"] = names["ERA5ClimateData"][:-1]
check("the check would tell: with one parameter fewer the file is not what the toolbox gives",
      N.current() != N.text_for(fewer))
check("a derived output is marked, and none stands before a parameter that a call gives",
      all(not any(n.startswith("*") for n in v[:len([x for x in v if not x.startswith("*")])]) for v in names.values())
      and names["ERA5ClimateData"][13].startswith("*"), names["ERA5ClimateData"])

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
