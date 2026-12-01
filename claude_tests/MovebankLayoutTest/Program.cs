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

// The first tab of Movebank Animal Tracks at the sizes its window can have.
//
// Found by Jeff Jenness on 30 November 2026, with his monitor at 1366 by 768:
// the window was fitted to the screen (911 by 704), and the LIST OF DATASETS
// was gone. The notes above it and the details box below it, which had a fixed
// height, took all the room, and the list, which had "the rest", got none.
// A window that fits the screen but has lost the thing it is for does not
// fit. This test lays the panel out at that size and at others and measures
// the list and the details box.
//
// It sends nothing and signs in nowhere: the panel is made and laid out, no
// button is clicked, and the line that names the account (read by the panel
// from Windows Credential Manager) is never printed.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/MovebankLayoutTest

using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private static int _passed, _failed;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length == 0 ? "" : "  [" + detail + "]"));
    }

    private static int Main()
    {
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

    /// <summary>Where the bottom edge of an element is, measured down from the top of the host.</summary>
    private static double BottomIn(FrameworkElement element, Visual host)
    {
        return element.TransformToAncestor(host).Transform(new Point(0, element.ActualHeight)).Y;
    }

    private static void Walk(DependencyObject root, Action<DependencyObject> visit)
    {
        visit(root);
        int n = VisualTreeHelper.GetChildrenCount(root);
        for (int i = 0; i < n; i++) Walk(VisualTreeHelper.GetChild(root, i), visit);
    }

    /// <summary>True when neither the element nor anything around it, up to the panel, is hidden or collapsed.</summary>
    private static bool Shown(FrameworkElement element, DependencyObject top)
    {
        for (DependencyObject d = element; d != null; d = VisualTreeHelper.GetParent(d))
        {
            if (d is UIElement ui && ui.Visibility != Visibility.Visible) return false;
            if (ReferenceEquals(d, top)) break;
        }
        return true;
    }

    private static int Run()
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
        Assembly asm = Assembly.LoadFrom(dll);
        Type panelType = asm.GetType("WildlifeTools.OnlineData.Movebank.MovebankPanel", true);
        var panel = (FrameworkElement)Activator.CreateInstance(panelType);
        var host = new Border { Background = Brushes.White, Child = panel };
        var list = (DataGrid)panel.FindName("ResultsGrid");
        var box = (RichTextBox)panel.FindName("DetailBox");
        var choose = (Button)panel.FindName("ChooseButton");

        // The room inside the window: its size less the title bar (about 34)
        // and the border. 911 by 704 is the window of Jeff's picture; 860 by
        // 640 the smallest the window may be made on a screen that has room
        // for it; 1040 by 780 the size it opens at; the last a large monitor.
        (string what, double w, double h, double listAtLeast, double boxAtLeast)[] sizes =
        {
            ("fitted to a 1366 by 768 screen (911 by 704)", 909, 668, 80, 55),
            ("the smallest it can be made (860 by 640)", 858, 604, 70, 40),
            ("as it opens (1040 by 780)", 1038, 744, 100, 100),
            ("on a large monitor (1900 by 1040)", 1898, 1004, 300, 150),
        };
        foreach (var s in sizes)
        {
            Layout(host, s.w, s.h);
            double listH = list.ActualHeight, boxH = box.ActualHeight;
            double below = BottomIn(box, host) - s.h;          // more than 0: the box runs off the bottom
            string measured = string.Format("list {0:0} high, details box {1:0} high, {2}", listH, boxH,
                below > 0.5 ? string.Format("{0:0} of the box cut off at the bottom", below) : "nothing cut off");
            Check(s.what + ": the list of datasets has room for its header and three rows", listH >= s.listAtLeast, measured);
            Check(s.what + ": the details box can be read", boxH >= s.boxAtLeast, measured);
            Check(s.what + ": nothing is cut off at the bottom, and the buttons above the details are in view",
                below <= 0.5 && BottomIn(choose, host) <= s.h && choose.ActualHeight >= 20, measured);
        }

        // More room is shared evenly until the details box has its full
        // height (it had a fixed 218 with its heading), and then goes to the
        // list: on a large monitor the list is the taller of the two.
        Layout(host, 1898, 1004);
        Check("on a large monitor the list is taller than the details box",
            list.ActualHeight > box.ActualHeight, string.Format("{0:0} and {1:0}", list.ActualHeight, box.ActualHeight));

        // The other three Online Data windows, as they open on the same
        // laptop screen: no list on their first tab may be left without room
        // either. They are only made and laid out. No tab is changed and
        // nothing is clicked, so nothing is sent.
        foreach (string name in new[] { "Gbif.GbifPanel", "INaturalist.INatPanel", "BurnSeverity.BurnPanel" })
        {
            var other = (FrameworkElement)Activator.CreateInstance(asm.GetType("WildlifeTools.OnlineData." + name, true));
            var frame = new Border { Background = Brushes.White, Child = other };
            Layout(frame, 909, 668);
            var lists = new System.Collections.Generic.List<string>();
            int squeezed = 0;
            Walk(other, element =>
            {
                if (!(element is DataGrid) && !(element is ListBox) && !(element is ListView)) return;
                var fe = (FrameworkElement)element;
                if (!Shown(fe, other) || fe.ActualWidth < 1) return;
                lists.Add((string.IsNullOrEmpty(fe.Name) ? fe.GetType().Name : fe.Name) + " " + fe.ActualHeight.ToString("0"));
                if (fe.ActualHeight < 40) squeezed++;
            });
            Check(name + " on a 1366 by 768 screen: every list of its first tab has room", squeezed == 0,
                lists.Count == 0 ? "no list on the first tab" : string.Join(", ", lists));
        }

        Console.WriteLine();
        Console.WriteLine(_passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }
}
