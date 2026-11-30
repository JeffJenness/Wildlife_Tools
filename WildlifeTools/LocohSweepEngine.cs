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
            CancellationToken ct, bool selectedOnly = true)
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
            Sweep(raw, sr, result, method, nSteps, progress, ct);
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
            bool selectedOnly, Action<LocohSweepResult> individualDone)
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
                            Units, who + " — " + label), ct);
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
            Action<int, int, string> progress, CancellationToken ct)
        {
            // ---- working space: geographic data go to a data-centered LAEA
            //      so hull areas are equal-area-true; projected data stay in
            //      their own SR with a meters-per-unit factor
            double mpu = 1.0;
            SpatialReference workSr = sr;
            if (sr.IsGeographic)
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
                for (int i = 0; i < raw.Count; i++)
                    raw[i] = (MapPoint)GeometryEngine.Instance
                        .Project(raw[i], workSr);
            }
            else
            {
                try { mpu = sr.Unit?.ConversionFactor ?? 1.0; }
                catch { mpu = 1.0; }
                if (mpu <= 0) mpu = 1.0;
            }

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

                // hulls for every focal point, by this variant's rule
                var hulls = new List<(Polygon poly, double area, int count,
                                      int[] members)>(n);
                var drow = new double[n];
                var order = new int[n];
                for (int i = 0; i < n; i++)
                {
                    for (int j = 0; j < n; j++)
                    {
                        double dx = xs[j] - xs[i], dy = ys[j] - ys[i];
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
                    var coords = new List<Coordinate2D>(selCount);
                    foreach (int m in members)
                        coords.Add(new Coordinate2D(xs[m], ys[m]));
                    var mp = MultipointBuilderEx.CreateMultipoint(
                        coords.Select(c => MapPointBuilderEx.CreateMapPoint(
                            c, workSr)), workSr);
                    var hull = GeometryEngine.Instance.ConvexHull(mp)
                        as Polygon;
                    if (hull != null && !hull.IsEmpty && hull.Area != 0)
                        hulls.Add((hull, Math.Abs(hull.Area), selCount,
                                   members));

                    done++;
                    if ((i & 127) == 0)
                    {
                        ct.ThrowIfCancellationRequested();
                        progress?.Invoke(done, total,
                            valLabel + " — building hulls (" +
                            (i + 1).ToString("N0") + " of " +
                            n.ToString("N0") + ")...");
                    }
                }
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
                var covered = new bool[n];
                int cnt = 0;
                int need50 = (int)Math.Ceiling(0.50 * n);
                int need75 = (int)Math.Ceiling(0.75 * n);
                int need95 = (int)Math.Ceiling(0.95 * n);
                int idx50 = -1, idx75 = -1, idx95 = -1;
                for (int h = 0; h < sorted.Count && idx95 < 0; h++)
                {
                    foreach (int m in sorted[h].members)
                        if (!covered[m]) { covered[m] = true; cnt++; }
                    var env = sorted[h].poly.Extent;
                    for (int j = 0; j < n; j++)
                    {
                        if (covered[j]) continue;
                        if (xs[j] < env.XMin || xs[j] > env.XMax ||
                            ys[j] < env.YMin || ys[j] > env.YMax) continue;
                        if (GeometryEngine.Instance.Intersects(
                                sorted[h].poly, raw[j]))
                        { covered[j] = true; cnt++; }
                    }
                    if (idx50 < 0 && cnt >= need50) idx50 = h;
                    if (idx75 < 0 && cnt >= need75) idx75 = h;
                    if (idx95 < 0 && cnt >= need95) idx95 = h;
                }
                double AreaAt(int idx)
                {
                    if (idx < 0) return double.NaN;
                    var u = GeometryEngine.Instance.Union(
                        sorted.Take(idx + 1).Select(h => (Geometry)h.poly));
                    double a = Math.Abs((u as Polygon)?.Area ?? 0);
                    return a * mpu * mpu / 1e6;
                }
                step.AreaKm50 = AreaAt(idx50);
                step.AreaKm75 = AreaAt(idx75);
                step.AreaKm95 = AreaAt(idx95);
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
            progress?.Invoke(total, total, "Done.");
        }

        // -----------------------------------------------------------------
        //  helpers
        // -----------------------------------------------------------------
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
