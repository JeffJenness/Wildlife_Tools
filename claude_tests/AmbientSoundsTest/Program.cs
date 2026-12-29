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

// The Ambient Sounds window of the "Take a Break" group, tried without ArcGIS Pro.
//
//   dotnet build claude_tests/AmbientSoundsTest/AmbientSoundsTest.csproj -c Release -nologo -v q
//   cd claude_tests/AmbientSoundsTest
//   dotnet run -c Release --no-build -- [folder for the pictures] [plan | folder | setup | player | window]
//
// With no part named, every part is run. The plain source files of the sounds
// are compiled into this program directly (see the project file): AFTER A
// CHANGE TO ONE OF THEM, BUILD THIS PROJECT AGAIN before running it. The
// window itself is made from the BUILT add-in (WildlifeTools.dll), so build
// the add-in first to try the window as it now is.
//
// NOTHING IS HEARD: every sound player is muted (AmbientPlayer.Silent), in
// this program's own copy of the player and in the add-in's, and a part that
// cannot make sure of that does not run.
//
// Nothing of the person at this computer is read or written: the sounds
// folder, the settings file and the pictures are in a folder of this test's
// own under the temporary folder, removed at the end (the pictures only when
// no folder for them was named), and the test says at its end whether the
// user's own sounds folder and settings file are as they were. The
// recordings are read from WildlifeTools/Sounds in this repository and
// copied; that folder is not written to. No window is shown on the screen:
// the window's content is laid out and drawn into a picture in memory.

using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using WildlifeTools.Ambient;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;
    private static int _passed, _failed, _notes;
    private static string _root, _pictures;
    private static bool _keepPictures;

    // The lengths of the nine recordings, in seconds, from Audio_Citations.md (minutes and seconds there).
    private static readonly Dictionary<string, double> Lengths = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase)
    {
        ["romo-GTTOROMO5192016AlluvialFan_Low.mp3"] = 84, ["yell-YELLCOLO20160913T18ms_Low.mp3"] = 128,
        ["yell-YELLCoyotes20160505SM31_Low.mp3"] = 69, ["yell-YELLDawnChorus_Low.mp3"] = 62,
        ["yell-YELLLakeSoundscape20160914T14ms_Low_Repeat.mp3"] = 278, ["yell-YELLSavannahSparrow20150617T22_Low.mp3"] = 38,
        ["yell-YELLWarblingVireoMammoth20150614T29ms_Low.mp3"] = 44, ["yell-YELLredwingedblackbird20150427_Low.mp3"] = 12,
        ["Yellowstone_Thunder_Low.mp3"] = 172,
    };

    private const string Blackbird = "yell-YELLredwingedblackbird20150427_Low.mp3";
    private const string Sparrow = "yell-YELLSavannahSparrow20150617T22_Low.mp3";
    private const string Vireos = "yell-YELLWarblingVireoMammoth20150614T29ms_Low.mp3";

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (string.IsNullOrEmpty(detail) ? "" : "  [" + detail + "]"));
    }

    private static void Note(string text)
    {
        _notes++;
        Console.WriteLine("NOTE " + text);
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string part = args.FirstOrDefault(a => new[] { "plan", "folder", "setup", "player", "window" }.Contains(a));
        string named = args.FirstOrDefault(a => a != part);
        _root = Path.Combine(Path.GetTempPath(), "AmbientSoundsTest_" + Environment.ProcessId);
        Directory.CreateDirectory(_root);
        _keepPictures = named != null;
        _pictures = named ?? Path.Combine(_root, "pictures");
        Directory.CreateDirectory(_pictures);

        // What the person at this computer has: looked at before and after, never opened.
        string theirs = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "JennessEnterprises", "WildlifeTools");
        string theirFile = Path.Combine(theirs, "ambient_sounds.json"), theirFolder = Path.Combine(theirs, "Ambient_Sounds");
        string before = Seen(theirFile) + " | " + Seen(theirFolder);

        AmbientPlayer.Silent = true;
        try
        {
            if (part == null || part == "plan") Plan();
            if (part == null || part == "folder") Folder();
            if (part == null || part == "setup") Setup();
            if (part == null || part == "player") Player();
            if (part == null || part == "window") WindowPart();
        }
        catch (Exception e)
        {
            Check("The test ran to its end", false, e.GetType().Name + ": " + e.Message + " at " + (e.StackTrace ?? "").Split('\n').FirstOrDefault());
        }
        finally
        {
            SoundFolder.FolderOverride = null;
            SoundSetup.FolderOverride = null;
            AmbientPlayer.FolderOverride = null;
        }
        string after = Seen(theirFile) + " | " + Seen(theirFolder);
        Check("The user's own sounds folder and settings file are as they were before the test", before == after, before == after ? "" : before + "  ->  " + after);
        Pump();
        try
        {
            if (_keepPictures)
            {
                foreach (string d in Directory.GetDirectories(_root)) if (!string.Equals(d, _pictures, StringComparison.OrdinalIgnoreCase)) Directory.Delete(d, true);
                if (!_pictures.StartsWith(_root, StringComparison.OrdinalIgnoreCase)) Directory.Delete(_root, true);
            }
            else
            {
                Directory.Delete(_root, true);
            }
        }
        catch (Exception e)
        {
            Note("the test's own folder could not be removed (" + e.GetType().Name + "): " + _root);
        }
        Console.WriteLine();
        Console.WriteLine(_passed + " passed, " + _failed + " failed" + (_notes > 0 ? ", " + _notes + " notes" : ""));
        return _failed == 0 ? 0 : 1;
    }

    /// <summary>Whether a file or a folder is there, and when it was last written (a folder: with how many files).</summary>
    private static string Seen(string path)
    {
        try
        {
            if (File.Exists(path)) return "file " + new FileInfo(path).Length + " bytes, written " + File.GetLastWriteTimeUtc(path).Ticks;
            if (Directory.Exists(path))
            {
                string[] files = Directory.GetFiles(path);
                return "folder with " + files.Length + " files, " + files.Sum(f => new FileInfo(f).Length) + " bytes, last written "
                    + (files.Length == 0 ? 0 : files.Max(f => File.GetLastWriteTimeUtc(f).Ticks));
            }
            return "not there";
        }
        catch (Exception e)
        {
            return "not readable (" + e.GetType().Name + ")";
        }
    }

    private static string Fresh(string name)
    {
        string folder = Path.Combine(_root, name);
        if (Directory.Exists(folder)) Directory.Delete(folder, true);
        Directory.CreateDirectory(folder);
        return folder;
    }

    private static string RepoFolder(params string[] parts)
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        if (dir == null) return null;
        string path = Path.Combine(new[] { dir.FullName }.Concat(parts).ToArray());
        return Directory.Exists(path) || File.Exists(path) ? path : null;
    }

    private static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() => frame.Continue = false));
        Dispatcher.PushFrame(frame);
    }

    /// <summary>Lets the thread's own work go on for so many seconds, or until something has come about.</summary>
    private static bool Wait(double seconds, Func<bool> until = null)
    {
        var watch = Stopwatch.StartNew();
        while (watch.Elapsed.TotalSeconds < seconds)
        {
            if (until != null && until()) return true;
            var frame = new DispatcherFrame();
            var end = new DispatcherTimer(DispatcherPriority.Send) { Interval = TimeSpan.FromMilliseconds(30) };
            end.Tick += (_, __) => { end.Stop(); frame.Continue = false; };
            end.Start();
            Dispatcher.PushFrame(frame);
        }
        return until != null && until();
    }

    private static bool Within(double value, double least, double most) => value >= least - 1e-6 && value <= most + 1e-6;

    // =====================================================================
    // The plan: a sound taken out and in, a rule changed, a playing begun by hand
    // =====================================================================
    private static void Plan()
    {
        var rule = SoundPlan.Rule.Silent(SoundPlan.Span.OfSeconds(60.0), SoundPlan.Span.OfSeconds(120.0));
        bool allRight = true;
        string detail = "";
        for (int run = 0; run < 200 && allRight; run++)
        {
            var plan = new SoundPlan(new Random(1000 + run));
            int a = plan.Add(rule), b = plan.Add(SoundPlan.Rule.Others), c = plan.Add(rule), d = plan.Add(rule);
            plan.SetLength(a, 10.0, 0.0);
            plan.SetLength(b, 20.0, 0.0);
            plan.SetLength(c, 30.0, 0.0);
            plan.SetIn(c, false, 0.0);              // out before the sounds are switched on
            plan.SetIn(d, false, 0.0);              // out, and its length not known
            plan.Begin(100.0, c);                   // one that is out cannot be the one heard at once
            bool begun = plan.Opener == -1 && Within(plan.Next(a) - 100.0, 5.0, 120.0) && Within(plan.Next(b) - 100.0, 5.0, 100.0)
                && double.IsNaN(plan.Next(c)) && double.IsNaN(plan.Next(d)) && !plan.IsIn(c) && plan.IsIn(a);
            // Looked at for an hour: the two that are out are never due.
            bool neverDue = true;
            var copy = new SoundPlan(new Random(1000 + run));
            int a2 = copy.Add(rule), b2 = copy.Add(SoundPlan.Rule.Others);
            copy.SetLength(a2, 10.0, 0.0);
            copy.SetLength(b2, 20.0, 0.0);
            copy.Begin(100.0);
            bool sameAsWithout = copy.Next(a2) == plan.Next(a) && copy.Next(b2) == plan.Next(b);
            for (double t = 100.0; t < 400.0; t += 0.25)
            {
                foreach (int k in plan.Due(t)) if (k == c || k == d) neverDue = false;
            }
            // Taken in while the sounds are on: at once, or after a first wait counted from now.
            plan.SetIn(c, true, 400.0, true);
            bool atOnce = plan.Next(c) == 400.0 && plan.Due(400.0).Contains(c) && Within(plan.Next(c) - 430.0, 60.0, 120.0);
            plan.SetIn(d, true, 400.0, true);       // its length is not known yet: at once when it is
            bool waitsForLength = double.IsNaN(plan.Next(d));
            plan.SetLength(d, 15.0, 407.0);
            bool thenAtOnce = plan.Next(d) == 407.0;
            plan.SetIn(a, false, 410.0);
            plan.SetIn(a, true, 410.0);
            bool afterWait = Within(plan.Next(a) - 410.0, 5.0, 120.0);
            // Another rule for one that has not been heard since it came in: its first time by the new rule, counted from when it came in.
            var quick = SoundPlan.Rule.Silent(SoundPlan.Span.OfSeconds(1.0), SoundPlan.Span.OfSeconds(2.0));
            plan.SetRule(a, quick, 411.0);
            bool newFirst = Within(plan.Next(a), 411.0, 415.0);
            // Another rule for one that has been heard: the silence anew, counted from the end of its playing.
            double until = plan.Until(c);           // 430
            plan.SetRule(c, quick, 420.0);
            bool newGap = until == 430.0 && Within(plan.Next(c) - 430.0, 1.0, 2.0);
            plan.SetRule(c, rule, 425.0);           // the long silence again: 60 to 120 seconds from its end at 430
            bool longAgain = Within(plan.Next(c) - 430.0, 60.0, 120.0);
            plan.SetRule(c, quick, 480.0);          // by the new rule the silence would have ended at about 431: never before now
            bool notBeforeNow = longAgain && plan.Next(c) == 480.0;
            plan.SetRule(c, rule, 485.0);           // its time has come: it is left to begin
            notBeforeNow = notBeforeNow && plan.Next(c) == 480.0 && plan.Due(485.0).Contains(c);
            // A playing the caller began itself.
            plan.After(b, 600.0);
            bool after = plan.Until(b) == 600.0 && Within(plan.Next(b) - 600.0, 60.0, 100.0);
            plan.SetIn(b, false, 600.0);
            plan.After(b, 700.0);
            bool outIsLeft = double.IsNaN(plan.Next(b));
            plan.End();
            plan.SetIn(a, true, 800.0, true);
            bool offPlansNothing = double.IsNaN(plan.Next(a)) && double.IsNaN(plan.Next(c));
            allRight = begun && neverDue && sameAsWithout && atOnce && waitsForLength && thenAtOnce && afterWait && newFirst && newGap
                && notBeforeNow && after && outIsLeft && offPlansNothing;
            if (!allRight)
            {
                detail = "run " + run + ": begun " + begun + ", out is never due " + neverDue + ", the others as without " + sameAsWithout + ", at once " + atOnce
                    + ", waits for its length " + waitsForLength + "/" + thenAtOnce + ", after a wait " + afterWait + ", new first " + newFirst
                    + ", new silence " + newGap + ", not before now " + notBeforeNow + ", after " + after + ", out is left " + outIsLeft + ", off " + offPlansNothing;
            }
        }
        Check("Plan: a sound that is taken out is never due and does not change when the others are heard; taken in while the sounds are on it is heard at once, or after a first wait; a new rule takes its silence anew, never before now; a playing begun by hand is followed by the silence of its rule (200 runs of chance)",
            allRight, detail);
    }

    // =====================================================================
    // The user's folder
    // =====================================================================
    private static bool UseFolders(string name)
    {
        string shipped = RepoFolder("WildlifeTools", "Sounds");
        if (shipped == null)
        {
            Note("the folder of the recordings (WildlifeTools/Sounds) was not found, so this part is not tried");
            return false;
        }
        AmbientPlayer.FolderOverride = shipped;
        SoundFolder.FolderOverride = Path.Combine(Fresh(name), "Ambient_Sounds");     // not made yet: the code makes it
        SoundSetup.FolderOverride = Fresh(name + "_settings");
        return true;
    }

    private static void Folder()
    {
        SoundFolder.FolderOverride = null;
        string typed = SoundFolder.PlaceAsTyped(), real = SoundFolder.Place();
        Check("Folder: it is Ambient_Sounds in the add-in's settings area, and the window can name it without the user's own name",
            typed == @"%LOCALAPPDATA%\JennessEnterprises\WildlifeTools\Ambient_Sounds"
            && real == Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "JennessEnterprises", "WildlifeTools", "Ambient_Sounds")
            && Environment.ExpandEnvironmentVariables(typed) == real,
            typed);
        if (!UseFolders("folder")) return;
        string folder = SoundFolder.Place();
        var put = new List<string>();
        int first = SoundFolder.PutOriginals(put);
        IList<string> listed = SoundFolder.List();
        string titles = string.Join(", ", listed.Select(SoundFolder.TitleOf));
        int again = SoundFolder.PutOriginals(put);
        Check("Folder: the nine recordings that come with the tool are copied into it the first time, each one once, and are listed under plain names in the order of those names",
            first == 9 && put.Count == 9 && listed.Count == 9 && again == 0 && listed.All(f => Lengths.ContainsKey(Path.GetFileName(f)))
            && titles == "Common loon, Coyotes, Dawn chorus, Green-tailed towhee, Lake at night, Rain and thunder, Red-winged blackbird, Savannah sparrow, Warbling vireos"
            && listed.All(f => new FileInfo(f).Length == new FileInfo(Path.Combine(AmbientPlayer.Folder(), Path.GetFileName(f))).Length
                && (File.GetAttributes(f) & FileAttributes.ReadOnly) == 0),
            first + " copied, then " + again + "; " + titles);

        File.Delete(Path.Combine(folder, Blackbird));
        int notBack = SoundFolder.PutOriginals(put);
        int missing = SoundFolder.Missing(), left = SoundFolder.List().Count;
        // One that is there under the name of an original is never replaced: a file of the user's own under that name stays.
        File.WriteAllText(Path.Combine(folder, Sparrow), "the user's own");
        int restored = SoundFolder.Restore();
        bool kept = File.ReadAllText(Path.Combine(folder, Sparrow)) == "the user's own";
        File.Delete(Path.Combine(folder, Sparrow));
        int restoredSparrow = SoundFolder.Restore();
        Check("Folder: a recording the user has deleted is not put back by itself; it is put back when the user asks; a file that is in the folder is never replaced by one of these copies",
            notBack == 0 && missing == 1 && left == 8 && restored == 1 && kept && restoredSparrow == 1 && SoundFolder.Missing() == 0 && SoundFolder.List().Count == 9,
            "by itself " + notBack + ", missing " + missing + ", put back " + restored + " and " + restoredSparrow + ", the user's file kept " + kept);

        File.WriteAllText(Path.Combine(folder, "notes.txt"), "not a sound");
        File.WriteAllText(Path.Combine(folder, "tool.exe"), "not a sound");
        File.WriteAllText(Path.Combine(folder, "song.mp3.txt"), "not a sound");
        File.WriteAllText(Path.Combine(folder, "list.m3u"), "not a sound");
        Directory.CreateDirectory(Path.Combine(folder, "More"));
        File.Copy(Path.Combine(folder, Blackbird), Path.Combine(folder, "More", "inside.mp3"));
        bool kinds = SoundFolder.IsSound("a.mp3") && SoundFolder.IsSound(@"C:\x\B.WAV") && !SoundFolder.IsSound("a.exe") && !SoundFolder.IsSound("a.mp3.txt")
            && !SoundFolder.IsSound("mp3") && !SoundFolder.IsSound("") && !SoundFolder.IsSound(null) && !SoundFolder.IsSound("a.m4a");
        Check("Folder: only files whose names end as MP3 or WAV files do are listed, and only those in the folder itself",
            kinds && SoundFolder.List().Count == 9, SoundFolder.List().Count + " listed beside 4 other files and a folder with a recording in it");

        string splash = RepoFolder("WildlifeTools", "Sounds", "Splashes", "splash_01.wav");
        string own = Path.Combine(Fresh("elsewhere"), "Western_Meadowlark.wav");
        File.Copy(splash, own);
        SoundFolder.Added a1 = SoundFolder.Add(own, false);
        bool listedOwn = SoundFolder.List().Count == 10 && SoundFolder.TitleOf("Western_Meadowlark.wav") == "Western Meadowlark"
            && SoundFolder.List().Select(SoundFolder.TitleOf).Last() == "Western Meadowlark";
        SoundFolder.Added a2 = SoundFolder.Add(own, false);
        File.Copy(RepoFolder("WildlifeTools", "Sounds", "Splashes", "splash_02.wav"), own, true);
        SoundFolder.Added a3 = SoundFolder.Add(own, true);
        bool replaced = new FileInfo(Path.Combine(folder, "Western_Meadowlark.wav")).Length == new FileInfo(own).Length;
        SoundFolder.Added a4 = SoundFolder.Add(Path.Combine(folder, "notes.txt"), false);
        SoundFolder.Added a5 = SoundFolder.Add(Path.Combine(_root, "elsewhere", "not_there.mp3"), false);
        SoundFolder.Added a6 = SoundFolder.Add(Path.Combine(folder, "Western_Meadowlark.wav"), true);
        Check("Folder: a sound file the user chooses is copied in under its own name and listed; a name that is taken is replaced only when the user says so; a file that is no sound file is refused",
            a1 == SoundFolder.Added.Yes && listedOwn && a2 == SoundFolder.Added.NameTaken && a3 == SoundFolder.Added.Yes && replaced
            && a4 == SoundFolder.Added.NotASound && a5 == SoundFolder.Added.Failed && a6 == SoundFolder.Added.ItIsThere,
            a1 + ", " + a2 + ", " + a3 + ", " + a4 + ", " + a5 + ", " + a6);
    }

    // =====================================================================
    // The arrangement
    // =====================================================================
    private static void Setup()
    {
        if (!UseFolders("setup")) return;
        SoundChoice lake = SoundSetup.Usual(AmbientPlayer.LakeFile), rain = SoundSetup.Usual(AmbientPlayer.RainFile),
            coyotes = SoundSetup.Usual(AmbientPlayer.CoyotesFile), bird = SoundSetup.Usual(Blackbird), own = SoundSetup.Usual("Western_Meadowlark.mp3");
        Check("Arrangement: nothing is checked to begin with; the lake and the rain are set to over and over, the coyotes to 5 to 10 minutes of silence, every other file to a silence of 3 to 5 times its own length",
            new[] { lake, rain, coyotes, bird, own }.All(c => !c.On && c.Volume == 0.7)
            && lake.Loop && rain.Loop && !coyotes.Loop && !bird.Loop && !own.Loop
            && coyotes.Least == 5 && coyotes.Most == 10 && coyotes.Unit == SoundChoice.Minutes
            && bird.Least == 3 && bird.Most == 5 && bird.Unit == SoundChoice.Lengths && own.Least == 3 && own.Most == 5 && own.Unit == SoundChoice.Lengths);

        var setup = new SoundSetup();
        var names = Lengths.Keys.Concat(new[] { "Western_Meadowlark.mp3" }).ToList();
        SoundChoice mine = setup.For("Western_Meadowlark.mp3");
        mine.On = true;
        mine.Least = 2;
        mine.Most = 4;
        mine.Unit = SoundChoice.Minutes;
        setup.For(AmbientPlayer.RainFile).On = true;
        setup.For(Blackbird).Volume = 0.2;
        setup.For(Blackbird).Loop = true;
        setup.RipplesNatureSounds(names);
        var on = setup.Sounds.Where(c => c.On).Select(c => c.File).ToList();
        var birds = setup.Sounds.Where(c => SoundFolder.KnownAs(c.File)?.Part == SoundFolder.Part.Bird).ToList();
        SoundChoice l = setup.For(AmbientPlayer.LakeFile), co = setup.For(AmbientPlayer.CoyotesFile);
        Check("Example: the arrangement of the Nature sounds of Ripples is the lake over and over, the coyotes now and then with 5 to 10 minutes of silence and each of the six birds now and then with a silence of 3 to 5 times its length; the rain and a file of the user's own are unchecked, and what was set for the user's file stays",
            on.Count == 8 && l.On && l.Loop && co.On && !co.Loop && co.Least == 5 && co.Most == 10 && co.Unit == SoundChoice.Minutes
            && birds.Count == 6 && birds.All(c => c.On && !c.Loop && c.Least == 3 && c.Most == 5 && c.Unit == SoundChoice.Lengths && c.Volume == 0.7)
            && !setup.For(AmbientPlayer.RainFile).On && !mine.On && mine.Least == 2 && mine.Most == 4 && mine.Unit == SoundChoice.Minutes,
            on.Count + " checked");

        setup.AllVolume = 0.4;
        setup.OriginalsPut.Add(Blackbird);
        setup.Save();
        SoundSetup back = SoundSetup.Load();
        bool roundTrip = back.Sounds.Count == setup.Sounds.Count && back.AllVolume == 0.4 && back.OriginalsPut.SequenceEqual(new[] { Blackbird })
            && back.Sounds.Zip(setup.Sounds, (x, y) => x.File == y.File && x.On == y.On && x.Loop == y.Loop && x.Least == y.Least && x.Most == y.Most
                && x.Unit == y.Unit && x.Volume == y.Volume).All(same => same);
        string file = SoundSetup.PathToFile();
        File.WriteAllText(file, "{ this is not what the window wrote");
        SoundSetup fromDamaged = SoundSetup.Load();
        File.WriteAllText(file, "{\"sounds\":[{\"file\":\"a.mp3\",\"on\":true,\"silent_least\":-3,\"silent_most\":1e12,\"silent_unit\":\"fortnights\",\"volume\":7},"
            + "{\"file\":\"A.MP3\",\"on\":false},{\"file\":\"\"},null],\"all_volume\":-2,\"originals_put\":null}");
        SoundSetup mended = SoundSetup.Load();
        SoundChoice m = mended.Sounds.FirstOrDefault();
        Check("Arrangement: it is kept in a file and read back as it was; a file that cannot be read gives a new arrangement, and numbers that make no sense are brought to ones the window can show",
            roundTrip && Path.GetFileName(file) == "ambient_sounds.json" && fromDamaged.Sounds.Count == 0 && fromDamaged.AllVolume == 1.0
            && mended.Sounds.Count == 1 && m != null && m.On && m.Unit == SoundChoice.Lengths && m.Least == 3 && m.Most == 5 && m.Volume == 1.0
            && mended.AllVolume == 0.0 && mended.OriginalsPut != null,
            "round trip " + roundTrip + "; damaged gives " + fromDamaged.Sounds.Count + " sounds; mended: " + mended.Sounds.Count + " sound, "
            + (m == null ? "none" : m.Least + " to " + m.Most + " " + m.Unit + ", loudness " + m.Volume));

        var c1 = new SoundChoice { Least = 90, Most = 30, Unit = SoundChoice.Seconds };
        var c2 = new SoundChoice { Least = 2, Most = 3, Unit = SoundChoice.Minutes };
        var c3 = new SoundChoice { Least = 3, Most = 5, Unit = SoundChoice.Lengths };
        SoundPlan.Rule r1 = c1.Rule(), r2 = c2.Rule(), r3 = c3.Rule();
        Check("Arrangement: a silence is counted in seconds, in minutes or in the sound's own lengths; two ends typed the wrong way round are read the right way round; the first time is between 5 seconds and the longest silence",
            r1.GapLeast.For(10) == 30 && r1.GapMost.For(10) == 90 && r1.FirstLeast.For(10) == 5 && r1.FirstMost.For(10) == 90
            && r2.GapLeast.For(10) == 120 && r2.GapMost.For(10) == 180
            && r3.GapLeast.For(10) == 30 && r3.GapMost.For(10) == 50 && r3.FirstMost.For(10) == 50
            && SoundChoice.Fits(86400, SoundChoice.Seconds) && !SoundChoice.Fits(86401, SoundChoice.Seconds) && !SoundChoice.Fits(-1, SoundChoice.Minutes)
            && !SoundChoice.Fits(double.NaN, SoundChoice.Lengths) && SoundChoice.Fits(0, SoundChoice.Lengths));

        // What is typed is only ever read as a number.
        var row = new SoundRow(Blackbird, SoundSetup.Usual(Blackbird));
        int told = 0;
        row.Changed += (_, __) => told++;
        var refused = new List<string>();
        foreach (string text in new[] { "abc", "", " ", "1e5", "-2", "0x10", "3;calc", "=1+1", "1,2,3", "NaN", "Infinity", "5 5", "99999" })
        {
            row.LeastText = text;
            if (row.LeastTag == "bad" && row.Choice.Least == 3) refused.Add(text);
        }
        bool nothingTold = told == 0;
        row.LeastText = " 2.5 ";
        bool taken = row.LeastTag == null && row.Choice.Least == 2.5 && told == 1;
        row.UnitIndex = 0;
        row.MostText = "86400";
        bool limit = row.MostTag == null && row.Choice.Most == 86400 && row.Choice.Unit == SoundChoice.Seconds;
        row.UnitIndex = 1;      // minutes: 86400 is more than a day of them
        bool tooMuch = row.MostTag == "bad" && row.Choice.Most == 1440;
        row.HowIndex = 0;
        bool hidden = row.SilenceVisibility == Visibility.Hidden && row.Choice.Loop;
        Check("Row: text typed for a silence is only ever read as a number; text that is no number that can be used marks its box and changes nothing; a silence is shown only for a sound that is heard now and then",
            refused.Count == 13 && nothingTold && taken && limit && tooMuch && hidden
            && SoundRow.Clock(278) == "4:38" && SoundRow.Clock(12.4) == "0:12" && SoundRow.Clock(3725) == "1:02:05" && SoundRow.Clock(double.NaN) == "",
            refused.Count + " of 13 refused; a number taken " + taken + "; the limit " + limit + "/" + tooMuch + "; hidden " + hidden);
    }

    // =====================================================================
    // The player, with the real recordings, every one of them muted
    // =====================================================================
    private static void Player()
    {
        if (!UseFolders("player")) return;
        if (!AmbientPlayer.Silent)
        {
            Note("the players are not muted, so the player is not tried");
            return;
        }
        string folder = SoundFolder.Place();
        var setup = new SoundSetup();
        SoundFolder.PutOriginals(setup.OriginalsPut);
        File.Copy(RepoFolder("WildlifeTools", "Sounds", "Splashes", "splash_01.wav"), Path.Combine(folder, "Western_Meadowlark.wav"));
        File.WriteAllText(Path.Combine(folder, "Not_a_recording.mp3"), "This file is named like a recording and is none.");
        double clock = 1000.0;              // the player's seconds: they stand still unless this test moves them
        var player = new SetupPlayer(new Random(7), () => clock);
        int moved = 0;
        player.Moved += () => moved++;
        Func<string, SetupPlayer.Voice> voice = name => player.Voices.FirstOrDefault(v => string.Equals(v.Name, name, StringComparison.OrdinalIgnoreCase));
        Func<string, SetupPlayer.Status> status = name => player.StatusOf(name);

        player.SetSounds(SoundFolder.List(), setup);
        bool everyMuted = player.Voices.All(v => v.Player == null || v.Player.IsMuted);
        Wait(15.0, () => player.Voices.All(v => (!double.IsNaN(v.Seconds) || v.Failed) && (v.Player == null || v.Failed)));
        var nine = player.Voices.Where(v => Lengths.ContainsKey(v.Name)).ToList();
        SetupPlayer.Voice own = voice("Western_Meadowlark.wav"), none = voice("Not_a_recording.mp3");
        bool lengths = nine.Count == 9 && nine.All(v => Math.Abs(v.Seconds - Lengths[v.Name]) < 2.0) && own != null && own.Seconds > 0.2 && own.Seconds < 1.0;
        bool closed = player.Voices.Where(v => !v.Failed).All(v => v.Player == null && !v.Playing);
        Check("Player: each file of the folder is opened once to learn its length (muted in this test) and closed again, and nothing plays; a file that is named like a recording and is none is said to be one that cannot be played",
            everyMuted && player.Voices.Count == 11 && lengths && closed && none != null && none.Failed && status("Not_a_recording.mp3").State == SetupPlayer.State.Failed
            && !player.Running && nine.All(v => status(v.Name).State == SetupPlayer.State.Idle) && moved > 0,
            player.Voices.Count + " files; lengths right " + lengths + "; closed again " + closed + "; the false one " + (none == null ? "not listed" : none.Failed ? "cannot be played" : "NOT refused"));
        if (!lengths)
        {
            player.Dispose();
            return;
        }

        bool startedEmpty = player.Start();
        setup.For("Not_a_recording.mp3").On = true;
        bool startedFalse = player.Start();
        setup.For("Not_a_recording.mp3").On = false;
        Check("Player: Play does nothing while no sound that can be played is checked", !startedEmpty && !startedFalse && !player.Running);

        // ---- the example, switched on
        setup.RipplesNatureSounds(player.Voices.Select(v => v.Name));
        clock = 2000.0;
        bool started = player.Start();
        SetupPlayer.Voice lake = voice(AmbientPlayer.LakeFile), coyotes = voice(AmbientPlayer.CoyotesFile), rain = voice(AmbientPlayer.RainFile);
        var nowAndThen = nine.Where(v => v != lake && v != rain).ToList();
        Wait(10.0, () => lake.Opened && lake.Player.Position.TotalSeconds > 0.3 && nowAndThen.All(v => v.Opened) && nowAndThen.Any(v => v.Playing && v.Player.Position.TotalSeconds > 0.2));
        SetupPlayer.Voice opener = nowAndThen.FirstOrDefault(v => v.InPlan == player.Plan.Opener);
        var waiters = nowAndThen.Where(v => v != opener).ToList();
        bool lakePlays = lake.Playing && lake.Player.IsMuted && lake.Player.Position.TotalSeconds > 0.3 && status(lake.Name).State == SetupPlayer.State.Playing;
        bool oneAtOnce = opener != null && opener.Playing && opener.Player.Position.TotalSeconds > 0.2 && nowAndThen.Count(v => v.Playing) == 1
            && Within(player.Plan.Next(opener.InPlan) - 2000.0 - opener.Seconds, opener == coyotes ? 300.0 : 3.0 * opener.Seconds, opener == coyotes ? 600.0 : 5.0 * opener.Seconds);
        bool othersWait = waiters.Count == 6 && waiters.All(v => !v.Playing && v.Player != null && v.Player.IsMuted
            && status(v.Name).State == SetupPlayer.State.Waiting
            && Within(player.Plan.Next(v.InPlan) - 2000.0, 5.0, v == coyotes ? 600.0 : 5.0 * v.Seconds)
            && Math.Abs(status(v.Name).NextIn - (player.Plan.Next(v.InPlan) - 2000.0)) < 1e-6);
        bool restOut = rain.Player == null && own.Player == null && status(rain.Name).State == SetupPlayer.State.Idle && status(own.Name).State == SetupPlayer.State.Idle
            && !player.Plan.IsIn(rain.InPlan) && !player.Plan.IsIn(own.InPlan) && !player.Plan.IsIn(lake.InPlan);
        Check("Player: with the example, Play begins the lake, which plays over and over, and at once one of the seven sounds that are heard now and then; the other six wait a first time by their rule (the coyotes within 10 minutes, a bird within 5 times its length); the rain and the user's own file are not opened",
            started && player.Running && lakePlays && oneAtOnce && othersWait && restOut,
            "the lake " + lakePlays + "; at once: " + (opener == null ? "none" : SoundFolder.TitleOf(opener.Name)) + " " + oneAtOnce + "; six wait " + othersWait + "; the rest left alone " + restOut);

        // ---- the next one due, when its time comes
        SetupPlayer.Voice next = waiters.OrderBy(v => player.Plan.Next(v.InPlan)).First();
        double due = player.Plan.Next(next.InPlan);
        clock = due - 0.5;
        player.Advance(clock);
        bool notYet = !next.Playing;
        clock = due + 0.1;
        player.Advance(clock);
        Wait(4.0, () => next.Playing && next.Player.Position.TotalSeconds > 0.2);
        double silence = player.Plan.Next(next.InPlan) - clock - next.Seconds;
        Check("Player: a waiting sound begins when its time has come and not before, and is then silent by its rule after its end",
            notYet && next.Playing && next.Player.Position.TotalSeconds > 0.2 && status(next.Name).State == SetupPlayer.State.Playing
            && Within(silence, next == coyotes ? 300.0 : 3.0 * next.Seconds, next == coyotes ? 600.0 : 5.0 * next.Seconds),
            SoundFolder.TitleOf(next.Name) + ", " + next.Seconds.ToString("0") + " s long, then silent for " + silence.ToString("0") + " s");

        // ---- changed while it is heard
        SetupPlayer.Voice bird = waiters.First(v => v != next && v != coyotes);
        setup.For(bird.Name).On = false;
        player.ChoiceChanged(bird.Name);
        bool unchecked1 = bird.Player == null && !bird.Playing && status(bird.Name).State == SetupPlayer.State.Idle && !player.Plan.IsIn(bird.InPlan);
        setup.For(own.Name).On = true;
        player.ChoiceChanged(own.Name);
        Wait(4.0, () => own.Opened && own.Playing);
        player.Advance(clock);
        bool checkedAtOnce = own.Player != null && own.Player.IsMuted && own.Playing && player.Plan.IsIn(own.InPlan);
        SoundChoice cc = setup.For(coyotes.Name);
        double before = player.Plan.Next(coyotes.InPlan);
        cc.Least = 7;
        cc.Most = 9;
        cc.Unit = SoundChoice.Seconds;
        player.SilenceChanged(coyotes.Name);
        double afterChange = player.Plan.Next(coyotes.InPlan);
        bool newSilence = coyotes.Playing || double.IsNaN(player.Plan.Until(coyotes.InPlan))
            ? Within(afterChange, clock, 2000.0 + 9.0 + 1e-6) || afterChange == clock
            : Within(afterChange - player.Plan.Until(coyotes.InPlan), 7.0, 9.0) || afterChange == clock;
        double nextOfOther = player.Plan.Next(waiters.First(v => v != next && v != coyotes && v != bird).InPlan);
        setup.For(lake.Name).Volume = 0.5;
        player.VolumeChanged(lake.Name);
        bool volume = Math.Abs(lake.Player.Volume - 0.25) < 1e-9;
        player.AllVolume = 0.5;
        bool allVolume = Math.Abs(lake.Player.Volume - 0.0625) < 1e-9 && Math.Abs(own.Player.Volume - 0.49 * 0.25) < 1e-9;
        bool volumeLeavesPlan = player.Plan.Next(waiters.First(v => v != next && v != coyotes && v != bird).InPlan) == nextOfOther;
        // over and over becomes now and then: left to end, then silent by its rule
        double place = lake.Player.Position.TotalSeconds;
        setup.For(lake.Name).Loop = false;
        player.ChoiceChanged(lake.Name);
        double lakeNext = player.Plan.Next(lake.InPlan);
        bool leftToEnd = lake.Playing && player.Plan.IsIn(lake.InPlan)
            && Within(lakeNext - clock - (lake.Seconds - place), 3.0 * lake.Seconds - 1.0, 5.0 * lake.Seconds + 1.0);
        setup.For(lake.Name).Loop = true;
        player.ChoiceChanged(lake.Name);
        bool loopAgain = lake.Playing && !player.Plan.IsIn(lake.InPlan);
        Check("Player: while the sounds are heard, a sound that is unchecked stops and its file is let go; one that is checked is heard at once; a silence that is changed is taken anew; a loudness is the sound's own times that of all the sounds, and moving it changes nothing else; a sound changed from over and over to now and then is left to end",
            unchecked1 && checkedAtOnce && newSilence && afterChange != before && volume && allVolume && volumeLeavesPlan && leftToEnd && loopAgain,
            "unchecked " + unchecked1 + "; checked at once " + checkedAtOnce + "; new silence " + newSilence + " (" + (before - clock).ToString("0") + " s became "
            + (afterChange - clock).ToString("0.0") + " s); loudness " + volume + "/" + allVolume + "/" + volumeLeavesPlan + "; left to end " + leftToEnd + "; over and over again " + loopAgain);

        // ---- Stop, and Play again
        Wait(0.5);
        player.Stop();
        Wait(0.4);
        double stoppedAt = lake.Player == null ? -1.0 : lake.Player.Position.TotalSeconds;
        Wait(0.6);
        bool stopped = !player.Running && player.Voices.All(v => !v.Playing) && lake.Player != null && Math.Abs(lake.Player.Position.TotalSeconds - stoppedAt) < 0.1
            && nowAndThen.Where(v => v != bird).All(v => v.Player == null) && own.Player == null
            && player.Voices.All(v => status(v.Name).State == SetupPlayer.State.Idle || v.Failed);
        clock = 5000.0;
        player.Start();
        Wait(4.0, () => lake.Player != null && lake.Player.Position.TotalSeconds > stoppedAt + 0.3);
        bool goesOn = player.Running && lake.Playing && lake.Player.Position.TotalSeconds > stoppedAt + 0.3 && stoppedAt > 0.5;
        Check("Player: Stop silences every sound; the one that is played over and over stops where it is and goes on from there at the next Play, and the files of the others are let go",
            stopped && goesOn, "stopped " + stopped + " at " + stoppedAt.ToString("0.0") + " s; goes on " + goesOn);
        player.Stop();

        // ---- a sound heard once by itself, while nothing else plays
        Wait(0.3);
        player.Listen(Blackbird);
        SetupPlayer.Voice blackbird = voice(Blackbird);
        Wait(4.0, () => blackbird.Opened && blackbird.Player != null && blackbird.Player.Position.TotalSeconds > 0.3);
        bool heard = blackbird.Playing && blackbird.Listening && blackbird.Player.IsMuted && status(Blackbird).State == SetupPlayer.State.Playing && status(Blackbird).Listening
            && !player.Running && player.Voices.Count(v => v.Playing) == 1;
        player.Listen(Blackbird);
        Wait(0.3);
        bool stoppedListening = !blackbird.Playing && !blackbird.Listening && blackbird.Player == null && status(Blackbird).State == SetupPlayer.State.Idle;
        player.Listen("Not_a_recording.mp3");
        // heard to its end: the splash is under a second long
        setup.For(own.Name).On = false;
        player.Listen(own.Name);
        Wait(6.0, () => own.Opened && !own.Playing && !own.Listening && own.Player == null);
        bool endsByItself = !own.Playing && !own.Listening && own.Player == null;
        Check("Player: a sound can be heard once by itself while nothing else plays; a second press stops it; at its end it stops by itself and its file is let go; a file that cannot be played is not tried",
            heard && stoppedListening && endsByItself && !none.Playing,
            "heard " + heard + "; stopped " + stoppedListening + "; ends by itself " + endsByItself);

        // ---- another file under the same name
        double was = own.Seconds;
        Thread.Sleep(30);
        File.Copy(RepoFolder("WildlifeTools", "Sounds", Blackbird), Path.Combine(folder, "Western_Meadowlark.wav.tmp"), true);
        File.Delete(Path.Combine(folder, "Western_Meadowlark.wav"));
        File.Delete(Path.Combine(folder, "Western_Meadowlark.wav.tmp"));
        File.Copy(RepoFolder("WildlifeTools", "Sounds", "Splashes", "splash_05.wav"), Path.Combine(folder, "Western_Meadowlark.wav"));
        File.Delete(Path.Combine(folder, Vireos));
        player.SetSounds(SoundFolder.List(), setup);
        Wait(6.0, () => !double.IsNaN(own.Seconds) && own.Seconds != was && own.Player == null);
        double splash5;
        using (var f = File.OpenRead(Path.Combine(folder, "Western_Meadowlark.wav"))) splash5 = (f.Length - 44) / (22050.0 * 2.0);
        Check("Player: when the folder is read again, a file that is gone is no longer one of the sounds, and one that has been replaced by another file of its name is given its new length",
            player.Voices.Count == 10 && voice(Vireos) == null && voice("Western_Meadowlark.wav") == own && Math.Abs(own.Seconds - splash5) < 0.05 && own.Seconds != was,
            player.Voices.Count + " files; the replaced one " + was.ToString("0.00") + " s, now " + own.Seconds.ToString("0.00") + " s (the file: " + splash5.ToString("0.00") + " s)");

        player.Start();
        Wait(1.0);
        player.Dispose();
        Check("Player: when the window closes, every sound stops and every file is let go",
            player.Disposed && !player.Running && player.Voices.All(v => v.Player == null && !v.Playing));
    }

    // =====================================================================
    // The window itself, made from the built add-in; not shown on the screen
    // =====================================================================
    private static void WindowPart()
    {
        string dll = RepoFolder("WildlifeTools", "bin", "Release", "net10.0-windows", "WildlifeTools.dll");
        string shipped = RepoFolder("WildlifeTools", "Sounds");
        if (dll == null || shipped == null)
        {
            Note("the add-in is not built, so the window itself is not made here");
            return;
        }
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        Assembly asm = Assembly.LoadFrom(dll);
        Type windowType = asm.GetType("WildlifeTools.Ambient.AmbientSoundsWindow", false);
        if (windowType == null)
        {
            Note("the built add-in has no Ambient Sounds window in it yet, so the window itself is not made here");
            return;
        }
        // The add-in's own copies of the classes are sent to this test's folders, and muted. If one of the four
        // cannot be set, no window is made: a test must not play aloud, nor touch what the user has.
        string sounds = Path.Combine(Fresh("window"), "Ambient_Sounds"), settings = Fresh("window_settings");
        var sets = new (string type, string field, object value)[]
        {
            ("WildlifeTools.Ambient.AmbientPlayer", "Silent", true),
            ("WildlifeTools.Ambient.AmbientPlayer", "FolderOverride", shipped),
            ("WildlifeTools.Ambient.SoundFolder", "FolderOverride", sounds),
            ("WildlifeTools.Ambient.SoundSetup", "FolderOverride", settings),
        };
        foreach (var set in sets)
        {
            FieldInfo field = asm.GetType(set.type, false)?.GetField(set.field, Any);
            if (field == null)
            {
                Note("the add-in's " + set.type + "." + set.field + " cannot be set, so the window is not made here");
                return;
            }
            field.SetValue(null, set.value);
            if (!Equals(field.GetValue(null), set.value)) return;
        }
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));

        Func<object, string, object> get = (target, name) =>
        {
            Type t = target.GetType();
            PropertyInfo p = t.GetProperty(name, Any);
            if (p != null) return p.GetValue(target);
            return t.GetField(name, Any).GetValue(target);
        };
        Func<object, string, object[], object> call = (target, name, a) =>
            target.GetType().GetMethods(Any).Single(x => x.Name == name && x.GetParameters().Length == a.Length).Invoke(target, a);

        var window = (Window)Activator.CreateInstance(windowType, true);
        int asked = 0;
        bool answer = true;
        windowType.GetField("Ask", Any).SetValue(window, new Func<string, bool>(_ => { asked++; return answer; }));
        object player = get(window, "Player");
        Func<List<object>> rows = () => ((IEnumerable)get(window, "Rows")).Cast<object>().ToList();
        Func<object, string, object> of = (row, name) => get(row, name);
        Func<IEnumerable<object>> voices = () => ((IEnumerable)get(player, "Voices")).Cast<object>();
        Func<bool> allMuted = () => voices().All(v => get(v, "Player") == null || ((MediaPlayer)get(v, "Player")).IsMuted);
        bool mutedAtFirst = allMuted();
        Wait(15.0, () => rows().All(r => (string)of(r, "LengthText") != ""));
        Shot(window, "window_new");
        var first = rows();
        Check("Window: it opens silent, with the nine recordings that come with the tool copied into the sounds folder and listed with their lengths, nothing checked, and a line that says what to do",
            mutedAtFirst && first.Count == 9 && first.All(r => !(bool)of(r, "On") && (string)of(r, "StatusText") == "") && Directory.GetFiles(sounds, "*.mp3").Length == 9
            && string.Join(" ", first.Select(r => of(r, "Title") + " " + of(r, "LengthText"))) ==
                "Common loon 2:08 Coyotes 1:09 Dawn chorus 1:02 Green-tailed towhee 1:24 Lake at night 4:38 Rain and thunder 2:52 Red-winged blackbird 0:12 Savannah sparrow 0:38 Warbling vireos 0:44"
            && (string)get(window, "Note") == "Check the sounds you want to hear, say how each one plays, and press Play."
            && !(bool)get(player, "Running") && window.Title == "Ambient Sounds",
            first.Count + " rows: " + string.Join(", ", first.Select(r => of(r, "Title") + " " + of(r, "LengthText"))));

        call(window, "PressPlay", new object[0]);
        bool nothingChecked = !(bool)get(player, "Running") && ((string)get(window, "Note")).StartsWith("No sound is checked");

        // the example
        File.Delete(Path.Combine(sounds, Blackbird));
        call(window, "LoadExample", new object[0]);
        var example = rows();
        string exampleNote = (string)get(window, "Note");
        Func<object, string> silence = r => (int)of(r, "HowIndex") == 0 ? "over and over" : of(r, "LeastText") + " to " + of(r, "MostText") + " " + new[] { "seconds", "minutes", "times its length" }[(int)of(r, "UnitIndex")];
        string set1 = string.Join("; ", example.Where(r => (bool)of(r, "On")).Select(r => of(r, "Title") + ": " + silence(r)));
        Wait(8.0, () => rows().All(r => (string)of(r, "LengthText") != ""));
        Shot(window, "window_example");
        Check("Window: Play says so when nothing is checked; the example sets the list as the Ripples tool plays its Nature sounds, puts back a recording that is missing from the folder, and plays nothing by itself",
            nothingChecked && example.Count == 9 && File.Exists(Path.Combine(sounds, Blackbird)) && !(bool)get(player, "Running")
            && set1 == "Common loon: 3 to 5 times its length; Coyotes: 5 to 10 minutes; Dawn chorus: 3 to 5 times its length; Green-tailed towhee: 3 to 5 times its length; "
                + "Lake at night: over and over; Red-winged blackbird: 3 to 5 times its length; Savannah sparrow: 3 to 5 times its length; Warbling vireos: 3 to 5 times its length"
            && exampleNote.Contains("1 original recording was put back") && exampleNote.EndsWith("Press Play to hear it."),
            set1 + " | " + exampleNote);

        // Play
        call(window, "PressPlay", new object[0]);
        Wait(10.0, () => rows().Count(r => (string)of(r, "StatusText") == "Playing") == 2 && rows().Count(r => ((string)of(r, "StatusText")).StartsWith("Next in ")) == 6);
        bool mutedWhilePlaying = allMuted();
        var playing = rows();
        string states = string.Join("; ", playing.Select(r => of(r, "Title") + ": " + ((string)of(r, "StatusText") == "" ? "-" : (string)of(r, "StatusText"))));
        Shot(window, "window_playing");
        // at its smallest: no column is cut, and the headings stay over their columns beside the scroll bar
        double wasWide = window.Width, wasHigh = window.Height;
        window.Width = window.MinWidth;
        window.Height = window.MinHeight;
        Shot(window, "window_smallest");
        window.Width = wasWide;
        window.Height = wasHigh;
        Check("Window: Play starts the checked sounds (muted in this test): the lake and one other are playing, six say when they are next heard, the rain says nothing, and the button now says Stop",
            mutedWhilePlaying && (bool)get(player, "Running") && (string)of(playing.First(r => (string)of(r, "Title") == "Lake at night"), "StatusText") == "Playing"
            && playing.Count(r => (string)of(r, "StatusText") == "Playing") == 2 && playing.Count(r => ((string)of(r, "StatusText")).StartsWith("Next in ")) == 6
            && (string)of(playing.First(r => (string)of(r, "Title") == "Rain and thunder"), "StatusText") == ""
            && ((System.Windows.Controls.TextBlock)window.FindName("playWord")).Text == "Stop",
            states);

        // the small window
        var parts = new[] { "listBox", "bottomBar", "btnNone", "btnExample", "smallLines" };
        Func<string> shown = () => string.Join(" ", parts.Select(n => n + "=" + (((FrameworkElement)window.FindName(n)).Visibility == Visibility.Visible ? "shown" : "hidden")));
        Func<string, string> word = n => ((System.Windows.Controls.TextBlock)window.FindName(n)).Text;
        double fullW = window.Width, fullH = window.Height, fullMinW = window.MinWidth, fullMinH = window.MinHeight;
        window.Left = 100;
        window.Top = 50;
        call(window, "SetSmall", new object[] { true, false });
        Pump();
        string smallShown = shown();
        string line1 = (string)get(window, "SmallPlaying"), line2 = (string)get(window, "SmallNext");
        bool smallForm = (bool)get(window, "IsSmall") && window.Width == 470.0 && window.SizeToContent == SizeToContent.Height
            && window.ResizeMode == ResizeMode.CanMinimize && window.MinWidth == 0.0 && window.MinHeight == 0.0
            && window.Left == 100 + fullW - 470.0 && window.Top == 50;
        Shot(window, "window_small");
        bool smallGoesOn = (bool)get(player, "Running") && allMuted() && word("playWord") == "Stop" && word("smallWord") == "Full window";
        // Stop and Play from the small window
        call(window, "PressPlay", new object[0]);
        string off1 = (string)get(window, "SmallPlaying"), off2 = (string)get(window, "SmallNext");
        bool stopped = !(bool)get(player, "Running");
        Shot(window, "window_small_off");
        call(window, "PressPlay", new object[0]);
        Wait(10.0, () => ((string)get(window, "SmallPlaying")).StartsWith("Playing: ") && ((string)get(window, "SmallNext")).StartsWith("Next: "));
        string on1 = (string)get(window, "SmallPlaying"), on2 = (string)get(window, "SmallNext");
        bool mutedAfter = allMuted();
        // the user moves the small window, then asks for the full one
        window.Left = 900;
        window.Top = 700;
        call(window, "SetSmall", new object[] { false, false });
        Pump();
        string fullShown = shown();
        bool fullForm = !(bool)get(window, "IsSmall") && window.Width == fullW && window.Height == fullH && window.MinWidth == fullMinW && window.MinHeight == fullMinH
            && window.SizeToContent == SizeToContent.Manual && window.ResizeMode == ResizeMode.CanResizeWithGrip && window.Left == 100 && window.Top == 50
            && word("smallWord") == "Small window" && double.IsPositiveInfinity(window.MaxHeight);
        call(window, "SetSmall", new object[] { true, false });
        bool smallAgain = window.Left == 900 && window.Top == 700;
        call(window, "SetSmall", new object[] { false, false });
        Check("Window: Small window leaves Play, the loudness of all the sounds and two lines that say what is playing and what comes next, at the full window's top right corner, and the sounds go on; Stop and Play work from it; Full window brings the list back at the size and place it had; a small window the user has moved comes back where it was moved to",
            smallForm && smallShown == "listBox=hidden bottomBar=hidden btnNone=hidden btnExample=hidden smallLines=shown"
            && line1.StartsWith("Playing: ") && line1.Contains("Lake at night") && System.Text.RegularExpressions.Regex.IsMatch(line2, @"^Next: .+ in \d+:\d\d$")
            && smallGoesOn && stopped && off1 == "The sounds are off." && off2 == "8 sounds are checked. Press Play to hear them."
            && on1.StartsWith("Playing: ") && on1.Contains("Lake at night") && on2.StartsWith("Next: ") && mutedAfter
            && fullForm && fullShown == "listBox=shown bottomBar=shown btnNone=shown btnExample=shown smallLines=hidden" && smallAgain,
            line1 + " | " + line2 + " | " + off1 + " " + off2 + " | " + on1 + " | " + on2 + " | small " + smallForm + " (" + smallShown + ") full " + fullForm + " (" + fullShown + ") again " + smallAgain);

        // a file of the user's own
        string own = Path.Combine(Fresh("window_elsewhere"), "Western_Meadowlark.wav");
        File.Copy(RepoFolder("WildlifeTools", "Sounds", "Splashes", "splash_03.wav"), own);
        string notSound = Path.Combine(_root, "window_elsewhere", "readme.txt");
        File.WriteAllText(notSound, "not a sound");
        call(window, "AddFiles", new object[] { new[] { own, notSound } });
        string addNote = (string)get(window, "Note");
        var withOwn = rows();
        object mine = withOwn.FirstOrDefault(r => (string)of(r, "Title") == "Western Meadowlark");
        int askedBefore = asked;
        answer = false;
        call(window, "AddFiles", new object[] { new[] { own } });
        bool askedOnce = asked == askedBefore + 1 && !((string)get(window, "Note")).Contains("added to the folder");
        bool stillPlaying = (bool)get(player, "Running") && rows().Count(r => (string)of(r, "StatusText") == "Playing") >= 1;
        Check("Window: a sound file the user adds is copied into the folder and listed, unchecked, while the others go on playing; a file that is no sound file is not added and the line says so; a name that is taken is asked about, and left alone at the answer no",
            withOwn.Count == 10 && mine != null && !(bool)of(mine, "On") && File.Exists(Path.Combine(sounds, "Western_Meadowlark.wav"))
            && addNote.StartsWith("1 file was added to the folder.") && addNote.Contains("readme.txt (not an MP3 or WAV file)") && askedOnce && stillPlaying,
            withOwn.Count + " rows; " + addNote);

        // closed while it is small: made full first, so that the small size is not the one ArcGIS Pro remembers
        call(window, "SetSmall", new object[] { true, false });
        bool smallAtClose = (bool)get(window, "IsSmall") && window.Width == 470.0;
        // closed: kept, and silent
        window.Close();
        Check("Window: closed while it is small, it is made full again first (ArcGIS Pro remembers the size a window had when it closed, and the window always opens full)",
            smallAtClose && !(bool)get(window, "IsSmall") && window.Width == fullW && window.Height == fullH && window.MinWidth == fullMinW && window.MinHeight == fullMinH
            && window.SizeToContent == SizeToContent.Manual && window.Left == 100 && window.Top == 50,
            "small " + smallAtClose + "; after: " + window.Width + " by " + window.Height + ", least " + window.MinWidth + " by " + window.MinHeight + ", " + window.SizeToContent);
        // A window that was never shown may not say that it has closed: then the window's own answer to that is called.
        MethodInfo onClosed = windowType.GetMethod("OnClosed", BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.DeclaredOnly, null,
            new[] { typeof(object), typeof(EventArgs) }, null);
        if (!(bool)get(player, "Disposed")) onClosed.Invoke(window, new object[] { window, EventArgs.Empty });
        string kept = Path.Combine(settings, "ambient_sounds.json");
        string text = File.Exists(kept) ? File.ReadAllText(kept) : "";
        Check("Window: when it closes the sounds stop, and what was chosen is kept in the settings file (here the test's own) without a word of whether the sounds were playing",
            (bool)get(player, "Disposed") && voices().All(v => get(v, "Player") == null) && text.Contains("\"originals_put\"") && text.Contains("Western_Meadowlark.wav")
            && System.Text.RegularExpressions.Regex.Matches(text, "\"on\": true").Count == 8 && !text.Contains("running") && !text.Contains("playing"),
            File.Exists(kept) ? new FileInfo(kept).Length + " bytes" : "NO FILE");
    }

    /// <summary>Lays the window's content out at the window's own size and draws it into a picture, without showing the window.</summary>
    private static void Shot(Window window, string name)
    {
        try
        {
            var content = (FrameworkElement)window.Content;
            double w = double.IsNaN(window.Width) ? 1030 : window.Width - 16, h = double.IsNaN(window.Height) ? 560 : window.Height - 39;
            if (window.SizeToContent == SizeToContent.Height)
            {
                content.Measure(new Size(w, double.PositiveInfinity));
                h = Math.Ceiling(content.DesiredSize.Height);
            }
            content.Measure(new Size(w, h));
            content.Arrange(new Rect(0, 0, w, h));
            content.UpdateLayout();
            Pump();
            content.UpdateLayout();
            var bitmap = new RenderTargetBitmap((int)Math.Ceiling(w), (int)Math.Ceiling(h), 96, 96, PixelFormats.Pbgra32);
            bitmap.Render(content);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(bitmap));
            string path = Path.Combine(_pictures, name + ".png");
            using (var file = File.Create(path)) encoder.Save(file);
            Console.WriteLine("PICTURE " + path);
        }
        catch (Exception e)
        {
            Note("no picture " + name + ": " + e.GetType().Name + ": " + e.Message);
        }
    }
}
