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

namespace WildlifeTools.Ripples
{
    /// <summary>
    /// The water of the Ripples window (Jeff Jenness, 24 and 27 December
    /// 2026): a surface that carries rings and wakes (WaveField) over a body
    /// of water that swirls and carries colour (FluidField), inside one
    /// outline (PondShape).
    ///
    /// Two things touch the water. A stick drawn through it (the pointer
    /// moving over the window) pushes the surface aside, takes the water
    /// along with it and lets a little colour into it. A stone dropped into
    /// it (a click) makes the surface bob at one place for a moment, which
    /// sends out a few rings. Places are given as shares of the box around
    /// the water: 0 to 1 across and 0 to 1 down.
    ///
    /// Touches may come from one thread (the window's) while Advance runs on
    /// another. When the rings are too faint to see and the colour is gone
    /// the water is at rest, and the window stops drawing until it is touched
    /// again, so a window left open costs nothing.
    ///
    /// Plain C#, no WPF and no ArcGIS types, so it is tested outside ArcGIS
    /// Pro (claude_tests/RipplesTest).
    /// </summary>
    internal sealed class RippleEngine
    {
        /// <summary>The time one step of the water stands for.</summary>
        public const double StepSeconds = 1.0 / 60.0;

        /// <summary>Cells of the surface along the long side of the box.</summary>
        public const int WaveCells = 280;

        /// <summary>Cells of the body of the water along the long side of the box.</summary>
        public const int WaterCells = 160;

        /// <summary>Steps of the surface for each step of the water: how fast a ring travels.</summary>
        public int WaveStepsEach = RippleSettings.UsualWaveSteps;

        // ---- the stick
        /// <summary>Push on the surface for each cell the stick travels.</summary>
        public float StickWave = 0.050f;

        /// <summary>Size of that push, in cells of the surface.</summary>
        public float StickWaveSize = 1.7f;

        /// <summary>Reach of the stick in the water, in its cells.</summary>
        public float StickReach = 3.0f;

        /// <summary>How firmly the stick takes the water with it, 0 to 1.</summary>
        public float StickHold = 0.35f;

        /// <summary>The fastest the stick can move the water, in cells for each step.
        /// Kept low: a stick is thin, and water thrown along with it takes
        /// all its colour to the end of the stroke and leaves none behind to
        /// swirl.</summary>
        public float StickFastest = 0.5f;

        /// <summary>The eddies a stick sheds behind it, to one side and then
        /// the other: how fast each turns, as a share of the speed the stick
        /// gives the water.</summary>
        public float StickEddy = 1.5f;

        /// <summary>Size of an eddy, in cells of the water.</summary>
        public float StickEddySize = 3.6f;

        /// <summary>Cells of water the stick travels between one eddy and the
        /// next, which is on the other side.</summary>
        public float StickEddyEvery = 9f;

        /// <summary>Colour let into the water for each cell the stick travels.</summary>
        public float StickColour = 0.20f;

        // ---- the deep stroke (the right button held down while the pointer moves)
        /// <summary>How many times as hard a deep stroke pushes the surface
        /// for each cell it travels as the stick does. Jeff Jenness asked for
        /// a stroke that does to the water what the moving pointer does, "but
        /// with the depth of the left-click rock drop" (30 December 2026).
        ///
        /// The number is measured, not reasoned (30 December 2026). What was
        /// set against each other is the hollow a stone makes and the furrow
        /// of a stroke across three tenths of the pond, each before any ring
        /// has come back from the bank. With 4.8 here a quick stroke (0.15
        /// and 0.4 seconds) made a furrow 0.53 to 0.69 as deep as the hollow,
        /// at five places of the dial for the speed of the rings; so with
        /// 8.5 it is 0.94 to 1.22 as deep, and 0.99 with no dial touched.
        /// The stick's own furrow is about a seventeenth as deep.
        ///
        /// A stroke is a line, many stones long, so a long one puts far more
        /// into the pond than a stone does: six seconds of going round and
        /// round with it leaves the pond rougher than stones dropped five to
        /// the second. If that is too much, this is the number to lower.</summary>
        public float DeepWave = 8.5f;

        /// <summary>Size of the push of a deep stroke, in cells of the
        /// surface: the size of the place a stone makes bob (StoneSize), so
        /// that the furrow is as wide as a stone's hollow as well as as deep.</summary>
        public float DeepSize = 2.4f;

        // ---- the stone
        /// <summary>Strength of the bobbing a stone starts.</summary>
        public float StoneWave = 0.60f;

        /// <summary>Size of the place that bobs, in cells of the surface.</summary>
        public float StoneSize = 2.4f;

        /// <summary>Steps of the surface in one bob: the distance between rings.</summary>
        public float StonePeriod = 16f;

        /// <summary>Steps of the surface over which the bobbing dies down.</summary>
        public float StoneFade = 22f;

        /// <summary>Steps of the surface after which a stone is done.</summary>
        public int StoneLife = 64;

        // ---- rain
        /// <summary>The most drops of rain that fall on the water in a second of its time.</summary>
        public const double RainMost = 12.0;

        /// <summary>How large a drop of rain is, against the stone of a click
        /// (1): the least and the most. Chosen by eye (RipplesTest "look",
        /// 28 December 2026): at 0.18 to 0.40 the rain could hardly be seen,
        /// and at 0.35 to 0.80 the pond was all chop within six seconds.</summary>
        public const double RainLeast = 0.28, RainLargest = 0.58;

        // ---- colour and rest
        /// <summary>Colours passed for each second of time.</summary>
        public double HueBySecond = 1.0 / 5.0;

        /// <summary>Colours passed while the stick crosses the box once.</summary>
        public double HueByPath = 0.70;

        /// <summary>A slope of the surface below this cannot be seen.</summary>
        public float SlopeQuiet = 0.003f;

        /// <summary>Colour below this cannot be seen.</summary>
        public float ColourQuiet = 0.004f;

        /// <summary>The colours the stick stirs up, one after another: the
        /// earth tones of a pond's own bed and banks. The first draft had
        /// pastels here (sea foam, sky, lavender, rose), which Jeff Jenness
        /// found gave "the impression of some kind of chemical in the water"
        /// (28 December 2026).</summary>
        internal static readonly float[][] Calm =
        {
            new[] { 0.76f, 0.66f, 0.47f },      // silt
            new[] { 0.71f, 0.53f, 0.32f },      // clay
            new[] { 0.50f, 0.38f, 0.25f },      // peat
            new[] { 0.52f, 0.52f, 0.28f },      // olive
            new[] { 0.38f, 0.49f, 0.29f },      // moss
            new[] { 0.62f, 0.63f, 0.45f },      // reed
        };

        private struct Touch
        {
            public bool Stone;
            public bool Deep;           // a stroke with the right button: the surface is pushed as deep as a stone pushes it
            public double U0, V0, U1, V1, Seconds, Size;
        }

        private struct Stone
        {
            public float X, Y, Size;
            public float Soft;          // how hard it pushes: 1 for the stone of a click, RainSoft for a drop of rain
            public int Age;
        }

        private readonly object _gate = new object();
        private readonly List<Touch> _touches = new List<Touch>();
        private readonly List<Stone> _stones = new List<Stone>();
        private double _owed, _hue, _travelled;
        private bool _left;
        private double _nextEddy;
        private readonly Random _chance = new Random(1946);
        private bool _still;
        private volatile bool _atRest = true;
        private volatile RippleSettings _settings = RippleSettings.Usual;
        private RippleSettings _applied = RippleSettings.Usual;     // the dials the water was last set by
        private float _pushScale = 1f, _bobScale = 1f, _stoneSlower = 1f, _colourFactor = 1f, _swirlFactor = 1f, _rainSoft = 1f;
        private volatile float _rain;                               // drops a second
        private double _rainDue;                                    // what is left of the wait for the next drop, counted in drops
        private readonly Random _rainChance = new Random(1987);     // a chance of its own: water without rain is not changed by it

        /// <summary>
        /// Rain (Jeff Jenness, 28 December 2026: "If rain is turned on, let's
        /// make random splashes over the pond. The louder they make the
        /// volumn, the more splashes"): how many drops fall on the water in
        /// a second of its time; none as usual, RainMost at most. Each drop
        /// is a small stone at a place of chance, and the time from one to
        /// the next is of chance too, so that they come as rain does: now two
        /// together, now none for a while. While it rains the water is never
        /// at rest. This may be set from any thread; the thread that steps
        /// the water takes it up at its next step.
        /// </summary>
        public double Rain
        {
            get => _rain;
            set
            {
                float rain = double.IsNaN(value) || value <= 0.0 ? 0f : (float)Math.Min(RainMost, value);
                lock (_gate)
                {
                    _rain = rain;
                    if (rain > 0f) _atRest = false;
                }
            }
        }

        /// <summary>The drops a second for a place of the slider of the
        /// rain's loudness (0 to 1): the louder, the more, in proportion.</summary>
        public static double RainFor(double volume) =>
            double.IsNaN(volume) ? 0.0 : RainMost * Math.Max(0.0, Math.Min(1.0, volume));

        /// <summary>Drops of rain that have fallen since the water was made.</summary>
        public long RainDrops { get; private set; }

        /// <summary>For tests only: told of each drop of rain, where it fell
        /// (across and down, 0 to 1) and how large it was.</summary>
        internal Action<double, double, double> RainFell;

        /// <summary>
        /// The dials. A new set is taken up at the next step of the water,
        /// by the thread that steps it, so this may be set from any thread.
        /// Water that is moving goes on as it is, under the new numbers.
        /// </summary>
        public RippleSettings Settings
        {
            get => _settings;
            set => _settings = value ?? RippleSettings.Usual;
        }

        /// <summary>Sets the water by a set of dials.</summary>
        private void Apply(RippleSettings s)
        {
            _applied = s;
            WaveStepsEach = s.WaveSteps;
            float speed2 = (float)s.Speed2;
            if (speed2 != Waves.Speed2 && Waves.Speed2 > 0f)
            {
                // The surface keeps its motion as the rise of each cell in one of its own steps. A ring
                // that travels rises that much the faster as it travels faster; so the motion is brought
                // to the new speed with it. A ring already on the water then goes on as the same ring,
                // faster or slower. Left as it was, the motion would send a part of every ring back the
                // way it came.
                float by = MathF.Sqrt(speed2 / Waves.Speed2);
                float[] v = Waves.V;
                for (int c = 0; c < v.Length; c++) v[c] *= by;
            }
            Waves.Speed2 = speed2;
            Waves.Keep = (float)s.WaveKeep;
            Waves.Level = (float)s.WaveLevel;
            _pushScale = (float)s.PushScale;
            _bobScale = (float)s.BobScale;
            _stoneSlower = (float)s.StoneSlower;
            _rainSoft = (float)s.RainSoft;
            Water.ColourKeep = (float)s.ColourKeep;
            Water.Thin = (float)s.Thin;
            _colourFactor = (float)s.ColourFactor;
            _swirlFactor = (float)s.SwirlFactor;
        }

        /// <summary>The outline of the water.</summary>
        public PondShape Shape { get; }

        /// <summary>The surface.</summary>
        public WaveField Waves { get; }

        /// <summary>The body of the water.</summary>
        public FluidField Water { get; }

        /// <summary>Steps taken since the water was made.</summary>
        public int Steps { get; private set; }

        /// <summary>True while there is nothing to see moving: flat, still and clear.</summary>
        public bool AtRest => _atRest;

        public RippleEngine(PondShape shape)
        {
            Shape = shape ?? throw new ArgumentNullException(nameof(shape));
            Waves = new WaveField(shape, WaveCells);
            Water = new FluidField(shape, WaterCells);
        }

        /// <summary>The stick moved from one place to another.</summary>
        /// <param name="seconds">How long the move took.</param>
        /// <param name="deep">A deep stroke: the water is moved and coloured
        /// as by the stick, and the surface is pushed as deep as a stone
        /// pushes it (DeepWave, DeepSize).</param>
        public void Stir(double u0, double v0, double u1, double v1, double seconds, bool deep = false)
        {
            if (double.IsNaN(u0 + v0 + u1 + v1 + seconds)) return;
            if (u0 == u1 && v0 == v1) return;           // a stick held where it is moves no water, and wakes none
            lock (_gate)
            {
                if (_touches.Count > 2000) return;      // nobody is stepping the water: do not pile them up
                _touches.Add(new Touch { U0 = u0, V0 = v0, U1 = u1, V1 = v1, Seconds = seconds, Deep = deep });
                _atRest = false;
            }
        }

        /// <summary>A stone was dropped.</summary>
        /// <param name="size">1 for an ordinary stone; more for a larger one.</param>
        public void Drop(double u, double v, double size = 1.0)
        {
            if (double.IsNaN(u + v + size)) return;
            lock (_gate)
            {
                if (_touches.Count > 2000) return;
                _touches.Add(new Touch { Stone = true, U0 = u, V0 = v, Size = Math.Min(3.0, Math.Max(0.3, size)) });
                _atRest = false;
            }
        }

        /// <summary>Asks for the water to be made flat, still and clear at its next step.</summary>
        public void Still()
        {
            lock (_gate)
            {
                _still = true;
                _atRest = false;
            }
        }

        /// <summary>
        /// Lets time pass. The water is stepped as many times as the time
        /// calls for, three at most, so a slow computer shows slower water
        /// and never falls further and further behind.
        /// </summary>
        /// <returns>True while the water is not at rest.</returns>
        public bool Advance(double seconds)
        {
            for (int steps = Owe(seconds); steps > 0; steps--) StepOnce();
            return !_atRest;
        }

        /// <summary>
        /// How many steps of the water a stretch of time calls for, three at
        /// most. The steps themselves are left to the caller (StepOnce for
        /// each), who may want a picture of the water after every one.
        /// </summary>
        public int Owe(double seconds)
        {
            if (double.IsNaN(seconds) || seconds < 0.0) seconds = 0.0;
            if (seconds > 0.1) seconds = 0.1;
            _owed += seconds;
            int steps = 0;
            while (_owed >= StepSeconds * 0.5 && steps < 3)
            {
                _owed -= StepSeconds;
                steps++;
            }
            if (_owed >= StepSeconds) _owed = 0.0;
            return steps;
        }

        /// <summary>One step of the water, whatever the time.</summary>
        public void StepOnce()
        {
            Touch[] now = null;
            bool still;
            lock (_gate)
            {
                if (_touches.Count > 0)
                {
                    now = _touches.ToArray();
                    _touches.Clear();
                }
                still = _still;
                _still = false;
            }
            Steps++;
            RippleSettings dials = _settings;
            if (!ReferenceEquals(dials, _applied)) Apply(dials);
            if (still)
            {
                Waves.Clear();
                Water.Clear();
                _stones.Clear();
                lock (_gate)
                {
                    if (_touches.Count == 0 && _rain <= 0f) _atRest = true;
                }
                return;
            }
            if (now != null)
            {
                foreach (Touch t in now)
                {
                    if (t.Stone)
                    {
                        _stones.Add(new Stone
                        {
                            X = (float)(t.U0 * Waves.Nx + 0.5),
                            Y = (float)(t.V0 * Waves.Ny + 0.5),
                            Size = (float)t.Size,
                            Soft = 1f,
                        });
                    }
                    else
                    {
                        Stick(t);
                    }
                }
            }
            float rain = _rain;
            if (rain > 0f)
            {
                // The wait for the next drop is counted in drops: with twelve drops a second, a step of
                // the water uses up a fifth of a drop of it. Each wait is drawn anew.
                _rainDue -= rain * StepSeconds;
                for (int fell = 0; _rainDue <= 0.0 && fell < 4; fell++)
                {
                    _rainDue -= Math.Log(1.0 - _rainChance.NextDouble());
                    for (int tries = 0; tries < 24; tries++)
                    {
                        double u = _rainChance.NextDouble(), v = _rainChance.NextDouble();
                        if (Shape.Depth(u * Shape.Width, v * Shape.Height) <= 0.0) continue;     // on the bank: another place
                        double size = RainLeast + (RainLargest - RainLeast) * _rainChance.NextDouble();
                        _stones.Add(new Stone
                        {
                            X = (float)(u * Waves.Nx + 0.5),
                            Y = (float)(v * Waves.Ny + 0.5),
                            Size = (float)size,
                            Soft = _rainSoft,
                        });
                        RainDrops++;
                        RainFell?.Invoke(u, v, size);
                        break;
                    }
                }
                if (_rainDue < 0.0) _rainDue = 0.0;     // more were due than a step may drop: they are let go
            }
            else
            {
                _rainDue = 0.0;         // when it begins to rain, the first drop falls at once
            }
            for (int sub = 0; sub < WaveStepsEach; sub++)
            {
                for (int k = _stones.Count - 1; k >= 0; k--)
                {
                    Stone s = _stones[k];
                    // With slower steps of the surface a stone bobs for more of them, and each bob pushes
                    // less: the rings come out as far apart and as high as ever (RippleSettings).
                    float bob = _bobScale * StoneWave * MathF.Sqrt(s.Size) * s.Soft
                        * MathF.Sin(2f * MathF.PI * s.Age / (StonePeriod * _stoneSlower)) * MathF.Exp(-s.Age / (StoneFade * _stoneSlower));
                    Waves.Push(s.X, s.Y, StoneSize * MathF.Sqrt(s.Size), bob);
                    s.Age++;
                    if (s.Age >= StoneLife * _stoneSlower) _stones.RemoveAt(k); else _stones[k] = s;
                }
                Waves.Step();
            }
            Water.Step();
            _hue += HueBySecond * StepSeconds;

            if ((Steps & 7) == 0 && _stones.Count == 0 && rain <= 0f
                && Waves.Motion() < SlopeQuiet && Waves.Slopes() < SlopeQuiet && Water.Colour() < ColourQuiet)
            {
                lock (_gate)
                {
                    if (_touches.Count == 0 && !_still && _rain <= 0f)
                    {
                        Waves.Clear();
                        Water.Clear();
                        _atRest = true;
                    }
                }
            }
        }

        /// <summary>The stick along one stretch of its path.</summary>
        private void Stick(Touch t)
        {
            // the surface: a push at every cell or so of the path
            float x0 = (float)(t.U0 * Waves.Nx + 0.5), y0 = (float)(t.V0 * Waves.Ny + 0.5);
            float x1 = (float)(t.U1 * Waves.Nx + 0.5), y1 = (float)(t.V1 * Waves.Ny + 0.5);
            float length = MathF.Sqrt((x1 - x0) * (x1 - x0) + (y1 - y0) * (y1 - y0));
            int n = Math.Min(400, Math.Max(1, (int)Math.Ceiling(length / 0.75f)));
            float each = _pushScale * StickWave * (t.Deep ? DeepWave : 1f) * length / n;
            float pushSize = t.Deep ? DeepSize : StickWaveSize;
            for (int k = 1; k <= n; k++)
            {
                float f = k / (float)n;
                Waves.Push(x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, pushSize, each);
            }

            // the water: taken along at the speed of the stick, with a little colour let in
            x0 = (float)(t.U0 * Water.Nx + 0.5);
            y0 = (float)(t.V0 * Water.Ny + 0.5);
            x1 = (float)(t.U1 * Water.Nx + 0.5);
            y1 = (float)(t.V1 * Water.Ny + 0.5);
            length = MathF.Sqrt((x1 - x0) * (x1 - x0) + (y1 - y0) * (y1 - y0));
            float perStep = (float)(StepSeconds / Math.Min(0.1, Math.Max(0.004, t.Seconds)));
            float vx = (x1 - x0) * perStep, vy = (y1 - y0) * perStep;
            float speed = MathF.Sqrt(vx * vx + vy * vy);
            if (speed > StickFastest)
            {
                vx *= StickFastest / speed;
                vy *= StickFastest / speed;
                speed = StickFastest;
            }
            float acrossX = speed > 1e-6f ? -vy / speed : 0f, acrossY = speed > 1e-6f ? vx / speed : 0f;
            n = Math.Min(300, Math.Max(1, (int)Math.Ceiling(length / 0.75f)));
            float tint = _colourFactor * StickColour * length / n;
            ColourAt(_hue, out float red, out float green, out float blue);
            for (int k = 1; k <= n; k++)
            {
                float f = k / (float)n;
                float x = x0 + (x1 - x0) * f, y = y0 + (y1 - y0) * f;
                Water.Stir(x, y, vx, vy, StickReach, StickHold);
                if (tint > 0f) Water.Tint(x, y, StickReach * 0.9f, tint, red, green, blue);
                _travelled += length / n;
                if (_travelled >= _nextEddy)
                {
                    // an eddy beside the path, turning so that the water between the two rows follows the stick;
                    // no two are quite the same size or quite as far apart
                    _travelled = 0.0;
                    _nextEddy = StickEddyEvery * (0.65 + 0.7 * _chance.NextDouble());
                    _left = !_left;
                    float side = _left ? 1f : -1f;
                    float size = StickEddySize * (0.75f + 0.5f * (float)_chance.NextDouble());
                    float turn = side * _swirlFactor * StickEddy * speed / (0.6f * size);
                    if (turn != 0f) Water.Swirl(x + acrossX * side * size * 0.6f, y + acrossY * side * size * 0.6f, size, turn);
                }
            }
            double du = t.U1 - t.U0, dv = t.V1 - t.V0;
            _hue += HueByPath * Math.Sqrt(du * du + dv * dv);
        }

        /// <summary>The calm colour at a place along the round of colours:
        /// 0 is the first, 1 the second, and so on round again.</summary>
        internal static void ColourAt(double place, out float red, out float green, out float blue)
        {
            int n = Calm.Length;
            double p = place % n;
            if (p < 0) p += n;
            int a = (int)p % n, b = (a + 1) % n;
            float t = (float)(p - Math.Floor(p));
            t = t * t * (3f - 2f * t);
            red = Calm[a][0] + (Calm[b][0] - Calm[a][0]) * t;
            green = Calm[a][1] + (Calm[b][1] - Calm[a][1]) * t;
            blue = Calm[a][2] + (Calm[b][2] - Calm[a][2]) * t;
        }
    }
}
