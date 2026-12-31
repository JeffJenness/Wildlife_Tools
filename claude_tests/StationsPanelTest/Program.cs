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

// Weather Station Data's window, two things Jeff Jenness asked for on
// 15 December 2026:
//   - the "Folder of downloaded files" box says which folder is used, in every
//     case weather_stations.choose_folder knows;
//   - a button on the second tab shows what the codes of the Elements column
//     mean.
// The panels are made from the built DLL and laid out; no tool runs and nothing
// is downloaded. The settings file and the user folder are made-up ones in a
// temporary folder (the environment of this process only), so the real
// settings are neither read nor written.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/StationsPanelTest -- [folder for pictures]

using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Text.Json;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic;
    private static int _passed, _failed;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (ok || detail.Length == 0 ? "" : "  [" + detail + "]"));
    }

    private static int Main(string[] args)
    {
        int rc = 1;
        var t = new Thread(() =>
        {
            try { rc = Run(args.Length > 0 ? args[0] : null); }
            catch (Exception ex) { Console.WriteLine("THREW: " + ex); }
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
        if (panel.Parent is Border old) old.Child = null;
        var host = new Border { Background = Brushes.White, Child = panel, Width = width, Height = height };
        for (int pass = 0; pass < 3; pass++)
        {
            host.Measure(new Size(width, height));
            host.Arrange(new Rect(0, 0, width, height));
            host.UpdateLayout();
            Pump();
        }
        return host;
    }

    private static void Picture(Border host, string dir, string name)
    {
        if (dir == null) return;
        Directory.CreateDirectory(dir);
        var bmp = new RenderTargetBitmap((int)(host.Width * 1.25), (int)(host.Height * 1.25), 120, 120, PixelFormats.Pbgra32);
        bmp.Render(host);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var f = File.Create(Path.Combine(dir, name + ".png"));
        enc.Save(f);
    }

    private static T Field<T>(object o, string name) => (T)o.GetType().GetField(name, Any).GetValue(o);
    private static object Call(object o, string name, params object[] a) => o.GetType().GetMethod(name, Any).Invoke(o, a);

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

        string work = Path.Combine(Path.GetTempPath(), "stations_panel_" + Guid.NewGuid().ToString("N").Substring(0, 8));
        string home = Path.Combine(work, "maria"), local = Path.Combine(work, "local"), shared = Path.Combine(work, "shared", "NOAA files");
        string settings = Path.Combine(local, "JennessEnterprises", "WildlifeTools", "weather_station_settings.json");
        Directory.CreateDirectory(home);
        Directory.CreateDirectory(shared);
        Directory.CreateDirectory(Path.GetDirectoryName(settings));
        Environment.SetEnvironmentVariable("USERPROFILE", home);
        Environment.SetEnvironmentVariable("LOCALAPPDATA", local);
        string standard = Path.Combine(home, "Weather_Station_downloads");
        void Remember(string folder)
        {
            if (folder == null) File.Delete(settings);
            else File.WriteAllText(settings, JsonSerializer.Serialize(new Dictionary<string, string> { ["download_folder"] = folder }));
        }
        try
        {
            Assembly asm = Assembly.LoadFrom(dll);
            Type panelType = asm.GetType("WildlifeTools.OnlineData.Stations.StationsPanel", true);
            UserControl New() => (UserControl)Activator.CreateInstance(panelType);
            string Box(object p) => Field<TextBox>(p, "FolderBox").Text;
            string Given(object p) => (string)Call(p, "FolderForRun");
            string Warning(object p)
            {
                var w = Field<TextBlock>(p, "FolderWarning");
                return w.Visibility == Visibility.Visible ? w.Text : "";
            }

            // ---- the folder box
            var panel = New();
            Check("nothing remembered: the box holds Weather_Station_downloads in the user folder, and the tool gets it",
                  Box(panel) == standard && Given(panel) == standard && Warning(panel) == "", Box(panel));
            File.WriteAllText(settings, "{ not json");
            Check("a settings file that cannot be read: the same", Box(New()) == standard);
            Remember(shared);
            panel = New();
            Check("a remembered folder: the box holds it, and the tool gets it",
                  Box(panel) == shared && Given(panel) == shared && Warning(panel) == "", Box(panel));
            var box = Field<TextBox>(panel, "FolderBox");
            box.Text = "";
            Call(panel, "OnFolderLeft", box, new RoutedEventArgs());
            Check("a box left empty fills in again", Box(panel) == shared, Box(panel));
            box.Text = "  ";
            Check("a run with an empty box uses, and shows, the folder in use", Given(panel) == shared && Box(panel) == shared);
            box.Text = @"D:\Somewhere else";
            Call(panel, "OnFolderLeft", box, new RoutedEventArgs());
            Check("a folder typed in is kept and given", Box(panel) == @"D:\Somewhere else" && Given(panel) == @"D:\Somewhere else");

            string gone = Path.Combine(work, "shared", "gone");
            Remember(gone);
            panel = New();
            Check("a remembered folder that is gone: shown, given, and said to be made again",
                  Box(panel) == gone && Given(panel) == gone && Warning(panel).Contains("no longer there"), Warning(panel));
            Directory.CreateDirectory(gone);
            Call(panel, "SetBusy", false);
            Check("after a run has made it, the note is gone", Warning(panel) == "", Warning(panel));

            string lost = Path.Combine(work, "no such drive", "office", "NOAA");
            Remember(lost);
            panel = New();
            Check("a remembered folder on a drive that is not there: the box holds the folder that is used, and a note names the other",
                  Box(panel) == standard && Warning(panel).Contains(lost) && Warning(panel).Contains("cannot be found"), Warning(panel));
            Check("and the tool is given nothing, so that it goes on remembering the other", Given(panel) == "", Given(panel));
            Border first = Layout(panel, 944, 560);
            Picture(first, pictures, "tab1_lost");
            Field<TextBox>(panel, "FolderBox").Text = shared;
            Check("another folder typed there is given, and the note goes", Given(panel) == shared && Warning(panel) == "");

            Remember(shared);
            panel = New();
            Picture(Layout(panel, 964, 660), pictures, "tab1");

            // ---- where the outputs were saved the last time, for each project
            Type outs = asm.GetType("WildlifeTools.OnlineData.Stations.StationOutputs", true);
            object Out(string name, params object[] a) => outs.GetMethod(name, Any).Invoke(null, a);
            string Where(string project, bool table)
            {
                object place = Out("Recall", project, table);
                return place == null ? null : (string)place.GetType().GetProperty("Container", Any).GetValue(place)
                    + "|" + (string)place.GetType().GetProperty("Extension", Any).GetValue(place);
            }
            string gdb = Path.Combine(work, "Weather_Station_Data.gdb"), one = @"D:\Work\One.aprx", two = @"D:\Work\Two.aprx";
            Directory.CreateDirectory(gdb);
            string like = Path.Combine(work, "My.gdb_exports");
            Directory.CreateDirectory(like);
            Check("no run yet: nothing is remembered", Where(one, false) == null && Where(one, true) == null);
            Out("Remember", one, Path.Combine(gdb, "Weather_Station_Points"), Path.Combine(gdb, "Weather_Station_Records"));
            Check("after a run, its geodatabase is remembered for both outputs",
                  Where(one, false) == gdb + "|" && Where(one, true) == gdb + "|", Where(one, false));
            Check("in another project it is not offered", Where(two, false) == null);
            Out("Remember", two, Path.Combine(shared, "points.shp"), Path.Combine(shared, "values.csv"));
            Check("a folder: remembered with the kind of file, .shp and .csv",
                  Where(two, false) == shared + "|.shp" && Where(two, true) == shared + "|.csv", Where(two, true));
            Check("and the first project keeps its own", Where(one.ToUpperInvariant(), true) == gdb + "|");
            Out("Remember", two, Path.Combine(like, "points"), @"memory\values");
            Check("a folder named like a geodatabase is a folder; the memory workspace is not offered",
                  Where(two, false) == like + "|.shp" && Where(two, true) == null, Where(two, false));
            Out("Remember", one, Path.Combine(gdb + @"\Climate", "Points"), Path.Combine(gdb, "Values"));
            Check("a feature dataset is remembered", Where(one, false) == gdb + @"\Climate|", Where(one, false));
            Directory.Delete(gdb);
            Check("a geodatabase that is gone is not offered", Where(one, false) == null && Where(one, true) == null);
            object place2 = Out("PlaceOf", Path.Combine(shared, "x.shp"), ".shp");
            string free = (string)Out("FreeName", place2, "Weather_Stations",
                                      new Func<string, bool>(n => n == "Weather_Stations" || n == "Weather_Stations_2"));
            Check("the name offered is one that is free", free == Path.Combine(shared, "Weather_Stations_3.shp"), free);
            File.WriteAllText((string)Out("SettingsPath"), "not json");
            Check("a file that cannot be read: nothing is remembered, and nothing fails", Where(two, false) == null);

            // ---- the codes: a list file as the tool writes it
            string list = Path.Combine(work, "list.json");
            File.WriteAllText(list, JsonSerializer.Serialize(new
            {
                estimate_bytes = 1, date_from = "2025-01-01", date_to = "2025-12-31", near_km = 2.0, left_out = new object[0],
                stations = new[] { new { id = "ZZ1", name = "ONE", kind = "GHCN-Daily station", country = "Somewhere",
                                         first_year = 2001, last_year = 2026, elements = new[] { "TMAX", "PRCP", "WT03" } } },
                codes = new[]
                {
                    new { code = "TMAX", label = "Highest temperature of the day", units = "degrees C", listed = true },
                    new { code = "TMIN", label = "Lowest temperature of the day", units = "degrees C", listed = false },
                    new { code = "PRCP", label = "Precipitation", units = "mm", listed = true },
                    new { code = "SNOW", label = "Snowfall", units = "mm", listed = false },
                    new { code = "WDFG", label = "Direction of the peak gust", units = "degrees from true north, the direction the wind comes from", listed = false },
                    new { code = "WT03", label = "Thunder (1 = reported)", units = "", listed = true },
                },
            }));
            object listing = asm.GetType("WildlifeTools.OnlineData.Stations.StationListing", true).GetMethod("Read", Any).Invoke(null, new object[] { list });
            object codes = listing.GetType().GetProperty("Codes", Any).GetValue(listing);
            Check("the list file's codes are read", ((ICollection)codes).Count == 6);

            // ---- the question before a large download (Jeff, 29 December 2026)
            Type listingType = asm.GetType("WildlifeTools.OnlineData.Stations.StationListing", true);
            Type rowType = asm.GetType("WildlifeTools.OnlineData.Stations.StationRow", true);
            Type actions = asm.GetType("WildlifeTools.OnlineData.Stations.StationsActions", true);
            MethodInfo ask = actions.GetMethod("LargeDownloadQuestion", Any);
            object Typed(IEnumerable<object> items)
            {
                var typed = (IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(rowType));
                foreach (object o in items) typed.Add(o);
                return typed;
            }
            (string, long) Ask(IEnumerable<object> items, object of, bool keep)
            {
                object[] a = { Typed(items), of, keep, 0L };
                string q = (string)ask.Invoke(null, a);
                return (q, (long)a[3]);
            }
            string big = Path.Combine(work, "big.json");
            File.WriteAllText(big, JsonSerializer.Serialize(new
            {
                estimate_bytes = 760001000L, date_from = "2000-01-01", date_to = "2025-12-31", near_km = 2.0, left_out = new object[0],
                ask_above_bytes = 500000000L, ask_above_seconds = 600.0, pause_seconds = 0.5,
                stations = new[]
                {
                    new { id = "ZZ1", name = "ONE", kind = "GHCN-Daily station", download_files = 27, download_bytes = 400000000L },
                    new { id = "ZZ2", name = "TWO", kind = "GHCN-Daily station", download_files = 3, download_bytes = 360000000L },
                    new { id = "ZZ3", name = "THREE", kind = "GHCNh hourly record", download_files = 0, download_bytes = 0L },
                    new { id = "ZZ4", name = "FOUR", kind = "GHCNh hourly record", download_files = 1300, download_bytes = 1000L },
                },
                codes = new object[0],
            }));
            object bigList = listingType.GetMethod("Read", Any).Invoke(null, new object[] { big });
            List<object> bigRows = ((IList)bigList.GetType().GetProperty("Rows", Any).GetValue(bigList)).Cast<object>().ToList();
            long BytesOf(object r) => (long)rowType.GetProperty("DownloadBytes", Any).GetValue(r);
            int FilesOf(object r) => (int)rowType.GetProperty("DownloadFiles", Any).GetValue(r);
            Check("the list file's download estimate of each station is read, and when to ask",
                  bigRows.Count == 4 && BytesOf(bigRows[0]) == 400000000L && FilesOf(bigRows[0]) == 27 && BytesOf(bigRows[2]) == 0
                  && (long)listingType.GetProperty("AskAboveBytes", Any).GetValue(bigList) == 500000000L
                  && (double)listingType.GetProperty("AskAboveSeconds", Any).GetValue(bigList) == 600.0
                  && (double)listingType.GetProperty("PauseSeconds", Any).GetValue(bigList) == 0.5);
            var (q3, b3) = Ask(bigRows.Take(3), bigList, true);
            Check("more than 500 MB for the stations checked: the window asks, with the size, the files and what is kept",
                  q3 != null && b3 == 760000000L && q3.StartsWith("The 3 stations checked may need a download of up to about ")
                  && q3.Contains(" MB from NOAA, in 30 files.") && q3.Contains("How long the files take depends on your connection.")
                  && q3.Contains("so a later run does not download them again") && q3.EndsWith("Start the download?")
                  && !q3.Contains("minute"), q3 ?? "(no question)");
            var (q2, b2) = Ask(bigRows.Skip(1).Take(2), bigList, true);
            Check("with the largest station unchecked the download is under 500 MB: no question", q2 == null && b2 == 360000000L, q2 ?? "");
            var (q1, _) = Ask(bigRows.Take(1), bigList, false);
            Check("below the size named nothing is asked; above it, it is",
                  Ask(new[] { bigRows[1] }, bigList, true).Item1 == null && q1 == null
                  && Ask(bigRows.Take(2), bigList, true).Item1 != null, q1 ?? "");
            var (qk, _) = Ask(bigRows.Take(3), bigList, false);
            Check("with the files not kept, the question says that this run's downloads are deleted when it ends",
                  qk != null && qk.Contains("is unchecked, so the files this run downloads are deleted when it ends")
                  && !qk.Contains("so a later run does not download them again"), qk ?? "");
            var (qp, bp) = Ask(new[] { bigRows[3] }, bigList, true);
            Check("many small files: the pauses alone pass ten minutes, and the question says how long they take",
                  qp != null && bp == 1000L && qp.StartsWith("The 1 station checked may need")
                  && qp.Contains("in 1,300 files") && qp.Contains("take about 11 minutes by themselves"), qp ?? "(no question)");
            Check("no stations, or no list: no question",
                  Ask(new object[0], bigList, true).Item1 == null && Ask(bigRows, null, true).Item1 == null);
            MethodInfo maxGb = actions.GetMethod("MaxGbFor", Any);
            Check("a Yes allows twice the estimate, and never less than the tool's own 2 GB",
                  (double)maxGb.Invoke(null, new object[] { 760000000L }) == 2.0 && (double)maxGb.Invoke(null, new object[] { 3000000000L }) == 6.0
                  && (double)maxGb.Invoke(null, new object[] { 0L }) == 2.0 && (double)maxGb.Invoke(null, new object[] { -5L }) == 2.0);
            string odd = Path.Combine(work, "odd.json");
            File.WriteAllText(odd, "{\"ask_above_bytes\": \"lots\", \"ask_above_seconds\": -1, \"pause_seconds\": null, "
                + "\"stations\": [{\"id\": \"ZZ9\", \"download_files\": -4, \"download_bytes\": \"big\"}], \"codes\": []}");
            object oddList = listingType.GetMethod("Read", Any).Invoke(null, new object[] { odd });
            object oddRow = ((IList)oddList.GetType().GetProperty("Rows", Any).GetValue(oddList))[0];
            Check("a list file with numbers that cannot be used: the window's own are kept, and a station counts nothing",
                  (long)listingType.GetProperty("AskAboveBytes", Any).GetValue(oddList) == 500000000L
                  && (double)listingType.GetProperty("AskAboveSeconds", Any).GetValue(oddList) == 600.0
                  && (double)listingType.GetProperty("PauseSeconds", Any).GetValue(oddList) == 0.5
                  && BytesOf(oddRow) == 0 && FilesOf(oddRow) == 0);
            Check("the earlier list file, which gives no estimates, asks nothing",
                  Ask(((IList)listing.GetType().GetProperty("Rows", Any).GetValue(listing)).Cast<object>(), listing, true).Item1 == null);
            Check("the codes button waits for a list", !Field<Button>(panel, "CodesButton").IsEnabled);

            var cp = (UserControl)Activator.CreateInstance(asm.GetType("WildlifeTools.OnlineData.Stations.ElementCodesPanel", true));
            DataGrid grid = Field<DataGrid>(cp, "CodeGrid");
            string Shown() => string.Join(" ", grid.ItemsSource.Cast<object>().Select(r => (string)r.GetType().GetProperty("Code").GetValue(r)));
            Call(cp, "Fill", codes, false);
            Check("the window opens with the codes of the listed stations", Shown() == "TMAX PRCP WT03", Shown());
            var only = Field<CheckBox>(cp, "ListedBox");
            only.IsChecked = false;
            Call(cp, "OnListed", only, new RoutedEventArgs());
            Check("unchecked: every code", Shown() == "TMAX TMIN PRCP SNOW WDFG WT03", Shown());
            Picture(Layout(cp, 684, 500), pictures, "codes");
            Field<TextBox>(cp, "FindBox").Text = "temper";
            Check("Find looks in the meanings", Shown() == "TMAX TMIN", Shown());
            Field<TextBox>(cp, "FindBox").Text = "wdf";
            Check("Find looks in the codes, in either case", Shown() == "WDFG", Shown());
            Field<TextBox>(cp, "FindBox").Text = "";
            Call(cp, "Fill", codes, true);
            Check("an hourly list: all its columns, and no box for the listed ones",
                  Shown() == "TMAX TMIN PRCP SNOW WDFG WT03" && only.Visibility == Visibility.Collapsed, Shown());
            Layout(cp, 444, 280);
            Check("at the window's least size the list still has room", grid.ActualHeight >= 80, grid.ActualHeight.ToString("0"));

            // ---- the second tab, with the list and the button, at the size of a laptop
            var rows = (IList)listing.GetType().GetProperty("Rows", Any).GetValue(listing);
            var shown = (IList)Field<object>(panel, "_rows");
            for (int i = 0; i < 6; i++) shown.Add(rows[0]);
            Field<Button>(panel, "CodesButton").IsEnabled = true;
            Field<TabControl>(panel, "Tabs").SelectedIndex = 1;
            Border second = Layout(panel, 964, 616);
            Button cb = Field<Button>(panel, "CodesButton");
            double right = cb.TransformToAncestor(second).Transform(new Point(cb.ActualWidth, 0)).X;
            Check("the codes button is on the second tab, inside the window", cb.IsVisible || (cb.ActualWidth > 100 && right <= 964), right.ToString("0"));
            Picture(second, pictures, "tab2");
        }
        finally
        {
            try { Directory.Delete(work, true); } catch { }
        }
        Console.WriteLine(_passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }
}
