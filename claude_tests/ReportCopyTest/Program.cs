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

// The "Copy report" button of the Online Data windows (ReportCopy.cs), the
// read-only details box of the Movebank Animal Tracks window, and the
// captions of the LoCoH Parameter Explorer's selection check box, from the
// BUILT add-in DLL, outside ArcGIS Pro.
//
// Nothing here goes out of this computer: the panels are only constructed
// (no search, no sign-in, no Loaded event), and what "Copy report" would put
// on the clipboard is caught by the test instead, so the clipboard of the
// person at the computer is left as it is.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/ReportCopyTest [-- <folder for a picture of the details box>]

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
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

    /// <summary>Lets the dispatcher run (timers, text-changed events) for a while.</summary>
    private static void Pump(double seconds, Func<bool> done = null)
    {
        DateTime until = DateTime.UtcNow.AddSeconds(seconds);
        while (DateTime.UtcNow < until && (done == null || !done()))
        {
            var frame = new DispatcherFrame();
            Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background,
                new Action(() => frame.Continue = false));
            Dispatcher.PushFrame(frame);
            Thread.Sleep(15);
        }
    }

    private static void Click(Button b) => b.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));

    private static string Show(string s) => "[" + (s ?? "null").Replace("\r", "\\r").Replace("\n", "\\n") + "]";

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
        Assembly asm = Assembly.LoadFrom(dll);

        // ---- ReportCopy itself ---------------------------------------------------------------
        Type rc = asm.GetType("WildlifeTools.OnlineData.ReportCopy", true);
        var copied = new List<string>();
        bool clipboardWorks = true;
        rc.GetProperty("PutOnClipboard", Any).SetValue(null, new Func<string, bool>(text =>
        {
            copied.Add(text);
            return clipboardWorks;
        }));
        rc.GetProperty("FlashTime", Any).SetValue(null, TimeSpan.FromMilliseconds(120));
        string Plain(FlowDocument d) => (string)rc.GetMethod("PlainText", Any).Invoke(null, new object[] { d });

        Paragraph Para(double left, double top, params Inline[] inlines)
        {
            var p = new Paragraph { Margin = new Thickness(left, top, 0, 0) };
            foreach (Inline i in inlines) p.Inlines.Add(i);
            return p;
        }
        var doc = new FlowDocument();
        doc.Blocks.Add(Para(16, 0, new Run("\u2022  First item")));
        doc.Blocks.Add(Para(34, 0, new Run("a detail of it")));
        doc.Blocks.Add(new Paragraph());                                         // empty: not a line
        doc.Blocks.Add(Para(16, 8, new Run("\u2022  Second item")));
        var link = new Hyperlink(new Run("the dataset")) { NavigateUri = new Uri("https://example.org/x") };
        doc.Blocks.Add(Para(16, 8, new Run("See "), link, new Run(".")));
        var bare = new Hyperlink(new Run("https://example.org/y")) { NavigateUri = new Uri("https://example.org/y") };
        doc.Blocks.Add(Para(34, 0, bare));
        string want = "\u2022  First item" + NL + "    a detail of it" + NL + NL + "\u2022  Second item" + NL + NL
            + "See the dataset (https://example.org/x)." + NL + "    https://example.org/y" + NL;
        Check("a report as plain text: a blank line between items, details indented, a link's address after its words",
            Plain(doc) == want, Plain(doc) == want ? "" : Show(Plain(doc)));
        Check("an empty report is empty text", Plain(new FlowDocument()) == "");

        var box = new RichTextBox { IsReadOnly = true };
        var button = new Button { Content = "Copy report" };
        rc.GetMethod("Attach", Any).Invoke(null, new object[] { button, box });
        Check("the button is greyed out while the box is empty", !button.IsEnabled);
        box.Document.Blocks.Clear();
        box.Document.Blocks.Add(Para(16, 0, new Run("\u2022  One line")));
        Pump(0.3, () => button.IsEnabled);
        Check("the button can be clicked once the box holds text", button.IsEnabled);
        Click(button);
        Check("a click copies the whole report", copied.Count == 1 && copied[0] == "\u2022  One line" + NL,
            copied.Count == 1 ? Show(copied[0]) : copied.Count + " copies");
        Check("the button says Copied", (button.Content as string) == "Copied", button.Content + "");
        Pump(1.5, () => (button.Content as string) == "Copy report");
        Check("and then reads as before", (button.Content as string) == "Copy report", button.Content + "");
        clipboardWorks = false;
        Click(button);
        Check("when the clipboard cannot be written the button says so", (button.Content as string) == "Could not copy");
        Pump(1.5, () => (button.Content as string) == "Copy report");
        clipboardWorks = true;
        box.Document.Blocks.Clear();
        Pump(0.3, () => !button.IsEnabled);
        Check("the button is greyed out again when the report is cleared", !button.IsEnabled);

        // ---- the report box of each window -----------------------------------------------------
        FrameworkElement movebank = null;
        foreach (string typeName in new[]
        {
            "WildlifeTools.OnlineData.Movebank.MovebankPanel", "WildlifeTools.OnlineData.Gbif.GbifPanel",
            "WildlifeTools.OnlineData.INaturalist.INatPanel", "WildlifeTools.OnlineData.BurnSeverity.BurnPanel",
        })
        {
            string shortName = typeName.Substring(typeName.LastIndexOf('.') + 1);
            Type type = asm.GetType(typeName, true);
            var panel = (FrameworkElement)Activator.CreateInstance(type);
            if (shortName == "MovebankPanel") movebank = panel;
            var log = (RichTextBox)panel.FindName("LogBox");
            var copy = (Button)panel.FindName("CopyReportButton");
            Check(shortName + ": the report box is read-only and has a Copy report button",
                log != null && log.IsReadOnly && copy != null && (copy.Content as string) == "Copy report");
            if (log == null || copy == null) continue;
            Check(shortName + ": the button is greyed out before there is a report", !copy.IsEnabled);
            MethodInfo logLine = type.GetMethod("Log", Any, null, new[] { typeof(string) }, null);
            logLine.Invoke(panel, new object[] { "The points were written." });
            logLine.Invoke(panel, new object[] { "    1,234 points of 5 animals" });
            logLine.Invoke(panel, new object[] { "How to cite the data." });
            Pump(0.3, () => copy.IsEnabled);
            copied.Clear();
            Click(copy);
            string expect = "\u2022  The points were written." + NL + "    1,234 points of 5 animals" + NL + NL
                + "\u2022  How to cite the data." + NL;
            Check(shortName + ": Copy report copies the report as the box shows it",
                copied.Count == 1 && copied[0] == expect, copied.Count == 1 ? Show(copied[0]) : copied.Count + " copies");
            Pump(1.5, () => (copy.Content as string) == "Copy report");
        }

        // ---- the details box of the Movebank window --------------------------------------------
        Type mb = movebank.GetType();
        var detail = (RichTextBox)movebank.FindName("DetailBox");
        var copyDetail = (Button)movebank.FindName("CopyDetailButton");
        string DetailText() => (string)mb.GetMethod("DetailText", Any).Invoke(movebank, null);
        string Shown() => new TextRange(detail.Document.ContentStart, detail.Document.ContentEnd).Text;
        Check("Movebank: the details are one read-only box", detail != null && detail.IsReadOnly);
        Check("Movebank: with nothing selected the box says what to click, and there is nothing to copy",
            Shown().StartsWith("Click a dataset in the list") && !copyDetail.IsEnabled && DetailText() == "", Show(Shown()));
        mb.GetMethod("ShowDetail", Any).Invoke(movebank, new object[]
        {
            "Barn owls of the test valley", "Tyto furcata   29 animals   34,012 locations   GPS   License: CC0   DOI 10.0000/test",
            "Looking up its files...", "Cite as: Someone (2026) Barn owls of the test valley.",
            "Authors: Someone; Someone Else" + NL + "Published: 2026-01-02" + NL + "Keywords: barn owl; test",
            "A made-up summary of a made-up study, long enough to wrap onto a second line of the box so that the "
            + "picture shows how wrapped text looks.",
        });
        string details = "Barn owls of the test valley" + NL
            + "Tyto furcata   29 animals   34,012 locations   GPS   License: CC0   DOI 10.0000/test" + NL
            + "Looking up its files..." + NL + NL
            + "Cite as: Someone (2026) Barn owls of the test valley." + NL + NL
            + "Authors: Someone; Someone Else" + NL + "Published: 2026-01-02" + NL + "Keywords: barn owl; test" + NL + NL
            + "A made-up summary of a made-up study, long enough to wrap onto a second line of the box so that the "
            + "picture shows how wrapped text looks." + NL;
        Check("Movebank: the details as text, in groups with a blank line between them", DetailText() == details,
            DetailText() == details ? "" : Show(DetailText()));
        Check("Movebank: the title is set in heavier type",
            ((Paragraph)detail.Document.Blocks.FirstBlock).FontWeight == FontWeights.SemiBold);
        Check("Movebank: with a dataset shown, Copy report can be clicked", copyDetail.IsEnabled);
        Block first = detail.Document.Blocks.FirstBlock;
        mb.GetMethod("SetDetailFiles", Any).Invoke(movebank, new object[] { "Files to fetch: 1 data file (3 MB)." });
        Check("Movebank: the sentence about the files is put in place without redrawing the box",
            ReferenceEquals(first, detail.Document.Blocks.FirstBlock)
            && DetailText() == details.Replace("Looking up its files...", "Files to fetch: 1 data file (3 MB)."));
        copied.Clear();
        Click(copyDetail);
        Check("Movebank: Copy report copies the details", copied.Count == 1 && copied[0] == DetailText());
        Pump(1.5, () => (copyDetail.Content as string) == "Copy report");
        if (outDir != null)
        {
            Directory.CreateDirectory(outDir);
            var host = new Border { Background = Brushes.White, Child = movebank, Width = 1020, Height = 740 };
            Layout(host);
            Save(host, Path.Combine(outDir, "movebank_details_box.png"));
        }
        mb.GetMethod("NoDataset", Any).Invoke(movebank, null);
        Check("Movebank: with the selection gone the box says what to click again",
            Shown().StartsWith("Click a dataset in the list") && !copyDetail.IsEnabled && DetailText() == "");

        // ---- the LoCoH Parameter Explorer's check box ------------------------------------------
        Type win = asm.GetType("WildlifeTools.LocohParameterWindow", true);
        string Caption(long n) => (string)win.GetMethod("SelectionCaption", Any).Invoke(null, new object[] { n });
        Check("Explorer: with no selection the box says all the points are used",
            Caption(0) == "Use the selected points only (no points are selected in this layer, so all of them are used)", Caption(0));
        Check("Explorer: the box counts the selected points",
            Caption(1) == "Use the selected points only (1 point is selected in this layer)"
            && Caption(1234) == "Use the selected points only (" + 1234.ToString("N0") + " points are selected in this layer)",
            Caption(1234));
        Type res = asm.GetType("WildlifeTools.LocohSweepResult", true);
        string Phrase(int n, bool used, long selected)
        {
            object r = Activator.CreateInstance(res, true);
            res.GetField("N", Any).SetValue(r, n);
            res.GetField("UsedSelection", Any).SetValue(r, used);
            res.GetField("SelectedInLayer", Any).SetValue(r, selected);
            return (string)res.GetProperty("PointsPhrase", Any).GetValue(r);
        }
        Check("Explorer: the status line says which points were swept",
            Phrase(412, true, 412) == "412 selected points" && Phrase(3200, false, 0) == 3200.ToString("N0") + " points"
            && Phrase(3200, false, 412) == 3200.ToString("N0") + " points (all the points of the layer; 412 are selected)",
            Phrase(3200, false, 412));
    }

    private static void Layout(FrameworkElement host)
    {
        for (int pass = 0; pass < 3; pass++)
        {
            host.Measure(new Size(host.Width, host.Height));
            host.Arrange(new Rect(0, 0, host.Width, host.Height));
            host.UpdateLayout();
        }
    }

    private static void Save(FrameworkElement host, string path)
    {
        const double Scale = 1.25;
        var bmp = new RenderTargetBitmap((int)Math.Ceiling(host.ActualWidth * Scale), (int)Math.Ceiling(host.ActualHeight * Scale),
            96 * Scale, 96 * Scale, PixelFormats.Pbgra32);
        bmp.Render(host);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using (FileStream fs = File.Create(path)) enc.Save(fs);
        Console.WriteLine(path);
    }
}
