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
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using ArcGIS.Desktop.Core.Geoprocessing;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Mapping;
using WildlifeTools.OnlineData.Gbif;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData.INaturalist
{
    /// <summary>
    /// Everything the iNaturalist Observations window needs from ArcGIS Pro:
    /// the study-area choices of the map, a default output path, running
    /// the geoprocessing tool that fetches and writes the observations, and
    /// the help page. Kept apart from the panel so the panel can be built
    /// and drawn outside Pro.
    /// </summary>
    internal static class INatActions
    {
        internal const string HelpPage = "data-tools/inaturalist-observations.html";
        internal const string Title = "iNaturalist Observations";
        internal const string ToolName = "INaturalistObservations";

        internal const string GradeResearch = "Research grade";
        internal const string GradeNeedsId = "Needs ID";
        internal const string GradeCasual = "Casual";

        internal static string ToolboxPath => OnlineToolRunner.ToolboxPath;

        /// <summary>The study-area choices for the active map (the same
        /// list the GBIF window offers).</summary>
        internal static Task<List<GbifActions.AreaChoice>> ListAreasAsync() => GbifActions.ListAreasAsync();

        /// <summary>The rectangle around a study area, in WGS 84, or null
        /// when it has no polygons.</summary>
        internal static async Task<(double West, double South, double East, double North)?> AreaBoxAsync(
            GbifActions.AreaChoice choice)
        {
            return BoxOf(await GbifActions.AreaPolygonsAsync(choice));
        }

        /// <summary>The rectangle around polygons that have already been
        /// read (each a list of rings, outer ring first), in WGS 84, or
        /// null when there are none.</summary>
        internal static (double West, double South, double East, double North)? BoxOf(
            List<List<List<(double Lon, double Lat)>>> polys)
        {
            var pts = (polys ?? new List<List<List<(double Lon, double Lat)>>>())
                .Where(p => p.Count > 0).SelectMany(p => p[0]).ToList();
            if (pts.Count == 0)
            {
                return null;
            }
            return (Math.Max(-180, pts.Min(p => p.Lon)), Math.Max(-90, pts.Min(p => p.Lat)),
                    Math.Min(180, pts.Max(p => p.Lon)), Math.Min(90, pts.Max(p => p.Lat)));
        }

        /// <summary>The rectangles to ask iNaturalist for in place of a
        /// study area: one around all of it, or two, one on each side of
        /// 180 degrees of longitude, when the study area lies across it
        /// (as boxes_for in inaturalist_observations.py: one rectangle
        /// around such a study area is the whole band of latitude round
        /// the world). Null when there are no polygons.</summary>
        internal static List<(double West, double South, double East, double North)> BoxesOf(
            List<List<List<(double Lon, double Lat)>>> polys)
        {
            var spans = new List<(double West, double South, double East, double North)>();
            foreach (List<List<(double Lon, double Lat)>> p in polys ?? new List<List<List<(double Lon, double Lat)>>>())
            {
                if (p.Count == 0 || p[0].Count == 0)
                {
                    continue;
                }
                spans.Add((Math.Max(-180, p[0].Min(v => v.Lon)), Math.Max(-90, p[0].Min(v => v.Lat)),
                           Math.Min(180, p[0].Max(v => v.Lon)), Math.Min(90, p[0].Max(v => v.Lat))));
            }
            if (spans.Count == 0)
            {
                return null;
            }
            // the stretches of longitude that hold some of the study area
            var arcs = new List<(double West, double East)>();
            foreach ((double West, double South, double East, double North) s in spans.OrderBy(b => b.West).ThenBy(b => b.East))
            {
                if (arcs.Count > 0 && s.West <= arcs[arcs.Count - 1].East)
                {
                    arcs[arcs.Count - 1] = (arcs[arcs.Count - 1].West, Math.Max(arcs[arcs.Count - 1].East, s.East));
                }
                else
                {
                    arcs.Add((s.West, s.East));
                }
            }
            // the empty stretch that holds 180 degrees, and the widest empty stretch elsewhere
            double across = arcs[0].West + 360.0 - arcs[arcs.Count - 1].East;
            double widest = -1, gapWest = 0, gapEast = 0;
            for (int i = 0; i + 1 < arcs.Count; i++)
            {
                if (arcs[i + 1].West - arcs[i].East > widest)
                {
                    widest = arcs[i + 1].West - arcs[i].East;
                    gapWest = arcs[i].East;
                    gapEast = arcs[i + 1].West;
                }
            }
            if (widest <= across)
            {
                return new List<(double West, double South, double East, double North)> { Around(spans) };
            }
            return new List<(double West, double South, double East, double North)>
            {
                Around(spans.Where(b => b.West >= gapEast).ToList()),
                Around(spans.Where(b => b.East <= gapWest).ToList()),
            };
        }

        /// <summary>The rectangle around rectangles.</summary>
        internal static (double West, double South, double East, double North) Around(
            List<(double West, double South, double East, double North)> boxes) =>
            (boxes.Min(b => b.West), boxes.Min(b => b.South), boxes.Max(b => b.East), boxes.Max(b => b.North));

        /// <summary>True when the polygons fill the rectangles around them.
        /// A rectangle of longitude and latitude does; the extent of a map
        /// in a projected coordinate system does not (its sides lean and
        /// curve), and neither does a polygon layer as a rule.</summary>
        internal static bool Fills(List<List<List<(double Lon, double Lat)>>> polys,
            List<(double West, double South, double East, double North)> boxes)
        {
            double inside = 0;
            foreach (List<List<(double Lon, double Lat)>> p in polys)
            {
                if (p.Count == 0)
                {
                    continue;
                }
                List<(double Lon, double Lat)> ring = p[0];
                double twice = 0;
                for (int i = 0; i < ring.Count; i++)
                {
                    (double Lon, double Lat) here = ring[i];
                    (double Lon, double Lat) next = ring[(i + 1) % ring.Count];   // (the rings are not closed)
                    twice += here.Lon * next.Lat - next.Lon * here.Lat;
                }
                inside += Math.Abs(twice) / 2.0;
            }
            double around = boxes.Sum(b => (b.East - b.West) * (b.North - b.South));
            return !(around > 0 && inside < around * (1.0 - 1e-6));
        }

        /// <summary>The rectangles around a study area (see BoxesOf) and
        /// whether the study area fills them; null when it has no
        /// polygons.</summary>
        internal static async Task<(List<(double West, double South, double East, double North)> Boxes, bool Filled)?>
            AreaRectanglesAsync(GbifActions.AreaChoice choice)
        {
            List<List<List<(double Lon, double Lat)>>> polys = await GbifActions.AreaPolygonsAsync(choice);
            List<(double West, double South, double East, double North)> boxes = BoxesOf(polys);
            if (boxes == null)
            {
                return null;
            }
            return (boxes, Fills(polys, boxes));
        }

        internal static Task<string> DefaultOutputPathAsync(string baseName) =>
            GbifActions.DefaultOutputPathAsync(baseName);

        /// <summary>What the window hands the geoprocessing tool.</summary>
        internal sealed class ToolRequest
        {
            public List<string> Taxa = new List<string>();      // "Name (id)"
            public GbifActions.AreaChoice Area;                 // null or KindWorld = no study area
            public string Place;                                // "Display name (id)" or null
            public INatQuery Query;
            public string OutputPath;
        }

        private static string Flag(bool b) => b ? "true" : "false";

        /// <summary>Runs the iNaturalist Observations geoprocessing tool.</summary>
        internal static async Task<IGPResult> RunToolAsync(ToolRequest r, Action<string, int> onMessage,
            Action<string, int> onProgress, CancellationToken ct)
        {
            IReadOnlyList<string> args = Geoprocessing.MakeValueArray(await ToolValuesAsync(r));
            return await OnlineToolRunner.RunAsync(ToolName, args, onMessage, onProgress, ct);
        }

        /// <summary>The Python command of the run that RunToolAsync would
        /// start for <paramref name="r"/>, for the Copy Python button.
        /// Nothing is run and nothing is asked of iNaturalist.</summary>
        internal static async Task<string> PythonAsync(ToolRequest r) =>
            OnlineToolRunner.Python(ToolName, await ToolValuesAsync(r));

        /// <summary>What the tool is given for <paramref name="r"/>: one
        /// value for each of its parameters, in the tool's parameter order.
        /// The run and the Copy Python button both take them from here.</summary>
        private static async Task<object[]> ToolValuesAsync(ToolRequest r)
        {
            object layerArg = "";
            object extentArg = "";
            if (r.Area != null && r.Area.Kind == GbifActions.AreaChoice.KindLayer && r.Area.Layer is FeatureLayer fl)
            {
                layerArg = fl;
            }
            else if (r.Area != null && r.Area.Kind == GbifActions.AreaChoice.KindExtent)
            {
                extentArg = await QueuedTask.Run(() => (object)(MapView.Active?.Extent
                    ?? throw new InvalidOperationException("There is no active map view.")));
            }
            INatQuery q = r.Query;
            CultureInfo inv = CultureInfo.InvariantCulture;
            var grades = new List<string>();
            if (q.Research) grades.Add("'" + GradeResearch + "'");
            if (q.NeedsId) grades.Add("'" + GradeNeedsId + "'");
            if (q.Casual) grades.Add(GradeCasual);
            return new object[]
            {
                string.Join("; ", r.Taxa),
                layerArg,
                extentArg,
                r.Place ?? "",
                string.Join(";", grades),
                Flag(q.ExcludeCaptive),
                q.DateFrom ?? "",
                q.DateTo ?? "",
                string.Join(";", q.Months.Select(m => m.ToString(inv))),
                Flag(q.OpenLicenseOnly),
                Flag(q.ExcludeNonCommercial),
                Flag(q.PhotosOnly),
                q.MaxUncertaintyMeters.HasValue ? q.MaxUncertaintyMeters.Value.ToString("R", inv) : "",
                Flag(q.ExcludeObscured),
                q.Establishment ?? "Any",
                q.Observer ?? "",
                q.Project ?? "",
                r.OutputPath,
            };
        }

        internal static int Severity(IGPMessage m) => OnlineToolRunner.Severity(m);

        internal static string BrowseOutput(string current) =>
            OnlineBrowse.FeatureClass(current, "Save the iNaturalist observations as", Title);

        internal static void Info(string message) => MessageBox.Show(message, Title);

        internal static void Help() => global::WildlifeTools.WebHelp.Open(HelpPage);
    }
}
