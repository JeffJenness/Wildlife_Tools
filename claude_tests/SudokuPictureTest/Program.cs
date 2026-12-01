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

// The Sudoku window's Copy Image and Print buttons (Jeff, 30 November 2026),
// from the BUILT add-in DLL, outside ArcGIS Pro. The real window is made (it
// is never shown), entries and candidate notes are put in it, and then:
//   - the picture that Copy Image makes is drawn and compared with the board
//     the window itself draws;
//   - the page that Print makes is drawn for three paper sizes, and written
//     as an XPS document (the form in which Windows sends a page to a
//     printer) to see that the digits go as letters, with their fonts;
//   - the Copy Image button is pressed, with a stand-in for the clipboard,
//     and its word is watched;
//   - the two rows of controls are measured at the window's least width in
//     each skin.
// The print box of Windows is not opened, nothing is sent to a printer, and
// the clipboard and the saved Sudoku settings are not touched.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/SudokuPictureTest [-- <folder for the pictures>]

using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.IO.Packaging;
using System.Linq;
using System.Reflection;
using System.Runtime.Loader;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Windows.Xps;
using System.Windows.Xps.Packaging;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const BindingFlags Any = BindingFlags.Instance | BindingFlags.Static
        | BindingFlags.Public | BindingFlags.NonPublic;
    private static int _passed, _failed;
    private static Assembly _asm;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length > 0 ? "  [" + detail + "]" : ""));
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

    private static Type T(string name) => _asm.GetType("WildlifeTools.Sudoku." + name, true);
    private static object Field(object o, string name) => o.GetType().GetField(name, Any).GetValue(o);
    private static object Call(object o, string method, params object[] a) => o.GetType().GetMethod(method, Any).Invoke(o, a);
    private static object Static(Type t, string method, params object[] a) => t.GetMethod(method, Any).Invoke(null, a);

    private static void Pump(int milliseconds)
    {
        var frame = new DispatcherFrame();
        var timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(milliseconds) };
        timer.Tick += (s, e) => { timer.Stop(); frame.Continue = false; };
        timer.Start();
        Dispatcher.PushFrame(frame);
    }

    // ---- pictures as numbers -------------------------------------------------------------------
    private sealed class Pixels
    {
        public int W, H;
        public byte[] B;                 // blue, green, red, alpha
        public Color At(int x, int y) => Color.FromRgb(B[(y * W + x) * 4 + 2], B[(y * W + x) * 4 + 1], B[(y * W + x) * 4]);
    }

    private static Pixels Read(BitmapSource source)
    {
        var bgra = new FormatConvertedBitmap(source, PixelFormats.Bgra32, null, 0);
        var p = new Pixels { W = bgra.PixelWidth, H = bgra.PixelHeight };
        p.B = new byte[p.W * p.H * 4];
        bgra.CopyPixels(p.B, p.W * 4, 0);
        return p;
    }

    /// <summary>A drawing of an element as it is laid out, on white, at 96 to the inch.</summary>
    private static BitmapSource Draw(FrameworkElement element, double width, double height)
    {
        var visual = new DrawingVisual();
        using (DrawingContext dc = visual.RenderOpen())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, width, height));
            dc.DrawRectangle(new VisualBrush(element)
                {
                    ViewboxUnits = BrushMappingMode.Absolute, Viewbox = new Rect(0, 0, width, height),
                    Stretch = Stretch.None, AlignmentX = AlignmentX.Left, AlignmentY = AlignmentY.Top,
                },
                null, new Rect(0, 0, width, height));
        }
        var bmp = new RenderTargetBitmap((int)Math.Ceiling(width), (int)Math.Ceiling(height), 96, 96, PixelFormats.Pbgra32);
        bmp.Render(visual);
        return bmp;
    }

    /// <summary>A drawing of a laid-out page as a printer gets it: the visual in its own
    /// coordinates (where the page's corner is 0, 0), on white, at 96 to the inch.</summary>
    private static BitmapSource DrawPage(Visual sheet, double width, double height)
    {
        var ink = new RenderTargetBitmap((int)Math.Ceiling(width), (int)Math.Ceiling(height), 96, 96, PixelFormats.Pbgra32);
        ink.Render(sheet);
        var visual = new DrawingVisual();
        using (DrawingContext dc = visual.RenderOpen())
        {
            dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, ink.PixelWidth, ink.PixelHeight));
            dc.DrawImage(ink, new Rect(0, 0, ink.PixelWidth, ink.PixelHeight));
        }
        var bmp = new RenderTargetBitmap(ink.PixelWidth, ink.PixelHeight, 96, 96, PixelFormats.Pbgra32);
        bmp.Render(visual);
        return bmp;
    }

    private static void Save(BitmapSource bmp, string folder, string name)
    {
        if (folder == null) return;
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(bmp));
        using (var f = File.Create(Path.Combine(folder, name))) enc.Save(f);
    }

    private static int Near(Color a, Color b) =>
        Math.Max(Math.Abs(a.R - b.R), Math.Max(Math.Abs(a.G - b.G), Math.Abs(a.B - b.B)));

    /// <summary>How many pixels of the rectangle are within `within` of the color.</summary>
    private static int Count(Pixels p, Rect r, Color c, int within)
    {
        int n = 0;
        for (int y = Math.Max(0, (int)r.Top); y < Math.Min(p.H, (int)r.Bottom); y++)
            for (int x = Math.Max(0, (int)r.Left); x < Math.Min(p.W, (int)r.Right); x++)
                if (Near(p.At(x, y), c) <= within) n++;
        return n;
    }

    private static Rect BoundsIn(FrameworkElement child, Visual ancestor) =>
        child.TransformToAncestor(ancestor).TransformBounds(new Rect(0, 0, child.ActualWidth, child.ActualHeight));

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

        Type picture = T("SudokuPicture");
        var win = (Window)Activator.CreateInstance(T("SudokuWindow"));
        // The window's content is laid out in a host of its own, with the window's resources (the
        // skin's brushes and fonts live there): left in the window, which is never shown, its layout
        // is the window's to redo at a size of its own choosing.
        var content = (FrameworkElement)win.Content;
        win.Content = null;
        var host = new Border { Child = content, Resources = win.Resources };
        void Lay(double w, double h)
        {
            host.Width = w;
            host.Height = h;
            host.Measure(new Size(w, h));
            host.Arrange(new Rect(0, 0, w, h));
            host.UpdateLayout();
        }
        // ArcGIS Pro's frame around a window's content, read off Jeff's pictures of this window: a
        // line at each side, and the title bar
        const double FrameWide = 2, FrameTall = 34;

        // ---- a puzzle part way through -----------------------------------------------------------
        var solution = (int[,])Field(win, "_solution");
        var given = (bool[,])Field(win, "_given");
        var notes = (bool[,,])Field(win, "_notes");
        var noteText = (TextBlock[,,])Field(win, "_noteT");
        var open = new List<(int r, int c)>();
        for (int r = 0; r < 9; r++)
            for (int c = 0; c < 9; c++)
                if (!given[r, c]) open.Add((r, c));
        void Enter(int at, int digit)
        {
            Call(win, "Select", open[at].r, open[at].c);
            Call(win, "EnterDigit", digit);
        }
        int Right(int at) => solution[open[at].r, open[at].c];
        int Wrong(int at) => Right(at) % 9 + 1;
        Enter(0, Right(0)); Enter(1, Right(1)); Enter(2, Wrong(2)); Enter(3, Wrong(3));
        Call(win, "OnCheck", null, null);                    // two entries marked correct, two incorrect
        Enter(4, Right(4));                                  // entered after the check: plain entry ink
        var noted = new[] { open[6], open[7], open[open.Count - 1] };
        var marks = new[] { new[] { 1, 5, 9 }, new[] { 2, 3 }, new[] { 4, 6, 7, 8 } };
        for (int i = 0; i < noted.Length; i++)
            foreach (int d in marks[i])
            {
                notes[noted[i].r, noted[i].c, d - 1] = true;               // what the right-click menu does
                noteText[noted[i].r, noted[i].c, d - 1].Text = d.ToString();
            }
        var selected = open[5];
        Call(win, "Select", selected.r, selected.c);

        // ---- the buttons ------------------------------------------------------------------------
        var copyButton = (Button)win.FindName("CopyButton");
        var printButton = (Button)win.FindName("PrintButton");
        var copyLabel = (TextBlock)win.FindName("CopyLabel");
        Check("the window has a Copy Image button and a Print button, each with a tip that says entries and notes are kept",
            copyButton != null && printButton != null && copyLabel?.Text == "Copy Image" && (printButton.Content as string) == "Print"
            && ((string)copyButton.ToolTip).Contains("entries and notes") && ((string)printButton.ToolTip).Contains("entries and notes"));
        if (copyButton == null || printButton == null) return;

        // ---- the fit of the two rows of controls, each skin, the window's usual and least width ----
        var skins = ((Array)T("SudokuWindow").GetField("Skins", Any).GetValue(null)).Cast<object>()
            .Select(t => ((string)t.GetType().GetField("Item1").GetValue(t), t.GetType().GetField("Item2").GetValue(t))).ToList();
        var rows = (Grid)((DockPanel)((FrameworkElement)win.FindName("DifficultyBox")).Parent).Parent;
        foreach (var (skinName, skin) in skins)
        {
            Call(win, "ApplySkin", skin);
            foreach (var (w, h, which) in new[] { (win.Width - FrameWide, win.Height - FrameTall, "as it opens"),
                                                  (win.MinWidth - FrameWide, win.MinHeight - FrameTall, "at its least size") })
            {
                Lay(w, h);
                var cramped = new List<string>();
                double needs = 0;
                var status = (TextBlock)win.FindName("StatusText");
                Rect statusBox = BoundsIn(status, content);
                if (statusBox.Right > w + 0.5 || statusBox.Bottom > h + 0.5) cramped.Add("the line under the board is cut off");
                Rect boardBox = BoundsIn((FrameworkElement)win.FindName("BoardHost"), content);
                if (boardBox.Left < 0 || boardBox.Right > w + 0.5 || boardBox.Bottom > statusBox.Top + 0.5 || boardBox.Width < 200)
                    cramped.Add("the board is cut off or too small (" + boardBox.Width.ToString("0") + " wide)");
                foreach (DockPanel row in rows.Children.OfType<DockPanel>())
                {
                    var boxes = new List<Rect>();
                    // the room the row asks for, and the room the window gives it (the row can be
                    // laid out wider than the window and cut off at the window's edge)
                    Rect rowBox = BoundsIn(row, content);
                    double roomForRow = w - 2 * rowBox.Left;
                    needs = Math.Max(needs, row.DesiredSize.Width);
                    foreach (FrameworkElement child in row.Children.OfType<FrameworkElement>())
                    {
                        Rect b = BoundsIn(child, row);
                        string label = child is Button btn ? (btn.Content as string ?? (ReferenceEquals(btn, copyButton) ? "Copy Image" : "?"))
                            : child is TextBlock tb ? tb.Text : child.GetType().Name;
                        if (child.ActualWidth + 0.5 < child.DesiredSize.Width - child.Margin.Left - child.Margin.Right
                            || b.Left < -0.5 || b.Right > roomForRow + 0.5)
                            cramped.Add(label + " is cut off");
                        if (boxes.Any(o => o.IntersectsWith(Rect.Inflate(b, -0.5, -0.5))))
                            cramped.Add(label + " overlaps its neighbour");
                        boxes.Add(b);
                    }
                }
                double room = w - 2 * BoundsIn(rows, content).Left;
                Check(skinName + ", " + which + " (" + (w + FrameWide) + " wide): the board, the line under it and every control of the two rows are whole and clear of the others",
                    cramped.Count == 0, "the rows need " + needs.ToString("0.#") + " of " + room.ToString("0.#")
                    + (cramped.Count > 0 ? "; " + string.Join("; ", cramped) : ""));
                Save(Draw(content, w, h), outDir, "window_" + skinName.Replace(' ', '_') + (which.StartsWith("as") ? "" : "_least") + ".png");
            }
        }

        // ---- the snapshot of the puzzle ---------------------------------------------------------
        object snap = Call(win, "Snapshot");
        var sEntry = (int[,])Field(snap, "Entry");
        var sGiven = (bool[,])Field(snap, "Given");
        var sNotes = (bool[,,])Field(snap, "Notes");
        var sInk = (Array)Field(snap, "Ink");
        string InkAt(int at) => sInk.GetValue(open[at].r, open[at].c).ToString();
        bool sameGivens = true, sameNotes = true;
        int entries = 0;
        for (int r = 0; r < 9; r++)
            for (int c = 0; c < 9; c++)
            {
                sameGivens &= sGiven[r, c] == given[r, c] && (!given[r, c] || (sEntry[r, c] == solution[r, c] && sInk.GetValue(r, c).ToString() == "Given"));
                if (!given[r, c] && sEntry[r, c] != 0) entries++;
                for (int d = 0; d < 9; d++) sameNotes &= sNotes[r, c, d] == notes[r, c, d];
            }
        Check("the puzzle as it stands: the given digits, five entries, and the ink of each (two correct, two incorrect, one not checked)",
            sameGivens && entries == 5 && InkAt(0) == "Correct" && InkAt(1) == "Correct" && InkAt(2) == "Wrong" && InkAt(3) == "Wrong" && InkAt(4) == "Entry"
            && sEntry[open[2].r, open[2].c] == Wrong(2),
            entries + " entries; inks " + string.Join(", ", Enumerable.Range(0, 5).Select(InkAt)));
        Check("and its nine candidate notes, in three cells", sameNotes && sNotes.Cast<bool>().Count(b => b) == 9);

        // ---- the copied picture, in each skin -------------------------------------------------------
        double side = (double)picture.GetField("PictureSide", Any).GetValue(null);
        const double Cell = 44, Frame = 4;
        Rect CellBox(int r, int c, double scale = 1) =>
            new Rect((Frame + c * Cell) * scale, (Frame + r * Cell) * scale, Cell * scale, Cell * scale);
        Lay(win.Width - FrameWide, win.Height - FrameTall);
        var liveBoard = (FrameworkElement)((FrameworkElement)win.FindName("BoardHost")).Parent;
        foreach (var (skinName, skin) in skins)
        {
            Call(win, "ApplySkin", skin);
            content.UpdateLayout();
            Color FieldColor(string f) => (Color)skin.GetType().GetField(f).GetValue(skin);
            var bmp = (BitmapSource)Static(picture, "Bitmap", snap, skin, 2.0);
            Save(bmp, outDir, "copied_" + skinName.Replace(' ', '_') + ".png");
            Pixels two = Read(bmp);
            Check(skinName + ": the copied picture is the board alone, 808 pixels square, marked 192 to the inch, with no transparent part",
                side == 404 && bmp.PixelWidth == 808 && bmp.PixelHeight == 808 && Math.Abs(bmp.DpiX - 192) < 0.01 && bmp.Format == PixelFormats.Bgr24
                && Near(two.At(2, 2), FieldColor("BoardFrame")) <= 2 && Near(two.At(805, 805), FieldColor("BoardFrame")) <= 2,
                bmp.PixelWidth + " x " + bmp.PixelHeight + ", " + bmp.DpiX + " dpi, " + bmp.Format);

            // beside the board as the window draws it: the same but for the selection
            Pixels shown = Read(Draw(liveBoard, side, side));
            Pixels made = Read((BitmapSource)Static(picture, "Bitmap", snap, skin, 1.0));
            int differ = 0, looked = 0;
            for (int r = 0; r < 9; r++)
                for (int c = 0; c < 9; c++)
                {
                    if (r == selected.r || c == selected.c) continue;       // tinted in the window
                    Rect box = CellBox(r, c);
                    for (int y = (int)box.Top; y < (int)box.Bottom; y++)
                        for (int x = (int)box.Left; x < (int)box.Right; x++)
                        {
                            looked++;
                            if (Near(shown.At(x, y), made.At(x, y)) > 40) differ++;
                        }
                }
            Check(skinName + ": cell for cell it is the board the window draws (outside the selected row and column)",
                differ <= looked / 500, differ + " of " + looked + " pixels differ");

            // the selection is not in the picture; the window shows it
            Rect sel = Rect.Inflate(CellBox(selected.r, selected.c), -6, -6);
            int selShown = Count(shown, sel, FieldColor("CellSelected"), 6), selMade = Count(made, sel, FieldColor("CellSelected"), 6);
            int baseMade = Count(made, sel, FieldColor("CellBase"), 6);
            Check(skinName + ": the highlighted cell of the window is an ordinary cell in the picture",
                selShown > 900 && selMade == 0 && baseMade > 900, "window " + selShown + ", picture " + selMade + " highlighted, " + baseMade + " plain");

            // the notes and the inks are in it
            int noteInk = noted.Sum(n => Count(two, CellBox(n.r, n.c, 2), FieldColor("InkNote"), 60));
            int blankInk = Count(two, CellBox(open[8].r, open[8].c, 2), FieldColor("InkNote"), 60);
            int correctInk = Count(two, CellBox(open[0].r, open[0].c, 2), FieldColor("InkCorrect"), 50);
            int wrongInk = Count(two, CellBox(open[2].r, open[2].c, 2), FieldColor("InkWrong"), 50);
            Check(skinName + ": the candidate notes are in it, and the entries keep the colors Check gave them",
                noteInk > 150 && blankInk == 0 && correctInk > 40 && wrongInk > 40,
                "note ink " + noteInk + " pixels (an empty cell: " + blankInk + "), correct " + correctInk + ", incorrect " + wrongInk);
        }

        // ---- the Copy Image button ------------------------------------------------------------------
        Call(win, "ApplySkin", skins[0].Item2);
        Lay(win.Width - FrameWide, win.Height - FrameTall);
        PropertyInfo put = picture.GetProperty("PutOnClipboard", Any);
        object realPut = put.GetValue(null);
        PropertyInfo flash = picture.GetProperty("FlashTime", Any);
        object realFlash = flash.GetValue(null);
        try
        {
            BitmapSource got = null;
            bool answer = true;
            put.SetValue(null, new Func<BitmapSource, bool>(b => { got = b; return answer; }));
            flash.SetValue(null, TimeSpan.FromMilliseconds(250));
            double before = copyButton.ActualWidth;
            Call(win, "OnCopyImage", null, null);
            content.UpdateLayout();
            Check("Copy Image puts the picture on the clipboard and the button says \"Image Copied\", at the width it had",
                got != null && got.PixelWidth == 808 && copyLabel.Text == "Image Copied" && Math.Abs(copyButton.ActualWidth - before) < 0.01,
                copyLabel.Text + "; " + before.ToString("0.0") + " -> " + copyButton.ActualWidth.ToString("0.0") + " wide");
            Pump(120);
            bool still = copyLabel.Text == "Image Copied";
            Pump(450);
            Check("and a moment later it says \"Copy Image\" again", still && copyLabel.Text == "Copy Image", copyLabel.Text);
            answer = false;
            Call(win, "OnCopyImage", null, null);
            content.UpdateLayout();
            bool refused = copyLabel.Text == "Not copied" && Math.Abs(copyButton.ActualWidth - before) < 0.01;
            put.SetValue(null, new Func<BitmapSource, bool>(b => throw new InvalidOperationException("no clipboard")));
            Call(win, "OnCopyImage", null, null);
            Check("when the clipboard will not take it the button says \"Not copied\", and nothing is thrown",
                refused && copyLabel.Text == "Not copied");
            Pump(450);
        }
        finally
        {
            put.SetValue(null, realPut);
            flash.SetValue(null, realFlash);
        }

        // ---- the printed page -------------------------------------------------------------------
        object paper = Static(picture, "OnPaper", skins[1].Item2);          // the lettering of Midnight Brass, a dark skin
        Check("on paper: white cells, black lines and given digits, whatever the skin; the skin's lettering",
            (Color)paper.GetType().GetField("CellBase").GetValue(paper) == Colors.White
            && (Color)paper.GetType().GetField("CellGiven").GetValue(paper) == Colors.White
            && (Color)paper.GetType().GetField("GridLine").GetValue(paper) == Colors.Black
            && (Color)paper.GetType().GetField("InkGiven").GetValue(paper) == Colors.Black
            && ReferenceEquals(paper.GetType().GetField("DigitFont").GetValue(paper), skins[1].Item2.GetType().GetField("DigitFont").GetValue(skins[1].Item2)));
        double least = (double)picture.GetField("LeastMargin", Any).GetValue(null);
        var pages = new[] { ("letter", new Size(816, 1056)), ("A4", new Size(793.7, 1122.5)), ("a 4 by 6 inch card", new Size(384, 576)) };
        foreach (var (pageName, size) in pages)
        {
            foreach (var (skinName, skin) in skins)
            {
                if (pageName != "letter" && skinName != skins[0].Item1) continue;
                object onPaper = Static(picture, "OnPaper", skin);
                var margins = new Thickness(least);
                var sheet = (Grid)Static(picture, "Page", snap, onPaper, size, margins);
                var board = (FrameworkElement)sheet.Children[0];
                Rect b = board.TransformToAncestor(sheet).TransformBounds(new Rect(0, 0, board.ActualWidth, board.ActualHeight));
                double want = Math.Min(Math.Min(size.Width, size.Height) - 2 * least, 624);
                BitmapSource drawn = DrawPage(sheet, size.Width, size.Height);
                Save(drawn, outDir, "page_" + pageName.Replace(' ', '_') + "_" + skinName.Replace(' ', '_') + ".png");
                Pixels pg = Read(drawn);
                double f = b.Width / side;
                Rect PageCell(int r, int c) => new Rect(b.Left + (Frame + c * Cell) * f, b.Top + (Frame + r * Cell) * f, Cell * f, Cell * f);
                int notesOnPage = noted.Sum(n => Count(pg, PageCell(n.r, n.c), (Color)ColorConverter.ConvertFromString("#8E2318"), 70));
                int whiteInBlank = Count(pg, Rect.Inflate(PageCell(open[8].r, open[8].c), -4 * f, -4 * f), Colors.White, 2);
                double blankArea = (Cell - 8) * f * (Cell - 8) * f;
                Check("printed on " + pageName + " (" + skinName + "): the puzzle alone, square, " + (want / 96).ToString("0.##")
                      + " inches wide, in the middle of the page, with the notes, on white",
                    sheet.Children.Count == 1 && Math.Abs(b.Width - want) < 0.5 && Math.Abs(b.Height - want) < 0.5
                    && Math.Abs(b.Left - (size.Width - want) / 2) < 0.5 && Math.Abs(b.Top - (size.Height - want) / 2) < 0.5
                    && b.Left >= least - 0.5 && b.Top >= least - 0.5 && notesOnPage > 20 * f * f && whiteInBlank > 0.9 * blankArea
                    && Near(pg.At((int)(b.Left + 2 * f), (int)(b.Top + 2 * f)), Colors.Black) <= 2
                    && Near(pg.At(3, 3), Colors.White) == 0,
                    "at " + b.Left.ToString("0.#") + ", " + b.Top.ToString("0.#") + ", " + b.Width.ToString("0.#") + " wide; note ink "
                    + notesOnPage + " pixels");
            }
        }
        var m = (Thickness)Static(picture, "Margins", new Size(816, 1056), 12.0, 16.0, 792.0, 1000.0);
        var wide = (Thickness)Static(picture, "Margins", new Size(816, 1056), 70.0, 300.0, 600.0, 700.0);
        Check("the margins: half an inch, more where the printer cannot print that close, and never more than an inch",
            m.Left == 48 && m.Top == 48 && m.Right == 48 && m.Bottom == 48
            && wide.Left == 70 && wide.Top == 96 && wide.Right == 96 && wide.Bottom == 56,
            m + " | " + wide);

        // as Windows sends a page to a printer: an XPS document, the digits as letters with their fonts
        string xps = Path.Combine(Path.GetTempPath(), "sudoku_page_" + Guid.NewGuid().ToString("N") + ".xps");
        try
        {
            var sheet = (Grid)Static(picture, "Page", snap, Static(picture, "OnPaper", skins[0].Item2), new Size(816, 1056), new Thickness(least));
            using (var doc = new XpsDocument(xps, FileAccess.Write))
            {
                XpsDocumentWriter writer = XpsDocument.CreateXpsDocumentWriter(doc);
                writer.Write(sheet);
            }
            int glyphRuns = 0, fonts = 0, pictures = 0;
            string digits = "";
            using (ZipArchive zip = ZipFile.OpenRead(xps))
                foreach (ZipArchiveEntry entry in zip.Entries)
                {
                    string low = entry.FullName.ToLowerInvariant();
                    if (low.EndsWith(".odttf") || low.EndsWith(".ttf")) fonts++;
                    if (low.EndsWith(".png") || low.EndsWith(".jpg") || low.EndsWith(".tif") || low.EndsWith(".wdp")) pictures++;
                    if (!low.EndsWith(".fpage")) continue;
                    using (var reader = new StreamReader(entry.Open()))
                    {
                        string page = reader.ReadToEnd();
                        foreach (System.Text.RegularExpressions.Match hit in
                                 System.Text.RegularExpressions.Regex.Matches(page, "UnicodeString=\"([^\"]*)\""))
                        {
                            glyphRuns++;
                            digits += hit.Groups[1].Value;
                        }
                    }
                }
            int digitsOnBoard = sEntry.Cast<int>().Count(v => v != 0) + 9;       // the digits and the nine notes
            Check("as Windows sends it to a printer, the page holds every digit and note as lettering with its font, and no picture",
                glyphRuns == digitsOnBoard && digits.Length == digitsOnBoard && digits.All(char.IsDigit) && fonts >= 1 && pictures == 0,
                glyphRuns + " runs of letters for " + digitsOnBoard + " digits and notes; " + fonts + " font(s); " + pictures + " pictures");
        }
        finally
        {
            try { File.Delete(xps); } catch (IOException) { }
        }
        if (outDir != null) Console.WriteLine("pictures in " + outDir);
    }
}
