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
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using ArcGIS.Desktop.Core;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;
using AreaChoice = WildlifeTools.OnlineData.Gbif.GbifActions.AreaChoice;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData.Wind
{
    /// <summary>
    /// Everything the Gridded Wind Data window needs from ArcGIS Pro: the
    /// study areas the map offers, a default output path, running the
    /// geoprocessing tool that asks the provider and writes the file, and
    /// the help page. Kept apart from the panel so the panel can be built
    /// and drawn outside Pro.
    /// </summary>
    internal static class WindActions
    {
        internal const string HelpPage = "data-tools/gridded-wind-data.html";
        internal const string Title = "Gridded Wind Data";
        internal const string ToolName = "GriddedWindData";
        internal const string FirstName = "Gridded_wind.nc";

        /// <summary>A study area typed as a rectangle of longitude and
        /// latitude (the other kinds are GbifActions.AreaChoice's).</summary>
        internal const int KindTyped = 3;

        internal static string ToolboxPath => OnlineToolRunner.ToolboxPath;

        /// <summary>What the window hands the geoprocessing tool.</summary>
        internal sealed class Request
        {
            public AreaChoice Area;                              // the map's extent, or a layer
            public (double West, double South, double East, double North)? Box;    // or a typed rectangle
            public string Source, TimeStep;                      // the tool's own words for each choice
            public DateTime First, Last;
            public string OutputPath;
            public double MaxGb;
            public int MaxRequests;
            public bool PlanOnly;                                // only report what would be asked for

            /// <summary>The same request as a look: nothing is asked for, and no file is named.</summary>
            internal Request AsLook()
            {
                var look = (Request)MemberwiseClone();
                look.PlanOnly = true;
                look.OutputPath = null;
                return look;
            }

            /// <summary>The request in one line, the same in every language of Windows.</summary>
            internal string Words()
            {
                CultureInfo inv = CultureInfo.InvariantCulture;
                string where = Box.HasValue
                    ? string.Join(" ", new[] { Box.Value.West, Box.Value.South, Box.Value.East, Box.Value.North }
                        .Select(v => v.ToString("0.######", inv)))
                    : Area?.Label ?? "";
                return string.Join("|", Source, TimeStep, First.ToString("yyyy-MM-dd", inv), Last.ToString("yyyy-MM-dd", inv),
                    where, MaxGb.ToString("0.###", inv), MaxRequests.ToString(inv), PlanOnly ? "look" : "run");
            }
        }

        /// <summary>What a look at a request said, without its report.</summary>
        internal sealed class LookResult
        {
            public WindPlan Plan;                                // null: the look did not end well
            public string Problem;                               // why not, in the tool's own words
            public bool Cancelled;
            public List<string> Warnings = new List<string>();

            internal static LookResult From(string summary, IEnumerable<string> warnings, IEnumerable<string> errors, bool failed)
            {
                var look = new LookResult();
                look.Warnings.AddRange((warnings ?? Enumerable.Empty<string>())
                    .Where(w => !string.IsNullOrWhiteSpace(w)).Select(w => w.Trim()));
                List<string> said = (errors ?? Enumerable.Empty<string>())
                    .Where(e => !string.IsNullOrWhiteSpace(e)).Select(e => e.Trim()).ToList();
                if (failed || said.Count > 0)
                {
                    look.Problem = said.Count > 0 ? string.Join(" ", said) : "The check stopped without saying why.";
                    return look;
                }
                look.Plan = WindPlan.Parse(summary) ?? new WindPlan();
                return look;
            }
        }

        /// <summary>A look at a request, without a report: runs the
        /// geoprocessing tool so that it only says what it would ask of the
        /// provider, and gives back what it said. Nothing is asked of any
        /// server, nothing is downloaded and no file is written.</summary>
        internal static async Task<LookResult> LookAsync(Request r, CancellationToken ct)
        {
            IGPResult result = await RunToolAsync(r.PlanOnly ? r : r.AsLook(), (_, _) => { }, (_, _) => { }, ct);
            if (result.IsCanceled || ct.IsCancellationRequested)
            {
                return new LookResult { Cancelled = true };
            }
            var warnings = new List<string>();
            var errors = new List<string>();
            foreach (IGPMessage m in result.Messages ?? Enumerable.Empty<IGPMessage>())
            {
                string text = m.Text ?? "";
                if (OnlineReport.IsBoilerplate(text))
                {
                    continue;
                }
                int severity = Severity(m);
                if (severity >= 2)
                {
                    errors.Add(text);
                }
                else if (severity == 1)
                {
                    warnings.Add(text);
                }
            }
            return LookResult.From(SummaryOf(result), warnings, errors, result.IsFailed);
        }

        /// <summary>A rectangle typed in degrees, as the tool's Extent
        /// parameter takes it: its four numbers and then the coordinate
        /// system they are in (the lesson of the ERA5 Climate Data window,
        /// 27 December 2026: bare numbers are read in the map's coordinate
        /// system inside Pro).</summary>
        internal static string BoxArgument(double west, double south, double east, double north) =>
            Era5.Era5Actions.BoxArgument(west, south, east, north);

        /// <summary>Runs the Gridded Wind Data geoprocessing tool. A run
        /// that only reports is not put in the Geoprocessing History.</summary>
        internal static async Task<IGPResult> RunToolAsync(Request r, Action<string, int> onMessage,
            Action<string, int> onProgress, CancellationToken ct)
        {
            IReadOnlyList<string> args = Geoprocessing.MakeValueArray(await ToolValuesAsync(r));
            return await OnlineToolRunner.RunAsync(ToolName, args, onMessage, onProgress, ct, record: !r.PlanOnly);
        }

        /// <summary>The Python command of the run that RunToolAsync would
        /// start for <paramref name="r"/>, for the Copy Python button.
        /// Nothing is run and nothing is asked of any server.</summary>
        internal static async Task<string> PythonAsync(Request r) =>
            OnlineToolRunner.Python(ToolName, await ToolValuesAsync(r));

        /// <summary>What the tool is given for <paramref name="r"/>: one
        /// value for each of its parameters, in the tool's parameter order.
        /// The run and the Copy Python button both take them from here.
        /// Only fixed names, dates and numbers the window has read as
        /// numbers go to the tool: no text the user typed.</summary>
        private static async Task<object[]> ToolValuesAsync(Request r)
        {
            CultureInfo inv = CultureInfo.InvariantCulture;
            object layerArg = "";
            object extentArg = "";
            if (r.Box.HasValue)
            {
                var b = r.Box.Value;
                extentArg = BoxArgument(b.West, b.South, b.East, b.North);
            }
            else if (r.Area != null && r.Area.Kind == AreaChoice.KindLayer && r.Area.Layer is FeatureLayer fl)
            {
                layerArg = fl;
            }
            else if (r.Area != null && r.Area.Kind == AreaChoice.KindExtent)
            {
                extentArg = await QueuedTask.Run(() => (object)(MapView.Active?.Extent
                    ?? throw new InvalidOperationException("There is no active map view.")));
            }
            else
            {
                throw new InvalidOperationException("Choose a study area on the tab Where and when.");
            }
            return new object[]
            {
                layerArg,
                extentArg,
                r.Source,
                r.TimeStep,
                r.First.ToString("yyyy-MM-dd", inv),
                r.Last.ToString("yyyy-MM-dd", inv),
                r.PlanOnly ? "" : r.OutputPath ?? "",
                r.MaxGb.ToString("0.###", inv),
                r.MaxRequests.ToString(inv),
                r.PlanOnly ? "true" : "false",
            };
        }

        /// <summary>The line of JSON in which the tool says what a run did
        /// or would do (its derived output run_summary), or null.</summary>
        internal static string SummaryOf(IGPResult result)
        {
            try
            {
                return result?.Values?.FirstOrDefault(v => v != null && v.TrimStart().StartsWith("{", StringComparison.Ordinal)
                    && v.IndexOf("\"planned_only\"", StringComparison.Ordinal) >= 0);
            }
            catch (Exception)
            {
                return null;
            }
        }

        internal static int Severity(IGPMessage m) => OnlineToolRunner.Severity(m);

        /// <summary>The study areas the active map offers: its extent, and
        /// every layer of points, polylines or polygons.</summary>
        internal static Task<List<AreaChoice>> ListAreasAsync()
        {
            return QueuedTask.Run(() =>
            {
                var list = new List<AreaChoice>();
                MapView mv = MapView.Active;
                Map map = mv?.Map;
                if (map == null)
                {
                    return list;
                }
                list.Add(new AreaChoice
                {
                    Kind = AreaChoice.KindExtent,
                    Label = "The current map extent",
                    Note = "The area the active map view shows right now.",
                });
                IReadOnlyList<Layer> selected = null;
                try { selected = mv.GetSelectedLayers(); } catch { }
                foreach (FeatureLayer fl in map.GetLayersAsFlattenedList().OfType<FeatureLayer>())
                {
                    try
                    {
                        string what;
                        switch (fl.ShapeType)
                        {
                            case ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolygon: what = "polygon"; break;
                            case ArcGIS.Core.CIM.esriGeometryType.esriGeometryPolyline: what = "polyline"; break;
                            case ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint:
                            case ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint: what = "point"; break;
                            default: continue;
                        }
                        long sel = 0;
                        try { sel = fl.GetSelection()?.GetCount() ?? 0; } catch { }
                        list.Add(new AreaChoice
                        {
                            Kind = AreaChoice.KindLayer,
                            Layer = fl,
                            Label = fl.Name,
                            IsSelectedInContents = selected != null && selected.Contains(fl),
                            Note = (sel > 0
                                ? sel.ToString("N0", CultureInfo.CurrentCulture) + " " + what + (sel == 1 ? " is" : "s are")
                                  + " selected in this layer, and the study area is the rectangle around "
                                  + (sel == 1 ? "it" : "those") + " alone."
                                : "No " + what + "s are selected, so the study area is the rectangle around every " + what
                                  + " the layer shows"
                                  + (string.IsNullOrWhiteSpace(fl.DefinitionQuery) ? "." : " (its definition query is honored)."))
                                + " Every cell of the source that the rectangle touches is fetched, and one more around it.",
                        });
                    }
                    catch
                    {
                        // a broken layer is simply not offered
                    }
                }
                return list;
            });
        }

        /// <summary>The first name of the window's own series of output
        /// names (Gridded_wind.nc, Gridded_wind_2.nc, ...), in the project's
        /// home folder. Empty when there is no project.</summary>
        internal static string DefaultFirstName()
        {
            string folder = Project.Current?.HomeFolderPath;
            return string.IsNullOrEmpty(folder) || !Directory.Exists(folder) ? "" : Path.Combine(folder, FirstName);
        }

        /// <summary>Asks where to save the netCDF file. Returns the path, or
        /// null when cancelled. Nothing is created.</summary>
        internal static string BrowseOutput(string current)
        {
            var dlg = new Microsoft.Win32.SaveFileDialog
            {
                Title = "Output netCDF file",
                Filter = "netCDF files (*.nc)|*.nc",
                DefaultExt = ".nc",
                AddExtension = true,
                OverwritePrompt = false,            // the window asks, in its own words, when the run starts
            };
            try
            {
                string cur = (current ?? "").Trim().Trim('"');
                string folder = cur.Length > 0 ? Path.GetDirectoryName(cur) : null;
                if (!string.IsNullOrEmpty(folder) && Directory.Exists(folder))
                {
                    dlg.InitialDirectory = folder;
                    dlg.FileName = Path.GetFileName(cur);
                }
                else
                {
                    string home = Project.Current?.HomeFolderPath;
                    if (!string.IsNullOrEmpty(home) && Directory.Exists(home))
                    {
                        dlg.InitialDirectory = home;
                    }
                    dlg.FileName = FirstName;
                }
            }
            catch (Exception)
            {
            }
            return dlg.ShowDialog() == true && !string.IsNullOrWhiteSpace(dlg.FileName) ? dlg.FileName : null;
        }

        internal static void Info(string message) => MessageBox.Show(message, Title);

        /// <summary>A question with Yes and No. True for Yes.</summary>
        internal static bool Confirm(string question) =>
            MessageBox.Show(question, Title, MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No)
                == MessageBoxResult.Yes;

        internal static void Help() => global::WildlifeTools.WebHelp.Open(HelpPage);
    }
}
