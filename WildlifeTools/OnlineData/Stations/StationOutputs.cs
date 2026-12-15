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
using System.IO;
using System.Linq;
using System.Text.Json;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>Where the window saved its two outputs the last time, so
    /// that it offers the same place when it is opened again (Jeff,
    /// 15 December 2026). Remembered for each project: the place of one
    /// project is never offered in another. Kept for the Windows user, in
    /// a file of its own beside weather_station_settings.json, which
    /// belongs to the geoprocessing tool.</summary>
    internal static class StationOutputs
    {
        private const int MostProjects = 100;

        /// <summary>A geodatabase (or a feature dataset of one) or a folder,
        /// and the extension an output gets there ("" in a geodatabase).</summary>
        internal sealed class Place
        {
            internal string Container { get; set; }
            internal string Extension { get; set; } = "";
        }

        private sealed class Entry
        {
            public string Project { get; set; }
            public string Stations { get; set; }
            public string Table { get; set; }
        }

        internal static string SettingsPath()
        {
            string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            if (string.IsNullOrEmpty(local))
            {
                local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            }
            return Path.Combine(local, "JennessEnterprises", "WildlifeTools", "weather_station_outputs.json");
        }

        /// <summary>Remembers the two outputs of a run that ended well. A
        /// file that cannot be written is no fault of the run: the window
        /// then offers the default geodatabase again.</summary>
        internal static void Remember(string project, string stations, string table)
        {
            try
            {
                string key = (project ?? "").Trim();
                List<Entry> all = Read().Where(x => !Same(x.Project, key)).ToList();
                all.Insert(0, new Entry { Project = key, Stations = (stations ?? "").Trim(), Table = (table ?? "").Trim() });
                string path = SettingsPath();
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                string part = path + ".part";
                File.WriteAllText(part, JsonSerializer.Serialize(all.Take(MostProjects).ToList(),
                    new JsonSerializerOptions { WriteIndented = true }));
                File.Move(part, path, true);
            }
            catch (Exception)
            {
                // not remembered
            }
        }

        /// <summary>The place of the project's last station feature class
        /// (or table of values), or null when none is remembered or it is
        /// no longer there.</summary>
        internal static Place Recall(string project, bool table)
        {
            Entry e = Read().FirstOrDefault(x => Same(x.Project, (project ?? "").Trim()));
            return e == null ? null : PlaceOf(table ? e.Table : e.Stations, table ? ".dbf" : ".shp");
        }

        internal static Place PlaceOf(string output, string folderExtension)
        {
            try
            {
                string path = (output ?? "").Trim().Replace('/', '\\').TrimEnd('\\');
                if (path.Length == 0 || !Path.IsPathRooted(path))
                {
                    return null;         // nothing, or the memory workspace
                }
                string container = Path.GetDirectoryName(path);
                if (string.IsNullOrEmpty(container))
                {
                    return null;
                }
                string root = GeodatabaseOf(container);
                if (root != null)
                {
                    // a file geodatabase is a folder, a connection file (.sde) is a file
                    return Directory.Exists(root) || File.Exists(root) ? new Place { Container = container } : null;
                }
                if (!Directory.Exists(container))
                {
                    return null;
                }
                string ext = Path.GetExtension(path);
                return new Place { Container = container, Extension = string.IsNullOrEmpty(ext) ? folderExtension : ext };
            }
            catch (Exception)
            {
                return null;             // a path Windows cannot read
            }
        }

        /// <summary>The geodatabase a path is, or is inside; null for a
        /// folder. The ending must be followed by a separator or end the
        /// path: a folder named My.gdb_exports is no geodatabase.</summary>
        internal static string GeodatabaseOf(string path)
        {
            foreach (string ending in new[] { ".gdb", ".sde" })
            {
                for (int i = path.IndexOf(ending, StringComparison.OrdinalIgnoreCase); i >= 0;
                     i = path.IndexOf(ending, i + 1, StringComparison.OrdinalIgnoreCase))
                {
                    int after = i + ending.Length;
                    if (after == path.Length || path[after] == '\\' || path[after] == '/')
                    {
                        return path.Substring(0, after);
                    }
                }
            }
            return null;
        }

        /// <summary>The first of stem, stem_2, stem_3 ... that is not
        /// taken, as a full path.</summary>
        internal static string FreeName(Place place, string stem, Func<string, bool> taken)
        {
            string name = stem;
            for (int i = 2; taken(name); i++)
            {
                name = stem + "_" + i.ToString(CultureInfo.InvariantCulture);
            }
            return Path.Combine(place.Container, name + place.Extension);
        }

        private static bool Same(string a, string b) => string.Equals(a ?? "", b ?? "", StringComparison.OrdinalIgnoreCase);

        private static List<Entry> Read()
        {
            try
            {
                string path = SettingsPath();
                if (File.Exists(path))
                {
                    return JsonSerializer.Deserialize<List<Entry>>(File.ReadAllText(path))?.Where(x => x != null).ToList()
                        ?? new List<Entry>();
                }
            }
            catch (Exception)
            {
                // a file that cannot be read: nothing is remembered
            }
            return new List<Entry>();
        }
    }
}
