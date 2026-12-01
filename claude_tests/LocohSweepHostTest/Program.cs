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

// The LoCoH Parameter Explorer's sweep ITSELF, from the BUILT add-in DLL,
// outside ArcGIS Pro's window: the hulls, the isopleths and the merging of
// hulls for the areas, on made-up points. ArcGIS Pro's geometry is reached
// through ArcGIS.CoreHost (ArcGIS Pro installed and licensed here; open or
// closed). Reads no data and writes nothing.
//
// What it is for (Jeff, 30 November 2026: a sweep of four barn owls with the
// offset of repeated points took three minutes, nearly all of it merging
// hulls): the merge leaves out hulls that lie inside another and hands the
// rest to ArcGIS a lot at a time. Here the merge is run the old way and the
// new ways on an animal with a roost, and the areas compared; and where the
// answer is known by plain arithmetic (at k = n every hull is the hull of
// all the points) the areas are held to it.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/LocohSweepHostTest
//
// A second use, which is how the slow merge was found and measured: the sweep
// of real points, timed. The points come from a text file with one line for
// each point, "individual,x,y", in the order of the layer's table (the offset
// of a repeated point depends on which fix came first), and the coordinate
// system is given by its well-known ID. The table that comes out can be laid
// beside the one the window exports.
//
//   dotnet run --project claude_tests/LocohSweepHostTest -- <points.csv> <WKID> <k|a|r> <offset in meters> [individual ...]

using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using ArcGIS.Core.Geometry;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static
        | BindingFlags.Public | BindingFlags.NonPublic;
    private static int _passed, _failed;
    private static Assembly _asm;
    private static MethodInfo _sweep;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length > 0 ? "  [" + detail + "]" : ""));
    }

    private static string[] _args;

    [STAThread]
    private static int Main(string[] args)
    {
        _args = args;
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        try { Run(); }
        catch (Exception ex) { _failed++; Console.WriteLine("THREW: " + ex); }
        Console.WriteLine();
        Console.WriteLine(_passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }

    private static string FindDll()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        return dir == null ? null : Path.Combine(dir.FullName, "WildlifeTools", "bin", "Release", "net10.0-windows", "WildlifeTools.dll");
    }

    private static Type T(string name) => _asm.GetType("WildlifeTools." + name, true);
    private static object Get(object o, string field) => o.GetType().GetField(field, Any).GetValue(o);
    private static string F(double v) => v.ToString("0.######", CultureInfo.InvariantCulture);

    // ---- made-up animals -----------------------------------------------------------------------
    /// <summary>An owl in latitude and longitude: 160 fixes at one roost, 40 at a second place 330 m
    /// away, 220 foraging fixes within about a kilometer (to six decimals, as a collar gives them),
    /// and three fixes in one line far from the rest; in a made-up but fixed order.</summary>
    private static List<(double x, double y)> Owl()
    {
        var dice = new Random(20261130);
        var pts = new List<(double x, double y)>();
        const double lon0 = -122.2244, lat0 = 38.2194;
        for (int i = 0; i < 160; i++) pts.Add((lon0, lat0));
        for (int i = 0; i < 40; i++) pts.Add((lon0 + 0.0035, lat0 + 0.0012));
        for (int i = 0; i < 220; i++)
            pts.Add((Math.Round(lon0 + (dice.NextDouble() - 0.5) * 0.024, 6), Math.Round(lat0 + (dice.NextDouble() - 0.5) * 0.018, 6)));
        for (int i = 0; i < 3; i++) pts.Add((lon0 + 0.04 + i * 0.00006, lat0 + 0.03));
        for (int i = pts.Count - 1; i > 0; i--)
        {
            int j = dice.Next(i + 1);
            (pts[i], pts[j]) = (pts[j], pts[i]);
        }
        return pts;
    }

    /// <summary>An animal in meters (UTM zone 10): 240 fixes in a two-kilometer square and 60 at one
    /// place outside it, which is therefore a corner of the hull of all the points (so that
    /// offsetting the fixes there changes that hull).</summary>
    private static List<(double x, double y)> InMeters()
    {
        var dice = new Random(7);
        var pts = new List<(double x, double y)>();
        for (int i = 0; i < 240; i++)
            pts.Add((567000 + Math.Round(dice.NextDouble() * 2000, 1), 4230000 + Math.Round(dice.NextDouble() * 2000, 1)));
        for (int i = 0; i < 60; i++) pts.Add((566731.5, 4229512.5));
        for (int i = pts.Count - 1; i > 0; i--)
        {
            int j = dice.Next(i + 1);
            (pts[i], pts[j]) = (pts[j], pts[i]);
        }
        return pts;
    }

    /// <summary>The area of the convex hull of these points, by plain arithmetic (a monotone chain
    /// and the surveyor's formula), written here and not taken from the add-in.</summary>
    private static double HullArea(IList<(double x, double y)> points)
    {
        // measured from the first point, so that the products below are of small numbers
        double x0 = points[0].x, y0 = points[0].y;
        var p = points.Select(q => (x: q.x - x0, y: q.y - y0)).Distinct().OrderBy(q => q.x).ThenBy(q => q.y).ToList();
        if (p.Count < 3) return 0;
        double Cross((double x, double y) o, (double x, double y) a, (double x, double y) b) =>
            (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
        var hull = new List<(double x, double y)>();
        foreach (var q in p)
        {
            while (hull.Count >= 2 && Cross(hull[hull.Count - 2], hull[hull.Count - 1], q) <= 0) hull.RemoveAt(hull.Count - 1);
            hull.Add(q);
        }
        int lower = hull.Count + 1;
        for (int i = p.Count - 2; i >= 0; i--)
        {
            while (hull.Count >= lower && Cross(hull[hull.Count - 2], hull[hull.Count - 1], p[i]) <= 0) hull.RemoveAt(hull.Count - 1);
            hull.Add(p[i]);
        }
        hull.RemoveAt(hull.Count - 1);
        double twice = 0;
        for (int i = 0; i < hull.Count; i++)
        {
            var a = hull[i];
            var b = hull[(i + 1) % hull.Count];
            twice += a.x * b.y - b.x * a.y;
        }
        return Math.Abs(twice) / 2.0;
    }

    // ---- one sweep -----------------------------------------------------------------------------
    private sealed class Swept
    {
        public double[] Param, A50, A75, A95;
        public double Seconds, SecondsAreas;
        public int Repeated, InLine;
        public string Note;
    }

    private static Swept Sweep(List<(double x, double y)> pts, SpatialReference sr, string method, double offset,
        int lot = 16, bool leaveOut = true)
    {
        Type engine = T("LocohSweepEngine");
        engine.GetField("MergeLot", Any).SetValue(null, lot);
        engine.GetField("LeaveOutHullsInside", Any).SetValue(null, leaveOut);
        try
        {
            var raw = pts.Select(p => MapPointBuilderEx.CreateMapPoint(p.x, p.y, sr)).ToList();
            object result = Activator.CreateInstance(T("LocohSweepResult"), true);
            result.GetType().GetField("Method", Any).SetValue(result, method);
            var clock = Stopwatch.StartNew();
            _sweep.Invoke(null, new object[] { raw, sr, result, method, 12, null, CancellationToken.None, offset });
            var steps = ((IEnumerable)Get(result, "Steps")).Cast<object>().ToList();
            return new Swept
            {
                Seconds = clock.Elapsed.TotalSeconds,
                SecondsAreas = (double)Get(result, "SecondsAreas"),
                Param = steps.Select(s => (double)Get(s, "Param")).ToArray(),
                A50 = steps.Select(s => (double)Get(s, "AreaKm50")).ToArray(),
                A75 = steps.Select(s => (double)Get(s, "AreaKm75")).ToArray(),
                A95 = steps.Select(s => (double)Get(s, "AreaKm95")).ToArray(),
                Repeated = (int)Get(result, "OffsetRepeated"),
                InLine = (int)Get(result, "OffsetInLine"),
                Note = (string)Get(result, "Note"),
            };
        }
        finally
        {
            engine.GetField("MergeLot", Any).SetValue(null, 16);
            engine.GetField("LeaveOutHullsInside", Any).SetValue(null, true);
        }
    }

    /// <summary>The greatest difference between the areas of two sweeps, as a share of the area
    /// (with a floor of a hundredth of a square meter); infinite when one has an area and the other
    /// has none, or the sweep values differ.</summary>
    private static double Apart(Swept a, Swept b)
    {
        if (a.Param.Length != b.Param.Length) return double.PositiveInfinity;
        double worst = 0;
        for (int i = 0; i < a.Param.Length; i++)
        {
            if (a.Param[i] != b.Param[i]) return double.PositiveInfinity;
            foreach (var (u, v) in new[] { (a.A50[i], b.A50[i]), (a.A75[i], b.A75[i]), (a.A95[i], b.A95[i]) })
            {
                if (double.IsNaN(u) && double.IsNaN(v)) continue;
                if (double.IsNaN(u) || double.IsNaN(v)) return double.PositiveInfinity;
                worst = Math.Max(worst, Math.Abs(u - v) / Math.Max(Math.Max(Math.Abs(u), Math.Abs(v)), 1e-8));
            }
        }
        return worst;
    }

    /// <summary>The sweep of the points in a text file, one sweep for each individual, with the
    /// seconds of each part: see the top of this file.</summary>
    private static void Timed()
    {
        SpatialReference sr = SpatialReferenceBuilder.CreateSpatialReference(int.Parse(_args[1], CultureInfo.InvariantCulture));
        string method = _args[2];
        double offset = double.Parse(_args[3], CultureInfo.InvariantCulture);
        var only = new HashSet<string>(_args.Skip(4));
        var names = new List<string>();
        var groups = new Dictionary<string, List<(double x, double y)>>();
        foreach (string line in File.ReadLines(_args[0]))
        {
            string[] f = line.Split(',');
            if (f.Length < 3 || (only.Count > 0 && !only.Contains(f[0]))) continue;
            if (!groups.TryGetValue(f[0], out var list))
            {
                list = new List<(double x, double y)>();
                groups[f[0]] = list;
                names.Add(f[0]);
            }
            list.Add((double.Parse(f[1], CultureInfo.InvariantCulture), double.Parse(f[2], CultureInfo.InvariantCulture)));
        }
        Console.WriteLine("Individual,N,Parameter,Area50_km2,Area75_km2,Area95_km2");
        double all = 0, merging = 0;
        foreach (string name in names)
        {
            Swept s = Sweep(groups[name], sr, method, offset);
            all += s.Seconds;
            merging += s.SecondsAreas;
            for (int i = 0; i < s.Param.Length; i++)
                Console.WriteLine(name + "," + groups[name].Count + "," + F(s.Param[i]) + "," + F(s.A50[i]) + "," + F(s.A75[i]) + "," + F(s.A95[i]));
            Console.WriteLine("# " + name + ": " + groups[name].Count + " points, " + s.Seconds.ToString("0.0", CultureInfo.InvariantCulture)
                + " seconds, of which merging the hulls " + s.SecondsAreas.ToString("0.0", CultureInfo.InvariantCulture)
                + "; offset " + s.Repeated + " repeated and " + s.InLine + " in a line" + (s.Note.Length > 0 ? "; " + s.Note : ""));
        }
        Console.WriteLine("# All: " + all.ToString("0.0", CultureInfo.InvariantCulture) + " seconds, of which merging the hulls "
            + merging.ToString("0.0", CultureInfo.InvariantCulture));
    }

    private static void Run()
    {
#if FROM_SOURCE
        _asm = typeof(Program).Assembly;          // the add-in's source files, compiled beside this one
#else
        string dll = FindDll();
        if (dll == null || !File.Exists(dll))
        {
            Check("the built add-in DLL is there", false, dll ?? "");
            return;
        }
        _asm = Assembly.LoadFrom(dll);
#endif
        Host();
    }

    private static void Host()
    {
        ArcGIS.Core.Hosting.Host.Initialize();
        _sweep = T("LocohSweepEngine").GetMethod("Sweep", BindingFlags.NonPublic | BindingFlags.Static);
        Check("the sweep of one set of points is there to be run", _sweep != null);
        if (_sweep == null) return;
        if (_args.Length >= 4) { Timed(); return; }

        SpatialReference wgs = SpatialReferenceBuilder.CreateSpatialReference(4326);
        SpatialReference utm = SpatialReferenceBuilder.CreateSpatialReference(26910);
        List<(double x, double y)> owl = Owl();
        const double Close = 1e-6;                 // areas the same to a millionth of the area

        // ---- an owl with a roost, repeated points offset by up to 1 m: the merge every way ----
        foreach (string method in new[] { "a", "k", "r" })
        {
            Swept now = Sweep(owl, wgs, method, 1.0);
            Swept oneByOne = Sweep(owl, wgs, method, 1.0, lot: 1);
            Swept atOnce = Sweep(owl, wgs, method, 1.0, lot: int.MaxValue);
            string name = method == "k" ? "Standard" : method == "a" ? "Adaptive" : "Fixed Sphere";
            Check(name + ": every sweep value has its three areas, and the 50% area is no more than the 75%, nor that than the 95%",
                now.A95.Length == 13 && Enumerable.Range(0, now.A95.Length).All(i =>
                    now.A50[i] > 0 && now.A50[i] <= now.A75[i] * (1 + Close) && now.A75[i] <= now.A95[i] * (1 + Close)),
                "95% areas " + string.Join(" ", now.A95.Select(F)));
            Check(name + ": the hulls merged one at a time, 16 at a time and all at once make the same areas",
                Apart(now, oneByOne) <= Close && Apart(now, atOnce) <= Close,
                "apart by " + Apart(now, oneByOne).ToString("0.0e0") + " and " + Apart(now, atOnce).ToString("0.0e0")
                + " of the area; seconds merging: " + oneByOne.SecondsAreas.ToString("0.0") + ", "
                + now.SecondsAreas.ToString("0.0") + ", " + atOnce.SecondsAreas.ToString("0.0"));
            Check(name + ": the 199 fixes after the first at the two repeated places were offset, and nothing is said of hulls that could not be merged",
                now.Repeated == 198 && now.Note.Length == 0, now.Repeated + " offset; in a line " + now.InLine + "; note: " + now.Note);
            // the old way: every hull, all in one call (what the Explorer did before 30 November 2026)
            Swept old = Sweep(owl, wgs, method, 1.0, lot: int.MaxValue, leaveOut: false);
            Check(name + ": leaving out the hulls that lie inside another changes no area", Apart(now, old) <= Close,
                "apart by " + Apart(now, old).ToString("0.0e0") + " of the area; seconds merging "
                + now.SecondsAreas.ToString("0.0") + " against " + old.SecondsAreas.ToString("0.0") + " the old way");
            // Standard is where this made-up owl shows it: the hulls of the roost's fixes are small
            // and cross one another by the hundred.
            if (method == "k")
                Check("Standard: the merging is quicker than every hull in one call",
                    now.SecondsAreas < old.SecondsAreas,
                    now.SecondsAreas.ToString("0.0") + " seconds against " + old.SecondsAreas.ToString("0.0"));
        }

        // ---- the points as they are (no offset): the same comparison ---------------------------
        // Without the offset the geometry has the usual tolerance (about a millimeter, not a
        // hundredth of one), and the areas agree to that: a hundred-thousandth of the area here.
        // (On four real owls, 30 November 2026: two areas of 156 moved by one square meter in 0.6
        // and 1.2 square kilometers; the other 154 not at all in six decimals of a square kilometer.)
        foreach (string method in new[] { "a", "k", "r" })
        {
            Swept now = Sweep(owl, wgs, method, 0);
            Swept old = Sweep(owl, wgs, method, 0, lot: int.MaxValue, leaveOut: false);
            string name = method == "k" ? "Standard" : method == "a" ? "Adaptive" : "Fixed Sphere";
            Check(name + ", points as they are: the same areas as every hull in one call", Apart(now, old) <= 1e-5,
                "apart by " + Apart(now, old).ToString("0.0e0") + " of the area; seconds merging "
                + now.SecondsAreas.ToString("0.0") + " against " + old.SecondsAreas.ToString("0.0"));
        }

        // ---- where plain arithmetic knows the answer -------------------------------------------
        // At k = n (the last sweep value of Standard) every point's hull is the hull of ALL the
        // points, so each of the three areas is that hull's area.
        List<(double x, double y)> flat = InMeters();
        double truth = HullArea(flat) / 1e6;
        Swept std = Sweep(flat, utm, "k", 0);
        int last = std.Param.Length - 1;
        Check("Standard at k = n, in meters: each area is the area of the hull of all the points, by plain arithmetic",
            std.Param[last] == flat.Count
            && new[] { std.A50[last], std.A75[last], std.A95[last] }.All(a => Math.Abs(a - truth) <= 1e-9 * truth),
            "k = " + F(std.Param[last]) + ": " + std.A95[last].ToString("R", CultureInfo.InvariantCulture)
            + " km2 against " + truth.ToString("R", CultureInfo.InvariantCulture));

        // the same with the offset: the hull of the points as LocohOffsets moves them
        double[] ox = flat.Select(p => p.x).ToArray(), oy = flat.Select(p => p.y).ToArray();
        int moved = (int)T("LocohOffsets").GetMethod("OffsetRepeated", Any)
            .Invoke(null, new object[] { ox, oy, false, 1.0, 1.0 });
        double truthOffset = HullArea(ox.Zip(oy, (x, y) => (x, y)).ToList()) / 1e6;
        Swept stdOffset = Sweep(flat, utm, "k", 1.0);
        Check("Standard at k = n with the offset: the area of the hull of the points as offset (59 of them moved), which is not the hull of the points as they were",
            moved == 59 && stdOffset.Repeated == 59
            && Math.Abs(stdOffset.A95[last] - truthOffset) <= 1e-9 * truthOffset
            && Math.Abs(truthOffset - truth) > 1e-7 * truth,
            stdOffset.A95[last].ToString("R", CultureInfo.InvariantCulture) + " km2 against "
            + truthOffset.ToString("R", CultureInfo.InvariantCulture) + "; as they were "
            + truth.ToString("R", CultureInfo.InvariantCulture));
    }
}
