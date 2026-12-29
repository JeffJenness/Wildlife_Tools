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
    /// The body of the water: which way it is moving at each cell of a grid,
    /// and the colour it carries with it. This is what swirls when a stick is
    /// drawn through the water.
    ///
    /// The motion is worked out after the method that Jos Stam published as
    /// "Stable fluids" (SIGGRAPH 99, pages 121-128, doi:10.1145/311535.311548): at each
    /// step the water carries its own motion and its colour along with it,
    /// each cell taking the value from where its water came from, and then
    /// the motion is corrected so that water neither piles up nor thins out
    /// anywhere. A step of that kind cannot run away, however hard the water
    /// is stirred. The code is written for this window from that description;
    /// none of it is copied from anybody's program.
    ///
    /// The edge of the water is a wall: the water outside it does not move,
    /// and the correction lets nothing through it. Speeds are in cells for
    /// each step.
    /// </summary>
    internal sealed class FluidField
    {
        /// <summary>Cells across and down, not counting the border.</summary>
        public readonly int Nx, Ny;

        /// <summary>Cells in one row of the arrays (Nx and a border cell at each end).</summary>
        public readonly int Stride;

        /// <summary>1 in the water, 0 outside it.</summary>
        public readonly float[] M;

        /// <summary>The colour in the water: D is how much of it there is,
        /// and R, G, B are its red, green and blue (0 to 1) times D.</summary>
        public float[] R, G, B, D;

        private float[] _u, _v, _u1, _v1, _r1, _g1, _b1, _d1;
        private readonly float[] _p1, _p2, _div, _share;
        private readonly int[] _shore, _shoreFirst, _shoreFrom;
        private readonly int _wet;

        /// <summary>Passes of the correction at each of its two uses in a step.</summary>
        public int Sweeps = 18;

        /// <summary>How far each pass of the correction overshoots (1 is none).</summary>
        public float Omega = 1.7f;

        /// <summary>The share of its motion the water keeps at each step.</summary>
        public float FlowKeep = UsualFlowKeep;

        /// <summary>The usual share: the water as it is when no dial of the window has been touched.</summary>
        public const float UsualFlowKeep = 0.9985f;

        /// <summary>The usual values of the two numbers below: the water as
        /// it is when no dial of the window has been touched.</summary>
        public const float UsualColourKeep = 0.9995f, UsualThin = 0.00006f;

        /// <summary>The share of its colour the water keeps at each step.</summary>
        public float ColourKeep = UsualColourKeep;

        /// <summary>Colour lost at each step whatever the amount, so that the
        /// last of it goes and does not linger for ever.</summary>
        public float Thin = UsualThin;

        /// <summary>The most colour a cell can hold.</summary>
        public float Most = 2.4f;

        /// <summary>Motion across, in cells for each step.</summary>
        public float[] U => _u;

        /// <summary>Motion down, in cells for each step.</summary>
        public float[] V => _v;

        public FluidField(PondShape shape, int cellsOnLongSide)
        {
            double cell = Math.Max(shape.Width, shape.Height) / cellsOnLongSide;
            Nx = Math.Max(8, (int)Math.Round(shape.Width / cell));
            Ny = Math.Max(8, (int)Math.Round(shape.Height / cell));
            Stride = Nx + 2;
            int n = Stride * (Ny + 2), s = Stride;
            M = new float[n];
            _u = new float[n];
            _v = new float[n];
            _u1 = new float[n];
            _v1 = new float[n];
            R = new float[n];
            G = new float[n];
            B = new float[n];
            D = new float[n];
            _r1 = new float[n];
            _g1 = new float[n];
            _b1 = new float[n];
            _d1 = new float[n];
            _p1 = new float[n];
            _p2 = new float[n];
            _div = new float[n];
            _share = new float[n];
            for (int j = 1; j <= Ny; j++)
            {
                for (int i = 1; i <= Nx; i++)
                {
                    double x = (i - 0.5) * shape.Width / Nx, y = (j - 0.5) * shape.Height / Ny;
                    M[i + j * s] = shape.Depth(x, y) > 0.0 ? 1f : 0f;
                }
            }
            // a cell of water with no water beside it cannot be corrected: it is not water
            for (int j = 1; j <= Ny; j++)
            {
                for (int i = 1; i <= Nx; i++)
                {
                    int c = i + j * s;
                    if (M[c] != 0f && M[c - 1] + M[c + 1] + M[c - s] + M[c + s] == 0f) M[c] = 0f;
                }
            }
            for (int j = 1; j <= Ny; j++)
            {
                for (int i = 1; i <= Nx; i++)
                {
                    int c = i + j * s;
                    if (M[c] == 0f) continue;
                    _wet++;
                    _share[c] = 1f / (M[c - 1] + M[c + 1] + M[c - s] + M[c + s]);
                }
            }
            // the cells just outside the water, and the water each of them touches
            var shore = new List<int>();
            var first = new List<int>();
            var from = new List<int>();
            for (int j = 0; j <= Ny + 1; j++)
            {
                for (int i = 0; i <= Nx + 1; i++)
                {
                    int c = i + j * s;
                    if (M[c] != 0f) continue;
                    int before = from.Count;
                    for (int dj = -1; dj <= 1; dj++)
                    {
                        for (int di = -1; di <= 1; di++)
                        {
                            int ii = i + di, jj = j + dj;
                            if (ii < 1 || ii > Nx || jj < 1 || jj > Ny) continue;
                            if (M[ii + jj * s] != 0f) from.Add(ii + jj * s);
                        }
                    }
                    if (from.Count > before)
                    {
                        shore.Add(c);
                        first.Add(before);
                    }
                }
            }
            first.Add(from.Count);
            _shore = shore.ToArray();
            _shoreFirst = first.ToArray();
            _shoreFrom = from.ToArray();
        }

        /// <summary>
        /// The stick: the water near the point is drawn toward the speed of
        /// the stick, the more so the nearer it is.
        /// </summary>
        /// <param name="cx">Across, in cells (cell 1 has its middle at 1).</param>
        /// <param name="cy">Down, in cells.</param>
        /// <param name="vx">Speed of the stick across, in cells for each step.</param>
        /// <param name="vy">Speed of the stick down.</param>
        /// <param name="sigma">Reach of the stick, in cells.</param>
        /// <param name="hold">How firmly the stick takes the water with it, 0 to 1.</param>
        public void Stir(float cx, float cy, float vx, float vy, float sigma, float hold)
        {
            int r = (int)Math.Ceiling(sigma * 3f);
            int i0 = Math.Max(1, (int)cx - r), i1 = Math.Min(Nx, (int)cx + r + 1);
            int j0 = Math.Max(1, (int)cy - r), j1 = Math.Min(Ny, (int)cy + r + 1);
            float inv = 1f / (2f * sigma * sigma);
            for (int j = j0; j <= j1; j++)
            {
                float dy = j - cy;
                int c = j * Stride + i0;
                for (int i = i0; i <= i1; i++, c++)
                {
                    if (M[c] == 0f) continue;
                    float dx = i - cx;
                    float w = hold * MathF.Exp(-(dx * dx + dy * dy) * inv);
                    _u[c] += (vx - _u[c]) * w;
                    _v[c] += (vy - _v[c]) * w;
                }
            }
        }

        /// <summary>
        /// An eddy: the water around the point is set turning, fastest a
        /// little way out and not at all far away. A turn of this kind piles
        /// no water up anywhere.
        /// </summary>
        /// <param name="sigma">Size of the eddy, in cells.</param>
        /// <param name="turn">How fast it turns at its middle; the sign is the way it turns.</param>
        public void Swirl(float cx, float cy, float sigma, float turn)
        {
            int r = (int)Math.Ceiling(sigma * 3f);
            int i0 = Math.Max(1, (int)cx - r), i1 = Math.Min(Nx, (int)cx + r + 1);
            int j0 = Math.Max(1, (int)cy - r), j1 = Math.Min(Ny, (int)cy + r + 1);
            float inv = 1f / (2f * sigma * sigma);
            for (int j = j0; j <= j1; j++)
            {
                float dy = j - cy;
                int c = j * Stride + i0;
                for (int i = i0; i <= i1; i++, c++)
                {
                    if (M[c] == 0f) continue;
                    float dx = i - cx;
                    float w = turn * MathF.Exp(-(dx * dx + dy * dy) * inv);
                    _u[c] -= dy * w;
                    _v[c] += dx * w;
                }
            }
        }

        /// <summary>Lets colour into the water around a point.</summary>
        /// <param name="sigma">Size of the patch, in cells.</param>
        /// <param name="amount">How much colour, at the middle.</param>
        /// <param name="red">Red, green and blue of the colour, 0 to 1.</param>
        public void Tint(float cx, float cy, float sigma, float amount, float red, float green, float blue)
        {
            int r = (int)Math.Ceiling(sigma * 3f);
            int i0 = Math.Max(1, (int)cx - r), i1 = Math.Min(Nx, (int)cx + r + 1);
            int j0 = Math.Max(1, (int)cy - r), j1 = Math.Min(Ny, (int)cy + r + 1);
            float inv = 1f / (2f * sigma * sigma);
            for (int j = j0; j <= j1; j++)
            {
                float dy = j - cy;
                int c = j * Stride + i0;
                for (int i = i0; i <= i1; i++, c++)
                {
                    if (M[c] == 0f) continue;
                    float dx = i - cx;
                    float w = amount * MathF.Exp(-(dx * dx + dy * dy) * inv);
                    float d = D[c] + w;
                    float rr = R[c] + w * red, gg = G[c] + w * green, bb = B[c] + w * blue;
                    if (d > Most)
                    {
                        float f = Most / d;
                        d = Most;
                        rr *= f;
                        gg *= f;
                        bb *= f;
                    }
                    D[c] = d;
                    R[c] = rr;
                    G[c] = gg;
                    B[c] = bb;
                }
            }
        }

        /// <summary>One step of time.</summary>
        public void Step()
        {
            Correct(_p1);
            CarryMotion();
            Correct(_p2);
            CarryColour();
            Fade();
            Shore();
        }

        /// <summary>
        /// Takes out of the motion the part that would pile water up or thin
        /// it out. The pressure that does it is found by passes over the grid,
        /// starting from the pressure found the last time.
        /// </summary>
        private void Correct(float[] p)
        {
            int s = Stride;
            float[] u = _u, v = _v, m = M, div = _div, share = _share;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] != 0f) div[c] = -0.5f * (u[c + 1] - u[c - 1] + v[c + s] - v[c - s]);
                }
            }
            // The cells are taken as the squares of a chess board: all of one colour, then all of the
            // other. A cell's four neighbours are of the other colour, so within a half pass no cell
            // waits for another. Outside the water the pressure, the share and the divergence are all
            // nothing, so a cell there stays at nothing and needs no test.
            float omega = Omega;
            for (int pass = 0; pass < Sweeps * 2; pass++)
            {
                for (int j = 1; j <= Ny; j++)
                {
                    int c = j * s + 1 + ((j + pass) & 1);
                    int last = j * s + Nx;
                    for (; c <= last; c += 2)
                    {
                        p[c] += omega * ((div[c] + p[c - 1] + p[c + 1] + p[c - s] + p[c + s]) * share[c] - p[c]);
                    }
                }
            }
            // only differences of the pressure matter: keep its mean at nothing, so it cannot drift
            double sum = 0.0;
            for (int c = 0; c < p.Length; c++)
            {
                if (m[c] != 0f) sum += p[c];
            }
            float mean = _wet > 0 ? (float)(sum / _wet) : 0f;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] != 0f) p[c] -= mean;
                }
            }
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] == 0f) continue;
                    float pc = p[c];
                    u[c] -= 0.5f * (m[c + 1] * (p[c + 1] - pc) - m[c - 1] * (p[c - 1] - pc));
                    v[c] -= 0.5f * (m[c + s] * (p[c + s] - pc) - m[c - s] * (p[c - s] - pc));
                }
            }
        }

        /// <summary>The water carries its own motion along.</summary>
        private void CarryMotion()
        {
            int s = Stride;
            float[] u = _u, v = _v, u1 = _u1, v1 = _v1, m = M;
            float xMost = Nx + 0.5f, yMost = Ny + 0.5f;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] == 0f) continue;
                    float x = i - u[c], y = j - v[c];
                    if (x < 0.5f) x = 0.5f; else if (x > xMost) x = xMost;
                    if (y < 0.5f) y = 0.5f; else if (y > yMost) y = yMost;
                    int i0 = (int)x, j0 = (int)y;
                    float tx = x - i0, ty = y - j0;
                    int a = i0 + j0 * s;
                    float w00 = (1f - tx) * (1f - ty), w10 = tx * (1f - ty), w01 = (1f - tx) * ty, w11 = tx * ty;
                    u1[c] = w00 * u[a] + w10 * u[a + 1] + w01 * u[a + s] + w11 * u[a + s + 1];
                    v1[c] = w00 * v[a] + w10 * v[a + 1] + w01 * v[a + s] + w11 * v[a + s + 1];
                }
            }
            _u = u1;
            _u1 = u;
            _v = v1;
            _v1 = v;
        }

        /// <summary>The water carries its colour along.</summary>
        private void CarryColour()
        {
            int s = Stride;
            float[] u = _u, v = _v, m = M;
            float[] r = R, g = G, b = B, d = D, r1 = _r1, g1 = _g1, b1 = _b1, d1 = _d1;
            float xMost = Nx + 0.5f, yMost = Ny + 0.5f;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] == 0f) continue;
                    float x = i - u[c], y = j - v[c];
                    if (x < 0.5f) x = 0.5f; else if (x > xMost) x = xMost;
                    if (y < 0.5f) y = 0.5f; else if (y > yMost) y = yMost;
                    int i0 = (int)x, j0 = (int)y;
                    float tx = x - i0, ty = y - j0;
                    int a = i0 + j0 * s;
                    float w00 = (1f - tx) * (1f - ty), w10 = tx * (1f - ty), w01 = (1f - tx) * ty, w11 = tx * ty;
                    r1[c] = w00 * r[a] + w10 * r[a + 1] + w01 * r[a + s] + w11 * r[a + s + 1];
                    g1[c] = w00 * g[a] + w10 * g[a + 1] + w01 * g[a + s] + w11 * g[a + s + 1];
                    b1[c] = w00 * b[a] + w10 * b[a + 1] + w01 * b[a + s] + w11 * b[a + s + 1];
                    d1[c] = w00 * d[a] + w10 * d[a + 1] + w01 * d[a + s] + w11 * d[a + s + 1];
                }
            }
            R = r1;
            _r1 = r;
            G = g1;
            _g1 = g;
            B = b1;
            _b1 = b;
            D = d1;
            _d1 = d;
        }

        /// <summary>The motion dies down a little and the colour thins a little.</summary>
        private void Fade()
        {
            int s = Stride;
            float flow = FlowKeep, keep = ColourKeep, thin = Thin;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (M[c] == 0f) continue;
                    _u[c] *= flow;
                    _v[c] *= flow;
                    float d = D[c];
                    if (d <= thin)
                    {
                        R[c] = G[c] = B[c] = D[c] = 0f;
                    }
                    else
                    {
                        float f = keep * (1f - thin / d);
                        R[c] *= f;
                        G[c] *= f;
                        B[c] *= f;
                        D[c] = d * f;
                    }
                }
            }
        }

        /// <summary>The cells just outside the water take the colour of the
        /// water they touch, so that the colour does not thin toward the edge.</summary>
        private void Shore()
        {
            for (int k = 0; k < _shore.Length; k++)
            {
                int first = _shoreFirst[k], after = _shoreFirst[k + 1];
                float r = 0f, g = 0f, b = 0f, d = 0f;
                for (int q = first; q < after; q++)
                {
                    int c = _shoreFrom[q];
                    r += R[c];
                    g += G[c];
                    b += B[c];
                    d += D[c];
                }
                float inv = 1f / (after - first);
                int at = _shore[k];
                R[at] = r * inv;
                G[at] = g * inv;
                B[at] = b * inv;
                D[at] = d * inv;
            }
        }

        /// <summary>The fastest the water is moving anywhere, in cells for each step.</summary>
        public float Motion()
        {
            float most = 0f;
            for (int c = 0; c < _u.Length; c++)
            {
                float a = Math.Abs(_u[c]) + Math.Abs(_v[c]);
                if (a > most) most = a;
            }
            return most;
        }

        /// <summary>The most colour there is in any cell of the water.</summary>
        public float Colour()
        {
            float most = 0f;
            for (int c = 0; c < D.Length; c++)
            {
                if (M[c] != 0f && D[c] > most) most = D[c];
            }
            return most;
        }

        /// <summary>Still and clear.</summary>
        public void Clear()
        {
            foreach (float[] a in new[] { _u, _v, _u1, _v1, R, G, B, D, _r1, _g1, _b1, _d1, _p1, _p2, _div })
            {
                Array.Clear(a, 0, a.Length);
            }
        }
    }
}
