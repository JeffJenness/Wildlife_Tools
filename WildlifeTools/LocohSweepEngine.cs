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
using ArcGIS.Core.Data;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Mapping;

namespace WildlifeTools
{
    /// <summary>One computed sweep step: the parameter value tried and the
    /// areas (square kilometers) of the cumulative isopleths when they first
    /// enclose 50 / 75 / 95 percent of the points. NaN = never reached
    /// (possible only when degenerate hulls leave points uncovered).</summary>
    internal sealed class LocohSweepStep
    {
        public double Param;
        public double AreaKm50 = double.NaN;
        public double AreaKm75 = double.NaN;
        public double AreaKm95 = double.NaN;
    }

    /// <summary>A full leveling-off sweep for one layer and one method.</summary>
    internal sealed class LocohSweepResult
    {
        public string LayerName = "";
        /// <summary>The individual this sweep is of, when the run was made
        /// with an Individual ID field; null for a sweep of a whole layer
        /// (or of its selection).</summary>
        public string Individual;
        public string Method = "k";            // "k" / "a" / "r"
        public int N;
        /// <summary>True when the sweep used only the layer's selected
        /// points; false when it used all of them (none were selected, or
        /// the user chose all).</summary>
        public bool UsedSelection;
        /// <summary>How many of the layer's features were selected when the
        /// sweep began (0 when none).</summary>
        public long SelectedInLayer;

        /// <summary>"412 selected points", "3,200 points", or "3,200 points
        /// (all the points of the layer; 412 are selected)": which points
        /// the sweep used, for the status line.</summary>
        public string PointsPhrase =>
            UsedSelection
                ? N.ToString("N0") + " selected points"
                : SelectedInLayer > 0
                    ? N.ToString("N0") + " points (all the points of the " +
                      "layer; " + SelectedInLayer.ToString("N0") +
                      (SelectedInLayer == 1 ? " is" : " are") + " selected)"
                    : N.ToString("N0") + " points";
        public bool GeographicInput;
        public double HeuristicParam;          // in DISPLAY units (k, or meters)
        public string HeuristicLabel = "";
        public string Note = "";
        /// <summary>The greatest distance, in meters, that points at the
        /// same location were offset by before the sweep; 0 when they were
        /// left where they are.</summary>
        public double OffsetMeters;
        /// <summary>How many points were at a location an earlier point
        /// already had, and were offset.</summary>
        public int OffsetRepeated;
        /// <summary>How many points were offset, at one sweep value or
        /// another, because their hull came out as a line.</summary>
        public int OffsetInLine;
        /// <summary>How long the three parts of the sweep took, in
        /// seconds: building the hulls, finding which hulls enclose 50, 75
        /// and 95 percent of the points, and merging them for the areas.
        /// Written into the exported table, so that a slow sweep can be
        /// understood.</summary>
        public double SecondsHulls, SecondsIsopleths, SecondsAreas;
        /// <summary>"" or "repeated points offset up to 1 m": for the
        /// chart's second line and the table.</summary>
        public string OffsetPhrase =>
            OffsetMeters > 0
                ? "repeated points offset up to " +
                  OffsetMeters.ToString("0.###", CultureInfo.InvariantCulture) + " m"
                : "";
        /// <summary>"" or a sentence for the status line: how many points
        /// were offset.</summary>
        public string OffsetSentence =>
            OffsetMeters > 0
                ? OffsetRepeated.ToString("N0") + " repeated point" +
                  (OffsetRepeated == 1 ? " was" : "s were") + " offset by up to " +
                  OffsetMeters.ToString("0.###", CultureInfo.InvariantCulture) + " m" +
                  (OffsetInLine > 0
                      ? ", and " + OffsetInLine.ToString("N0") + " more whose hull was a line."
                      : ".")
                : "";
        public readonly List<LocohSweepStep> Steps = new List<LocohSweepStep>();

        public string MethodTitle =>
            Method == "k" ? "Standard (k)"
            : Method == "a" ? "Adaptive (a)" : "Fixed Sphere (r)";
        public string ParamAxisLabel =>
            Method == "k" ? "k (points per hull)"
            : Method == "a" ? "a — cumulative distance budget (m)"
                            : "r — sphere radius (m)";
    }

    /// <summary>
    /// The Getz et al. (2007) leveling-off analysis behind the LoCoH
    /// Parameter Explorer window: sweep the governing parameter (k, a or r)
    /// across a sequence of values, build the local hulls at each value by
    /// the same rules as the LoCoH geoprocessing tools (locoh.py), and
    /// record the area of the cumulative isopleth as it first encloses
    /// 50 / 75 / 95 percent of the points. Plotted against the parameter,
    /// spurious holes fill quickly (area climbs), the curves plateau, and
    /// genuinely unused ground begins to be bridged past it (area climbs
    /// again). All work runs on the MCT (call inside QueuedTask.Run).
    /// </summary>
    internal static class LocohSweepEngine
    {
        // -----------------------------------------------------------------
        //  public entry
        // -----------------------------------------------------------------
        /// <param name="selectedOnly">True (the rule of the geoprocessing
        /// tools): a layer with selected points is swept on those points
        /// alone. False: every point of the layer is used, selected or not.
        /// A layer with no selection is swept whole either way, and its
        /// definition query is honored either way.</param>
        public static LocohSweepResult Run(FeatureLayer lyr, string method,
            int nSteps, Action<int, int, string> progress,
            CancellationToken ct, bool selectedOnly = true,
            double offsetMeters = 0)
        {
            nSteps = Math.Max(4, Math.Min(nSteps, 40));
            var result = new LocohSweepResult
            { LayerName = lyr.Name, Method = method };

            // ---- read the points: the selected ones, or all ----------------
            PointsRead read = ReadPoints(lyr, null, selectedOnly);
            var raw = read.Groups.Count > 0 ? read.Groups[0].Points
                                            : new List<MapPoint>();
            bool selected = read.UsedSelection;
            result.SelectedInLayer = read.SelectedInLayer;
            result.UsedSelection = selected;
            if (selected) result.LayerName += " (selection)";
            if (raw.Count < 5)
                throw new InvalidOperationException(
                    "At least 5 points are needed for a parameter sweep (" +
                    raw.Count + " found" +
                    (selected ? " in the selection" : "") + ").");

            var sr = raw[0].SpatialReference
                ?? lyr.GetSpatialReference()
                ?? throw new InvalidOperationException(
                    "The layer has no coordinate system.");
            Sweep(raw, sr, result, method, nSteps, progress, ct, offsetMeters);
            return result;
        }

        // -----------------------------------------------------------------
        //  one sweep for each individual
        // -----------------------------------------------------------------
        /// <summary>
        /// The same analysis made separately for each individual named by
        /// <paramref name="idField"/>: each is swept on its own points, with
        /// sweep values and a starting heuristic that come from those points
        /// alone (k up to ITS number of points, a up to twice ITS greatest
        /// distance, r from ITS nearest-neighbor distances), exactly as if
        /// its points were a layer of their own.
        ///
        /// <paramref name="set"/> is filled as the run goes: its header
        /// first, then the individuals in the order of their IDs, each
        /// handed to <paramref name="individualDone"/> the moment it is
        /// finished (on this thread, the MCT), so the window can show the
        /// first ones while the rest are swept and keeps them when the run
        /// is cancelled. An individual that cannot be swept (fewer than 5
        /// points, all its points in one place or in a line) is listed in
        /// set.LeftOut with the reason, and the others go on.
        /// </summary>
        public static void RunByIndividual(FeatureLayer lyr, string method,
            int nSteps, string idField, LocohSweepSet set,
            Action<int, int, string> progress, CancellationToken ct,
            bool selectedOnly, Action<LocohSweepResult> individualDone,
            double offsetMeters = 0)
        {
            nSteps = Math.Max(4, Math.Min(nSteps, 40));
            PointsRead read = ReadPoints(lyr, idField, selectedOnly);
            set.LayerName = lyr.Name +
                (read.UsedSelection ? " (selection)" : "");
            set.Method = method;
            set.FieldName = idField;
            set.UsedSelection = read.UsedSelection;
            set.SelectedInLayer = read.SelectedInLayer;
            set.WithoutId = read.WithoutId;
            set.IndividualsFound = read.Groups.Count;
            if (read.Groups.Count == 0)
                throw new InvalidOperationException(
                    "No point" +
                    (read.UsedSelection ? " of the selection" : "") +
                    " has a value in the field '" + idField + "'.");
            var layerSr = lyr.GetSpatialReference();

            // progress in ten-thousandths of all the work, each individual's
            // share in proportion to its points
            const int Units = 10000;
            double all = read.Groups.Sum(g => (double)g.Points.Count);
            double before = 0;
            for (int gi = 0; gi < read.Groups.Count; gi++)
            {
                ct.ThrowIfCancellationRequested();
                LocohPointGroup g = read.Groups[gi];
                double share = g.Points.Count;
                double start = before;
                before += share;
                string who = "\"" + g.Label + "\" (" +
                    (gi + 1).ToString("N0") + " of " +
                    read.Groups.Count.ToString("N0") + ")";
                if (g.Points.Count < 5)
                {
                    set.LeftOut.Add(new LocohLeftOut
                    {
                        Label = g.Label, N = g.Points.Count,
                        Reason = "a sweep needs at least 5 points",
                    });
                    continue;
                }
                var r = new LocohSweepResult
                {
                    LayerName = set.LayerName, Method = method,
                    Individual = g.Label,
                    UsedSelection = read.UsedSelection,
                    SelectedInLayer = read.SelectedInLayer,
                };
                try
                {
                    var sr = g.Points[0].SpatialReference ?? layerSr
                        ?? throw new InvalidOperationException(
                            "The layer has no coordinate system.");
                    Sweep(g.Points, sr, r, method, nSteps,
                        (done, total, label) => progress?.Invoke(
                            (int)Math.Min(Units, Math.Round(
                                (start + share * done / Math.Max(total, 1))
                                / all * Units)),
                            Units, who + " — " + label), ct, offsetMeters);
                }
                catch (InvalidOperationException ex)
                {
                    // this individual's points allow no sweep: the others go on
                    set.LeftOut.Add(new LocohLeftOut
                    { Label = g.Label, N = g.Points.Count, Reason = ex.Message });
                    continue;
                }
                set.Individuals.Add(r);
                individualDone?.Invoke(r);
            }
            if (set.Individuals.Count == 0)
                throw new InvalidOperationException(
                    "None of the " + read.Groups.Count.ToString("N0") +
                    " individuals could be swept. The first: " +
                    set.LeftOut[0] + ".");
            progress?.Invoke(Units, Units, "Done.");
        }

        // -----------------------------------------------------------------
        //  reading
        // -----------------------------------------------------------------
        /// <summary>The points of one individual (or of the whole layer,
        /// when no ID field is given: then Label is null).</summary>
        private sealed class LocohPointGroup
        {
            public string Label;
            public double? Number;      // the ID's value, for a numeric field
            public readonly List<MapPoint> Points = new List<MapPoint>();
        }

        private sealed class PointsRead
        {
            public readonly List<LocohPointGroup> Groups =
                new List<LocohPointGroup>();
            public bool UsedSelection;
            public long SelectedInLayer;
            public long WithoutId;
        }

        /// <summary>Reads the layer's points: the selected ones when
        /// <paramref name="selectedOnly"/> and the layer has a selection,
        /// else all (the layer's definition query is honored either way).
        /// Without an ID field they are one group. With one they are a group
        /// for each individual, in the order of the IDs
        /// (<see cref="LocohIndividuals"/>); a point whose ID names no
        /// individual is counted in WithoutId and left out. Every point of a
        /// multipoint feature is read, each with its feature's ID.</summary>
        private static PointsRead ReadPoints(FeatureLayer lyr, string idField,
            bool selectedOnly)
        {
            var read = new PointsRead();
            var byLabel = new Dictionary<string, LocohPointGroup>(
                StringComparer.Ordinal);
            LocohPointGroup whole = null;
            if (idField == null)
            {
                whole = new LocohPointGroup();
                read.Groups.Add(whole);
            }
            using (var sel = lyr.GetSelection())
            {
                var ids = sel.GetObjectIDs();
                var qf = new QueryFilter();
                read.SelectedInLayer = ids?.Count ?? 0;
                if (selectedOnly && ids != null && ids.Count > 0)
                { qf.ObjectIDs = ids.ToList(); read.UsedSelection = true; }
                using (var cur = lyr.Search(qf))
                {
                    int fi = -1;
                    if (idField != null)
                    {
                        fi = cur.FindField(idField);
                        if (fi < 0)
                            throw new InvalidOperationException(
                                "The layer has no field named '" + idField +
                                "'.");
                    }
                    while (cur.MoveNext())
                        using (var f = (Feature)cur.Current)
                        {
                            LocohPointGroup g = whole;
                            if (g == null)
                            {
                                object value = f[fi];
                                string label = LocohIndividuals.Label(value);
                                if (label != null &&
                                    !byLabel.TryGetValue(label, out g))
                                {
                                    g = new LocohPointGroup { Label = label };
                                    if (LocohIndividuals.IsNumber(value))
                                        g.Number = Convert.ToDouble(value,
                                            CultureInfo.InvariantCulture);
                                    byLabel.Add(label, g);
                                    read.Groups.Add(g);
                                }
                            }
                            var shape = f.GetShape();
                            if (shape is MapPoint mp && !mp.IsEmpty)
                            {
                                if (g == null) read.WithoutId++;
                                else g.Points.Add((MapPoint)mp.Clone());
                            }
                            else if (shape is Multipoint mpt && !mpt.IsEmpty)
                                foreach (var p in mpt.Points)
                                {
                                    if (g == null) read.WithoutId++;
                                    else g.Points.Add((MapPoint)p.Clone());
                                }
                        }
                }
            }
            if (idField != null)
            {
                // an individual all of whose features are empty is no individual
                read.Groups.RemoveAll(g => g.Points.Count == 0);
                read.Groups.Sort((a, b) => LocohIndividuals.Compare(
                    a.Label, a.Number, b.Label, b.Number));
            }
            return read;
        }

        // -----------------------------------------------------------------
        //  the sweep of one set of points
        // -----------------------------------------------------------------
        /// <summary>Sweeps one set of points (a whole layer, a selection, or
        /// one individual) and fills <paramref name="result"/>. The points
        /// are in <paramref name="sr"/>; geographic ones are projected here,
        /// in place, to an equal-area projection centered on these points.</summary>
        private static void Sweep(List<MapPoint> raw, SpatialReference sr,
            LocohSweepResult result, string method, int nSteps,
            Action<int, int, string> progress, CancellationToken ct,
            double offsetMeters = 0)
        {
            // ---- points at the same location (offsetMeters > 0) -------------
            // The choice of the LoCoH tools, "Offset each repeated point by a
            // small random distance": every point at a location an earlier
            // point already had is moved, in the LAYER'S OWN coordinates and
            // by the tools' own arithmetic (LocohOffsets), BEFORE anything
            // else, so the sweep is of the points the tools would analyse.
            // ox, oy: the points as recorded; lx, ly: as offset.
            bool geographic = sr.IsGeographic;
            bool offsetting = offsetMeters > 0;
            double layerMpu = 1.0;
            if (!geographic)
            {
                try { layerMpu = sr.Unit?.ConversionFactor ?? 1.0; }
                catch { layerMpu = 1.0; }
                if (layerMpu <= 0) layerMpu = 1.0;
            }
            double[] ox = null, oy = null, lx = null, ly = null;
            if (offsetting)
            {
                ox = raw.Select(p => p.X).ToArray();
                oy = raw.Select(p => p.Y).ToArray();
                lx = (double[])ox.Clone();
                ly = (double[])oy.Clone();
                result.OffsetMeters = offsetMeters;
                result.OffsetRepeated = LocohOffsets.OffsetRepeated(
                    lx, ly, geographic, layerMpu, offsetMeters);
            }

            // ---- working space: geographic data go to a data-centered LAEA
            //      so hull areas are equal-area-true; projected data stay in
            //      their own SR with a meters-per-unit factor
            double mpu = 1.0;
            SpatialReference workSr = sr;
            if (geographic)
            {
                result.GeographicInput = true;
                double lon0 = raw.Average(p => p.X);
                double lat0 = raw.Average(p => p.Y);
                // The equal-area working projection is built on the data's
                // OWN geographic coordinate system, so no datum transformation
                // is involved in going to it and back (2026-09-23: it used to
                // hard-code WGS 1984, a datum change for NAD27 or NAD83 data).
                string wkt = string.Format(CultureInfo.InvariantCulture,
                    "PROJCS[\"LoCoH_Sweep_LAEA\"," + sr.Wkt + "," +
                    "PROJECTION[\"Lambert_Azimuthal_Equal_Area\"]," +
                    "PARAMETER[\"False_Easting\",0.0]," +
                    "PARAMETER[\"False_Northing\",0.0]," +
                    "PARAMETER[\"Central_Meridian\",{0:0.########}]," +
                    "PARAMETER[\"Latitude_Of_Origin\",{1:0.########}]," +
                    "UNIT[\"Meter\",1.0]]", lon0, lat0);
                workSr = SpatialReferenceBuilder.CreateSpatialReference(wkt);
                if (offsetting) workSr = Finer(workSr);
                for (int i = 0; i < raw.Count; i++)
                    raw[i] = (MapPoint)GeometryEngine.Instance.Project(
                        offsetting
                            ? MapPointBuilderEx.CreateMapPoint(lx[i], ly[i], sr)
                            : raw[i], workSr);
            }
            else
            {
                mpu = layerMpu;
                if (offsetting)
                {
                    workSr = Finer(sr);
                    for (int i = 0; i < raw.Count; i++)
                        raw[i] = MapPointBuilderEx.CreateMapPoint(
                            lx[i], ly[i], workSr);
                }
            }
            // a point of the layer (its own coordinates) in the working space
            MapPoint ToWork(double x, double y) =>
                geographic
                    ? (MapPoint)GeometryEngine.Instance.Project(
                        MapPointBuilderEx.CreateMapPoint(x, y, sr), workSr)
                    : MapPointBuilderEx.CreateMapPoint(x, y, workSr);
            MapPoint[] wpts = raw.ToArray();
            var inLine = new HashSet<int>();     // points offset because their hull was a line
            bool unionFailed = false;

            int n = raw.Count;
            result.N = n;
            var xs = new double[n];
            var ys = new double[n];
            for (int i = 0; i < n; i++) { xs[i] = raw[i].X; ys[i] = raw[i].Y; }

            // ---- scale statistics (working units) --------------------------
            // max nearest-neighbor distance (r1 = half of it) and the max
            // pairwise distance (a1); the pairwise max is found on the convex
            // hull's vertices, so the brute-force pass stays tiny
            // The nearest neighbour of a point with a duplicate fix is that
            // duplicate, at distance 0 -- the same rule as the LoCoH (Fixed
            // Sphere) tool's automatic radius (locoh.py), so the r1 marked
            // here is the radius that tool would pick. (Skipping zero
            // distances, as this used to, gave a larger r1 than the tool's
            // whenever an isolated location had been recorded twice.) The
            // nearest DISTINCT neighbour is kept only as a fallback for data
            // in which every location is duplicated.
            double maxNN = 0, maxNNDistinct = 0;
            for (int i = 0; i < n; i++)
            {
                double best = double.MaxValue, bestDistinct = double.MaxValue;
                for (int j = 0; j < n; j++)
                {
                    if (j == i) continue;
                    double dx = xs[j] - xs[i], dy = ys[j] - ys[i];
                    double dd = dx * dx + dy * dy;
                    if (dd < best) best = dd;
                    if (dd < bestDistinct && dd > 0) bestDistinct = dd;
                }
                if (best < double.MaxValue)
                    maxNN = Math.Max(maxNN, Math.Sqrt(best));
                if (bestDistinct < double.MaxValue)
                    maxNNDistinct = Math.Max(maxNNDistinct,
                                             Math.Sqrt(bestDistinct));
                if ((i & 511) == 0) ct.ThrowIfCancellationRequested();
            }
            if (maxNN <= 0) maxNN = maxNNDistinct;
            double maxPair = MaxPairwise(xs, ys, workSr);
            if (maxPair <= 0 || maxNN <= 0)
                throw new InvalidOperationException(
                    "The points all coincide -- no sweep is possible.");

            // ---- the sweep sequence + the published heuristic --------------
            double[] sweep = SweepValues(method, n, maxPair, maxNN, nSteps,
                                         out double heuristic);
            if (method == "k")
            {
                result.HeuristicParam = heuristic;
                result.HeuristicLabel = "k₁ = √n = " +
                    (int)heuristic;
            }
            else if (method == "a")
            {
                result.HeuristicParam = heuristic * mpu;
                result.HeuristicLabel = "a₁ = max pairwise = " +
                    FormatMeters(heuristic * mpu);
            }
            else
            {
                result.HeuristicParam = heuristic * mpu;
                result.HeuristicLabel = "r₁ = ½ max NN dist = " +
                    FormatMeters(heuristic * mpu);
            }

            // ---- the sweep -------------------------------------------------
            int total = sweep.Length * n;
            int done = 0;
            foreach (double value in sweep)
            {
                ct.ThrowIfCancellationRequested();
                string valLabel = method == "k"
                    ? "k = " + (int)value
                    : method + " = " + FormatMeters(value * mpu);
                var step = new LocohSweepStep
                { Param = method == "k" ? value : value * mpu };

                // hulls for every focal point, by this variant's rule. px, py,
                // pts: the points of THIS sweep value, which are the points
                // of the sweep unless some had to be offset for this value
                // (hulls that are lines, below).
                double[] px = xs, py = ys;
                MapPoint[] pts = wpts;
                double[] slx = lx, sly = ly;
                var drow = new double[n];
                var order = new int[n];
                var membersOf = new int[n][];      // each focal point's hull, as last built
                var hullOf = new Polygon[n];       // null: no area (a line, or one place)
                var areaOf = new double[n];
                // Builds the hull of every focal point. Three things keep the
                // calls to ArcGIS few, none of which changes a hull:
                //   - a hull is built from the points that can be its corners
                //     (HullCandidates), not from all its members;
                //   - focal points of a crowded place often have the very
                //     same hull: it is built once (made);
                //   - on a second pass (movedSet: the points just offset) a
                //     focal point whose members are the same and unmoved
                //     keeps the hull it has.
                List<(Polygon poly, double area, int count, int[] members)>
                    Build(List<int[]> lines, bool counted, HashSet<int> movedSet)
                {
                var made = new Dictionary<string, (Polygon poly, double area)>();
                int[] canon = FirstAtPlace(px, py);
                for (int i = 0; i < n; i++)
                {
                    for (int j = 0; j < n; j++)
                    {
                        double dx = px[j] - px[i], dy = py[j] - py[i];
                        drow[j] = Math.Sqrt(dx * dx + dy * dy);
                        order[j] = j;
                    }
                    Array.Sort((double[])drow.Clone(), order);

                    int selCount;
                    if (method == "k")
                        selCount = Math.Min((int)value, n);
                    else if (method == "a")
                    {
                        double cum = 0;
                        selCount = 0;
                        for (int q = 0; q < n; q++)
                        {
                            cum += DistOf(drow, order, q);
                            if (cum > value) break;
                            selCount++;
                        }
                        // Getz et al. 2007: always the focal point and its
                        // two nearest neighbours, so every hull is a polygon
                        selCount = Math.Max(selCount, Math.Min(3, n));
                    }
                    else
                    {
                        selCount = 0;
                        for (int q = 0; q < n; q++)
                        {
                            if (DistOf(drow, order, q) > value) break;
                            selCount++;
                        }
                        selCount = Math.Max(selCount, Math.Min(3, n));
                    }

                    var members = new int[selCount];
                    Array.Copy(order, members, selCount);
                    bool keep = movedSet != null && membersOf[i] != null
                        && SameMembers(membersOf[i], members)
                        && !members.Any(movedSet.Contains);
                    if (!keep)
                    {
                        membersOf[i] = members;
                        int[] corners = HullCandidates(members, px, py);
                        string key = string.Join(",",
                            corners.Select(m => canon[m]).OrderBy(v => v));
                        if (!made.TryGetValue(key, out var one))
                        {
                            var mp = MultipointBuilderEx.CreateMultipoint(
                                corners.Select(m => new Coordinate2D(px[m], py[m])),
                                workSr);
                            var hull = GeometryEngine.Instance.ConvexHull(mp)
                                as Polygon;
                            one = hull != null && !hull.IsEmpty && hull.Area != 0
                                ? (hull, Math.Abs(hull.Area))
                                : ((Polygon)null, 0.0);
                            made[key] = one;
                        }
                        hullOf[i] = one.poly;
                        areaOf[i] = one.area;
                    }
                    if (hullOf[i] == null)
                        lines?.Add(membersOf[i]);     // a hull with no area: a line, or one place

                    if (counted) done++;
                    if ((i & 127) == 0)
                    {
                        ct.ThrowIfCancellationRequested();
                        progress?.Invoke(done, total,
                            valLabel + " — building hulls (" +
                            (i + 1).ToString("N0") + " of " +
                            n.ToString("N0") + ")...");
                    }
                }
                var built = new List<(Polygon poly, double area, int count,
                                      int[] members)>(n);
                for (int i = 0; i < n; i++)
                    if (hullOf[i] != null)
                        built.Add((hullOf[i], areaOf[i], membersOf[i].Length,
                                   membersOf[i]));
                return built;
                }
                var lineSets = offsetting ? new List<int[]>() : null;
                var clock = System.Diagnostics.Stopwatch.StartNew();
                var hulls = Build(lineSets, true, null);
                // With the offset chosen, the points of any hull that still
                // comes out as a line are offset too, and the hulls built
                // again: what the LoCoH tools do at this value (locoh.py,
                // _run.analysed). Up to three tries, as there.
                for (int attempt = 1;
                     offsetting && attempt <= 3 && lineSets.Count > 0; attempt++)
                {
                    if (ReferenceEquals(px, xs))
                    {
                        px = (double[])xs.Clone();
                        py = (double[])ys.Clone();
                        pts = (MapPoint[])wpts.Clone();
                        slx = (double[])lx.Clone();
                        sly = (double[])ly.Clone();
                    }
                    List<int> movedNow = LocohOffsets.OffsetInALine(
                        ox, oy, slx, sly, lineSets, geographic, layerMpu,
                        offsetMeters, attempt);
                    if (movedNow.Count == 0) break;
                    foreach (int j in movedNow)
                    {
                        pts[j] = ToWork(slx[j], sly[j]);
                        px[j] = pts[j].X;
                        py[j] = pts[j].Y;
                        inLine.Add(j);
                    }
                    lineSets = new List<int[]>();
                    hulls = Build(lineSets, false, new HashSet<int>(movedNow));
                }
                result.SecondsHulls += clock.Elapsed.TotalSeconds;
                if (hulls.Count == 0) { result.Steps.Add(step); continue; }

                // the variant's own sort: k by area ascending (every hull
                // holds k points, so small = dense); a and r by point count
                // descending, smaller area first on ties
                List<(Polygon poly, double area, int count, int[] members)>
                    sorted = method == "k"
                        ? hulls.OrderBy(h => h.area).ToList()
                        : hulls.OrderByDescending(h => h.count)
                               .ThenBy(h => h.area).ToList();

                // walk the cumulative union WITHOUT building it: a point can
                // only become newly covered by the hull just added, so the
                // marks stay exact and only three batch unions (at the
                // crossings) are ever needed
                progress?.Invoke(done, total, valLabel +
                    " — cumulative isopleths...");
                clock.Restart();
                var covered = new bool[n];
                int cnt = 0;
                // Whether a point lies in a hull is worked out from the
                // hull's corners (InConvex, with the coordinate system's own
                // tolerance), not asked of ArcGIS one point at a time: the
                // asking was most of the time of a sweep. cornersOf keeps
                // each hull's corners; a hull that is not one simple ring
                // (none should be) is still asked of ArcGIS.
                double tol = workSr.XYTolerance;
                var cornersOf = new Dictionary<Polygon, (double[] x, double[] y)>(
                    ReferenceEqualityComparer.Instance);
                int need50 = (int)Math.Ceiling(0.50 * n);
                int need75 = (int)Math.Ceiling(0.75 * n);
                int need95 = (int)Math.Ceiling(0.95 * n);
                int idx50 = -1, idx75 = -1, idx95 = -1;
                for (int h = 0; h < sorted.Count && idx95 < 0; h++)
                {
                    foreach (int m in sorted[h].members)
                        if (!covered[m]) { covered[m] = true; cnt++; }
                    Polygon poly = sorted[h].poly;
                    if (!cornersOf.TryGetValue(poly, out var ring))
                    {
                        ring = CornersOf(poly);
                        cornersOf[poly] = ring;
                    }
                    if (ring.x != null)
                    {
                        double xMin = ring.x.Min() - tol, xMax = ring.x.Max() + tol;
                        double yMin = ring.y.Min() - tol, yMax = ring.y.Max() + tol;
                        for (int j = 0; j < n; j++)
                        {
                            if (covered[j]) continue;
                            if (px[j] < xMin || px[j] > xMax ||
                                py[j] < yMin || py[j] > yMax) continue;
                            if (InConvex(ring.x, ring.y, px[j], py[j], tol))
                            { covered[j] = true; cnt++; }
                        }
                    }
                    else
                    {
                        var env = poly.Extent;
                        for (int j = 0; j < n; j++)
                        {
                            if (covered[j]) continue;
                            if (px[j] < env.XMin || px[j] > env.XMax ||
                                py[j] < env.YMin || py[j] > env.YMax) continue;
                            if (GeometryEngine.Instance.Intersects(poly, pts[j]))
                            { covered[j] = true; cnt++; }
                        }
                    }
                    if (idx50 < 0 && cnt >= need50) idx50 = h;
                    if (idx75 < 0 && cnt >= need75) idx75 = h;
                    if (idx95 < 0 && cnt >= need95) idx95 = h;
                }
                result.SecondsIsopleths += clock.Elapsed.TotalSeconds;
                clock.Restart();
                // The three areas are asked for in rising order (50, 75, 95
                // percent), and the hulls of one are among the hulls of the
                // next: the union is carried on from one to the next, so each
                // hull is merged once and not up to three times; and a hull
                // that many focal points share is merged once only.
                //
                // A hull that lies wholly inside ONE hull already in the
                // union adds nothing to it, and is not handed to ArcGIS at
                // all (holders: the hulls that were). That is most hulls: the
                // hulls of the points of one crowded place are a family of
                // nearly the same shape, one inside the next. Worked out from
                // the corners, with no tolerance: a corner counts as inside
                // only if the arithmetic says so.
                //
                // The hulls that are left are merged a lot at a time
                // (MergeLot), not all in one call. Both were measured on barn
                // owl Amc18 (596 fixes, 304 of them at one place, offset by
                // up to 1 m; Adaptive, 13 values of a), outside ArcGIS Pro's
                // window with this code: merging took 123 seconds all at
                // once, 62 with the hulls inside others left out, and 2 with
                // those merged 16 at a time; the table of areas was the same
                // to its last digit each time. claude_tests/LocohSweepHostTest
                // runs the merge all these ways and compares.
                Geometry merged = null;
                int mergedUpTo = -1;
                var inMerged = new HashSet<Polygon>(ReferenceEqualityComparer.Instance);
                var holders = new List<(double[] x, double[] y, double xMin,
                                        double xMax, double yMin, double yMax)>();
                double AreaAt(int idx)
                {
                    if (idx < 0) return double.NaN;
                    var fresh = new List<Polygon>();
                    int holdersBefore = holders.Count;
                    try
                    {
                        if (idx > mergedUpTo)
                        {
                            var parts = new List<Polygon>();
                            var freshAt = new List<int>();
                            for (int q = mergedUpTo + 1; q <= idx; q++)
                                if (inMerged.Add(sorted[q].poly))
                                {
                                    fresh.Add(sorted[q].poly);
                                    freshAt.Add(q);
                                }
                            // the largest first, so that a hull of this lot
                            // can hold the smaller ones of the same lot
                            foreach (int q in freshAt.OrderByDescending(q => sorted[q].area))
                            {
                                Polygon poly = sorted[q].poly;
                                cornersOf.TryGetValue(poly, out var ring);
                                if (LeaveOutHullsInside && ring.x != null)
                                {
                                    double x0 = ring.x.Min(), x1 = ring.x.Max();
                                    double y0 = ring.y.Min(), y1 = ring.y.Max();
                                    if (InsideOne(holders, ring.x, ring.y, x0, x1, y0, y1))
                                        continue;
                                    holders.Add((ring.x, ring.y, x0, x1, y0, y1));
                                }
                                parts.Add(poly);
                            }
                            // a lot at a time (MergeLot), each lot merged
                            // into what the lots before it made
                            Geometry soFar = merged;
                            int lotSize = Math.Max(1, Math.Min(MergeLot, parts.Count));
                            for (int at = 0; at < parts.Count; at += lotSize)
                            {
                                ct.ThrowIfCancellationRequested();
                                if (parts.Count > lotSize)
                                    progress?.Invoke(done, total, valLabel +
                                        " — merging hulls for the areas (" +
                                        at.ToString("N0") + " of " +
                                        parts.Count.ToString("N0") + ")...");
                                var lot = new List<Geometry>(lotSize + 1);
                                if (soFar != null) lot.Add(soFar);
                                for (int q = at; q < parts.Count && q < at + lotSize; q++)
                                    lot.Add(parts[q]);
                                soFar = lot.Count == 1
                                    ? lot[0]
                                    : GeometryEngine.Instance.Union(lot);
                            }
                            merged = soFar;
                            mergedUpTo = idx;
                        }
                        double a = Math.Abs((merged as Polygon)?.Area ?? 0);
                        return a * mpu * mpu / 1e6;
                    }
                    catch (Exception ex) when (!(ex is OperationCanceledException))
                    {
                        // hulls too small or too thin for the coordinate
                        // system's tolerance (seen in the tools with offset
                        // points before the finer tolerance): no area here
                        unionFailed = true;
                        foreach (Polygon p in fresh) inMerged.Remove(p);   // not merged after all
                        holders.RemoveRange(holdersBefore, holders.Count - holdersBefore);
                        return double.NaN;
                    }
                }
                step.AreaKm50 = AreaAt(idx50);
                step.AreaKm75 = AreaAt(idx75);
                step.AreaKm95 = AreaAt(idx95);
                result.SecondsAreas += clock.Elapsed.TotalSeconds;
                result.Steps.Add(step);
            }

            if (result.Steps.All(s => double.IsNaN(s.AreaKm95)))
                throw new InvalidOperationException(
                    "No sweep value produced usable hulls -- are the " +
                    "points nearly collinear?");
            if (result.Steps.Any(s => double.IsNaN(s.AreaKm95)))
                result.Note = "Some sweep values left more than 5% of the " +
                    "points in degenerate (collinear/duplicate) hulls; " +
                    "those points are omitted from the 95% curve.";
            if (unionFailed)
                result.Note += (result.Note.Length > 0 ? " " : "") +
                    "At some sweep values the hulls could not be merged " +
                    "(shapes too small for the coordinate system's " +
                    "tolerance); those values have no area.";
            result.OffsetInLine = inLine.Count;
            progress?.Invoke(total, total, "Done.");
        }

        // -----------------------------------------------------------------
        //  helpers
        // -----------------------------------------------------------------
        /// <summary>For each point, the index of the first point at exactly
        /// its location: two hulls with corners at the same places are the
        /// same hull, whichever of the points at a place each was built on.</summary>
        internal static int[] FirstAtPlace(double[] x, double[] y)
        {
            var first = new Dictionary<(double, double), int>();
            var canon = new int[x.Length];
            for (int i = 0; i < x.Length; i++)
            {
                var key = (x[i] + 0.0, y[i] + 0.0);
                if (!first.TryGetValue(key, out int at)) { at = i; first[key] = i; }
                canon[i] = at;
            }
            return canon;
        }

        internal static bool SameMembers(int[] a, int[] b)
        {
            if (a.Length != b.Length) return false;
            for (int i = 0; i < a.Length; i++) if (a[i] != b[i]) return false;
            return true;
        }

        /// <summary>The members that can be corners of the members' convex
        /// hull (Andrew's monotone chain on plain numbers): the hull of
        /// these is the hull of all of them, so ArcGIS is handed a dozen
        /// points and not a thousand. Points in one line come back as the
        /// two ends, points at one place as one point, and ArcGIS still
        /// decides what is a hull and what is not. Three members or fewer
        /// come back as they are.</summary>
        internal static int[] HullCandidates(int[] members, double[] x, double[] y)
        {
            if (members.Length <= 3) return members;
            int[] byPlace = (int[])members.Clone();
            Array.Sort(byPlace, (p, q) =>
            {
                int c = x[p].CompareTo(x[q]);
                return c != 0 ? c : y[p].CompareTo(y[q]);
            });
            var distinct = new List<int>(byPlace.Length);
            foreach (int m in byPlace)
                if (distinct.Count == 0 || x[m] != x[distinct[distinct.Count - 1]]
                                        || y[m] != y[distinct[distinct.Count - 1]])
                    distinct.Add(m);
            if (distinct.Count <= 3) return distinct.ToArray();
            double Cross(int o, int p, int q) =>
                (x[p] - x[o]) * (y[q] - y[o]) - (y[p] - y[o]) * (x[q] - x[o]);
            var chain = new int[2 * distinct.Count];
            int k = 0;
            foreach (int m in distinct)                                  // the lower side
            {
                while (k >= 2 && Cross(chain[k - 2], chain[k - 1], m) <= 0) k--;
                chain[k++] = m;
            }
            int lower = k + 1;
            for (int i = distinct.Count - 2; i >= 0; i--)                // the upper side
            {
                int m = distinct[i];
                while (k >= lower && Cross(chain[k - 2], chain[k - 1], m) <= 0) k--;
                chain[k++] = m;
            }
            var corners = new int[Math.Max(k - 1, 1)];                   // the last repeats the first
            Array.Copy(chain, corners, corners.Length);
            return corners;
        }

        /// <summary>The corners of a hull, in order around it; (null, null)
        /// for a polygon that is not one simple ring.</summary>
        private static (double[] x, double[] y) CornersOf(Polygon poly)
        {
            try
            {
                if (poly == null || poly.PartCount != 1) return (null, null);
                var points = poly.Points;
                int c = points.Count;
                if (c >= 2 && points[0].X == points[c - 1].X && points[0].Y == points[c - 1].Y) c--;
                if (c < 3) return (null, null);
                var cx = new double[c];
                var cy = new double[c];
                for (int i = 0; i < c; i++) { cx[i] = points[i].X; cy[i] = points[i].Y; }
                return (cx, cy);
            }
            catch (Exception)
            {
                return (null, null);
            }
        }

        /// <summary>True when the point (px, py) is inside the convex polygon
        /// with these corners (in order, either way round) or within
        /// <paramref name="tol"/> of it: what ArcGIS means by a point that
        /// intersects a polygon, worked out from the corners.</summary>
        internal static bool InConvex(double[] cx, double[] cy, double px, double py, double tol)
        {
            int c = cx.Length;
            double twiceArea = 0;
            for (int i = 0; i < c; i++)
            {
                int j = i + 1 == c ? 0 : i + 1;
                twiceArea += cx[i] * cy[j] - cx[j] * cy[i];
            }
            double turn = twiceArea >= 0 ? 1.0 : -1.0;       // counter-clockwise: +1
            for (int i = 0; i < c; i++)
            {
                int j = i + 1 == c ? 0 : i + 1;
                double ex = cx[j] - cx[i], ey = cy[j] - cy[i];
                double length = Math.Sqrt(ex * ex + ey * ey);
                if (length == 0) continue;
                double side = turn * (ex * (py - cy[i]) - ey * (px - cx[i])) / length;
                if (side < -tol) return false;                // outside this edge by more than the tolerance
            }
            return true;
        }

        /// <summary>How many hulls are handed to ArcGIS in one call to be
        /// merged into the union so far. All at once is the slowest way when
        /// hundreds of hulls cross one another in one small place (a location
        /// recorded many times, its points offset): every edge is then
        /// weighed against every other. A lot at a time,
        /// most of the crossing edges of a lot fall inside what the lots
        /// before it already made. Measured on barn owl Amc18; see the note
        /// where it is used. (Amc18's merging: 4.8 seconds one hull at a
        /// time, 2.7 at 4, 2.3 at 16, 3.6 at 64.)</summary>
        internal static int MergeLot = 16;

        /// <summary>Whether a hull that lies wholly inside one hull already
        /// in the union is left out of the merge. Always true in use; a
        /// test turns it off to compare the areas both ways.</summary>
        internal static bool LeaveOutHullsInside = true;

        /// <summary>True when the convex polygon with corners (rx, ry) and
        /// box x0..x1, y0..y1 lies wholly inside ONE of the convex polygons
        /// in <paramref name="holders"/>: every corner of it is inside that
        /// one or on its edge, by plain arithmetic with no tolerance.</summary>
        internal static bool InsideOne(
            List<(double[] x, double[] y, double xMin, double xMax, double yMin, double yMax)> holders,
            double[] rx, double[] ry, double x0, double x1, double y0, double y1)
        {
            foreach (var h in holders)
            {
                if (x0 < h.xMin || x1 > h.xMax || y0 < h.yMin || y1 > h.yMax) continue;
                bool all = true;
                for (int i = 0; all && i < rx.Length; i++)
                    all = InConvex(h.x, h.y, rx[i], ry[i], 0.0);
                if (all) return true;
            }
            return false;
        }

        /// <summary>A copy of <paramref name="s"/> whose coordinate grid and
        /// XY tolerance are 100 times finer, for the geometry of points that
        /// were offset. ArcGIS merges vertices closer than the tolerance,
        /// about 1 mm; sixty points offset within a meter of one place lie
        /// centimeters apart and their hulls are centimeters across, and in
        /// the LoCoH tools the union of such hulls failed at the usual
        /// tolerance and ran at one 100 times finer (locoh._fine_sr, measured
        /// on a barn owl with 62 fixes at one place). Returns
        /// <paramref name="s"/> itself when the copy cannot be made.</summary>
        private static SpatialReference Finer(SpatialReference s)
        {
            try
            {
                var b = new SpatialReferenceBuilder(s);
                b.XYScale = s.XYScale * 100.0;
                b.XYTolerance = s.XYTolerance / 100.0;
                SpatialReference fine = b.ToSpatialReference();
                return fine != null && fine.XYTolerance < s.XYTolerance * 0.5
                    ? fine : s;
            }
            catch (Exception)
            {
                return s;
            }
        }

        private static double DistOf(double[] drowUnsorted, int[] order,
            int rank)
        {
            // drowUnsorted is the raw row; order[rank] is the point at this
            // rank, so its distance is just the row value there. (The row
            // passed to Array.Sort was a clone; the original stays indexed
            // by point.)
            return drowUnsorted[order[rank]];
        }

        private static double MaxPairwise(double[] xs, double[] ys,
            SpatialReference sr)
        {
            // the farthest pair lies on the convex hull, so collect hull
            // vertices first and brute-force only those
            int n = xs.Length;
            var mp = MultipointBuilderEx.CreateMultipoint(
                Enumerable.Range(0, n).Select(i =>
                    MapPointBuilderEx.CreateMapPoint(xs[i], ys[i], sr)), sr);
            var hull = GeometryEngine.Instance.ConvexHull(mp);
            var verts = new List<(double x, double y)>();
            if (hull is Polygon pg)
                foreach (var p in pg.Points) verts.Add((p.X, p.Y));
            else if (hull is Polyline pl)
                foreach (var p in pl.Points) verts.Add((p.X, p.Y));
            if (verts.Count < 2)
                for (int i = 0; i < n; i++) verts.Add((xs[i], ys[i]));
            double best = 0;
            for (int i = 0; i < verts.Count; i++)
                for (int j = i + 1; j < verts.Count; j++)
                {
                    double dx = verts[j].x - verts[i].x;
                    double dy = verts[j].y - verts[i].y;
                    best = Math.Max(best, dx * dx + dy * dy);
                }
            return Math.Sqrt(best);
        }

        /// <summary>The Adaptive sweep runs from this share of a₁ ...</summary>
        internal const double AdaptiveSweepLow = 0.02;

        /// <summary>... to this multiple of it. a₁ (the greatest distance
        /// between two points) is the published STARTING value, not a
        /// ceiling: a is a budget for the SUM of the distances to a point's
        /// neighbors, so the hulls keep growing above it, and in Table 2 of
        /// Getz et al. (2007) the best a lay above a₁ for one of the three
        /// made-up datasets (24.4 against 19.7) and below it for the others.
        /// The sweep used to stop AT a₁, which put the dashed line on the
        /// last sweep value of every chart, with nothing to its right to
        /// judge it by.</summary>
        internal const double AdaptiveSweepHigh = 2.0;

        /// <summary>
        /// The parameter values of one sweep, ascending, in WORKING units
        /// (k: a count), and the published starting value, which is always
        /// one of them. No geometry: tested from the built DLL by
        /// claude_tests/LocohExplorerTest.
        ///   k: whole numbers from 3 to n; starting value the square root of n.
        ///   a: from AdaptiveSweepLow to AdaptiveSweepHigh times a₁.
        ///   r: from a quarter of r₁ to 8 times r₁ (no more than half the
        ///      greatest distance between two points); r₁ = half the greatest
        ///      nearest-neighbor distance.
        /// </summary>
        internal static double[] SweepValues(string method, int n,
            double maxPair, double maxNN, int nSteps, out double heuristic)
        {
            if (method == "k")
            {
                heuristic = Math.Max(3, Math.Min(n,
                    (int)Math.Round(Math.Sqrt(n))));
                return LogSpacedInts(3, n, nSteps, (int)heuristic);
            }
            if (method == "a")
            {
                heuristic = maxPair;
                return LogSpaced(maxPair * AdaptiveSweepLow,
                                 maxPair * AdaptiveSweepHigh, nSteps,
                                 heuristic);
            }
            heuristic = maxNN / 2.0;
            double hi = Math.Min(heuristic * 8.0, maxPair / 2.0);
            if (hi <= heuristic) hi = heuristic * 2.0;
            return LogSpaced(heuristic / 4.0, hi, nSteps, heuristic);
        }

        private static double[] LogSpaced(double lo, double hi, int steps,
            double include)
        {
            var vals = new List<double>();
            double llo = Math.Log(lo), lhi = Math.Log(hi);
            for (int i = 0; i < steps; i++)
                vals.Add(Math.Exp(llo + (lhi - llo) * i / (steps - 1.0)));
            if (include >= lo && include <= hi)
            {
                // An evenly spaced value that lands on the starting value
                // (to within rounding: r₁ is 2/5 of the way along its range,
                // so 6, 11, 16 ... steps hit it) IS the starting value, and
                // is not swept a second time one bit away from it.
                int at = vals.FindIndex(v =>
                    Math.Abs(v - include) <= 1e-9 * Math.Abs(include));
                if (at >= 0) vals[at] = include; else vals.Add(include);
            }
            return vals.Distinct().OrderBy(v => v).ToArray();
        }

        private static double[] LogSpacedInts(int lo, int hi, int steps,
            int include)
        {
            var vals = new SortedSet<int>();
            double llo = Math.Log(lo), lhi = Math.Log(hi);
            for (int i = 0; i < steps; i++)
                vals.Add((int)Math.Round(Math.Exp(
                    llo + (lhi - llo) * i / (steps - 1.0))));
            if (include >= lo && include <= hi) vals.Add(include);
            return vals.Select(v => (double)v).ToArray();
        }

        internal static string FormatMeters(double m)
        {
            if (double.IsNaN(m)) return "";
            if (m >= 10000)
                return (m / 1000).ToString("0.##",
                    CultureInfo.InvariantCulture) + " km";
            return m.ToString(m >= 100 ? "0" : "0.#",
                CultureInfo.InvariantCulture) + " m";
        }
    }
}
