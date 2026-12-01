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

namespace WildlifeTools
{
    /// <summary>
    /// The offset of points at the same location, for the LoCoH Parameter
    /// Explorer: THE SAME ARITHMETIC as the LoCoH geoprocessing tools
    /// (locoh.py: offset_of, offset_repeated_points, offset_points_in_a_line),
    /// so that the Explorer moves a point to the spot the tools move it to
    /// (Jeff Jenness, 30 November 2026: "the shift will be the same shift
    /// that the points would get in the LoCoH tools").
    ///
    /// The offset of a point is worked out from the point itself: its
    /// coordinates as they are stored, its number among the points at that
    /// place (1 for the second, 2 for the third ...), and nothing else. It
    /// does not depend on the order the points are read in, on a selection,
    /// or on which other animals are in the layer. The sums are on whole
    /// 64-bit numbers, which every language does alike; only the last
    /// digit of a cosine can differ between Python and .NET, a billionth of
    /// a meter at most.
    ///
    /// Any change here must be made in locoh.py as well.
    /// claude_tests/LocohExplorerTest and claude_tests/locoh_multiples_test.py
    /// hold both to the same table of values.
    ///
    /// No geometry and no ArcGIS Pro: plain numbers in, plain numbers out.
    /// </summary>
    internal static class LocohOffsets
    {
        /// <summary>wildlife_geom.HAVERSINE_RADIUS, the sphere the tools
        /// measure distances on for geographic coordinates.</summary>
        internal const double EarthRadius = 6371000.79000915;

        /// <summary>The finishing step of SplitMix64.</summary>
        internal static ulong Mix64(ulong z)
        {
            unchecked
            {
                z += 0x9E3779B97F4A7C15UL;
                z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9UL;
                z = (z ^ (z >> 27)) * 0x94D049BB133111EBUL;
                return z ^ (z >> 31);
            }
        }

        /// <summary>Where the point (x, y) goes: no farther than
        /// <paramref name="maxMeters"/> from where it was, in a direction and
        /// at a distance that depend only on its coordinates, on
        /// <paramref name="number"/> (1 for the second point at a place, 2
        /// for the third ...; 0 for a point moved because its hull was a
        /// line) and on <paramref name="attempt"/> (0, or 1 to 3 for the
        /// tries at a hull that is a line). x and y are in the layer's own
        /// coordinates: degrees when <paramref name="geographic"/>, else
        /// units of <paramref name="metersPerUnit"/> meters.</summary>
        internal static (double X, double Y) OffsetOf(double x, double y,
            long number, int attempt, bool geographic, double metersPerUnit,
            double maxMeters)
        {
            unchecked
            {
                ulong xb = BitConverter.DoubleToUInt64Bits(x + 0.0);
                ulong yb = BitConverter.DoubleToUInt64Bits(y + 0.0);
                ulong h = Mix64(Mix64(Mix64(xb) ^ yb) ^
                                (((ulong)number << 8) | ((ulong)attempt & 0xFFUL)));
                double uAngle = (Mix64(h ^ 1UL) >> 11) * (1.0 / 9007199254740992.0);
                double uDist = (Mix64(h ^ 2UL) >> 11) * (1.0 / 9007199254740992.0);
                double angle = uAngle * 2.0 * Math.PI;
                double dist = maxMeters * Math.Sqrt(1.0 - uDist);     // (0, max]
                double east = dist * Math.Cos(angle);
                double north = dist * Math.Sin(angle);                // meters
                if (geographic)
                {
                    double perDegree = EarthRadius * Math.PI / 180.0;
                    double cosLat = Math.Max(Math.Cos(y * Math.PI / 180.0), 1e-6);
                    return (x + east / (perDegree * cosLat), y + north / perDegree);
                }
                return (x + east / metersPerUnit, y + north / metersPerUnit);
            }
        }

        /// <summary>Moves, in place, every point at a location that an
        /// EARLIER point already had; the first point of each location
        /// stays. Returns the number of points moved.</summary>
        internal static int OffsetRepeated(double[] xs, double[] ys,
            bool geographic, double metersPerUnit, double maxMeters)
        {
            if (!(maxMeters > 0)) return 0;
            var seen = new Dictionary<(double, double), long>();
            int moved = 0;
            for (int i = 0; i < xs.Length; i++)
            {
                var key = (xs[i] + 0.0, ys[i] + 0.0);
                seen.TryGetValue(key, out long number);
                seen[key] = number + 1;
                if (number == 0) continue;
                var to = OffsetOf(key.Item1, key.Item2, number, 0, geographic,
                                  metersPerUnit, maxMeters);
                xs[i] = to.X;
                ys[i] = to.Y;
                moved++;
            }
            return moved;
        }

        /// <summary>Moves, in place, the points named in
        /// <paramref name="sets"/> (the points of hulls that came out as a
        /// line), each from where it was RECORDED (origX, origY). A point
        /// that was already moved is left where it is, so that none ends
        /// farther than <paramref name="maxMeters"/> from where it was
        /// recorded. The LoCoH tools do this too; adehabitat, whose
        /// treatment of duplicated points the offset is, does not. Returns
        /// the indices of the points moved, in ascending order.</summary>
        internal static List<int> OffsetInALine(double[] origX, double[] origY,
            double[] xs, double[] ys, IEnumerable<int[]> sets, bool geographic,
            double metersPerUnit, double maxMeters, int attempt)
        {
            var moved = new List<int>();
            if (!(maxMeters > 0)) return moved;
            var wanted = new SortedSet<int>();
            foreach (int[] one in sets)
                foreach (int j in one) wanted.Add(j);
            foreach (int j in wanted)
            {
                if (xs[j] != origX[j] || ys[j] != origY[j]) continue;
                var to = OffsetOf(origX[j], origY[j], 0, attempt, geographic,
                                  metersPerUnit, maxMeters);
                xs[j] = to.X;
                ys[j] = to.Y;
                moved.Add(j);
            }
            return moved;
        }
    }
}
