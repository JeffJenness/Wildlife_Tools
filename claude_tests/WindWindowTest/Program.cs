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

// The Gridded Wind Data window, without ArcGIS Pro and without any
// provider's server.
//
// NOTHING GOES TO NASA POWER, TO gridMET'S SERVER OR TO NOAA FROM HERE. The
// window itself asks nothing of any server (only the geoprocessing tool
// does, in a run), and no button that starts the tool is clicked: the look
// that the opening of tab 3 makes is handed to a stand-in.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/WindWindowTest
//   dotnet run --project claude_tests/WindWindowTest -- render <folder>     (pictures of the tabs)

using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using System.Windows.Threading;
using WildlifeTools.OnlineData.Wind;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private static int _passed, _failed;
    private static string _renderTo;
    private static readonly DateTime Today = new DateTime(2026, 12, 29);

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length == 0 ? "" : "  [" + detail + "]"));
    }

    private static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "render")
        {
            _renderTo = args[1];
        }
        int rc = 1;
        var t = new Thread(() =>
        {
            try { rc = Run(); }
            catch (Exception ex) { Console.WriteLine("THREW: " + ex); }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        return rc;
    }

    private static string Repo()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        return dir?.FullName;
    }

    // =========================================================================
    //  the list the engine writes, as the window reads it
    // =========================================================================
    private static void CatalogChecks(string repo)
    {
        string path = Path.Combine(repo, "WildlifeTools", "Toolboxes", WindCatalog.FileName);
        WindCatalog c = WindCatalog.Load(path);
        Check("the engine's list is read: the six sources, in the engine's order",
            c.Sources.Select(s => s.Key).SequenceEqual(new[] { "power", "gridmet", "blended", "metop-c", "metop-a", "quikscat" })
            && c.Sources.Select(s => s.Name).SequenceEqual(new[] { "NASA POWER", "gridMET", "NOAA Blended Sea Winds", "ASCAT Metop-C",
                "ASCAT Metop-A", "QuikSCAT" }), string.Join(", ", c.Sources.Select(s => s.Key + "=" + s.Name)));
        Check("... each choice carries its comment: where it covers and when",
            c.Sources.Select(s => s.Label).SequenceEqual(new[]
            {
                "NASA POWER (global, 1981 to now)", "gridMET (conterminous US, 1979 to now)",
                "NOAA Blended Sea Winds (ocean, 1987 to now)", "ASCAT Metop-C (ocean, 2021 to now)",
                "ASCAT Metop-A (ocean, 2009 to 2021, historic)", "QuikSCAT (ocean, 1999 to 2009, historic)",
            }), string.Join(" | ", c.Sources.Select(s => s.Label)));
        WindSource S(string key) => c.Sources.Single(s => s.Key == key);
        Check("... where each begins, and where the two historic ones end",
            S("power").FirstDay == new DateTime(1981, 1, 1) && S("gridmet").FirstDay == new DateTime(1979, 1, 1)
            && S("blended").FirstDay == new DateTime(1987, 7, 9) && S("metop-c").FirstDay == new DateTime(2021, 9, 3)
            && S("metop-a").FirstDay == new DateTime(2009, 10, 3) && S("quikscat").FirstDay == new DateTime(1999, 7, 21)
            && S("quikscat").LastDay == new DateTime(2009, 11, 21) && S("metop-a").LastDay == new DateTime(2022, 10, 24)
            && c.Sources.Where(s => s.LastDay.HasValue).Select(s => s.Key).SequenceEqual(new[] { "metop-a", "quikscat" })
            && c.Sources.All(s => s.Historic == s.LastDay.HasValue));
        Check("... the time steps: days and months of every source, and NOAA's 3-day composites of the three satellites alone",
            c.TimeSteps.SequenceEqual(new[] { "Daily", "3-day", "Monthly" })
            && new[] { "power", "gridmet", "blended" }.All(k => S(k).TimeSteps.SequenceEqual(new[] { "Daily", "Monthly" }))
            && new[] { "metop-c", "metop-a", "quikscat" }.All(k => S(k).TimeSteps.SequenceEqual(new[] { "Daily", "3-day", "Monthly" })));
        Check("... the defaults and the limits", c.DefaultSource == S("power").Label && c.DefaultTimeStep == "Daily"
            && c.DefaultMaxGb == 2.0 && c.DefaultMaxRequests == 120 && c.MostRequests == 2500 && c.AskAboveRequests == 30,
            c.DefaultSource + " " + c.DefaultMaxRequests + " " + c.MostRequests + " " + c.AskAboveRequests);
        Check("... the limit on the requests that each source opens with: 2,500 of NASA POWER's data store, whose requests "
            + "are many and small, and 120 of every server that is asked one request at a time",
            S("power").MaxRequests == 2500
            && new[] { "gridmet", "blended", "metop-c", "metop-a", "quikscat" }.All(k => S(k).MaxRequests == 120),
            string.Join(" ", c.Sources.Select(s => s.Key + "=" + s.MaxRequests)));
        Check("... a list that gives a source no limit of its own gives it the list's",
            WindCatalog.Parse("{\"default_max_requests\": 77, \"time_steps\": [\"Daily\"], \"default_source\": \"A\", "
                + "\"default_time_step\": \"Daily\", \"sources\": [{\"key\": \"a\", \"name\": \"A\", \"label\": \"A\", "
                + "\"first_day\": \"2000-01-01\", \"time_steps\": [\"Daily\"]}]}").Sources[0].MaxRequests == 77);
        Check("... everything the window says of a source: its coverage, cells, period, what its values are, where its "
            + "direction is from, its steadiness, its day, its requests, its terms and its credit",
            c.Sources.All(s => new[] { s.Provider, s.Coverage, s.Cells, s.Period, s.Kind, s.Direction, s.Steadiness, s.Days, s.Asked,
                s.Citation, s.Terms }.All(t => t.Length > 10)));
        Check("... and a page of its provider, every one an https address; none for QuikSCAT, whose pages did not answer "
            + "when the tool was written, and a link that leads nowhere is not offered",
            c.Sources.All(s => (s.Links.Count >= 1) == (s.Key != "quikscat") && s.Links.All(l => l.Label.Length > 3
                && l.Url.StartsWith("https://", StringComparison.Ordinal) && Uri.IsWellFormedUriString(l.Url, UriKind.Absolute))));
        Check("... the variables of a file, source by source and time step by time step, each with what it is there",
            c.Sources.All(s => s.TimeSteps.All(t => s.Variables(t).Count >= 4 && s.Variables(t).All(v => v.Code.Length > 0
                && v.Label.Length > 5 && v.Units.Length > 0 && v.Note.Length > 20)
                && s.Variables(t).Take(4).Select(v => v.Code).SequenceEqual(new[] { "u10", "v10", "ws10", "wd10" })
                && s.TimeNote(t).Length > 20)));
        Check("... a steadiness only where the source truly has both a mean speed and a mean vector: not of the Blended Sea "
            + "Winds, and of gridMET by the month only",
            S("power").Variables("Daily").Count == 5 && S("power").Variables("Monthly").Last().Code == "steady10"
            && S("gridmet").Variables("Daily").Count == 4 && S("gridmet").Variables("Monthly").Count == 5
            && S("blended").Variables("Daily").Count == 4 && S("blended").Variables("Monthly").Count == 4
            && new[] { "metop-c", "metop-a", "quikscat" }.All(k => S(k).TimeSteps.All(t => S(k).Variables(t).Count == 5)));
        Check("... gridMET's eastward and northward wind are marked as worked out by the tool, and its direction as read FROM",
            S("gridmet").Variables("Daily")[0].Note.Contains("Worked out by this tool")
            && S("gridmet").Variables("Daily")[1].Note.Contains("u = -speed x sin(direction)")
            && S("gridmet").Direction.Contains("comes FROM") && S("gridmet").Variables("Daily")[3].Note.Contains("FROM"),
            S("gridmet").Variables("Daily")[0].Note);
        Check("... the Blended Sea Winds' direction is said to be from a weather model, not from the satellites",
            S("blended").Direction.Contains("ERA5") && S("blended").Variables("Daily")[3].Note.Contains("not from the satellites"));
        Check("... why a time step is not offered, in the engine's words; nothing where it is",
            S("power").WhyNot("3-day").StartsWith("NASA POWER has no 3-day time step", StringComparison.Ordinal)
            && S("gridmet").WhyNot("3-day").Contains("only the three satellites") && S("blended").WhyNot("3-day").Length > 20
            && S("quikscat").WhyNot("3-day") == null && S("power").WhyNot("Daily") == null && !S("power").Has("3-day")
            && S("power").Variables("3-day").Count == 0 && S("power").TimeNote("3-day") == "", S("power").WhyNot("3-day"));
        Check("... the last day a request may name: today, or a historic source's own last day",
            S("power").LastAllowed(Today) == Today && S("quikscat").LastAllowed(Today) == new DateTime(2009, 11, 21));
        Exception refused = null;
        try { WindCatalog.Parse("{\"sources\": [], \"time_steps\": []}"); } catch (Exception ex) { refused = ex; }
        Check("an empty list is refused, not shown as a window with no choices", refused is InvalidDataException, refused?.Message ?? "");

        // ---- the names of output files that follow one another
        string first = Path.Combine(Path.GetTempPath(), "Gridded_wind.nc");
        var taken = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { first, WindOutputNames.Numbered(first, 2) };
        string next = WindOutputNames.NextFree(first, 0, taken.Contains, out int number);
        Check("output names: Gridded_wind.nc, then _2, _3; a name in use is passed over, and numbers only go up",
            WindOutputNames.Numbered(first, 1) == first && Path.GetFileName(WindOutputNames.Numbered(first, 2)) == "Gridded_wind_2.nc"
            && Path.GetFileName(next) == "Gridded_wind_3.nc" && number == 3
            && Path.GetFileName(WindOutputNames.NextFree(first, 5, taken.Contains, out int after)) == "Gridded_wind_6.nc" && after == 6
            && WindOutputNames.NextFree("", 0, taken.Contains, out int _) == null, next);

        // ---- what the tool says of a request
        WindPlan one = WindPlan.Parse("{\"planned_only\": true, \"periods\": 1, \"first\": \"2025-01-01\", \"last\": \"2025-01-01\", "
            + "\"requests\": 1, \"cols\": 3, \"rows\": 3, \"bytes_before_compression\": 180, \"expected_seconds\": 8, "
            + "\"time_step\": \"Monthly\", \"source_name\": \"QuikSCAT\"}");
        WindPlan many = WindPlan.Parse("{\"planned_only\": true, \"periods\": 16436, \"first\": \"1981-01-01\", \"last\": \"2025-12-31\", "
            + "\"requests\": 135, \"cols\": 5, \"rows\": 4, \"bytes_before_compression\": 6574400, \"expected_seconds\": 1080, "
            + "\"time_step\": \"Daily\", \"source_name\": \"NASA POWER\", \"missing\": 0}");
        Check("the tool's summary is read: the time steps, the cells, the requests and the rough time",
            one != null && one.PlannedOnly && one.Periods == 1 && one.Requests == 1 && one.Cols == 3 && one.SourceName == "QuikSCAT"
            && many != null && many.Periods == 16436 && many.Requests == 135 && many.ExpectedSeconds == 1080
            && many.BytesBeforeCompression == 6574400 && many.TimeStep == "Daily");
        Check("... the line by the button says how many requests a run makes of whose server",
            one.RequestLine() == "Requests: one. This run asks the server of QuikSCAT once."
            && many.RequestLine() == "Requests: 135. This run asks the server of NASA POWER 135 times, one request at a time with "
                + "a short pause after each (about 18 minutes in all, as a rough figure).", many.RequestLine());
        // NASA POWER is read from its data store: the tool's summary says how its objects come, and what is downloaded
        const string storeWords = "\"cols\": 96, \"rows\": 53, \"bytes_before_compression\": 1672000000, \"time_step\": \"Daily\", "
            + "\"source_name\": \"NASA POWER\", \"ask_first\": false, \"pace\": \"four at a time\", "
            + "\"asked_of\": \"NASA POWER's data store\", "
            + "\"fewer\": \"A smaller study area would take fewer requests. The dates matter little: one object holds many years.\"}";
        WindPlan store = WindPlan.Parse("{\"planned_only\": true, \"periods\": 16436, \"first\": \"1981-01-01\", \"last\": "
            + "\"2025-12-31\", \"requests\": 293, \"requests_at_most\": false, \"download_bytes\": 432000000, "
            + "\"expected_seconds\": 77, " + storeWords);
        WindPlan newest = WindPlan.Parse("{\"planned_only\": true, \"periods\": 6, \"first\": \"2026-11-28\", \"last\": "
            + "\"2026-12-03\", \"requests\": 21, \"requests_at_most\": true, \"download_bytes\": 10860000, "
            + "\"expected_seconds\": 9, " + storeWords);
        Check("... of NASA POWER's data store the line says whom the run asks, how its objects come and how much is "
            + "downloaded; and 'at the most' where the count can only be an upper bound",
            store != null && !store.AtMost && store.DownloadBytes == 432000000 && store.Pace == "four at a time"
            && store.RequestLine() == "Requests: 293. This run asks NASA POWER's data store 293 times, four at a time (about a "
                + "minute in all, as a rough figure, and about 412.0 MB to download)."
            && newest != null && newest.AtMost
            && newest.RequestLine() == "Requests: at the most 21. This run asks NASA POWER's data store up to 21 times, four at a "
                + "time (less than a minute in all, as a rough figure, and about 10.4 MB to download).",
            (store == null ? "" : store.RequestLine()) + " || " + (newest == null ? "" : newest.RequestLine()));
        // a download much larger than the file: the two sizes are said apart, with the tool's own reason
        const string whyWords = "NASA POWER's store is read in whole objects, and one object holds about 16 years of days for a "
            + "block of 15 by 15 cells. The tool keeps the days and cells of the request and discards the rest.";
        WindPlan small = WindPlan.Parse("{\"planned_only\": true, \"periods\": 30, \"first\": \"2026-09-01\", \"last\": "
            + "\"2026-09-30\", \"requests\": 81, \"requests_at_most\": true, \"download_bytes\": 65160000, "
            + "\"expected_seconds\": 24.25, \"download_why\": \"" + whyWords + "\", "
            + storeWords.Replace("\"cols\": 96, \"rows\": 53, \"bytes_before_compression\": 1672000000",
                "\"cols\": 44, \"rows\": 32, \"bytes_before_compression\": 844800"));
        Check("... a download much larger than the file is said in a sentence of its own, with the tool's reason for it, "
            + "and not as one more figure beside the size of the file",
            small != null && small.DownloadWhy == whyWords
            && small.RequestLine() == "Requests: at the most 81. This run asks NASA POWER's data store up to 81 times, four at a "
                + "time (less than a minute in all, as a rough figure). The download is up to 62.1 MB, much more than the file "
                + "will hold: " + whyWords
            && small.Words() == "As checked: 30 time steps (2026-09-01 to 2026-09-30) on 44 by 32 cells. The file would hold "
                + "825 KB before compression."
            && small.ManyQuestion() == "This run downloads up to 62.1 MB from NASA POWER's data store, in up to 81 requests, "
                + "four at a time (less than a minute in all, as a rough figure). That is much more than the file will hold: "
                + whyWords
                + Environment.NewLine + Environment.NewLine + "A smaller study area would take fewer requests. The dates matter "
                + "little: one object holds many years. The run can be cancelled at any time, and nothing is then written."
                + Environment.NewLine + Environment.NewLine + "Start it?",
            small == null ? "" : small.RequestLine() + " || " + small.ManyQuestion());
        // Jeff, 30 December 2026: a run of NASA POWER of 153 requests and 2.5 MB was asked about as if it were a large
        // one. The tool now says itself whether the window asks: of the store by the download and the time.
        WindPlan large = WindPlan.Parse("{\"planned_only\": true, \"periods\": 16436, \"first\": \"1981-01-01\", \"last\": "
            + "\"2025-12-31\", \"requests\": 1840, \"requests_at_most\": false, \"download_bytes\": 612000000, "
            + "\"expected_seconds\": 464, " + storeWords.Replace("\"ask_first\": false", "\"ask_first\": true"));
        Check("... a run of NASA POWER's data store is asked about when the tool says so (a large download or a long "
            + "wait), and not for the count of its requests, which are many and small",
            store.AskFirst == false && !store.AsksFirst(c.AskAboveRequests) && !small.AsksFirst(c.AskAboveRequests)
            && !newest.AsksFirst(c.AskAboveRequests) && large != null && large.AskFirst == true
            && large.AsksFirst(c.AskAboveRequests) && one.AskFirst == null
            && large.ManyQuestion() == "This run downloads about 583.6 MB from NASA POWER's data store, in 1,840 requests, four "
                + "at a time (about 8 minutes in all, as a rough figure)." + Environment.NewLine + Environment.NewLine
                + "A smaller study area would take fewer requests. The dates matter little: one object holds many years. The "
                + "run can be cancelled at any time, and nothing is then written." + Environment.NewLine + Environment.NewLine
                + "Start it?", large == null ? "" : large.ManyQuestion());
        Check("... and the question of such a run is led by the download, with what would make the run smaller for "
            + "that source", !store.ManyQuestion().Contains("free service that many people share")
            && store.ManyQuestion().StartsWith("This run downloads about 412.0 MB from NASA POWER's data store, in 293 "
                + "requests, four at a time (about a minute in all, as a rough figure).", StringComparison.Ordinal)
            && store.ManyQuestion().Contains("A smaller study area would take fewer requests. The dates matter little: one "
                + "object holds many years. The run can be cancelled at any time")
            && !store.ManyQuestion().Contains("monthly time step")
            && newest.ManyQuestion().StartsWith("This run downloads up to 10.4 MB from NASA POWER's data store, in up to 21 "
                + "requests, four at a time", StringComparison.Ordinal)
            && many.ManyQuestion().Contains("A shorter span of dates, the monthly time step or a smaller study area would take "
                + "fewer requests. The run can be cancelled"), store.ManyQuestion());
        Check("... and the line under it what the file would hold",
            one.Words() == "As checked: one time step (2025-01-01) on 3 by 3 cells. The file would hold 180 bytes before compression."
            && many.Words() == "As checked: 16,436 time steps (1981-01-01 to 2025-12-31) on 5 by 4 cells. The file would hold "
                + "6.3 MB before compression.", many.Words());
        Check("... a run of more requests than the engine's number is asked about before it starts, with the count in the "
            + "question; a run of fewer is not (where the tool did not say, the count decides; where it said, its word "
            + "does)", many.AsksFirst(c.AskAboveRequests) && !one.AsksFirst(c.AskAboveRequests)
            && !new WindPlan { Requests = 30 }.AsksFirst(30) && new WindPlan { Requests = 31 }.AsksFirst(30)
            && !new WindPlan { Requests = 31, AskFirst = false }.AsksFirst(30)
            && new WindPlan { Requests = 3, AskFirst = true }.AsksFirst(30)
            && many.ManyQuestion().StartsWith("This run asks the server of NASA POWER 135 times", StringComparison.Ordinal)
            && many.ManyQuestion().Contains("free service that many people share") && many.ManyQuestion().EndsWith("Start it?"),
            many.ManyQuestion());
        Check("... times in round words", WindPlan.TimeWords(8) == "less than a minute" && WindPlan.TimeWords(70) == "about a minute"
            && WindPlan.TimeWords(600) == "about 10 minutes" && WindPlan.TimeWords(7200) == "about 2.0 hours");
        Check("... text that is no such summary gives nothing", WindPlan.Parse(null) == null && WindPlan.Parse("not json") == null
            && WindPlan.Parse("{\"x\": 1}") == null && new WindPlan().RequestLine() == WindPlan.NotCountedYet);
    }

    // =========================================================================
    //  the panel, from the built add-in
    // =========================================================================
    private static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() => frame.Continue = false));
        Dispatcher.PushFrame(frame);
    }

    private static void Layout(FrameworkElement host, double width, double height)
    {
        host.Width = width;
        host.Height = height;
        for (int pass = 0; pass < 3; pass++)
        {
            host.Measure(new Size(width, height));
            host.Arrange(new Rect(0, 0, width, height));
            host.UpdateLayout();
            Pump();
        }
    }

    private static Point FarCorner(FrameworkElement element, Visual host) =>
        element.TransformToAncestor(host).Transform(new Point(element.ActualWidth, element.ActualHeight));

    private static void Walk(DependencyObject root, Action<DependencyObject> visit)
    {
        visit(root);
        int n = VisualTreeHelper.GetChildrenCount(root);
        for (int i = 0; i < n; i++) Walk(VisualTreeHelper.GetChild(root, i), visit);
    }

    private static bool Shown(FrameworkElement element, DependencyObject top)
    {
        for (DependencyObject d = element; d != null; d = VisualTreeHelper.GetParent(d))
        {
            if (d is UIElement ui && ui.Visibility != Visibility.Visible) return false;
            if (ReferenceEquals(d, top)) return true;
        }
        return false;                       // not in the tree under the panel: a tab that is not open
    }

    /// <summary>The text of a block of text, with the words of its links (which a TextRange leaves out).</summary>
    private static string TextOf(TextBlock t)
    {
        if (t.Inlines.Count == 0)
        {
            return t.Text ?? "";
        }
        var sb = new StringBuilder();
        void Add(Inline i)
        {
            if (i is Run r) sb.Append(r.Text);
            else if (i is LineBreak) sb.Append('\n');
            else if (i is Span s) foreach (Inline inner in s.Inlines) Add(inner);
        }
        foreach (Inline i in t.Inlines) Add(i);
        return sb.ToString();
    }

    /// <summary>The text that is shown under an element: nothing of a part that is collapsed or hidden.</summary>
    private static string AllText(DependencyObject root)
    {
        var sb = new StringBuilder();
        void Visit(DependencyObject d)
        {
            if (d is UIElement ui && ui.Visibility != Visibility.Visible)
            {
                return;
            }
            if (d is TextBlock t)
            {
                sb.Append(TextOf(t)).Append('\n');
            }
            int n = VisualTreeHelper.GetChildrenCount(d);
            for (int i = 0; i < n; i++) Visit(VisualTreeHelper.GetChild(d, i));
        }
        Visit(root);
        return sb.ToString();
    }

    private static void PanelChecks(string repo)
    {
        string bin = Path.Combine(repo, "WildlifeTools", "bin", "Release", "net10.0-windows");
        string dll = Path.Combine(bin, "WildlifeTools.dll");
        if (!File.Exists(dll))
        {
            Check("the built add-in is there (dotnet build WildlifeTools -c Release, ArcGIS Pro closed)", false, dll);
            return;
        }
        string source = Path.Combine(repo, "WildlifeTools", "Toolboxes", WindCatalog.FileName);
        string shipped = Path.Combine(bin, "Toolboxes", WindCatalog.FileName);
        Check("the build carries the engine's list as it is now (if not: build again)",
            File.Exists(shipped) && File.ReadAllBytes(shipped).SequenceEqual(File.ReadAllBytes(source)));

        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        Assembly asm = Assembly.LoadFrom(dll);
        const BindingFlags Members = BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        Type panelType = asm.GetType("WildlifeTools.OnlineData.Wind.WindPanel", true);
        // a day of this suite's own, so that the dates the window opens on are the same whenever it is run
        panelType.GetProperty("Today", Members).SetValue(null, (Func<DateTime>)(() => Today));

        var panel = (FrameworkElement)Activator.CreateInstance(panelType);
        var host = new Border { Background = Brushes.White, Child = panel };
        T Named<T>(string name) where T : class => panel.FindName(name) as T
            ?? throw new InvalidOperationException("The panel has nothing named " + name + ".");
        var tabs = Named<TabControl>("Tabs");
        var log = Named<RichTextBox>("LogBox");
        var status = Named<TextBlock>("StatusText");
        var credit = Named<TextBlock>("CreditLine");
        var sourceNote = Named<TextBlock>("SourceNote");
        var datesNote = Named<TextBlock>("DatesNote");
        var requestsText = Named<TextBlock>("RequestsText");
        var planText = Named<TextBlock>("PlanText");
        var firstDate = Named<DatePicker>("FirstDate");
        var lastDate = Named<DatePicker>("LastDate");
        var sources = Named<StackPanel>("SourcePanel").Children.OfType<RadioButton>().ToList();
        var steps = Named<StackPanel>("StepPanel").Children.OfType<RadioButton>().ToList();
        var stepNotes = Named<StackPanel>("StepPanel").Children.OfType<TextBlock>().ToList();
        var facts = Named<StackPanel>("FactsPanel");
        var variables = Named<StackPanel>("VariablesPanel");
        Button close = null;
        Layout(host, 938, 620);
        Walk(panel, d => { if (d is Button b && (b.Content as string) == "Close") close = b; });

        WindCatalog c = WindCatalog.Load(source);
        WindSource S(string key) => c.Sources.Single(s => s.Key == key);
        RadioButton SourceButton(string key) => sources.Single(b => (string)b.Tag == S(key).Label);
        RadioButton StepButton(string step) => steps.Single(b => (string)b.Tag == step);
        TextBlock StepNote(string step) => stepNotes[steps.IndexOf(StepButton(step))];

        Check("the panel lists what the engine has: its six sources in its order, and its three time steps",
            sources.Select(b => (string)b.Tag).SequenceEqual(c.Sources.Select(s => s.Label))
            && steps.Select(b => (string)b.Tag).SequenceEqual(c.TimeSteps) && stepNotes.Count == steps.Count);
        Check("... it opens on NASA POWER by the day", (string)sources.Single(b => b.IsChecked == true).Tag == c.DefaultSource
            && (string)steps.Single(b => b.IsChecked == true).Tag == "Daily");
        Check("... each source says, when pointed at, where it covers and what its values are",
            sources.Zip(c.Sources, (b, s) => (b.ToolTip as string ?? "").Contains(s.Coverage) && ((string)b.ToolTip).Contains(s.Kind))
                .All(ok => ok));
        Check("NASA POWER has no 3-day step: that button cannot be chosen, and the line under it says why in the engine's words",
            !StepButton("3-day").IsEnabled && StepButton("Daily").IsEnabled && StepButton("Monthly").IsEnabled
            && StepNote("3-day").Visibility == Visibility.Visible && StepNote("3-day").Text == S("power").WhyNot("3-day")
            && StepNote("Daily").Visibility != Visibility.Visible, StepNote("3-day").Text);
        Check("it opens on a small request: one whole month, three months back",
            firstDate.SelectedDate == new DateTime(2026, 9, 1) && lastDate.SelectedDate == new DateTime(2026, 9, 30),
            firstDate.SelectedDate + " to " + lastDate.SelectedDate);
        Check("under the sources: the chosen one in three lines, and where the rest is said",
            TextOf(sourceNote).Contains("Covers: " + S("power").Coverage) && TextOf(sourceNote).Contains("Cells: " + S("power").Cells)
            && TextOf(sourceNote).Contains("Period: " + S("power").Period) && TextOf(sourceNote).Contains("Tab 2 says"),
            TextOf(sourceNote));
        Check("at the foot of the window: whose data the chosen source's are, with a link to the provider's page",
            TextOf(credit) == "Data from " + S("power").Provider + ". See " + S("power").Links[0].Label
            && credit.Inlines.OfType<Hyperlink>().Count() == 1, TextOf(credit));
        Check("by the button that starts a run: the number of requests, which is not counted until the request is checked",
            requestsText.Text == WindPlan.NotCountedYet && planText.Visibility != Visibility.Visible, requestsText.Text);
        Check("at rest no run is going, so the window closes without a question; the question it would ask in a run",
            (bool)panelType.GetProperty("IsRunning", Members).GetValue(panel) == false
            && ((string)panelType.GetField("CloseQuestion", Members).GetValue(null)).Contains("Stop the run and close?")
            && ((string)panelType.GetField("CloseQuestion", Members).GetValue(null)).Contains("nothing more is asked of the provider's server"));
        Check("the limits open on the engine's numbers: the most requests is that of the source the window opens on, NASA "
            + "POWER's 2,500, and its box says each source's number and the most it may be set to",
            Named<TextBox>("MaxGbBox").Text == "2" && Named<TextBox>("MaxRequestsBox").Text == "2500"
            && ((string)Named<TextBox>("MaxRequestsBox").ToolTip).Contains("cannot be set above 2,500")
            && ((string)Named<TextBox>("MaxRequestsBox").ToolTip).Contains("120 for gridMET's and NOAA's servers")
            && ((string)Named<TextBox>("MaxRequestsBox").ToolTip).Contains("2,500 for NASA POWER's data store"),
            Named<TextBox>("MaxRequestsBox").Text + " | " + (string)Named<TextBox>("MaxRequestsBox").ToolTip);

        // ---- every tab at the sizes the window can have. The room inside the window: its size less the
        // title bar (about 34) and the border.
        (string what, double w, double h, bool laptop)[] sizes =
        {
            ("fitted to a laptop's screen (940 by 656)", 938, 620, true),
            ("the smallest it can be made (780 by 600)", 778, 564, false),
            ("as it opens (940 by 720)", 938, 684, false),
            ("on a large monitor (1900 by 1040)", 1898, 1004, false),
        };
        string[] tabNames = { "Where and when", "The source and the file", "Get the data" };
        Check("the window has three tabs, and none for an account: no source needs one",
            tabs.Items.Count == 3 && tabs.Items.OfType<TabItem>().Select(t => (string)t.Header).SequenceEqual(
                new[] { "1. Where and when", "2. The source and the file", "3. Get the data" })
            && !AllText(panel).ToLowerInvariant().Contains("password"));
        foreach (string key in new[] { "power", "quikscat" })
        {
            SourceButton(key).IsChecked = true;             // the source with the least to say, and one with the most
            foreach (var s in sizes)
            {
                for (int tab = 0; tab < tabs.Items.Count; tab++)
                {
                    tabs.SelectedIndex = tab;
                    Layout(host, s.w, s.h);
                    string where = S(key).Name + ", " + s.what + ", tab " + (tab + 1) + " (" + tabNames[tab] + ")";
                    Point corner = FarCorner(close, host);
                    Check(where + ": the Close button and the line of the provider are in view",
                        corner.X <= s.w + 0.5 && corner.Y <= s.h + 0.5 && close.ActualHeight >= 18
                        && credit.ActualHeight >= 12 && FarCorner(credit, host).Y <= s.h,
                        string.Format("Close ends at {0:0}, {1:0}", corner.X, corner.Y));
                    var wide = new List<string>();
                    Walk(panel, d =>
                    {
                        if (d is FrameworkElement fe && (fe is Button || fe is TextBox || fe is ComboBox || fe is DatePicker
                            || fe is CheckBox || fe is RadioButton) && Shown(fe, panel) && fe.ActualWidth > 0)
                        {
                            double right = FarCorner(fe, host).X;
                            if (right > s.w + 0.5) wide.Add((string.IsNullOrEmpty(fe.Name) ? fe.GetType().Name : fe.Name) + " to " + right.ToString("0"));
                        }
                    });
                    Check(where + ": no button or box runs off the right edge", wide.Count == 0, string.Join(", ", wide));
                    var scroll = ((TabItem)tabs.Items[tab]).Content as ScrollViewer;
                    if (scroll != null)
                    {
                        Console.WriteLine("NOTE " + where + ": " + string.Format("content {0:0} high in {1:0}", scroll.ExtentHeight,
                            scroll.ViewportHeight) + (scroll.ScrollableHeight < 1 ? "" : " (it scrolls)"));
                    }
                    else
                    {
                        double bottom = FarCorner(log, host).Y, tabsBottom = FarCorner(tabs, host).Y;
                        Check(where + ": the report has room to be read, and nothing is cut off under it",
                            log.ActualHeight >= (s.laptop ? 150 : 110) && bottom <= tabsBottom + 0.5,
                            string.Format("report {0:0} high, ends at {1:0} of {2:0}", log.ActualHeight, bottom, tabsBottom));
                    }
                }
            }
        }

        // ---- pictures of the tabs at the laptop size, to be looked at: dotnet run ... -- render <folder>
        if (_renderTo != null)
        {
            Directory.CreateDirectory(_renderTo);
            foreach (string key in new[] { "power", "gridmet", "quikscat" })
            {
                SourceButton(key).IsChecked = true;
                for (int tab = 0; tab < tabs.Items.Count; tab++)
                {
                    tabs.SelectedIndex = tab;
                    Layout(host, 938, 620);
                    var picture = new System.Windows.Media.Imaging.RenderTargetBitmap(938, 620, 96, 96, PixelFormats.Pbgra32);
                    picture.Render(host);
                    var png = new System.Windows.Media.Imaging.PngBitmapEncoder();
                    png.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(picture));
                    using (FileStream f = File.Create(Path.Combine(_renderTo, "wind_" + key + "_tab" + (tab + 1) + ".png")))
                    {
                        png.Save(f);
                    }
                }
            }
            Console.WriteLine("NOTE pictures of the tabs written to " + _renderTo);
        }

        // ---- a long message under the tabs takes its room from the report, not from the buttons
        SourceButton("power").IsChecked = true;
        tabs.SelectedIndex = 2;
        status.Text = string.Join(" ", Enumerable.Repeat("Under Limits on tab 3, the most requests of one run must be a whole "
            + "number from 1 to 2,500.", 3));
        status.Visibility = Visibility.Visible;
        Layout(host, 778, 564);
        Check("the smallest window with a three-line message: the report still has room, and Close is in view",
            log.ActualHeight >= 110 && FarCorner(close, host).Y <= 564.5 && status.ActualHeight > 30,
            string.Format("report {0:0} high, message {1:0} high", log.ActualHeight, status.ActualHeight));
        status.Visibility = Visibility.Collapsed;
        status.Text = "";

        // ---- everything follows the source and the time step
        tabs.SelectedIndex = 0;
        SourceButton("quikscat").IsChecked = true;
        Layout(host, 938, 620);
        Check("QuikSCAT chosen: all three time steps can be chosen, and no line says why not",
            steps.All(b => b.IsEnabled) && stepNotes.All(n => n.Visibility != Visibility.Visible)
            && (string)steps.Single(b => b.IsChecked == true).Tag == "Daily");
        Check("... the dates, which the user has not touched, move to a month the source has: the same month a year before "
            + "its last", firstDate.SelectedDate == new DateTime(2008, 11, 1) && lastDate.SelectedDate == new DateTime(2008, 11, 30),
            firstDate.SelectedDate + " to " + lastDate.SelectedDate);
        Check("... the note of the dates says what days the server holds, and that the source is historic; so do the three "
            + "lines under the sources", datesNote.Text == "The server holds QuikSCAT from 21 July 1999 to 21 November 2009. It is a "
                + "historic source: no newer values will come."
            && TextOf(sourceNote).Contains(S("quikscat").Coverage) && TextOf(sourceNote).Contains("HISTORIC"), datesNote.Text);
        Check("... and the foot of the window names NOAA, with no link: QuikSCAT has no page that answers",
            TextOf(credit) == "Data from " + S("quikscat").Provider + "." && !credit.Inlines.OfType<Hyperlink>().Any(), TextOf(credit));
        SourceButton("metop-c").IsChecked = true;
        Check("... for ASCAT Metop-C it links to NOAA's page for the ASCAT winds", TextOf(credit) == "Data from "
            + S("metop-c").Provider + ". See " + S("metop-c").Links[0].Label && credit.Inlines.OfType<Hyperlink>().Count() == 1
            && datesNote.Text == "ASCAT Metop-C begins on 3 September 2021.", TextOf(credit) + " | " + datesNote.Text);
        SourceButton("quikscat").IsChecked = true;
        StepButton("3-day").IsChecked = true;
        tabs.SelectedIndex = 1;
        Layout(host, 938, 620);
        string page = AllText((DependencyObject)((TabItem)tabs.Items[1]).Content);
        WindSource qs = S("quikscat");
        Check("tab 2 says of the chosen source everything the engine says of it",
            new[] { qs.Label, qs.Coverage, qs.Cells, qs.Period, qs.Kind, qs.Direction, qs.Steadiness, qs.Days, qs.Asked, qs.Terms,
                qs.Citation }.All(page.Contains) && facts.Children.Count == 10
            && Named<TextBlock>("LinksLine").Visibility != Visibility.Visible, facts.Children.Count + " rows");
        Check("... and lists the variables of a file of that source and time step, each with what it is there, and what a "
            + "time step of the file is", variables.Children.Count == 5
            && qs.Variables("3-day").All(v => page.Contains(v.Code) && page.Contains(v.Note))
            && page.Contains("Wind steadiness at 10 m (a ratio, no units).") && page.Contains("Wind direction at 10 m (units: degree).")
            && page.Contains(qs.TimeNote("3-day")) && qs.TimeNote("3-day").Contains("three days")
            && page.Contains("What the file holds: QuikSCAT, 3-day time step"), variables.Children.Count + " variables");
        Check("... with which way each direction runs said above them: the components where the air is GOING, the direction "
            + "where the wind comes FROM", page.Contains("where the air is GOING") && page.Contains("the direction the wind comes FROM"));
        tabs.SelectedIndex = 0;
        Layout(host, 938, 620);
        Check("... by the 3-day step the note of the dates says how the steps are counted",
            datesNote.Text.Contains("counted in threes from the first day"), datesNote.Text);

        SourceButton("gridmet").IsChecked = true;
        Layout(host, 938, 620);
        Check("gridMET chosen while the 3-day step was: that step cannot be chosen any more, the window goes to the daily one, "
            + "and the line under the 3-day button says why", !StepButton("3-day").IsEnabled && StepButton("3-day").IsChecked != true
            && StepButton("Daily").IsChecked == true && StepNote("3-day").Visibility == Visibility.Visible
            && StepNote("3-day").Text == S("gridmet").WhyNot("3-day"), StepNote("3-day").Text);
        Check("... the dates move to the month three months back again", firstDate.SelectedDate == new DateTime(2026, 9, 1)
            && lastDate.SelectedDate == new DateTime(2026, 9, 30));
        tabs.SelectedIndex = 1;
        Layout(host, 938, 620);
        page = AllText((DependencyObject)((TabItem)tabs.Items[1]).Content);
        Check("... tab 2: a day of gridMET has no steadiness, its eastward and northward wind are marked as worked out by the "
            + "tool, and what its values are is said in gridMET's own terms",
            variables.Children.Count == 4 && !page.Contains("steady10") && page.Contains("Worked out by this tool from gridMET's mean wind speed")
            && page.Contains(S("gridmet").Kind) && page.Contains("32 km") && page.Contains(S("gridmet").Steadiness)
            && page.Contains("CC0") && page.Contains("Pages of the provider: gridMET")
            && Named<TextBlock>("LinksLine").Inlines.OfType<Hyperlink>().Count() == 1);
        tabs.SelectedIndex = 0;
        StepButton("Monthly").IsChecked = true;
        tabs.SelectedIndex = 1;
        Layout(host, 938, 620);
        page = AllText((DependencyObject)((TabItem)tabs.Items[1]).Content);
        Check("... by the month gridMET has one, and the tab says what it measures there",
            variables.Children.Count == 5 && page.Contains("steady10") && page.Contains("FROM DAY TO DAY only"));

        // dates the user gave are never moved by the window
        tabs.SelectedIndex = 0;
        StepButton("Daily").IsChecked = true;
        firstDate.SelectedDate = new DateTime(2005, 3, 1);
        lastDate.SelectedDate = new DateTime(2005, 3, 5);
        SourceButton("quikscat").IsChecked = true;
        SourceButton("power").IsChecked = true;
        Check("dates the user gave stay as given, whatever source is chosen after", firstDate.SelectedDate == new DateTime(2005, 3, 1)
            && lastDate.SelectedDate == new DateTime(2005, 3, 5));

        // ---- tab 3 counts the requests by itself, as a look that reaches nobody
        var asked = new List<string>();
        string summary = "{\"planned_only\": true, \"periods\": 5, \"first\": \"2005-03-01\", \"last\": \"2005-03-05\", \"requests\": 8, "
            + "\"cols\": 5, \"rows\": 5, \"bytes_before_compression\": 2500, \"expected_seconds\": 6, \"time_step\": \"Daily\", "
            + "\"source_name\": \"NASA POWER\", \"requests_at_most\": false, \"download_bytes\": 4500000, "
            + "\"download_why\": \"NASA POWER's store is read in whole objects, and one object holds about 16 years of days "
            + "for a block of 15 by 15 cells. The tool keeps the days and cells of the request and discards the rest.\", "
            + "\"pace\": \"four at a time\", \"asked_of\": \"NASA POWER's data store\", "
            + "\"fewer\": \"A smaller study area would take fewer requests. The dates matter little: one object holds many years.\"}";
        string[] warned = { "NASA POWER may not hold the newest days yet." };
        string[] refused = new string[0];
        bool fail = false;
        Func<string, Task<(string, string[], string[])>> standIn = words =>
        {
            asked.Add(words);
            if (fail)
            {
                throw new InvalidOperationException("There is no active map view.");
            }
            return Task.FromResult((summary, warned, refused));
        };
        panelType.GetProperty("LookStandIn", Members).SetValue(panel, standIn);
        string Report() => new TextRange(log.Document.ContentStart, log.Document.ContentEnd).Text.Trim();
        bool Running() => (bool)panelType.GetProperty("IsRunning", Members).GetValue(panel);
        var limits = Named<Expander>("LimitsBox");
        tabs.SelectedIndex = 2;
        Pump();
        Check("tab 3 opened on a request that is not complete (no rectangle typed): the line by the buttons says what is "
            + "missing; no message is put up, nothing is written to the report, and the tool is not run",
            requestsText.Text == WindPlan.NotCountedBecause("Type the four edges of the rectangle on tab 1, in decimal degrees: "
                + "west, south, east and north.") && status.Visibility != Visibility.Visible && Report().Length == 0
            && planText.Visibility != Visibility.Visible && asked.Count == 0 && !Running()
            && Named<Button>("GetButton").IsEnabled && Named<Button>("CheckButton").IsEnabled, requestsText.Text);
        tabs.SelectedIndex = 0;
        Named<TextBox>("WestBox").Text = "-112.5";
        Named<TextBox>("SouthBox").Text = "35";
        Named<TextBox>("EastBox").Text = "-111";
        Named<TextBox>("NorthBox").Text = "36.5";
        log.Document.Blocks.Add(new Paragraph(new Run("the report of an earlier run")));
        Named<TextBlock>("ProgressText").Text = "Done.";
        Check("the rectangle typed, on another tab: nothing has been checked yet", asked.Count == 0);
        tabs.SelectedIndex = 2;
        Pump();
        Layout(host, 938, 620);
        Check("tab 3 opened on a complete request: the request is checked by itself, once, as a look (the stand-in for the "
            + "tool is handed the choices of tab 1 and the limits: fixed names, dates and numbers)",
            asked.Count == 1 && asked[0] == S("power").Label + "|Daily|2005-03-01|2005-03-05|-112.5 35 -111 36.5|2|2500|look",
            string.Join(" || ", asked));
        Check("... the number of requests is by the buttons, with one line on the request and what the look warned of",
            requestsText.Text == "Requests: 8. This run asks NASA POWER's data store 8 times, four at a time (less than a minute "
                + "in all, as a rough figure). The download is about 4.3 MB, much more than the file will hold: NASA POWER's "
                + "store is read in whole objects, and one object holds about 16 years of days for a block of 15 by 15 cells. "
                + "The tool keeps the days and cells of the request and discards the rest."
            && planText.Visibility == Visibility.Visible
            && planText.Text.StartsWith("As checked: 5 time steps (2005-03-01 to 2005-03-05) on 5 by 5 cells.", StringComparison.Ordinal)
            && planText.Text.Contains("Note: NASA POWER may not hold the newest days yet."), requestsText.Text + " || " + planText.Text);
        Check("... the report of the earlier run is as it was, and so is the line under the bar; no message is put up, the "
            + "limits stay closed, and the buttons can be used", Report() == "the report of an earlier run"
            && Named<TextBlock>("ProgressText").Text == "Done." && status.Visibility != Visibility.Visible && !Running()
            && !limits.IsExpanded && Named<Button>("GetButton").IsEnabled && Named<Button>("CheckButton").IsEnabled
            && !Named<Button>("CancelButton").IsEnabled, Report());
        Check("... with those lines the report still has room at the laptop size", log.ActualHeight >= 110
            && FarCorner(log, host).Y <= FarCorner(tabs, host).Y + 0.5, string.Format("report {0:0} high", log.ActualHeight));
        tabs.SelectedIndex = 1;
        tabs.SelectedIndex = 2;
        Pump();
        Check("opened again with nothing changed: what was checked still holds, and nothing is checked a second time",
            asked.Count == 1 && planText.Visibility == Visibility.Visible);
        tabs.SelectedIndex = 0;
        StepButton("Monthly").IsChecked = true;
        Check("a choice changed on another tab: what was checked is forgotten",
            requestsText.Text == WindPlan.NotCountedYet && planText.Visibility != Visibility.Visible && asked.Count == 1);
        tabs.SelectedIndex = 2;
        Pump();
        Check("... and tab 3, opened again, checks the new request", asked.Count == 2
            && asked[1] == S("power").Label + "|Monthly|2005-03-01|2005-03-05|-112.5 35 -111 36.5|2|2500|look", asked.Last());
        Named<TextBox>("MaxRequestsBox").Text = "500";
        Check("a limit typed on tab 3 itself: what was checked is forgotten at once", requestsText.Text == WindPlan.NotCountedYet);
        tabs.SelectedIndex = 0;
        tabs.SelectedIndex = 2;
        Pump();
        Check("... and the next look is handed the new limit", asked.Count == 3 && asked[2].EndsWith("|2|500|look"), asked.Last());

        // what the window refuses by itself, before the tool has to: said by the buttons, and the tool is not run
        string Refusal(Action change)
        {
            tabs.SelectedIndex = 0;
            change();
            int before = asked.Count;
            tabs.SelectedIndex = 2;
            Pump();
            return asked.Count == before ? requestsText.Text : "(the tool was asked: " + asked.Last() + ")";
        }
        const string because = "Requests: not counted, because the request cannot be checked as it stands. ";
        string said = Refusal(() => Named<TextBox>("MaxRequestsBox").Text = "2501");
        Check("more than 2,500 requests as the limit: refused by the window, with why", said.StartsWith(because + "Under Limits on tab 3, "
            + "the most requests of one run must be a whole number from 1 to 2,500.", StringComparison.Ordinal)
            && said.Contains("several runs, on different days") && !limits.IsExpanded, said);
        said = Refusal(() => Named<TextBox>("MaxRequestsBox").Text = "0");
        Check("... and none at all", said.Contains("from 1 to 2,500"), said);
        said = Refusal(() => { Named<TextBox>("MaxRequestsBox").Text = "120"; Named<TextBox>("MaxGbBox").Text = "0"; });
        Check("a largest file of nothing", said.Contains("the largest output file allowed must be a number above 0"), said);
        Named<TextBox>("MaxGbBox").Text = "2";
        StepButton("Daily").IsChecked = true;
        said = Refusal(() => firstDate.SelectedDate = new DateTime(1980, 12, 31));
        Check("a first day before the source begins: the day it begins", said == because + "NASA POWER begins on 1 January 1981. "
            + "Give a first day on tab 1 that is no earlier.", said);
        said = Refusal(() => { firstDate.SelectedDate = new DateTime(2026, 12, 1); lastDate.SelectedDate = Today.AddDays(1); });
        Check("a last day after today", said == because + "The last day on tab 1 is after today.", said);
        said = Refusal(() => lastDate.SelectedDate = new DateTime(2026, 11, 30));
        Check("a last day before the first", said == because + "The last day on tab 1 is before the first day.", said);
        said = Refusal(() =>
        {
            SourceButton("quikscat").IsChecked = true;
            firstDate.SelectedDate = new DateTime(2009, 11, 1);
            lastDate.SelectedDate = new DateTime(2009, 11, 22);
        });
        Check("a last day after a historic source ends: the day it ends, and that no newer values will come",
            said == because + "QuikSCAT ends on 21 November 2009: it is a historic source, and no newer values will come. Give a "
                + "last day on tab 1 that is no later.", said);
        said = Refusal(() => { StepButton("3-day").IsChecked = true; lastDate.SelectedDate = new DateTime(2009, 11, 2); });
        Check("a 3-day step of two days", said == because + "A 3-day time step needs at least three days: give a last day on "
            + "tab 1 at least two days after the first.", said);
        int count = asked.Count;
        tabs.SelectedIndex = 0;
        StepButton("Monthly").IsChecked = true;
        firstDate.SelectedDate = new DateTime(1999, 7, 1);
        lastDate.SelectedDate = new DateTime(2009, 11, 30);
        tabs.SelectedIndex = 2;
        Pump();
        Check("by the month, any day of the source's first and last month will do: the request goes to the tool",
            asked.Count == count + 1 && asked.Last() == S("quikscat").Label + "|Monthly|1999-07-01|2009-11-30|-112.5 35 -111 36.5|2|120|look",
            asked.Last());
        said = Refusal(() => lastDate.SelectedDate = new DateTime(2009, 12, 1));
        Check("... and the month after its last is refused", said.StartsWith(because + "QuikSCAT ends on 21 November 2009", StringComparison.Ordinal), said);
        said = Refusal(() => { lastDate.SelectedDate = new DateTime(2009, 11, 30); Named<TextBox>("EastBox").Text = "-113"; });
        Check("a rectangle whose east edge is west of its west edge", said.StartsWith(because + "The rectangle on tab 1 needs a west "
            + "edge less than its east edge", StringComparison.Ordinal), said);
        Named<TextBox>("EastBox").Text = "-111";

        // what the tool refuses, and a look that cannot be made
        refused = new[] { "The study area is outside the cells of QuikSCAT." };
        tabs.SelectedIndex = 0;
        tabs.SelectedIndex = 2;
        Pump();
        Check("a request the tool refuses: the line by the buttons gives the tool's own reason, and nothing else moves",
            requestsText.Text == WindPlan.NotCountedBecause(refused[0]) && planText.Visibility != Visibility.Visible
            && status.Visibility != Visibility.Visible && Report() == "the report of an earlier run" && !Running()
            && Named<Button>("GetButton").IsEnabled, requestsText.Text);
        fail = true;
        tabs.SelectedIndex = 1;
        tabs.SelectedIndex = 2;
        Pump();
        Check("... it is tried again when the tab is opened again; a look that cannot be made at all says why, the same way",
            requestsText.Text == WindPlan.NotCountedBecause("There is no active map view.") && !Running()
            && Named<Button>("CheckButton").IsEnabled, requestsText.Text);
        panelType.GetProperty("LookStandIn", Members).SetValue(panel, null);

        // ---- the output name moves on after a run that ended well
        string folder = Path.Combine(Path.GetTempPath(), "wind_window_test_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try
        {
            string mine = Path.Combine(folder, "north_sea.nc");
            File.WriteAllText(mine, "a file a run wrote");
            var output = Named<TextBox>("OutputBox");
            output.Text = mine;
            MethodInfo move = panelType.GetMethod("MoveOutputOn", Members);
            string next = (string)move.Invoke(panel, new object[] { mine });
            Check("after a run that ended well the output name moves on, so that another run does not replace the file: a "
                + "name the user gave starts a series of its own", next == Path.Combine(folder, "north_sea_2.nc") && output.Text == next, next ?? "(null)");
            File.WriteAllText(next, "another");
            string third = (string)move.Invoke(panel, new object[] { next });
            Check("... and goes on with it", third == Path.Combine(folder, "north_sea_3.nc") && output.Text == third, third ?? "(null)");
            output.Text = Path.Combine(folder, "typed_meanwhile.nc");
            Check("... a name the user put in the box while the run was going is left alone",
                (string)move.Invoke(panel, new object[] { third }) == null && output.Text.EndsWith("typed_meanwhile.nc"));
        }
        finally
        {
            Directory.Delete(folder, true);
        }

        // ---- a study area layer that is no longer in the active map is NAMED (the independent review's fault 102)
        {
            Type choiceType = asm.GetType("WildlifeTools.OnlineData.Gbif.GbifActions+AreaChoice", true);
            Func<int, string, object, object> choice = (kind, label, layer) =>
            {
                object c = Activator.CreateInstance(choiceType, true);
                choiceType.GetProperty("Kind").SetValue(c, kind);
                choiceType.GetProperty("Label").SetValue(c, label);
                choiceType.GetProperty("Note").SetValue(c, "note of " + label);
                choiceType.GetProperty("Layer").SetValue(c, layer);
                return c;
            };
            Func<object[], object> listOf = items =>
            {
                var list = (System.Collections.IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(choiceType));
                foreach (object item in items)
                {
                    list.Add(item);
                }
                return list;
            };
            MethodInfo fillAreas = panelType.GetMethod("FillAreas", Members);
            var areaBox = Named<ComboBox>("AreaBox");
            var areaNote = Named<TextBlock>("AreaNote");
            object parks = new object(), roads = new object();
            const int extentKind = 1, layerKind = 2;
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Parks", parks), choice(layerKind, "Roads", roads) }) });
            areaBox.SelectedIndex = 1;
            Check("study area: a layer the user chose is the study area", (areaBox.SelectedItem?.ToString() ?? "") == "Parks"
                && areaNote.Text == "note of Parks", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Roads", roads), choice(layerKind, "Parks", parks) }) });
            Check("... and stays so while the layer is in the active map, with no note about it",
                (areaBox.SelectedItem?.ToString() ?? "") == "Parks" && areaNote.Text == "note of Parks", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Rivers", new object()) }) });
            Check("... a layer that is no longer in the active map is named, with the study area that took its place",
                areaNote.Text == "The study area \"Parks\" is not in the map that is active now, so the study area is now "
                + "\"The current map extent\". note of The current map extent", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Rivers", new object()) }) });
            Check("... and the note stays until the user chooses a study area",
                areaNote.Text.StartsWith("The study area \"Parks\" is not in the map that is active now", StringComparison.Ordinal),
                areaNote.Text);
            areaBox.SelectedIndex = 1;
            Check("... which ends it", (areaBox.SelectedItem?.ToString() ?? "") == "Rivers" && areaNote.Text == "note of Rivers",
                areaNote.Text);
            areaBox.SelectedIndex = areaBox.Items.Count - 1;      // the typed rectangle again, for what follows
        }

        // ---- the most requests of a run is the source's own until a number is typed (Jeff, 30 December 2026).
        // (The request of QuikSCAT above went to the tool with 120, where the window had opened on NASA POWER's 2,500.)
        TextBox mostBox = Named<TextBox>("MaxRequestsBox");
        // (This suite typed 500, 2501, 0 and 120 into the box above, and the typed 120 was rightly kept through the
        // changes of source since. Emptying the box gives it back to the source.)
        string typedEarlier = mostBox.Text;
        mostBox.Text = "";
        SourceButton("gridmet").IsChecked = true;
        string ofGridmet = mostBox.Text;
        SourceButton("power").IsChecked = true;
        string ofPower = mostBox.Text;
        Check("the box of the most requests follows the source: 120 for a server that is asked one request at a time, 2,500 "
            + "for NASA POWER's data store", typedEarlier == "120" && ofGridmet == "120" && ofPower == "2500",
            typedEarlier + " " + ofGridmet + " " + ofPower);
        mostBox.Text = "300";                                   // as typed
        SourceButton("gridmet").IsChecked = true;
        string typedOfGridmet = mostBox.Text;
        SourceButton("power").IsChecked = true;
        Check("... a number that was typed is never changed by a change of source",
            typedOfGridmet == "300" && mostBox.Text == "300", typedOfGridmet + " " + mostBox.Text);
        mostBox.Text = "";                                      // emptied
        SourceButton("gridmet").IsChecked = true;
        string emptiedOfGridmet = mostBox.Text;
        SourceButton("power").IsChecked = true;
        Check("... and a box that was emptied follows the source again", emptiedOfGridmet == "120" && mostBox.Text == "2500",
            emptiedOfGridmet + " " + mostBox.Text);

        // ---- the list of the engine missing: the window says so and offers nothing to run
        PropertyInfo catalogFile = panelType.GetProperty("CatalogFile", Members);
        catalogFile.SetValue(null, Path.Combine(Path.GetTempPath(), "no_such_folder_" + Guid.NewGuid().ToString("N"), "nothing.json"));
        try
        {
            var bare = (FrameworkElement)Activator.CreateInstance(panelType);
            var bareStatus = (TextBlock)bare.FindName("StatusText");
            Check("without the engine's list the window says what is wrong, and neither checks nor runs",
                bareStatus.Visibility == Visibility.Visible && bareStatus.Text.Contains(WindCatalog.FileName)
                && bareStatus.Text.Contains("could not be read") && !((Button)bare.FindName("GetButton")).IsEnabled
                && !((Button)bare.FindName("CheckButton")).IsEnabled, bareStatus.Text);
        }
        finally
        {
            catalogFile.SetValue(null, null);
        }
    }

    private static int Run()
    {
        CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("en-US");
        CultureInfo.CurrentUICulture = CultureInfo.GetCultureInfo("en-US");
        string repo = Repo();
        if (repo == null)
        {
            Console.WriteLine("The repository was not found above " + AppContext.BaseDirectory);
            return 1;
        }
        CatalogChecks(repo);
        PanelChecks(repo);
        Console.WriteLine();
        Console.WriteLine("WindWindowTest: " + _passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }
}
