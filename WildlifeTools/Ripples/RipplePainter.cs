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
using System.Threading.Tasks;

namespace WildlifeTools.Ripples
{
    /// <summary>
    /// Paints the water of the Ripples window into a picture of a given size.
    ///
    /// What lies under the water (a picture of the map, or a plain bed when
    /// there is none) is seen through it: bent a little where the surface
    /// slopes, tinted by the water itself, veiled by the colour the stick has
    /// let in, and lit from the upper left, so that the side of a ring that
    /// faces the light is bright and the other side dark. Outside the outline
    /// of the water the picture is left clear.
    ///
    /// Pixels are whole numbers of the form alpha, red, green, blue (the
    /// Pbgra32 form of WPF: colour already multiplied by alpha). Plain C#, no
    /// WPF and no ArcGIS types, so it is tested outside ArcGIS Pro
    /// (claude_tests/RipplesTest).
    /// </summary>
    internal sealed class RipplePainter
    {
        /// <summary>Size of the picture, in pixels.</summary>
        public readonly int Width, Height;

        // ---- how the water looks
        /// <summary>How far what is under the water is shifted by a slope of
        /// 1, in cells of the surface.</summary>
        public float Refract = 9f;

        /// <summary>The colour of the water itself, and how much of it lies
        /// over what is under the water (0 to 1).</summary>
        public float WaterRed = 62f, WaterGreen = 96f, WaterBlue = 74f, WaterVeil = 0.26f;

        /// <summary>The most the colour let in by the stick can hide (0 to 1),
        /// and the amount of colour that hides half of that.</summary>
        public float ColourVeil = 0.80f, ColourHalf = 0.18f;

        /// <summary>The light: how strongly a slope catches it, how much it
        /// brightens and darkens, where the glint begins, how fast it
        /// brightens and the most it adds (of 255). The glint is kept soft:
        /// a hard white one looks like metal, not water.</summary>
        public float LightGain = 2.8f, Shade = 0.26f, GlintFrom = 0.22f, GlintGain = 300f, GlintMost = 80f;

        /// <summary>The bed when there is no picture: its colour at the top
        /// and at the bottom.</summary>
        public float BedTopRed = 78f, BedTopGreen = 100f, BedTopBlue = 70f,
            BedLowRed = 40f, BedLowGreen = 60f, BedLowBlue = 46f;

        private const float LightX = 0.6f, LightY = 0.8f;
        private const float RimDark = 0.78f, RimShare = 0.035f;

        private readonly byte[] _cover, _rim;
        private readonly int[] _from, _to;
        private readonly int[] _wi, _fi;
        private readonly float[] _wt, _ft;
        private readonly int _waveNx, _waveNy, _waterNx, _waterNy, _waveRow, _waterRow;
        private ParallelOptions _options;
        private Rows[] _rows;       // the working rows of each thread that paints
        private int _threads;
        private float[] _keptGx, _keptGy, _keptR, _keptG, _keptB, _keptD;   // the water as it was kept, for the blur
        private bool _kept;
        private float _veilNow, _colourVeilNow;     // WaterVeil and ColourVeil as the dial "map showing through" has them for this picture

        /// <summary>
        /// How many threads paint at once, 1 to 8. Each takes every so-many-th
        /// row of the picture, so that the threads have equal shares of a
        /// circle. More threads make a picture sooner but cost more processor
        /// time in all, because each has to be woken for a few thousandths of
        /// a second of work: see the "cost" mode of claude_tests/RipplesTest
        /// for what each number costs. Not to be changed while a picture is
        /// being painted.
        /// </summary>
        public int Threads
        {
            get => _threads;
            set
            {
                _threads = Math.Min(8, Math.Max(1, value));
                _options = new ParallelOptions { MaxDegreeOfParallelism = _threads };
                _rows = new Rows[_threads];
                for (int k = 0; k < _threads; k++) _rows[k] = new Rows(_waveRow, _waterRow);
            }
        }

        /// <summary>The number of threads a new picture is painted with: a
        /// quarter of the computer at most, and never more than three. The
        /// rest is for ArcGIS Pro. Six were tried on 28 December 2026: the
        /// picture was done sooner (4.2 thousandths of a second on the clock
        /// against 7.5) but the window took a third more of the computer.</summary>
        public static int UsualThreads => Math.Min(3, Math.Max(1, Environment.ProcessorCount / 4));

        private sealed class Rows
        {
            public readonly float[] Gx, Gy, R, G, B, D;

            public Rows(int wave, int water)
            {
                Gx = new float[wave];
                Gy = new float[wave];
                R = new float[water];
                G = new float[water];
                B = new float[water];
                D = new float[water];
            }
        }

        public RipplePainter(PondShape shape, int width, int height, RippleEngine engine)
        {
            if (shape == null) throw new ArgumentNullException(nameof(shape));
            if (engine == null) throw new ArgumentNullException(nameof(engine));
            Width = Math.Max(16, width);
            Height = Math.Max(16, height);
            _waveNx = engine.Waves.Nx;
            _waveNy = engine.Waves.Ny;
            _waterNx = engine.Water.Nx;
            _waterNy = engine.Water.Ny;
            _waveRow = engine.Waves.Stride;
            _waterRow = engine.Water.Stride;
            Threads = UsualThreads;

            _cover = new byte[Width * Height];
            _rim = new byte[Width * Height];
            _from = new int[Height];
            _to = new int[Height];
            double perUnit = Width / shape.Width;                   // pixels in one unit of the outline
            double rimWide = RimShare * Math.Min(Width, Height);
            for (int y = 0; y < Height; y++)
            {
                int from = Width, to = 0;
                for (int x = 0; x < Width; x++)
                {
                    double depth = shape.Depth((x + 0.5) * shape.Width / Width, (y + 0.5) * shape.Height / Height) * perUnit;
                    double cover = Math.Min(1.0, Math.Max(0.0, depth + 0.5));
                    if (cover <= 0.0) continue;
                    _cover[y * Width + x] = (byte)Math.Round(cover * 255.0);
                    double t = Math.Min(1.0, Math.Max(0.0, depth / rimWide));
                    t = t * t * (3.0 - 2.0 * t);
                    _rim[y * Width + x] = (byte)Math.Round(255.0 * (RimDark + (1.0 - RimDark) * t));
                    if (x < from) from = x;
                    to = x + 1;
                }
                _from[y] = Math.Min(from, to);
                _to[y] = to;
            }

            _wi = new int[Width];
            _wt = new float[Width];
            _fi = new int[Width];
            _ft = new float[Width];
            for (int x = 0; x < Width; x++)
            {
                float w = (x + 0.5f) / Width * _waveNx + 0.5f;
                _wi[x] = Math.Min(_waveNx, (int)w);
                _wt[x] = w - _wi[x];
                float f = (x + 0.5f) / Width * _waterNx + 0.5f;
                _fi[x] = Math.Min(_waterNx, (int)f);
                _ft[x] = f - _fi[x];
            }
        }

        /// <summary>True when the picture is of this water's grids.</summary>
        public bool Fits(RippleEngine engine)
        {
            return engine != null && engine.Waves.Nx == _waveNx && engine.Waves.Ny == _waveNy
                && engine.Water.Nx == _waterNx && engine.Water.Ny == _waterNy;
        }

        /// <summary>How much of a pixel is water, 0 to 255.</summary>
        public byte Cover(int x, int y) => _cover[y * Width + x];

        /// <summary>Paints the water as it is now. One picture at a time:
        /// the threads' working rows belong to the painter.</summary>
        /// <param name="bed">What is under the water: a picture of Width by
        /// Height pixels, or null for a plain bed.</param>
        /// <param name="dest">Width times Height pixels to paint into.</param>
        public void Paint(RippleEngine engine, int[] bed, int[] dest)
        {
            if (!Fits(engine)) throw new ArgumentException("The picture was made for other water.", nameof(engine));
            if (dest == null || dest.Length < Width * Height) throw new ArgumentException("The picture is too small.", nameof(dest));
            WaveField waves = engine.Waves;
            FluidField water = engine.Water;
            waves.Slopes();
            Look(engine.Settings);
            From(waves.Gx, waves.Gy, waves.Stride, water.R, water.G, water.B, water.D, water.Stride, bed, dest);
        }

        /// <summary>How much of what is under the water shows, as the dials have it.</summary>
        private void Look(RippleSettings dials)
        {
            _veilNow = dials.WaterVeil(WaterVeil);
            _colourVeilNow = dials.ColourVeil(ColourVeil);
        }

        /// <summary>
        /// Keeps the water as it is now, for a picture of the mean of this
        /// and the water as it will be a step later (PaintMean): a little
        /// motion blur. What is kept is what a picture is painted from: the
        /// slopes of the surface and the colour in the water.
        /// </summary>
        public void Keep(RippleEngine engine)
        {
            if (!Fits(engine)) throw new ArgumentException("The picture was made for other water.", nameof(engine));
            WaveField waves = engine.Waves;
            FluidField water = engine.Water;
            waves.Slopes();
            if (_keptGx == null)
            {
                _keptGx = new float[waves.Gx.Length];
                _keptGy = new float[waves.Gy.Length];
                _keptR = new float[water.R.Length];
                _keptG = new float[water.G.Length];
                _keptB = new float[water.B.Length];
                _keptD = new float[water.D.Length];
            }
            Array.Copy(waves.Gx, _keptGx, _keptGx.Length);
            Array.Copy(waves.Gy, _keptGy, _keptGy.Length);
            Array.Copy(water.R, _keptR, _keptR.Length);
            Array.Copy(water.G, _keptG, _keptG.Length);
            Array.Copy(water.B, _keptB, _keptB.Length);
            Array.Copy(water.D, _keptD, _keptD.Length);
            _kept = true;
        }

        /// <summary>
        /// Paints the mean of the water as it was kept and as it is now: one
        /// picture, blurred a little along the water's motion. With nothing
        /// kept, the water as it is now.
        ///
        /// The first blur (28 December 2026) painted a picture after each of
        /// the two steps and took the mean of the pictures. That cost a
        /// second painting, so thirty pictures a second with blur took as
        /// much of the computer as sixty without. This one takes the mean of
        /// what a picture is painted from and paints once.
        /// </summary>
        public void PaintMean(RippleEngine engine, int[] bed, int[] dest)
        {
            if (!_kept)
            {
                Paint(engine, bed, dest);
                return;
            }
            if (!Fits(engine)) throw new ArgumentException("The picture was made for other water.", nameof(engine));
            if (dest == null || dest.Length < Width * Height) throw new ArgumentException("The picture is too small.", nameof(dest));
            WaveField waves = engine.Waves;
            FluidField water = engine.Water;
            waves.Slopes();
            Halve(_keptGx, waves.Gx);
            Halve(_keptGy, waves.Gy);
            Halve(_keptR, water.R);
            Halve(_keptG, water.G);
            Halve(_keptB, water.B);
            Halve(_keptD, water.D);
            _kept = false;      // what was kept is now the mean, and of no further use
            Look(engine.Settings);
            From(_keptGx, _keptGy, waves.Stride, _keptR, _keptG, _keptB, _keptD, water.Stride, bed, dest);
        }

        private static void Halve(float[] kept, float[] now)
        {
            for (int i = 0; i < kept.Length; i++) kept[i] = 0.5f * (kept[i] + now[i]);
        }

        /// <summary>Paints from slopes of the surface and colour in the water.</summary>
        private void From(float[] gx, float[] gy, int waveRow, float[] red, float[] green, float[] blue, float[] much, int waterRow,
            int[] bed, int[] dest)
        {
            if (bed != null && bed.Length != Width * Height) bed = null;
            int threads = _threads, height = Height;
            Rows[] all = _rows;
            if (threads == 1)
            {
                for (int y = 0; y < height; y++) Row(y, all[0], gx, gy, waveRow, waterRow, red, green, blue, much, bed, dest);
                return;
            }
            Parallel.For(0, threads, _options, k =>
            {
                Rows rows = all[k];
                for (int y = k; y < height; y += threads) Row(y, rows, gx, gy, waveRow, waterRow, red, green, blue, much, bed, dest);
            });
        }

        private void Row(int y, Rows rows, float[] gx, float[] gy, int waveRow, int waterRow, float[] red, float[] green, float[] blue,
            float[] much, int[] bed, int[] dest)
        {
            int width = Width, o = y * width;
            int from = _from[y], to = _to[y];
            for (int x = 0; x < from; x++) dest[o + x] = 0;
            for (int x = to; x < width; x++) dest[o + x] = 0;
            if (to <= from) return;

            // the two rows of each grid that this row of pixels lies between, blended once for the whole row
            float w = (y + 0.5f) / Height * _waveNy + 0.5f;
            int j = Math.Min(_waveNy, (int)w);
            float t = w - j;
            int a = j * waveRow, b = a + waveRow;
            float[] rowGx = rows.Gx, rowGy = rows.Gy;
            for (int i = 0; i < rowGx.Length; i++)
            {
                rowGx[i] = gx[a + i] + (gx[b + i] - gx[a + i]) * t;
                rowGy[i] = gy[a + i] + (gy[b + i] - gy[a + i]) * t;
            }
            w = (y + 0.5f) / Height * _waterNy + 0.5f;
            j = Math.Min(_waterNy, (int)w);
            t = w - j;
            a = j * waterRow;
            b = a + waterRow;
            float[] rowR = rows.R, rowG = rows.G, rowB = rows.B, rowD = rows.D;
            for (int i = 0; i < rowR.Length; i++)
            {
                rowR[i] = red[a + i] + (red[b + i] - red[a + i]) * t;
                rowG[i] = green[a + i] + (green[b + i] - green[a + i]) * t;
                rowB[i] = blue[a + i] + (blue[b + i] - blue[a + i]) * t;
                rowD[i] = much[a + i] + (much[b + i] - much[a + i]) * t;
            }

            float bend = Refract * width / _waveNx;
            float xLast = width - 1.001f, yLast = Height - 1.001f;
            float down = Height > 1 ? y / (float)(Height - 1) : 0f;
            float bedR = BedTopRed + (BedLowRed - BedTopRed) * down, bedG = BedTopGreen + (BedLowGreen - BedTopGreen) * down,
                bedB = BedTopBlue + (BedLowBlue - BedTopBlue) * down;
            float veil = _veilNow, most = _colourVeilNow, half = ColourHalf, gain = LightGain, shade = Shade,
                glintFrom = GlintFrom, glintGain = GlintGain, glintMost = GlintMost;

            for (int x = from; x < to; x++)
            {
                int cover = _cover[o + x];
                if (cover == 0)
                {
                    dest[o + x] = 0;
                    continue;
                }
                int wi = _wi[x];
                float wt = _wt[x];
                float sx = rowGx[wi] + (rowGx[wi + 1] - rowGx[wi]) * wt;
                float sy = rowGy[wi] + (rowGy[wi + 1] - rowGy[wi]) * wt;

                // what is under the water, seen a little to one side where the surface slopes
                float r, g, bl;
                if (bed != null)
                {
                    float fx = x + sx * bend, fy = y + sy * bend;
                    if (fx < 0f) fx = 0f; else if (fx > xLast) fx = xLast;
                    if (fy < 0f) fy = 0f; else if (fy > yLast) fy = yLast;
                    int xi = (int)fx, yi = (int)fy;
                    uint ax = (uint)((fx - xi) * 256f), ay = (uint)((fy - yi) * 256f);
                    int at = yi * width + xi;
                    uint c00 = (uint)bed[at], c10 = (uint)bed[at + 1], c01 = (uint)bed[at + width], c11 = (uint)bed[at + width + 1];
                    uint rbTop = (((c00 & 0xFF00FFu) * (256u - ax) + (c10 & 0xFF00FFu) * ax) >> 8) & 0xFF00FFu;
                    uint gTop = (((c00 & 0x00FF00u) * (256u - ax) + (c10 & 0x00FF00u) * ax) >> 8) & 0x00FF00u;
                    uint rbLow = (((c01 & 0xFF00FFu) * (256u - ax) + (c11 & 0xFF00FFu) * ax) >> 8) & 0xFF00FFu;
                    uint gLow = (((c01 & 0x00FF00u) * (256u - ax) + (c11 & 0x00FF00u) * ax) >> 8) & 0x00FF00u;
                    uint rb = ((rbTop * (256u - ay) + rbLow * ay) >> 8) & 0xFF00FFu;
                    uint gg = ((gTop * (256u - ay) + gLow * ay) >> 8) & 0x00FF00u;
                    r = (rb >> 16) & 0xFFu;
                    g = gg >> 8;
                    bl = rb & 0xFFu;
                }
                else
                {
                    r = bedR;
                    g = bedG;
                    bl = bedB;
                }

                // the water itself
                r += (WaterRed - r) * veil;
                g += (WaterGreen - g) * veil;
                bl += (WaterBlue - bl) * veil;

                // the colour let in by the stick
                int fi = _fi[x];
                float ft = _ft[x];
                float d = rowD[fi] + (rowD[fi + 1] - rowD[fi]) * ft;
                if (d > 0.002f)
                {
                    float k = 255f / d;
                    float alpha = most * d / (d + half);
                    r += ((rowR[fi] + (rowR[fi + 1] - rowR[fi]) * ft) * k - r) * alpha;
                    g += ((rowG[fi] + (rowG[fi + 1] - rowG[fi]) * ft) * k - g) * alpha;
                    bl += ((rowB[fi] + (rowB[fi + 1] - rowB[fi]) * ft) * k - bl) * alpha;
                }

                // the light
                float s = (sx * LightX + sy * LightY) * gain;
                if (s != 0f)
                {
                    if (s > 1f) s = 1f; else if (s < -1f) s = -1f;
                    float lum = 1f + shade * s;
                    r *= lum;
                    g *= lum;
                    bl *= lum;
                    float glint = s - glintFrom;
                    if (glint > 0f)
                    {
                        glint = glint * glint * glintGain;
                        if (glint > glintMost) glint = glintMost;
                        r += glint * 0.92f;
                        g += glint * 0.97f;
                        bl += glint;
                    }
                }

                if (r < 0f) r = 0f; else if (r > 255f) r = 255f;
                if (g < 0f) g = 0f; else if (g > 255f) g = 255f;
                if (bl < 0f) bl = 0f; else if (bl > 255f) bl = 255f;
                float scale = _rim[o + x] * cover * (1f / 65025f);
                dest[o + x] = (cover << 24) | ((int)(r * scale) << 16) | ((int)(g * scale) << 8) | (int)(bl * scale);
            }
        }
    }
}
