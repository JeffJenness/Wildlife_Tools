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
using System.IO;
using System.Linq;
using ArcGIS.Desktop.Catalog;
using ArcGIS.Desktop.Core;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData
{
    /// <summary>
    /// The Browse buttons of the Online Data windows: ArcGIS Pro's own
    /// dialogs for choosing where an output goes. Reached only from clicks,
    /// through each window's Actions class, so the panels can still be
    /// built and drawn outside Pro. FeatureClassOrShapefile and Table also
    /// serve windows of the other groups: every box that asks where data
    /// is saved or created has a Browse button (Jeff, 7 December 2026).
    /// </summary>
    internal static class OnlineBrowse
    {
        /// <summary>Asks where to save an output feature class: ArcGIS Pro's
        /// own save dialog, opened at the geodatabase of the path now in
        /// the box when it exists, else at the project's default
        /// geodatabase. Returns the full path of a feature class inside a
        /// file geodatabase, or null when the user cancelled or chose a
        /// place that is not one (the dialog also offers folders, where
        /// the result would be a shapefile, which these tools do not
        /// write: the user is told so). Nothing is created.</summary>
        internal static string FeatureClass(string current, string title, string toolTitle)
        {
            var dlg = new SaveItemDialog
            {
                Title = title,
                Filter = ItemFilters.FeatureClasses_All,
            };
            try
            {
                string start = null;
                string cur = (current ?? "").Trim().Trim('"').Replace('/', '\\').TrimEnd('\\');
                int cut = cur.LastIndexOf('\\');
                if (cut > 0 && Directory.Exists(cur.Substring(0, cut)))
                {
                    start = cur.Substring(0, cut);              // a file geodatabase is a folder on disk
                    // no question here: the window asks when the run starts (OnlineReplace), where it names
                    // every output that exists; asked here as well, the user would answer twice
                    dlg.OverwritePrompt = false;
                }
                dlg.InitialLocation = start ?? Project.Current?.DefaultGeodatabasePath;
            }
            catch (Exception)
            {
            }
            if (dlg.ShowDialog() != true || string.IsNullOrWhiteSpace(dlg.FilePath))
            {
                return null;
            }
            // with an empty DefaultExt the dialog returns the name with a
            // dot after it ("name."): the dot is not part of the name
            string path = dlg.FilePath.Trim().Replace('/', '\\').TrimEnd('\\', '.', ' ');
            foreach (string ext in new[] { ".shp", ".dbf" })
            {
                if (path.EndsWith(ext, StringComparison.OrdinalIgnoreCase))
                {
                    path = path.Substring(0, path.Length - ext.Length);
                }
            }
            // inside a file geodatabase: ".gdb" followed by a separator, then the name, directly
            int at = -1;
            string low = path.ToLowerInvariant();
            for (int i = low.IndexOf(".gdb", StringComparison.Ordinal); i >= 0; i = low.IndexOf(".gdb", i + 4, StringComparison.Ordinal))
            {
                if (i + 4 < low.Length && low[i + 4] == '\\')
                {
                    at = i + 4;
                }
            }
            if (at < 0 || path.IndexOf('\\', at + 1) >= 0 || at + 1 >= path.Length)
            {
                MessageBox.Show("Choose a file geodatabase and type a name for the feature class. It must be saved "
                    + "directly inside a file geodatabase: not in a folder (that would be a shapefile), and not inside a "
                    + "feature dataset.", toolTitle);
                return null;
            }
            string name = path.Substring(at + 1);
            var clean = new System.Text.StringBuilder();
            foreach (char c in name)
            {
                clean.Append(char.IsLetterOrDigit(c) || c == '_' ? c : '_');
            }
            if (clean.Length > 0 && char.IsDigit(clean[0]))
            {
                clean.Insert(0, '_');
            }
            return path.Substring(0, at + 1) + clean;
        }

        // ---- Jeff, 7 December 2026: "A Browse button should be a standard
        // function for all our tools that ask for a location to save or
        // create data." The two dialogs below serve every box that takes a
        // feature class or a table in a geodatabase OR in a folder.

        /// <summary>Asks where to save a feature class that may also be a
        /// shapefile: ArcGIS Pro's own save dialog. Returns the full path:
        /// a name inside a geodatabase, or name.shp in a folder. Null when
        /// the user cancelled. Nothing is created.</summary>
        internal static string FeatureClassOrShapefile(string current, string title, bool ask = true)
        {
            var dlg = new SaveItemDialog
            {
                Title = title,
                DefaultExt = "",
                Filter = ItemFilters.FeatureClasses_All,
            };
            StartAt(dlg, current, ask);
            if (dlg.ShowDialog() != true || string.IsNullOrWhiteSpace(dlg.FilePath))
            {
                return null;
            }
            return SaveTarget(dlg.FilePath, ".shp", new[] { ".shp" }, null);
        }

        /// <summary>Asks where to save a table: ArcGIS Pro's own save
        /// dialog. Returns the full path: a name inside a geodatabase, or in
        /// a folder a name with one of the extensions in
        /// <paramref name="kept"/> (the one typed, else
        /// <paramref name="folderExt"/>). An extension in
        /// <paramref name="dropped"/> is one the dialog may add that the
        /// tool does not write: it is replaced. Null when the user
        /// cancelled. Nothing is created.</summary>
        internal static string Table(string current, string title, string folderExt, string[] kept, string[] dropped,
            bool ask = true)
        {
            var dlg = new SaveItemDialog
            {
                Title = title,
                DefaultExt = "",
                Filter = ItemFilters.Tables_All,
            };
            StartAt(dlg, current, ask);
            if (dlg.ShowDialog() != true || string.IsNullOrWhiteSpace(dlg.FilePath))
            {
                return null;
            }
            return SaveTarget(dlg.FilePath, folderExt, kept, dropped);
        }

        /// <summary>Opens a save dialog at the place of the path now in the
        /// box when that place is there, else at the project's default
        /// geodatabase. <paramref name="ask"/> false: the dialog does not ask
        /// about a dataset that exists, because the window asks when the run
        /// starts (OnlineReplace).</summary>
        private static void StartAt(SaveItemDialog dlg, string current, bool ask = true)
        {
            try
            {
                string start = null;
                string cur = (current ?? "").Trim().Trim('"').Replace('/', '\\').TrimEnd('\\');
                int cut = cur.LastIndexOf('\\');
                if (cut > 0 && Directory.Exists(cur.Substring(0, cut)))
                {
                    start = cur.Substring(0, cut);              // a file geodatabase is a folder on disk
                    dlg.OverwritePrompt = ask;
                }
                dlg.InitialLocation = start ?? Project.Current?.DefaultGeodatabasePath;
            }
            catch (Exception)
            {
            }
        }

        /// <summary>True for a place that is a geodatabase or lies inside
        /// one (a feature dataset): ".gdb" or ".sde" followed by a separator
        /// or ending the path. A folder merely named like My.gdb_exports is
        /// not one.</summary>
        internal static bool InGeodatabase(string place)
        {
            string low = (place ?? "").ToLowerInvariant().Replace('/', '\\').TrimEnd('\\');
            foreach (string ext in new[] { ".gdb", ".sde" })
            {
                for (int i = low.IndexOf(ext, StringComparison.Ordinal); i >= 0;
                     i = low.IndexOf(ext, i + 1, StringComparison.Ordinal))
                {
                    int after = i + ext.Length;
                    if (after == low.Length || low[after] == '\\')
                    {
                        return true;
                    }
                }
            }
            return false;
        }

        /// <summary>The path a save dialog gave, made into the path of the
        /// dataset a tool can write. Inside a geodatabase the name loses any
        /// extension and any character a dataset name cannot hold. In a
        /// folder the name keeps an extension of <paramref name="kept"/>,
        /// and otherwise gets <paramref name="folderExt"/> (a name with no
        /// extension in a folder would be a legacy coverage or INFO table).
        /// With an empty DefaultExt the dialog can return the name with a
        /// dot after it ("name."): the dot is not part of the name. No
        /// position is taken from a lower-cased copy of the path.</summary>
        internal static string SaveTarget(string raw, string folderExt, string[] kept, string[] dropped)
        {
            string path = (raw ?? "").Trim().Replace('/', '\\').TrimEnd('\\', '.', ' ');
            int cut = path.LastIndexOf('\\');
            if (cut <= 0 || cut + 1 >= path.Length)
            {
                return path.Length == 0 ? null : path;
            }
            string place = path.Substring(0, cut);
            string name = path.Substring(cut + 1);
            if (InGeodatabase(place))
            {
                int dot = name.IndexOf('.');
                if (dot > 0)
                {
                    name = name.Substring(0, dot);
                }
                var clean = new System.Text.StringBuilder();
                foreach (char c in name)
                {
                    clean.Append(char.IsLetterOrDigit(c) || c == '_' ? c : '_');
                }
                if (clean.Length > 0 && char.IsDigit(clean[0]))
                {
                    clean.Insert(0, '_');
                }
                return place + "\\" + clean;
            }
            int last = name.LastIndexOf('.');
            string stem = last > 0 ? name.Substring(0, last) : name;
            string ext = last > 0 ? name.Substring(last) : "";
            bool isDropped = Among(ext, dropped);
            if (isDropped || string.Equals(ext, folderExt, StringComparison.OrdinalIgnoreCase))
            {
                // an extension the dialog may have put after the one that was typed: name.csv.dbf is name.csv
                int inner = stem.LastIndexOf('.');
                if (inner > 0 && Among(stem.Substring(inner), kept)
                    && !string.Equals(stem.Substring(inner), ext, StringComparison.OrdinalIgnoreCase))
                {
                    return place + "\\" + stem;
                }
            }
            if (Among(ext, kept))
            {
                return place + "\\" + name;
            }
            return place + "\\" + (isDropped ? stem : name) + folderExt;
        }

        private static bool Among(string ext, string[] list)
        {
            return !string.IsNullOrEmpty(ext) && list != null
                && list.Any(e => string.Equals(e, ext, StringComparison.OrdinalIgnoreCase));
        }

        /// <summary>Asks for a folder or a file geodatabase (where rasters
        /// are written). Returns its path, or null when cancelled.</summary>
        internal static string FolderOrGeodatabase(string current, string title)
        {
            var filter = new BrowseProjectFilter { Name = "Folders and file geodatabases" };
            filter.AddFilter(BrowseProjectFilter.GetFilter(ItemFilters.Folders));
            filter.AddFilter(BrowseProjectFilter.GetFilter(ItemFilters.Geodatabases));
            var dlg = new OpenItemDialog { Title = title, MultiSelect = false, BrowseFilter = filter };
            try
            {
                string cur = (current ?? "").Trim().Trim('"').Replace('/', '\\').TrimEnd('\\');
                int cut = cur.LastIndexOf('\\');
                dlg.InitialLocation = cut > 0 && Directory.Exists(cur.Substring(0, cut))
                    ? cur.Substring(0, cut) : Project.Current?.HomeFolderPath;
            }
            catch (Exception)
            {
            }
            if (dlg.ShowDialog() != true || dlg.Items == null)
            {
                return null;
            }
            return dlg.Items.FirstOrDefault()?.Path;
        }
    }
}
