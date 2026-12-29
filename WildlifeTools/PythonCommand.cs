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
using System.Globalization;
using System.Text;

namespace WildlifeTools
{
    /// <summary>
    /// The Python command of a run that one of the add-in's windows would
    /// start: the text its Copy Python button puts on the clipboard (Jeff,
    /// 24 and 27 December 2026).
    ///
    /// A window runs its geoprocessing tool with a list of text values, one
    /// for each of the tool's parameters in the tool's own order. The command
    /// gives the same values to the same tool by way of arcpy, so a script
    /// that runs it asks for what the window would have asked for. Its first
    /// lines import the toolbox from where it is on this computer, which is
    /// the line that ArcGIS Pro's own Copy Python Command gets wrong for a
    /// toolbox inside an add-in.
    ///
    /// Every value goes into the command as a Python string literal and as
    /// nothing else. Text that a person typed into a window can therefore
    /// never be read as Python code, whatever it holds (Jeff, 26 December
    /// 2026: typed text is never a command).
    ///
    /// Plain C#, no ArcGIS and no WPF types, so it can be tested outside
    /// ArcGIS Pro. The parameter names are in PythonCommandNames.cs, which is
    /// written from the toolbox by DevScripts/python_command_names.py.
    /// </summary>
    internal static partial class PythonCommand
    {
        /// <summary>The toolbox's alias: the tools are arcpy.jenness.Name.</summary>
        internal const string Alias = "jenness";

        private const string NewLine = "\r\n";
        private const string Indent = "    ";

        // Words that Python keeps for itself: none of them can name an argument.
        private static readonly HashSet<string> Reserved = new HashSet<string>(StringComparer.Ordinal)
        {
            "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class", "continue", "def",
            "del", "elif", "else", "except", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda",
            "nonlocal", "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
        };

        /// <summary>True for a character that is not written into a command
        /// as it is: one that ends a line, moves the cursor, cannot be seen,
        /// or changes the direction text is shown in. It is written as an
        /// escape in a string, and as a space in a comment.</summary>
        private static bool Hidden(char c) => Hidden(char.GetUnicodeCategory(c));

        private static bool Hidden(UnicodeCategory category)
        {
            switch (category)
            {
                case UnicodeCategory.Control:
                case UnicodeCategory.Format:
                case UnicodeCategory.LineSeparator:
                case UnicodeCategory.ParagraphSeparator:
                case UnicodeCategory.Surrogate:
                case UnicodeCategory.PrivateUse:
                case UnicodeCategory.OtherNotAssigned:
                    return true;
                default:
                    return false;
            }
        }

        /// <summary>True for a name Python takes as the name of an argument
        /// or of a tool: letters of the English alphabet, digits and the
        /// underscore, no digit first, and no word of Python's own.</summary>
        internal static bool IsName(string name)
        {
            if (string.IsNullOrEmpty(name) || Reserved.Contains(name))
            {
                return false;
            }
            for (int i = 0; i < name.Length; i++)
            {
                char c = name[i];
                bool letter = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || c == '_';
                if (!letter && !(i > 0 && c >= '0' && c <= '9'))
                {
                    return false;
                }
            }
            return true;
        }

        /// <summary>True when <paramref name="s"/> can stand between r" and "
        /// exactly as it is: it holds a backslash (or there is no need), no
        /// double quote, nothing hidden, and no backslash at its end, where
        /// Python would read it with the closing quote.</summary>
        private static bool PlainInRaw(string s)
        {
            if (s.IndexOf('\\') < 0 || s.EndsWith("\\", StringComparison.Ordinal))
            {
                return false;
            }
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '"')
                {
                    return false;
                }
                if (char.IsHighSurrogate(c) && i + 1 < s.Length && char.IsLowSurrogate(s[i + 1]))
                {
                    // a whole character beyond the first 65,536
                    if (Hidden(CharUnicodeInfo.GetUnicodeCategory(char.ConvertToUtf32(c, s[i + 1]))))
                    {
                        return false;
                    }
                    i++;
                    continue;
                }
                if (Hidden(c))
                {
                    return false;
                }
            }
            return true;
        }

        /// <summary>A text value as a Python string literal: Python reads the
        /// literal back as exactly this text. A path keeps its backslashes
        /// behind an r, as a person would write it; anything that an r
        /// cannot hold is written with escapes.</summary>
        internal static string Literal(string value)
        {
            string s = value ?? "";
            if (PlainInRaw(s))
            {
                return "r\"" + s + "\"";
            }
            var b = new StringBuilder(s.Length + 2);
            b.Append('"');
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                switch (c)
                {
                    case '\\': b.Append("\\\\"); continue;
                    case '"': b.Append("\\\""); continue;
                    case '\n': b.Append("\\n"); continue;
                    case '\r': b.Append("\\r"); continue;
                    case '\t': b.Append("\\t"); continue;
                }
                if (char.IsHighSurrogate(c) && i + 1 < s.Length && char.IsLowSurrogate(s[i + 1]))
                {
                    // a whole character beyond the first 65,536: as it is, unless it is a hidden one
                    int point = char.ConvertToUtf32(c, s[i + 1]);
                    if (Hidden(CharUnicodeInfo.GetUnicodeCategory(point)))
                    {
                        b.Append("\\U").Append(point.ToString("x8", CultureInfo.InvariantCulture));
                        i++;
                    }
                    else
                    {
                        b.Append(c).Append(s[++i]);
                    }
                }
                else if (Hidden(c))
                {
                    b.Append(c < 0x100 ? "\\x" + ((int)c).ToString("x2", CultureInfo.InvariantCulture)
                        : "\\u" + ((int)c).ToString("x4", CultureInfo.InvariantCulture));
                }
                else
                {
                    b.Append(c);
                }
            }
            return b.Append('"').ToString();
        }

        /// <summary>A note as the text of one comment line: nothing in it can
        /// end the line and begin another.</summary>
        private static string OneLine(string note)
        {
            var b = new StringBuilder(note.Length);
            for (int i = 0; i < note.Length; i++)
            {
                char c = note[i];
                if (char.IsHighSurrogate(c) && i + 1 < note.Length && char.IsLowSurrogate(note[i + 1]))
                {
                    if (Hidden(CharUnicodeInfo.GetUnicodeCategory(char.ConvertToUtf32(c, note[i + 1]))))
                    {
                        b.Append(' ');
                    }
                    else
                    {
                        b.Append(c).Append(note[i + 1]);
                    }
                    i++;
                }
                else
                {
                    b.Append(Hidden(c) ? ' ' : c);
                }
            }
            return b.ToString().Trim();
        }

        /// <summary>The names to give <paramref name="count"/> values of
        /// <paramref name="toolName"/>, or null when the values are better
        /// given without names: the tool is not in the table, the table has
        /// fewer parameters than there are values, or one of the names
        /// cannot be an argument's name (a derived output is marked with a
        /// star and is never given). Without names the values are still in
        /// the tool's own order, which is the order the window runs them in.</summary>
        internal static string[] NamesFor(string toolName, int count)
        {
            if (toolName == null || !ParameterNames.TryGetValue(toolName, out string[] all) || all.Length < count)
            {
                return null;
            }
            var names = new string[count];
            for (int i = 0; i < count; i++)
            {
                if (!IsName(all[i]))
                {
                    return null;
                }
                names[i] = all[i];
            }
            return names;
        }

        /// <summary>The whole command: the two import lines with the
        /// toolbox's path on this computer, then the call of the tool with
        /// one value on each line. <paramref name="notes"/> are comment
        /// lines above the call.</summary>
        internal static string Compose(string toolboxPath, string toolName, IReadOnlyList<string> values,
            IEnumerable<string> notes = null)
        {
            if (!IsName(toolName))
            {
                throw new ArgumentException("Not the name of a tool: " + toolName, nameof(toolName));
            }
            if (values == null)
            {
                throw new ArgumentNullException(nameof(values));
            }
            var b = new StringBuilder();
            b.Append("import arcpy").Append(NewLine);
            b.Append("arcpy.ImportToolbox(").Append(Literal(toolboxPath)).Append(')').Append(NewLine);
            if (notes != null)
            {
                foreach (string note in notes)
                {
                    string line = OneLine(note ?? "");
                    if (line.Length > 0)
                    {
                        b.Append("# ").Append(line).Append(NewLine);
                    }
                }
            }
            string[] names = NamesFor(toolName, values.Count);
            b.Append("arcpy.").Append(Alias).Append('.').Append(toolName).Append('(');
            for (int i = 0; i < values.Count; i++)
            {
                b.Append(NewLine).Append(Indent);
                if (names != null)
                {
                    b.Append(names[i]).Append('=');
                }
                b.Append(Literal(values[i]));
                if (i < values.Count - 1)
                {
                    b.Append(',');
                }
            }
            return b.Append(')').Append(NewLine).ToString();
        }
    }
}
