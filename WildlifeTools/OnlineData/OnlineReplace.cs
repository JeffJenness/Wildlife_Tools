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
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData
{
    /// <summary>
    /// The question a window asks before a run that would replace datasets
    /// that exist (Jeff, 27 December 2026: the windows ask first, as the
    /// ERA5 Climate Data window does for its file). A window runs its tool
    /// with ArcGIS's "allow tools to overwrite" on, and ArcGIS removes an
    /// existing output of the same name when the run starts. Until this
    /// question a window replaced such a dataset without a word.
    /// </summary>
    internal static class OnlineReplace
    {
        /// <summary>What a window says when the answer was No.</summary>
        internal const string NotStarted = "Nothing was started. The existing data are as they were.";

        /// <summary>A path as it is compared: no quotes, backslashes, no
        /// separator at its end.</summary>
        internal static string Clean(string path) =>
            (path ?? "").Trim().Trim('"').Trim().Replace('/', '\\').TrimEnd('\\');

        /// <summary>The outputs that exist now, each once and in the order
        /// given. A path in a file geodatabase exists when
        /// <paramref name="namesIn"/> lists its name there (null: the
        /// geodatabase could not be read, and nothing is said of it); any
        /// other path when <paramref name="onDisk"/> says so. A path with
        /// no drive (the memory workspace) is never asked about, and a
        /// geodatabase itself is no dataset.</summary>
        internal static List<string> Existing(IEnumerable<string> outputs, Func<string, IEnumerable<string>> namesIn,
            Func<string, bool> onDisk)
        {
            var found = new List<string>();
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var held = new Dictionary<string, IEnumerable<string>>(StringComparer.OrdinalIgnoreCase);
            foreach (string raw in outputs ?? Enumerable.Empty<string>())
            {
                string path = Clean(raw);
                if (path.Length == 0 || !seen.Add(path))
                {
                    continue;
                }
                try
                {
                    if (!Path.IsPathRooted(path))
                    {
                        continue;
                    }
                    string gdb = Stations.StationOutputs.GeodatabaseOf(path);
                    bool there;
                    if (gdb == null)
                    {
                        there = onDisk(path);
                    }
                    else if (gdb.Length == path.Length)
                    {
                        continue;
                    }
                    else
                    {
                        if (!held.TryGetValue(gdb, out IEnumerable<string> names))
                        {
                            names = namesIn(gdb);
                            held[gdb] = names;
                        }
                        string name = path.Substring(path.LastIndexOf('\\') + 1);
                        there = names != null && names.Contains(name, StringComparer.OrdinalIgnoreCase);
                    }
                    if (there)
                    {
                        found.Add(path);
                    }
                }
                catch (Exception)
                {
                    // a path Windows or ArcGIS cannot read: the tool itself says what is wrong with it
                }
            }
            return found;
        }

        /// <summary>The question for outputs that exist, or null when
        /// there is none.</summary>
        internal static string Question(IReadOnlyList<string> existing)
        {
            if (existing == null || existing.Count == 0)
            {
                return null;
            }
            bool one = existing.Count == 1;
            string nl = Environment.NewLine;
            return (one ? "This dataset exists:" : "These datasets exist:") + nl + string.Join(nl, existing) + nl + nl
                + "ArcGIS removes " + (one ? "it" : "them") + " when the run starts, so a run that fails or is cancelled "
                + "leaves nothing in " + (one ? "its" : "their") + " place. To keep " + (one ? "it" : "them")
                + ", answer No and give another name." + nl + nl + (one ? "Replace it?" : "Replace them?");
        }

        /// <summary>The names of the feature classes and tables of a file
        /// geodatabase, or null when it cannot be read (on the worker
        /// thread).</summary>
        private static IEnumerable<string> NamesIn(string gdb)
        {
            if (!gdb.EndsWith(".gdb", StringComparison.OrdinalIgnoreCase) || !Directory.Exists(gdb))
            {
                return null;                    // a connection file, or a geodatabase that is not there yet
            }
            var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            using var g = new ArcGIS.Core.Data.Geodatabase(new ArcGIS.Core.Data.FileGeodatabaseConnectionPath(new Uri(gdb)));
            foreach (var d in g.GetDefinitions<ArcGIS.Core.Data.FeatureClassDefinition>())
            {
                names.Add(d.GetName());
            }
            foreach (var d in g.GetDefinitions<ArcGIS.Core.Data.TableDefinition>())
            {
                names.Add(d.GetName());
            }
            return names;
        }

        /// <summary>A file or folder is there under this name, or, for a
        /// name typed without an extension, the table or shapefile the tool
        /// would make of it in a folder.</summary>
        internal static bool OnDisk(string path) =>
            File.Exists(path) || Directory.Exists(path)
            || (Path.GetExtension(path).Length == 0 && (File.Exists(path + ".dbf") || File.Exists(path + ".shp")));

        /// <summary>True when the run may go on: none of the outputs
        /// exists, or the user answered Yes. Call it on the window's own
        /// thread.</summary>
        internal static async Task<bool> ConfirmAsync(string title, params string[] outputs)
        {
            List<string> existing;
            try
            {
                existing = await QueuedTask.Run(() => Existing(outputs, gdb =>
                {
                    try
                    {
                        return NamesIn(gdb);
                    }
                    catch (Exception)
                    {
                        return null;
                    }
                }, OnDisk));
            }
            catch (Exception)
            {
                return true;                    // what exists could not be told: the tool runs as it always has
            }
            string question = Question(existing);
            return question == null
                || MessageBox.Show(question, title, MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No)
                    == MessageBoxResult.Yes;
        }
    }
}
