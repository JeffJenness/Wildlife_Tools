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

// The Copy Python button in every window of the add-in that runs a
// geoprocessing tool itself (Jeff Jenness, 24 and 27 December 2026): a small
// button beside the window's run button that copies the Python command of
// the run and runs nothing.
//
// Two things are checked, both from the BUILT add-in DLL, without ArcGIS Pro:
//   1. Each window is made (never shown) and its button is looked at: it is
//      there with its mark and tooltip, it stands right after the run button,
//      it is greyed out exactly when the run button is, and it is on the run
//      button's row inside a window of 900 by 620.
//   2. The command of each tool, for a request made up here, is read back by
//      Python (read_commands.py: parsed only, never run): three statements,
//      the right tool, every value text under the tool's own parameter name.
//      ArcGIS Pro's own conversion of a value to text cannot be called
//      outside ArcGIS Pro, so a plain one stands in for it here
//      (PythonCommand.ValueTexts): text as it is, a whole number in digits,
//      nothing for no value. The requests hold no other kind of value.
//
// Nothing is run, nothing is asked of a data provider and nobody is signed
// in. The clipboard of the person at the computer is left as it is. The fire
// window's settings file, which holds an email address, is a made-up one in
// a temporary folder (BurnSettings.FolderOverride). The GBIF and Movebank
// panels look, when they are made, whether a sign-in is kept in Windows
// Credential Manager; this test neither prints nor draws that line (its
// pictures are of the row of buttons only).
//
// Not covered here: the ERA5 window (claude_tests/Era5WindowTest), the Unit
// Converter's command (its table is a layer of a map), and the Bottleneck
// and Repeating Shapes windows where they cannot be made outside ArcGIS Pro
// (the test says so when that is the case).
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/CopyPythonButtonsTest -- [folder for pictures of the button rows]

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

namespace CopyPythonButtonsTest;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const string ProPython = @"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe";
    private const BindingFlags Any = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;
    private static int _passed, _failed, _notes;

    // type, run button, Copy Python button, may need ArcGIS Pro to be made
    private static readonly (string Type, string Run, string Copy, bool NeedsPro)[] Windows =
    {
        ("WildlifeTools.OnlineData.BurnSeverity.BurnPanel", "GetButton", "CopyPythonButton", false),
        ("WildlifeTools.OnlineData.Gbif.GbifPanel", "GetButton", "CopyPythonButton", false),
        ("WildlifeTools.OnlineData.INaturalist.INatPanel", "GetButton", "CopyPythonButton", false),
        ("WildlifeTools.OnlineData.Movebank.MovebankPanel", "GetButton", "CopyPythonButton", false),
        ("WildlifeTools.OnlineData.Stations.StationsPanel", "GetButton", "CopyPythonButton", false),
        ("WildlifeTools.UnitConverter.UnitConverterPanel", "btnConvertField", "btnCopyPython", false),
        ("WildlifeTools.CropPlots.PlotDesignerPanel", "btnCreate", "btnCopyPython", false),
        ("WildlifeTools.CropPlots.ArrayAlongAxesPanel", "btnCreate", "btnCopyPython", false),
        ("WildlifeTools.Corridor.BottleneckWindow", "btnRun", "btnCopyPython", true),
        ("WildlifeTools.Geometric.RepeatingShapesWindow", "btnRun", "btnCopyPython", true),
    };

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (string.IsNullOrEmpty(detail) || ok ? "" : "  [" + detail + "]"));
    }

    private static void Note(string text)
    {
        _notes++;
        Console.WriteLine("NOTE " + text);
    }

    [STAThread]
    private static int Main(string[] args)
    {
        int rc = 1;
        var t = new Thread(() =>
        {
            try { rc = Run(args.Length > 0 ? args[0] : null); }
            catch (Exception ex) { Console.WriteLine("THREW " + ex); }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        return rc;
    }

    private static string FindDll()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        return dir == null ? null : Path.Combine(dir.FullName, "WildlifeTools", "bin", "Release", "net10.0-windows", "WildlifeTools.dll");
    }

    private static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() => frame.Continue = false));
        Dispatcher.PushFrame(frame);
    }

    private static Border Layout(FrameworkElement panel, double width, double height)
    {
        var host = new Border { Width = width, Height = height, Background = Brushes.White, Child = panel };
        host.Measure(new Size(width, height));
        host.Arrange(new Rect(0, 0, width, height));
        host.UpdateLayout();
        return host;
    }

    /// <summary>A picture of one row of buttons and nothing else of the window.</summary>
    private static void Picture(FrameworkElement row, string dir, string name)
    {
        if (dir == null || row.ActualWidth < 1 || row.ActualHeight < 1) return;
        Directory.CreateDirectory(dir);
        var size = new Size(row.ActualWidth, row.ActualHeight);
        var dv = new DrawingVisual();
        using (DrawingContext dc = dv.RenderOpen())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(size));
            dc.DrawRectangle(new VisualBrush(row) { Stretch = Stretch.None }, null, new Rect(size));
        }
        var bmp = new RenderTargetBitmap((int)Math.Ceiling(size.Width * 1.25), (int)Math.Ceiling(size.Height * 1.25), 120, 120,
            PixelFormats.Pbgra32);
        bmp.Render(dv);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var f = File.Create(Path.Combine(dir, name + ".png"));
        enc.Save(f);
    }

    private static void Set(object o, string name, object value)
    {
        FieldInfo f = o.GetType().GetField(name, Any);
        if (f != null) { f.SetValue(o, value); return; }
        o.GetType().GetProperty(name, Any).SetValue(o, value);
    }

    private static object Get(object o, string name)
    {
        FieldInfo f = o.GetType().GetField(name, Any);
        return f != null ? f.GetValue(o) : o.GetType().GetProperty(name, Any).GetValue(o);
    }

    /// <summary>Calls a method by name and number of values; the text of a
    /// finished Task of text is given as the text.</summary>
    private static object Call(Type type, object target, string method, params object[] a)
    {
        MethodInfo m = type.GetMethods(Any).Single(x => x.Name == method && x.GetParameters().Length == a.Length);
        object r = m.Invoke(target, a);
        if (r is Task<string> task)
        {
            if (!task.IsCompleted) throw new InvalidOperationException(method + " did not finish at once");
            return task.GetAwaiter().GetResult();
        }
        return r;
    }

    private static JsonElement[] ReadByPython(List<string> texts, string work)
    {
        string file = Path.Combine(work, "commands.json");
        File.WriteAllText(file, JsonSerializer.Serialize(texts), new UTF8Encoding(false));
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !File.Exists(Path.Combine(dir.FullName, "read_commands.py"))) dir = dir.Parent;
        if (dir == null) throw new FileNotFoundException("read_commands.py");
        var info = new ProcessStartInfo(ProPython)
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
        };
        foreach (string a in new[] { "-I", "-X", "utf8", "-B", Path.Combine(dir.FullName, "read_commands.py"), file })
        {
            info.ArgumentList.Add(a);
        }
        using Process p = Process.Start(info);
        string output = p.StandardOutput.ReadToEnd();
        string errors = p.StandardError.ReadToEnd();
        p.WaitForExit();
        if (p.ExitCode != 0) throw new InvalidOperationException("read_commands.py: " + errors);
        return JsonDocument.Parse(output).RootElement.EnumerateArray().ToArray();
    }

    private static string Arg(JsonElement e, string name) =>
        e.GetProperty("args").TryGetProperty(name, out JsonElement v) ? v.GetString() : null;

    private static int Run(string pictures)
    {
        string dll = FindDll();
        if (dll == null || !File.Exists(dll))
        {
            Console.WriteLine("Built add-in DLL not found: " + dll);
            return 1;
        }
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));

        string work = Path.Combine(Path.GetTempPath(), "copy_python_" + Guid.NewGuid().ToString("N").Substring(0, 8));
        try
        {
            // settings of this test's own: no window reads or writes the real ones
            string home = Path.Combine(work, "maria"), local = Path.Combine(work, "local"), burn = Path.Combine(work, "burn");
            foreach (string d in new[] { home, local, burn }) Directory.CreateDirectory(d);
            Environment.SetEnvironmentVariable("USERPROFILE", home);
            Environment.SetEnvironmentVariable("LOCALAPPDATA", local);
            Assembly asm = Assembly.LoadFrom(dll);
            asm.GetType("WildlifeTools.OnlineData.BurnSeverity.BurnSettings", true).GetProperty("FolderOverride", Any)
                .SetValue(null, burn);
            Type copyType = asm.GetType("WildlifeTools.PythonCopy", true);
            string tip = (string)copyType.GetField("Tip", Any).GetValue(null);
            var caught = new List<string>();
            copyType.GetProperty("PutOnClipboard", Any).SetValue(null, new Func<string, bool>(s => { caught.Add(s); return true; }));

            // ---- 1. the button in each window
            var made = new Dictionary<string, FrameworkElement>();
            foreach (var (type, runName, copyName, needsPro) in Windows)
            {
                string name = type.Substring(type.LastIndexOf('.') + 1);
                FrameworkElement w;
                try
                {
                    w = (FrameworkElement)Activator.CreateInstance(asm.GetType(type, true), true);
                }
                catch (Exception ex)
                {
                    Exception inner = ex is TargetInvocationException && ex.InnerException != null ? ex.InnerException : ex;
                    if (needsPro)
                    {
                        Note(name + " cannot be made outside ArcGIS Pro (" + inner.GetType().Name
                            + "), so its button is not looked at here");
                    }
                    else
                    {
                        Check(name + ": the window is made", false, inner.GetType().Name + ": " + inner.Message);
                    }
                    continue;
                }
                made[name] = w;
                var run = w.FindName(runName) as Button;
                var copy = w.FindName(copyName) as Button;
                Check(name + ": the run button and the Copy Python button are there", run != null && copy != null);
                if (run == null || copy == null) continue;
                bool mark = copy.Content is Border b && b.Child is TextBlock letters && letters.Text == "Py";
                Check(name + ": the button shows the Py mark and its tooltip, also when greyed out",
                    mark && (copy.ToolTip as string) == tip && ToolTipService.GetShowOnDisabled(copy));
                var row = LogicalTreeHelper.GetParent(copy) as Panel;
                Check(name + ": it stands right after \"" + run.Content + "\"",
                    row != null && ReferenceEquals(LogicalTreeHelper.GetParent(run), row)
                    && row.Children.IndexOf(copy) == row.Children.IndexOf(run) + 1);
                bool was = run.IsEnabled;
                run.IsEnabled = false;
                bool off = !copy.IsEnabled;
                run.IsEnabled = true;
                bool on = copy.IsEnabled;
                run.IsEnabled = was;
                Check(name + ": it is greyed out when the run button is, and only then",
                    off && on && copy.IsEnabled == run.IsEnabled);
                if (w is Window || row == null)
                {
                    continue;                       // a window is not laid out without being shown
                }
                try
                {
                    for (DependencyObject p = copy; p != null; p = LogicalTreeHelper.GetParent(p))
                    {
                        if (p is TabItem tab) tab.IsSelected = true;
                    }
                    Border host = Layout(w, 900, 620);
                    Pump();
                    host.UpdateLayout();
                    Rect rc = copy.TransformToAncestor(host).TransformBounds(new Rect(0, 0, copy.ActualWidth, copy.ActualHeight));
                    Rect rr = run.TransformToAncestor(host).TransformBounds(new Rect(0, 0, run.ActualWidth, run.ActualHeight));
                    Check(name + ": at 900 by 620 it is on the run button's row, as tall as it, and inside the window",
                        copy.ActualWidth >= 30 && Math.Abs(rc.Top - rr.Top) < 1 && Math.Abs(rc.Height - rr.Height) < 1
                        && rc.Left >= rr.Right && rc.Right <= 900 && rc.Bottom <= 620,
                        "run " + rr + "; button " + rc);
                    Picture(row, pictures, name);
                    host.Child = null;
                }
                catch (Exception ex)
                {
                    Check(name + ": at 900 by 620 it is on the run button's row", false, ex.GetType().Name + ": " + ex.Message);
                }
            }

            // ---- 2. the commands, for requests made up here
            static IReadOnlyList<string> Plain(object[] values) => values.Select(v => v switch
            {
                null => "",
                string s => s,
                int i => i.ToString(System.Globalization.CultureInfo.InvariantCulture),
                _ => throw new InvalidOperationException("a value of a kind this test does not stand in for: " + v.GetType().Name),
            }).ToList();
            asm.GetType("WildlifeTools.PythonCommand", true).GetProperty("ValueTexts", Any)
                .SetValue(null, new Func<object[], IReadOnlyList<string>>(Plain));
            const string Fire = "WildlifeTools.OnlineData.BurnSeverity.BurnActions";
            const string Gbif = "WildlifeTools.OnlineData.Gbif.GbifActions";
            const string INat = "WildlifeTools.OnlineData.INaturalist.INatActions";
            const string Move = "WildlifeTools.OnlineData.Movebank.MovebankActions";
            const string Stat = "WildlifeTools.OnlineData.Stations.StationsActions";
            const string Crop = "WildlifeTools.CropPlots.CropPlotActions";
            const string Address = "someone@example.org";
            const string Perims = @"C:\data\Fires.gdb\perimeters";
            const string Json = "{\"rings\":[[[0,0],[1,0],[1,1],[0,0]]],\"spatialReference\":{\"wkid\":26912}}";
            var texts = new List<string>();
            var labels = new List<string>();
            void Add(string label, object text)
            {
                labels.Add(label);
                texts.Add((string)text);
            }

            object fire = Activator.CreateInstance(asm.GetType(Fire + "+ToolRequest", true), true);
            Set(fire, "Program", "MTBS");
            Set(fire, "FireIds", new List<string> { "AZ3520011163220190721:10012345", "NM3300010500020200601" });
            Set(fire, "YearFrom", (int?)2019);
            Set(fire, "YearTo", (int?)2020);
            Set(fire, "Perimeters", Perims);
            Set(fire, "Products", new List<string> { "Burn severity classes" });
            Set(fire, "RasterWorkspace", "");
            Set(fire, "Email", Address);
            Set(fire, "Images", true);
            Set(fire, "Projection", "Albers");
            try
            {
                Add("fire with bundles", Call(asm.GetType(Fire, true), null, "Python", fire));
            }
            catch (Exception ex)
            {
                Exception inner = ex is TargetInvocationException && ex.InnerException != null ? ex.InnerException : ex;
                Note("the commands cannot be put together outside ArcGIS Pro (" + inner.GetType().Name + ": " + inner.Message
                    + "), so they are not read here");
                return Report();
            }
            Set(fire, "Program", "RAVG");
            Set(fire, "Email", "");
            Add("fire without bundles", Call(asm.GetType(Fire, true), null, "Python", fire));

            object gbif = Activator.CreateInstance(asm.GetType(Gbif + "+ToolRequest", true), true);
            Set(gbif, "Taxa", new List<string> { "Puma concolor (2435099)" });
            Set(gbif, "Country", "US");
            Set(gbif, "YearFrom", (int?)2000);
            Set(gbif, "Months", new List<int> { 6, 7 });
            Set(gbif, "RecordKinds", new List<string> { "Observations", "Museum and herbarium specimens" });
            Set(gbif, "NoCentroids", true);
            Set(gbif, "MaxUncertaintyMeters", (double?)250.5);
            Set(gbif, "OutputPath", @"C:\data\Wildlife.gdb\puma");
            Add("GBIF fetched directly", Call(asm.GetType(Gbif, true), null, "PythonAsync", gbif));
            Set(gbif, "Method", (string)asm.GetType(Gbif, true).GetField("MethodDownload", Any).GetValue(null));
            Add("GBIF download", Call(asm.GetType(Gbif, true), null, "PythonAsync", gbif));

            object query = Activator.CreateInstance(asm.GetType("WildlifeTools.OnlineData.INaturalist.INatQuery", true), true);
            Set(query, "NeedsId", true);
            Set(query, "DateFrom", "2020-01-01");
            Set(query, "Months", new List<int> { 5 });
            Set(query, "MaxUncertaintyMeters", (double?)5.0);
            Set(query, "Establishment", "Native");
            object inat = Activator.CreateInstance(asm.GetType(INat + "+ToolRequest", true), true);
            Set(inat, "Taxa", new List<string> { "Ursus americanus (41638)" });
            Set(inat, "Place", "Arizona, US (40)");
            Set(inat, "Query", query);
            Set(inat, "OutputPath", @"C:\data\Wildlife.gdb\bears");
            Add("iNaturalist", Call(asm.GetType(INat, true), null, "PythonAsync", inat));

            Add("Movebank study, terms accepted", Call(asm.GetType(Move, true), null, "Python", "study 123456",
                "Points and track lines", @"C:\data\Tracks.gdb\pts", @"C:\data\Tracks.gdb\lines", "Tom; \"Jerry\"", false, true, false));
            Add("Movebank published dataset", Call(asm.GetType(Move, true), null, "Python", "10.5441/001/1.abc123",
                "Points", @"C:\data\Tracks.gdb\pts", "", "", true, false, true));

            object stations = Activator.CreateInstance(asm.GetType(Stat + "+Request", true), true);
            Set(stations, "Ids", "USW00003103, USC00023010");
            Set(stations, "First", new DateTime(2020, 1, 1));
            Set(stations, "Last", new DateTime(2020, 12, 31));
            Set(stations, "StationsPath", @"C:\data\Weather.gdb\stations");
            Set(stations, "TablePath", @"C:\data\Weather.gdb\daily");
            Set(stations, "Folder", @"D:\NOAA files");
            Add("Weather Station Data", Call(asm.GetType(Stat, true), null, "PythonAsync", stations));

            Type crop = asm.GetType(Crop, true);
            object plotValues = Call(crop, null, "PlotDesignerValues", @"C:\data\Plots.gdb\plots", 10.0, 3.0, "Meters", 45.0, 4, 3,
                "0;50;100", 2, null, (double?)100.5, (double?)200.25, "PROJCS[\"made up\"]", true, 1.5,
                @"C:\data\Plots.gdb\plots_Points", "", (int?)7);
            Add("Plot Designer", Call(crop, null, "PlotDesignerPython", plotValues));
            object arrayValues = Call(crop, null, "CreateArrayValues", null, 0.0, 5.0, "Meters", 3, 0, "", (double?)90.0, 2.0, 1, 1,
                null, true, Json);
            Add("Array along Axes, graphics only", Call(crop, null, "CreateArrayPython", arrayValues));

            // the two crop plot panels as they open: the command has the values the run would give the tool
            foreach (string panelName in new[] { "PlotDesignerPanel", "ArrayAlongAxesPanel" })
            {
                if (!made.TryGetValue(panelName, out FrameworkElement panel)) continue;
                Add(panelName + " as it opens", Call(panel.GetType(), panel, "PythonCommandAsync"));
            }

            JsonElement[] read = ReadByPython(texts, work);
            string pyt = (string)asm.GetType("WildlifeTools.ToolboxPaths", true).GetProperty("Pyt", Any).GetValue(null);
            var by = new Dictionary<string, JsonElement>();
            for (int i = 0; i < labels.Count; i++)
            {
                JsonElement e = read[i];
                by[labels[i]] = e;
                string fault = e.GetProperty("fault").GetString();
                Check(labels[i] + ": Python reads three statements, the toolbox where it is, every value text under a name",
                    fault == null && e.GetProperty("toolbox").GetString() == pyt && e.GetProperty("positional").GetArrayLength() == 0
                    && texts[i].EndsWith(")\r\n", StringComparison.Ordinal),
                    fault ?? "toolbox " + e.GetProperty("toolbox") + ", unnamed values " + e.GetProperty("positional").GetArrayLength());
            }
            int Count(string label) => by[label].GetProperty("args").EnumerateObject().Count();
            string Tool(string label) => by[label].GetProperty("tool").GetString();
            bool Says(string label, string part) =>
                by[label].GetProperty("comments").EnumerateArray().Any(c => c.GetString().Contains(part, StringComparison.Ordinal));
            int Comments(string label) => by[label].GetProperty("comments").GetArrayLength();

            JsonElement f1 = by["fire with bundles"], f2 = by["fire without bundles"];
            Check("fire: the checked assessments, the years, the perimeters and the rasters asked for are in the command",
                Tool("fire with bundles") == "MTBSBurnSeverity" && Count("fire with bundles") == 12
                && Arg(f1, "fire_ids") == "AZ3520011163220190721:10012345; NM3300010500020200601" && Arg(f1, "year_from") == "2019"
                && Arg(f1, "year_to") == "2020" && Arg(f1, "out_perimeters") == Perims && Arg(f1, "products") == "'Burn severity classes'"
                && Arg(f1, "bundle_images") == "true" && Arg(f1, "bundle_projection") == "Albers" && Arg(f1, "fire_name") == "",
                texts[labels.IndexOf("fire with bundles")]);
            Check("fire: the email address is nowhere in the command, and a comment says it was left out and where it goes",
                Arg(f1, "bundle_email") == "" && !texts[labels.IndexOf("fire with bundles")].Contains(Address, StringComparison.Ordinal)
                && Says("fire with bundles", "left out of this command") && Says("fire with bundles", "bundle_email"));
            Check("fire: with no bundles asked for there is no such comment, and the tool is the program's own",
                Tool("fire without bundles") == "RAVGBurnSeverity" && Arg(f2, "bundle_email") == "" && Comments("fire without bundles") == 0);

            JsonElement g1 = by["GBIF fetched directly"], g2 = by["GBIF download"];
            Check("GBIF: the species, the filters and the output are in the command",
                Tool("GBIF fetched directly") == "GBIFSpeciesOccurrences" && Count("GBIF fetched directly") == 21
                && Arg(g1, "taxa") == "Puma concolor (2435099)" && Arg(g1, "country") == "US" && Arg(g1, "year_from") == "2000"
                && Arg(g1, "year_to") == "" && Arg(g1, "months") == "6;7"
                && Arg(g1, "record_kinds") == "Observations;'Museum and herbarium specimens'" && Arg(g1, "exclude_centroids") == "true"
                && Arg(g1, "max_uncertainty") == "250.5" && Arg(g1, "method") == "Fetch directly"
                && Arg(g1, "out_features") == @"C:\data\Wildlife.gdb\puma" && Comments("GBIF fetched directly") == 0,
                texts[labels.IndexOf("GBIF fetched directly")]);
            Check("GBIF: a command that requests a download says so in a comment",
                Arg(g2, "method") == "Request a GBIF download" && Says("GBIF download", "asks GBIF for a download"));

            JsonElement n1 = by["iNaturalist"];
            Check("iNaturalist: the species, the place, the filters and the output are in the command",
                Tool("iNaturalist") == "INaturalistObservations" && Count("iNaturalist") == 18
                && Arg(n1, "taxa") == "Ursus americanus (41638)" && Arg(n1, "place") == "Arizona, US (40)"
                && Arg(n1, "date_from") == "2020-01-01" && Arg(n1, "months") == "5" && Arg(n1, "max_uncertainty") == "5"
                && Arg(n1, "establishment") == "Native" && Arg(n1, "exclude_captive") == "true"
                && Arg(n1, "out_features") == @"C:\data\Wildlife.gdb\bears" && Arg(n1, "study_area") == "" && Arg(n1, "extent") == "",
                texts[labels.IndexOf("iNaturalist")]);

            JsonElement m1 = by["Movebank study, terms accepted"], m2 = by["Movebank published dataset"];
            Check("Movebank: the dataset, the outputs and the animals are in the command, quotes and all",
                Tool("Movebank study, terms accepted") == "MovebankAnimalTracks" && Count("Movebank study, terms accepted") == 10
                && Arg(m1, "dataset") == "study 123456" && Arg(m1, "output") == "Points and track lines"
                && Arg(m1, "out_points") == @"C:\data\Tracks.gdb\pts" && Arg(m1, "out_lines") == @"C:\data\Tracks.gdb\lines"
                && Arg(m1, "animals") == "Tom; \"Jerry\"" && Arg(m1, "include_flagged") == "false" && Arg(m1, "date_from") == "",
                texts[labels.IndexOf("Movebank study, terms accepted")]);
            Check("Movebank: a command that accepts a study's terms says so in a comment, and one that does not has no comment",
                Arg(m1, "accept_terms") == "true" && Says("Movebank study, terms accepted", "accepts the license terms")
                && Arg(m2, "accept_terms") == "false" && Arg(m2, "fetch_other") == "true" && Comments("Movebank published dataset") == 0);

            JsonElement s1 = by["Weather Station Data"];
            Check("Weather Station Data: the stations, the dates, the outputs and the folder are in the command",
                Tool("Weather Station Data") == "WeatherStationData" && Count("Weather Station Data") == 15
                && Arg(s1, "station_ids") == "USW00003103, USC00023010" && Arg(s1, "date_from") == "2020-01-01"
                && Arg(s1, "date_to") == "2020-12-31" && Arg(s1, "out_stations") == @"C:\data\Weather.gdb\stations"
                && Arg(s1, "out_table") == @"C:\data\Weather.gdb\daily" && Arg(s1, "download_folder") == @"D:\NOAA files"
                && Arg(s1, "keep_downloads") == "true" && Arg(s1, "keep_flagged") == "false" && Arg(s1, "list_file") == ""
                && Arg(s1, "study_area") == "" && Arg(s1, "extent") == "",
                texts[labels.IndexOf("Weather Station Data")]);

            JsonElement p1 = by["Plot Designer"], a1 = by["Array along Axes, graphics only"];
            Check("Plot Designer: the plots, the treatments and the outputs are in the command",
                Tool("Plot Designer") == "PlotDesigner" && Count("Plot Designer") == 18 && Arg(p1, "out_fc") == @"C:\data\Plots.gdb\plots"
                && Arg(p1, "long_edge") == "10" && Arg(p1, "n_long") == "4" && Arg(p1, "rates") == "0;50;100" && Arg(p1, "field_layer") == ""
                && Arg(p1, "anchor_x") == "100.5" && Arg(p1, "anchor_cs") == "PROJCS[\"made up\"]"
                && (Arg(p1, "rep_layout") ?? "").StartsWith("Side by side", StringComparison.Ordinal) && Arg(p1, "seed") == "7",
                texts[labels.IndexOf("Plot Designer")]);
            Check("Array along Axes: with graphics only the command writes no feature class and holds the graphic as it is",
                Tool("Array along Axes, graphics only") == "CreateArrayAlongAxes" && Count("Array along Axes, graphics only") == 14
                && Arg(a1, "out_fc") == "" && Arg(a1, "to_graphics") == "true" && Arg(a1, "in_geometry") == Json
                && Arg(a1, "in_features") == "" && Arg(a1, "bearing2") == "90" && Arg(a1, "n_forward") == "3",
                texts[labels.IndexOf("Array along Axes, graphics only")]);

            foreach (var (panelName, tool) in new[] { ("PlotDesignerPanel", "PlotDesigner"), ("ArrayAlongAxesPanel", "CreateArrayAlongAxes") })
            {
                string label = panelName + " as it opens";
                if (!by.ContainsKey(label)) continue;
                FrameworkElement panel = made[panelName];
                // what Create (and Open as Geoprocessing Tool) hand to ArcGIS Pro: the window's Args() is ArgsOf(Values())
                IReadOnlyList<string> given = Plain(panelName == "PlotDesignerPanel"
                    ? (object[])Call(panel.GetType(), panel, "Values")
                    : (object[])Call(panel.GetType(), panel, "Values",
                        (bool)Get(panel, "SaveFc") ? (((TextBox)panel.FindName("txtOut")).Text ?? "").Trim() : "", Get(panel, "AsGraphics")));
                string[] inCommand = by[label].GetProperty("args").EnumerateObject().Select(x => x.Value.GetString()).ToArray();
                Check(panelName + ": the command of the window as it opens has, value for value, what the run gives the tool",
                    Tool(label) == tool && given.SequenceEqual(inCommand),
                    string.Join(" | ", given) + "  //  " + string.Join(" | ", inCommand));
            }
            Check("nothing went to the clipboard in all of this", caught.Count == 0, caught.Count + " texts");
            return Report();
        }
        finally
        {
            try { Directory.Delete(work, true); } catch { }
        }
    }

    private static int Report()
    {
        Console.WriteLine();
        Console.WriteLine("CopyPythonButtonsTest: " + _passed + " passed, " + _failed + " failed"
            + (_notes > 0 ? ", " + _notes + " not looked at (see NOTE)" : ""));
        return _failed == 0 ? 0 : 1;
    }
}
