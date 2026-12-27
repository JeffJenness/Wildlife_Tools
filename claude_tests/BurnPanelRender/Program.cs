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

// Draws the Burn Severity panel (MTBS, RAVG, BAER) to PNGs outside ArcGIS
// Pro, from the BUILT add-in DLL, driving it the way a user would: list
// fires by name and year, add more, uncheck some. Live requests to the
// Burn Severity Portal's fire catalog (internet needed); nothing is
// fetched and no bundle is requested.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/BurnPanelRender -- <output folder>
//
// With --offline it makes NO request: it checks the kept address of the bundle
// requests (in a settings folder of its own) and the line under the
// list (BurnPanel.SearchNote) and stops. With --dll <path> it loads that
// DLL in place of the built add-in (a compile-only DLL from obj will do).

using System;
using System.Collections.Generic;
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

    private static int Main(string[] args)
    {
        bool offline = args.Contains("--offline");
        int at = Array.IndexOf(args, "--dll");
        string dllGiven = at >= 0 && at + 1 < args.Length ? args[at + 1] : null;
        string outDir = args.Where((a, i) => !a.StartsWith("--") && (at < 0 || i != at + 1)).FirstOrDefault()
            ?? Directory.GetCurrentDirectory();
        if (!offline)
        {
            Directory.CreateDirectory(outDir);
        }
        int rc = 1;
        var t = new Thread(() =>
        {
            try { rc = Run(outDir, offline, dllGiven); }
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

    /// <summary>Lets the dispatcher run (async continuations, bindings) for a while.</summary>
    private static void Pump(double seconds, Func<bool> done = null)
    {
        DateTime until = DateTime.UtcNow.AddSeconds(seconds);
        while (DateTime.UtcNow < until && (done == null || !done()))
        {
            var frame = new DispatcherFrame();
            Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background,
                new Action(() => frame.Continue = false));
            Dispatcher.PushFrame(frame);
            Thread.Sleep(30);
        }
    }

    /// <summary>The kept address: the settings file, the line beside the box, and the box itself. No request.</summary>
    private static bool KeptAddress(Type panelType, Type settingsType, string own)
    {
        const string Maria = "maria@example.org";
        string file = Path.Combine(own, "burn_window.json");
        string Kept() => (string)settingsType.GetProperty("BundleEmail", Any)
            .GetValue(settingsType.GetMethod("Load", Any).Invoke(null, null));
        void Keep(string address)
        {
            object s = Activator.CreateInstance(settingsType, true);
            settingsType.GetProperty("BundleEmail", Any).SetValue(s, address);
            settingsType.GetMethod("Save", Any).Invoke(s, null);
        }
        string Note(bool ask, string email) => (string)panelType.GetMethod("BundleNote", Any)
            .Invoke(null, new object[] { ask, email });
        string Sent(bool ask, string email) => (string)panelType.GetMethod("AddressToSend", Any)
            .Invoke(null, new object[] { ask, email });
        var checks = new List<(string Name, bool Ok, string Got)>();
        void Check(string name, bool ok, string got = "") => checks.Add((name, ok, got));

        Check("the settings file is this program's own", (string)settingsType.GetProperty("FilePath", Any).GetValue(null) == file);
        Check("nothing is kept at first", Kept() == null && !File.Exists(file));
        Keep(Maria);
        Check("an address that is kept comes back", File.Exists(file) && Kept() == Maria, Kept());
        Keep("maria+fires@example.org");
        Check("an address with a plus sign comes back as it was", Kept() == "maria+fires@example.org", Kept());
        Keep("");
        Check("no address: the file is removed, and nothing is kept", !File.Exists(file) && Kept() == null);
        File.WriteAllText(file, "not json {");
        Check("a file that cannot be read: nothing is kept, and nothing fails", Kept() == null);
        File.WriteAllText(file, "{\"bundle_email\": \"maria@example.org; del /s *\"}");
        Check("text that is no address is not taken from the file", Kept() == null, Kept());
        File.WriteAllText(file, "{\"bundle_email\": \"" + new string('a', 300) + "@example.org\"}");
        Check("text too long for an address is not taken from the file", Kept() == null);
        File.WriteAllText(file, "{\"bundle_email\": 7}");
        Check("a number is not taken from the file", Kept() == null);
        File.Delete(file);

        Check("the line: nothing asked, no address", Note(false, "") == "No bundle is requested.", Note(false, ""));
        Check("the line: an address in the box and nothing asked",
            Note(false, Maria) == "No bundle is requested: check the box above.", Note(false, Maria));
        Check("the line: asked, no address yet", Note(true, " ").StartsWith("Give the address"), Note(true, " "));
        Check("the line: asked, with an address",
            Note(true, Maria) == "The portal will email a download link to this address.", Note(true, Maria));
        Check("the line: asked, with text that is no address", Note(true, "maria").Contains("does not look like"), Note(true, "maria"));
        Check("an address goes to the tool only when the bundles are asked for",
            Sent(false, Maria) == "" && Sent(true, "  " + Maria + " ") == Maria && Sent(true, null) == "");

        // the box itself
        Keep(Maria);
        var bare = (FrameworkElement)Activator.CreateInstance(panelType);
        Check("a panel built alone reads no settings", ((TextBox)bare.FindName("EmailBox")).Text == "");
        var panel = (FrameworkElement)Activator.CreateInstance(panelType);
        panelType.GetMethod("UseKeptAddress", Any).Invoke(panel, null);
        var box = (TextBox)panel.FindName("EmailBox");
        var ask = (CheckBox)panel.FindName("AskBox");
        var line = (TextBlock)panel.FindName("EmailNote");
        var images = (CheckBox)panel.FindName("ImagesBox");
        Check("the window fills in the kept address", box.Text == Maria, box.Text);
        Check("a kept address asks for nothing: the box that asks is unchecked",
            ask.IsChecked != true && line.Text == "No bundle is requested: check the box above." && !images.IsEnabled, line.Text);
        ask.IsChecked = true;
        Check("checking the box asks for the bundles",
            line.Text == "The portal will email a download link to this address." && images.IsEnabled, line.Text);
        box.Text = "";
        Check("an emptied box asks for nothing and forgets the address",
            ask.IsChecked != true && line.Text == "No bundle is requested." && !File.Exists(file) && Kept() == null, line.Text);
        box.Text = Maria;
        Check("typing an address checks the box, and nothing is kept before a run",
            ask.IsChecked == true && !File.Exists(file), line.Text);
        ask.IsChecked = false;
        Check("unchecking the box leaves the address and asks for nothing",
            box.Text == Maria && line.Text == "No bundle is requested: check the box above.", line.Text);

        foreach (var c in checks.Where(c => !c.Ok))
        {
            Console.WriteLine("KEPT ADDRESS FAILED: " + c.Name + " -> " + c.Got);
        }
        bool all = checks.All(c => c.Ok);
        Console.WriteLine(all ? "KEPT ADDRESS OK (" + checks.Count + ")" : "KEPT ADDRESS FAILED");
        return all;
    }

    private static int Run(string outDir, bool offline, string dllGiven)
    {
        string dll = dllGiven ?? FindDll();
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
        Type panelType = asm.GetType("WildlifeTools.OnlineData.BurnSeverity.BurnPanel", true);

        // The line under the list, with no request. The catalog search stops at 2,000 fires, oldest first, and
        // the note that says so must go by what the catalog gave, not by what a polygon study area kept of it
        // (independent review, 2026-12-25: with a polygon layer the note was never shown).
        MethodInfo noteOf = panelType.GetMethod("SearchNote", Any);
        const string What = "2019 to 2024; touching Forests";
        string Note(int found, int inRectangle, bool polygons, bool add = false, int added = 0) => (string)noteOf.Invoke(
            null, new object[] { "MTBS", What, found, inRectangle, polygons, add, added });
        string most = 2000.ToString("N0"), rest = 1988.ToString("N0");
        var notes = new (string Name, bool Ok, string Got)[]
        {
            ("polygon layer, the catalog gave 2,000: the list may be incomplete, and says so",
             Note(12, 2000, true).Contains("THE LIST MAY BE INCOMPLETE") && Note(12, 2000, true).Contains(rest + " more in the rectangle"),
             Note(12, 2000, true)),
            ("polygon layer, the catalog gave 2,000 and none touches: not a plain 'no fire matches'",
             Note(0, 2000, true).StartsWith("No MTBS fire among the first " + most + " matches") && Note(0, 2000, true).Contains("THE LIST MAY BE INCOMPLETE"),
             Note(0, 2000, true)),
            ("polygon layer, the catalog gave fewer: nothing about the limit",
             !Note(12, 1999, true).Contains("INCOMPLETE") && Note(12, 1999, true).EndsWith("are not listed."), Note(12, 1999, true)),
            ("no polygons, 2,000 listed: the note as it was",
             Note(2000, 2000, false).EndsWith("Only the first " + most + " are listed: narrow the search."), Note(2000, 2000, false)),
            ("an ordinary search: as it was", Note(3, 3, false) == "3 MTBS fires match (" + What + ").", Note(3, 3, false)),
            ("nothing found while adding: as it was",
             Note(0, 0, false, true) == "No MTBS fire matches (" + What + "). The list is unchanged.", Note(0, 0, false, true)),
            ("one found while adding: as it was",
             Note(1, 1, false, true, 1) == "1 MTBS fire matches (" + What + "); 1 added to the list.", Note(1, 1, false, true, 1)),
        };
        foreach (var n in notes.Where(n => !n.Ok))
        {
            Console.WriteLine("NOTE FAILED: " + n.Name + " -> " + n.Got);
        }
        Console.WriteLine(notes.All(n => n.Ok) ? "NOTES OK (" + notes.Length + ")" : "NOTES FAILED");

        // The address of the last request for bundles (Jeff, 27 December 2026). From here on the settings folder is
        // a folder of this program's own, so that nothing below reads, shows or changes the user's real file: the
        // pictures of the live part must never hold a real address.
        Type settingsType = asm.GetType("WildlifeTools.OnlineData.BurnSeverity.BurnSettings", true);
        string own = Path.Combine(Path.GetTempPath(), "burn_panel_render_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(own);
        settingsType.GetProperty("FolderOverride", Any).SetValue(null, own);
        bool keptOk;
        try
        {
            keptOk = KeptAddress(panelType, settingsType, own);
        }
        catch (Exception ex)
        {
            Console.WriteLine("KEPT ADDRESS THREW: " + (ex.InnerException ?? ex));
            keptOk = false;
        }
        if (offline)
        {
            try { Directory.Delete(own, true); } catch (Exception) { }
            return notes.All(n => n.Ok) && keptOk ? 0 : 1;
        }
        bool ok = notes.All(n => n.Ok) && keptOk;
        foreach (string program in new[] { "MTBS", "RAVG", "BAER" })
        {
            var panel = (FrameworkElement)Activator.CreateInstance(panelType);
            panelType.GetMethod("SetProgram", Any).Invoke(panel, new object[] { program });
            var host = new Border { Background = Brushes.White, Child = panel, Width = 1080, Height = 800 };
            Layout(host);
            T Find<T>(string name) where T : class => (T)panel.FindName(name);
            void Click(string handler, object sender = null) => panelType.GetMethod(handler, Any)
                .Invoke(panel, new object[] { sender ?? panel, new RoutedEventArgs() });
            var grid = Find<DataGrid>("FireGrid");
            var note = Find<TextBlock>("ListNote");
            string Prop(object row, string prop) => Convert.ToString(row.GetType().GetProperty(prop).GetValue(row));

            // nothing given: a plain message, no request
            Click("OnList");
            Console.WriteLine(program + " nothing given -> " + Find<TextBlock>("StatusText").Text);
            ok &= Find<TextBlock>("StatusText").Text.StartsWith("Give at least");

            // by name and year
            Find<TextBox>("NameBox").Text = "museum";
            Find<TextBox>("YearFromBox").Text = "2019";
            Find<TextBox>("YearToBox").Text = "2019";
            Click("OnList");
            Pump(90, () => note.Text.Contains("match") || note.Text.StartsWith("No "));
            Console.WriteLine(program + " museum 2019: " + grid.Items.Count + " rows; " + note.Text);
            ok &= grid.Items.Count >= 1 && grid.Items.Cast<object>().Any(r => Prop(r, "Name") == "MUSEUM");

            // add another search to the list
            Find<TextBox>("NameBox").Text = "telegraph";
            Find<TextBox>("YearFromBox").Text = "2021";
            Find<TextBox>("YearToBox").Text = "2021";
            int before = grid.Items.Count;
            Click("OnAddToList");
            Pump(90, () => note.Text.Contains("added to the list") || note.Text.StartsWith("No "));
            Console.WriteLine(program + " + telegraph 2021: " + grid.Items.Count + " rows; " + note.Text);
            ok &= grid.Items.Count > before;

            // the same search again adds nothing twice
            int n = grid.Items.Count;
            Click("OnAddToList");
            Pump(90, () => note.Text.Contains("; 0 added"));
            ok &= grid.Items.Count == n;

            // uncheck one: the counts follow, on both tabs
            object first = grid.Items[0];
            first.GetType().GetProperty("Checked").SetValue(first, false);
            Click("OnFireChecked");
            Console.WriteLine(program + " checked: " + Find<TextBlock>("CheckedNote").Text);
            Console.WriteLine(program + " tab 2 says: " + Find<TextBlock>("ChosenText").Text);
            ok &= Find<TextBlock>("CheckedNote").Text.StartsWith((n - 1) + " of " + n);
            Layout(host);
            Save(host, Path.Combine(outDir, "burn_" + program.ToLowerInvariant() + "_tab1.png"));

            // remove the unchecked, then tab 2 with an email address typed
            Click("OnRemoveUnchecked");
            ok &= grid.Items.Count == n - 1;
            Find<TabControl>("Tabs").SelectedIndex = 1;
            Find<TextBox>("PerimetersBox").Text = @"C:\Data\Fire.gdb\" + program + "_fires";
            Find<TextBox>("EmailBox").Text = "you@example.org";
            Console.WriteLine(program + " products: " + string.Join(" | ", Find<StackPanel>("ProductPanel").Children.OfType<CheckBox>().Select(c => c.Content))
                + "; images enabled: " + Find<CheckBox>("ImagesBox").IsEnabled + "; email note: " + Find<TextBlock>("EmailNote").Text);
            ok &= Find<CheckBox>("ImagesBox").IsEnabled;
            Layout(host);
            Save(host, Path.Combine(outDir, "burn_" + program.ToLowerInvariant() + "_tab2.png"));

            // clear
            Find<TabControl>("Tabs").SelectedIndex = 0;
            Click("OnClearList");
            ok &= grid.Items.Count == 0 && Find<TextBlock>("ChosenText").Text.StartsWith("No fire is checked");
        }
        Console.WriteLine(ok ? "PANEL OK" : "PANEL FAILED");
        try { Directory.Delete(own, true); } catch (Exception) { }
        return ok ? 0 : 1;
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
