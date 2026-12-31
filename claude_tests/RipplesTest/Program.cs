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

// The water of the Ripples window (Take a Break), without ArcGIS Pro.
//
// Part 1 compiles the water's own source files in (PondShape, WaveField,
// FluidField, RippleEngine, RipplePainter, FramePace, RippleSettings and
// RipplesStore) and checks what the window promises, its seven dials
// among it: the outline, rings that are round and come back from the edge,
// a stick that leaves two swirls and a trail of colour, nothing outside the
// outline, nothing that runs away, and water that comes to rest.
//
// Part 2 makes the window itself from the BUILT add-in DLL and touches its
// water the way the pointer does. It is left out, with a NOTE, when the
// add-in has not been built with the window in it. The window is not shown,
// but for one check: the settings sidebar, which makes the window wider and
// narrower and so needs a window that is on the screen. For that one a
// window is on the screen for about five seconds, away from the pointer and
// without taking the keyboard.
//
// The window keeps its sliders in a file. Here that file is in a folder of
// the test's own (RipplesStore.FolderOverride), removed at the end: the test
// never reads or writes the settings of the person at this computer.
//
// The window can play sound (Ambient/AmbientPlayer). NOTHING IS HEARD HERE:
// the test opens and plays the real recordings with every player muted
// (AmbientPlayer.Silent), in its own copy of the player and in the add-in's;
// if the add-in's cannot be muted, no window is made.
//
// With a folder as its argument the test also writes pictures of the water
// there, over a made-up map, to be looked at.
//
//   dotnet run -c Release --project claude_tests/RipplesTest -- [folder for pictures] [look | dials | sound | window | cost]
//
// With "look" only the pictures are made and nothing is checked: the quick
// way to see what a change to the water looks like. With "window" only part
// 2 is run, with "dials" only the checks of the dials, and with "sound" only
// those of the two sounds (about half a minute, most of it waiting). With
// "cost" nothing is checked: the window is kept stirred for
// ten seconds and what that takes from the window's own thread (the one
// ArcGIS Pro's whole interface runs on) and from the computer is printed.
// The whole test takes about a minute.

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using WildlifeTools.Ambient;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using WildlifeTools.Ripples;

namespace RipplesTest;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance | BindingFlags.Static;
    private static int _passed, _failed, _notes;
    private static bool _fast;                      // cost: the rings at their fastest
    private static bool _plain;                     // cost: without the ornaments around the circle, to see what they cost
    private static string _settingsFolder;          // where the window made here keeps its sliders: a folder of this test's own
    private static Type _windowType;
    private static bool _windowAsked;
    private static string _pictures;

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
        int rc = 1;
        var t = new Thread(() =>
        {
            try
            {
                var words = new HashSet<string> { "look", "dials", "window", "cost", "show", "auto", "sixty", "thirty", "fine", "slow", "slower", "film", "loop", "fast", "plain", "sound", "deep" };
                string folder = args.FirstOrDefault(a => !words.Contains(a));
                _fast = args.Contains("fast");
                _plain = args.Contains("plain");
                if (args.Contains("cost"))
                {
                    _show = args.Contains("show");
                    _wayName = args.Contains("sixty") ? "Sixty" : args.Contains("thirty") ? "Thirty" : "Auto";
                    _fine = args.Contains("fine");
                    _slow = args.Contains("slow") || args.Contains("slower");
                    _slower = args.Contains("slower");
                    Cost();
                    rc = 0;
                }
                else if (args.Contains("loop"))
                {
                    _pictures = folder;
                    string[] more = args.Where(a => !words.Contains(a)).Skip(1).ToArray();
                    Loop(more.FirstOrDefault(), more.Skip(1).ToArray());
                    rc = 0;
                }
                else if (args.Contains("film"))
                {
                    _pictures = folder;
                    Film();
                    rc = 0;
                }
                else if (args.Contains("deep"))
                {
                    // the deep stroke alone: the water itself, which needs no built add-in
                    Deep();
                    Console.WriteLine();
                    Console.WriteLine("RipplesTest: " + _passed + " passed, " + _failed + " failed");
                    rc = _failed == 0 ? 0 : 1;
                }
                else rc = Run(folder, args.Contains("look"), args.Contains("window"), args.Contains("dials"), args.Contains("sound"));
            }
            catch (Exception ex) { Console.WriteLine("THREW " + ex); }
            finally
            {
                // the folders this run made for the settings file, and nothing else
                foreach (string made in new[] { _settingsFolder, _storeFolder, _soundFolder })
                {
                    try { if (made != null && Directory.Exists(made)) Directory.Delete(made, true); } catch (Exception) { }
                }
            }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        return rc;
    }

    // ------------------------------------------------------------ helpers

    /// <summary>A made-up map: tinted relief with contours, a river, two
    /// roads and a graticule, so that the bending of straight lines shows.</summary>
    private static int[] Map(int w, int h)
    {
        var px = new int[w * h];
        for (int y = 0; y < h; y++)
        {
            for (int x = 0; x < w; x++)
            {
                double u = x / (double)w, v = y / (double)h;
                double e = 0.5 + 0.25 * Math.Sin(6.1 * u + 1.3) * Math.Cos(4.7 * v - 0.4) + 0.15 * Math.Sin(11.3 * u * v + 2.0)
                    + 0.10 * Math.Cos(9.0 * (u - v));
                e = Math.Min(1.0, Math.Max(0.0, e));
                double r, g, b;
                if (e < 0.4) { double t = e / 0.4; r = 168 + 50 * t; g = 204 + 6 * t; b = 158 + 10 * t; }
                else if (e < 0.75) { double t = (e - 0.4) / 0.35; r = 218 - 20 * t; g = 210 - 40 * t; b = 168 - 34 * t; }
                else { double t = (e - 0.75) / 0.25; r = 198 + 44 * t; g = 170 + 70 * t; b = 134 + 100 * t; }
                double light = 1.0 + 0.5 * (Math.Cos(6.1 * u + 1.3) * Math.Cos(4.7 * v - 0.4) * 0.25);
                r *= light; g *= light; b *= light;
                double band = e * 14.0 - Math.Floor(e * 14.0);
                if (band < 0.07) { r = r * 0.55 + 60; g = g * 0.55 + 40; b = b * 0.55 + 25; }
                if (Math.Abs(u % 0.125 - 0.0) < 0.0016 || Math.Abs(v % 0.125 - 0.0) < 0.0016) { r = r * 0.7 + 50; g = g * 0.7 + 50; b = b * 0.7 + 55; }
                if (Math.Abs(v - (0.56 + 0.12 * Math.Sin(5.0 * u))) < 0.007) { r = 86; g = 150; b = 214; }
                if (Math.Abs(u - 0.30 - 0.10 * v) < 0.003 || Math.Abs(v - 0.22 - 0.18 * u) < 0.003) { r = 60; g = 55; b = 55; }
                int ir = (int)Math.Min(255, Math.Max(0, r)), ig = (int)Math.Min(255, Math.Max(0, g)), ib = (int)Math.Min(255, Math.Max(0, b));
                px[y * w + x] = unchecked((int)0xFF000000) | (ir << 16) | (ig << 8) | ib;
            }
        }
        return px;
    }

    /// <summary>Writes the picture as it would lie on a window of a plain colour.</summary>
    private static void Save(string name, int[] px, int w, int h)
    {
        if (_pictures == null) return;
        Directory.CreateDirectory(_pictures);
        var flat = new int[w * h];
        const int br = 236, bg = 238, bb = 240;
        for (int i = 0; i < flat.Length; i++)
        {
            int p = px[i], a = (p >> 24) & 255, k = 255 - a;
            int r = ((p >> 16) & 255) + br * k / 255, g = ((p >> 8) & 255) + bg * k / 255, b = (p & 255) + bb * k / 255;
            flat[i] = unchecked((int)0xFF000000) | (Math.Min(255, r) << 16) | (Math.Min(255, g) << 8) | Math.Min(255, b);
        }
        BitmapSource bmp = BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, flat, w * 4);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using var f = File.Create(Path.Combine(_pictures, name + ".png"));
        enc.Save(f);
    }

    /// <summary>Moves the stick along a path the way a mouse would (a place
    /// every 1/120 second) while the water steps 60 times a second.</summary>
    private static void Drive(RippleEngine engine, Func<double, (double U, double V)?> path, double seconds)
    {
        (double U, double V)? last = null;
        int ticks = (int)Math.Round(seconds * 120.0);
        for (int k = 0; k < ticks; k++)
        {
            (double U, double V)? at = path(k / 120.0);
            if (at.HasValue && last.HasValue) engine.Stir(last.Value.U, last.Value.V, at.Value.U, at.Value.V, 1.0 / 120.0);
            last = at;
            if ((k & 1) == 1) engine.StepOnce();
        }
    }

    private static void Steps(RippleEngine engine, double seconds)
    {
        int n = (int)Math.Round(seconds * 60.0);
        for (int k = 0; k < n; k++) engine.StepOnce();
    }

    /// <summary>The energy of the surface: of its motion and of its slopes.</summary>
    private static double Energy(WaveField w)
    {
        double e = 0.0;
        int s = w.Stride;
        for (int j = 1; j <= w.Ny; j++)
        {
            for (int i = 1; i <= w.Nx; i++)
            {
                int c = i + j * s;
                if (w.M[c] == 0f) continue;
                e += 0.5 * w.V[c] * w.V[c];
                double h = w.H[c];
                // each pair of neighbours once: right, below, and the two below on the diagonals
                if (w.M[c + 1] != 0f) e += 0.5 * w.Speed2 * (4.0 / 6.0) * (w.H[c + 1] - h) * (w.H[c + 1] - h);
                if (w.M[c + s] != 0f) e += 0.5 * w.Speed2 * (4.0 / 6.0) * (w.H[c + s] - h) * (w.H[c + s] - h);
                if (w.M[c + s + 1] != 0f) e += 0.5 * w.Speed2 * (1.0 / 6.0) * (w.H[c + s + 1] - h) * (w.H[c + s + 1] - h);
                if (w.M[c + s - 1] != 0f) e += 0.5 * w.Speed2 * (1.0 / 6.0) * (w.H[c + s - 1] - h) * (w.H[c + s - 1] - h);
            }
        }
        return e;
    }

    private static bool AllFinite(params float[][] arrays) => arrays.All(a => a.All(v => !float.IsNaN(v) && !float.IsInfinity(v)));

    private static int Red(int p) => (p >> 16) & 255;
    private static int Green(int p) => (p >> 8) & 255;
    private static int Blue(int p) => p & 255;
    private static int Alpha(int p) => (p >> 24) & 255;

    // ------------------------------------------------------------ the run

    private static string _soundFolder;             // a folder of the test's own with no recordings in it

    private static int Run(string pictures, bool onlyLook, bool onlyWindow, bool onlyDials, bool onlySound)
    {
        _pictures = pictures;
        if (onlySound)
        {
            Sound();
            Console.WriteLine();
            Console.WriteLine("RipplesTest: " + _passed + " passed, " + _failed + " failed"
                + (_notes > 0 ? ", " + _notes + " not looked at (see NOTE)" : ""));
            return _failed == 0 ? 0 : 1;
        }
        if (pictures != null && !onlyWindow && !onlyDials) Look();
        if (onlyLook) return 0;
        // The settings file of the person at this computer: the test must leave it as it finds it.
        string own = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "JennessEnterprises", "WildlifeTools", "ripples_settings.json");
        bool ownThere = File.Exists(own);
        DateTime ownAt = ownThere ? File.GetLastWriteTimeUtc(own) : default;
        if (!onlyWindow && !onlyDials) Water();
        if (!onlyWindow && !onlyDials) Deep();
        if (!onlyWindow) Dials();
        if (!onlyWindow) Rain();
        if (!onlyDials)
        {
            if (!onlyWindow) Pace();
            if (!onlyWindow) Sound();
            TheWindow();
            Side();
        }
        Check("the test has left the settings file of the person at this computer as it found it",
            File.Exists(own) == ownThere && (!ownThere || File.GetLastWriteTimeUtc(own) == ownAt), ownThere ? "there before and after, not written" : "not there before or after");
        Console.WriteLine();
        Console.WriteLine("RipplesTest: " + _passed + " passed, " + _failed + " failed"
            + (_notes > 0 ? ", " + _notes + " not looked at (see NOTE)" : ""));
        return _failed == 0 ? 0 : 1;
    }

    /// <summary>A run of pictures of the water, one for each step (sixty to
    /// a second of the water's time), written as JPEG files f000.jpg and so
    /// on. Played in a browser, one to each turn of the screen, they show how
    /// the water looks when every picture reaches the screen on time, and
    /// what leaving pictures out or smearing them together does to that.
    /// Nothing is checked.</summary>
    private static void Film()
    {
        if (_pictures == null) { Console.WriteLine("FILM needs a folder to write to"); return; }
        const int Size = 400, Count = 360;
        Directory.CreateDirectory(_pictures);
        int[] map = Map(Size, Size);
        var pixels = new int[Size * Size];
        var flat = new int[Size * Size];
        PondShape circle = PondShape.Circle();
        var engine = new RippleEngine(circle);
        var painter = new RipplePainter(circle, Size, Size, engine);
        (double U, double V) At(double t) => (0.5 + 0.30 * Math.Cos(1.6 * t + 0.4), 0.5 + 0.22 * Math.Sin(2.3 * t));
        (double U, double V) last = At(0.0);
        var stones = new[] { (1.5, 0.30, 0.68), (3.6, 0.66, 0.36), (4.9, 0.42, 0.44) };
        int thrown = 0;
        for (int k = 0; k < Count; k++)
        {
            double began = k / 60.0;
            for (int j = 1; j <= 2; j++)            // the pointer is heard from twice in a step
            {
                double t = began + j / 120.0;
                if (t > 3.2) break;                 // the stick is lifted after three seconds
                (double U, double V) p = At(t);
                engine.Stir(last.U, last.V, p.U, p.V, 1.0 / 120.0);
                last = p;
            }
            while (thrown < stones.Length && stones[thrown].Item1 <= began)
            {
                engine.Drop(stones[thrown].Item2, stones[thrown].Item3);
                thrown++;
            }
            engine.StepOnce();
            painter.Paint(engine, map, pixels);
            const int br = 236, bg = 238, bb = 240;
            for (int i = 0; i < flat.Length; i++)
            {
                int p = pixels[i], a = (p >> 24) & 255, rest = 255 - a;
                int r = ((p >> 16) & 255) + br * rest / 255, g = ((p >> 8) & 255) + bg * rest / 255, b = (p & 255) + bb * rest / 255;
                flat[i] = unchecked((int)0xFF000000) | (Math.Min(255, r) << 16) | (Math.Min(255, g) << 8) | Math.Min(255, b);
            }
            BitmapSource bmp = BitmapSource.Create(Size, Size, 96, 96, PixelFormats.Bgr32, null, flat, Size * 4);
            var enc = new JpegBitmapEncoder { QualityLevel = 90 };
            enc.Frames.Add(BitmapFrame.Create(bmp));
            using var f = File.Create(Path.Combine(_pictures, "f" + k.ToString("000") + ".jpg"));
            enc.Save(f);
        }
        Console.WriteLine("FILM " + Count + " pictures of " + Size + " by " + Size + " written to " + _pictures);
    }

    /// <summary>
    /// A film of the water that plays over and over with no break, drawn
    /// over a picture that is handed in (Jeff Jenness, 28 December 2026, for
    /// the help page of the tool: "I'd like to use this image as the map it
    /// is drawn over. Also, can we arrange the drag and ripple pattern so
    /// they repeat themselves without that abrubpt break?").
    ///
    ///     RipplesTest  folder  loop  picture  [height]  [circle | rounded]
    ///
    /// Two films are written, of the circle and of the rounded rectangle
    /// (or the one that is named), each as JPEG files f000.jpg and so on in
    /// a folder of its own, thirty pictures to a second with the blur of
    /// the window's "30 with blur". The height is in pixels (400 unless it
    /// is given); height and width are made even numbers, which a video
    /// file needs (DevScripts/frames_to_mp4.ps1 makes one of the pictures).
    ///
    /// How the break is done away with. What the stick and the stones do is
    /// the same in every round of sixteen seconds, to the step. The water is
    /// first taken through several rounds that are not filmed, until what it
    /// holds at the start of a round is what it will hold at the start of
    /// every later one (the color the stick stirs up stays for half a minute
    /// and more). The colors the stick stirs up go by time and by how far
    /// the stick has gone; how fast they go by the way is set, for the film
    /// only, so that a round passes through the six colors exactly once and
    /// the next round begins on the color this one began on (the usual
    /// number is 0.70; what the film uses is printed). The eddies behind
    /// the stick are of chance and so not quite the same from round to
    /// round; for that, the first pictures of the film are led over from
    /// those of the round after it, so the last picture is followed by one
    /// that the water really went on to. Nothing is checked; the numbers
    /// that are printed say how alike two rounds are.
    /// </summary>
    private static void Loop(string pictureFile, string[] more)
    {
        if (_pictures == null || pictureFile == null || !File.Exists(pictureFile))
        {
            Console.WriteLine("LOOP needs a folder to write to and a picture: RipplesTest <folder> loop <picture>");
            return;
        }
        const int RoundSeconds = 16, Round = RoundSeconds * 60;     // steps of the water in one round
        const int Before = 7;                                       // rounds that are not filmed
        const int Count = Round / 2;                                // pictures in the film: thirty a second
        const int Fade = 24;                                        // pictures led over from the next round
        int High = 400;
        string only = null;
        foreach (string word in more ?? new string[0])
        {
            if (int.TryParse(word, out int high) && high >= 100 && high <= 2000) High = high / 2 * 2;
            else if (word == "circle" || word == "rounded") only = word;
        }
        var image = new BitmapImage();
        image.BeginInit();
        image.CacheOption = BitmapCacheOption.OnLoad;
        image.UriSource = new Uri(pictureFile, UriKind.Absolute);
        image.EndInit();
        image.Freeze();

        // where the stick is at a time of the round (seconds), or nothing while it is lifted: two strokes
        (double U, double V)? Stick(double t)
        {
            if (t >= 0.2 && t <= 4.2)
            {
                double s = t - 0.2;
                return (0.5 + 0.30 * Math.Cos(1.6 * s + 0.4), 0.5 + 0.22 * Math.Sin(2.3 * s));
            }
            if (t >= 8.2 && t <= 12.2)
            {
                double s = t - 8.2;
                return (0.5 - 0.30 * Math.Cos(1.6 * s + 0.4), 0.5 + 0.22 * Math.Sin(2.3 * s + 2.2));
            }
            return null;
        }
        // the stones of a round: the step it falls at, where, and how large
        var stones = new[] { (4.9, 0.30, 0.66, 1.0), (6.1, 0.68, 0.36, 1.4), (7.1, 0.45, 0.50, 1.0), (12.9, 0.66, 0.64, 1.0), (14.0, 0.34, 0.34, 1.3), (15.0, 0.56, 0.47, 1.0) };
        FieldInfo hueField = typeof(RippleEngine).GetField("_hue", BindingFlags.NonPublic | BindingFlags.Instance);

        foreach (bool circle in new[] { true, false })
        {
            string name = circle ? "circle" : "rounded";
            if (only != null && only != name) continue;
            string folder = Path.Combine(_pictures, name);
            Directory.CreateDirectory(folder);
            // the picture: its middle square for the circle, all of it for the rounded rectangle
            int side = Math.Min(image.PixelWidth, image.PixelHeight);
            var part = circle
                ? new Int32Rect((image.PixelWidth - side) / 2, (image.PixelHeight - side) / 2, side, side)
                : new Int32Rect(0, 0, image.PixelWidth, image.PixelHeight);
            int wide = circle ? High : 2 * (int)Math.Round(High * (double)part.Width / part.Height / 2.0);
            var visual = new DrawingVisual();
            RenderOptions.SetBitmapScalingMode(visual, BitmapScalingMode.HighQuality);
            using (DrawingContext dc = visual.RenderOpen()) dc.DrawImage(new CroppedBitmap(image, part), new Rect(0, 0, wide, High));
            var drawn = new RenderTargetBitmap(wide, High, 96, 96, PixelFormats.Pbgra32);
            drawn.Render(visual);
            var map = new int[wide * High];
            drawn.CopyPixels(map, wide * 4, 0);
            PondShape shape = circle ? PondShape.Circle() : PondShape.Rounded((double)wide / High);

            RippleEngine engine = null;
            (double U, double V)? last = null;
            void Step(int step)                     // one step of the water, with what the stick and the stones do in it
            {
                int inRound = step % Round;
                for (int j = 1; j <= 2; j++)        // the pointer is heard from twice in a step
                {
                    (double U, double V)? at = Stick((inRound + j / 2.0) / 60.0);
                    if (at.HasValue && last.HasValue) engine.Stir(last.Value.U, last.Value.V, at.Value.U, at.Value.V, 1.0 / 120.0);
                    last = at;
                }
                foreach (var (when, u, v, size) in stones)
                    if ((int)Math.Round(when * 60.0) == inRound) engine.Drop(u, v, size);
                engine.StepOnce();
            }

            // how far the colors go in a round as the tool has them, and the number that makes it six exactly
            engine = new RippleEngine(shape);
            for (int k = 0; k < Round; k++) Step(k);
            double asUsual = (double)hueField.GetValue(engine);
            double byTime = engine.HueBySecond * RoundSeconds, byPath = (asUsual - byTime) / engine.HueByPath;
            double forFilm = (6.0 - byTime) / byPath;

            engine = new RippleEngine(shape) { HueByPath = forFilm };
            last = null;
            var painter = new RipplePainter(shape, wide, High, engine);
            int step = 0;
            for (; step < Before * Round; step++) Step(step);
            double hueBegan = (double)hueField.GetValue(engine);

            var pixels = new int[wide * High];
            var first = new List<int[]>();          // the first pictures of the round that is filmed, kept to be led over
            void Picture()                          // two steps of the water and one picture, blurred as the window blurs
            {
                Step(step++);
                painter.Keep(engine);
                Step(step++);
                painter.PaintMean(engine, map, pixels);
            }
            void Write(int[] px, int k)
            {
                var flat = new int[px.Length];
                for (int i = 0; i < flat.Length; i++)       // on white, the paper of the help pages
                {
                    int p = px[i], a = (p >> 24) & 255, rest = 255 - a;
                    int r = ((p >> 16) & 255) + rest, g = ((p >> 8) & 255) + rest, b = (p & 255) + rest;
                    flat[i] = unchecked((int)0xFF000000) | (Math.Min(255, r) << 16) | (Math.Min(255, g) << 8) | Math.Min(255, b);
                }
                BitmapSource bmp = BitmapSource.Create(wide, High, 96, 96, PixelFormats.Bgr32, null, flat, wide * 4);
                var enc = new JpegBitmapEncoder { QualityLevel = 88 };
                enc.Frames.Add(BitmapFrame.Create(bmp));
                using var f = File.Create(Path.Combine(folder, "f" + k.ToString("000") + ".jpg"));
                enc.Save(f);
            }
            double Apart(int[] a, int[] b)          // how far two pictures are from one another: the mean over their pixels, of 255
            {
                long sum = 0;
                for (int i = 0; i < a.Length; i++)
                    sum += Math.Abs(((a[i] >> 16) & 255) - ((b[i] >> 16) & 255)) + Math.Abs(((a[i] >> 8) & 255) - ((b[i] >> 8) & 255)) + Math.Abs((a[i] & 255) - (b[i] & 255));
                return sum / (3.0 * a.Length);
            }
            double oneOn = 0.0;
            int[] lastPicture = null;
            for (int k = 0; k < Count; k++)
            {
                Picture();
                if (k < Fade) first.Add((int[])pixels.Clone());
                else Write(pixels, k);
                if (k == 1) oneOn = Apart(first[0], first[1]);
                if (k == Count - 1) lastPicture = (int[])pixels.Clone();
            }
            double hueRound = (double)hueField.GetValue(engine) - hueBegan;
            double roundsApart = 0.0, seam = 0.0;
            for (int k = 0; k < Fade; k++)          // the round after: its first pictures, led over into those of the round that was filmed
            {
                Picture();
                if (k == 0)
                {
                    roundsApart = Apart(first[0], pixels);
                    seam = Apart(lastPicture, pixels);
                }
                double share = (k + 0.5) / Fade;    // of the round that was filmed
                int[] own = first[k];
                var mixed = new int[own.Length];
                for (int i = 0; i < mixed.Length; i++)
                {
                    int p = own[i], q = pixels[i], m = 0;
                    for (int shift = 0; shift < 32; shift += 8)
                        m |= (int)Math.Round(((p >> shift) & 255) * share + ((q >> shift) & 255) * (1.0 - share)) << shift;
                    mixed[i] = m;
                }
                Write(mixed, k);
            }
            Console.WriteLine("LOOP " + name + ": " + Count + " pictures of " + wide + " by " + High + " in " + folder);
            Console.WriteLine("LOOP " + name + ": the colors go by the way at " + forFilm.ToString("0.000") + " for the film (the tool: " + new RippleEngine(shape).HueByPath.ToString("0.00")
                + "; the stick goes " + byPath.ToString("0.00") + " widths in a round); a round passes " + hueRound.ToString("0.0000") + " colors");
            Console.WriteLine("LOOP " + name + ": the first picture of one round and of the next are " + roundsApart.ToString("0.00") + " apart (of 255); the last picture and the one it is followed by "
                + seam.ToString("0.00") + "; two pictures that follow one another within the round " + oneOn.ToString("0.00"));
        }
    }

    // ------------------------------------------------------------ the dials

    private static string _storeFolder;         // where this test's own copy of RipplesStore keeps its file

    private static RippleSettings Dial(double speed = 0.5, double life = 0.5, double colour = 0.5, double stay = 0.5,
        double swirl = 0.5, double map = 0.5) => new RippleSettings(speed, life, colour, stay, swirl, map);

    private static bool SameWater(RippleEngine a, RippleEngine b) =>
        a.Waves.H.SequenceEqual(b.Waves.H) && a.Waves.V.SequenceEqual(b.Waves.V) && a.Water.U.SequenceEqual(b.Water.U)
        && a.Water.V.SequenceEqual(b.Water.V) && a.Water.R.SequenceEqual(b.Water.R) && a.Water.G.SequenceEqual(b.Water.G)
        && a.Water.B.SequenceEqual(b.Water.B) && a.Water.D.SequenceEqual(b.Water.D);

    private static double Rms(float[] a)
    {
        double sum = 0.0;
        foreach (float v in a) sum += (double)v * v;
        return Math.Sqrt(sum / a.Length);
    }

    /// <summary>How alike two surfaces are in shape, whatever their heights: 1 for the same shape.</summary>
    private static double Like(float[] a, float[] b)
    {
        double ab = 0.0, aa = 0.0, bb = 0.0;
        for (int c = 0; c < a.Length; c++) { ab += (double)a[c] * b[c]; aa += (double)a[c] * a[c]; bb += (double)b[c] * b[c]; }
        return ab / Math.Sqrt(aa * bb);
    }

    private static double Sum(float[] a)
    {
        double sum = 0.0;
        foreach (float v in a) sum += v;
        return sum;
    }

    /// <summary>The motion in the body of the water: the sum of the squares of its speeds.</summary>
    private static double Moving(FluidField f)
    {
        double sum = 0.0;
        for (int c = 0; c < f.U.Length; c++) sum += (double)f.U[c] * f.U[c] + (double)f.V[c] * f.V[c];
        return sum;
    }

    /// <summary>How much the water turns, either way.</summary>
    private static double Turning(FluidField f)
    {
        double sum = 0.0;
        int s = f.Stride;
        for (int j = 2; j < f.Ny; j++)
        {
            for (int i = 2; i < f.Nx; i++)
            {
                int c = i + j * s;
                if (f.M[c] == 0f) continue;
                sum += Math.Abs(0.5 * (f.V[c + 1] - f.V[c - 1]) - 0.5 * (f.U[c + s] - f.U[c - s]));
            }
        }
        return sum;
    }

    /// <summary>How far out a stone's first ring is from the middle of a
    /// circular pond: coming in from outside, where the surface first stands
    /// a quarter as high as it does anywhere on the way; the mean of sixteen
    /// directions.</summary>
    private static double Front(WaveField w)
    {
        double mid = w.Nx / 2.0 + 0.5, sum = 0.0;
        for (int k = 0; k < 16; k++)
        {
            double ang = k * Math.PI / 8.0, best = 0.0, frontR = 0.0;
            var ray = new List<(double R, double H)>();
            for (double r = w.Nx / 2.0 - 3.0; r > 4.0; r -= 0.25)
            {
                double x = mid + r * Math.Cos(ang), y = mid + r * Math.Sin(ang);
                int i = (int)x, j = (int)y;
                double tx = x - i, ty = y - j;
                double hv = w.H[i + j * w.Stride] * (1 - tx) * (1 - ty) + w.H[i + 1 + j * w.Stride] * tx * (1 - ty)
                    + w.H[i + (j + 1) * w.Stride] * (1 - tx) * ty + w.H[i + 1 + (j + 1) * w.Stride] * tx * ty;
                ray.Add((r, Math.Abs(hv)));
                if (Math.Abs(hv) > best) best = Math.Abs(hv);
            }
            foreach ((double r, double hv) in ray)
            {
                if (hv >= 0.25 * best) { frontR = r; break; }
            }
            sum += frontR;
        }
        return sum / 16.0;
    }

    /// <summary>Which way the rings of a circular pond are going: where the
    /// surface rises on the side of a slope that faces the middle, a ring is
    /// on its way out; where it rises on the side that faces the edge, a ring
    /// is on its way back in.</summary>
    private static (double Out, double Back) Going(WaveField w)
    {
        double mid = w.Nx / 2.0 + 0.5, outward = 0.0, back = 0.0;
        int s = w.Stride;
        for (int j = 2; j < w.Ny; j++)
        {
            for (int i = 2; i < w.Nx; i++)
            {
                int c = i + j * s;
                if (w.M[c] == 0f || w.M[c - 1] == 0f || w.M[c + 1] == 0f || w.M[c - s] == 0f || w.M[c + s] == 0f) continue;
                double dx = i - mid, dy = j - mid, r = Math.Sqrt(dx * dx + dy * dy);
                if (r < 6.0) continue;
                double slope = (0.5 * (w.H[c + 1] - w.H[c - 1]) * dx + 0.5 * (w.H[c + s] - w.H[c - s]) * dy) / r;
                double p = -w.V[c] * slope;
                if (p > 0.0) outward += p; else back -= p;
            }
        }
        return (outward, back);
    }

    private static void Dials()
    {
        Console.WriteLine("-- the dials");
        string F(double v) => v.ToString("0.000", System.Globalization.CultureInfo.InvariantCulture);
        PondShape circle = PondShape.Circle();
        RippleSettings usual = RippleSettings.Usual;

        // ---- the places
        var odd = new RippleSettings(double.NaN, -3, 7, double.PositiveInfinity, 0.25, 1.0);
        Check("a dial is a place from 0 to 1 whatever it is handed, and something that is not a number is the usual place",
            odd.RingSpeed == 0.5 && odd.RingLife == 0.0 && odd.Colour == 1.0 && odd.ColourStay == 0.5 && odd.Swirl == 0.25 && odd.MapShows == 1.0
            && usual.SameAs(Dial()) && !usual.SameAs(Dial(swirl: 0.51)) && !usual.SameAs(null));
        Check("the usual places are the water's own numbers, exactly: all six dials in the middle",
            usual.RingSpeed == 0.5 && usual.RingLife == 0.5 && usual.Colour == 0.5 && usual.ColourStay == 0.5 && usual.Swirl == 0.5 && usual.MapShows == 0.5
            && usual.WaveSteps == 2 && (float)usual.Speed2 == WaveField.UsualSpeed2 && (float)usual.WaveKeep == WaveField.UsualKeep
            && (float)usual.WaveLevel == WaveField.UsualLevel && (float)usual.PushScale == 1f && (float)usual.BobScale == 1f && (float)usual.StoneSlower == 1f
            && (float)usual.ColourKeep == FluidField.UsualColourKeep && (float)usual.Thin == FluidField.UsualThin && usual.ColourFactor == 1.0
            && new RippleEngine(PondShape.Circle()).Water.FlowKeep == FluidField.UsualFlowKeep
            && usual.SwirlFactor == 1.0 && usual.WaterVeil(0.26f) == 0.26f && usual.ColourVeil(0.80f) == 0.80f,
            "steps " + usual.WaveSteps + ", Speed2 " + F(usual.Speed2) + ", rings last " + F(usual.RingSeconds) + " s");
        bool stable = true, onSpeed = true, rising = true;
        double lastSpeed = 0.0, mostSpeed2 = 0.0;
        int mostSteps = 0, leastSteps = 99;
        double usualDistance = 2.0 * Math.Sqrt(WaveField.UsualSpeed2);
        for (int k = 0; k <= 1000; k++)
        {
            RippleSettings s = Dial(speed: k / 1000.0);
            if (!(s.Speed2 > 0.0 && s.Speed2 <= RippleSettings.Speed2Most + 1e-12) || s.WaveSteps < 1) stable = false;
            double speed = Math.Sqrt(s.Speed2) * s.WaveSteps;
            if (Math.Abs(speed - s.SpeedFactor * usualDistance) > 1e-9) onSpeed = false;
            if (speed <= lastSpeed) rising = false;
            lastSpeed = speed;
            mostSpeed2 = Math.Max(mostSpeed2, s.Speed2);
            mostSteps = Math.Max(mostSteps, s.WaveSteps);
            leastSteps = Math.Min(leastSteps, s.WaveSteps);
        }
        Check("at every place of the speed dial the step of the surface is one that cannot run away (Speed2 at most 0.5, where it is stable under 0.75), and the rings go from half the usual speed to twice it",
            stable && onSpeed && rising && leastSteps == 1 && mostSteps == 4 && Math.Abs(Dial(speed: 0).SpeedFactor - 0.5) < 1e-12 && Math.Abs(Dial(speed: 1).SpeedFactor - 2.0) < 1e-12,
            "Speed2 at most " + F(mostSpeed2) + ", " + leastSteps + " to " + mostSteps + " steps of the surface to a step of the water");

        // ---- the usual dials leave the water as it was, and every dial does something
        void Play(RippleEngine e)
        {
            Drive(e, t => (0.3 + 0.4 * t, 0.45 + 0.08 * Math.Sin(7 * t)), 1.0);
            e.Drop(0.4, 0.62, 1.3);
            Steps(e, 0.7);
        }
        const int Small = 320;
        int[] map = Map(Small, Small);
        var asBuilt = new RippleEngine(circle);
        var painter = new RipplePainter(circle, Small, Small, asBuilt);
        Play(asBuilt);
        var asBuiltPicture = new int[Small * Small];
        painter.Paint(asBuilt, map, asBuiltPicture);
        var dialled = new RippleEngine(circle) { Settings = Dial() };
        Play(dialled);
        var picture = new int[Small * Small];
        painter.Paint(dialled, map, picture);
        Check("with every dial at its usual place the water is the water as it was before there were dials, to the last bit, and so is its picture",
            SameWater(asBuilt, dialled) && picture.SequenceEqual(asBuiltPicture) && AllFinite(asBuilt.Waves.H, asBuilt.Water.D));
        string[] names = { "speed of the rings", "how long the rings last", "color stirred up", "how long the color stays", "swirl", "map showing through" };
        RippleSettings[] moved = { Dial(speed: 0.6), Dial(life: 0.6), Dial(colour: 0.6), Dial(stay: 0.6), Dial(swirl: 0.6), Dial(map: 0.6) };
        var idle = new List<string>();
        for (int k = 0; k < moved.Length; k++)
        {
            var e = new RippleEngine(circle) { Settings = moved[k] };
            Play(e);
            painter.Paint(e, map, picture);
            bool water = SameWater(asBuilt, e), seen = picture.SequenceEqual(asBuiltPicture);
            // the map dial changes the picture and leaves the water alone; every other dial changes the water
            if (k == 5 ? !water || seen : water) idle.Add(names[k]);
        }
        Check("and each of the six dials, moved a little, changes it: five the water itself, the map dial only its picture", idle.Count == 0,
            idle.Count == 0 ? "" : "nothing changed by: " + string.Join(", ", idle));

        // ---- the speed of the rings
        double[] places = { 0.0, 0.25, 0.5, 0.75, 1.0 };
        var fronts = new double[5];
        var heights = new double[5];
        var fields = new float[5][];
        for (int k = 0; k < 5; k++)
        {
            RippleSettings s = Dial(speed: places[k], life: 1.0);       // rings that last, so that what is compared is the rings and not what is left of them
            var e = new RippleEngine(circle) { Settings = s };
            e.Drop(0.5, 0.5);
            int steps = (int)Math.Round(62.0 / s.SpeedFactor);          // twice as fast, half as long
            for (int i = 0; i < steps; i++) e.StepOnce();
            fronts[k] = Front(e.Waves);
            heights[k] = Rms(e.Waves.H);
            fields[k] = (float[])e.Waves.H.Clone();
        }
        Check("Speed of the rings: at half the speed a stone's first ring is as far out after twice the time, at twice the speed after half the time, and so in between",
            fronts[2] > 60 && fronts.All(f => Math.Abs(f - fronts[2]) < 0.08 * fronts[2]),
            "the first ring at " + string.Join(", ", fronts.Select(f => f.ToString("0.0"))) + " cells for the dial at 0, 0.25, 0.5, 0.75 and 1");
        Check("and they are the same rings, as far apart and as high, only sooner or later",
            Like(fields[0], fields[2]) > 0.99 && Like(fields[4], fields[2]) > 0.99 && Like(fields[1], fields[2]) > 0.8 && Like(fields[3], fields[2]) > 0.8
            && heights.All(h => h > 0.75 * heights[2] && h < 1.3 * heights[2]),
            "alike " + string.Join(", ", fields.Select(f => Like(f, fields[2]).ToString("0.000"))) + "; heights against the usual "
            + string.Join(", ", heights.Select(h => (h / heights[2]).ToString("0.00"))));

        // a dial moved while rings are on the water: they go on as rings
        var onWay = new RippleEngine(circle) { Settings = Dial(speed: 0.07, life: 1.0) };
        onWay.Drop(0.5, 0.5);
        Steps(onWay, 100 / 60.0);
        (double out0, double back0) = Going(onWay.Waves);
        double front0 = Front(onWay.Waves);
        onWay.Settings = Dial(speed: 0.05, life: 1.0);       // a little slower, and one step of the surface where there were two
        Steps(onWay, 40 / 60.0);
        (double out1, double back1) = Going(onWay.Waves);
        Check("the speed dial moved while rings are on the water: they go on outward as they were, and no part of them turns back",
            onWay.WaveStepsEach == 1 && Front(onWay.Waves) > front0 + 20 && back0 / out0 < 0.05 && back1 / out1 < back0 / out0 + 0.02,
            "going back, as a share of going out: " + F(back0 / out0) + " before and " + F(back1 / out1) + " after; the first ring from "
            + front0.ToString("0.0") + " to " + Front(onWay.Waves).ToString("0.0") + " cells");

        // ---- how long the rings last
        double Lasting(RippleSettings s)
        {
            var e = new RippleEngine(circle) { Settings = s };
            e.Drop(0.5, 0.5);
            Steps(e, 70 / 60.0);            // the stone is done
            double e0 = Energy(e.Waves);
            Steps(e, 2.0);
            return Energy(e.Waves) / e0;
        }
        // (the surface also goes back to level, very slowly: that takes about a hundredth more in two seconds)
        double Expected(RippleSettings s) => Math.Exp(-2.0 / s.RingSeconds) * 0.988;
        RippleSettings[] lives = { Dial(life: 0.0), Dial(life: 0.5), Dial(life: 1.0), Dial(speed: 0.0, life: 0.5), Dial(speed: 1.0, life: 0.5) };
        double[] left = lives.Select(Lasting).ToArray();
        bool lifeRight = true;
        for (int k = 0; k < lives.Length; k++) if (Math.Abs(left[k] / Expected(lives[k]) - 1.0) > 0.08) lifeRight = false;
        Check("How long the rings last: in two seconds they keep the share of their energy that the dial says, a quarter as long at the left end and four times as long at the right, whatever their speed",
            lifeRight && left[0] < left[1] && left[1] < left[2] && Math.Abs(Dial(life: 0).RingSeconds * 4 - usual.RingSeconds) < 1e-9
            && Math.Abs(Dial(life: 1).RingSeconds - usual.RingSeconds * 4) < 1e-9,
            "kept " + string.Join(", ", left.Select(F)) + " where " + string.Join(", ", lives.Select(s => F(Expected(s)))) + " was expected; the rings last "
            + string.Join(", ", new[] { 0.0, 0.5, 1.0 }.Select(d => Dial(life: d).RingSeconds.ToString("0.0"))) + " s");

        // ---- the stick: colour, how long it stays, swirl
        RippleEngine Stirred(RippleSettings s)
        {
            var e = new RippleEngine(circle) { Settings = s };
            Drive(e, t => t < 0.5 ? (0.25 + t, 0.5) : ((double U, double V)?)null, 0.5);     // half the width in half a second
            return e;
        }
        RippleEngine none = Stirred(Dial(colour: 0.0)), third = Stirred(Dial(colour: 0.25)), plain = Stirred(Dial()), most = Stirred(Dial(colour: 1.0));
        double c0 = Sum(none.Water.D), c1 = Sum(third.Water.D), c2 = Sum(plain.Water.D), c3 = Sum(most.Water.D);
        // A cell holds only so much colour (FluidField.Most), and at three times the usual the middle of the
        // stick's path is full. So the three times is looked for in water whose cells can hold any amount.
        RippleEngine Roomy(RippleSettings s)
        {
            var e = new RippleEngine(circle) { Settings = s };
            e.Water.Most = 1000f;
            Drive(e, t => t < 0.5 ? (0.25 + t, 0.5) : ((double U, double V)?)null, 0.5);
            return e;
        }
        double roomyUsual = Sum(Roomy(Dial()).Water.D), roomyMost = Sum(Roomy(Dial(colour: 1.0)).Water.D);
        Check("Color stirred up: none at the left end, a third of the usual a quarter of the way along, three times the usual at the right end; but a cell holds only so much, and no more than that is in any",
            c0 == 0.0 && none.Water.R.All(v => v == 0f) && none.Water.Colour() == 0f && c2 > 1.0 && c1 / c2 > 0.31 && c1 / c2 < 0.36
            && roomyMost / roomyUsual > 2.95 && roomyMost / roomyUsual < 3.05 && c3 > 2.0 * c2 && c3 <= 3.0 * c2 * 1.001
            && most.Water.Colour() <= most.Water.Most * 1.001 && plain.Water.Colour() < most.Water.Most
            && Moving(none.Water) > 0.0 && none.Waves.Slopes() > 0.02,
            "against the usual: " + F(c0 / c2) + ", " + F(c1 / c2) + ", and at the right end " + F(roomyMost / roomyUsual) + " where a cell can hold any amount and "
            + F(c3 / c2) + " as shipped (most in a cell " + most.Water.Colour().ToString("0.00") + " of " + most.Water.Most.ToString("0.0") + ", as usual "
            + plain.Water.Colour().ToString("0.00") + "); and the stick still moves the water and wakes the surface with no color in it");

        double Staying(RippleSettings s)
        {
            RippleEngine e = Stirred(s);
            double before = Sum(e.Water.D);
            Steps(e, 3.0);
            return Sum(e.Water.D) / before;
        }
        double s0 = Staying(Dial(stay: 0.0)), s1 = Staying(Dial()), s2 = Staying(Dial(stay: 1.0));
        Check("How long the color stays: three seconds on, least of it is left with the dial at its left end and most with it at its right",
            s0 < s1 - 0.05 && s1 < s2 - 0.02 && s2 <= 1.02 && s0 > 0.2 && Math.Abs(Dial(stay: 0).StayFactor - 0.25) < 1e-12 && Math.Abs(Dial(stay: 1).StayFactor - 4.0) < 1e-12,
            "left of it " + F(s0) + ", " + F(s1) + " and " + F(s2));
        var brief = Stirred(Dial(stay: 0.0));
        int waited = 0;
        while (!brief.AtRest && waited < 60 * 60)
        {
            brief.StepOnce();
            waited++;
        }
        Check("and with the dial at its left end the water is at rest within a minute of one stroke of the stick", brief.AtRest,
            "after " + (waited / 60.0).ToString("0") + " seconds");

        double t0 = Turning(Stirred(Dial(swirl: 0.0)).Water), t1 = Turning(plain.Water), t2 = Turning(Stirred(Dial(swirl: 1.0)).Water);
        Check("Swirl: the water turns least behind the stick with the dial at its left end, where no eddies are shed, and most with it at its right",
            t0 > 0.0 && t0 < 0.9 * t1 && t2 > 1.25 * t1 && Dial(swirl: 0).SwirlFactor == 0.0 && Math.Abs(Dial(swirl: 1).SwirlFactor - 2.5) < 1e-12,
            "turning " + F(t0) + ", " + F(t1) + " and " + F(t2));

        // ---- how much of the map shows
        int mid = (Small / 2) * Small + Small / 2, under = map[mid];
        var calmEngine = new RippleEngine(circle);
        double[] hidden = new double[3], trail = new double[3];
        bool veils = true;
        for (int k = 0; k < 3; k++)
        {
            RippleSettings s = Dial(map: k * 0.5);
            calmEngine.Settings = s;
            painter.Paint(calmEngine, map, picture);
            float veil = s.WaterVeil(painter.WaterVeil);
            hidden[k] = Math.Abs(Red(picture[mid]) - Red(under)) + Math.Abs(Green(picture[mid]) - Green(under)) + Math.Abs(Blue(picture[mid]) - Blue(under));
            if (Math.Abs(Red(picture[mid]) - (Red(under) + (painter.WaterRed - Red(under)) * veil)) > 2
                || Math.Abs(Green(picture[mid]) - (Green(under) + (painter.WaterGreen - Green(under)) * veil)) > 2
                || Math.Abs(Blue(picture[mid]) - (Blue(under) + (painter.WaterBlue - Blue(under)) * veil)) > 2) veils = false;
            // and the colour the stick left: how far the picture is from the map along the stick's path
            plain.Settings = s;
            painter.Paint(plain, map, picture);
            double far = 0.0;
            int count = 0;
            for (int x = (int)(0.32 * Small); x < (int)(0.70 * Small); x++)
            {
                int p = picture[(Small / 2) * Small + x], q = map[(Small / 2) * Small + x];
                far += Math.Abs(Red(p) - Red(q)) + Math.Abs(Green(p) - Green(q)) + Math.Abs(Blue(p) - Blue(q));
                count++;
            }
            trail[k] = far / count;
        }
        plain.Settings = usual;
        Check("Map showing through: the still water hides most of the map with the dial at its left end, a quarter of it in the middle and a twentieth at its right end",
            veils && hidden[0] > hidden[1] && hidden[1] > hidden[2] && Math.Abs(Dial(map: 0).WaterVeil(0.26f) - 0.66f) < 1e-6
            && Math.Abs(Dial(map: 1).WaterVeil(0.26f) - 0.05f) < 1e-6,
            "the middle of the picture is " + string.Join(", ", hidden.Select(h => h.ToString("0"))) + " from the map");
        Check("and the color the stick left hides less of the map as the dial goes to the right", trail[0] > trail[1] + 3 && trail[1] > trail[2] + 3,
            "along the stick's path the picture is " + string.Join(", ", trail.Select(h => h.ToString("0.0"))) + " from the map");

        // ---- hard use at the ends of the dials, and with the dials moved all the while
        var rng = new Random(20261228);
        RippleSettings Any() => new RippleSettings(rng.NextDouble(), rng.NextDouble(), rng.NextDouble(), rng.NextDouble(), rng.NextDouble(), rng.NextDouble());
        var wild = new List<RippleSettings>
        {
            new RippleSettings(0, 0, 0, 0, 0, 0), new RippleSettings(1, 1, 1, 1, 1, 1), new RippleSettings(1, 0, 1, 1, 1, 1),
            new RippleSettings(0, 1, 1, 0, 1, 0), Any(), Any(), null,
        };
        bool numbers = true, bounded = true, dry = true;
        var said = new List<string>();
        var watch = Stopwatch.StartNew();
        double slowest = 0.0;
        foreach (RippleSettings given in wild)
        {
            var e = new RippleEngine(circle) { Settings = given ?? Any() };
            double mostH = 0.0, mostFlow = 0.0, mostColour = 0.0, mostSwirl = 1.0;
            watch.Restart();
            for (int round = 0; round < 4; round++)
            {
                if (given == null) e.Settings = Any();          // the last water has its dials moved between every two strokes
                mostSwirl = Math.Max(mostSwirl, e.Settings.SwirlFactor);
                double a0 = rng.NextDouble() * 6.283, turn = (rng.NextDouble() - 0.5) * 30.0, rad = 0.15 + 0.33 * rng.NextDouble();
                Drive(e, t => (0.5 + rad * Math.Cos(a0 + turn * t), 0.5 + (rad + 0.05 * Math.Sin(40 * t)) * Math.Sin(a0 + turn * t)), 1.0);
                for (int k = 0; k < 3; k++) e.Drop(rng.NextDouble(), rng.NextDouble(), 0.5 + 2.0 * rng.NextDouble());
                Steps(e, 0.5);
                mostH = Math.Max(mostH, e.Waves.H.Max(v => Math.Abs(v)));
                mostFlow = Math.Max(mostFlow, e.Water.Motion());
                mostColour = Math.Max(mostColour, e.Water.Colour());
            }
            slowest = Math.Max(slowest, watch.Elapsed.TotalMilliseconds / 360.0);
            if (!AllFinite(e.Waves.H, e.Waves.V, e.Water.U, e.Water.V, e.Water.D, e.Water.R, e.Water.G, e.Water.B)) numbers = false;
            if (!(mostH < 20 && mostFlow < 2 * e.StickFastest * 1.5 * mostSwirl && mostColour <= e.Water.Most * 1.001)) bounded = false;
            for (int c = 0; c < e.Waves.M.Length; c++)
                if (e.Waves.M[c] == 0f && (e.Waves.H[c] != 0f || e.Waves.V[c] != 0f)) dry = false;
            // (the cells just outside the water are given the colour of the water they touch, by design: FluidField.Shore)
            for (int c = 0; c < e.Water.M.Length; c++)
                if (e.Water.M[c] == 0f && (e.Water.U[c] != 0f || e.Water.V[c] != 0f)) dry = false;
            said.Add(mostH.ToString("0.0") + "/" + mostFlow.ToString("0.00") + "/" + mostColour.ToString("0.00"));
        }
        Check("with every dial at its left end, every dial at its right, mixtures of the two, dials at random and dials moved all the while, hard stirring and stones leave every number a number, none run away, and nothing outside the water",
            numbers && bounded && dry, (numbers ? "" : "NOT A NUMBER somewhere; ") + (bounded ? "" : "RUN AWAY; ") + (dry ? "" : "MOTION OUTSIDE THE WATER; ")
            + "highest water / fastest flow / most color: " + string.Join("  ", said) + "; a step took at most " + slowest.ToString("0.0") + " ms");

        // ---- the file the window keeps its sliders in
        _storeFolder = Path.Combine(Path.GetTempPath(), "RipplesTest_store_" + Environment.ProcessId);
        string usualPath = RipplesStore.PathToFile();
        RipplesStore.FolderOverride = _storeFolder;
        string file = RipplesStore.PathToFile();
        RipplesStore fresh = RipplesStore.Load();
        bool nothingYet = !File.Exists(file) && fresh != null && fresh.Dials().SameAs(usual) && !fresh.SideOpen
            && fresh.RainVolume == 0.7 && fresh.NatureVolume == 0.7 && fresh.SplashVolume == 0.7;
        RippleSettings mine = new RippleSettings(0.1, 0.9, 0.3, 0.7, 0.2, 0.8);
        RipplesStore.Save(mine, true, 0.25, 0.9, 0.55);
        RipplesStore back = RipplesStore.Load();
        bool kept = File.Exists(file) && back.Dials().SameAs(mine) && back.SideOpen && back.RainVolume == 0.25 && back.NatureVolume == 0.9
            && back.SplashVolume == 0.55;
        File.WriteAllText(file, "{ \"ring_speed\": 7, \"rain_volume\": 9, \"nature_volume\": -1, \"splash_volume\": 4, \"settings_open\": false }");
        RipplesStore outside = RipplesStore.Load();
        bool broughtIn = outside.Dials().RingSpeed == 1.0 && outside.Dials().Swirl == 0.5 && !outside.SideOpen
            && outside.RainVolume == 1.0 && outside.NatureVolume == 0.0 && outside.SplashVolume == 1.0;
        File.WriteAllText(file, "this is not a settings file {{{");
        bool spoiled = RipplesStore.Load().Dials().SameAs(usual);
        File.WriteAllText(file, "{ \"swirl\": \"a great deal\" }");
        bool wrongKind = RipplesStore.Load().Dials().SameAs(usual);
        RipplesStore.Save(null, false, 0.5, 0.5, 0.5);
        bool noSound = File.ReadAllText(file).Contains("a great deal");      // with no dials to keep, nothing was written
        RipplesStore.Save(mine, false, 0.25, 0.9, 0.55);
        string written = File.ReadAllText(file);
        bool silentFile = !written.Contains("rain_on") && !written.Contains("nature_on") && !written.Contains("splash_on") && !written.Contains("viscosity")
            && written.Contains("rain_volume") && written.Contains("nature_volume") && written.Contains("splash_volume");
        Check("the file keeps how loud each of the three sounds was and never whether a sound was on, so the window cannot begin a sound by itself",
            noSound && silentFile, written.Replace("\r", "").Replace("\n", " "));
        Check("the sliders are kept in a file of their own beside the add-in's other settings, and come back as they were left; with no file, a spoiled file or numbers out of range the window gets the usual settings or the nearest that make sense",
            nothingYet && kept && broughtIn && spoiled && wrongKind && Path.GetFileName(usualPath) == "ripples_settings.json"
            && usualPath.EndsWith(Path.Combine("JennessEnterprises", "WildlifeTools", "ripples_settings.json"), StringComparison.Ordinal)
            && Path.GetDirectoryName(file) == _storeFolder,
            "no file " + nothingYet + ", kept " + kept + ", out of range " + broughtIn + ", spoiled " + spoiled + ", wrong kind " + wrongKind);

        // Build 1.128.151.14 had a slider for the thickness of the water and kept its place as "viscosity".
        // There is no such thing any more: a file of that build is read for the rest of what it holds.
        File.WriteAllText(file, "{ \"ring_speed\": 0.2, \"viscosity\": 1, \"settings_open\": true }");
        RipplesStore older = RipplesStore.Load();
        Check("a file kept by the build that had a slider for the thickness of the water is read as before, and its thickness is passed over",
            older.Dials().SameAs(Dial(speed: 0.2)) && older.SideOpen && older.SplashVolume == 0.7,
            "speed of the rings " + older.Dials().RingSpeed + ", settings open " + older.SideOpen);
    }

    /// <summary>Where the recordings are in the repository: WildlifeTools/Sounds.</summary>
    private static string SoundsFolder()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        string folder = dir == null ? null : Path.Combine(dir.FullName, "WildlifeTools", "Sounds");
        return folder != null && Directory.Exists(folder) ? folder : null;
    }

    /// <summary>The two sounds: the plan of what is heard when (plain
    /// numbers), and the player with the real recordings. Every player is
    /// muted: NOTHING IS HEARD.</summary>
    private static void Sound()
    {
        // ---- the plan: his rules, over four hours of each of forty runs of chance, looked at four times a second
        double[] others = { 84.0, 128.0, 62.0, 12.0, 38.0, 44.0 };      // about the lengths of the six other recordings, in seconds
        const double CoyoteLength = 69.0, Tick = 0.25, Hours = 4.0;
        bool quietBefore = true, firstRight = true, gapRight = true, endRight = true;
        double coyFirstLow = 1e9, coyFirstHigh = 0, coyGapLow = 1e9, coyGapHigh = 0, loonGapLow = 1e9, loonGapHigh = 0;
        double heard = 0.0, span = 0.0;
        int plays = 0;
        for (int seed = 1; seed <= 40; seed++)
        {
            var plan = new SoundPlan(new Random(seed));
            int coyotes = plan.Add(SoundPlan.Rule.Coyotes);
            int[] rest = others.Select(_ => plan.Add(SoundPlan.Rule.Others)).ToArray();
            double on = 1000.0 + 7.0 * seed;
            plan.SetLength(coyotes, CoyoteLength, on - 20.0);
            for (int k = 0; k < rest.Length; k++) plan.SetLength(rest[k], others[k], on - 20.0);
            if (plan.Due(on - 1.0).Count != 0 || !double.IsNaN(plan.Next(coyotes)) || plan.On) quietBefore = false;
            plan.Begin(on);
            double first = plan.Next(coyotes) - on;
            if (!(first >= 10.0 && first <= 180.0)) firstRight = false;
            coyFirstLow = Math.Min(coyFirstLow, first);
            coyFirstHigh = Math.Max(coyFirstHigh, first);
            for (int k = 0; k < rest.Length; k++)
            {
                double f = plan.Next(rest[k]) - on;
                if (!(f >= 5.0 && f <= 5.0 * others[k])) firstRight = false;
            }
            var lastEnd = new Dictionary<int, double>();
            for (double now = on; now < on + Hours * 3600.0; now += Tick)
            {
                foreach (int k in plan.Due(now))
                {
                    double length = k == coyotes ? CoyoteLength : others[Array.IndexOf(rest, k)];
                    if (Math.Abs(plan.Until(k) - (now + length)) > 1e-9) endRight = false;
                    if (lastEnd.TryGetValue(k, out double ended))
                    {
                        double gap = now - ended;       // the silence from the end of one playing to the beginning of the next
                        double least = k == coyotes ? 300.0 : 3.0 * length, most = k == coyotes ? 600.0 : 5.0 * length;
                        if (!(gap >= least && gap <= most + Tick)) gapRight = false;
                        if (k == coyotes)
                        {
                            coyGapLow = Math.Min(coyGapLow, gap);
                            coyGapHigh = Math.Max(coyGapHigh, gap);
                        }
                        else if (k == rest[1])
                        {
                            loonGapLow = Math.Min(loonGapLow, gap);
                            loonGapHigh = Math.Max(loonGapHigh, gap);
                        }
                    }
                    lastEnd[k] = plan.Until(k);
                    if (k != coyotes) heard += length;
                    plays++;
                }
            }
            span += Hours * 3600.0 * rest.Length;
        }
        double share = heard / span;
        Check("the plan of the nature sounds keeps his rules: the coyotes are first heard between 10 seconds and 3 minutes after the sounds are switched on and are then silent for 5 to 10 minutes after each time; every other recording is silent for 3 to 5 times its own length after each time, and is first heard between 5 seconds and 5 times its length; each time is taken from the whole of its range",
            quietBefore && firstRight && gapRight && endRight && plays > 2000
            && coyFirstLow < 40.0 && coyFirstHigh > 150.0 && coyGapLow < 330.0 && coyGapHigh > 570.0 && loonGapLow < 3.2 * 128.0 && loonGapHigh > 4.8 * 128.0
            && share > 0.17 && share < 0.23,
            plays + " playings in 40 runs of 4 hours; the coyotes first after " + coyFirstLow.ToString("0") + " to " + coyFirstHigh.ToString("0")
            + " s, then silent " + coyGapLow.ToString("0") + " to " + coyGapHigh.ToString("0") + " s; the loon (128 s) silent " + loonGapLow.ToString("0") + " to "
            + loonGapHigh.ToString("0") + " s; each of the six other recordings is sounding " + (100.0 * share).ToString("0.0") + " percent of the time"
            + (quietBefore ? "" : "; PLANNED BEFORE IT WAS ON") + (firstRight ? "" : "; A FIRST TIME OUT OF RANGE") + (gapRight ? "" : "; A SILENCE OUT OF RANGE")
            + (endRight ? "" : "; AN END WRONG"));

        var p2 = new SoundPlan(new Random(3));
        int a = p2.Add(SoundPlan.Rule.Others), b = p2.Add(SoundPlan.Rule.Coyotes), c = p2.Add(SoundPlan.Rule.Others), d = p2.Add(null);
        p2.SetLength(a, 20.0, 0.0);
        foreach (double no in new[] { double.NaN, 0.0, -3.0, double.PositiveInfinity }) p2.SetLength(c, no, 0.0);     // not a length
        p2.SetLength(99, 5.0, 0.0);
        p2.SetLength(-1, 5.0, 0.0);
        p2.Begin(50.0);
        bool unknown = !double.IsNaN(p2.Next(a)) && double.IsNaN(p2.Next(b)) && double.IsNaN(p2.Next(c)) && double.IsNaN(p2.Next(d)) && double.IsNaN(p2.Next(99));
        p2.SetLength(b, 69.0, 50.4);        // its file opened four tenths of a second after the sounds were switched on
        bool late = p2.Next(b) >= 60.0 && p2.Next(b) <= 230.0;
        p2.SetLength(d, 10.0, 400.0);       // one that opened very late is not planned for a moment that has passed
        bool veryLate = p2.Next(d) == 400.0;
        IList<int> once = p2.Due(3650.0);   // the computer slept for an hour
        bool eachOnce = once.Count == 3 && once.Distinct().Count() == 3 && !once.Contains(c) && p2.Due(3650.0).Count == 0
            && p2.Next(a) >= 3650.0 + 20.0 + 60.0 && p2.Next(a) <= 3650.0 + 20.0 + 100.0 && p2.Next(b) >= 3650.0 + 69.0 + 300.0 && p2.Next(b) <= 3650.0 + 69.0 + 600.0;
        p2.End();
        bool ended2 = !p2.On && double.IsNaN(p2.Next(a)) && double.IsNaN(p2.Next(b)) && p2.Due(1e7).Count == 0 && p2.Length(a) == 20.0;
        p2.Begin(9000.0);
        bool again = p2.On && p2.Next(a) >= 9005.0 && p2.Next(a) <= 9100.0 && p2.Next(b) >= 9010.0 && p2.Next(b) <= 9180.0 && double.IsNaN(p2.Next(c));
        Check("a recording whose length is not known is not planned, and one whose file opens a little late is planned from the moment the sounds were switched on; a caller that comes an hour late is given each recording once and nothing piles up; switched off, nothing is planned, and switched on again everything is planned anew",
            unknown && late && veryLate && eachOnce && ended2 && again,
            "unknown lengths " + unknown + ", opened late " + late + ", opened very late " + veryLate + ", an hour late " + eachOnce + ", off " + ended2 + ", on again " + again);

        // ---- the opener: one sound is heard at once when the sounds are switched on, and after that by its rule
        bool atOnce = true, thenByRule = true, restByRule = true;
        for (int seed = 1; seed <= 40; seed++)
        {
            var plan = new SoundPlan(new Random(seed));
            int coyotes = plan.Add(SoundPlan.Rule.Coyotes);
            int[] rest = others.Select(_ => plan.Add(SoundPlan.Rule.Others)).ToArray();
            plan.SetLength(coyotes, CoyoteLength, 0.0);
            for (int k = 0; k < rest.Length; k++) plan.SetLength(rest[k], others[k], 0.0);
            int which = seed % rest.Length;
            double on = 500.0 + seed, length = others[which];
            if (plan.Opener != -1) atOnce = false;
            plan.Begin(on, rest[which]);
            if (plan.Opener != rest[which] || plan.Next(rest[which]) != on) atOnce = false;
            double coyFirst = plan.Next(coyotes) - on;
            if (!(coyFirst >= 10.0 && coyFirst <= 180.0)) restByRule = false;
            for (int k = 0; k < rest.Length; k++)
            {
                double f = plan.Next(rest[k]) - on;
                if (k != which && !(f >= 5.0 && f <= 5.0 * others[k])) restByRule = false;
            }
            IList<int> first = plan.Due(on);
            if (first.Count != 1 || first[0] != rest[which] || plan.Until(rest[which]) != on + length) atOnce = false;
            double silent = plan.Next(rest[which]) - (on + length);
            if (!(silent >= 3.0 * length && silent <= 5.0 * length)) thenByRule = false;
            plan.End();
            if (plan.Opener != -1 || !double.IsNaN(plan.Next(rest[which]))) atOnce = false;
        }
        var p3 = new SoundPlan(new Random(5));
        int e = p3.Add(SoundPlan.Rule.Others), g = p3.Add(SoundPlan.Rule.Others);
        p3.SetLength(e, 20.0, 0.0);
        p3.Begin(50.0, g);                  // the opener's file has not been opened yet
        bool waitsForFile = p3.Opener == g && double.IsNaN(p3.Next(g)) && p3.Due(50.2).Count == 0;
        p3.SetLength(g, 30.0, 50.4);        // it opens four tenths of a second later, and is heard then
        waitsForFile = waitsForFile && p3.Next(g) == 50.4 && p3.Due(50.5).SequenceEqual(new[] { g }) && p3.Next(g) >= 50.5 + 30.0 + 90.0 && p3.Next(g) <= 50.5 + 30.0 + 150.0;
        p3.End();
        p3.Begin(900.0, 99);                // no such sound: nothing opens, and everything is by its rule
        bool noSuch = p3.Opener == -1 && p3.Next(e) >= 905.0 && p3.Next(e) <= 1000.0 && p3.Next(g) >= 905.0 && p3.Next(g) <= 1050.0;
        p3.End();
        p3.Begin(2000.0);                   // none named
        bool noneNamed = p3.Opener == -1 && p3.Next(e) >= 2005.0 && p3.Next(g) >= 2005.0;
        Check("one sound may open: named when the sounds are switched on, it is heard at that moment and no other is; after that it is silent for 3 to 5 times its length like the rest, and every other sound keeps its rule; an opener whose file is not yet open is heard the moment it is; a number that is no sound, or none, opens nothing",
            atOnce && thenByRule && restByRule && waitsForFile && noSuch && noneNamed,
            "at once " + atOnce + ", then by its rule " + thenByRule + ", the rest by theirs " + restByRule + ", waits for its file " + waitsForFile
            + ", no such sound " + noSuch + ", none named " + noneNamed);

        // ---- the player, with the real recordings, every one of them muted
        string sounds = SoundsFolder();
        if (sounds == null)
        {
            Note("the folder of the recordings (WildlifeTools/Sounds) was not found, so the player is not tried here");
            return;
        }
        AmbientPlayer.Silent = true;
        AmbientPlayer.FolderOverride = sounds;
        double clock = 100.0;               // the player's seconds: they stand still unless this test moves them
        var player = new AmbientPlayer(new Random(11), () => clock);
        bool nothingYet = player.Voices.Count == 0 && player.Trouble == null && !player.RainOn && !player.NatureOn;
        Func<string, AmbientPlayer.Voice> voice = name => player.Voices.FirstOrDefault(v => string.Equals(v.Name, name, StringComparison.OrdinalIgnoreCase));
        player.RainVolume = 0.5;
        player.RainOn = true;
        AmbientPlayer.Voice rain = voice(AmbientPlayer.RainFile);
        Wait(8.0, () => rain != null && rain.Opened && rain.Player.Position.TotalSeconds > 0.3);
        bool rainPlays = rain != null && rain.Opened && rain.Playing && rain.Rain && rain.Loop && rain.Player.Position.TotalSeconds > 0.3
            && rain.Player.IsMuted && rain.Player.Volume == 0.25 && Math.Abs(rain.Seconds - 172.0) < 2.0;
        bool onlyRain = player.Voices.Count == 9 && player.Voices.Count(v => v.Player != null) == 1 && player.Voices.Count(v => v.Rain) == 1
            && player.Voices.Count(v => v.Loop) == 2 && player.Voices.Count(v => v.InPlan >= 0) == 7 && player.Plan.Count == 7 && player.Trouble == null;
        if (rain == null || rain.Player == null)
        {
            Check("Rain: the recording of thunder and rain is found among the nine recordings and played", false, "NOT FOUND in " + sounds);
            player.Dispose();
            return;
        }
        player.RainOn = false;
        Wait(0.4);
        double stopped = rain.Player.Position.TotalSeconds;
        Wait(0.6);
        bool paused = !rain.Playing && Math.Abs(rain.Player.Position.TotalSeconds - stopped) < 0.1;
        player.RainOn = true;
        Wait(3.0, () => rain.Player.Position.TotalSeconds > stopped + 0.3);
        bool resumed = rain.Playing && rain.Player.Position.TotalSeconds > stopped + 0.3;
        Check("Rain: nothing is listed or opened until a sound is first switched on; then the recording of thunder and rain plays (2 minutes 52, muted in this test, at the loudness of its slider) and no other recording is opened; switched off it stops where it is, and switched on it goes on from there",
            nothingYet && rainPlays && onlyRain && paused && resumed,
            player.Voices.Count + " recordings; the rain " + rain.Seconds.ToString("0.0") + " s long; plays " + rainPlays + ", alone " + onlyRain
            + ", stops " + paused + ", goes on " + resumed);

        clock = 200.0;
        var sinceBox = Stopwatch.StartNew();
        double openerAfter = double.NaN;    // how long after the box was checked a bird call was begun
        player.NatureOn = true;
        List<AmbientPlayer.Voice> nature = player.Voices.Where(v => !v.Rain).ToList();
        Wait(12.0, () =>
        {
            if (double.IsNaN(openerAfter) && nature.Any(v => !v.Loop && v.Playing)) openerAfter = sinceBox.Elapsed.TotalSeconds;
            return !double.IsNaN(openerAfter) && nature.All(v => v.Opened || v.Failed);
        });
        AmbientPlayer.Voice lake = voice(AmbientPlayer.LakeFile), coyote = voice(AmbientPlayer.CoyotesFile);
        Wait(4.0, () => lake != null && lake.Player != null && lake.Player.Position.TotalSeconds > 0.3);
        var lengths = new Dictionary<string, double>(StringComparer.OrdinalIgnoreCase)      // from his Audio_Citations.md, minutes and seconds
        {
            ["romo-GTTOROMO5192016AlluvialFan_Low.mp3"] = 84, ["yell-YELLCOLO20160913T18ms_Low.mp3"] = 128, ["yell-YELLCoyotes20160505SM31_Low.mp3"] = 69,
            ["yell-YELLDawnChorus_Low.mp3"] = 62, ["yell-YELLLakeSoundscape20160914T14ms_Low_Repeat.mp3"] = 278,
            ["yell-YELLSavannahSparrow20150617T22_Low.mp3"] = 38, ["yell-YELLWarblingVireoMammoth20150614T29ms_Low.mp3"] = 44,
            ["yell-YELLredwingedblackbird20150427_Low.mp3"] = 12,
        };
        bool allOpen = nature.Count == 8 && nature.All(v => v.Opened && !v.Failed && v.Player != null && v.Player.IsMuted
            && lengths.TryGetValue(v.Name, out double want) && Math.Abs(v.Seconds - want) < 2.0);
        List<AmbientPlayer.Voice> nowAndThen = nature.Where(v => !v.Loop).ToList();
        bool lakePlays = lake != null && coyote != null && lake.Loop && lake.Playing && lake.Player.Position.TotalSeconds > 0.3;
        // A bird call at once (Jeff Jenness, 28 December 2026: "Let's play one of the bird calls right at the
        // beginning"): one of the four that are heard soon after they begin, begun by the player's own
        // looking at its plan, a moment after the box was checked.
        AmbientPlayer.Voice opener = nowAndThen.FirstOrDefault(v => v.InPlan == player.Plan.Opener);
        List<AmbientPlayer.Voice> mayOpen = nowAndThen.Where(v => v.Opens).ToList();
        if (opener != null) Wait(4.0, () => opener.Playing && opener.Player.Position.TotalSeconds > 0.3);
        bool opens = opener != null && opener.Opens && opener != coyote && mayOpen.Count == 4 && AmbientPlayer.OpenerFiles.Length == 4
            && mayOpen.All(v => AmbientPlayer.OpenerFiles.Contains(v.Name, StringComparer.OrdinalIgnoreCase))
            && opener.Playing && opener.Player.Position.TotalSeconds > 0.3 && opener.Player.IsMuted && openerAfter < 3.0
            && nowAndThen.Count(v => v.Playing) == 1;
        List<AmbientPlayer.Voice> waiters = nowAndThen.Where(v => v != opener).ToList();
        // Silent means that it does not move on. (A recording that has been opened and never played is
        // now and then said by the Windows player to be at 0.01 s and not at 0: seen on 28 December 2026
        // in one run of three, with nothing playing. So the place is read twice, half a second apart.)
        double[] placeBefore = waiters.Select(v => v.Player == null ? -1.0 : v.Player.Position.TotalSeconds).ToArray();
        Wait(0.5);
        bool waiting = waiters.Count == 6 && waiters.Select((v, k) => !v.Playing && v.Player != null && placeBefore[k] >= 0.0 && placeBefore[k] < 0.1
            && v.Player.Position.TotalSeconds == placeBefore[k]).All(still => still);
        bool planned = waiters.All(v =>
        {
            double first = player.Plan.Next(v.InPlan) - 200.0;
            return v == coyote ? first >= 10.0 && first <= 180.0 : first >= 5.0 && first <= 5.0 * v.Seconds;
        });
        // the one that opened: silent after its end for 3 to 5 times its length, like the others
        double openerSilent = opener == null ? double.NaN : player.Plan.Next(opener.InPlan) - 200.0 - opener.Seconds;
        bool openerRule = opener != null && openerSilent >= 3.0 * opener.Seconds - 1e-6 && openerSilent <= 5.0 * opener.Seconds + 1e-6;
        bool openerEnds = false;
        if (opener != null && opener.Player != null)
        {
            opener.Player.Position = TimeSpan.FromSeconds(Math.Max(0.0, opener.Seconds - 1.0));       // to its last second
            Wait(6.0, () => !opener.Playing);
            Wait(0.3);
            openerEnds = !opener.Playing && opener.Player.Position.TotalSeconds < 0.05 && nowAndThen.All(v => !v.Playing);
        }
        Check("Nature sounds: the lake plays over and over (4 minutes 38), and a bird call is heard at once: one of the four recordings that are heard soon after they begin, begun a moment after the box is checked, heard once to its end and then silent for 3 to 5 times its length; the six other recordings are opened, each as long as his list of citations says, muted, silent, and each with the time it is first heard: the coyotes 10 seconds to 3 minutes on, the others 5 seconds to 5 times their own length",
            allOpen && lakePlays && opens && openerRule && openerEnds && waiting && planned,
            string.Join(", ", nature.Select(v => v.Seconds.ToString("0") + " s")) + "; at once: " + (opener == null ? "NONE" : opener.Name + ", its player under way "
            + (openerAfter * 1000.0).ToString("0") + " ms after the box was checked, then silent for " + openerSilent.ToString("0") + " s")
            + "; the others first heard after " + string.Join(", ", waiters.Select(v => (player.Plan.Next(v.InPlan) - 200.0).ToString("0") + " s"))
            + "; all open " + allOpen + ", the lake plays " + lakePlays + ", a bird call at once " + opens + ", its rule " + openerRule + ", it ends " + openerEnds
            + ", the others wait " + waiting + ", planned by the rules " + planned
            + (waiting ? "" : "; NOT WAITING: " + string.Join(", ", waiters.Select((v, k) => v.Name + " playing " + v.Playing + ", at "
                + placeBefore[k].ToString("0.0000") + " s and half a second later at " + (v.Player == null ? "no player" : v.Player.Position.TotalSeconds.ToString("0.0000") + " s")))));
        if (!allOpen || lake == null || coyote == null)
        {
            player.Dispose();
            return;
        }

        // the first of them to be heard, begun by the player's own looking at its plan four times a second
        List<AmbientPlayer.Voice> inOrder = nowAndThen.OrderBy(v => player.Plan.Next(v.InPlan)).ToList();
        AmbientPlayer.Voice firstUp = inOrder[0];
        double due = player.Plan.Next(firstUp.InPlan), after = player.Plan.Next(inOrder[1].InPlan);
        clock = due - 0.5;
        Wait(0.7);
        bool notYet = nowAndThen.All(v => !v.Playing);
        clock = due + Math.Min(0.01, (after - due) / 2.0);
        double begunAt = clock;
        Wait(4.0, () => firstUp.Playing && firstUp.Player.Position.TotalSeconds > 0.3);
        bool began = firstUp.Playing && firstUp.Player.Position.TotalSeconds > 0.3 && nowAndThen.Count(v => v.Playing) == 1;
        double leastGap = firstUp == coyote ? 300.0 : 3.0 * firstUp.Seconds, mostGap = firstUp == coyote ? 600.0 : 5.0 * firstUp.Seconds;
        double nextAt = player.Plan.Next(firstUp.InPlan) - begunAt - firstUp.Seconds;
        bool nextPlanned = nextAt >= leastGap - 1e-6 && nextAt <= mostGap + 1e-6;
        firstUp.Player.Position = TimeSpan.FromSeconds(Math.Max(0.0, firstUp.Seconds - 1.0));      // to its last second
        Wait(6.0, () => !firstUp.Playing);
        Wait(0.3);
        bool endedOnce = !firstUp.Playing && firstUp.Player.Position.TotalSeconds < 0.05 && nowAndThen.All(v => !v.Playing);
        Check("A recording heard now and then begins when its time has come and not before, alone; it is heard once to its end and is then silent, with its next time planned by its rule",
            notYet && began && nextPlanned && endedOnce,
            firstUp.Name + ": not before its time " + notYet + ", begins " + began + ", silent for " + nextAt.ToString("0") + " s after it (" + leastGap.ToString("0")
            + " to " + mostGap.ToString("0") + ") " + nextPlanned + ", ends and is silent " + endedOnce);

        // over and over: both recordings that are on repeat, taken to their last second
        lake.Player.Position = TimeSpan.FromSeconds(lake.Seconds - 1.2);
        rain.Player.Position = TimeSpan.FromSeconds(rain.Seconds - 1.2);
        bool nearEnd = Wait(4.0, () => lake.Player.Position.TotalSeconds > lake.Seconds - 3.0 && rain.Player.Position.TotalSeconds > rain.Seconds - 3.0);
        Func<AmbientPlayer.Voice, bool> around = v => v.Player.Position.TotalSeconds > 0.2 && v.Player.Position.TotalSeconds < v.Seconds - 20.0;
        Wait(8.0, () => around(lake) && around(rain));
        Check("The lake and the rain are on repeat: at its end each begins again from its beginning and goes on",
            nearEnd && lake.Playing && rain.Playing && around(lake) && around(rain),
            "taken to their last second " + nearEnd + "; then the lake at " + lake.Player.Position.TotalSeconds.ToString("0.0") + " s and the rain at "
            + rain.Player.Position.TotalSeconds.ToString("0.0") + " s");

        // how loud
        player.NatureVolume = 0.2;
        bool loud = nature.All(v => Math.Abs(v.Player.Volume - 0.04) < 1e-9) && rain.Player.Volume == 0.25
            && AmbientPlayer.Loudness(0.0) == 0.0 && AmbientPlayer.Loudness(1.0) == 1.0 && AmbientPlayer.Loudness(7.0) == 1.0 && AmbientPlayer.Loudness(-2.0) == 0.0
            && Math.Abs(AmbientPlayer.Loudness(double.NaN) - 0.49) < 1e-12 && player.NatureVolume == 0.2 && player.RainVolume == 0.5;
        player.NatureVolume = 5.0;
        player.RainVolume = -1.0;
        loud = loud && nature.All(v => v.Player.Volume == 1.0) && rain.Player.Volume == 0.0 && player.NatureVolume == 1.0 && player.RainVolume == 0.0;
        player.RainVolume = 0.5;

        // switched off and on again, forty times: each time one of the four opens, by chance
        var opened = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        bool eachTime = true;
        for (int t = 0; t < 40; t++)
        {
            player.NatureOn = false;
            bool noneWhileOff = player.Plan.Opener == -1;
            clock += 10.0;
            player.NatureOn = true;
            AmbientPlayer.Voice o = nowAndThen.FirstOrDefault(v => v.InPlan == player.Plan.Opener);
            if (!noneWhileOff || o == null || !o.Opens || player.Plan.Next(o.InPlan) != clock) eachTime = false;
            else opened.Add(o.Name);
        }
        Check("Each time the nature sounds are switched on again a bird call is to be heard at that moment, one of the four by chance: in forty times, every one of the four",
            eachTime && opened.Count == 4, "one of the four each time " + eachTime + "; " + opened.Count + " different ones in forty times");

        // the nature sounds off, the rain still on
        player.NatureOn = false;
        Wait(0.5);
        double lakeAt = lake.Player.Position.TotalSeconds, rainAt = rain.Player.Position.TotalSeconds;
        Wait(0.7);
        bool natureOff = !lake.Playing && Math.Abs(lake.Player.Position.TotalSeconds - lakeAt) < 0.1
            && nowAndThen.All(v => !v.Playing && double.IsNaN(player.Plan.Next(v.InPlan))) && rain.Playing && rain.Player.Position.TotalSeconds > rainAt + 0.3;
        player.Dispose();
        bool gone = player.Disposed && player.Voices.All(v => v.Player == null && !v.Playing);
        player.RainOn = true;
        player.NatureOn = true;
        bool staysGone = !player.RainOn && !player.NatureOn && player.Voices.All(v => v.Player == null);
        Check("Each sound has a loudness of its own, the square of its slider's place; the nature sounds are switched off without the rain, and nothing is planned then; when the player is done with, every recording is closed and it cannot be switched on again",
            loud && natureOff && gone && staysGone, "loudness " + loud + ", nature off and the rain on " + natureOff + ", closed " + gone + ", stays closed " + staysGone);

        // ---- the splash of a stone: ten small recordings, one of them at each click
        clock = 500.0;
        var splash = new AmbientPlayer(new Random(3), () => clock);
        splash.Splash();                                    // the splash is off: nothing is made, nothing is heard
        bool offAtFirst = splash.Splashes.Count == 0 && splash.SplashesHeard == 0 && !splash.SplashOn && splash.Voices.Count == 0;
        splash.SplashVolume = 0.6;
        splash.SplashOn = true;
        Wait(8.0, () => splash.Splashes.Count > 0 && splash.Splashes.All(v => v.Opened || v.Failed));
        IReadOnlyList<AmbientPlayer.Voice> pieces = splash.Splashes;
        bool ten = pieces.Count == 10 && pieces.All(v => v.Opened && !v.Failed && v.Splash && !v.Loop && !v.Rain && v.InPlan < 0 && v.Seconds > 0.2 && v.Seconds < 1.0
            && v.Player != null && v.Player.IsMuted && Math.Abs(v.Player.Volume - 0.36) < 1e-9 && !v.Playing)
            && splash.Voices.Count == 0 && splash.Trouble == null && !splash.RainOn && !splash.NatureOn;
        long bytes = pieces.Sum(v => new FileInfo(v.File).Length);
        clock = 501.0;
        splash.Splash();
        AmbientPlayer.Voice heardFirst = pieces.FirstOrDefault(v => v.Playing);
        bool oneHeard = splash.SplashesHeard == 1 && pieces.Count(v => v.Playing) == 1 && heardFirst.Began == 501.0;
        var sinceClick = Stopwatch.StartNew();
        bool isHeard = heardFirst != null && Wait(3.0, () => heardFirst.Player.Position.TotalSeconds > 0.0);
        double startedIn = sinceClick.Elapsed.TotalSeconds;
        bool ends = heardFirst != null && Wait(5.0, () => !heardFirst.Playing);
        // many clicks, each when the splash before it has ended: never the same one twice running, and every one of the ten is heard
        var order = new List<int>();
        for (int k = 0; k < 200; k++)
        {
            clock += 2.0;
            splash.Splash();
            AmbientPlayer.Voice now = pieces.FirstOrDefault(v => v.Began == clock);
            order.Add(now == null ? -1 : pieces.ToList().IndexOf(now));
            if (now == null) continue;
            now.Player.Stop();              // as when it has been heard to its end
            now.Playing = false;
        }
        bool byChance = order.All(k => k >= 0) && order.Distinct().Count() == 10 && Enumerable.Range(1, order.Count - 1).All(k => order[k] != order[k - 1]);
        // stones thrown quickly, none of the splashes ended: each is another recording, and the eleventh begins the first of them again
        for (int k = 0; k < 10; k++)
        {
            clock += 0.01;
            splash.Splash();
        }
        bool oneOverAnother = pieces.All(v => v.Playing) && pieces.Select(v => v.Began).Distinct().Count() == 10;
        AmbientPlayer.Voice firstBegun = pieces.OrderBy(v => v.Began).First();
        clock += 0.01;
        splash.Splash();
        bool firstAgain = firstBegun.Began == clock && pieces.All(v => v.Playing) && splash.SplashesHeard == 212;
        splash.SplashVolume = 0.3;
        bool quieter = pieces.All(v => Math.Abs(v.Player.Volume - 0.09) < 1e-9) && splash.SplashVolume == 0.3;
        splash.SplashOn = false;
        int heardBefore = splash.SplashesHeard;
        splash.Splash();
        bool offAgain = pieces.All(v => !v.Playing) && splash.SplashesHeard == heardBefore;
        splash.Dispose();
        splash.SplashOn = true;
        splash.Splash();
        bool splashGone = !splash.SplashOn && pieces.All(v => v.Player == null) && splash.SplashesHeard == heardBefore;
        Check("The splash: ten small recordings of one splash each, opened (muted here) when the box is first checked; a click is heard as one of them, by chance and never the one heard last; stones thrown quickly are heard one over another; with the box unchecked a click is silent",
            offAtFirst && ten && bytes < 300000 && oneHeard && isHeard && ends && byChance && oneOverAnother && firstAgain && quieter && offAgain && splashGone,
            pieces.Count + " recordings of " + (pieces.Count == 0 ? "?" : pieces.Min(v => v.Seconds).ToString("0.00") + " to " + pieces.Max(v => v.Seconds).ToString("0.00"))
            + " s, " + bytes + " bytes in all; off at first " + offAtFirst + ", opened " + ten + ", one heard " + oneHeard + ", it plays " + isHeard
            + " (its player was under way " + (startedIn * 1000).ToString("0") + " ms after the click), ends " + ends + ", by chance and all ten " + byChance
            + ", one over another " + (oneOverAnother && firstAgain) + ", quieter " + quieter + ", off " + offAgain + ", done with " + splashGone);

        // ---- no recordings, and a file that is no recording: a sentence, and silence
        _soundFolder = Path.Combine(Path.GetTempPath(), "RipplesTest_sound_" + Environment.ProcessId);
        Directory.CreateDirectory(_soundFolder);
        AmbientPlayer.FolderOverride = _soundFolder;
        var empty = new AmbientPlayer();
        empty.RainOn = true;
        string emptyRain = empty.Trouble;
        empty.NatureOn = true;
        bool saysSo = !string.IsNullOrEmpty(emptyRain) && !string.IsNullOrEmpty(empty.Trouble) && empty.Voices.Count == 0;
        empty.Dispose();
        var noSplash = new AmbientPlayer();
        noSplash.SplashOn = true;
        noSplash.Splash();
        string noSplashSays = noSplash.Trouble;
        saysSo = saysSo && noSplashSays != null && noSplashSays.Contains("splash") && noSplash.Splashes.Count == 0 && noSplash.SplashesHeard == 0;
        noSplash.Dispose();
        AmbientPlayer.FolderOverride = Path.Combine(_soundFolder, "not there");
        var none = new AmbientPlayer();
        int told = 0;
        none.TroubleChanged += () => told++;
        none.NatureOn = true;
        bool noFolder = !string.IsNullOrEmpty(none.Trouble) && told >= 1 && none.Voices.Count == 0;
        string noFolderSays = none.Trouble;
        none.Dispose();
        File.WriteAllText(Path.Combine(_soundFolder, AmbientPlayer.RainFile), "this is not a recording");
        AmbientPlayer.FolderOverride = _soundFolder;
        var spoiled = new AmbientPlayer();
        spoiled.RainOn = true;
        Wait(10.0, () => spoiled.Trouble != null);
        bool notSound = spoiled.Trouble != null && spoiled.Voices.Count == 1 && spoiled.Voices[0].Failed && !spoiled.Voices[0].Playing;
        string spoiledSays = spoiled.Trouble;
        spoiled.Dispose();
        AmbientPlayer.FolderOverride = sounds;
        Check("With no recordings in the folder, with no folder, and with a file there that is no recording, nothing is thrown and nothing is heard: the player says in a sentence that there is no sound",
            saysSo && noFolder && notSound,
            "no recordings: \"" + emptyRain + "\"; no splashes: \"" + noSplashSays + "\"; no folder: \"" + noFolderSays + "\"; a file that is no recording: \"" + (spoiledSays ?? "NOTHING SAID") + "\"");
    }

    /// <summary>
    /// Rain on the water (Jeff Jenness, 28 December 2026: "If rain is turned
    /// on, let's make random splashes over the pond. The louder they make
    /// the volumn, the more splashes"). The water only; that the window's box
    /// and slider hand it over is looked at with the window.
    /// </summary>
    /// <summary>How rough the surface stands: the heights of its cells
    /// about their mean (root mean square), over the water. The mean itself
    /// is left out: rain moves the level of the whole surface a little (a
    /// drop's push does not come to nothing on so coarse a grid), and a level
    /// cannot be seen; the picture is painted from slopes.</summary>
    private static double Chop(WaveField w)
    {
        double sum = 0.0, squares = 0.0;
        int cells = 0;
        for (int c = 0; c < w.H.Length; c++)
        {
            if (w.M[c] == 0f) continue;
            sum += w.H[c];
            squares += (double)w.H[c] * w.H[c];
            cells++;
        }
        double mean = sum / cells;
        return Math.Sqrt(Math.Max(0.0, squares / cells - mean * mean));
    }

    private static void Rain()
    {
        Console.WriteLine();
        Console.WriteLine("-- rain on the water");
        PondShape circle = PondShape.Circle();
        const int Second = 60;              // steps of the water in a second of its time
        var watch = Stopwatch.StartNew();

        // ---- how many drops, where, how large, and when
        var falls = new List<(double U, double V, double Size, int Step)>();
        var e = new RippleEngine(circle);
        e.RainFell = (u, v, size) => falls.Add((u, v, size, e.Steps));
        bool dryAtFirst = e.Rain == 0.0 && e.RainDrops == 0 && e.AtRest;
        e.Rain = RippleEngine.RainMost;
        bool woken = !e.AtRest;
        for (int k = 0; k < 40 * Second; k++) e.StepOnce();
        int n = falls.Count;
        double expected = RippleEngine.RainMost * 40.0;
        bool count = e.RainDrops == n && Math.Abs(n - expected) <= 4.0 * Math.Sqrt(expected);      // chance moves the count by its square root or so
        bool inWater = falls.All(f => circle.Depth(f.U * circle.Width, f.V * circle.Height) > 0.0
            && f.Size >= RippleEngine.RainLeast && f.Size <= RippleEngine.RainLargest);
        var quarter = new int[4];
        foreach (var f in falls) quarter[(f.U < 0.5 ? 0 : 1) + (f.V < 0.5 ? 0 : 2)]++;
        bool allOver = quarter.All(q => q > n / 6);
        List<int> waits = Enumerable.Range(1, Math.Max(0, n - 1)).Select(k => falls[k].Step - falls[k - 1].Step).ToList();
        int together = waits.Count(w => w == 0), longest = waits.Count == 0 ? 0 : waits.Max();
        double meanWait = Second / RippleEngine.RainMost;                                           // steps of the water
        bool asRain = together >= 12 && longest >= 4.0 * meanWait;
        Check("Rain: as many drops fall as the rain is set to, give or take what chance does; all of them in the water and all over it, each smaller than the stone of a click; and at times of chance, as rain falls: now two at once, now none for a while",
            dryAtFirst && woken && count && inWater && allOver && asRain,
            n + " drops in 40 s of the heaviest rain (" + expected.ToString("0") + " expected); in the four quarters " + string.Join(", ", quarter)
            + "; two in one step of the water " + together + " times; the longest wait " + (longest / (double)Second).ToString("0.00") + " s against a mean of "
            + (meanWait / Second).ToString("0.000") + " s; sizes " + (n == 0 ? "none" : falls.Min(f => f.Size).ToString("0.00") + " to " + falls.Max(f => f.Size).ToString("0.00")));

        // ---- the louder, the more
        long Fallen(double volume)
        {
            var x = new RippleEngine(circle) { Rain = RippleEngine.RainFor(volume) };
            for (int k = 0; k < 15 * Second; k++) x.StepOnce();
            return x.RainDrops;
        }
        long silent = Fallen(0.0), quiet = Fallen(0.25), half = Fallen(0.5), loud = Fallen(1.0);
        Func<long, double, bool> near = (fell, volume) => Math.Abs(fell - RippleEngine.RainMost * volume * 15.0) <= 4.0 * Math.Sqrt(RippleEngine.RainMost * volume * 15.0);
        bool places = RippleEngine.RainFor(0.0) == 0.0 && RippleEngine.RainFor(1.0) == RippleEngine.RainMost && RippleEngine.RainFor(0.5) == RippleEngine.RainMost / 2
            && RippleEngine.RainFor(7.0) == RippleEngine.RainMost && RippleEngine.RainFor(-1.0) == 0.0 && RippleEngine.RainFor(double.NaN) == 0.0;
        bool sense = new RippleEngine(circle) { Rain = double.NaN }.Rain == 0.0 && new RippleEngine(circle) { Rain = -4.0 }.Rain == 0.0
            && new RippleEngine(circle) { Rain = 1e9 }.Rain == RippleEngine.RainMost && new RippleEngine(circle) { Rain = double.NaN }.AtRest;
        Check("The louder the rain is set, the more drops, in proportion: none with the slider at its left end, the most at its right; and a rain of no sense (not a number, less than nothing, beyond all measure) is no rain or the heaviest there is",
            silent == 0 && near(quiet, 0.25) && near(half, 0.5) && near(loud, 1.0) && quiet < half && half < loud && places && sense,
            "in 15 s: " + silent + " with the slider at its left end, " + quiet + " at a quarter, " + half + " half way, " + loud + " at its right end");

        // ---- never at rest while it rains; at rest again when it has stopped
        var r = new RippleEngine(circle) { Rain = 3.0 };
        bool restless = true;
        for (int k = 0; k < 20 * Second; k++)
        {
            r.StepOnce();
            if (r.AtRest) restless = false;
        }
        r.Still();
        r.StepOnce();
        bool cleared = Rms(r.Waves.H) == 0.0 && !r.AtRest;
        long before = r.RainDrops;
        for (int k = 0; k < 5 * Second; k++) r.StepOnce();
        bool rainsOn = r.RainDrops > before && Rms(r.Waves.H) > 0.0 && !r.AtRest;
        r.Rain = 0.0;
        long last = r.RainDrops;
        int took = 0;
        while (!r.AtRest && took < 120 * Second)
        {
            r.StepOnce();
            took++;
        }
        Check("While it rains the water is never at rest, and \"Still the water\" clears it without stopping the rain; when the rain stops no further drop falls, the last rings die away and the water comes to rest",
            restless && cleared && rainsOn && r.AtRest && r.RainDrops == last && took > Second / 2,
            "never at rest in 20 s of rain " + restless + "; cleared and still raining " + (cleared && rainsOn) + "; at rest " + (took / (double)Second).ToString("0.0") + " s after the rain stopped");

        // ---- rain is of the surface; water that is not rained on is the water as it was
        RippleEngine Stirred(Action<RippleEngine> first)
        {
            var x = new RippleEngine(circle);
            first?.Invoke(x);
            Drive(x, t => t < 0.5 ? (0.25 + t, 0.5) : ((double U, double V)?)null, 0.5);
            Steps(x, 1.0);
            return x;
        }
        RippleEngine dry = Stirred(null), wet = Stirred(x => x.Rain = 8.0), toldAndNot = Stirred(x => { x.Rain = 8.0; x.Rain = 0.0; });
        bool sameBody = dry.Water.U.SequenceEqual(wet.Water.U) && dry.Water.V.SequenceEqual(wet.Water.V) && dry.Water.R.SequenceEqual(wet.Water.R)
            && dry.Water.G.SequenceEqual(wet.Water.G) && dry.Water.B.SequenceEqual(wet.Water.B) && dry.Water.D.SequenceEqual(wet.Water.D);
        bool otherSurface = !dry.Waves.H.SequenceEqual(wet.Waves.H) && wet.RainDrops > 0;
        Check("Rain moves the surface and not the body of the water: what a stick has stirred is the same to the last bit with rain and without; and water that is not rained on is the water as it was before there was rain",
            sameBody && otherSurface && SameWater(dry, toldAndNot) && toldAndNot.RainDrops == 0,
            "the body the same " + sameBody + ", the surface another " + otherSurface + ", untouched without rain " + SameWater(dry, toldAndNot));

        // ---- the heaviest rain on a rounded rectangle, with the rings as usual and with the rings at their
        //      fastest and lasting longest: how rough the pond stands once the rain has gone on for a while.
        //      (Measured on the circle, 28 December 2026: 0.188 with the rings as usual, and 0.185 with the
        //      rings lasting longest and a drop pushing half as hard there; the same at every speed of the
        //      rings. The surface stands as high as the push is hard, so with the push not halved it stood
        //      twice as rough, and that looked like water at the boil.)
        PondShape box = PondShape.Rounded(1.6);
        bool boxWater = true;
        double Rough(RippleSettings dials, int seconds, out RippleEngine water)
        {
            var x = new RippleEngine(box) { Settings = dials, Rain = 1e9 };
            x.RainFell = (u, v, size) => { if (box.Depth(u * box.Width, v * box.Height) <= 0.0) boxWater = false; };
            double sum = 0.0;
            int taken = 0;
            for (int k = 0; k < seconds * Second; k++)
            {
                x.StepOnce();
                if (k >= (seconds - 20) * Second && k % 20 == 0)        // the last twenty seconds
                {
                    sum += Chop(x.Waves);
                    taken++;
                }
            }
            water = x;
            return sum / taken;
        }
        double roughUsual = Rough(Dial(), 45, out RippleEngine usualWater);
        double roughLong = Rough(Dial(speed: 1.0, life: 1.0), 100, out RippleEngine hard);
        Check("The heaviest rain on a rounded rectangle: every drop is in the water and every number stays a number; and with the rings at their fastest and lasting four times as long the pond stands about as rough as with the rings as usual, not rougher and rougher (a drop pushes half as hard there)",
            boxWater && hard.RainDrops > 1000 && usualWater.RainDrops > 400 && AllFinite(hard.Waves.H, hard.Waves.V, hard.Water.U, hard.Water.D)
            && roughUsual > 0.0 && roughLong < 1.25 * roughUsual && roughLong > 0.8 * roughUsual
            && Dial().RainSoft == 1.0 && Dial(life: 0.0).RainSoft == 1.0 && Math.Abs(Dial(life: 1.0).RainSoft - 0.5) < 1e-12,
            hard.RainDrops + " drops in 100 s; the surface stands " + roughLong.ToString("0.000") + " rough with the rings lasting longest, "
            + roughUsual.ToString("0.000") + " with the rings as usual");
        Console.WriteLine("   (the rain checks took " + watch.Elapsed.TotalSeconds.ToString("0.0") + " s)");
    }

    /// <summary>At which of WPF's askings a picture made ahead is shown, and
    /// how far the water is moved on for each: FramePace, plain arithmetic.</summary>
    private static void Pace()
    {
        Console.WriteLine();
        Console.WriteLine("-- the pace of the pictures");
        const double turn = 0.01668;        // a screen of 59.95 turns a second, as measured
        double step = RippleEngine.StepSeconds;

        // As the window uses it: every asking is noted; a picture is shown where one is owing.
        Func<FramePace, double, bool> shown = (p, moment) =>
        {
            p.Seen(moment);
            return p.Owing(moment) && p.Due(moment, out _);
        };

        var pace = new FramePace();
        int pictures = 0;
        bool oneStep = true;
        for (int k = 0; k < 600; k++)
        {
            for (int again = 0; again < 2; again++)     // WPF asks about twice for each turn
            {
                if (!shown(pace, 10.0 + k * turn)) continue;
                pictures++;
                if (pace.Water() != step) oneStep = false;
            }
        }
        Check("One picture for each turn of the screen, however often WPF asks for it", pictures == 600, pictures + " pictures for 600 turns asked for twice each");
        Check("and each picture is one step of the water on from the one before", oneStep);

        pace = new FramePace();
        bool owing = pace.Owing(5.0) && pace.Owing(5.0);
        bool first = pace.Due(5.0, out double one);
        bool same = pace.Owing(5.0) || pace.Due(5.0, out _);
        Check("The first asking is answered at once, and to ask whether a picture is owing changes nothing",
            owing && first && Math.Abs(one - step) < 1e-12 && !same);
        bool later = pace.Due(5.0 + 2 * turn, out double two);
        Check("The time since the picture before is told with each picture", later && Math.Abs(two - 2 * turn) < 1e-12,
            FormattableString.Invariant($"{two * 1000:0.00} ms for two turns of {turn * 1000:0.00}"));
        pace.Restart();
        Check("After a rest the next asking is answered at once", pace.Owing(5.0 + 2 * turn) && pace.Due(5.0 + 2 * turn, out _));
        Check("An asking with no time is not answered", !pace.Owing(double.NaN) && !pace.Due(double.NaN, out double nothing) && nothing == 0.0);

        // WPF itself leaves turns out (measured: 5 to 11 of 60 a second). Here one in six, which is worse.
        pace = new FramePace();
        int kept = 0, made = 0;
        bool even = true;
        double water = 0.0;
        for (int k = 0; k < 1200; k++)
        {
            if (k % 6 == 4) continue;
            kept++;
            for (int again = 0; again < 2; again++)
            {
                if (!shown(pace, 3.0 + k * turn)) continue;
                made++;
                double w = pace.Water();
                water += w;
                if (w != step) even = false;
            }
        }
        Check("With one turn in six left out by WPF, still one picture for each turn that comes, and each is one step of the water on: a pause, and no jump after it",
            made == kept && even && Math.Abs(pace.Turn - turn) < 1e-9,
            FormattableString.Invariant($"{made} pictures for {kept} turns; the water ran at {water / (1200 * turn):0.00} of its speed; a turn taken as {pace.Turn * 1000:0.00} ms"));

        // A window that is given only every second turn, on a computer too slow or too busy for more.
        pace = new FramePace();
        int slowPictures = 0, twoSteps = 0;
        for (int k = 0; k < 600; k += 2)
        {
            if (!shown(pace, k * turn)) continue;
            slowPictures++;
            if (k >= 60 && pace.Water() == 2 * step) twoSteps++;
        }
        Check("A window that is given only every second turn moves the water on by two steps for each picture, so the water keeps its speed",
            slowPictures == 300 && twoSteps == 270, slowPictures + " pictures, " + twoSteps + " of the 270 after the first second with two steps");

        // Thirty pictures a second: every second turn of a screen of sixty, two steps of the water to each.
        pace = new FramePace { Least = FramePace.ThirtySeconds };
        int thirty = 0, pairs = 0;
        double lastShown = double.NaN;
        bool everySecond = true;
        for (int k = 0; k < 1200; k++)
        {
            for (int again = 0; again < 2; again++)
            {
                double moment = 7.0 + k * turn;
                if (!shown(pace, moment)) continue;
                thirty++;
                if (pace.Water() == 2 * step) pairs++;
                if (!double.IsNaN(lastShown) && Math.Abs(moment - lastShown - 2 * turn) > 1e-9) everySecond = false;
                lastShown = moment;
            }
        }
        Check("Thirty a second: a picture at every second turn of a screen of sixty, each two steps of the water on",
            thirty == 600 && pairs == 600 && everySecond, thirty + " pictures for 1200 turns, " + pairs + " of them with two steps");
        pace = new FramePace { Least = FramePace.ThirtySeconds };
        int thirtyMade = 0, thirtyPairs = 0, longest = 0, lastTurn = -1;
        for (int k = 0; k < 1200; k++)
        {
            if (k % 11 == 7) continue;
            if (!shown(pace, 7.0 + k * turn)) continue;
            thirtyMade++;
            if (pace.Water() == 2 * step) thirtyPairs++;
            if (lastTurn >= 0) longest = Math.Max(longest, k - lastTurn);
            lastTurn = k;
        }
        Check("Thirty a second with turns left out by WPF: a picture is never more than three turns after the one before, and each is still two steps on",
            thirtyPairs == thirtyMade && longest == 3 && thirtyMade >= 540, thirtyMade + " pictures for 1200 turns, the longest wait " + longest + " turns");

        // The window carried to a faster screen: the pace follows within a second.
        pace = new FramePace();
        int onFast = 0;
        double at = 0.0;
        for (int k = 0; k < 120; k++) { at += 1.0 / 60.0; shown(pace, at); }
        for (int k = 0; k < 288; k++) { at += 1.0 / 144.0; if (shown(pace, at) && k >= 144) onFast++; }
        Check("Carried from a screen of 60 turns a second to one of 144, it shows 72 pictures a second there within a second", onFast == 72, onFast + " pictures in the second second");

        // Other screens. The steps of the water are counted as the window counts them (RippleEngine.Owe).
        foreach (bool half in new[] { false, true })
        {
            var found = new System.Text.StringBuilder();
            bool right = true, speed = true;
            var expected = half
                ? new[] { (50.0, 25.0), (60.0, 30.0), (72.0, 36.0), (75.0, 25.0), (90.0, 30.0), (100.0, 33.33), (120.0, 30.0), (144.0, 36.0), (165.0, 33.0), (240.0, 34.29), (360.0, 36.0) }
                : new[] { (50.0, 50.0), (60.0, 60.0), (72.0, 72.0), (75.0, 75.0), (90.0, 90.0), (100.0, 50.0), (120.0, 60.0), (144.0, 72.0), (165.0, 82.5), (240.0, 80.0), (360.0, 90.0) };
            foreach (var (hertz, expect) in expected)
            {
                pace = new FramePace { Least = half ? FramePace.ThirtySeconds : FramePace.LeastSeconds };
                var engine = new RippleEngine(PondShape.Circle());
                int n = 0, steps = 0;
                int turns = (int)Math.Round(hertz * 20);
                for (int k = 0; k <= turns; k++)
                {
                    // a turn that comes up to 0.4 thousandths of a second early or late, as real ones do
                    double moment = k / hertz + 0.0004 * Math.Sin(k * 1.7);
                    if (!shown(pace, moment)) continue;
                    if (k >= hertz * 2) { n++; steps += engine.Owe(pace.Water()); }       // after the first two seconds
                }
                double rate = n / 18.0, stepRate = steps / 18.0;
                found.Append(FormattableString.Invariant($"{hertz:0}: {rate:0.0} ({stepRate:0})  "));
                if (Math.Abs(rate - expect) > 0.2) right = false;
                if (stepRate < 49.5 || stepRate > 60.6) speed = false;
            }
            Check(half ? "About thirty a second on screens of other speeds: a picture at every second to tenth turn"
                       : "Screens of other speeds get a picture at every turn, or every second, third or fourth turn of a fast one",
                right, "turns a second: pictures a second (steps of the water a second)  " + found);
            Check("and on every one of them the water runs at five sixths of its speed or more, and never faster than it should", speed);
        }

        // A late second picture after a start, before the length of a turn of the screen is known.
        // (Found on 28 December 2026: the usual time was begun from that one long wait, the water was
        // given three steps a picture where two were meant, and kept them for about twenty pictures.)
        pace = new FramePace { Least = FramePace.ThirtySeconds };
        pace.Due(10.0, out _);
        pace.Due(10.0 + 3 * turn, out _);
        double lateStart = pace.Water();
        for (int k = 2; k < 14; k++) pace.Due(10.0 + 3 * turn + (k - 1) * 2 * turn, out _);
        Check("A late second picture after a start, at thirty a second, does not make the water run fast: two steps to a picture, then and after",
            Math.Abs(lateStart - 2 * RippleEngine.StepSeconds) < 1e-9 && Math.Abs(pace.Water() - 2 * RippleEngine.StepSeconds) < 1e-9,
            FormattableString.Invariant($"{lateStart / RippleEngine.StepSeconds:0.00} steps at first, {pace.Water() / RippleEngine.StepSeconds:0.00} after twelve more"));

        // Automatic: is this computer making sixty pictures a second in time?
        pace = new FramePace();
        for (int k = 0; k < 30; k++) pace.Seen(k * turn);
        Func<FramePace, int, double, bool> block = (p, without, making) =>
        {
            bool said = false;
            for (int k = 0; k < FramePace.Block; k++) said |= p.Behind(k < without, making);
            return said;
        };
        Check("Automatic: four turns of 120 without a picture, on a computer that needs nearly all the time there is to make one, is not keeping up",
            block(pace, 4, 0.0165) && block(pace, 12, 0.0178));
        Check("but pauses are not held against a computer that makes its pictures quickly, nor slowness against one that shows every picture, and three pauses are let pass",
            !block(pace, 12, 0.008) && !block(pace, 0, 0.0165) && !block(pace, 3, 0.0178));
        Check("and nothing is said before the length of a turn of the screen is known", !block(new FramePace(), 60, 0.030));

        // The blur: one picture painted from the mean of the water at two steps.
        Console.WriteLine();
        Console.WriteLine("-- the blur");
        PondShape circle = PondShape.Circle();
        var blurred = new RippleEngine(circle);
        var brush = new RipplePainter(circle, 300, 300, blurred);
        int[] under = Map(300, 300);
        Drive(blurred, t => (0.5 + 0.3 * Math.Cos(t * 3.0), 0.5 + 0.25 * Math.Sin(t * 2.0)), 2.0);
        blurred.Drop(0.4, 0.6);
        Steps(blurred, 0.3);
        int[] before = new int[90000], after = new int[90000], mean = new int[90000], itself = new int[90000], unkept = new int[90000];
        brush.Paint(blurred, under, before);
        brush.Keep(blurred);
        brush.PaintMean(blurred, under, itself);
        Check("The mean of the water with itself is painted exactly as the water is", itself.SequenceEqual(before));
        brush.Keep(blurred);
        blurred.StepOnce();
        brush.PaintMean(blurred, under, mean);
        brush.Paint(blurred, under, after);
        Func<int[], int[], long> apart = (p, q) =>
        {
            long sum = 0;
            for (int i = 0; i < p.Length; i++)
                sum += Math.Abs(Red(p[i]) - Red(q[i])) + Math.Abs(Green(p[i]) - Green(q[i])) + Math.Abs(Blue(p[i]) - Blue(q[i]));
            return sum;
        };
        long whole = apart(before, after), toBefore = apart(mean, before), toAfter = apart(mean, after);
        Check("A step on, the picture of the mean lies between the pictures before and after: nearer to each than they are to one another",
            whole > 0 && toBefore > 0 && toAfter > 0 && toBefore < whole && toAfter < whole && toBefore + toAfter < 1.5 * whole,
            "before to after " + whole + ", mean to before " + toBefore + ", mean to after " + toAfter);
        brush.PaintMean(blurred, under, unkept);
        Check("and with nothing kept the water is painted as it is", unkept.SequenceEqual(after));
        if (_pictures != null)
        {
            Save("blur_before", before, 300, 300);
            Save("blur_mean", mean, 300, 300);
            Save("blur_after", after, 300, 300);
        }
    }

    /// <summary>Pictures of the water over a made-up map, to be looked at.</summary>
    private static void Look()
    {
        const int Size = 640;
        int[] map = Map(Size, Size);
        var pixels = new int[Size * Size];
        PondShape circle = PondShape.Circle();
        void Shot(RippleEngine e, RipplePainter p, string name, int[] bed)
        {
            p.Paint(e, bed, pixels);
            Save(name, pixels, Size, Size);
        }

        var stone = new RippleEngine(circle);
        var painter = new RipplePainter(circle, Size, Size, stone);
        Shot(stone, painter, "calm", map);
        stone.Drop(0.42, 0.45);
        Steps(stone, 0.5);
        Shot(stone, painter, "stone_0.5s", map);
        Steps(stone, 1.0);
        Shot(stone, painter, "stone_1.5s", map);
        Steps(stone, 2.5);
        Shot(stone, painter, "stone_4s", map);
        Steps(stone, 6.0);
        Shot(stone, painter, "stone_10s", map);
        Console.WriteLine("LOOK stone: steepest slope at 10 s " + stone.Waves.Slopes().ToString("0.0000"));

        var stick = new RippleEngine(circle);
        Drive(stick, t => (0.2 + 0.75 * t, 0.42 + 0.1 * t), 0.8);              // one stroke across, at a hand's pace
        Shot(stick, painter, "stroke_0.8s", map);
        Console.WriteLine("LOOK stroke: steepest slope " + stick.Waves.Slopes().ToString("0.000") + ", most colour "
            + stick.Water.Colour().ToString("0.00") + ", fastest water " + stick.Water.Motion().ToString("0.00"));
        Steps(stick, 1.2);
        Shot(stick, painter, "stroke_2s", map);
        Steps(stick, 3.0);
        Shot(stick, painter, "stroke_5s", map);
        Steps(stick, 7.0);
        Shot(stick, painter, "stroke_12s", map);
        Steps(stick, 13.0);
        Shot(stick, painter, "stroke_25s", map);

        var stir = new RippleEngine(circle);
        Drive(stir, t => (0.5 + (0.12 + 0.07 * t) * Math.Cos(4.2 * t), 0.5 + (0.12 + 0.07 * t) * Math.Sin(4.2 * t)), 3.0);   // round and round, slowly outward
        Shot(stir, painter, "stir_3s", map);
        Steps(stir, 3.0);
        Shot(stir, painter, "stir_6s", map);
        Steps(stir, 6.0);
        Shot(stir, painter, "stir_12s", map);
        Steps(stir, 13.0);
        Shot(stir, painter, "stir_25s", map);
        Shot(stir, painter, "stir_25s_no_map", null);

        var play = new RippleEngine(circle);
        Drive(play, t => (0.25 + 0.5 * t / 1.2, 0.3 + 0.06 * Math.Sin(9 * t)), 1.2);
        Steps(play, 1.5);
        Drive(play, t => (0.7 - 0.45 * t / 1.5, 0.68 + 0.1 * Math.Sin(5 * t)), 1.5);
        play.Drop(0.5, 0.5, 1.4);
        play.Drop(0.3, 0.62);
        Steps(play, 1.2);
        Shot(play, painter, "play", map);

        // the dials: the same stroke and the same stone under different settings
        const int Half = 320;
        int[] halfMap = Map(Half, Half);
        var halfPixels = new int[Half * Half];
        void Scene(string name, RippleSettings s)
        {
            var e = new RippleEngine(circle) { Settings = s };
            var p = new RipplePainter(circle, Half, Half, e);
            Drive(e, t => (0.25 + 0.5 * t / 1.2, 0.36 + 0.07 * Math.Sin(9 * t)), 1.2);
            e.Drop(0.42, 0.66, 1.3);
            Steps(e, 1.0);
            p.Paint(e, halfMap, halfPixels);
            Save(name, halfPixels, Half, Half);
        }
        Scene("dial_usual", RippleSettings.Usual);
        Scene("dial_speed_0", new RippleSettings(0.0, 0.5, 0.5, 0.5, 0.5, 0.5));
        Scene("dial_speed_1", new RippleSettings(1.0, 0.5, 0.5, 0.5, 0.5, 0.5));
        Scene("dial_colour_1", new RippleSettings(0.5, 0.5, 1.0, 0.5, 0.5, 0.5));
        Scene("dial_swirl_0", new RippleSettings(0.5, 0.5, 0.5, 0.5, 0.0, 0.5));
        Scene("dial_swirl_1", new RippleSettings(0.5, 0.5, 0.5, 0.5, 1.0, 0.5));
        Scene("dial_map_0", new RippleSettings(0.5, 0.5, 0.5, 0.5, 0.5, 0.0));
        Scene("dial_map_1", new RippleSettings(0.5, 0.5, 0.5, 0.5, 0.5, 1.0));

        // the pond after six seconds of rain, with the rain set quiet, as loud as usual and loudest
        void Rainy(string name, double volume, RippleSettings dials = null, double seconds = 6.0)
        {
            var e = new RippleEngine(circle) { Rain = RippleEngine.RainFor(volume), Settings = dials };
            var p = new RipplePainter(circle, 640, 640, e);
            var rainPixels = new int[640 * 640];
            Steps(e, seconds);
            p.Paint(e, map, rainPixels);
            Save(name, rainPixels, 640, 640);
        }
        Rainy("rain_quiet", 0.25);
        Rainy("rain_usual", 0.7);
        Rainy("rain_loudest", 1.0);
        Rainy("rain_usual_a_minute", 0.7, null, 60.0);
        Rainy("rain_loudest_rings_longest", 1.0, new RippleSettings(0.5, 1.0, 0.5, 0.5, 0.5, 0.5), 60.0);

        PondShape box = PondShape.Rounded(1.5);
        var boxEngine = new RippleEngine(box);
        var boxPainter = new RipplePainter(box, 780, 520, boxEngine);
        int[] boxMap = Map(780, 520);
        var boxPixels = new int[780 * 520];
        boxEngine.Drop(0.3, 0.4);
        boxEngine.Drop(0.75, 0.6, 1.8);
        Drive(boxEngine, t => (0.5 + 0.3 * Math.Cos(3 * t), 0.5 + 0.28 * Math.Sin(3 * t)), 2.5);
        Steps(boxEngine, 1.0);
        boxPainter.Paint(boxEngine, boxMap, boxPixels);
        Save("rounded_rectangle", boxPixels, 780, 520);

        var watch = Stopwatch.StartNew();
        for (int k = 0; k < 200; k++) play.Waves.Step();
        double wave = watch.Elapsed.TotalMilliseconds / 200;
        watch.Restart();
        for (int k = 0; k < 100; k++) play.Water.Step();
        double water = watch.Elapsed.TotalMilliseconds / 100;
        watch.Restart();
        for (int k = 0; k < 40; k++) painter.Paint(play, map, pixels);
        Console.WriteLine("LOOK one step of the surface " + wave.ToString("0.00") + " ms, of the water " + water.ToString("0.00")
            + " ms, a picture of 640 by 640 " + (watch.Elapsed.TotalMilliseconds / 40).ToString("0.00") + " ms");
    }

    private static void Water()
    {
        const int Size = 640;
        int[] map = Map(Size, Size);

        // ---- the outline
        PondShape circle = PondShape.Circle();
        var engine = new RippleEngine(circle);
        var painter = new RipplePainter(circle, Size, Size, engine);
        int wet = engine.Waves.M.Count(m => m != 0f);
        double disc = Math.PI / 4.0 * engine.Waves.Nx * engine.Waves.Ny;
        Check("circle: the water is a disc that fills its square", engine.Waves.Nx == RippleEngine.WaveCells && engine.Waves.Ny == engine.Waves.Nx
            && Math.Abs(wet - disc) < 0.01 * disc && painter.Cover(Size / 2, Size / 2) == 255 && painter.Cover(2, 2) == 0
            && painter.Cover(Size - 3, 2) == 0 && painter.Cover(Size / 2, 1) > 0, wet + " cells of " + disc.ToString("0"));
        PondShape box = PondShape.Rounded(1.5);
        var boxEngine = new RippleEngine(box);
        var boxPainter = new RipplePainter(box, 780, 520, boxEngine);
        Check("rounded rectangle: the water fills its box but for the corners, which are clear",
            boxEngine.Waves.Nx == RippleEngine.WaveCells && boxEngine.Waves.Ny == 187 && boxPainter.Cover(0, 0) == 0
            && boxPainter.Cover(779, 519) == 0 && boxPainter.Cover(390, 0) == 255 && boxPainter.Cover(0, 260) == 255
            && boxPainter.Cover(30, 30) == 255 && boxPainter.Cover(12, 12) == 0, boxEngine.Waves.Nx + " by " + boxEngine.Waves.Ny);
        Check("a tall box and a box of no sense are still boxes", PondShape.Rounded(0.5).Height == 2.0 && PondShape.Rounded(double.NaN).Width == 1.0
            && PondShape.Rounded(100).Width == 4.0 && circle.SameAs(PondShape.Circle()) && !circle.SameAs(PondShape.Rounded(1.0))
            && box.SameAs(PondShape.Rounded(1.51)) && !box.SameAs(PondShape.Rounded(1.6)));

        // ---- at rest
        var pixels = new int[Size * Size];
        painter.Paint(engine, map, pixels);
        int[] calm = (int[])pixels.Clone();
        int mid = (Size / 2) * Size + Size / 2, under = map[mid];
        Check("at rest the map shows through the water, tinted a quarter by it",
            engine.AtRest && Alpha(calm[mid]) == 255 && Math.Abs(painter.WaterVeil - 0.26f) < 1e-6
            && Math.Abs(Red(calm[mid]) - (Red(under) + (painter.WaterRed - Red(under)) * painter.WaterVeil)) <= 2
            && Math.Abs(Green(calm[mid]) - (Green(under) + (painter.WaterGreen - Green(under)) * painter.WaterVeil)) <= 2
            && Math.Abs(Blue(calm[mid]) - (Blue(under) + (painter.WaterBlue - Blue(under)) * painter.WaterVeil)) <= 2,
            "map " + Red(under) + "," + Green(under) + "," + Blue(under) + " seen as " + Red(calm[mid]) + "," + Green(calm[mid]) + "," + Blue(calm[mid]));
        Check("the water's own colour is the green of a pond, not the blue of a pool",
            painter.WaterGreen > painter.WaterRed && painter.WaterGreen > painter.WaterBlue && painter.WaterGreen - painter.WaterBlue >= 15f
            && painter.BedTopGreen > painter.BedTopBlue && painter.BedLowGreen > painter.BedLowBlue,
            "the water " + painter.WaterRed + "," + painter.WaterGreen + "," + painter.WaterBlue);
        bool clear = true, whole = true;
        for (int y = 0; y < Size; y++)
        {
            for (int x = 0; x < Size; x++)
            {
                int p = calm[y * Size + x], cover = painter.Cover(x, y);
                if (Alpha(p) != cover) whole = false;
                if (cover == 0 && p != 0) clear = false;
            }
        }
        Check("outside the outline the picture is clear, and inside it is whole", clear && whole);
        var plain = new int[Size * Size];
        painter.Paint(engine, null, plain);
        Check("with no map the bed is plain water, darker toward the bottom",
            Blue(plain[mid]) > Red(plain[mid]) && Green(plain[100 * Size + Size / 2]) > Green(plain[540 * Size + Size / 2]));

        // ---- a stick that is held where it is
        engine.Stir(0.4, 0.45, 0.4, 0.45, 0.01);
        Check("a stick that has not moved does not wake the water", engine.AtRest && !engine.Advance(1.0 / 60.0));

        // ---- a stone: round rings that come back from the edge
        engine.Drop(0.5, 0.5);
        Check("a touch wakes the water", !engine.AtRest && engine.Advance(1.0 / 60.0));
        Steps(engine, 70 / 60.0);
        WaveField w = engine.Waves;
        var radii = new List<double>();
        for (int k = 0; k < 16; k++)
        {
            // the first ring, coming in from outside: where the surface first stands a quarter as high as it does anywhere on the way
            double ang = k * Math.PI / 8.0, best = 0.0, frontR = 0.0;
            var ray = new List<(double R, double H)>();
            for (double r = 137.0; r > 20.0; r -= 0.25)
            {
                double x = 140.5 + r * Math.Cos(ang), y = 140.5 + r * Math.Sin(ang);
                int i = (int)x, j = (int)y;
                double tx = x - i, ty = y - j;
                double hv = w.H[i + j * w.Stride] * (1 - tx) * (1 - ty) + w.H[i + 1 + j * w.Stride] * tx * (1 - ty)
                    + w.H[i + (j + 1) * w.Stride] * (1 - tx) * ty + w.H[i + 1 + (j + 1) * w.Stride] * tx * ty;
                ray.Add((r, Math.Abs(hv)));
                if (Math.Abs(hv) > best) best = Math.Abs(hv);
            }
            foreach ((double r, double hv) in ray)
            {
                if (hv >= 0.25 * best) { frontR = r; break; }
            }
            radii.Add(frontR);
        }
        double meanR = radii.Average(), spread = radii.Max() - radii.Min();
        Check("a stone's first ring is round: it is as far out in all sixteen directions",
            meanR > 40 && spread <= 0.02 * meanR + 0.5, "radius " + meanR.ToString("0.0") + " cells, spread " + spread.ToString("0.00"));
        double sum = 0.0, size = 0.0;
        for (int c = 0; c < w.H.Length; c++) { sum += w.H[c]; size += Math.Abs(w.H[c]); }
        Check("a stone makes no water and loses none: the surface is as much up as down", Math.Abs(sum) < 0.01 * size,
            "sum " + sum.ToString("0.0000") + " of " + size.ToString("0.00"));
        painter.Paint(engine, map, pixels);
        Check("the rings are seen: the picture is no longer the calm one", !pixels.SequenceEqual(calm));

        // the wall sends a wave back and keeps nothing: with no loss set, the energy after the wall is the energy before
        var lossless = new RippleEngine(circle);
        lossless.Waves.Keep = 1f;
        lossless.Waves.Level = 1f;
        lossless.Drop(0.5, 0.5);
        Steps(lossless, 60 / 60.0);                 // the stone is done at 32 steps; the first ring is at 78 cells of 140
        double before = Energy(lossless.Waves);
        Steps(lossless, 150 / 60.0);                // every ring has met the wall and is on its way back
        double after = Energy(lossless.Waves);
        Check("the edge sends the rings back whole: with no loss set, the energy after the wall is the energy before",
            before > 1e-4 && Math.Abs(after - before) < 0.02 * before, before.ToString("0.00000") + " then " + after.ToString("0.00000"));
        Steps(lossless, 3000 / 60.0);
        double late = Energy(lossless.Waves);
        Check("and it stays so for 3000 steps more: the step makes no energy", Math.Abs(late - before) < 0.03 * before
            && AllFinite(lossless.Waves.H, lossless.Waves.V), late.ToString("0.00000"));
        double e0 = Energy(engine.Waves);
        Steps(engine, 1.0);
        Check("as shipped the surface loses energy, slowly", Energy(engine.Waves) < e0 && Energy(engine.Waves) > 0.2 * e0,
            e0.ToString("0.00000") + " then " + Energy(engine.Waves).ToString("0.00000"));

        // ---- the stick
        var stick = new RippleEngine(circle);
        Drive(stick, t => t < 0.5 ? (0.25 + t, 0.5) : ((double U, double V)?)null, 0.5);       // half the width in half a second
        FluidField f = stick.Water;
        int s = f.Stride, row = 80 * s;
        double oneWay = 0.0, otherWay = 0.0, along = 0.0;
        for (int j = 2; j < f.Ny; j++)
        {
            for (int i = 2; i < f.Nx; i++)
            {
                int c = i + j * s;
                if (f.M[c] == 0f) continue;
                double curl = 0.5 * (f.V[c + 1] - f.V[c - 1]) - 0.5 * (f.U[c + s] - f.U[c - s]);
                if (curl > 0) oneWay += curl; else otherWay -= curl;
                if (j == 80 || j == 81) along += f.U[c];
            }
        }
        Check("the stick takes the water along its path with it and leaves eddies behind it that turn both ways, as much one way as the other",
            along > 2 && oneWay > 1 && otherWay > 1 && Math.Abs(oneWay - otherWay) < 0.2 * (oneWay + otherWay),
            "along " + along.ToString("0.0") + ", turning " + oneWay.ToString("0.00") + " one way and " + otherWay.ToString("0.00") + " the other");
        double colour = stick.Water.Colour();
        Check("the stick leaves colour where it went and a wake on the surface", colour > 0.3 && f.D[100 + row] > 0.2 && f.D[100 + 30 * s] == 0f
            && stick.Waves.Slopes() > 0.02, "colour " + colour.ToString("0.00") + ", steepest slope " + stick.Waves.Slopes().ToString("0.000"));
        float cr = f.R[100 + row] / f.D[100 + row], cg = f.G[100 + row] / f.D[100 + row], cb = f.B[100 + row] / f.D[100 + row];
        bool earth = RippleEngine.Calm.Length >= 4;
        foreach (float[] tone in RippleEngine.Calm)
            if (!(tone[2] < tone[0] && tone[2] < tone[1] && tone[2] > 0.2f && Math.Max(tone[0], tone[1]) < 0.8f)) earth = false;
        Check("the colours the stick stirs up are earth tones: blue the least in every one, none bright and none black", earth,
            string.Join("  ", RippleEngine.Calm.Select(tone => FormattableString.Invariant($"{tone[0]:0.00},{tone[1]:0.00},{tone[2]:0.00}"))));
        Check("and the colour in the water is one of them", cb < cr && cb < cg && cb > 0.2f && Math.Max(cr, cg) < 0.8f,
            cr.ToString("0.00") + ", " + cg.ToString("0.00") + ", " + cb.ToString("0.00"));

        // ---- a long hard session: nothing outside the outline, nothing that runs away
        var hard = new RippleEngine(circle);
        var rng = new Random(20261227);
        double mostH = 0.0, mostFlow = 0.0, mostColour = 0.0;
        var watch = Stopwatch.StartNew();
        int hardSteps = 0;
        for (int round = 0; round < 12; round++)
        {
            double a0 = rng.NextDouble() * 6.283, turn = (rng.NextDouble() - 0.5) * 30.0, rad = 0.15 + 0.33 * rng.NextDouble();
            Drive(hard, t => (0.5 + rad * Math.Cos(a0 + turn * t), 0.5 + (rad + 0.05 * Math.Sin(40 * t)) * Math.Sin(a0 + turn * t)), 1.5);
            hardSteps += 90;
            for (int k = 0; k < 4; k++) hard.Drop(rng.NextDouble(), rng.NextDouble(), 0.5 + 2.0 * rng.NextDouble());
            Steps(hard, 0.5);
            hardSteps += 30;
            mostH = Math.Max(mostH, hard.Waves.H.Max(v => Math.Abs(v)));
            mostFlow = Math.Max(mostFlow, hard.Water.Motion());
            mostColour = Math.Max(mostColour, hard.Water.Colour());
        }
        double perStep = watch.Elapsed.TotalMilliseconds / hardSteps;
        Check("after two minutes of hard stirring and 48 stones every number is still a number, and none has run away",
            AllFinite(hard.Waves.H, hard.Waves.V, hard.Water.U, hard.Water.V, hard.Water.D, hard.Water.R)
            && mostH < 20 && mostFlow < 2 * hard.StickFastest * 1.5 && mostColour <= hard.Water.Most * 1.001,
            "highest water " + mostH.ToString("0.00") + ", fastest " + mostFlow.ToString("0.00") + " cells a step, most colour " + mostColour.ToString("0.00"));
        bool dry = true;
        for (int c = 0; c < hard.Waves.M.Length; c++)
        {
            if (hard.Waves.M[c] == 0f && (hard.Waves.H[c] != 0f || hard.Waves.V[c] != 0f)) dry = false;
        }
        for (int c = 0; c < hard.Water.M.Length; c++)
        {
            if (hard.Water.M[c] == 0f && (hard.Water.U[c] != 0f || hard.Water.V[c] != 0f)) dry = false;
        }
        painter.Paint(hard, map, pixels);
        bool kept = true;
        for (int y = 0; y < Size; y++)
        {
            for (int x = 0; x < Size; x++)
            {
                if (Alpha(pixels[y * Size + x]) != painter.Cover(x, y)) kept = false;
            }
        }
        Check("nothing has left the water: outside the outline the surface is flat, the water still and the picture clear", dry && kept);

        // ---- it comes to rest
        int waited = 0;
        while (!hard.AtRest && waited < 60 * 180)
        {
            hard.StepOnce();
            waited++;
        }
        painter.Paint(hard, map, pixels);
        Check("left alone the water comes to rest, and the picture is then the calm one exactly", hard.AtRest && pixels.SequenceEqual(calm),
            "after " + (waited / 60.0).ToString("0") + " seconds");
        Check("at rest no time passes in it: a frame costs nothing", !hard.Advance(1.0 / 60.0) || hard.AtRest);
        stick.Still();
        Check("Still the water: asked for, the water is flat, still and clear at its next step", !stick.AtRest && !stick.Advance(1.0 / 60.0)
            && stick.AtRest && stick.Water.Colour() == 0f && stick.Waves.Motion() == 0f);
        painter.Paint(stick, map, pixels);
        Check("and its picture is the calm one", pixels.SequenceEqual(calm));

        // ---- the rounded rectangle, and a picture of another size
        int[] boxMap = Map(780, 520);
        var boxPixels = new int[780 * 520];
        boxEngine.Drop(0.3, 0.4);
        boxEngine.Drop(0.75, 0.6, 1.8);
        Drive(boxEngine, t => (0.5 + 0.3 * Math.Cos(5 * t), 0.5 + 0.28 * Math.Sin(5 * t)), 2.0);
        Steps(boxEngine, 0.6);
        boxPainter.Paint(boxEngine, boxMap, boxPixels);
        Check("the rounded rectangle is painted, with its corners clear", Alpha(boxPixels[0]) == 0 && Alpha(boxPixels[260 * 780 + 390]) == 255
            && AllFinite(boxEngine.Waves.H, boxEngine.Water.D));
        bool refused = false;
        try { painter.Paint(boxEngine, map, pixels); } catch (ArgumentException) { refused = true; }
        Check("a picture made for other water is refused, not painted wrong", refused);
        var plainEngine = new RippleEngine(circle);
        Drive(plainEngine, t => (0.5 + 0.25 * Math.Cos(6 * t), 0.5 + 0.25 * Math.Sin(6 * t)), 1.6);
        plainEngine.Drop(0.5, 0.5, 1.5);
        Steps(plainEngine, 0.7);
        painter.Paint(plainEngine, null, pixels);

        // ---- how long a frame takes
        var big = new RipplePainter(circle, 760, 760, hard);
        var bigPixels = new int[760 * 760];
        int[] bigMap = Map(760, 760);
        Drive(hard, t => (0.5 + 0.3 * Math.Cos(7 * t), 0.5 + 0.3 * Math.Sin(7 * t)), 0.5);
        watch.Restart();
        for (int k = 0; k < 40; k++) big.Paint(hard, bigMap, bigPixels);
        double perPaint = watch.Elapsed.TotalMilliseconds / 40;
        Check("a frame is quick enough: a step of the water and a picture of 760 by 760 in under 33 thousandths of a second",
            perStep + perPaint < 33.0, "step " + perStep.ToString("0.0") + " ms, picture " + perPaint.ToString("0.0") + " ms");
    }

    /// <summary>
    /// The deep stroke: the pointer moved with the right button held down.
    /// His words (30 December 2026): "right-click and drag having the same
    /// drag effect that simply moving the mouse over the water does, but with
    /// the depth of the left-click rock drop". So the furrow of a stroke is
    /// set against the hollow a stone makes, each before any ring has come
    /// back from the bank; and the body of the water (what moves and what is
    /// coloured) against that of the same stroke with the stick.
    /// </summary>
    private static void Deep()
    {
        // a straight stroke across three tenths of the pond, the pointer heard from 120 times a second; how low the surface goes
        float Furrow(RippleSettings dials, double seconds, bool deep, int after, out RippleEngine engine)
        {
            engine = new RippleEngine(PondShape.Circle()) { Settings = dials };
            float low = 0f;
            int moves = Math.Max(2, (int)Math.Round(seconds * 120.0));
            double u = 0.35;
            for (int k = 1; k <= moves; k++)
            {
                double next = 0.35 + 0.30 * k / moves;
                engine.Stir(u, 0.5, next, 0.5, 1.0 / 120.0, deep);
                u = next;
                if ((k & 1) == 0) { engine.StepOnce(); low = Math.Min(low, engine.Waves.H.Min()); }
            }
            for (int k = 0; k < after; k++) { engine.StepOnce(); low = Math.Min(low, engine.Waves.H.Min()); }
            return low;
        }

        var said = new List<string>();
        double leastOfStone = double.MaxValue, mostOfStone = 0.0, leastOfStick = double.MaxValue;
        float usualHollow = 0f;
        foreach (double speed in new[] { 0.0, 0.5, 1.0 })
        {
            RippleSettings dials = Dial(speed: speed);
            int after = (int)Math.Round(24.0 / dials.SpeedFactor);      // the rings travel about 31 cells in it, and the bank is 98 away
            var stone = new RippleEngine(PondShape.Circle()) { Settings = dials };
            stone.Drop(0.5, 0.5);
            float hollow = 0f;
            for (int k = 0; k < after + 30; k++) { stone.StepOnce(); hollow = Math.Min(hollow, stone.Waves.H.Min()); }
            if (speed == 0.5) usualHollow = hollow;
            foreach (double seconds in new[] { 0.15, 0.4 })
            {
                float stick = Furrow(dials, seconds, false, after, out _), deep = Furrow(dials, seconds, true, after, out _);
                double ofStone = deep / hollow, ofStick = deep / stick;
                leastOfStone = Math.Min(leastOfStone, ofStone);
                mostOfStone = Math.Max(mostOfStone, ofStone);
                leastOfStick = Math.Min(leastOfStick, ofStick);
                said.Add(FormattableString.Invariant($"rings at {speed:0.0}, stroke of {seconds:0.00} s: {ofStone:0.00} of the stone's, {ofStick:0.0} times the stick's"));
            }
        }
        Check("a quick stroke with the right button held down makes a furrow about as deep as the hollow a stone makes (between 0.8 and 1.3 of it), with the rings at their slowest, as usual and at their fastest; and more than twelve times as deep as the stick's",
            usualHollow < -1f && leastOfStone >= 0.8 && mostOfStone <= 1.3 && leastOfStick > 12.0, string.Join("; ", said));

        RippleSettings usual = Dial();
        float withStick = Furrow(usual, 0.4, false, 20, out RippleEngine plain), withDeep = Furrow(usual, 0.4, true, 20, out RippleEngine pushed);
        Check("the deep stroke moves and colours the body of the water exactly as the stick does, number for number; only the surface differs",
            plain.Water.U.SequenceEqual(pushed.Water.U) && plain.Water.V.SequenceEqual(pushed.Water.V) && plain.Water.R.SequenceEqual(pushed.Water.R)
            && plain.Water.G.SequenceEqual(pushed.Water.G) && plain.Water.B.SequenceEqual(pushed.Water.B) && plain.Water.D.SequenceEqual(pushed.Water.D)
            && Sum(plain.Water.D) > 0.0 && !plain.Waves.H.SequenceEqual(pushed.Waves.H) && withDeep < withStick,
            FormattableString.Invariant($"colour in the water {Sum(plain.Water.D):0.00} and {Sum(pushed.Water.D):0.00}; the surface down to {withStick:0.000} and {withDeep:0.000}"));

        // eight seconds of going round and round with it: rough, and still water
        var round = new RippleEngine(PondShape.Circle());
        float lowest = 0f;
        (double U, double V)? last = null;
        for (int k = 0; k < 960; k++)
        {
            double a = k / 120.0 * 2.0 * Math.PI / 1.2;
            (double U, double V) at = (0.5 + 0.28 * Math.Cos(a), 0.5 + 0.28 * Math.Sin(a));
            if (last.HasValue) round.Stir(last.Value.U, last.Value.V, at.U, at.V, 1.0 / 120.0, true);
            last = at;
            if ((k & 1) == 1) { round.StepOnce(); lowest = Math.Min(lowest, round.Waves.H.Min()); }
        }
        Check("eight seconds of going round and round with the deep stroke leave numbers that are all finite, and a surface that has nowhere gone five times as deep as a stone's hollow",
            AllFinite(round.Waves.H, round.Waves.V, round.Water.D, round.Water.U, round.Water.V) && lowest > 5f * usualHollow,
            FormattableString.Invariant($"lowest {lowest:0.00}, {lowest / usualHollow:0.0} times the hollow of {usualHollow:0.00}"));
    }

    // ------------------------------------------------------------ the window

    private static string FindDll()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        return dir == null ? null : Path.Combine(dir.FullName, "WildlifeTools", "bin", "Release", "net10.0-windows", "WildlifeTools.dll");
    }

    private static bool _addInMuted;                // every sound player of the add-in is muted: only then is a box for sound checked

    /// <summary>Lets the thread's own work go on for so many seconds, or until something has come about.</summary>
    private static bool Wait(double seconds, Func<bool> until = null)
    {
        var watch = Stopwatch.StartNew();
        while (watch.Elapsed.TotalSeconds < seconds)
        {
            if (until != null && until()) return true;
            var frame = new DispatcherFrame();
            var end = new DispatcherTimer(DispatcherPriority.Send) { Interval = TimeSpan.FromMilliseconds(40) };
            end.Tick += (_, __) => { end.Stop(); frame.Continue = false; };
            end.Start();
            Dispatcher.PushFrame(frame);
        }
        return until == null || until();
    }

    private static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() => frame.Continue = false));
        Dispatcher.PushFrame(frame);
    }

    private static object Call(object target, string method, params object[] a)
    {
        MethodInfo m = target.GetType().GetMethods(Any).Single(x => x.Name == method && x.GetParameters().Length == a.Length);
        return m.Invoke(target, a);
    }

    /// <summary>Waits until the window is not in the middle of a frame.
    /// Once awake the window draws frames of its own, here as in ArcGIS Pro,
    /// so a test that reads its picture has to wait for the one in flight.</summary>
    private static void Settle(Window window)
    {
        FieldInfo busy = window.GetType().GetField("_busy", Any);
        var watch = Stopwatch.StartNew();
        do { Pump(); } while ((bool)busy.GetValue(window) && watch.ElapsedMilliseconds < 5000);
    }

    private static int[] Pixels(BitmapSource b)
    {
        var px = new int[b.PixelWidth * b.PixelHeight];
        b.CopyPixels(px, b.PixelWidth * 4, 0);
        return px;
    }

    /// <summary>The Ripples window's type from the built add-in, with an
    /// application for it to live in; null, with a note, when there is none.</summary>
    private static Type WindowType()
    {
        if (_windowAsked) return _windowType;
        _windowAsked = true;
        _windowType = FindWindowType();
        return _windowType;
    }

    private static Type FindWindowType()
    {
        string dll = FindDll();
        if (dll == null || !File.Exists(dll))
        {
            Note("the add-in is not built, so the window itself is not made here");
            return null;
        }
        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        Assembly asm = Assembly.LoadFrom(dll);
        Type type = asm.GetType("WildlifeTools.Ripples.RipplesWindow", false);
        if (type == null)
        {
            Note("the built add-in has no Ripples window in it yet, so the window itself is not made here");
            return null;
        }
        // The window keeps its sliders in a file. Here that file is in a folder of this test's own: a
        // test must never read or write the settings of the person at this computer. If the file
        // cannot be sent there, no window is made.
        Type store = asm.GetType("WildlifeTools.Ripples.RipplesStore", false);
        FieldInfo folder = store?.GetField("FolderOverride", Any);
        if (store != null && folder == null)
        {
            Note("the window's settings file cannot be sent to a folder of the test's own, so the window is not made here");
            return null;
        }
        if (folder != null)
        {
            _settingsFolder = Path.Combine(Path.GetTempPath(), "RipplesTest_settings_" + Environment.ProcessId);
            Directory.CreateDirectory(_settingsFolder);
            folder.SetValue(null, _settingsFolder);
            if ((string)folder.GetValue(null) != _settingsFolder) return null;
        }
        // The window can play sound. Here every player of the add-in is muted, so that nothing is heard;
        // if that cannot be set, no window is made.
        Type addInPlayer = asm.GetType("WildlifeTools.Ambient.AmbientPlayer", false);
        FieldInfo silent = addInPlayer?.GetField("Silent", Any);
        if (addInPlayer != null && silent == null)
        {
            Note("the add-in's sound cannot be muted, so the window is not made here");
            return null;
        }
        if (silent != null)
        {
            silent.SetValue(null, true);
            if (!(bool)silent.GetValue(null)) return null;
            _addInMuted = true;
        }
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        return type;
    }

    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentThread();

    [System.Runtime.InteropServices.DllImport("kernel32.dll")]
    private static extern bool GetThreadTimes(IntPtr thread, out long made, out long ended, out long kernel, out long user);

    /// <summary>The processor time this thread has used, in seconds.</summary>
    private static double ThreadSeconds()
    {
        GetThreadTimes(GetCurrentThread(), out _, out _, out long kernel, out long user);
        return (kernel + user) / 1e7;
    }

    /// <summary>Lets the window live for a time as it does in ArcGIS Pro: an
    /// idle message loop, with something done every few thousandths of a
    /// second if asked. Returns what the time cost.</summary>
    private static (double wall, double thread, double process, int ticks) Live(double seconds, Action everyEight)
    {
        int ticks = 0;
        var timer = Stopwatch.StartNew();
        EventHandler count = (_, e) =>
        {
            ticks++;
            if (_turns != null)
                _turns.Add((timer.Elapsed.TotalMilliseconds, _framesNow == null ? 0 : _framesNow(),
                    e is RenderingEventArgs r ? r.RenderingTime.TotalMilliseconds : double.NaN));
        };
        System.Windows.Media.CompositionTarget.Rendering += count;
        var frame = new DispatcherFrame();
        var pointer = new DispatcherTimer(DispatcherPriority.Input) { Interval = TimeSpan.FromMilliseconds(8) };
        pointer.Tick += (_, __) => everyEight?.Invoke();
        var end = new DispatcherTimer(DispatcherPriority.Send) { Interval = TimeSpan.FromSeconds(seconds) };
        end.Tick += (_, __) => frame.Continue = false;
        Process me = Process.GetCurrentProcess();
        me.Refresh();
        double thread0 = ThreadSeconds(), process0 = me.TotalProcessorTime.TotalSeconds;
        var watch = Stopwatch.StartNew();
        if (everyEight != null) pointer.Start();
        end.Start();
        Dispatcher.PushFrame(frame);
        double wall = watch.Elapsed.TotalSeconds;
        pointer.Stop();
        end.Stop();
        me.Refresh();
        System.Windows.Media.CompositionTarget.Rendering -= count;
        return (wall, ThreadSeconds() - thread0, me.TotalProcessorTime.TotalSeconds - process0, ticks);
    }

    /// <summary>
    /// What the window costs. Nothing is checked. The window is given its
    /// largest picture (760 by 760), stirred without a pause for ten seconds
    /// with a stone every second and a half, and then stilled; the time used
    /// by this thread, which stands for the one ArcGIS Pro's interface runs
    /// on, and by the whole program is printed for each state. The window is
    /// not shown on the screen.
    /// </summary>
    private static bool _show;      // "cost show": the window is put on the screen for the measurement
    private static string _wayName = "Auto";    // "cost auto", "cost sixty", "cost thirty": the pictures a second chosen in the window
    private static bool _fine;      // "cost fine": Windows is asked for its finest timer for the length of the measurement
    private static bool _slow;      // "cost slow": a slower computer is imitated, the window's picture being painted by one thread
    private static bool _slower;    // "cost slower": and the whole test program is kept to one processor

    [System.Runtime.InteropServices.DllImport("winmm.dll")]
    private static extern uint timeBeginPeriod(uint milliseconds);

    [System.Runtime.InteropServices.DllImport("winmm.dll")]
    private static extern uint timeEndPeriod(uint milliseconds);

    [System.Runtime.InteropServices.DllImport("ntdll.dll")]
    private static extern int NtQueryTimerResolution(out uint least, out uint most, out uint now);

    private static string TimerNow()
    {
        try
        {
            NtQueryTimerResolution(out _, out _, out uint now);
            return FormattableString.Invariant($"{now / 10000.0:0.00} ms");
        }
        catch (Exception) { return "not known"; }
    }
    private static List<(double At, int Frames, double For)> _turns;    // when WPF asked for a frame, the frames drawn by then, and the time WPF says the frame is for
    private static Func<int> _framesNow;
    private static int _moves;      // pointer events that reached the water of a shown window

    [System.Runtime.InteropServices.DllImport("user32.dll")]
    private static extern bool GetCursorPos(out long point);

    [System.Runtime.InteropServices.DllImport("user32.dll")]
    private static extern bool SystemParametersInfo(uint action, uint param, ref int value, uint ini);

    /// <summary>
    /// Whether a screen saver is covering the screen. Windows lets a window
    /// that is covered draw only about nine times a second: found on 28
    /// December 2026, when two checks of the shown window failed with 12 and
    /// 18 steps of the water in 0.8 s where about 48 are made, the "cost"
    /// run gave 9 turns of the screen a second with the ornaments and
    /// without them, and Bubbles.scr turned out to have started some minutes
    /// before. How fast a shown window draws cannot be judged then, and the
    /// test says so in a NOTE; it does not stop the screen saver, which is
    /// not its own.
    /// </summary>
    private static bool ScreenSaverRunning()
    {
        int running = 0;
        try { return SystemParametersInfo(0x0072, 0, ref running, 0) && running != 0; }     // SPI_GETSCREENSAVERRUNNING
        catch (Exception) { return false; }
    }

    private static void Cost()
    {
        Type type = WindowType();
        if (type == null) return;
        var window = (Window)Activator.CreateInstance(type, true);
        var pond = (Image)window.FindName("pond");
        if (_show)
        {
            // on the screen, at its top left, without taking the keyboard from whoever is at work
            window.ShowActivated = false;
            window.WindowStartupLocation = WindowStartupLocation.Manual;
            window.Width = 800;
            window.Height = 900;
            GetCursorPos(out long at);
            int cursorX = (int)(at & 0xFFFFFFFF);
            bool pointerLeft = cursorX < SystemParameters.PrimaryScreenWidth / 2;       // the window goes to the other side
            window.Left = pointerLeft ? SystemParameters.PrimaryScreenWidth - 830 : 30;
            window.Top = 30;
            pond.AddHandler(UIElement.MouseMoveEvent, new System.Windows.Input.MouseEventHandler((_, __) => _moves++), true);
            window.Show();
            Live(1.5, null);
            if (ScreenSaverRunning())
                Console.WriteLine("COST A SCREEN SAVER IS COVERING THE SCREEN: Windows lets a covered window draw only about nine times a second, so NOTHING BELOW IS A MEASURE of the window as it is seen. Run this again with the screen in use.");
            Console.WriteLine("COST the window is shown on the " + (pointerLeft ? "right" : "left") + " of the screen, away from the pointer; its water has "
                + pond.Width + " by " + pond.Height + " to lie in; pointer events on the water so far: " + _moves);
        }
        else Call(window, "Fit", 760.0, 760.0);
        int[] map = Map(600, 600);
        BitmapSource picture = BitmapSource.Create(600, 600, 96, 96, PixelFormats.Bgra32, null, map, 600 * 4);
        picture.Freeze();
        Call(window, "UsePicture", picture);
        var bitmap = (BitmapSource)pond.Source;
        if (_show) Live(0.5, null);
        ((RadioButton)window.FindName("rb" + _wayName)).IsChecked = true;
        Console.WriteLine("COST pictures a second, as chosen: " + ((RadioButton)window.FindName("rb" + _wayName)).Content);
        if (_fast) ((Slider)window.FindName("slSpeed")).Value = 1.0;
        Console.WriteLine("COST the dials: " + (_fast ? "the rings at their fastest" : "the rings at their usual speed"));
        if (_plain && window.FindName("ornaments") is FrameworkElement leaves)
        {
            leaves.Visibility = Visibility.Collapsed;
            Console.WriteLine("COST the ornaments around the circle are taken away for this run");
        }
        Console.WriteLine(FormattableString.Invariant($"COST the water is {pond.Width:0.0} by {pond.Height:0.0} on the screen, and the stick stays on it all the while"));
        if (_slow)
        {
            object windowPainter = type.GetField("_painter", Any).GetValue(window);
            windowPainter.GetType().GetProperty("Threads").SetValue(windowPainter, 1);
            Console.WriteLine("COST a slower computer is imitated: the window's picture is painted by one thread");
            if (_slower)
            {
                Process.GetCurrentProcess().ProcessorAffinity = (IntPtr)1;
                Console.WriteLine("COST and this whole program is kept to one processor: the water, the painting, the window and WPF's own drawing share it");
            }
        }
        Console.WriteLine("COST the timer of Windows ticks every " + TimerNow());
        if (_fine)
        {
            timeBeginPeriod(1);
            Console.WriteLine("COST asked for the finest timer; it now ticks every " + TimerNow());
        }
        bitmap = (BitmapSource)pond.Source;
        Console.WriteLine("COST the picture of the water is " + bitmap.PixelWidth + " by " + bitmap.PixelHeight
            + "; this computer has " + Environment.ProcessorCount + " logical processors");

        MethodInfo stickAt = type.GetMethods(Any).Single(m => m.Name == "StickAt");
        MethodInfo stoneAt = type.GetMethods(Any).Single(m => m.Name == "StoneAt");
        var stick = (Action<Point>)Delegate.CreateDelegate(typeof(Action<Point>), window, stickAt);
        var stone = (Action<Point>)Delegate.CreateDelegate(typeof(Action<Point>), window, stoneAt);
        object engine = type.GetField("_engine", Any).GetValue(window);
        PropertyInfo steps = engine.GetType().GetProperty("Steps");
        FieldInfo awake = type.GetField("_awake", Any);

        PropertyInfo frames = type.GetProperty("Frames", Any);
        PropertyInfo held = type.GetProperty("Held", Any);

        // the water itself, apart from any window: a step, and a picture painted by 1 to 8 threads
        var water = new RippleEngine(PondShape.Circle());
        Func<double, (double U, double V)?> round = t => (0.5 + 0.3 * Math.Cos(t * Math.PI), 0.5 + 0.3 * Math.Sin(t * Math.PI));
        Drive(water, round, 4.0);
        water.Drop(0.4, 0.6);
        Process me = Process.GetCurrentProcess();
        double Used() { me.Refresh(); return me.TotalProcessorTime.TotalSeconds; }
        var watch = Stopwatch.StartNew();
        double used = Used();
        for (int k = 0; k < 240; k++)
        {
            water.Stir(0.5 + 0.3 * Math.Cos(k * 0.05), 0.5 + 0.3 * Math.Sin(k * 0.05), 0.5 + 0.3 * Math.Cos(k * 0.05 + 0.05), 0.5 + 0.3 * Math.Sin(k * 0.05 + 0.05), 1.0 / 60.0);
            water.StepOnce();
        }
        Console.WriteLine(FormattableString.Invariant(
            $"COST one step of the water: {watch.Elapsed.TotalMilliseconds / 240:0.00} ms on the clock, {1000 * (Used() - used) / 240:0.00} ms of processor time"));
        int[] bed = Map(760, 760), dest = new int[760 * 760];
        var painter = new RipplePainter(water.Shape, 760, 760, water);
        Console.WriteLine("COST a new picture is painted by " + painter.Threads + " threads on this computer");
        foreach (int threads in new[] { 1, 2, 3, 4, 6, 8 })
        {
            painter.Threads = threads;
            for (int k = 0; k < 30; k++) painter.Paint(water, bed, dest);
            watch.Restart();
            used = Used();
            for (int k = 0; k < 200; k++) painter.Paint(water, bed, dest);
            double took = watch.Elapsed.TotalMilliseconds / 200, cpu = 1000 * (Used() - used) / 200;
            Console.WriteLine(FormattableString.Invariant(
                $"COST a picture of 760 by 760 by {threads} thread(s): {took:0.00} ms on the clock, {cpu:0.00} ms of processor time"));
        }

        painter.Threads = 1;
        watch.Restart();
        for (int k = 0; k < 100; k++) painter.Paint(water, null, dest);
        Console.WriteLine(FormattableString.Invariant(
            $"COST the same picture by 1 thread with no map under the water: {watch.Elapsed.TotalMilliseconds / 100:0.00} ms"));

        // the hand-over alone: the one piece of a frame that must be done on the window's thread
        var board = new WriteableBitmap(760, 760, 96, 96, PixelFormats.Pbgra32, null);
        var px = new int[760 * 760];
        var rect = new Int32Rect(0, 0, 760, 760);
        for (int k = 0; k < 20; k++) board.WritePixels(rect, px, 760 * 4, 0);
        var one = Stopwatch.StartNew();
        for (int k = 0; k < 300; k++) board.WritePixels(rect, px, 760 * 4, 0);
        Console.WriteLine(FormattableString.Invariant(
            $"COST handing a finished picture of 760 by 760 to the screen: {one.Elapsed.TotalMilliseconds / 300:0.000} ms"));

        // the window: first what this test itself costs with the window asleep (the same pointer
        // timer and the same count of the screen's turns), then the same with the water stirred hard
        Action<Point> nothing = _ => { };
        var clock0 = Stopwatch.StartNew();
        var idle = Live(6.0, () => nothing(new Point(380 + 200 * Math.Cos(clock0.Elapsed.TotalSeconds), 380)));
        if (_show) Console.WriteLine("COST pointer events on the water of the shown window up to here: " + _moves);
        Console.WriteLine(FormattableString.Invariant(
            $"COST the window asleep, {idle.wall:0.0} s: this thread {1000 * idle.thread / idle.wall:0.0} ms a second, the program {idle.process / idle.wall:0.000} processor-seconds a second, {idle.ticks / idle.wall:0} turns of the screen a second, awake {awake.GetValue(window)}"));

        var clock = Stopwatch.StartNew();
        double nextStone = 0.5;
        int steps0 = (int)steps.GetValue(engine), frames0 = (int)frames.GetValue(window), held0 = (int)held.GetValue(window);
        Console.WriteLine("COST the timer of Windows ticks every " + TimerNow() + " as the stirring begins");
        _turns = new List<(double At, int Frames, double For)>();
        _framesNow = () => (int)frames.GetValue(window);
        var moving = Live(10.0, () =>
        {
            double t = clock.Elapsed.TotalSeconds;
            // round and round, in and out, on the water whatever its size (the stick was partly off it
            // when the path was given in pixels of a water 760 across)
            double half = pond.Width / 2.0, tall = pond.Height / 2.0;
            double a = t * Math.PI, r = 0.55 + 0.24 * Math.Sin(t * 0.7);
            stick(new Point(half + r * half * Math.Cos(a), tall + r * tall * Math.Sin(a)));
            if (t >= nextStone)
            {
                nextStone += 1.5;
                stone(new Point(half + 0.47 * half * Math.Cos(t * 2.3), tall + 0.47 * tall * Math.Sin(t * 1.7)));
            }
        });
        int made = (int)steps.GetValue(engine) - steps0, drawn = (int)frames.GetValue(window) - frames0;
        Console.WriteLine("COST turns of the screen at which a picture was due and none was ready: " + ((int)held.GetValue(window) - held0)
            + "; the timer of Windows ticks every " + TimerNow());
        Console.WriteLine(FormattableString.Invariant(
            $"COST a picture made ahead took {1000 * (double)type.GetField("MakeSeconds", Any).GetValue(window):0.0} ms at the end, {1000 * (double)type.GetField("MakeMost", Any).GetValue(window):0.0} ms at most"));
        Console.WriteLine("COST after the stirring the first choice reads: " + ((RadioButton)window.FindName("rbAuto")).Content
            + "; the way in force: " + type.GetField("_way", Any).GetValue(window));
        if (_turns.Count > 80)
        {
            var early = new System.Text.StringBuilder();
            for (int k = 1; k < 80; k++)
                early.Append(FormattableString.Invariant($"{_turns[k].For - _turns[k - 1].For:0}|{_turns[k].At - _turns[k - 1].At:0}|{_turns[k].Frames - _turns[k - 1].Frames} "));
            Console.WriteLine("COST the first askings, each as step of the time it is for | ms on the clock since the asking before | pictures shown since: " + early);
        }
        var turns = _turns;
        _turns = null;
        if (turns.Count > 200)
        {
            var gaps = new List<double>();
            for (int k = 101; k < turns.Count; k++) gaps.Add(turns[k].At - turns[k - 1].At);
            gaps.Sort();
            Console.WriteLine(FormattableString.Invariant(
                $"COST between two askings for a frame: least {gaps[0]:0.0}, a tenth under {gaps[gaps.Count / 10]:0.0}, middle {gaps[gaps.Count / 2]:0.0}, a tenth over {gaps[gaps.Count * 9 / 10]:0.0}, most {gaps[gaps.Count - 1]:0.0} ms"));
            var line = new System.Text.StringBuilder();
            for (int k = 200; k < Math.Min(turns.Count, 236); k++)
                line.Append(FormattableString.Invariant($"{turns[k].At - turns[k - 1].At:0}")).Append(turns[k].Frames != turns[k - 1].Frames ? "* " : " ");
            Console.WriteLine("COST gaps in ms, with * where a frame had been drawn since the asking before: " + line);

            // The time WPF says each asking is for. Askings for the same time belong to one turn of the screen.
            var firsts = new List<(double At, int Frames, double For)>();
            int nan = 0, back = 0;
            foreach (var t in turns)
            {
                if (double.IsNaN(t.For)) { nan++; continue; }
                if (firsts.Count == 0 || t.For > firsts[firsts.Count - 1].For) firsts.Add(t);
                else if (t.For < firsts[firsts.Count - 1].For) back++;
            }
            Console.WriteLine(FormattableString.Invariant(
                $"COST askings {turns.Count}; with no time given {nan}; times given, different ones {firsts.Count} ({firsts.Count / moving.wall:0.0} a second); askings whose time went backwards {back}"));
            if (firsts.Count > 120)
            {
                var steps_ = new List<double>();
                for (int k = 51; k < firsts.Count; k++) steps_.Add(firsts[k].For - firsts[k - 1].For);
                steps_.Sort();
                Console.WriteLine(FormattableString.Invariant(
                    $"COST from one such time to the next: least {steps_[0]:0.00}, a tenth under {steps_[steps_.Count / 10]:0.00}, middle {steps_[steps_.Count / 2]:0.00}, a tenth over {steps_[steps_.Count * 9 / 10]:0.00}, most {steps_[steps_.Count - 1]:0.00} ms"));
                double unit = steps_[steps_.Count / 2];
                var whole = new SortedDictionary<int, int>();
                foreach (double d in steps_) { int n = (int)Math.Round(d / unit); whole[n] = whole.TryGetValue(n, out int c) ? c + 1 : 1; }
                Console.WriteLine("COST those steps as whole counts of the middle step (count: how many): " + string.Join(", ", whole.Select(kv => kv.Key + ": " + kv.Value)));
                // The clock's own gap between the first askings of two such times.
                var real = new List<double>();
                for (int k = 51; k < firsts.Count; k++) real.Add(firsts[k].At - firsts[k - 1].At);
                real.Sort();
                Console.WriteLine(FormattableString.Invariant(
                    $"COST on the clock, from the first asking of one time to the first of the next: least {real[0]:0.0}, a tenth under {real[real.Count / 10]:0.0}, middle {real[real.Count / 2]:0.0}, a tenth over {real[real.Count * 9 / 10]:0.0}, most {real[real.Count - 1]:0.0} ms"));
                // Pictures handed over from one such time to the next: none means the screen kept the old picture.
                var per = new SortedDictionary<int, int>();
                for (int k = 51; k < firsts.Count; k++) { int n = firsts[k].Frames - firsts[k - 1].Frames; per[n] = per.TryGetValue(n, out int c) ? c + 1 : 1; }
                Console.WriteLine("COST pictures handed over between one such time and the next (pictures: how many times): " + string.Join(", ", per.Select(kv => kv.Key + ": " + kv.Value)));
                // The same, counted by turns of the screen that passed (a step of two turns holds two turns).
                var sample = new System.Text.StringBuilder();
                for (int k = 100; k < Math.Min(firsts.Count, 140); k++)
                    sample.Append(FormattableString.Invariant($"{firsts[k].For - firsts[k - 1].For:0.0}/{firsts[k].Frames - firsts[k - 1].Frames} "));
                Console.WriteLine("COST a stretch of them, step in ms / pictures handed over: " + sample);
            }
        }
        Console.WriteLine(FormattableString.Invariant(
            $"COST stirred hard, {moving.wall:0.0} s: {moving.ticks / moving.wall:0} turns of the screen, {drawn / moving.wall:0} frames and {made / moving.wall:0} steps of the water a second"));
        double threadMore = moving.thread / moving.wall - idle.thread / idle.wall, programMore = moving.process / moving.wall - idle.process / idle.wall;
        Console.WriteLine(FormattableString.Invariant(
            $"COST stirred hard: this thread {1000 * moving.thread / moving.wall:0.0} ms of each second, {1000 * threadMore:0.0} ms more than asleep ({100 * threadMore:0.0}% of the thread; {1000 * threadMore * moving.wall / Math.Max(1, drawn):0.00} ms a frame)"));
        Console.WriteLine(FormattableString.Invariant(
            $"COST stirred hard: the whole program {moving.process / moving.wall:0.00} processor-seconds a second, {programMore:0.00} more than asleep ({1000 * programMore * moving.wall / Math.Max(1, drawn):0.0} ms a frame; {100 * programMore / Environment.ProcessorCount:0.0}% of this computer)"));

        // stilled: asleep again
        ((Button)window.FindName("btnStill")).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        var settle = Stopwatch.StartNew();
        while ((bool)awake.GetValue(window) && settle.ElapsedMilliseconds < 5000) Live(0.1, null);
        int frames1 = (int)frames.GetValue(window);
        var rest = Live(4.0, null);
        Console.WriteLine(FormattableString.Invariant(
            $"COST stilled, {rest.wall:0.0} s: {(int)frames.GetValue(window) - frames1} frames drawn, awake {awake.GetValue(window)}, this thread {1000 * rest.thread / rest.wall:0.0} ms a second, the program {rest.process / rest.wall:0.000} processor-seconds a second"));
        if (_show) Console.WriteLine("COST pointer events on the water of the shown window in all: " + _moves);

        // a pointer that rests on the water: the same place again and again must not wake it
        int frames2 = (int)frames.GetValue(window);
        stick(new Point(2, 2));             // lifted out of the water
        stick(new Point(300, 300));         // and put down: nothing has moved yet
        for (int k = 0; k < 40; k++)
        {
            stick(new Point(300, 300));
            Live(0.05, null);
        }
        Console.WriteLine("COST a pointer resting on the water, told 40 times in 2 s that it is where it was: "
            + ((int)frames.GetValue(window) - frames2) + " frames drawn, awake " + awake.GetValue(window));
        if (_fine) timeEndPeriod(1);
    }

    private static void TheWindow()
    {
        Type type = WindowType();
        if (type == null) return;

        var window = (Window)Activator.CreateInstance(type, true);
        var pond = window.FindName("pond") as Image;
        var round = window.FindName("rbCircle") as RadioButton;
        var rounded = window.FindName("rbRounded") as RadioButton;
        Check("the window is made, with its water, its two shapes and its two buttons, and it opens as a circle",
            window.Title == "Ripples" && pond != null && round != null && rounded != null && round.IsChecked == true
            && rounded.IsChecked == false && window.FindName("btnPicture") is Button && window.FindName("btnStill") is Button);
        if (pond == null || round == null || rounded == null) return;
        var sideBody = window.FindName("sideBody") as FrameworkElement;
        var ornaments = window.FindName("ornaments") as FrameworkElement;
        string[] dialNames = { "slSpeed", "slLife", "slColour", "slStay", "slSwirl", "slMap" };
        Slider[] sliders = dialNames.Select(name => window.FindName(name) as Slider).ToArray();
        var usualButton = window.FindName("btnUsual") as Button;
        Check("everything that can be set is in a sidebar on the left, which is closed when the window is first made and has an arrow to open it; in it are six sliders of the water at their usual places, the middle, and none for the thickness of the water",
            sideBody != null && sideBody.Visibility == Visibility.Collapsed && window.FindName("btnSide") is Button && usualButton != null
            && window.FindName("side") is UIElement sidebar && Grid.GetColumn(sidebar) == 0
            && sliders.All(sl => sl != null && sl.Minimum == 0.0 && sl.Maximum == 1.0 && sl.Value == 0.5) && window.FindName("slThick") == null,
            string.Join(", ", sliders.Select(sl => sl == null ? "missing" : sl.Value.ToString("0.00"))));
        if (sideBody == null || ornaments == null || usualButton == null || sliders.Any(sl => sl == null)) return;
        var auto = window.FindName("rbAuto") as RadioButton;
        var sixty = window.FindName("rbSixty") as RadioButton;
        var thirty = window.FindName("rbThirty") as RadioButton;
        FieldInfo wayField = type.GetField("_way", Any);
        Func<string> way = () => wayField.GetValue(window).ToString();
        Check("Pictures a second: Automatic, 60 or 30 with blur. The window opens with Automatic, which begins at sixty and says so",
            auto != null && sixty != null && thirty != null && auto.IsChecked == true && (auto.Content as string) == "Automatic (now 60)" && way() == "Sixty",
            auto == null ? "" : auto.Content + ", " + way());
        if (auto == null || sixty == null || thirty == null) return;

        // The ornaments: his words, 28 December 2026: "I'd like the top and bottom to be different ... The right
        // and left can be horizontal mirror images of each other". What is wrong with a set of four, or null.
        Func<Geometry[], Matrix[], string> ornamentFault = (shape, turn) =>
        {
            if (shape.Length != 4 || shape.Any(g => g == null)) return "there are not four of them";
            Rect[] at = shape.Select(g => g.Bounds).ToArray();
            if (at.Any(r => r.IsEmpty || r.Left < 0 || r.Top < 0 || r.Right > 2000 || r.Bottom > 2000)) return "one of them is empty or off the square";
            if (shape[0].ToString() != shape[1].ToString() || shape[2].ToString() != shape[3].ToString()) return "left and right are not the same design";
            if (shape[0].ToString() == shape[2].ToString()) return "top and bottom are the same design";
            if (!turn[0].IsIdentity || !turn[2].IsIdentity) return "a left one is turned";
            var over = new Matrix(-1, 0, 0, 1, 2000, 0);       // turned over left to right about the middle of the square, and nothing else
            if (turn[1] != over || turn[3] != over) return "a right one is not the left one turned over left to right only";
            if (!(at[0].Right < 1000 && at[0].Bottom < 1000)) return "the top one is not in the upper left corner";
            if (!(at[2].Right < 1000 && at[2].Top > 1000)) return "the bottom one is not in the lower left corner";
            return null;
        };
        var leafCanvas = window.FindName("leafCanvas") as Canvas;
        var leaves = leafCanvas == null ? new System.Windows.Shapes.Path[0] : leafCanvas.Children.OfType<System.Windows.Shapes.Path>().ToArray();
        Geometry[] leafShapes = leaves.Select(p => p.Data).ToArray();
        string fault = ornamentFault(leafShapes, leaves.Select(p => p.RenderTransform.Value).ToArray());
        // the check itself, tried on what the first build had: one design, turned over for all four corners
        string oldFault = leafShapes.Length != 4 ? "" : ornamentFault(new[] { leafShapes[0], leafShapes[0], leafShapes[0], leafShapes[0] },
            new[] { Matrix.Identity, new Matrix(-1, 0, 0, 1, 2000, 0), new Matrix(1, 0, 0, -1, 0, 2000), new Matrix(-1, 0, 0, -1, 2000, 2000) });
        Check("the ornaments are two designs, one for the two upper corners and another for the two lower, each turned over left to right for the right side; and this check refuses the one design in all four corners that the first build had",
            fault == null && oldFault != null && oldFault.Length > 0,
            (fault ?? "as asked") + "; four of one design: " + (string.IsNullOrEmpty(oldFault) ? "NOT REFUSED" : "refused (" + oldFault + ")")
            + (leafShapes.Length == 4 ? "; the top one reaches from " + leafShapes[0].Bounds.Bottom.ToString("0") + " up to " + leafShapes[0].Bounds.Top.ToString("0")
                + " of 2000, the bottom one from " + leafShapes[2].Bounds.Bottom.ToString("0") + " up to " + leafShapes[2].Bounds.Top.ToString("0") : ""));

        // The ornaments are shown as ONE picture that the window makes itself. From 28 to 30 December 2026 WPF was
        // told to keep a picture of each (CacheMode = BitmapCache), and with that the window stopped being drawn
        // when it was dragged to another monitor (Jeff Jenness, 30 December 2026). What the picture must be is
        // worked out here from the outlines themselves: their areas, at the scale of the picture.
        var leafImage = ornaments as Image;
        double dpiNow = VisualTreeHelper.GetDpi(window).DpiScaleX;
        Func<int, string> leafFault = across =>
        {
            var shown = leafImage?.Source as BitmapSource;
            if (shown == null) return "there is no picture";
            if (shown is RenderTargetBitmap || !shown.IsFrozen) return "the picture is not an ordinary one, finished and in memory";
            int m = shown.PixelWidth, want = (int)Math.Round(across * dpiNow);
            if (m != want || shown.PixelHeight != want) return "the picture is " + m + " by " + shown.PixelHeight + ", not " + want + " square";
            int[] lp = Pixels(shown);
            double covered = 0.0;
            int unlike = 0, wrongColour = 0;
            var corner = new int[4];
            for (int y = 0; y < m; y++)
            {
                for (int x = 0; x < m; x++)
                {
                    int p = lp[y * m + x], al = Alpha(p);
                    covered += al / 255.0;
                    if (Math.Abs(al - Alpha(lp[y * m + (m - 1 - x)])) > 48) unlike++;
                    if (al == 255)
                    {
                        corner[(y < m / 2 ? 0 : 2) + (x < m / 2 ? 0 : 1)]++;
                        if (Red(p) != 0x26 || Green(p) != 0x42 || Blue(p) != 0x2C) wrongColour++;
                    }
                }
            }
            double scale = m / 2000.0, outline = leafShapes.Sum(g => g.GetArea()) * scale * scale;
            if (Math.Abs(covered - outline) > 0.03 * outline)
                return "the picture covers " + covered.ToString("0") + " pixels where the outlines cover " + outline.ToString("0");
            if (unlike > m * m / 500) return unlike + " pixels are not the same on the left as on the right";
            if (corner.Any(c => c == 0)) return "a corner has no ornament in it";
            if (wrongColour > 0) return wrongColour + " solid pixels are not of the ornaments' dark green";
            if (Alpha(lp[(m / 2) * m + m / 2]) != 0) return "the middle, where the water lies, is not clear";
            return null;
        };
        Call(window, "Fit", 500.0, 300.0);
        string leafSmall = leafFault(300);
        Call(window, "Place", 500.0, 420.0, false);      // the window being pulled larger: the picture there is is stretched
        bool stretched = ornaments.Width == 420 && (leafImage?.Source as BitmapSource)?.PixelWidth == (int)Math.Round(300 * dpiNow);
        Call(window, "Fit", 500.0, 420.0);
        string leafLarge = leafFault(420);
        Check("the ornaments are shown as one picture the window makes itself, at the size they have on the screen: all four in it, in their dark green, the same left and right, covering what their outlines cover; stretched while the window is pulled and made anew when the pulling stops; and nothing in the window is left to WPF to keep as a picture (no CacheMode)",
            leafImage != null && leafSmall == null && leafLarge == null && stretched && leaves.All(p => p.CacheMode == null) && leafImage.CacheMode == null
            && pond.CacheMode == null && leafCanvas != null && leafCanvas.Visibility == Visibility.Collapsed && leafCanvas.CacheMode == null,
            "at 300: " + (leafSmall ?? "as it should be") + "; pulled to 420: " + (stretched ? "stretched" : "NOT stretched") + "; settled at 420: " + (leafLarge ?? "as it should be"));
        var bitmap = pond.Source as BitmapSource;
        Check("in a space of 500 by 420 the circle is 399 across (95 hundredths of the 420), in the middle, with the floral ornaments in the corners of the square of 420 around it",
            bitmap != null && Math.Abs(pond.Width - 399) < 1e-6 && pond.Height == pond.Width && bitmap.PixelWidth == bitmap.PixelHeight
            && bitmap.PixelWidth >= 399 && bitmap.PixelWidth <= 760 && pond.HorizontalAlignment == HorizontalAlignment.Center
            && ornaments.Visibility == Visibility.Visible && ornaments.Width == 420 && ornaments.Height == 420 && !ornaments.IsHitTestVisible
            && ornaments.HorizontalAlignment == HorizontalAlignment.Center && ornaments.VerticalAlignment == VerticalAlignment.Center,
            bitmap == null ? "no picture" : bitmap.PixelWidth + " pixels; the water " + pond.Width.ToString("0.0") + " across, the ornaments " + ornaments.Width + " by " + ornaments.Height);
        if (bitmap == null) return;
        int n = bitmap.PixelWidth;
        int[] calm = Pixels(bitmap);
        Check("with no map the water is plain and the corners of its square are clear",
            Alpha(calm[0]) == 0 && Alpha(calm[(n / 2) * n + n / 2]) == 255 && Blue(calm[(n / 2) * n + n / 2]) > Red(calm[(n / 2) * n + n / 2]));

        // a picture under the water
        int[] map = Map(300, 200);
        BitmapSource picture = BitmapSource.Create(300, 200, 96, 96, PixelFormats.Bgra32, null, map, 300 * 4);
        picture.Freeze();
        Call(window, "UsePicture", picture);
        int[] withMap = Pixels((BitmapSource)pond.Source);
        Check("given a picture of a map, the water lies over it", !withMap.SequenceEqual(calm) && Alpha(withMap[0]) == 0
            && Red(withMap[(n / 2) * n + n / 2]) > Red(calm[(n / 2) * n + n / 2]));

        PropertyInfo frames = type.GetProperty("Frames", Any);
        FieldInfo awakeField = type.GetField("_awake", Any), busyField = type.GetField("_busy", Any), makerField = type.GetField("_maker", Any);
        FieldInfo engineField = type.GetField("_engine", Any);
        Func<bool> isAwake = () => (bool)awakeField.GetValue(window);
        // the dials the window has handed its water, and the steps of the surface the water takes for each of its own
        Func<string, double> dial = name =>
        {
            object en = engineField.GetValue(window), dials = en.GetType().GetProperty("Settings").GetValue(en);
            return (double)dials.GetType().GetProperty(name).GetValue(dials);
        };
        Func<int> waveSteps = () => { object en = engineField.GetValue(window); return (int)en.GetType().GetField("WaveStepsEach").GetValue(en); };
        int centre = (n / 2) * n + n / 2;

        // the sliders, with the water at rest: the one for the map is seen at once
        sliders[5].Value = 1.0;
        int[] clearer = Pixels((BitmapSource)pond.Source);
        bool clearerSeen = dial("MapShows") == 1.0 && Red(clearer[centre]) > Red(withMap[centre]) && !isAwake();
        sliders[5].Value = 0.0;
        int[] murky = Pixels((BitmapSource)pond.Source);
        bool murkySeen = dial("MapShows") == 0.0 && Red(murky[centre]) < Red(withMap[centre]) && !isAwake();
        Check("The slider for the map, moved while the water is at rest, is seen at once: more of the map at its right end, less at its left, and the window still sleeps",
            clearerSeen && murkySeen, "red in the middle of the picture: " + Red(murky[centre]) + " at the left end, " + Red(withMap[centre]) + " as usual, "
            + Red(clearer[centre]) + " at the right end");
        sliders[0].Value = 0.9;
        sliders[1].Value = 0.2;
        sliders[2].Value = 0.7;
        sliders[3].Value = 0.4;
        sliders[4].Value = 0.1;
        bool handed = dial("RingSpeed") == 0.9 && dial("RingLife") == 0.2 && dial("Colour") == 0.7 && dial("ColourStay") == 0.4 && dial("Swirl") == 0.1
            && dial("MapShows") == 0.0;
        usualButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        Check("Every slider hands its place to the water, and Usual settings puts all six back: the picture is the one from before they were touched",
            handed && sliders.All(sl => sl.Value == 0.5) && dial("RingSpeed") == 0.5
            && dial("MapShows") == 0.5 && Pixels((BitmapSource)pond.Source).SequenceEqual(withMap) && !isAwake(),
            "handed over " + handed + "; back at " + string.Join(", ", sliders.Select(sl => sl.Value.ToString("0.0"))));
        Func<int> framesNow = () => (int)frames.GetValue(window);
        Func<int> stepsNow = () => { object en = engineField.GetValue(window); return (int)en.GetType().GetProperty("Steps").GetValue(en); };
        Action<double> waitAsleep = most =>
        {
            var w = Stopwatch.StartNew();
            while ((isAwake() || (bool)busyField.GetValue(window)) && w.Elapsed.TotalSeconds < most) Live(0.05, null);
        };
        Action still = () =>
        {
            Call(window, "StickAt", new Point(2, 2));       // the stick is lifted
            ((Button)window.FindName("btnStill")).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
            waitAsleep(5.0);
        };
        var path = Stopwatch.StartNew();
        Action stirring = () =>
        {
            double t = path.Elapsed.TotalSeconds;
            Call(window, "StickAt", new Point(210 + 120 * Math.Cos(t * 3.0), 210 + 120 * Math.Sin(t * 3.0)));
        };
        // How many turns of the screen WPF names differs: about every second one for a window that
        // is not on the screen, as here. So the turns it names are counted, and the pictures set against them.
        Func<List<(double At, int Frames, double For)>, int> named = list =>
        {
            int count = 0;
            double lastFor = double.NaN;
            foreach (var t in list)
            {
                if (double.IsNaN(t.For) || (!double.IsNaN(lastFor) && t.For <= lastFor)) continue;
                count++;
                lastFor = t.For;
            }
            return count;
        };

        // the pointer: a stick across the middle, then a stone
        bool asleep = !isAwake();
        Call(window, "StickAt", new Point(120, 210));
        Call(window, "StickAt", new Point(160, 212));
        Call(window, "StickAt", new Point(215, 208));
        Call(window, "StoneAt", new Point(300, 150));
        Call(window, "StickAt", new Point(2, 2));           // outside the circle: the stick is lifted
        Call(window, "StickAt", new Point(40, 210));
        Check("the window sleeps until the pointer crosses the water or a stone is dropped, and then wakes", asleep && isAwake());
        Live(0.6, null);
        int[] stirred = Pixels((BitmapSource)pond.Source);
        int changed = 0;
        for (int i = 0; i < stirred.Length; i++) if (stirred[i] != withMap[i]) changed++;
        Check("six tenths of a second on, the water has moved in the picture, and the corners are still clear",
            changed > 2000 && Alpha(stirred[0]) == 0, changed + " pixels changed");
        if (_pictures != null) Save("window_stirred", stirred, n, n);

        // the pictures are made ahead, on a thread of their own
        Live(0.5, stirring);            // until the pace has been found
        int f0 = framesNow(), s0 = stepsNow();
        _turns = new List<(double At, int Frames, double For)>();
        var lived = Live(1.5, stirring);
        int turnsNamed = named(_turns);
        _turns = null;
        int f1 = framesNow(), s1 = stepsNow();
        bool making = makerField.GetValue(window) != null;
        int each = (int)Math.Round((s1 - s0) / (double)Math.Max(1, f1 - f0));
        Check("A thread of its own makes the pictures while the water moves, and the window shows one at each turn of the screen that WPF names",
            making && turnsNamed >= 30 && f1 - f0 >= turnsNamed - 3 && f1 - f0 <= turnsNamed + 1,
            FormattableString.Invariant($"{f1 - f0} pictures for {turnsNamed} turns named in {lived.wall:0.00} s, thread {(making ? "at work" : "not there")}"));
        // A window that is not on the screen is given a turn about every 31 thousandths of a second: 1.87
        // steps of the water, at the very edge of what FramePace takes for two whole steps. So either every
        // picture is two steps on, or the water keeps its true speed with a picture of one step now and then.
        bool wholeSteps = each >= 1 && each <= 2 && Math.Abs((s1 - s0) - each * (f1 - f0)) <= 2 * each + 2;
        bool trueSpeed = Math.Abs((s1 - s0) - lived.wall / RippleEngine.StepSeconds) <= 5;
        Check("and every picture is the same whole number of steps of the water on, give or take the two pictures made ahead, or else the water keeps its true speed",
            wholeSteps || trueSpeed,
            (s1 - s0) + " steps for " + (f1 - f0) + " pictures" + FormattableString.Invariant($" in {lived.wall:0.00} s: ")
            + (wholeSteps ? each + " to a picture" : trueSpeed ? "the water's true speed" : "neither"));

        // a slider moved while the water moves
        object movingEngine = engineField.GetValue(window);
        int sBefore = stepsNow();
        sliders[0].Value = 1.0;         // the rings at their fastest: four steps of the surface for each step of the water
        sliders[4].Value = 1.0;         // and the most swirl
        Live(0.4, stirring);
        bool taken = waveSteps() == 4 && dial("Swirl") == 1.0 && ReferenceEquals(engineField.GetValue(window), movingEngine) && isAwake()
            && stepsNow() - sBefore >= 12;
        int sMid = stepsNow();
        usualButton.RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        Live(0.3, stirring);
        Check("A slider moved while the water moves is taken up at the water's next step, and the water goes on: it is not started again",
            taken && waveSteps() == 2 && dial("Swirl") == 0.5 && ReferenceEquals(engineField.GetValue(window), movingEngine) && isAwake(),
            (sMid - sBefore) + " steps of the water with the rings at their fastest and the most swirl; steps of the surface to each then "
            + (taken ? "4" : "not 4") + ", and " + waveSteps() + " after Usual settings");

        // Still the water
        bool moved = !Pixels((BitmapSource)pond.Source).SequenceEqual(withMap);
        still();
        int[] stilled = Pixels((BitmapSource)pond.Source);
        int fRest = framesNow();
        Live(0.5, null);
        int unlike = 0;
        for (int i = 0; i < Math.Min(stilled.Length, withMap.Length); i++) if (stilled[i] != withMap[i]) unlike++;
        Check("Still the water: the picture is the calm one over the map again, the thread has ended, the window sleeps and draws nothing more",
            moved && stilled.SequenceEqual(withMap) && !isAwake() && makerField.GetValue(window) == null && !(bool)busyField.GetValue(window) && framesNow() == fRest,
            (moved ? "" : "the water had not moved; ") + unlike + " pixels unlike, awake " + isAwake() + ", thread " + (makerField.GetValue(window) == null ? "ended" : "still there")
            + ", " + (framesNow() - fRest) + " pictures drawn at rest, note: " + ((TextBlock)window.FindName("txtNote")).Text);

        // a pointer that rests on the water: Windows and WPF tell a window where the pointer is
        // at times when it has not moved, and that must not start the window drawing
        Call(window, "StickAt", new Point(2, 2));             // lifted out of the water
        Call(window, "StickAt", new Point(200, 200));         // and put down: nothing has moved yet
        int beforeRest = framesNow();
        for (int k = 0; k < 20; k++)
        {
            Call(window, "StickAt", new Point(200, 200));
            Pump();
        }
        Settle(window);
        Check("a pointer that rests on the water does not wake the window, however often it is told where the pointer is",
            !isAwake() && framesNow() == beforeRest, (framesNow() - beforeRest) + " frames drawn");
        Call(window, "StickAt", new Point(230, 215));
        Check("and when it then moves, the window wakes", isAwake());
        still();

        // the right button held down: the same stroke with the stick and then deep, each on still water
        Func<float> lowestNow = () =>
        {
            object en = engineField.GetValue(window), waves = en.GetType().GetProperty("Waves").GetValue(en);
            return ((float[])waves.GetType().GetField("H").GetValue(waves)).Min();
        };
        Func<string, float> strokeDepth = how =>
        {
            Call(window, how, new Point(2, 2));           // lifted
            foreach (double x in new[] { 150.0, 170.0, 190.0, 210.0, 230.0, 250.0 }) Call(window, how, new Point(x, 205));
            Call(window, how, new Point(2, 2));
            float seen = 0f;
            var lookFor = Stopwatch.StartNew();
            while (lookFor.Elapsed.TotalSeconds < 0.5) { Live(0.03, null); seen = Math.Min(seen, lowestNow()); }
            still();
            return seen;
        };
        float stickDepth = strokeDepth("StickAt"), deepDepth = strokeDepth("DeepAt");
        Check("the window has the deep stroke of the right button: the same stroke pushes the surface more than eight times as deep as the stick does",
            stickDepth < 0f && deepDepth < 8f * stickDepth,
            FormattableString.Invariant($"the stick down to {stickDepth:0.000}, the deep stroke to {deepDepth:0.000}"));
        string noteNow = ((TextBlock)window.FindName("txtNote")).Text;
        Check("the note under the water tells of the right button", noteNow.Contains("right button"), noteNow);

        // the other shape
        rounded.IsChecked = true;
        Settle(window);
        var boxBitmap = pond.Source as BitmapSource;
        Check("Rounded rectangle: the water fills the space, 500 by 420, and starts calm; the ornaments of the circle are gone",
            ornaments.Visibility == Visibility.Collapsed && pond.Width == 500 && pond.Height == 420 && boxBitmap != null && Math.Abs(boxBitmap.PixelWidth / (double)boxBitmap.PixelHeight - 500.0 / 420.0) < 0.01
            && Alpha(Pixels(boxBitmap)[0]) == 0 && Alpha(Pixels(boxBitmap)[boxBitmap.PixelWidth / 2]) == 255,
            "water " + pond.Width + " by " + pond.Height + ", picture " + (boxBitmap == null ? "none" : boxBitmap.PixelWidth + " by " + boxBitmap.PixelHeight)
            + ", Circle " + round.IsChecked + ", top middle " + (boxBitmap == null ? -1 : Alpha(Pixels(boxBitmap)[boxBitmap.PixelWidth / 2])));
        round.IsChecked = true;
        Settle(window);
        Check("Circle again: 399 across with its ornaments, and the water starts calm over the map",
            Math.Abs(pond.Width - 399) < 1e-6 && pond.Height == pond.Width && ornaments.Visibility == Visibility.Visible
            && Pixels((BitmapSource)pond.Source).SequenceEqual(withMap));

        // thirty with blur
        thirty.IsChecked = true;
        Check("30 with blur chosen: it is in force, and Automatic says nothing more of itself", way() == "Thirty" && (auto.Content as string) == "Automatic",
            way() + ", " + auto.Content);
        Call(window, "StoneAt", new Point(260, 170));
        Live(0.5, stirring);
        f0 = framesNow();
        s0 = stepsNow();
        lived = Live(1.5, stirring);
        f1 = framesNow();
        s1 = stepsNow();
        // (a window that is not on the screen is given about 32 turns a second, so up to 50 pictures in a second and a half)
        // (as above: two whole steps to a picture, or the water's true speed. Three steps to a picture,
        // the fault of the late second picture, is neither: 102 steps for 47 pictures in 1.51 s.)
        wholeSteps = Math.Abs((s1 - s0) - 2 * (f1 - f0)) <= 6;
        trueSpeed = Math.Abs((s1 - s0) - lived.wall / RippleEngine.StepSeconds) <= 5;
        Check("Thirty with blur: about thirty pictures a second, two steps of the water to each or else the water's true speed",
            f1 - f0 >= 36 && f1 - f0 <= 50 && (wholeSteps || trueSpeed),
            FormattableString.Invariant($"{f1 - f0} pictures and {s1 - s0} steps in {lived.wall:0.00} s: ")
            + (wholeSteps ? "2 to a picture" : trueSpeed ? "the water's true speed" : "neither"));
        still();
        Check("Thirty with blur, stilled: the last picture is the calm one, with no blur left in it, and the window sleeps",
            Pixels((BitmapSource)pond.Source).SequenceEqual(withMap) && !isAwake() && makerField.GetValue(window) == null);

        // 60 by hand, and Automatic on a computer that does not keep up
        sixty.IsChecked = true;
        bool bySixty = way() == "Sixty" && (auto.Content as string) == "Automatic";
        auto.IsChecked = true;
        bool autoSixty = way() == "Sixty" && (auto.Content as string) == "Automatic (now 60)";
        Call(window, "FoundSlow");
        bool autoThirty = way() == "Thirty" && (auto.Content as string) == "Automatic (now 30 with blur)";
        sixty.IsChecked = true;
        bool handAgain = way() == "Sixty" && (auto.Content as string) == "Automatic";
        auto.IsChecked = true;
        bool stays = way() == "Thirty" && (auto.Content as string) == "Automatic (now 30 with blur)";
        Check("Automatic, on a computer found not to keep up, goes to thirty with blur and says so; 60 can still be chosen by hand; Automatic chosen again stays at thirty",
            bySixty && autoSixty && autoThirty && handAgain && stays,
            "60 by hand " + bySixty + ", Automatic at first " + autoSixty + ", found slow " + autoThirty + ", 60 again " + handAgain + ", Automatic again " + stays);

        // a change of shape while the thread is at work
        Call(window, "StoneAt", new Point(260, 170));
        Live(0.5, stirring);
        f1 = framesNow();
        rounded.IsChecked = true;
        var shape = Stopwatch.StartNew();
        while ((pond.Width != 500 || isAwake()) && shape.Elapsed.TotalSeconds < 3.0) Live(0.05, null);
        var boxNow = pond.Source as BitmapSource;
        Check("A change of shape while pictures are being made is carried out when the picture in hand is done, and the water starts calm",
            pond.Width == 500 && pond.Height == 420 && boxNow != null && Math.Abs(boxNow.PixelWidth / (double)boxNow.PixelHeight - 500.0 / 420.0) < 0.01
            && !isAwake() && makerField.GetValue(window) == null && Alpha(Pixels(boxNow)[0]) == 0,
            "water " + pond.Width + " by " + pond.Height + ", awake " + isAwake());
        int[] boxCalm = Pixels(boxNow);
        int fBox = framesNow();
        Call(window, "StoneAt", new Point(250, 210));
        Live(0.6, null);
        Check("and in the new shape the pictures are made ahead as before",
            makerField.GetValue(window) != null && framesNow() - fBox >= 8 && !Pixels((BitmapSource)pond.Source).SequenceEqual(boxCalm),
            (framesNow() - fBox) + " pictures in 0.6 s");

        // the sounds; every player of the add-in is muted here (FindWindowType), so nothing is heard
        var cbRain = window.FindName("cbRain") as CheckBox;
        var cbNature = window.FindName("cbNature") as CheckBox;
        var cbSplash = window.FindName("cbSplash") as CheckBox;
        var slRain = window.FindName("slRain") as Slider;
        var slNature = window.FindName("slNature") as Slider;
        var slSplash = window.FindName("slSplash") as Slider;
        var txtSound = window.FindName("txtSound") as TextBlock;
        FieldInfo soundField = type.GetField("_sound", Any);
        bool soundThere = cbRain != null && cbNature != null && cbSplash != null && slRain != null && slNature != null && slSplash != null
            && txtSound != null && soundField != null;
        // the water's rain, as the window's own copy of the water has it
        Func<object> waterNow = () => engineField.GetValue(window);
        Func<double> rainNow = () => (double)waterNow().GetType().GetProperty("Rain").GetValue(waterNow());
        Func<long> dropsNow = () => (long)waterNow().GetType().GetProperty("RainDrops").GetValue(waterNow());
        Check("in the sidebar are three boxes for sound, rain, nature sounds and the splash of a stone, each with a slider for its loudness; no box is checked, nothing of sound has been made, and no rain falls on the water",
            soundThere && cbRain.IsChecked == false && cbNature.IsChecked == false && cbSplash.IsChecked == false
            && slRain.Value == 0.7 && slNature.Value == 0.7 && slSplash.Value == 0.7
            && soundField.GetValue(window) == null && txtSound.Text.Contains("National Park Service") && txtSound.Text.Contains("vibe_crc")
            && rainNow() == 0.0 && dropsNow() == 0,
            soundThere ? "\"" + cbRain.Content + "\", \"" + cbNature.Content + "\" and \"" + cbSplash.Content + "\"; under them: \"" + txtSound.Text + "\"" : "MISSING");
        object soundPlayer = null;
        Func<string, object> ofSound = name => soundPlayer.GetType().GetProperty(name, Any).GetValue(soundPlayer);
        if (soundThere && _addInMuted)
        {
            slRain.Value = 0.4;
            cbRain.IsChecked = true;
            soundPlayer = soundField.GetValue(window);
            Func<object> rainVoice = () => ((System.Collections.IEnumerable)ofSound("Voices")).Cast<object>()
                .FirstOrDefault(v => (bool)v.GetType().GetField("Rain").GetValue(v));
            Func<object, MediaPlayer> playerOf = v => v == null ? null : (MediaPlayer)v.GetType().GetField("Player").GetValue(v);
            var waited = Stopwatch.StartNew();
            while (soundPlayer != null && waited.Elapsed.TotalSeconds < 6.0
                && !(playerOf(rainVoice()) is MediaPlayer mp && mp.Position.TotalSeconds > 0.25)) Live(0.1, null);
            MediaPlayer rainPlayer = soundPlayer == null ? null : playerOf(rainVoice());
            bool rainGoes = rainPlayer != null && rainPlayer.Position.TotalSeconds > 0.25 && rainPlayer.IsMuted
                && (bool)ofSound("RainOn") && !(bool)ofSound("NatureOn") && Math.Abs(rainPlayer.Volume - 0.16) < 1e-9;
            slRain.Value = 1.0;
            bool louder = rainPlayer != null && rainPlayer.Volume == 1.0;
            cbRain.IsChecked = false;
            bool off = soundPlayer != null && !(bool)ofSound("RainOn");
            cbRain.IsChecked = true;
            cbNature.IsChecked = true;
            slNature.Value = 0.3;
            bool both = soundPlayer != null && (bool)ofSound("RainOn") && (bool)ofSound("NatureOn") && (double)ofSound("NatureVolume") == 0.3
                && ReferenceEquals(soundField.GetValue(window), soundPlayer) && ofSound("Trouble") == null;
            Check("The box for the rain makes the player and plays the recording of the rain from the add-in's own folder (muted in this test), its slider sets how loud, the box switches it off again, and both sounds can be on together",
                rainGoes && louder && off && both, "the rain plays, muted, at the slider's loudness " + rainGoes + "; louder " + louder + "; off " + off + "; both " + both
                + (soundPlayer == null ? "" : "; trouble: " + (ofSound("Trouble") ?? "none")));

            // rain on the water: here the box of the rain is checked and its slider is at the right end
            round.IsChecked = true;                         // the circle, for what follows
            Live(0.5, null);
            bool heavy = Math.Abs(rainNow() - RippleEngine.RainMost) < 1e-6;
            long d0 = dropsNow();
            Live(1.5, null);
            bool falls = dropsNow() > d0 && isAwake();
            slRain.Value = 0.5;
            bool lighter = Math.Abs(rainNow() - RippleEngine.RainMost / 2) < 1e-6;
            object circleWater = waterNow();
            rounded.IsChecked = true;                       // another shape is other water
            Live(0.6, null);
            bool otherWater = !ReferenceEquals(circleWater, waterNow()) && Math.Abs(rainNow() - RippleEngine.RainMost / 2) < 1e-6;
            long d1 = dropsNow();
            Live(1.5, null);
            otherWater = otherWater && dropsNow() > d1;
            round.IsChecked = true;
            Live(0.6, null);
            cbRain.IsChecked = false;
            bool dryNow = rainNow() == 0.0;
            slRain.Value = 1.0;                             // the slider alone brings no rain
            bool sliderAlone = rainNow() == 0.0 && (double)ofSound("RainVolume") == 1.0;
            cbRain.IsChecked = true;
            Check("While the box of the rain is checked drops of rain fall on the water, the more the louder the rain is set, and the window does not sleep; a new shape of the water is rained on as the old one was; with the box unchecked no drop falls, wherever the slider stands",
                heavy && falls && lighter && otherWater && dryNow && sliderAlone && Math.Abs(rainNow() - RippleEngine.RainMost) < 1e-6,
                "the most with the slider at its right end " + heavy + "; drops fall and the window is awake " + falls + "; half as many half way " + lighter
                + "; in the other shape " + otherWater + "; unchecked " + dryNow + "; the slider alone " + sliderAlone);

            // the splash: a click on the water is heard as a splash while its box is checked
            Func<int> heardNow = () => (int)ofSound("SplashesHeard");
            Func<List<object>> splashes = () => ((System.Collections.IEnumerable)ofSound("Splashes")).Cast<object>().ToList();
            Func<object, string, object> of = (v, name) => v.GetType().GetField(name).GetValue(v);
            Call(window, "StoneAt", new Point(250, 210));           // the box unchecked: a stone, and no splash
            bool silentStone = heardNow() == 0 && splashes().Count == 0 && !(bool)ofSound("SplashOn");
            slSplash.Value = 0.5;
            cbSplash.IsChecked = true;
            var opening = Stopwatch.StartNew();
            while (opening.Elapsed.TotalSeconds < 8.0 && !(splashes().Count > 0 && splashes().All(v => (bool)of(v, "Opened")))) Live(0.1, null);
            bool tenOpen = splashes().Count == 10 && splashes().All(v => (bool)of(v, "Opened") && !(bool)of(v, "Playing"));
            Call(window, "StoneAt", new Point(250, 210));
            List<object> sounding = splashes().Where(v => (bool)of(v, "Playing")).ToList();
            bool splashHeard = heardNow() == 1 && sounding.Count == 1 && of(sounding[0], "Player") is MediaPlayer sp && sp.IsMuted
                && Math.Abs(sp.Volume - 0.25) < 1e-9;
            Call(window, "StoneAt", new Point(1, 1));               // on the bank: no stone, and no splash
            bool bankSilent = heardNow() == 1;
            cbSplash.IsChecked = false;
            Call(window, "StoneAt", new Point(250, 210));
            bool uncheckedSilent = heardNow() == 1 && splashes().All(v => !(bool)of(v, "Playing"));
            cbSplash.IsChecked = true;
            Check("The box of the splash: with it checked a click on the water is heard as one splash, from the add-in's own folder (muted in this test) and as loud as its slider says; a click on the bank, or with the box unchecked, is silent",
                silentStone && tenOpen && splashHeard && bankSilent && uncheckedSilent && ofSound("Trouble") == null,
                "silent before " + silentStone + "; ten recordings opened " + tenOpen + "; a click is one splash " + splashHeard + "; the bank " + bankSilent
                + "; unchecked " + uncheckedSilent + "; trouble: " + (ofSound("Trouble") ?? "none"));
        }
        else if (soundThere) Note("the add-in's sound could not be muted, so no box for sound is checked here");

        // closed while the thread is at work
        sliders[0].Value = 0.8;
        sliders[1].Value = 0.3;
        bool atWork = makerField.GetValue(window) != null;
        window.Close();
        Live(0.6, null);
        if (soundPlayer != null)
            Check("Closed with all three sounds on: the sound stops with the window",
                (bool)ofSound("Disposed") && !(bool)ofSound("RainOn") && !(bool)ofSound("NatureOn") && !(bool)ofSound("SplashOn"));
        Check("Closed while pictures were being made: the thread ends", atWork && makerField.GetValue(window) == null,
            atWork ? "" : "the thread was not at work when the window was closed");

        // the sliders are kept, in the folder of this test
        string file = Path.Combine(_settingsFolder ?? "", "ripples_settings.json");
        var second = (Window)Activator.CreateInstance(type, true);
        var secondBody = (FrameworkElement)second.FindName("sideBody");
        bool silentAgain = soundPlayer == null
            || (((CheckBox)second.FindName("cbRain")).IsChecked == false && ((CheckBox)second.FindName("cbNature")).IsChecked == false
                && ((CheckBox)second.FindName("cbSplash")).IsChecked == false
                && soundField.GetValue(second) == null && ((Slider)second.FindName("slRain")).Value == 1.0 && ((Slider)second.FindName("slNature")).Value == 0.3
                && ((Slider)second.FindName("slSplash")).Value == 0.5
                // a window that has not been shown has no water yet; if it has, no rain falls on it
                && (engineField.GetValue(second) is object water2 ? (double)water2.GetType().GetProperty("Rain").GetValue(water2) : 0.0) == 0.0);
        Check("Opened again after it was closed with all three sounds on: no box is checked, nothing of sound is made and no rain falls, so the window never begins a sound by itself; how loud each was is remembered",
            silentAgain);
        bool cameBack = ((Slider)second.FindName("slSpeed")).Value == 0.8 && ((Slider)second.FindName("slLife")).Value == 0.3
            && ((Slider)second.FindName("slMap")).Value == 0.5 && secondBody.Visibility == Visibility.Collapsed
            && ((RadioButton)second.FindName("rbAuto")).IsChecked == true && ((RadioButton)second.FindName("rbCircle")).IsChecked == true;
        // the arrow, in a window that is not on the screen: the settings open, and nothing is made wider
        ((Button)second.FindName("btnSide")).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        bool opened = secondBody.Visibility == Visibility.Visible && ((StackPanel)second.FindName("sideLink")).Orientation == Orientation.Horizontal;
        ((RadioButton)second.FindName("rbThirty")).IsChecked = true;
        second.Close();
        var third = (Window)Activator.CreateInstance(type, true);
        bool asLeft = ((FrameworkElement)third.FindName("sideBody")).Visibility == Visibility.Visible && ((Slider)third.FindName("slSpeed")).Value == 0.8
            && ((RadioButton)third.FindName("rbAuto")).IsChecked == true;
        ((Button)third.FindName("btnSide")).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        bool closedAgain = ((FrameworkElement)third.FindName("sideBody")).Visibility == Visibility.Collapsed
            && ((StackPanel)third.FindName("sideLink")).Orientation == Orientation.Vertical;
        ((Button)third.FindName("btnUsual")).RaiseEvent(new RoutedEventArgs(System.Windows.Controls.Primitives.ButtonBase.ClickEvent));
        third.Close();
        Check("The sliders are kept when the window is closed and are there when it is next opened, and so is whether the settings were open; the pictures a second are not kept: the window opens on Automatic each time",
            _settingsFolder != null && File.Exists(file) && cameBack && opened && asLeft && closedAgain,
            "sliders back " + cameBack + ", the arrow opens " + opened + ", open as left and still Automatic " + asLeft + ", the arrow closes " + closedAgain
            + ", file in the test's own folder " + File.Exists(file));
    }

    /// <summary>
    /// The settings sidebar in a window that is on the screen: the arrow
    /// makes the window wider and narrower, and for that the window has to
    /// be shown. It is on the screen for about five seconds, away from the
    /// pointer, and does not take the keyboard. With a folder for pictures,
    /// pictures of the whole window are written there to be looked at.
    /// </summary>
    private static void Side()
    {
        Type type = WindowType();
        if (type == null) return;
        var window = (Window)Activator.CreateInstance(type, true);
        var sideBody = window.FindName("sideBody") as ScrollViewer;
        var host = window.FindName("host") as FrameworkElement;
        var pond = window.FindName("pond") as Image;
        if (sideBody == null || host == null || pond == null)
        {
            Note("the built window has no settings sidebar, so it is not opened and closed here");
            window.Close();
            return;
        }
        window.ShowActivated = false;
        window.WindowStartupLocation = WindowStartupLocation.Manual;
        window.Width = 640;
        window.Height = 816;
        GetCursorPos(out long at);
        bool pointerLeft = (int)(at & 0xFFFFFFFF) < SystemParameters.PrimaryScreenWidth / 2;
        window.Left = pointerLeft ? SystemParameters.PrimaryScreenWidth - 700 : 330;       // away from the pointer, with room on its left to grow into
        window.Top = 40;
        window.Show();
        Live(0.8, null);
        int[] map = Map(600, 600);
        BitmapSource picture = BitmapSource.Create(600, 600, 96, 96, PixelFormats.Bgra32, null, map, 600 * 4);
        picture.Freeze();
        Call(window, "UsePicture", picture);

        FieldInfo engineField = type.GetField("_engine", Any), awakeField = type.GetField("_awake", Any);
        Func<int> stepsNow = () => { object en = engineField.GetValue(window); return (int)en.GetType().GetProperty("Steps").GetValue(en); };
        var path = Stopwatch.StartNew();
        Action stirring = () =>
        {
            double t = path.Elapsed.TotalSeconds, half = pond.Width / 2.0;
            Call(window, "StickAt", new Point(half + 0.55 * half * Math.Cos(t * 3.0), half + 0.55 * half * Math.Sin(t * 3.0)));
        };
        void Shot(string name)
        {
            if (_pictures == null) return;
            var root = (FrameworkElement)window.Content;
            int w = (int)Math.Ceiling(root.ActualWidth), h = (int)Math.Ceiling(root.ActualHeight);
            var target = new RenderTargetBitmap(w, h, 96, 96, PixelFormats.Pbgra32);
            target.Render(root);
            var px = new int[w * h];
            target.CopyPixels(px, w * 4, 0);
            Save(name, px, w, h);
        }

        double hostWide = host.ActualWidth, hostHigh = host.ActualHeight, wide = window.ActualWidth, left = window.Left;
        bool covered = ScreenSaverRunning();        // then the pace of the water cannot be judged (see ScreenSaverRunning)
        Point pondAt = pond.PointToScreen(new Point(0, 0));
        Call(window, "StoneAt", new Point(pond.Width * 0.4, pond.Height * 0.45));
        Live(0.5, stirring);
        Shot("window_closed");
        object engine = engineField.GetValue(window);
        int s0 = stepsNow();

        // The question mark: under the water, at its right edge, clear of the note, and inside the window.
        var btnHelp = window.FindName("btnHelp") as Button;
        var txtNote = window.FindName("txtNote") as TextBlock;
        string helpAt = "";
        Func<bool> helpSeen = () =>
        {
            if (btnHelp == null || txtNote == null || !btnHelp.IsVisible || btnHelp.ActualWidth < 20 || btnHelp.ActualHeight < 20) return false;
            Rect mark = btnHelp.TransformToAncestor(window).TransformBounds(new Rect(0, 0, btnHelp.ActualWidth, btnHelp.ActualHeight));
            Rect note = txtNote.TransformToAncestor(window).TransformBounds(new Rect(0, 0, txtNote.ActualWidth, txtNote.ActualHeight));
            Rect water = host.TransformToAncestor(window).TransformBounds(new Rect(0, 0, host.ActualWidth, host.ActualHeight));
            helpAt += FormattableString.Invariant($" [{mark.Width:0} by {mark.Height:0} at {mark.Left:0}, {mark.Top:0}; the water ends at {water.Right:0}, {water.Bottom:0}; the note ends at {note.Right:0}]");
            return mark.Top >= water.Bottom - 0.5 && Math.Abs(mark.Right - water.Right) < 1.5 && !mark.IntersectsWith(note)
                && mark.Bottom <= window.ActualHeight && mark.Right <= window.ActualWidth;
        };
        bool helpClosed = helpSeen();

        Call(window, "SetSide", true, true);
        Live(0.8, stirring);
        bool helpOpen = helpSeen();
        FieldInfo helpPage = type.GetField("HelpPage", Any);
        Check("The question mark opens the tool's page on the help site: it is under the water at its right, clear of the note, with the settings closed and with them open, and its page is take-a-break/ripples.html (it is not clicked here: that would open a browser)",
            helpClosed && helpOpen && btnHelp != null && (btnHelp.ToolTip as string) == "Open the online help page for this tool"
            && helpPage != null && (helpPage.GetRawConstantValue() as string) == "take-a-break/ripples.html" && type.GetMethod("OnHelp", Any) != null,
            "closed " + helpClosed + ", open " + helpOpen + helpAt + "; the page: " + (helpPage == null ? "NONE" : helpPage.GetRawConstantValue()));
        double grew = window.ActualWidth - wide;
        Point pondNow = pond.PointToScreen(new Point(0, 0));
        int s1 = stepsNow();
        bool open = sideBody.Visibility == Visibility.Visible && sideBody.ActualWidth > 200;
        bool room = Math.Abs(host.ActualWidth - hostWide) < 1.0 && Math.Abs(host.ActualHeight - hostHigh) < 1.0 && grew > 200
            && Math.Abs((left - window.Left) - grew) < 1.5 && Math.Abs(pondNow.X - pondAt.X) <= 2.0 && Math.Abs(pondNow.Y - pondAt.Y) <= 2.0;
        covered = covered || ScreenSaverRunning();
        bool goesOn = ReferenceEquals(engineField.GetValue(window), engine) && (bool)awakeField.GetValue(window) && (covered ? s1 > s0 : s1 - s0 >= 30);
        Check("The arrow opens the settings: the window grows to the left by their width, and the water keeps its size, its place on the screen and its motion",
            open && room && goesOn,
            FormattableString.Invariant($"the window {wide:0} then {window.ActualWidth:0} wide; the space of the water {hostWide:0.0} then {host.ActualWidth:0.0}; the water moved {pondNow.X - pondAt.X:0.0} across the screen; {s1 - s0} steps of the water meanwhile"));
        Check("at the size the window first opens with, all the settings are seen without scrolling",
            sideBody.ExtentHeight <= sideBody.ViewportHeight + 0.5,
            FormattableString.Invariant($"the settings are {sideBody.ExtentHeight:0} high in a space of {sideBody.ViewportHeight:0}"));
        Shot("window_open");

        Call(window, "SetSide", false, true);
        Live(0.8, stirring);
        int s2 = stepsNow();
        covered = covered || ScreenSaverRunning();
        Check("The arrow closes them again: the window is as wide as it was and where it was, and the water has gone on all the while",
            sideBody.Visibility == Visibility.Collapsed && Math.Abs(window.ActualWidth - wide) < 1.5 && Math.Abs(window.Left - left) < 1.5
            && Math.Abs(host.ActualWidth - hostWide) < 1.0 && ReferenceEquals(engineField.GetValue(window), engine) && (bool)awakeField.GetValue(window)
            && (covered ? s2 > s1 : s2 - s1 >= 30),
            FormattableString.Invariant($"the window {window.ActualWidth:0} wide; {s2 - s1} steps of the water meanwhile"));
        if (covered)
            Note("a screen saver was covering the screen while the window was shown, and Windows lets a covered window draw only about nine times a second: "
                + "that the water keeps its PACE while the settings open and close (at least 30 steps in 0.8 s) could not be judged here; it made "
                + (s1 - s0) + " and " + (s2 - s1) + " steps. Run the test again with the screen in use.");

        if (_pictures != null)
        {
            // the other shape, to be looked at
            Call(window, "SetSide", true, true);
            ((RadioButton)window.FindName("rbRounded")).IsChecked = true;
            Live(0.3, null);
            Call(window, "StoneAt", new Point(pond.Width * 0.4, pond.Height * 0.45));
            path.Restart();
            Live(0.7, () =>
            {
                double t = path.Elapsed.TotalSeconds;
                Call(window, "StickAt", new Point(pond.Width * (0.5 + 0.3 * Math.Cos(t * 3.0)), pond.Height * (0.5 + 0.3 * Math.Sin(t * 3.0))));
            });
            Shot("window_open_rounded");
        }
        window.Close();
        Live(0.3, null);
    }
}
