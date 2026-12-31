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
using System.ComponentModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using ArcGIS.Desktop.Core;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>A study area the window offers: the map's extent, a layer
    /// of the map (with a distance), or NOAA station IDs.</summary>
    internal sealed class StationArea
    {
        internal const int KindExtent = 0;
        internal const int KindLayer = 1;
        internal const int KindIds = 2;

        internal int Kind { get; set; }
        internal FeatureLayer Layer { get; set; }
        internal bool NeedsDistance { get; set; }
        public string Label { get; set; }
        public string Note { get; set; }
        public override string ToString() => Label;
    }

    /// <summary>One station of the list: what the tool's list file says of
    /// it, and whether the user keeps it checked.</summary>
    public sealed class StationRow : INotifyPropertyChanged
    {
        private bool _use = true;

        public bool Use
        {
            get => _use;
            set
            {
                if (_use != value)
                {
                    _use = value;
                    PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(nameof(Use)));
                }
            }
        }

        public string Id { get; set; }
        public string Name { get; set; }
        public string Kind { get; set; }
        public string Country { get; set; }
        public string Elevation { get; set; }
        public string Years { get; set; }
        public string Elements { get; set; }
        /// <summary>For a GHCN-Daily station: the years of the hourly
        /// reports NOAA files under the SAME ID, from which its days go on
        /// where its daily record stops; empty when there are none. The
        /// same ID is the only thing that joins an hourly record to a daily
        /// station (Jeff, 7 December 2026): never distance, never the WMO
        /// number.</summary>
        public string Hourly { get; set; }

        /// <summary>The nearest other record of the list within 2 km of
        /// this one, with the distance; empty when there is none. Nothing
        /// is left out for being near: the user sees the pair and may
        /// uncheck one (Jeff, 7 December 2026).</summary>
        public string Near { get; set; }

        /// <summary>What a run may download for this station, by the
        /// tool's own estimate (download_files and download_bytes of the
        /// list file): the files that are not in the folder yet, and the
        /// kept files old enough to be compared with NOAA's. Not columns
        /// of the list.</summary>
        internal int DownloadFiles { get; set; }
        internal long DownloadBytes { get; set; }

        public event PropertyChangedEventHandler PropertyChanged;
    }

    /// <summary>What one code of the Elements column means, in the words
    /// of the geoprocessing tool (its list file carries them, so the
    /// window keeps no second copy).</summary>
    public sealed class ElementCode
    {
        public string Code { get; set; }
        public string Meaning { get; set; }
        public string Units { get; set; }
        /// <summary>Whether a station of the list has it.</summary>
        public bool Listed { get; set; }
    }

    /// <summary>What the tool's list file holds.</summary>
    internal sealed class StationListing
    {
        internal List<StationRow> Rows { get; } = new List<StationRow>();
        internal List<ElementCode> Codes { get; } = new List<ElementCode>();
        internal List<string> LeftOut { get; } = new List<string>();
        /// <summary>What a run for the whole list may download, in the
        /// tool's own sentence.</summary>
        internal string DownloadWords { get; set; } = "";
        internal string InventoryEnds { get; set; }
        internal string From { get; set; }
        internal string To { get; set; }

        /// <summary>How many rows have another record of the list within
        /// <see cref="NearKm"/> kilometers.</summary>
        internal int NearCount => Rows.Count(r => !string.IsNullOrEmpty(r.Near));

        /// <summary>The distance the tool calls near (near_km of the list
        /// file; 2 when the file does not say).</summary>
        internal double NearKm { get; set; } = 2.0;

        /// <summary>The window asks before a run that may download more
        /// than this many bytes, or whose pauses between requests alone
        /// last longer than this many seconds (ask_above_bytes,
        /// ask_above_seconds and pause_seconds of the list file: the
        /// tool's own numbers, so the window keeps no second copy; these
        /// are for a list file that does not say).</summary>
        internal long AskAboveBytes { get; set; } = 500L * 1000 * 1000;
        internal double AskAboveSeconds { get; set; } = 600.0;
        internal double PauseSeconds { get; set; } = 0.5;

        /// <summary>Reads the JSON file weather_stations.plan_listing wrote.
        /// Throws when it cannot be read.</summary>
        internal static StationListing Read(string path)
        {
            var listing = new StationListing();
            using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
            JsonElement root = doc.RootElement;
            listing.DownloadWords = Text(root, "download_words");
            listing.InventoryEnds = Text(root, "hourly_inventory_ends");
            listing.From = Text(root, "date_from");
            listing.To = Text(root, "date_to");
            if (root.TryGetProperty("near_km", out JsonElement nk) && nk.ValueKind == JsonValueKind.Number)
            {
                listing.NearKm = nk.GetDouble();
            }
            if (PositiveNumber(root, "ask_above_bytes", out double askBytes))
            {
                listing.AskAboveBytes = (long)askBytes;
            }
            if (PositiveNumber(root, "ask_above_seconds", out double askSeconds))
            {
                listing.AskAboveSeconds = askSeconds;
            }
            if (PositiveNumber(root, "pause_seconds", out double pause))
            {
                listing.PauseSeconds = pause;
            }
            if (root.TryGetProperty("stations", out JsonElement stations) && stations.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement s in stations.EnumerateArray())
                {
                    listing.Rows.Add(RowOf(s));
                }
            }
            if (root.TryGetProperty("codes", out JsonElement codes) && codes.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement c in codes.EnumerateArray())
                {
                    listing.Codes.Add(new ElementCode
                    {
                        Code = Text(c, "code"),
                        Meaning = Text(c, "label"),
                        Units = Text(c, "units"),
                        Listed = c.TryGetProperty("listed", out JsonElement on) && on.ValueKind == JsonValueKind.True,
                    });
                }
            }
            if (root.TryGetProperty("left_out", out JsonElement left) && left.ValueKind == JsonValueKind.Array)
            {
                foreach (JsonElement s in left.EnumerateArray())
                {
                    listing.LeftOut.Add(Text(s, "id") + " " + Text(s, "name") + ": " + Text(s, "why"));
                }
            }
            return listing;
        }

        private static StationRow RowOf(JsonElement s)
        {
            CultureInfo cc = CultureInfo.CurrentCulture;
            string y0 = Text(s, "first_year"), y1 = Text(s, "last_year");
            string years = y0 == "" ? "" : y0 == y1 ? y0 : y0 + " to " + y1;
            string hourly = "";
            string near = NearOf(s, cc, out _);
            if (s.TryGetProperty("hourly", out JsonElement t) && t.ValueKind == JsonValueKind.Object)
            {
                // the hourly reports of the station's own ID: their years
                string h0 = Text(t, "first_year"), h1 = Text(t, "last_year");
                hourly = h0 == "" ? "yes" : h0 == h1 ? h0 : h0 + " to " + h1;
            }
            string elements = "";
            if (s.TryGetProperty("elements", out JsonElement els) && els.ValueKind == JsonValueKind.Array)
            {
                elements = string.Join(" ", els.EnumerateArray().Select(x => x.GetString()));
            }
            string elev = "";
            if (s.TryGetProperty("elevation", out JsonElement ev) && ev.ValueKind == JsonValueKind.Number)
            {
                elev = ev.GetDouble().ToString("0", cc) + " m";
            }
            return new StationRow
            {
                Id = Text(s, "id"),
                Name = Text(s, "name"),
                Kind = Text(s, "kind"),
                Country = Text(s, "country"),
                Elevation = elev,
                Years = years,
                Elements = elements == "" && Text(s, "kind").StartsWith("GHCNh", StringComparison.Ordinal)
                    ? "(hourly reports)" : elements,
                Hourly = hourly,
                Near = near,
                DownloadFiles = PositiveNumber(s, "download_files", out double files) ? (int)Math.Min(files, int.MaxValue) : 0,
                DownloadBytes = PositiveNumber(s, "download_bytes", out double bytes) ? (long)Math.Min(bytes, long.MaxValue / 2) : 0,
            };
        }

        /// <summary>A number of the list file that is above zero and not
        /// beyond what can be counted; false for anything else.</summary>
        private static bool PositiveNumber(JsonElement of, string name, out double value)
        {
            value = 0;
            if (of.ValueKind != JsonValueKind.Object || !of.TryGetProperty(name, out JsonElement v)
                || v.ValueKind != JsonValueKind.Number || !v.TryGetDouble(out double got)
                || double.IsNaN(got) || double.IsInfinity(got) || got <= 0)
            {
                return false;
            }
            value = got;
            return true;
        }

        /// <summary>"ID name, 0.4 km" of a record's near_id, near_name and
        /// near_km in the list file, or "" when it has none.</summary>
        private static string NearOf(JsonElement s, CultureInfo cc, out double km)
        {
            km = double.NaN;
            string id = Text(s, "near_id");
            if (id == "")
            {
                return "";
            }
            if (s.TryGetProperty("near_km", out JsonElement k) && k.ValueKind == JsonValueKind.Number)
            {
                km = k.GetDouble();
            }
            string name = Text(s, "near_name");
            return id + (name == "" ? "" : " " + name) + (double.IsNaN(km) ? "" : ", " + km.ToString("0.00", cc) + " km");
        }

        private static string Text(JsonElement e, string name)
        {
            if (!e.TryGetProperty(name, out JsonElement v))
            {
                return "";
            }
            return v.ValueKind switch
            {
                JsonValueKind.String => v.GetString() ?? "",
                JsonValueKind.Number => v.GetRawText(),
                _ => "",
            };
        }
    }

    /// <summary>The window's requests of the geoprocessing tool Weather
    /// Station Data (weather_stations.py), in the tool's parameter order.</summary>
    internal static class StationsActions
    {
        internal const string ToolName = "WeatherStationData";
        internal const string StepDaily = "Daily";
        internal const string StepMonthly = "Monthly";
        internal const string StepHourly = "Hourly";
        internal const string ClockLocal = "Local standard time (from each station's longitude)";
        internal const string ClockUtc = "UTC";

        internal static string ToolboxPath => OnlineToolRunner.ToolboxPath;

        /// <summary>What a run asks for.</summary>
        internal sealed class Request
        {
            internal StationArea Area { get; set; }
            internal double DistanceKm { get; set; }
            internal string Ids { get; set; }
            internal string TimeStep { get; set; } = StepDaily;
            internal DateTime First { get; set; }
            internal DateTime Last { get; set; }
            internal string Clock { get; set; } = ClockLocal;
            internal string StationsPath { get; set; }
            internal string TablePath { get; set; }
            internal string Folder { get; set; }
            internal bool KeepDownloads { get; set; } = true;
            internal bool KeepFlagged { get; set; }
            internal string ListFile { get; set; }

            /// <summary>The largest download the run allows, in GB; 0 for
            /// the tool's own (2 GB). The window has no box for it: it
            /// asks before a large download and, on Yes, allows it here.</summary>
            internal double MaxDownloadGb { get; set; }
        }

        /// <summary>The question the window asks before it starts a run for
        /// these stations (the ones left checked), or null when the run is
        /// small enough to start without one: its download may be more
        /// than the list's AskAboveBytes, or the pauses between its
        /// requests alone last longer than AskAboveSeconds. How long the
        /// files themselves take depends on the connection, which is not
        /// known, and the question says so. <paramref name="bytes"/> is
        /// the estimate for the stations given.</summary>
        internal static string LargeDownloadQuestion(IEnumerable<StationRow> stations, StationListing listing,
            bool keepDownloads, out long bytes)
        {
            bytes = 0;
            if (stations == null || listing == null)
            {
                return null;
            }
            long files = 0;
            int count = 0;
            foreach (StationRow row in stations)
            {
                count++;
                files += Math.Max(0, row.DownloadFiles);
                bytes += Math.Max(0L, row.DownloadBytes);
            }
            double pauses = files * listing.PauseSeconds;
            if (bytes <= listing.AskAboveBytes && pauses <= listing.AskAboveSeconds)
            {
                return null;
            }
            CultureInfo cc = CultureInfo.CurrentCulture;
            string text = "The " + count.ToString("N0", cc) + " station" + (count == 1 ? "" : "s") + " checked may need a download of up to about "
                + SizeWords(bytes) + " from NOAA, in " + files.ToString("N0", cc) + " file" + (files == 1 ? "" : "s")
                + ". That is the tool's estimate: the files that are not in the folder of downloaded files yet, and the kept "
                + "files that are old enough to be compared with NOAA's.";
            if (pauses >= 60)
            {
                text += " The pauses the tool keeps between its requests to NOAA take about "
                    + Math.Round(pauses / 60.0).ToString("N0", cc) + " minute" + (Math.Round(pauses / 60.0) == 1 ? "" : "s")
                    + " by themselves.";
            }
            text += " How long the files take depends on your connection.";
            text += keepDownloads
                ? "\n\nThe files are kept in the folder of downloaded files, so a later run does not download them again."
                : "\n\n\"Keep the downloaded files for later runs\" is unchecked, so the files this run downloads are deleted when it ends.";
            return text + "\n\nStart the download?";
        }

        /// <summary>The largest download, in GB, that a run is allowed after
        /// the user has said Yes to an estimate of <paramref name="bytes"/>:
        /// twice the estimate, and never less than the tool's own 2 GB. The
        /// tool still stops a run whose plan has grown far beyond what was
        /// agreed to.</summary>
        internal static double MaxGbFor(long bytes) => Math.Max(2.0, Math.Ceiling(2.0 * Math.Max(0L, bytes) / 1e9));

        internal const string LargeNotStarted = "Nothing was started. Uncheck stations or shorten the dates for a smaller download.";

        internal static bool Confirm(string question) =>
            ArcGIS.Desktop.Framework.Dialogs.MessageBox.Show(question, "Weather Station Data", System.Windows.MessageBoxButton.YesNo,
                System.Windows.MessageBoxImage.Question, System.Windows.MessageBoxResult.No) == System.Windows.MessageBoxResult.Yes;

        /// <summary>A size in the words the tool's own messages use.</summary>
        internal static string SizeWords(long n) =>
            n < 1024 ? n.ToString("N0", CultureInfo.CurrentCulture) + " bytes"
            : n < 1024 * 1024 ? (n / 1024.0).ToString("0", CultureInfo.CurrentCulture) + " KB"
            : n < 1024L * 1024 * 1024 ? (n / 1048576.0).ToString("0.0", CultureInfo.CurrentCulture) + " MB"
            : (n / 1073741824.0).ToString("0.00", CultureInfo.CurrentCulture) + " GB";

        /// <summary>Runs the tool. A run that only lists the stations is not
        /// put in the Geoprocessing History and adds nothing to the map.</summary>
        internal static async Task<IGPResult> RunToolAsync(Request r, Action<string, int> onMessage,
            Action<string, int> onProgress, CancellationToken ct)
        {
            bool listing = !string.IsNullOrEmpty(r.ListFile);
            IReadOnlyList<string> args = Geoprocessing.MakeValueArray(await ToolValuesAsync(r));
            return await OnlineToolRunner.RunAsync(ToolName, args, onMessage, onProgress, ct, record: !listing);
        }

        /// <summary>The Python command of the run that RunToolAsync would
        /// start for <paramref name="r"/>, for the Copy Python button.
        /// Nothing is run and nothing is asked of NOAA.</summary>
        internal static async Task<string> PythonAsync(Request r) =>
            OnlineToolRunner.Python(ToolName, await ToolValuesAsync(r));

        /// <summary>What the tool is given for <paramref name="r"/>: one
        /// value for each of its parameters, in the tool's parameter order.
        /// The run and the Copy Python button both take them from here.</summary>
        private static async Task<object[]> ToolValuesAsync(Request r)
        {
            CultureInfo inv = CultureInfo.InvariantCulture;
            object layerArg = "";
            string distanceArg = "";
            object extentArg = "";
            string idsArg = "";
            if (!string.IsNullOrWhiteSpace(r.Ids))
            {
                idsArg = r.Ids.Trim();
            }
            else if (r.Area != null && r.Area.Kind == StationArea.KindLayer && r.Area.Layer != null)
            {
                layerArg = r.Area.Layer;
                distanceArg = r.DistanceKm.ToString("0.######", inv) + " Kilometers";
            }
            else if (r.Area != null && r.Area.Kind == StationArea.KindExtent)
            {
                extentArg = await QueuedTask.Run(() => (object)(MapView.Active?.Extent
                    ?? throw new InvalidOperationException("There is no active map view, so there is no map extent to use.")));
            }
            else
            {
                throw new InvalidOperationException("Choose a study area, or give station IDs, on the first tab.");
            }
            bool listing = !string.IsNullOrEmpty(r.ListFile);
            return new object[]
            {
                layerArg,
                distanceArg,
                extentArg,
                idsArg,
                r.TimeStep,
                r.First.ToString("yyyy-MM-dd", inv),
                r.Last.ToString("yyyy-MM-dd", inv),
                r.Clock,
                listing ? "" : r.StationsPath ?? "",
                listing ? "" : r.TablePath ?? "",
                r.Folder ?? "",
                r.KeepDownloads ? "true" : "false",
                r.KeepFlagged ? "true" : "false",
                // the largest download: empty for the tool's own, or what the user agreed to in the window
                !listing && r.MaxDownloadGb > 0 ? r.MaxDownloadGb.ToString("0.###", inv) : "",
                listing ? r.ListFile : "",
            };
        }

        internal static int Severity(IGPMessage m) => OnlineToolRunner.Severity(m);

        /// <summary>The study areas the active map offers: its extent, and
        /// every layer of points, polylines or polygons.</summary>
        internal static Task<List<StationArea>> ListAreasAsync()
        {
            return QueuedTask.Run(() =>
            {
                var list = new List<StationArea>();
                Map map = MapView.Active?.Map;
                if (map != null)
                {
                    list.Add(new StationArea
                    {
                        Kind = StationArea.KindExtent,
                        Label = "The current map extent",
                        Note = "The stations inside the area the active map view shows right now.",
                    });
                    foreach (FeatureLayer fl in map.GetLayersAsFlattenedList().OfType<FeatureLayer>())
                    {
                        try
                        {
                            bool polygons = fl.ShapeType == ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolygon;
                            bool other = fl.ShapeType == ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolyline
                                || fl.ShapeType == ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint
                                || fl.ShapeType == ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint;
                            if (!polygons && !other)
                            {
                                continue;
                            }
                            long sel = 0;
                            try { sel = fl.GetSelection()?.GetCount() ?? 0; } catch { }
                            list.Add(new StationArea
                            {
                                Kind = StationArea.KindLayer,
                                Layer = fl,
                                NeedsDistance = !polygons,
                                Label = fl.Name,
                                Note = (polygons
                                        ? "The stations inside its polygons, or within the distance of them."
                                        : "The stations within the distance of its " + (fl.ShapeType ==
                                          ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolyline ? "polylines." : "points."))
                                    + (sel > 0 ? " Only the " + sel.ToString("N0", CultureInfo.CurrentCulture)
                                       + " selected features are used." : "")
                                    + (string.IsNullOrWhiteSpace(fl.DefinitionQuery) ? "" : " Its definition query is honored."),
                            });
                        }
                        catch
                        {
                            // a layer that cannot be described is not offered
                        }
                    }
                }
                list.Add(new StationArea
                {
                    Kind = StationArea.KindIds,
                    Label = "Station IDs",
                    Note = "NOAA's IDs of the stations, separated by commas: GHCN-Daily IDs such as USW00013996, GHCNh IDs "
                        + "such as KEI0000HKJK.",
                });
                return list;
            });
        }

        /// <summary>The project's default geodatabase, or null.</summary>
        internal static string DefaultGeodatabase()
        {
            try
            {
                return Project.Current?.DefaultGeodatabasePath;
            }
            catch (Exception)
            {
                return null;
            }
        }

        /// <summary>Browse for the station feature class: a name inside a
        /// geodatabase, or a shapefile in a folder (the engine writes
        /// both). The full path, or null when cancelled.</summary>
        internal static string BrowseStations(string current) =>
            OnlineBrowse.FeatureClassOrShapefile(current, "Save the stations as", false);

        /// <summary>Browse for the table of values: a name inside a
        /// geodatabase, or in a folder a dBASE table (.dbf, the form a name
        /// without an extension gets) or comma-separated text (.csv, kept
        /// when it is typed). The full path, or null when cancelled.</summary>
        internal static string BrowseTable(string current) =>
            OnlineBrowse.Table(current, "Save the table of values as", ".dbf", new[] { ".dbf", ".csv" }, null, false);

        /// <summary>The folder of downloaded files that the engine remembers
        /// for this Windows user (weather_stations.py keeps it in
        /// weather_station_settings.json), or null. Read only.</summary>
        internal static string RememberedFolder()
        {
            try
            {
                string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
                if (string.IsNullOrEmpty(local))
                {
                    local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                }
                string path = Path.Combine(local, "JennessEnterprises", "WildlifeTools", "weather_station_settings.json");
                if (!File.Exists(path))
                {
                    return null;
                }
                using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path));
                if (doc.RootElement.ValueKind == JsonValueKind.Object
                    && doc.RootElement.TryGetProperty("download_folder", out JsonElement f)
                    && f.ValueKind == JsonValueKind.String)
                {
                    string text = f.GetString();
                    return string.IsNullOrWhiteSpace(text) ? null : text.Trim();
                }
            }
            catch (Exception)
            {
                // a settings file that cannot be read: nothing is remembered
            }
            return null;
        }

        /// <summary>The folder a run uses when none is given, and what
        /// there is to say about it.</summary>
        internal sealed class FolderChoice
        {
            internal string Folder { get; set; }
            /// <summary>The remembered folder that cannot be found, when
            /// the default folder stands in for it; else null.</summary>
            internal string Lost { get; set; }
            /// <summary>The remembered folder is gone, and is made again
            /// in the same place.</summary>
            internal bool Remade { get; set; }
        }

        /// <summary>The folder of downloaded files the tool would use now:
        /// weather_stations.choose_folder with nothing given, step for
        /// step. The remembered folder; the same place again when only the
        /// folder itself is gone; Weather_Station_downloads in the Windows
        /// user folder when nothing is remembered, or when the remembered
        /// folder's drive cannot be found.</summary>
        internal static FolderChoice FolderInUse()
        {
            string home = Environment.GetEnvironmentVariable("USERPROFILE");
            if (string.IsNullOrEmpty(home))
            {
                home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            }
            string standard = Path.Combine(home, "Weather_Station_downloads");
            string kept = RememberedFolder();
            if (string.IsNullOrEmpty(kept) || SameFolder(kept, standard))
            {
                return new FolderChoice { Folder = standard };
            }
            if (Directory.Exists(kept))
            {
                return new FolderChoice { Folder = kept };
            }
            string above = Path.GetDirectoryName(kept.TrimEnd('\\', '/'));
            if (!string.IsNullOrEmpty(above) && Directory.Exists(above))
            {
                return new FolderChoice { Folder = kept, Remade = true };
            }
            return new FolderChoice { Folder = standard, Lost = kept };
        }

        internal static bool SameFolder(string a, string b)
        {
            string Plain(string p) => (p ?? "").Trim().Trim('"').Trim().Replace('/', '\\').TrimEnd('\\');
            return Plain(a).Length > 0 && string.Equals(Plain(a), Plain(b), StringComparison.OrdinalIgnoreCase);
        }

        /// <summary>Where the folder dialog opens: the folder now in the box
        /// when it is there, else the nearest folder above it that is, else
        /// the folder the tool remembers, else null (Windows chooses).</summary>
        internal static string FolderToStartIn(string current)
        {
            try
            {
                string cur = (current ?? "").Trim().Trim('"').Trim();
                while (!string.IsNullOrEmpty(cur))
                {
                    if (Directory.Exists(cur))
                    {
                        return cur;
                    }
                    cur = Path.GetDirectoryName(cur.TrimEnd('\\', '/'));
                }
                string kept = RememberedFolder();
                if (!string.IsNullOrEmpty(kept) && Directory.Exists(kept))
                {
                    return kept;
                }
            }
            catch (Exception)
            {
                // a path Windows cannot read: the dialog opens where Windows chooses
            }
            return null;
        }

        /// <summary>The open project's file, or "".</summary>
        internal static string ProjectPath()
        {
            try
            {
                return Project.Current?.URI ?? "";
            }
            catch (Exception)
            {
                return "";
            }
        }

        /// <summary>A name in the geodatabase or folder that no dataset has
        /// yet: stem, stem_2, stem_3 ... (on the worker thread).</summary>
        internal static Task<string> FreeNameAsync(StationOutputs.Place place, string stem)
        {
            return QueuedTask.Run(() =>
            {
                string gdb = StationOutputs.GeodatabaseOf(place.Container);
                if (gdb == null)
                {
                    return StationOutputs.FreeName(place, stem,
                        n => File.Exists(Path.Combine(place.Container, n + place.Extension)));
                }
                var taken = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                try
                {
                    using var g = new ArcGIS.Core.Data.Geodatabase(
                        new ArcGIS.Core.Data.FileGeodatabaseConnectionPath(new Uri(gdb)));
                    foreach (var d in g.GetDefinitions<ArcGIS.Core.Data.FeatureClassDefinition>())
                    {
                        taken.Add(d.GetName());
                    }
                    foreach (var d in g.GetDefinitions<ArcGIS.Core.Data.TableDefinition>())
                    {
                        taken.Add(d.GetName());
                    }
                }
                catch (Exception)
                {
                    // a geodatabase that cannot be opened: the name is offered as it is
                }
                return StationOutputs.FreeName(place, stem, taken.Contains);
            });
        }
    }
}
