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
    /// The outline of the water in the Ripples window: a circle, or a
    /// rectangle with rounded corners. The outline is held in a box of its
    /// own units (the short side of the box is 1), so the grids of the water
    /// and the pixels of the picture are both laid over the same shape.
    /// Plain C#, no WPF and no ArcGIS types, so it is tested outside ArcGIS
    /// Pro (claude_tests/RipplesTest).
    /// </summary>
    internal sealed class PondShape
    {
        /// <summary>True for the circle, false for the rounded rectangle.</summary>
        public bool IsCircle { get; }

        /// <summary>Width of the box around the water.</summary>
        public double Width { get; }

        /// <summary>Height of the box around the water.</summary>
        public double Height { get; }

        /// <summary>Radius of the corners (of the whole shape, for a circle).</summary>
        public double Corner { get; }

        private PondShape(bool circle, double width, double height, double corner)
        {
            IsCircle = circle;
            Width = width;
            Height = height;
            Corner = corner;
        }

        /// <summary>A circle.</summary>
        public static PondShape Circle() => new PondShape(true, 1.0, 1.0, 0.5);

        /// <summary>A rectangle with rounded corners.</summary>
        /// <param name="aspect">Width over height.</param>
        /// <param name="cornerShare">Radius of the corners as a share of the short side.</param>
        public static PondShape Rounded(double aspect, double cornerShare = 0.14)
        {
            if (double.IsNaN(aspect) || aspect <= 0) aspect = 1.0;
            aspect = Math.Min(4.0, Math.Max(0.25, aspect));
            double w = aspect >= 1.0 ? aspect : 1.0;
            double h = aspect >= 1.0 ? 1.0 : 1.0 / aspect;
            return new PondShape(false, w, h, Math.Min(0.5, Math.Max(0.0, cornerShare)));
        }

        /// <summary>How far the point is inside the water: the distance to the
        /// edge, positive in the water and negative outside it, in the units
        /// of the box. The point is measured from the box's top left corner.</summary>
        public double Depth(double x, double y)
        {
            double px = Math.Abs(x - Width / 2.0), py = Math.Abs(y - Height / 2.0);
            if (IsCircle)
            {
                return Math.Min(Width, Height) / 2.0 - Math.Sqrt(px * px + py * py);
            }
            double qx = px - (Width / 2.0 - Corner), qy = py - (Height / 2.0 - Corner);
            double ox = Math.Max(qx, 0.0), oy = Math.Max(qy, 0.0);
            return Corner - Math.Sqrt(ox * ox + oy * oy) - Math.Min(Math.Max(qx, qy), 0.0);
        }

        /// <summary>True when the other outline is the same kind and so nearly
        /// the same proportions that the water need not start again.</summary>
        public bool SameAs(PondShape other)
        {
            return other != null && other.IsCircle == IsCircle
                && Math.Abs(other.Width / other.Height - Width / Height) <= 0.015 * (Width / Height);
        }
    }
}
