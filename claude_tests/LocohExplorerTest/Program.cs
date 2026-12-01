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

// The LoCoH Parameter Explorer's sweep for each individual, from the BUILT
// add-in DLL, outside ArcGIS Pro: how individuals are named and ordered
// (the rules of the LoCoH geoprocessing tools), the table the window
// exports, the chart of one individual, the overview of all of them, and
// the window's own lists and buttons.
//
// The sweeps here are MADE UP (smooth curves with a plateau). The sweep
// itself (hulls, isopleths, the merging for the areas) needs ArcGIS Pro's
// geometry engine and is run by claude_tests/LocohSweepHostTest.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/LocohExplorerTest [-- <folder for pictures of the charts and the window>]

using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static
        | BindingFlags.Public | BindingFlags.NonPublic;
    private static int _passed, _failed;
    private static readonly string NL = Environment.NewLine;
    private static Assembly _asm;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length > 0 ? "  " + detail : ""));
    }

    private static int Main(string[] args)
    {
        string outDir = args.Length > 0 ? args[0] : null;
        var t = new Thread(() =>
        {
            try { Run(outDir); }
            catch (Exception ex) { _failed++; Console.WriteLine("THREW: " + ex); }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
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

    private static object Get(object o, string member)
    {
        Type t = o.GetType();
        FieldInfo f = t.GetField(member, Any);
        return f != null ? f.GetValue(o) : t.GetProperty(member, Any).GetValue(o);
    }

    private static void Set(object o, string field, object value) => o.GetType().GetField(field, Any).SetValue(o, value);

    // ---- made-up sweeps ----------------------------------------------------------------------
    private static double Rise(double t, double at) => 1.0 / (1.0 + Math.Exp(-(t - at) * 14.0));

    /// <summary>A sweep of k for an animal of n points whose 95% range levels off near `area` km2.</summary>
    private static object Sweep(string who, int n, double area, string layer = "Barn_owls (selection)")
    {
        object r = Activator.CreateInstance(T("LocohSweepResult"), true);
        Set(r, "LayerName", layer);
        Set(r, "Individual", who);
        Set(r, "Method", "k");
        Set(r, "N", n);
        int k1 = Math.Max(3, (int)Math.Round(Math.Sqrt(n)));
        Set(r, "HeuristicParam", (double)k1);
        Set(r, "HeuristicLabel", "k\u2081 = \u221An = " + k1);
        var ks = new SortedSet<int> { k1 };
        for (int i = 0; i < 12; i++)
            ks.Add((int)Math.Round(Math.Exp(Math.Log(3) + (Math.Log(n) - Math.Log(3)) * i / 11.0)));
        var steps = (IList)Get(r, "Steps");
        foreach (int k in ks)
        {
            double t = Math.Log(k / 3.0) / Math.Log(n / 3.0);
            double shape = 0.10 + 0.50 * Rise(t, 0.22) + 0.40 * Rise(t, 0.86);     // rise, plateau, rise again
            object s = Activator.CreateInstance(T("LocohSweepStep"), true);
            Set(s, "Param", (double)k);
            Set(s, "AreaKm95", area * shape);
            Set(s, "AreaKm75", area * shape * 0.46);
            Set(s, "AreaKm50", area * shape * 0.17);
            steps.Add(s);
        }
        return r;
    }

    private static IList ListOf(Type t, IEnumerable<object> items)
    {
        var list = (IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(t));
        foreach (object o in items) list.Add(o);
        return list;
    }

    private static void SaveModel(object model, string path)
    {
        var dg = (DrawingGroup)_asm.GetType("WildlifeTools.PolarPlots.PolarPlotWpf", true)
            .GetMethod("Render", Any).Invoke(null, new object[] { model, 1.0, false, false });
        double w = (double)Get(model, "HalfWidthIn") * 2 * 96, h = (double)Get(model, "HalfHeightIn") * 2 * 96;
        const double Scale = 1.25;
        var dv = new DrawingVisual();
        using (DrawingContext dc = dv.RenderOpen())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, w * Scale, h * Scale));
            dc.PushTransform(new ScaleTransform(Scale, Scale));
            dc.DrawDrawing(dg);
            dc.Pop();
        }
        var bmp = new RenderTargetBitmap((int)Math.Ceiling(w * Scale), (int)Math.Ceiling(h * Scale), 96, 96, PixelFormats.Pbgra32);
        bmp.Render(dv);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using (FileStream fs = File.Create(path)) enc.Save(fs);
        Console.WriteLine(path);
    }

    private static void SaveElement(FrameworkElement host, string path)
    {
        for (int pass = 0; pass < 4; pass++)
        {
            host.Measure(new Size(host.Width, host.Height));
            host.Arrange(new Rect(0, 0, host.Width, host.Height));
            host.UpdateLayout();
        }
        var bmp = new RenderTargetBitmap((int)host.ActualWidth, (int)host.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        bmp.Render(host);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using (FileStream fs = File.Create(path)) enc.Save(fs);
        Console.WriteLine(path);
    }

    private static List<object> Elements(object model) => ((IEnumerable)Get(model, "Elements")).Cast<object>().ToList();

    private static List<string> Texts(object model) =>
        Elements(model).Where(e => Get(e, "Kind").ToString() == "Text").Select(e => (string)Get(e, "Text")).ToList();

    private static void Run(string outDir)
    {
        string dll = FindDll();
        if (dll == null || !File.Exists(dll))
        {
            Check("the built add-in DLL is there", false, dll ?? "");
            return;
        }
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        _asm = Assembly.LoadFrom(dll);
        if (outDir != null) Directory.CreateDirectory(outDir);

        // ---- naming and ordering the individuals: the rules of locoh.py ------------------------
        Type ind = T("LocohIndividuals");
        string Label(object v) => (string)ind.GetMethod("Label", Any).Invoke(null, new[] { v });
        int Names(string a, string b) => (int)ind.GetMethod("CompareNames", Any).Invoke(null, new object[] { a, b });
        Check("spaces around a name do not make another individual", Label(" Pad ") == "Pad" && Label("Pad") == "Pad");
        Check("null, blank text and a value that is no number name no individual",
            Label(null) == null && Label("   ") == null && Label(DBNull.Value) == null && Label(double.NaN) == null);
        Check("a whole number names itself, in a decimal field too",
            Label(7) == "7" && Label((short)7) == "7" && Label(7.0) == "7" && Label(7.0f) == "7" && Label(9000000002L) == "9000000002");
        Check("a decimal number keeps its decimals", Label(2.5) == "2.5", Label(2.5));
        var names = new List<string> { "Tiny", "Pad", "Owl_10", "Owl_2", "Line", "Few", "owl_2" };
        names.Sort(Names);
        Check("names are ordered without regard to case, digits read as numbers, as the tools order them",
            string.Join(",", names) == "Few,Line,Owl_2,owl_2,Owl_10,Pad,Tiny", string.Join(",", names));
        int Order(string la, double? na, string lb, double? nb) =>
            (int)ind.GetMethod("Compare", Any).Invoke(null, new object[] { la, na, lb, nb });
        Check("the individuals of a numeric field are ordered by value", Order("10", 10, "9", 9) > 0 && Order("2", 2, "10", 10) < 0);

        // ---- made-up sweeps of eight animals ----------------------------------------------------
        Type res = T("LocohSweepResult");
        var owls = new List<object>
        {
            Sweep("Amc10", 1195, 6.4), Sweep("Bos1", 2619, 58.0), Sweep("Ghc4", 596, 2.1), Sweep("Huh6", 2671, 23.0),
            Sweep("Osr1_18", 25, 0.35), Sweep("Roy2", 1574, 11.5), Sweep("Str5_16", 374, 0.9), Sweep("Vas3", 291, 3.2),
        };
        IList all = ListOf(res, owls);
        Type chart = T("LocohSweepChart");
        object One(object r) => chart.GetMethod("Build", Any).Invoke(null, new object[] { r, 9.6, 4.6, null });
        object Overview(int level, string who) =>
            chart.GetMethod("BuildOverview", Any).Invoke(null, new object[] { all, level, who, 9.6, 4.6, null });

        object single = One(owls[0]);
        Check("the chart of one individual names it under the title",
            Texts(single).Any(t => t.Contains("Barn_owls (selection) \u2014 Amc10") && t.Contains("n = 1,195 points")),
            string.Join(" | ", Texts(single).Take(8)));
        object whole = One(Sweep(null, 800, 5.0, "Owl_6_Points"));
        Check("the chart of a whole layer reads as it did",
            Texts(whole).Any(t => t == "Owl_6_Points   (n = 800 points)"), string.Join(" | ", Texts(whole).Where(t => t.Contains("n ="))));

        object over = Overview(95, "Huh6");
        var lines = Elements(over).Where(e => Get(e, "Kind").ToString() == "Polyline").ToList();
        int heavy = lines.Count(e => Math.Abs((double)Get(e, "StrokeWidthPt") - 2.4) < 1e-9);
        int thin = lines.Count(e => Math.Abs((double)Get(e, "StrokeWidthPt") - 0.9) < 1e-9);
        Check("the overview draws one heavy line and a thin one for each of the others", heavy == 1 && thin == 7,
            heavy + " heavy, " + thin + " thin");
        Check("the overview says which isopleth, which individual is highlighted, and that its axes are logarithmic",
            Texts(over).Any(t => t.Contains("the 95% isopleth of each individual"))
            && Texts(over).Any(t => t.Contains("8 individuals; highlighted: Huh6, n = 2,671 points"))
            && Texts(over).Count(t => t.Contains("logarithmic scale")) == 2, string.Join(" | ", Texts(over).Take(3)));
        Check("the overview marks the highlighted individual's own starting value",
            Texts(over).Any(t => t.StartsWith("Huh6: k\u2081")));
        Check("the overview's legend counts the others", Texts(over).Any(t => t == "the other 7 individuals")
            && Texts(over).Any(t => t == "each one's own starting value"));
        object over50 = Overview(50, "nobody of that name");
        Check("with no individual picked, the overview highlights the first",
            Texts(over50).Any(t => t.Contains("highlighted: Amc10")) && Texts(over50).Any(t => t.Contains("the 50% isopleth")));
        IList none = ListOf(res, new object[0]);
        object empty = chart.GetMethod("BuildOverview", Any).Invoke(null, new object[] { none, 75, null, 9.6, 4.6, null });
        Check("an overview with nothing to draw says so", Texts(empty).Any(t => t.StartsWith("No individual's cumulative isopleths reached 75%")));

        var ticks = (List<double>)chart.GetMethod("LogTicks", Any).Invoke(null, new object[] { Math.Log10(2.8), Math.Log10(2800), 8 });
        Check("a logarithmic axis over three powers of ten is marked at round values, in order",
            ticks.Count >= 3 && ticks.Count <= 8 && ticks.SequenceEqual(ticks.OrderBy(v => v))
            && ticks.All(v => v >= 2.8 && v <= 2800) && ticks.Contains(10) && ticks.Contains(100) && ticks.Contains(1000),
            string.Join(", ", ticks));
        var narrow = (List<double>)chart.GetMethod("LogTicks", Any).Invoke(null, new object[] { Math.Log10(31), Math.Log10(64), 6 });
        Check("a logarithmic axis within one power of ten still gets three marks or more",
            narrow.Count >= 3 && narrow.All(v => v >= 31 && v <= 64.0001), string.Join(", ", narrow));
        if (outDir != null)
        {
            SaveModel(single, Path.Combine(outDir, "chart_one_individual.png"));
            SaveModel(over, Path.Combine(outDir, "chart_all_individuals_95.png"));
        }

        // ---- the sweep values: where each method's sweep runs, and its starting value ------------
        // (the values come from the add-in; the areas drawn from them below are made up)
        Type eng = T("LocohSweepEngine");
        double[] Values(string method, int n, double maxPair, double maxNN, int steps, out double start)
        {
            var a = new object[] { method, n, maxPair, maxNN, steps, 0.0 };
            var v = (double[])eng.GetMethod("SweepValues", Any).Invoke(null, a);
            start = (double)a[5];
            return v;
        }
        bool Near(double a, double b) => Math.Abs(a - b) <= 1e-9 * Math.Max(Math.Abs(a), Math.Abs(b));
        string Show(double[] v) => string.Join(", ", v.Select(x => x.ToString("0.###", CultureInfo.InvariantCulture)));
        // the spacing the engine has always used, written out again here
        double[] Spaced(double lo, double hi, int steps, double include)
        {
            var vals = new SortedSet<double>();
            double llo = Math.Log(lo), lhi = Math.Log(hi);
            for (int i = 0; i < steps; i++) vals.Add(Math.Exp(llo + (lhi - llo) * i / (steps - 1.0)));
            if (include >= lo && include <= hi) vals.Add(include);
            return vals.ToArray();
        }
        const double A1 = 5210.0, NN = 320.0;       // greatest distance between two points; greatest nearest-neighbor distance
        const int Points = 1067;

        double[] av = Values("a", Points, A1, NN, 12, out double aStart);
        Check("the Adaptive sweep's starting value is the greatest distance between two points, and is one of the sweep values",
            aStart == A1 && av.Contains(A1), Show(av));
        Check("the Adaptive sweep runs from 2 percent of that distance to twice it",
            Near(av.First(), 0.02 * A1) && Near(av.Last(), 2.0 * A1), Show(av));
        Check("with the 12 steps the window starts with, 10 Adaptive sweep values are below the starting value and 2 above it",
            av.Length == 13 && av.Count(v => v < A1) == 10 && av.Count(v => v > A1) == 2, Show(av));
        Check("the other 12 Adaptive sweep values are evenly spaced on a logarithmic scale between those two ends",
            av.Where(v => v != A1).SequenceEqual(Spaced(0.02 * A1, 2.0 * A1, 12, -1.0)));

        double[] rv = Values("r", Points, A1, NN, 12, out double rStart);
        Check("the Fixed Sphere sweep is as it was: from a quarter of r1 to 8 times r1, r1 half the greatest nearest-neighbor distance",
            rStart == NN / 2.0 && rv.SequenceEqual(Spaced(NN / 8.0, NN * 4.0, 12, NN / 2.0)), Show(rv));
        double[] rCapped = Values("r", Points, 1000.0, NN, 12, out _);
        Check("the Fixed Sphere sweep still stops at half the greatest distance between two points",
            Near(rCapped.Last(), 500.0) && rCapped.Contains(NN / 2.0), Show(rCapped));
        double[] kv = Values("k", Points, A1, NN, 12, out double kStart);
        var kWant = new SortedSet<int> { 33 };
        for (int i = 0; i < 12; i++)
            kWant.Add((int)Math.Round(Math.Exp(Math.Log(3) + (Math.Log(Points) - Math.Log(3)) * i / 11.0)));
        Check("the Standard sweep is as it was: whole numbers from 3 to the number of points, starting value its square root",
            kStart == 33.0 && kv.First() == 3.0 && kv.Last() == Points && kv.SequenceEqual(kWant.Select(k => (double)k)), Show(kv));

        string faulty = "";
        for (int steps = 4; steps <= 40; steps++)
            foreach (string method in new[] { "k", "a", "r" })
            {
                double[] v = Values(method, Points, A1, NN, steps, out double start);
                bool ok = v.Contains(start) && v.Zip(v.Skip(1), (p, q) => q > p && !Near(p, q)).All(b => b);
                if (method == "a") ok = ok && v.First() < start && v.Last() > start;
                if (!ok) faulty += method + " with " + steps + " steps; ";
            }
        Check("for every number of steps (4 to 40) the sweep values rise, none is swept twice, and the starting value is one of them; "
            + "the Adaptive sweep always has values on both sides of it", faulty.Length == 0, faulty);
        double[] r6 = Values("r", Points, A1, NN, 6, out _);
        Check("a step that lands on the starting value is that value, not a second one beside it (Fixed Sphere, 6 steps)",
            r6.Length == 6 && r6.Contains(NN / 2.0), Show(r6));

        // an Adaptive chart: the dashed line is inside the chart, with points of the curves on both sides
        object adaptive = Activator.CreateInstance(res, true);
        Set(adaptive, "LayerName", "Owl_6_Points");
        Set(adaptive, "Method", "a");
        Set(adaptive, "N", Points);
        Set(adaptive, "HeuristicParam", A1);
        Set(adaptive, "HeuristicLabel", "a₁ = max pairwise = 5210 m");
        var aSteps = (IList)Get(adaptive, "Steps");
        foreach (double v in av)
        {
            double shape = 1.0 - Math.Exp(-v / 3000.0);                       // made up
            object s = Activator.CreateInstance(T("LocohSweepStep"), true);
            Set(s, "Param", v);
            Set(s, "AreaKm95", 6.0 * shape);
            Set(s, "AreaKm75", 2.8 * shape);
            Set(s, "AreaKm50", 1.0 * shape);
            aSteps.Add(s);
        }
        object aChart = One(adaptive);
        double X(object pt) => (double)Get(pt, "X");
        var dashed = Elements(aChart).Where(e => Get(e, "Kind").ToString() == "Line" && Get(e, "Dash").ToString() == "Dash").ToList();
        double lineX = dashed.Count == 1 ? X(((IEnumerable)Get(dashed[0], "Points")).Cast<object>().First()) : double.NaN;
        var curveXs = Elements(aChart).Where(e => Get(e, "Kind").ToString() == "Polyline"
                && Math.Abs((double)Get(e, "StrokeWidthPt") - 1.8) < 1e-9)
            .Select(e => ((IEnumerable)Get(e, "Points")).Cast<object>().Select(X).ToList()).ToList();
        Check("the Adaptive chart's dashed line has 10 points of each curve to its left and 2 to its right",
            dashed.Count == 1 && curveXs.Count == 3
            && curveXs.All(xs => xs.Count == 13 && xs.Count(x => x < lineX - 1e-6) == 10 && xs.Count(x => x > lineX + 1e-6) == 2),
            "line at " + lineX.ToString("0.###", CultureInfo.InvariantCulture));
        object aLabel = Elements(aChart).FirstOrDefault(e => Get(e, "Kind").ToString() == "Text" && ((string)Get(e, "Text")).StartsWith("a₁"));
        Check("the starting value's words are to the right of the dashed line, inside the chart",
            aLabel != null && Get(aLabel, "Anchor").ToString() == "Start" && X(Get(aLabel, "Center")) > lineX
            && X(Get(aLabel, "Center")) < curveXs[0].Max());
        if (outDir != null) SaveModel(aChart, Path.Combine(outDir, "chart_adaptive.png"));

        // ---- the set: its summary and its table --------------------------------------------------
        Type setType = T("LocohSweepSet");
        object set = Activator.CreateInstance(setType, true);
        Set(set, "LayerName", "Barn_owls (selection)");
        Set(set, "Method", "k");
        Set(set, "FieldName", "individual_local_identifier");
        Set(set, "UsedSelection", true);
        Set(set, "IndividualsFound", 10);
        Set(set, "WithoutId", 17L);
        var leftOut = (IList)Get(set, "LeftOut");
        foreach (var (who, n, why) in new[] { ("Tiny", 4, "a sweep needs at least 5 points"), ("Line", 9, "The points all coincide -- no sweep is possible.") })
        {
            object x = Activator.CreateInstance(T("LocohLeftOut"), true);
            Set(x, "Label", who);
            Set(x, "N", n);
            Set(x, "Reason", why);
            leftOut.Add(x);
        }
        string summary = (string)setType.GetMethod("Summary", Any).Invoke(set, new object[] { all, false });
        string wantSummary = "Swept k for 8 of 10 individuals (" + (1195 + 2619 + 596 + 2671 + 25 + 1574 + 374 + 291).ToString("N0")
            + " selected points).  Left out: \"Tiny\" (4 points): a sweep needs at least 5 points; "
            + "\"Line\" (9 points): The points all coincide -- no sweep is possible..  "
            + "17 points have no value in the field and were left out.";
        Check("the line under the chart counts the individuals, names those left out and why, and the points with no ID",
            summary == wantSummary, summary);
        string cancelled = (string)setType.GetMethod("Summary", Any).Invoke(set, new object[] { ListOf(res, owls.Take(3)), true });
        Check("after a cancel it says how many were finished", cancelled.StartsWith("Sweep canceled after 3 of 10 individuals ("), cancelled);

        Type csv = T("LocohSweepCsv");
        object a = Sweep("Owl, the \"first\"", 9, 1.0), b = Sweep("B", 16, 2.0);
        foreach (object r in new[] { a, b })
        {
            var st = (IList)Get(r, "Steps");
            while (st.Count > 2) st.RemoveAt(st.Count - 1);
        }
        object small = Activator.CreateInstance(setType, true);
        Set(small, "LayerName", "pts");
        Set(small, "Method", "k");
        Set(small, "FieldName", "Animal");
        Set(small, "IndividualsFound", 2);
        string text = (string)csv.GetMethod("ForSet", Any).Invoke(null, new object[] { small, ListOf(res, new[] { a, b }) });
        string[] rows = text.Split(new[] { NL }, StringSplitOptions.RemoveEmptyEntries);
        Check("the table of a run for each individual: a header, then a row for every individual and value",
            rows.Length == 8
            && rows[0] == "# LoCoH leveling-off sweep -- Standard (k), one sweep for each individual"
            && rows[1] == "# Layer: pts; Individual ID field: Animal; 2 of 2 individuals swept; 25 points"
            && rows[2].StartsWith("# Heuristic = the individual's own starting value (k1")
            && rows[3] == "Individual,N,Heuristic,Parameter,Area50_km2,Area75_km2,Area95_km2"
            && rows[4].StartsWith("\"Owl, the \"\"first\"\"\",9,3,3,") && rows[6].StartsWith("B,16,4,3,"),
            string.Join(" / ", rows));
        string oneText = (string)csv.GetMethod("ForOne", Any).Invoke(null, new[] { b });
        var bSteps = ((IEnumerable)Get(b, "Steps")).Cast<object>().ToList();
        string wantOne = "# LoCoH leveling-off sweep -- Standard (k)" + NL
            + "# Layer: Barn_owls (selection); n = 16; heuristic: k\u2081 = \u221An = 4" + NL
            + "Parameter,Area50_km2,Area75_km2,Area95_km2" + NL
            + string.Concat(bSteps.Select(s => string.Format(CultureInfo.InvariantCulture,
                "{0:0.######},{1:0.######},{2:0.######},{3:0.######}", Get(s, "Param"), Get(s, "AreaKm50"), Get(s, "AreaKm75"), Get(s, "AreaKm95")) + NL));
        Check("the table of a whole layer is written exactly as it was", oneText == wantOne, oneText.Replace(NL, " / "));

        // ---- the window ----------------------------------------------------------------------------
        Type winType = T("LocohParameterWindow");
        var win = (Window)Activator.CreateInstance(winType);
        var fields = (ComboBox)win.FindName("cboIdField");
        var picker = (ComboBox)win.FindName("cboIndividual");
        var kind = (ComboBox)win.FindName("cboChart");
        var panel = (FrameworkElement)win.FindName("pnlIndividuals");
        Check("the window opens with no ID field chosen and no individuals shown",
            fields.Items.Count == 1 && fields.SelectedItem.ToString() == "(none: one animal)"
            && panel.Visibility == Visibility.Collapsed && kind.Items.Count == 4 && kind.SelectedIndex == 0);
        var content = (FrameworkElement)win.Content;
        win.Content = null;
        var host = new Border { Background = Brushes.White, Child = content, Width = 1020, Height = 600 };
        SaveElementQuiet(host);

        winType.GetMethod("BeginIndividuals", Any).Invoke(win, new[] { set });
        Check("a run for each individual shows the individual list and the chart choice", panel.Visibility == Visibility.Visible);
        foreach (object r in owls) winType.GetMethod("AddIndividual", Any).Invoke(win, new[] { r });
        Check("each finished individual joins the list with its number of points, and the first is shown",
            picker.Items.Count == 8 && picker.SelectedIndex == 0 && picker.Items[0].ToString() == "Amc10  (" + 1195.ToString("N0") + " points)"
            && ReferenceEquals(Get(win, "_result"), owls[0]) && Get(win, "_model") != null, picker.Items[0].ToString());
        winType.GetMethod("StepIndividual", Any).Invoke(win, new object[] { -1 });
        Check("the arrow back from the first individual goes to the last",
            picker.SelectedIndex == 7 && ReferenceEquals(Get(win, "_result"), owls[7]));
        winType.GetMethod("StepIndividual", Any).Invoke(win, new object[] { 1 });
        winType.GetMethod("StepIndividual", Any).Invoke(win, new object[] { 1 });
        Check("the arrow forward goes on from the last to the first, and then the second", picker.SelectedIndex == 1);
        Check("the chart is of the individual picked",
            Texts(Get(win, "_model")).Any(t => t.Contains("\u2014 Bos1") && t.Contains("n = 2,619 points")));
        if (outDir != null) SaveElement(host, Path.Combine(outDir, "window_one_individual.png"));
        kind.SelectedIndex = 3;
        Check("choosing All individuals draws the overview, with the picked individual highlighted",
            Texts(Get(win, "_model")).Any(t => t.Contains("the 95% isopleth of each individual"))
            && Texts(Get(win, "_model")).Any(t => t.Contains("highlighted: Bos1")));
        winType.GetMethod("StepIndividual", Any).Invoke(win, new object[] { 2 });
        Check("stepping to another individual moves the highlight", Texts(Get(win, "_model")).Any(t => t.Contains("highlighted: Huh6")));
        if (outDir != null) SaveElement(host, Path.Combine(outDir, "window_all_individuals.png"));
        Check("file names say what is on the chart",
            (string)winType.GetMethod("SafeName", Any).Invoke(win, new object[] { false }) == "Barn_owls_(selection)_all_individuals_95"
            && (string)winType.GetMethod("SafeName", Any).Invoke(win, new object[] { true }) == "Barn_owls_(selection)_all_individuals");
        kind.SelectedIndex = 0;
        Check("back on This individual the file name carries the individual",
            (string)winType.GetMethod("SafeName", Any).Invoke(win, new object[] { false }) == "Barn_owls_(selection)_Huh6");
        winType.GetMethod("NoIndividuals", Any).Invoke(win, null);
        Check("a run of the whole layer hides the individual list again",
            panel.Visibility == Visibility.Collapsed && picker.Items.Count == 0);

        // ---- points at the same location: the arithmetic of the LoCoH tools ----
        // (Jeff Jenness, 30 November 2026: the shift is the same shift the
        // points get in the tools.) THE SAME TABLE is in
        // claude_tests/locoh_multiples_test.py, where locoh.offset_of must give
        // these values exactly. Here they may differ in the last digits of a
        // cosine: far less than a millionth of a millimeter.
        Type offType = T("LocohOffsets");
        MethodInfo mix64 = offType.GetMethod("Mix64", Any);
        Check("the stirring of 64 bits is the tools' own",
            (ulong)mix64.Invoke(null, new object[] { 0UL }) == 0xe220a8397b1dcdafUL
            && (ulong)mix64.Invoke(null, new object[] { 1UL }) == 0x910a2dec89025cc1UL
            && (ulong)mix64.Invoke(null, new object[] { ulong.MaxValue }) == 0xe4d971771b652c20UL);
        MethodInfo offsetOf = offType.GetMethod("OffsetOf", Any);
        var offsetTable = new (double x, double y, long number, int attempt, bool geo, double mpu, double max, double tx, double ty)[]
        {
            (-122.224383, 38.219367, 1, 0, true, 1.0, 1.0, -122.22438111138652, 38.2193703449568),
            (-122.224383, 38.219367, 2, 0, true, 1.0, 1.0, -122.22438301633788, 38.21937463630967),
            (-122.224383, 38.219367, 0, 1, true, 1.0, 2.5, -122.22438772933437, 38.21934652422939),
            (405000.0, 4005000.0, 1, 0, false, 1.0, 1.0, 404999.97269059875, 4005000.8944090423),
            (405000.0, 4005000.0, 37, 0, false, 0.3048, 3.0, 405005.4993049077, 4005004.1380627677),
            (0.0, -0.0, 0, 3, false, 1.0, 1.0, 0.2038132431874577, -0.26427902220462823),
        };
        bool NearSpot(double a, double b) => Math.Abs(a - b) <= 5e-15 * Math.Max(1.0, Math.Abs(b));
        int sameSpots = 0;
        string worstSpot = "";
        foreach (var c in offsetTable)
        {
            var gotSpot = ((double X, double Y))offsetOf.Invoke(null,
                new object[] { c.x, c.y, c.number, c.attempt, c.geo, c.mpu, c.max });
            if (NearSpot(gotSpot.X, c.tx) && NearSpot(gotSpot.Y, c.ty)) sameSpots++;
            else worstSpot = gotSpot.X.ToString("R") + ", " + gotSpot.Y.ToString("R") + " against " + c.tx.ToString("R") + ", " + c.ty.ToString("R");
        }
        Check("a point is offset to the spot the LoCoH tools offset it to (six cases, degrees and meters and feet)",
            sameSpots == offsetTable.Length, worstSpot);

        // a place recorded five times among four other points
        double[] PlaceX() => new[] { 10.0, 500.0, 500.0, 20.0, 500.0, 30.0, 500.0, 40.0, 500.0 };
        double[] PlaceY() => new[] { 10.0, 700.0, 700.0, 20.0, 700.0, 30.0, 700.0, 40.0, 700.0 };
        double[] ofx = PlaceX(), ofy = PlaceY();
        int nMoved = (int)offType.GetMethod("OffsetRepeated", Any).Invoke(null, new object[] { ofx, ofy, false, 1.0, 2.0 });
        var went = Enumerable.Range(0, ofx.Length).Select(i => Math.Sqrt(Math.Pow(ofx[i] - PlaceX()[i], 2) + Math.Pow(ofy[i] - PlaceY()[i], 2))).ToArray();
        Check("of five points at one place four are offset, the first stays, and no other point moves",
            nMoved == 4 && went[1] == 0 && new[] { 0, 3, 5, 7 }.All(i => went[i] == 0)
            && new[] { 2, 4, 6, 8 }.All(i => went[i] > 0 && went[i] <= 2.0),
            string.Join(", ", went.Select(f => f.ToString("0.###"))));
        // the same points read in another order end up at the same spots
        int[] shuffled = { 8, 3, 6, 0, 1, 7, 4, 2, 5 };
        double[] ofx2 = shuffled.Select(i => PlaceX()[i]).ToArray(), ofy2 = shuffled.Select(i => PlaceY()[i]).ToArray();
        offType.GetMethod("OffsetRepeated", Any).Invoke(null, new object[] { ofx2, ofy2, false, 1.0, 2.0 });
        var theSpots = new HashSet<(double, double)>(ofx.Zip(ofy, (a, b) => (a, b)));
        Check("read in another order, the same points end up at the same spots",
            theSpots.SetEquals(ofx2.Zip(ofy2, (a, b) => (a, b))));
        // the points of a hull that is a line
        double[] lnx = PlaceX(), lny = PlaceY();
        var movedIdx = (List<int>)offType.GetMethod("OffsetInALine", Any).Invoke(null,
            new object[] { PlaceX(), PlaceY(), lnx, lny, new List<int[]> { new[] { 0, 3, 5 }, new[] { 3, 5, 7 } }, false, 1.0, 2.0, 1 });
        Check("the points of hulls that are lines are offset once each, no farther than the distance",
            movedIdx.SequenceEqual(new[] { 0, 3, 5, 7 })
            && movedIdx.All(i => { double d = Math.Sqrt(Math.Pow(lnx[i] - PlaceX()[i], 2) + Math.Pow(lny[i] - PlaceY()[i], 2)); return d > 0 && d <= 2.0; })
            && lnx[1] == 500.0, string.Join(",", movedIdx));
        var againIdx = (List<int>)offType.GetMethod("OffsetInALine", Any).Invoke(null,
            new object[] { PlaceX(), PlaceY(), lnx, lny, new List<int[]> { new[] { 0, 3, 5 } }, false, 1.0, 2.0, 2 });
        Check("a point that was already offset is not moved a second time", againIdx.Count == 0);

        // what a sweep with the offset says of itself
        object offSwept = Sweep(null, 1067, 7.0, "Tyto_furcata_points (selection)");
        Set(offSwept, "OffsetMeters", 1.0);
        Set(offSwept, "OffsetRepeated", 540);
        Check("the chart of a sweep with the offset says so under its title",
            Texts(One(offSwept)).Any(t => t == "Tyto_furcata_points (selection)   (n = 1,067 points; repeated points offset up to 1 m)"),
            string.Join(" | ", Texts(One(offSwept)).Where(t => t.Contains("n ="))));
        string offsetCsv = (string)T("LocohSweepCsv").GetMethod("ForOne", Any).Invoke(null, new[] { offSwept });
        Check("its table says how many points were offset and by how much",
            offsetCsv.Contains("# Points at the same location: Repeated points were offset by up to 1 m (540 in all)."), offsetCsv.Split('\n')[2]);
        Check("its status sentence counts them", (string)Get(offSwept, "OffsetSentence") == "540 repeated points were offset by up to 1 m.",
            (string)Get(offSwept, "OffsetSentence"));
        Set(offSwept, "OffsetInLine", 3);
        Check("and the points whose hull was a line", ((string)Get(offSwept, "OffsetSentence")).EndsWith("1 m, and 3 more whose hull was a line."),
            (string)Get(offSwept, "OffsetSentence"));
        // ---- the plain-number helpers that keep the calls to ArcGIS few ----
        // (Jeff, 30 November 2026: the Explorer ran very slowly on four owls
        // with the offset.) A hull is built from the points that can be its
        // corners, and a point's place in a hull is worked out from the hull's
        // corners; both must agree with the geometry they stand in for.
        Type engine = T("LocohSweepEngine");
        MethodInfo cornersOf = engine.GetMethod("HullCandidates", Any);
        MethodInfo inConvex = engine.GetMethod("InConvex", Any);
        var dice = new Random(20261130);
        int wrongSets = 0, handedOn = 0, inAll = 0;
        for (int trial = 0; trial < 200; trial++)
        {
            int count = 4 + dice.Next(400);
            var hx = new double[count];
            var hy = new double[count];
            for (int i = 0; i < count; i++)
            {
                hx[i] = (dice.NextDouble() - 0.5) * (trial % 2 == 0 ? 2000 : 6);
                hy[i] = (dice.NextDouble() - 0.5) * (trial % 2 == 0 ? 2000 : 6);
                if (trial % 3 == 0) { hx[i] = Math.Round(hx[i] * 2) / 2; hy[i] = Math.Round(hy[i] * 2) / 2; }   // in steps, as GPS fixes are
                if (i > 3 && dice.Next(5) == 0) { hx[i] = hx[i - 2]; hy[i] = hy[i - 2]; }                         // repeated places
            }
            var c = (int[])cornersOf.Invoke(null, new object[] { Enumerable.Range(0, count).ToArray(), hx, hy });
            inAll += count;
            handedOn += c.Length;
            bool good = c.Length >= 1 && c.Distinct().Count() == c.Length;
            if (good && c.Length >= 3)
            {
                double[] ringX = c.Select(i => hx[i]).ToArray(), ringY = c.Select(i => hy[i]).ToArray();
                for (int i = 0; good && i < count; i++)
                    good = (bool)inConvex.Invoke(null, new object[] { ringX, ringY, hx[i], hy[i], 1e-7 });
            }
            if (!good) wrongSets++;
        }
        Check("the corners found for 200 sets of points hold every point of the set", wrongSets == 0,
            wrongSets + " sets wrong; " + inAll.ToString("N0") + " points, " + handedOn.ToString("N0") + " handed on as corners");
        double[] rowX = { 0, 1, 2, 3, 4, 5 }, rowY = { 0, 2, 4, 6, 8, 10 };
        var ends = (int[])cornersOf.Invoke(null, new object[] { new[] { 3, 0, 5, 1, 4, 2 }, rowX, rowY });
        Check("points in one line are handed on as the two ends, so that ArcGIS still finds no hull there",
            ends.Length == 2 && ends.Contains(0) && ends.Contains(5), string.Join(",", ends));
        double[] sqX = { 0, 10, 10, 0 }, sqY = { 0, 0, 10, 10 };
        bool told = true;
        foreach (var (qx, qy, want) in new[] { (5.0, 5.0, true), (10.0, 4.0, true), (10.0005, 4.0, true), (10.002, 4.0, false), (-0.5, 5.0, false) })
            told &= (bool)inConvex.Invoke(null, new object[] { sqX, sqY, qx, qy, 0.001 }) == want
                 && (bool)inConvex.Invoke(null, new object[] { sqX.Reverse().ToArray(), sqY.Reverse().ToArray(), qx, qy, 0.001 }) == want;
        Check("a point inside a hull, on its edge, within the tolerance of it and outside it are told apart", told);
        // A hull that lies inside ONE hull already in the union is left out of
        // the merge (Jeff, 30 November 2026: merging the hulls was nearly all
        // the time of a sweep). The test must never say "inside" of a hull
        // that reaches outside.
        MethodInfo insideOne = engine.GetMethod("InsideOne", Any);
        var holders = (IList)Activator.CreateInstance(insideOne.GetParameters()[0].ParameterType);
        void Hold(double[] hxs, double[] hys) =>
            holders.Add(Activator.CreateInstance(holders.GetType().GetGenericArguments()[0],
                hxs, hys, hxs.Min(), hxs.Max(), hys.Min(), hys.Max()));
        bool Inside(double[] rxs, double[] rys) => (bool)insideOne.Invoke(null,
            new object[] { holders, rxs, rys, rxs.Min(), rxs.Max(), rys.Min(), rys.Max() });
        Hold(new double[] { 0, 10, 10, 0 }, new double[] { 0, 0, 10, 10 });          // a square
        Hold(new double[] { 10, 20, 20, 10 }, new double[] { 0, 0, 10, 10 });        // the square beside it
        Check("a hull inside a hull of the union, one that shares its corners and edges, and the same hull again are inside",
            Inside(new double[] { 2, 8, 5 }, new double[] { 2, 2, 8 })
            && Inside(new double[] { 0, 10, 10 }, new double[] { 0, 0, 10 })
            && Inside(new double[] { 0, 10, 10, 0 }, new double[] { 0, 0, 10, 10 })
            && Inside(new double[] { 0, 0, 10, 10 }, new double[] { 0, 10, 10, 0 }));
        Check("a hull that reaches outside by a hair, and one covered by two hulls together but by neither alone, are not",
            !Inside(new double[] { 2, 8, 5 }, new double[] { 2, 2, 10.0000001 })
            && !Inside(new double[] { 2, 8, 5 }, new double[] { -0.0000001, 2, 8 })
            && !Inside(new double[] { 5, 15, 15, 5 }, new double[] { 2, 2, 8, 8 }));
        Check("the hulls are merged a lot at a time, and those inside another are left out",
            (int)engine.GetField("MergeLot", Any).GetValue(null) == 16
            && (bool)engine.GetField("LeaveOutHullsInside", Any).GetValue(null));

        object timed = Sweep(null, 800, 5.0, "Owl_6_Points");
        Set(timed, "SecondsHulls", 41.23);
        Set(timed, "SecondsAreas", 12.4);
        Check("the table of a sweep says how long its parts took",
            ((string)T("LocohSweepCsv").GetMethod("ForOne", Any).Invoke(null, new[] { timed }))
                .Contains("# Seconds: building the hulls 41.2, finding the isopleths 0.0, merging them for the areas 12.4"));

        Check("a sweep of the points as they are says nothing of offsets",
            (string)Get(Sweep(null, 800, 5.0, "Owl_6_Points"), "OffsetSentence") == ""
            && !((string)T("LocohSweepCsv").GetMethod("ForOne", Any).Invoke(null, new[] { Sweep(null, 800, 5.0, "Owl_6_Points") })).Contains("same location"));
    }

    private static void SaveElementQuiet(FrameworkElement host)
    {
        for (int pass = 0; pass < 4; pass++)
        {
            host.Measure(new Size(host.Width, host.Height));
            host.Arrange(new Rect(0, 0, host.Width, host.Height));
            host.UpdateLayout();
        }
    }
}
