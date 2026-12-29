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

namespace WildlifeTools.Ripples
{
    /// <summary>
    /// The surface of the water: its height at each cell of a grid, and the
    /// rings and wakes that travel over it and come back from the edge.
    ///
    /// The height obeys the wave equation, solved here by the plain explicit
    /// finite-difference scheme: each cell is pulled toward the mean of its
    /// neighbours, and what it gains in speed carries it past them. Nothing
    /// here is taken from anybody's code. The Laplacian is the nine-point one
    /// (the four neighbours on the axes weigh 4, the four on the diagonals 1,
    /// all over 6), so that a ring spreads round and not as a diamond.
    ///
    /// The edge of the water is a wall: a neighbour that is not water is read
    /// as the cell's own height, so nothing crosses the edge and a wave is
    /// sent back without being turned over. With that rule the scheme can
    /// only lose energy, never make it (the step is stable while Speed2
    /// stays under 0.75: see RippleSettings.Speed2Most).
    /// </summary>
    internal sealed class WaveField
    {
        /// <summary>Cells across and down, not counting the border.</summary>
        public readonly int Nx, Ny;

        /// <summary>Cells in one row of the arrays (Nx and a border cell at each end).</summary>
        public readonly int Stride;

        /// <summary>Height of the surface.</summary>
        public readonly float[] H;

        /// <summary>How fast the height is changing.</summary>
        public readonly float[] V;

        /// <summary>Slope of the surface across and down, made by Slopes().</summary>
        public readonly float[] Gx, Gy;

        /// <summary>1 in the water, 0 outside it.</summary>
        public readonly float[] M;

        /// <summary>The usual values of the three numbers below: the water
        /// as it is when no dial of the window has been touched.</summary>
        public const float UsualSpeed2 = 0.42f, UsualKeep = 0.9988f, UsualLevel = 0.99995f;

        /// <summary>Square of the distance a wave travels in one step, in
        /// cells. The step is stable while this stays under 0.75; the dials
        /// keep it to 0.5 at most (RippleSettings.Speed2Most).</summary>
        public float Speed2 = UsualSpeed2;

        /// <summary>The share of its motion the surface keeps at each step.</summary>
        public float Keep = UsualKeep;

        /// <summary>The share of its height the surface keeps at each step:
        /// a very slow return to level.</summary>
        public float Level = UsualLevel;

        public WaveField(PondShape shape, int cellsOnLongSide)
        {
            double cell = Math.Max(shape.Width, shape.Height) / cellsOnLongSide;
            Nx = Math.Max(8, (int)Math.Round(shape.Width / cell));
            Ny = Math.Max(8, (int)Math.Round(shape.Height / cell));
            Stride = Nx + 2;
            int n = Stride * (Ny + 2);
            H = new float[n];
            V = new float[n];
            Gx = new float[n];
            Gy = new float[n];
            M = new float[n];
            for (int j = 1; j <= Ny; j++)
            {
                for (int i = 1; i <= Nx; i++)
                {
                    double x = (i - 0.5) * shape.Width / Nx, y = (j - 0.5) * shape.Height / Ny;
                    M[i + j * Stride] = shape.Depth(x, y) > 0.0 ? 1f : 0f;
                }
            }
        }

        /// <summary>One step of time.</summary>
        public void Step()
        {
            int s = Stride;
            float[] h = H, v = V, m = M;
            float keep = Keep, level = Level;
            float k = Speed2 / 6f;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] == 0f) continue;
                    float hc = h[c];
                    float axis = m[c - 1] * (h[c - 1] - hc) + m[c + 1] * (h[c + 1] - hc)
                        + m[c - s] * (h[c - s] - hc) + m[c + s] * (h[c + s] - hc);
                    float diagonal = m[c - s - 1] * (h[c - s - 1] - hc) + m[c - s + 1] * (h[c - s + 1] - hc)
                        + m[c + s - 1] * (h[c + s - 1] - hc) + m[c + s + 1] * (h[c + s + 1] - hc);
                    v[c] = (v[c] + k * (4f * axis + diagonal)) * keep;
                }
            }
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (m[c] != 0f) h[c] = (h[c] + v[c]) * level;
                }
            }
        }

        /// <summary>
        /// Pushes the surface down at a point and up in a ring around it, so
        /// that no water is made or lost: what a stick or a stone does. The
        /// push is to the speed of the surface, not to its height, so the
        /// surface starts to move and does not jump.
        /// </summary>
        /// <param name="cx">Across, in cells (cell 1 has its middle at 1).</param>
        /// <param name="cy">Down, in cells.</param>
        /// <param name="sigma">Size of the push, in cells.</param>
        /// <param name="amount">Strength; a negative one lifts the middle.</param>
        public void Push(float cx, float cy, float sigma, float amount)
        {
            int r = (int)Math.Ceiling(sigma * 4.5f);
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
                    float q = (dx * dx + dy * dy) * inv;
                    if (q > 10f) continue;
                    V[c] -= amount * (1f - q) * MathF.Exp(-q);
                }
            }
        }

        /// <summary>Works out the slope of the surface at every cell, for the
        /// picture, and gives back the steepest slope there is.</summary>
        public float Slopes()
        {
            int s = Stride;
            float most = 0f;
            for (int j = 1; j <= Ny; j++)
            {
                int c = j * s + 1;
                for (int i = 1; i <= Nx; i++, c++)
                {
                    if (M[c] == 0f) continue;
                    float hc = H[c];
                    float gx = 0.5f * (M[c + 1] * (H[c + 1] - hc) - M[c - 1] * (H[c - 1] - hc));
                    float gy = 0.5f * (M[c + s] * (H[c + s] - hc) - M[c - s] * (H[c - s] - hc));
                    Gx[c] = gx;
                    Gy[c] = gy;
                    float a = Math.Abs(gx) + Math.Abs(gy);
                    if (a > most) most = a;
                }
            }
            return most;
        }

        /// <summary>The fastest the surface is moving anywhere.</summary>
        public float Motion()
        {
            float most = 0f;
            for (int c = 0; c < V.Length; c++)
            {
                float a = Math.Abs(V[c]);
                if (a > most) most = a;
            }
            return most;
        }

        /// <summary>Flat and still.</summary>
        public void Clear()
        {
            Array.Clear(H, 0, H.Length);
            Array.Clear(V, 0, V.Length);
            Array.Clear(Gx, 0, Gx.Length);
            Array.Clear(Gy, 0, Gy.Length);
        }
    }
}
