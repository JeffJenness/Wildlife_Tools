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

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using ArcGIS.Desktop.Framework.Controls;
using WildlifeTools.Ambient;

namespace WildlifeTools.Ripples
{
    /// <summary>
    /// The Ripples window ("Take a Break" group; Jeff Jenness, 24 and 27
    /// December 2026): water to rest the eyes on. The water lies over a
    /// picture of the map the user was looking at, in a circle or in a
    /// rectangle with rounded corners. Moving the pointer across it is a
    /// stick drawn through the water; a click is a stone dropped into it;
    /// and moving the pointer with the right button held down is a deep
    /// stroke, which moves the water as the stick does and pushes the
    /// surface as deep as a stone does (RippleEngine.DeepWave).
    ///
    /// The water itself is RippleEngine and its picture RipplePainter, both
    /// plain C#. This window only gives them the pointer, a picture of the
    /// map and a place to paint. The pictures are worked out off the
    /// window's own thread, so ArcGIS Pro stays free while the water moves,
    /// and when the water has come to rest the window stops drawing
    /// altogether until it is touched again.
    ///
    /// The window wears the Parchment skin of the Sudoku and Sliding Puzzle
    /// windows. Everything that can be set is in a sidebar on the left,
    /// which an arrow opens and closes: "Once the settings are set, then
    /// the user can just look at the water. Then they open the settings
    /// sidebar to adjust things, then close it again" (Jeff Jenness, 28
    /// December 2026). Six sliders there are the dials of the water
    /// (RippleSettings); they are kept from one use of the window to the
    /// next (RipplesStore). Around the circular
    /// pond, in the four corners of its square, are floral ornaments in dark
    /// green: a climbing vine in each upper corner, a rooted plant in each
    /// lower one.
    ///
    /// Three boxes in the sidebar switch on sound, each with a slider for
    /// its loudness: rain and thunder, nature sounds, and the splash of a
    /// stone at each click on the water (Ambient/AmbientPlayer). The window
    /// never begins a sound by itself: the boxes are unchecked whenever it
    /// opens, and only how loud each was is remembered. The sound stops when
    /// the window is closed. While the rain is on, drops of rain fall on the
    /// water, the more the louder the rain is set (RippleEngine.Rain).
    ///
    /// Nothing in the map or the project is read but the picture, and
    /// nothing is changed.
    /// </summary>
    public partial class RipplesWindow : ProWindow
    {
        /// <summary>The most pixels along the long side of the picture of
        /// the water. A larger window shows the same picture stretched.</summary>
        internal const int MostPixels = 760;

        /// <summary>How much of the short side of its space the circular
        /// pond takes. The rest is a margin of parchment, and room for the
        /// ornaments in the corners.</summary>
        internal const double CircleShare = 0.95;

        /// <summary>The least width of the window with the settings closed and open.</summary>
        private const double LeastWide = 380.0, LeastWideOpen = 624.0;

        /// <summary>How many frames the window has drawn since it was made.</summary>
        internal int Frames { get; private set; }

        /// <summary>How many turns of the screen came, with the pictures
        /// made ahead, at which a picture was due and none was ready.</summary>
        internal int Held { get; private set; }

        /// <summary>What the last picture took to make, and the most any
        /// has taken, in seconds on the clock: for the tests.</summary>
        internal double MakeSeconds, MakeMost;

        /// <summary>For the tests: Automatic is told that this computer does
        /// not keep up, as if it had found that out itself.</summary>
        internal void FoundSlow()
        {
            _slowHere = true;
            SetWay();
        }

        /// <summary>
        /// How the water is drawn. A thread of the window's own makes the
        /// pictures, up to two ahead of the screen, and the window's thread
        /// only shows the oldest of them at each turn of the screen. A late
        /// turn costs nothing unless both pictures are gone, and every
        /// picture is the same number of steps of the water on from the one
        /// before (see FramePace).
        ///
        /// Sixty: a picture at every turn of a screen of sixty turns a
        /// second, one step of the water to a picture. The sharpest, and it
        /// needs a computer that can make a picture in a sixtieth of a
        /// second.
        ///
        /// Thirty: a picture at every second turn, two steps of the water to
        /// a picture, and the picture painted from the mean of the water
        /// after each of the two: a little motion blur. About two fifths
        /// lighter.
        ///
        /// How it came to this (Jeff Jenness judged each by eye in ArcGIS
        /// Pro). The first window began each frame on its own thread when
        /// WPF asked for one, worked it out off that thread and showed it
        /// the moment it was finished, moving the water on by all the time
        /// that had passed: "definitely has a jerkiness to it" (28 December
        /// 2026), because each late frame was a pause and then a jump.
        /// Thirty frames a second that way "looks a little jerky" (27
        /// December). Of the pictures made ahead, at sixty and at thirty
        /// with blur: "Both are significantly better than the original
        /// version, and much easier on the eyes" (28 December). The water
        /// follows the pointer a little later for being made ahead, and he
        /// likes that ("I actually like the lag"): it is not to be shortened
        /// without asking him.
        /// </summary>
        private enum Way { Sixty, Thirty }

        /// <summary>What the user has chosen. Automatic begins at sixty and
        /// goes to thirty when this computer does not make sixty pictures a
        /// second in time (FramePace.Behind); it then stays at thirty until
        /// the window is closed, so that it does not go back and forth.</summary>
        private enum Choice { Automatic, Sixty, Thirty }

        private const int Buffers = 3;              // pictures' worth of numbers: two ahead at most and one being painted

        private RippleEngine _engine;
        private RipplePainter _painter;
        private WriteableBitmap _bitmap;
        private int[] _pixels;
        private volatile int[] _bed;                // the map under the water; a new one replaces it whole, and its numbers never change
        private BitmapSource _picture;              // the picture of the map as it was taken, or null
        private readonly DispatcherTimer _settle;   // a change of size is acted on when it has stopped
        private FramePace _pacer = new FramePace(); // at which turns of the screen a picture made ahead is shown
        private readonly Stopwatch _ownClock = Stopwatch.StartNew();    // the time, should WPF ever ask without giving one
        private Way _way = Way.Sixty;
        private Choice _choice = Choice.Automatic;
        private bool _slowHere;                     // Automatic has found this computer too slow for sixty pictures a second
        private int _shownSince;                    // pictures shown since the thread that makes them was started
        private double _wide, _high;                // the space the window gives the water
        private double _fitWide = double.NaN, _fitHigh = double.NaN;    // the space the water was last fitted to
        private RippleSettings _dials = RippleSettings.Usual;          // the six sliders of the water
        private AmbientPlayer _sound;               // the sounds; made when one is first switched on
        private const string SoundCredit = "Rain and nature sounds courtesy of the National Park Service. Splash by vibe_crc (freesound.org).";
        private bool _settingDials;                 // the sliders are being moved by the window itself
        private bool _sideOpen;                     // the settings are open
        private bool _ready, _awake, _busy, _refit, _closed, _taking;
        private bool _bedChanged;                   // the map under the water was changed while the water moved
        private Point? _last;                       // where the stick was, as shares of the box around the water
        private int _leafPixels;                    // the side of the picture of the ornaments, in pixels; 0 while there is none
        private long _lastTicks;

        // The pictures made ahead. Every one of the Buffers is at any moment in one place only:
        // spare, ready, in the hands of the thread that paints, or in the window's hands while it is shown.
        private readonly object _gate = new object();
        private readonly Queue<int[]> _made = new Queue<int[]>();      // finished pictures, the oldest first
        private readonly Stack<int[]> _spare = new Stack<int[]>();     // free to paint into
        private int _bufferSize;                    // the pixels in each of them
        private Thread _maker;                      // the thread that makes the pictures, while there is one
        private readonly AutoResetEvent _room = new AutoResetEvent(false);     // the window took a picture, or the maker is to stop
        private volatile bool _stopMaker, _blur;
        private volatile int _most = 2;             // how many finished pictures may wait
        private double _waterSeconds = RippleEngine.StepSeconds;        // how far the water is moved on for a picture made ahead
        private double _makeMean;                   // what the making of a picture takes, in seconds on the clock: a running mean
        private double _servedAt = double.NaN;      // the turn of the screen that was last given a picture, or kept going without one

        public RipplesWindow()
        {
            InitializeComponent();
            WindowFit.Apply(this);     // never larger than the screen
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            _settle = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(160) };
            _settle.Tick += (_, __) =>
            {
                _settle.Stop();
                // The settings opening or closing makes the window wider or narrower and leaves the
                // water the space it had: nothing is to be fitted then, and the water goes on.
                if (Math.Abs(_wide - _fitWide) < 0.75 && Math.Abs(_high - _fitHigh) < 0.75) return;
                Fit(_wide, _high);
            };
            SetWay(true);
            RipplesStore kept = RipplesStore.Load();
            ShowDials(kept.Dials());
            slRain.Value = kept.RainVolume;     // how loud each sound was; whether it was on is not kept
            slNature.Value = kept.NatureVolume;
            slSplash.Value = kept.SplashVolume;
            SetSide(kept.SideOpen, false);      // as it was left: the window comes back the size it had then
            _ready = true;
            Loaded += async (_, __) =>
            {
                Fit(host.ActualWidth, host.ActualHeight);
                await TakePictureAsync();
            };
            Closed += (_, __) =>
            {
                _closed = true;
                RipplesStore.Save(_dials, _sideOpen, slRain.Value, slNature.Value, slSplash.Value);
                _sound?.Dispose();      // the sound stops with the window
                _settle.Stop();
                Sleep();
                StopMaker();        // it ends when the picture it is painting is done
            };
        }

        private void SetNote(string text) => txtNote.Text = text;

        // ---- the water and its picture -------------------------------------

        /// <summary>
        /// Makes the water and its picture fit the space the window gives
        /// them. The water starts calm again only when its outline changes
        /// (the other shape, or a rectangle of other proportions); a circle
        /// in a window of another size keeps moving as it was.
        /// </summary>
        internal void Fit(double wide, double high)
        {
            if (_closed || double.IsNaN(wide) || double.IsNaN(high) || wide < 40 || high < 40) return;
            _wide = wide;
            _high = high;
            if (_busy)
            {
                _refit = true;      // a frame is being worked out, or pictures are being made: fit when that is done
                StopMaker();
                return;
            }
            Unmake();               // pictures made ahead are of the water as it was
            _fitWide = wide;
            _fitHigh = high;
            Place(wide, high, true);
            bool circle = rbCircle.IsChecked != false;
            double w = pond.Width, h = pond.Height;
            PondShape shape = circle ? PondShape.Circle() : PondShape.Rounded(w / h);
            bool fresh = _engine == null || !_engine.Shape.SameAs(shape);
            if (fresh)
            {
                _engine = new RippleEngine(shape) { Settings = _dials, Rain = RainNow() };
                _last = null;
            }

            double dpi = 1.0;
            try { dpi = VisualTreeHelper.GetDpi(this).DpiScaleX; } catch { /* not on a screen yet */ }
            if (double.IsNaN(dpi) || dpi <= 0) dpi = 1.0;
            double scale = Math.Min(dpi, MostPixels / Math.Max(w, h));
            int pw = Math.Max(16, (int)Math.Round(w * scale)), ph = Math.Max(16, (int)Math.Round(h * scale));
            if (fresh || _painter == null || _painter.Width != pw || _painter.Height != ph)
            {
                _painter = new RipplePainter(_engine.Shape, pw, ph, _engine);
                _pixels = new int[_painter.Width * _painter.Height];
                _bitmap = new WriteableBitmap(_painter.Width, _painter.Height, 96, 96, PixelFormats.Pbgra32, null);
                pond.Source = _bitmap;
                _bed = MakeBed(_picture, _painter.Width, _painter.Height);
            }
            PaintNow();
            if (!_engine.AtRest) Wake();
        }

        /// <summary>
        /// Gives the water its place in the space the window has for it: a
        /// circle in the middle of the largest square that fits, a little
        /// smaller than the square and with the ornaments in the corners of
        /// that square; or a rounded rectangle that fills the space, with no
        /// ornaments.
        /// </summary>
        /// <param name="settled">The space has stopped changing: the picture
        /// of the ornaments is made anew at the size they now have. While
        /// the window is being pulled the picture there is is stretched, as
        /// the water's is.</param>
        private void Place(double wide, double high, bool settled)
        {
            bool circle = rbCircle.IsChecked != false;
            double square = Math.Min(wide, high);
            pond.Width = circle ? square * CircleShare : wide;
            pond.Height = circle ? pond.Width : high;
            ornaments.Width = square;
            ornaments.Height = square;
            ornaments.Visibility = circle ? Visibility.Visible : Visibility.Collapsed;
            if (circle && (settled || _leafPixels == 0)) DrawOrnaments(square);
        }

        /// <summary>
        /// Makes the one picture of the four ornaments, at the size they have
        /// on the screen, pixel for pixel, and shows it.
        ///
        /// Why a picture: the ornaments lie in the rectangle of the water's
        /// picture, and WPF draws anew whatever lies in the rectangle of a
        /// picture that changes. Drawn from their outlines sixty times a
        /// second they took half a processor-second of every second while the
        /// water moved, and 26 thousandths of each second of this window's
        /// own thread (RipplesTest, "cost show auto" against "cost show auto
        /// plain", 28 December 2026: 1.39 against 0.90 processor-seconds).
        ///
        /// Why the window makes the picture itself: from 28 to 30 December
        /// 2026 WPF was told to keep one for each ornament (CacheMode =
        /// BitmapCache). With that, the window stopped being drawn when it
        /// was dragged to another monitor: the water stood still and no box
        /// or slider showed a change, though every click was acted on, and
        /// all of it showed when the window was dragged back (Jeff Jenness,
        /// 30 December 2026; three monitors on one graphics card, all at 100
        /// percent). With the rounded rectangle, which has no ornaments, the
        /// window was drawn on every monitor. BitmapCache is not to be used
        /// in this window again. This picture is an ordinary bitmap in
        /// memory, like the water's own.
        /// </summary>
        private void DrawOrnaments(double square)
        {
            double dpi = 1.0;
            try { dpi = VisualTreeHelper.GetDpi(this).DpiScaleX; } catch { /* not on a screen yet */ }
            if (double.IsNaN(dpi) || dpi <= 0) dpi = 1.0;
            if (double.IsNaN(square)) return;
            int side = (int)Math.Round(Math.Max(8.0, Math.Min(4096.0, square * dpi)));
            if (side == _leafPixels && ornaments.Source != null) return;
            var visual = new DrawingVisual();
            using (DrawingContext dc = visual.RenderOpen())
            {
                double scale = side / leafCanvas.Width;
                dc.PushTransform(new ScaleTransform(scale, scale));
                foreach (UIElement child in leafCanvas.Children)
                {
                    if (!(child is System.Windows.Shapes.Path leaf) || leaf.Data == null) continue;
                    Transform turn = leaf.RenderTransform;      // the right ones are the left ones turned over
                    bool turned = turn != null && !turn.Value.IsIdentity;
                    if (turned) dc.PushTransform(turn);
                    dc.DrawGeometry(leaf.Fill, null, leaf.Data);
                    if (turned) dc.Pop();
                }
                dc.Pop();
            }
            var target = new RenderTargetBitmap(side, side, 96, 96, PixelFormats.Pbgra32);
            target.Render(visual);
            var px = new int[side * side];
            target.CopyPixels(px, side * 4, 0);
            BitmapSource made = BitmapSource.Create(side, side, 96, 96, PixelFormats.Pbgra32, null, px, side * 4);
            made.Freeze();
            ornaments.Source = made;
            _leafPixels = side;
        }

        /// <summary>Paints the water as it is, on the window's own thread: one frame.</summary>
        private void PaintNow()
        {
            if (_busy || _painter == null || _engine == null) return;
            _painter.Paint(_engine, _bed, _pixels);
            _bitmap.WritePixels(new Int32Rect(0, 0, _painter.Width, _painter.Height), _pixels, _painter.Width * 4, 0);
        }

        /// <summary>The picture of the map cut to the proportions of the
        /// water (its middle is kept) and made the size of the water's picture.</summary>
        private static int[] MakeBed(BitmapSource picture, int width, int height)
        {
            if (picture == null || picture.PixelWidth < 1 || picture.PixelHeight < 1) return null;
            double scale = Math.Max(width / (double)picture.PixelWidth, height / (double)picture.PixelHeight);
            double w = picture.PixelWidth * scale, h = picture.PixelHeight * scale;
            var visual = new DrawingVisual();
            RenderOptions.SetBitmapScalingMode(visual, BitmapScalingMode.HighQuality);
            using (DrawingContext dc = visual.RenderOpen())
            {
                dc.DrawRectangle(Brushes.White, null, new Rect(0, 0, width, height));
                dc.DrawImage(picture, new Rect((width - w) / 2.0, (height - h) / 2.0, w, h));
            }
            var target = new RenderTargetBitmap(width, height, 96, 96, PixelFormats.Pbgra32);
            target.Render(visual);
            var bed = new int[width * height];
            target.CopyPixels(bed, width * 4, 0);
            return bed;
        }

        /// <summary>Lays a picture under the water (null for none) and shows it.</summary>
        internal void UsePicture(BitmapSource picture)
        {
            _picture = picture;
            if (_painter == null) return;
            _bed = MakeBed(_picture, _painter.Width, _painter.Height);      // a picture under way keeps the one it began with
            if (!_awake) PaintNow();
            else _bedChanged = true;    // the pictures to come lie over it; so must the water when it has come to rest
        }

        /// <summary>Takes a picture of the map or layout the user is looking at.</summary>
        private async Task TakePictureAsync()
        {
            if (_taking || _closed) return;
            _taking = true;
            try
            {
                Puzzle.PuzzleSnapshot shot = await Puzzle.PuzzleCapture.CaptureActiveViewAsync();
                var image = new BitmapImage();
                image.BeginInit();
                image.CacheOption = BitmapCacheOption.OnLoad;
                image.CreateOptions = BitmapCreateOptions.IgnoreImageCache;
                image.UriSource = new Uri(shot.ImagePath, UriKind.Absolute);
                image.EndInit();
                image.Freeze();
                try { File.Delete(shot.ImagePath); } catch { /* a temporary file */ }
                if (_closed) return;
                UsePicture(image);
                SetNote("Move the pointer across the water to stir it. Click to drop a stone. Hold the right button down as you move for a deeper stroke.");
            }
            catch (Exception)
            {
                if (_closed) return;
                UsePicture(null);
                SetNote("No map or layout is open, so the water is plain. Open one and click New picture of the map. "
                    + "Move the pointer across the water to stir it; click to drop a stone; hold the right button down as you move for a deeper stroke.");
            }
            finally
            {
                _taking = false;
            }
        }

        // ---- frames --------------------------------------------------------

        private void Wake()
        {
            if (_awake || _closed) return;
            _awake = true;
            _pacer.Restart();                       // the first picture at once
            CompositionTarget.Rendering += OnFrame;
        }

        private void Sleep()
        {
            if (!_awake) return;
            _awake = false;
            CompositionTarget.Rendering -= OnFrame;
        }

        /// <summary>The water has come to rest and its last picture is on
        /// the screen: the window stops asking for frames.</summary>
        private void Rest()
        {
            if (_bedChanged)
            {
                _bedChanged = false;
                PaintNow();         // the last picture may have been begun over the map as it was
            }
            Sleep();
        }

        private void OnFrame(object sender, EventArgs e)
        {
            // With each asking WPF says which turn of the screen the frame is for.
            double moment = e is RenderingEventArgs asked ? asked.RenderingTime.TotalSeconds : _ownClock.Elapsed.TotalSeconds;
            _pacer.Seen(moment);            // every asking shows how long a turn of this screen is
            if (_closed || WindowState == WindowState.Minimized) return;
            ShowAhead(moment);
        }

        // ---- pictures made ahead -------------------------------------------

        /// <summary>
        /// A turn of the screen: the oldest finished picture is shown, and
        /// the thread that makes them is told that there is room for
        /// another. This is all that is done on the window's thread.
        /// </summary>
        private void ShowAhead(double moment)
        {
            if (_engine == null || _painter == null) return;
            if (_maker == null && !_busy && !_engine.AtRest) StartMaker();
            if (moment == _servedAt) return;            // WPF asks again for the same turn of the screen: it has been seen to
            _servedAt = moment;
            if (!_pacer.Owing(moment))
            {
                KeepTurning();                          // a turn between two pictures, at thirty a second or on a fast screen
                return;
            }
            int[] next = null;
            lock (_gate)
            {
                if (_made.Count > 0) next = _made.Dequeue();
            }
            if (next == null)
            {
                if (_maker == null && !_busy && _engine.AtRest)
                {
                    Rest();
                    return;
                }
                Held++;                 // the picture on the screen stays for this turn
                KeepTurning();
                KeepingUp(true);
                return;
            }
            _pacer.Due(moment, out _);                  // the turn is taken
            if (_bitmap != null && next.Length == _painter.Width * _painter.Height)
            {
                _bitmap.WritePixels(new Int32Rect(0, 0, _painter.Width, _painter.Height), next, _painter.Width * 4, 0);
                Frames++;
            }
            _shownSince++;
            KeepingUp(false);
            lock (_gate)
            {
                _spare.Push(next);
            }
            Volatile.Write(ref _waterSeconds, _pacer.Water());
            _room.Set();
        }

        /// <summary>
        /// Automatic, at sixty pictures a second: is this computer making
        /// them in time? Asked at every turn at which a picture was due,
        /// but not in the first half second after the thread that makes them
        /// was started, when the first pictures are slow on any computer.
        /// </summary>
        private void KeepingUp(bool held)
        {
            if (_choice != Choice.Automatic || _way != Way.Sixty || _shownSince < 30) return;
            if (!_pacer.Behind(held, Volatile.Read(ref _makeMean))) return;
            _slowHere = true;
            SetWay();
        }

        /// <summary>
        /// Keeps WPF asking at every turn of the screen when a turn gets no
        /// new picture.
        ///
        /// WPF asks evenly only while something changes at every turn.
        /// Measured on 28 December 2026 with a picture at every second turn
        /// and nothing done in between: the askings came from 4 to 55
        /// thousandths of a second apart, and the pictures that were ready
        /// in time were shown late. With a picture at every turn they came
        /// 16.7 apart, 594 turns named of 600.
        ///
        /// What changes is the place of a clear square one pixel across in
        /// the corner of the water's space, which cannot be seen. (To say
        /// that a pixel of the picture itself had changed kept WPF asking
        /// as well, but cost this thread 1.4 thousandths of a second each
        /// time: more than showing a whole new picture.)
        /// </summary>
        private void KeepTurning()
        {
            tickMove.X = tickMove.X == 0.0 ? 1.0 : 0.0;
        }

        /// <summary>Starts the thread that makes the pictures.</summary>
        private void StartMaker()
        {
            if (_maker != null || _busy || _closed || _engine == null || _painter == null) return;
            int size = _painter.Width * _painter.Height;
            lock (_gate)
            {
                if (_bufferSize != size || _made.Count + _spare.Count != Buffers)
                {
                    _made.Clear();
                    _spare.Clear();
                    for (int k = 0; k < Buffers; k++) _spare.Push(new int[size]);
                    _bufferSize = size;
                }
            }
            _stopMaker = false;
            _busy = true;
            _shownSince = 0;
            RippleEngine engine = _engine;
            RipplePainter painter = _painter;
            // A thread of its own and not one borrowed from the pool: it lives for as long as the
            // water moves. A background thread, so it can never keep ArcGIS Pro from closing.
            _maker = new Thread(() => MakePictures(engine, painter)) { IsBackground = true, Name = "Ripples water" };
            _maker.Start();
        }

        /// <summary>Tells the thread that makes the pictures to stop. It
        /// finishes the picture it is painting and then says that it has
        /// ended (MakerEnded).</summary>
        private void StopMaker()
        {
            if (_maker == null) return;
            _stopMaker = true;
            _room.Set();
        }

        /// <summary>Throws away the pictures made ahead.</summary>
        private void Unmake()
        {
            lock (_gate)
            {
                while (_made.Count > 0) _spare.Push(_made.Dequeue());
            }
        }

        /// <summary>
        /// The thread that makes the pictures: while there is room for
        /// another, the water is moved on and painted. It waits when the
        /// pictures it may make ahead are made, and so keeps to the pace at
        /// which the window shows them. It ends when the water has come to
        /// rest (the last picture it makes is of the water at rest) or when
        /// it is told to stop.
        /// </summary>
        private void MakePictures(RippleEngine engine, RipplePainter painter)
        {
            Exception fault = null;
            int made = 0;
            try
            {
                while (!_stopMaker)
                {
                    int[] into = null;
                    lock (_gate)
                    {
                        if (_made.Count < _most && _spare.Count > 0) into = _spare.Pop();
                    }
                    if (into == null)
                    {
                        _room.WaitOne(200);     // until the window has taken a picture; looked at again in any case
                        continue;
                    }
                    bool rest;
                    long began = Stopwatch.GetTimestamp();
                    try
                    {
                        int steps = engine.Owe(Volatile.Read(ref _waterSeconds));
                        if (steps < 2 || !_blur)
                        {
                            for (int k = 0; k < steps; k++) engine.StepOnce();
                            painter.Paint(engine, _bed, into);
                        }
                        else
                        {
                            // A little motion blur: the picture is painted from the mean of the water
                            // after each of the last two steps. One painting however many steps there
                            // are, so that a picture takes no longer to make when the window falls
                            // behind. (The first blur painted a picture for each step: with three steps
                            // owed a picture took 47 thousandths of a second, the pictures came late,
                            // three steps were owed again, and the window stayed at 16 pictures a
                            // second: measured, 28 December 2026.)
                            for (int k = 0; k < steps - 1; k++) engine.StepOnce();
                            painter.Keep(engine);
                            engine.StepOnce();
                            if (engine.AtRest) painter.Paint(engine, _bed, into);       // water at rest is shown as it is
                            else painter.PaintMean(engine, _bed, into);
                        }
                        rest = engine.AtRest;
                    }
                    catch
                    {
                        lock (_gate)
                        {
                            _spare.Push(into);
                        }
                        throw;
                    }
                    lock (_gate)
                    {
                        _made.Enqueue(into);
                    }
                    double took = (Stopwatch.GetTimestamp() - began) / (double)Stopwatch.Frequency;
                    MakeSeconds = took;
                    if (took > MakeMost) MakeMost = took;
                    if (++made > 5)             // the first pictures of a thread are slow on any computer
                    {
                        double mean = Volatile.Read(ref _makeMean);
                        Volatile.Write(ref _makeMean, mean > 0.0 ? mean + (took - mean) * 0.1 : took);
                    }
                    if (rest) break;
                }
            }
            catch (Exception ex)
            {
                fault = ex;
            }
            Thread me = Thread.CurrentThread;
            try
            {
                Dispatcher.BeginInvoke(new Action(() => MakerEnded(me, fault)));
            }
            catch (Exception)
            {
                // the window's thread is gone: ArcGIS Pro is closing
            }
        }

        /// <summary>The thread that makes the pictures has ended. The
        /// pictures it finished are still shown, one at each turn of the
        /// screen; if the water is not at rest another thread is started at
        /// the next turn.</summary>
        private void MakerEnded(Thread maker, Exception fault)
        {
            if (!ReferenceEquals(_maker, maker)) return;
            _maker = null;
            _busy = false;
            if (_closed) return;
            if (fault != null)
            {
                _engine?.Still();
                Unmake();
                SetNote("The water stopped: " + fault.Message);
                Sleep();
                return;
            }
            if (_refit)
            {
                _refit = false;
                Fit(_wide, _high);
            }
        }

        // ---- the pointer ---------------------------------------------------

        /// <summary>The stick is at a place over the water's picture.</summary>
        internal void StickAt(Point p) => Stroke(p, false);

        /// <summary>The same with the right button held down: a deep stroke
        /// (Jeff Jenness, 30 December 2026: "right-click and drag having the
        /// same drag effect that simply moving the mouse over the water does,
        /// but with the depth of the left-click rock drop").</summary>
        internal void DeepAt(Point p) => Stroke(p, true);

        private void Stroke(Point p, bool deep)
        {
            if (_engine == null || double.IsNaN(pond.Width) || pond.Width <= 0 || pond.Height <= 0) return;
            double u = p.X / pond.Width, v = p.Y / pond.Height;
            PondShape shape = _engine.Shape;
            long now = Stopwatch.GetTimestamp();
            if (shape.Depth(u * shape.Width, v * shape.Height) <= 0.0)
            {
                _last = null;       // out of the water: the stick is lifted
                return;
            }
            if (_last.HasValue)
            {
                // Windows and WPF tell a window where the pointer is at times when it has not moved
                // (when the window is laid out anew, for one). A pointer resting on the water must
                // not keep the window drawing.
                if (u == _last.Value.X && v == _last.Value.Y) return;
                _engine.Stir(_last.Value.X, _last.Value.Y, u, v, (now - _lastTicks) / (double)Stopwatch.Frequency, deep);
                Wake();
            }
            _last = new Point(u, v);
            _lastTicks = now;
        }

        /// <summary>A stone is dropped at a place over the water's picture.</summary>
        internal void StoneAt(Point p)
        {
            if (_engine == null || double.IsNaN(pond.Width) || pond.Width <= 0 || pond.Height <= 0) return;
            double u = p.X / pond.Width, v = p.Y / pond.Height;
            PondShape shape = _engine.Shape;
            if (shape.Depth(u * shape.Width, v * shape.Height) <= 0.0) return;
            _engine.Drop(u, v);
            Wake();
            if (cbSplash.IsChecked == true) _sound?.Splash();
        }

        private void OnPondMove(object sender, MouseEventArgs e) => Stroke(e.GetPosition(pond), e.RightButton == MouseButtonState.Pressed);

        private void OnPondLeave(object sender, MouseEventArgs e) => _last = null;

        private void OnPondDown(object sender, MouseButtonEventArgs e) => StoneAt(e.GetPosition(pond));

        // ---- the controls --------------------------------------------------

        private void OnHostSized(object sender, SizeChangedEventArgs e)
        {
            _wide = e.NewSize.Width;
            _high = e.NewSize.Height;
            if (!_ready) return;
            if (_bitmap != null && _wide >= 40 && _high >= 40)
            {
                // the water keeps its place while the window is being pulled; its picture is made anew when the pulling stops
                Place(_wide, _high, false);
            }
            _settle.Stop();
            _settle.Start();
        }

        private void OnShape(object sender, RoutedEventArgs e)
        {
            if (!_ready) return;
            Fit(_wide, _high);
        }

        private async void OnNewPicture(object sender, RoutedEventArgs e) => await TakePictureAsync();

        /// <summary>Pictures a second: Automatic, 60, or 30 with blur.</summary>
        private void OnWay(object sender, RoutedEventArgs e)
        {
            if (!_ready) return;
            Choice choice = rbSixty.IsChecked == true ? Choice.Sixty : rbThirty.IsChecked == true ? Choice.Thirty : Choice.Automatic;
            if (choice == _choice) return;
            _choice = choice;
            SetWay();
        }

        /// <summary>Puts the user's choice into force, and says beside
        /// Automatic what it has come to on this computer.</summary>
        private void SetWay(bool first = false)
        {
            Way way = _choice == Choice.Thirty || (_choice == Choice.Automatic && _slowHere) ? Way.Thirty : Way.Sixty;
            rbAuto.Content = _choice != Choice.Automatic ? "Automatic" : way == Way.Thirty ? "Automatic (now 30 with blur)" : "Automatic (now 60)";
            if (way == _way && !first) return;
            _way = way;
            _blur = way == Way.Thirty;
            // Two pictures may wait, at thirty a second as at sixty. With one at thirty, 24 turns in
            // ten seconds found no picture ready: WPF's askings come up to 8 thousandths of a second
            // early or late.
            _most = 2;
            _pacer = new FramePace { Least = way == Way.Thirty ? FramePace.ThirtySeconds : FramePace.LeastSeconds };
            Volatile.Write(ref _waterSeconds, _pacer.Water());
            Volatile.Write(ref _makeMean, 0.0);     // a picture at thirty is not made as a picture at sixty is
        }

        private void OnStill(object sender, RoutedEventArgs e)
        {
            if (_engine == null) return;
            _engine.Still();
            Wake();
        }

        // ---- the settings on the left ---------------------------------------

        /// <summary>The page of this tool on the help site, from the site's root.</summary>
        internal const string HelpPage = "take-a-break/ripples.html";

        /// <summary>The question mark: the tool's page on the help site, in the user's browser.</summary>
        private void OnHelp(object sender, RoutedEventArgs e) => WebHelp.Open(HelpPage);

        private void OnSide(object sender, RoutedEventArgs e) => SetSide(!_sideOpen, true);

        /// <summary>
        /// Opens or closes the settings. The window is made wider or
        /// narrower by the width of the settings, on its left side, so that
        /// the water keeps both its size and its place on the screen and
        /// goes on as it is. (A window that is maximized cannot do that:
        /// there the water gives up the room, and a rounded rectangle, whose
        /// proportions change with it, starts calm again.)
        /// </summary>
        /// <param name="resize">False when the window is being made: it then has the size its XAML gives it.</param>
        internal void SetSide(bool open, bool resize)
        {
            double before = side.ActualWidth;
            _sideOpen = open;
            sideBody.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
            sideLink.Orientation = open ? System.Windows.Controls.Orientation.Horizontal : System.Windows.Controls.Orientation.Vertical;
            sideArrow.RenderTransform = open ? new ScaleTransform(-1.0, 1.0) : null;        // it points the way the settings will go
            sideWordTurn.Angle = open ? 0.0 : 90.0;
            sideWord.Margin = open ? new Thickness(7, 0, 0, 0) : new Thickness(0, 6, 0, 0);
            btnSide.ToolTip = open
                ? "Hide the settings, to look at the water."
                : "Show the settings: the shape of the water, a new picture of the map, and the sliders that change how the water behaves.";
            double least = open ? LeastWideOpen : LeastWide;
            if (!resize || !IsLoaded || WindowState != WindowState.Normal)
            {
                MinWidth = least;
                return;
            }
            try
            {
                MinWidth = Math.Min(MinWidth, least);
                side.UpdateLayout();        // the settings take their room, or give it up
                double change = side.ActualWidth - before;
                double was = ActualWidth;
                if (!double.IsNaN(change) && !double.IsInfinity(change) && Math.Abs(change) >= 1.0 && was > 0.0)
                {
                    double wide = Math.Max(least, was + change);
                    Width = wide;
                    if (!double.IsNaN(Left)) Left -= wide - was;
                }
                MinWidth = least;
                WindowFit.Refit(this);      // never off the screen, and never larger than it
            }
            catch (Exception)
            {
                MinWidth = Math.Min(MinWidth, least);       // the settings are open or closed all the same; the water makes room
            }
        }

        /// <summary>Puts the sliders where a set of dials has them, without each of them reporting a change.</summary>
        private void ShowDials(RippleSettings dials)
        {
            _dials = dials ?? RippleSettings.Usual;
            _settingDials = true;
            try
            {
                slSpeed.Value = _dials.RingSpeed;
                slLife.Value = _dials.RingLife;
                slColour.Value = _dials.Colour;
                slStay.Value = _dials.ColourStay;
                slSwirl.Value = _dials.Swirl;
                slMap.Value = _dials.MapShows;
            }
            finally
            {
                _settingDials = false;
            }
            UseDials();
        }

        /// <summary>Hands the dials to the water. Water that is moving takes
        /// them up at its next step and goes on; water at rest is painted
        /// again, because how much of the map shows through it is one of
        /// them.</summary>
        private void UseDials()
        {
            if (_engine == null) return;
            _engine.Settings = _dials;
            if (!_awake) PaintNow();
        }

        /// <summary>A slider was moved.</summary>
        private void OnDial(object sender, RoutedPropertyChangedEventArgs<double> e)
        {
            if (!_ready || _settingDials) return;
            _dials = new RippleSettings(slSpeed.Value, slLife.Value, slColour.Value, slStay.Value, slSwirl.Value,
                slMap.Value);
            UseDials();
        }

        /// <summary>The sliders of the water as they were when the tool was new.</summary>
        private void OnUsual(object sender, RoutedEventArgs e) => ShowDials(RippleSettings.Usual);

        // ---- sound -------------------------------------------------------

        /// <summary>One of the sounds was switched on or off. Nothing of
        /// sound is made until the first of them is switched on.</summary>
        private void OnSound(object sender, RoutedEventArgs e)
        {
            if (!_ready || _closed) return;
            bool rain = cbRain.IsChecked == true, nature = cbNature.IsChecked == true, splash = cbSplash.IsChecked == true;
            UseRain();          // the drops fall whether or not this computer can play the sound
            if (_sound == null)
            {
                if (!rain && !nature && !splash) return;
                _sound = new AmbientPlayer { RainVolume = slRain.Value, NatureVolume = slNature.Value, SplashVolume = slSplash.Value };
                _sound.TroubleChanged += ShowSoundTrouble;
            }
            _sound.RainOn = rain;
            _sound.NatureOn = nature;
            _sound.SplashOn = splash;
            ShowSoundTrouble();
        }

        /// <summary>A slider of loudness was moved.</summary>
        private void OnVolume(object sender, RoutedPropertyChangedEventArgs<double> e)
        {
            if (!_ready) return;
            UseRain();
            if (_sound == null) return;
            _sound.RainVolume = slRain.Value;
            _sound.NatureVolume = slNature.Value;
            _sound.SplashVolume = slSplash.Value;
        }

        /// <summary>The drops of rain a second that the box and the slider
        /// of the rain ask for: none with the box unchecked, and the more
        /// the louder the rain is set ("The louder they make the volumn, the
        /// more splashes", Jeff Jenness, 28 December 2026).</summary>
        private double RainNow() => cbRain.IsChecked == true ? RippleEngine.RainFor(slRain.Value) : 0.0;

        /// <summary>Hands the water its rain. Water at rest is woken by it.</summary>
        private void UseRain()
        {
            if (_engine == null) return;
            double drops = RainNow();
            if (drops == _engine.Rain) return;
            _engine.Rain = drops;
            if (drops > 0.0) Wake();
        }

        /// <summary>Under the boxes: whose recordings these are, or why there is no sound.</summary>
        private void ShowSoundTrouble()
        {
            if (_closed) return;
            string trouble = _sound?.Trouble;
            txtSound.Text = string.IsNullOrEmpty(trouble) ? SoundCredit : trouble;
        }
    }
}
