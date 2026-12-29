// Wildlife and Forestry Tools for ArcGIS Pro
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

using System;
using System.Collections.Generic;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Mapping;

namespace WildlifeTools
{
    // The part of PythonCommand that knows ArcGIS Pro. It is in a file of its
    // own so that the rest can be compiled and tested without ArcGIS Pro
    // (claude_tests/PythonCommandTest).
    internal static partial class PythonCommand
    {
        /// <summary>The comment for a value that names a layer or a table of
        /// the map.</summary>
        internal static string LayerNote(string name, bool table = false) =>
            "\"" + name + "\" is a " + (table ? "table" : "layer") + " of the map, given by its name. The Python window "
            + "of this project finds it by that name; in a script that runs outside ArcGIS Pro, give the path of its "
            + "data instead.";

        /// <summary>How a tool's values become the texts the tool is given:
        /// ArcGIS Pro's own way. Geoprocessing.MakeValueArray cannot be
        /// called outside ArcGIS Pro, so a test there puts a plain one here
        /// (claude_tests/CopyPythonButtonsTest).</summary>
        internal static Func<object[], IReadOnlyList<string>> ValueTexts { get; set; } =
            values => Geoprocessing.MakeValueArray(values);

        /// <summary>The Python command of a run of the tool
        /// <paramref name="toolName"/> of this add-in's toolbox with
        /// <paramref name="values"/>, the same objects a window gives
        /// Geoprocessing.MakeValueArray for the run. Nothing is run. Each
        /// value is written as the text the tool would get, but a layer or
        /// a table of the map by its name, as ArcGIS Pro's own Copy Python
        /// Command gives it, with a note above the call that says so.
        /// <paramref name="more"/> are notes of the window's own.</summary>
        internal static string ForTool(string toolName, object[] values, IEnumerable<string> more = null)
        {
            IReadOnlyList<string> text = ValueTexts(values);
            var list = new List<string>(values.Length);
            var notes = new List<string>();
            if (text.Count != values.Length)
            {
                list.AddRange(text);            // not expected: the values as the tool would get them
            }
            else
            {
                for (int i = 0; i < values.Length; i++)
                {
                    if (values[i] is MapMember member)
                    {
                        string name = member.Name ?? "";
                        list.Add(name);
                        string note = LayerNote(name, member is StandaloneTable);
                        if (!notes.Contains(note))
                        {
                            notes.Add(note);
                        }
                    }
                    else
                    {
                        list.Add(text[i] ?? "");
                    }
                }
            }
            if (more != null)
            {
                foreach (string note in more)
                {
                    if (!string.IsNullOrEmpty(note) && !notes.Contains(note))
                    {
                        notes.Add(note);
                    }
                }
            }
            return Compose(ToolboxPaths.Pyt, toolName, list, notes);
        }
    }
}
