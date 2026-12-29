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
    /// The six dials of the Ripples window (Jeff Jenness, 27 December 2026:
    /// "some dials and/or sliders in the window that will let the user
    /// adjust various settings"). Each is a place along a slider, from 0 at
    /// its left end to 1 at its right, and each has its usual place in the
    /// middle (0.5), where the water is exactly as it was before there were
    /// dials.
    ///
    /// For a day there was a seventh, for how thick the water is (his "What
    /// about a 'viscosity' dial?"). Having tried it he found that "The
    /// effect I had in mind is well-captured by the circle speed and
    /// duration sliders" (28 December 2026), and it was taken out, with all
    /// that it did to the water.
    ///
    /// What each place comes to in the water is worked out here and nowhere
    /// else, so the window knows nothing of the water's numbers and the
    /// water nothing of sliders. Once made, a set of dials never changes: the
    /// window hands the water a new set, whole, and the water takes it up at
    /// its next step, so a slider may be moved on one thread while the water
    /// is stepped on another.
    ///
    /// Plain C#, no WPF and no ArcGIS types (claude_tests/RipplesTest).
    /// </summary>
    internal sealed class RippleSettings
    {
        /// <summary>How fast the rings travel: half as fast at 0, as usual at 0.5, twice as fast at 1.</summary>
        public double RingSpeed { get; }

        /// <summary>How long the rings last: a quarter as long at 0, four times as long at 1.</summary>
        public double RingLife { get; }

        /// <summary>How much colour the stick stirs up: none at 0, three times the usual at 1.</summary>
        public double Colour { get; }

        /// <summary>How long the colour stays: a quarter as long at 0, four times as long at 1.</summary>
        public double ColourStay { get; }

        /// <summary>How strongly the water swirls behind the stick: no eddies at 0, two and a half times the usual at 1.</summary>
        public double Swirl { get; }

        /// <summary>How much of the map shows through the water: little at 0, nearly all at 1.</summary>
        public double MapShows { get; }

        /// <summary>The water as it is when no dial has been touched.</summary>
        public static readonly RippleSettings Usual = new RippleSettings(0.5, 0.5, 0.5, 0.5, 0.5, 0.5);

        public RippleSettings(double ringSpeed, double ringLife, double colour, double colourStay, double swirl,
            double mapShows)
        {
            RingSpeed = Place(ringSpeed, 0.5);
            RingLife = Place(ringLife, 0.5);
            Colour = Place(colour, 0.5);
            ColourStay = Place(colourStay, 0.5);
            Swirl = Place(swirl, 0.5);
            MapShows = Place(mapShows, 0.5);
        }

        /// <summary>A place along a slider, whatever was handed in: something
        /// that is not a number is the usual place, and nothing lies outside
        /// 0 to 1.</summary>
        private static double Place(double value, double usual)
        {
            if (double.IsNaN(value) || double.IsInfinity(value)) return usual;
            return value < 0.0 ? 0.0 : value > 1.0 ? 1.0 : value;
        }

        public bool SameAs(RippleSettings other)
        {
            return other != null && RingSpeed == other.RingSpeed && RingLife == other.RingLife && Colour == other.Colour
                && ColourStay == other.ColourStay && Swirl == other.Swirl && MapShows == other.MapShows;
        }

        // ---- what the places come to ----------------------------------------

        /// <summary>The most Speed2 of the surface may be. The plain scheme of
        /// WaveField is stable while Speed2 times 16/3 (the steepest that its
        /// nine-point Laplacian can be) stays under 4, that is, under 0.75;
        /// this leaves room.</summary>
        public const double Speed2Most = 0.5;

        /// <summary>The speed of the rings against the usual: 0.5 to 2.</summary>
        public double SpeedFactor => Math.Pow(2.0, 2.0 * RingSpeed - 1.0);

        /// <summary>The steps of the surface for each step of the water: as
        /// few as keep each step of the surface stable. Two as usual, one for
        /// rings at about half speed or less, four for the fastest.</summary>
        public int WaveSteps
        {
            get
            {
                double each = SpeedFactor * UsualDistance;       // cells a ring travels in one step of the water
                int n = (int)Math.Ceiling(each / Math.Sqrt(Speed2Most) - 1e-9);
                return n < 1 ? 1 : n > 6 ? 6 : n;
            }
        }

        /// <summary>Square of the distance a ring travels in one step of the surface, in cells.</summary>
        public double Speed2
        {
            get
            {
                double each = SpeedFactor * UsualDistance / WaveSteps;
                return Math.Min(Speed2Most, each * each);
            }
        }

        /// <summary>The cells a ring travels in one step of the water when no dial is touched.</summary>
        private static readonly double UsualDistance = Math.Sqrt(WaveField.UsualSpeed2) * UsualWaveSteps;

        public const int UsualWaveSteps = 2;

        /// <summary>The seconds in which the rings lose all but about a third
        /// (1/e) of their energy: 6.9 as usual, a quarter of that at 0, four
        /// times it at 1. (Their height goes half as fast.)</summary>
        public double RingSeconds => UsualRingSeconds * Math.Pow(4.0, 2.0 * RingLife - 1.0);

        private static readonly double UsualRingSeconds =
            -RippleEngine.StepSeconds / (UsualWaveSteps * Math.Log(WaveField.UsualKeep));

        /// <summary>The share of its motion the surface keeps at each of its steps.</summary>
        public double WaveKeep => Math.Exp(-RippleEngine.StepSeconds / (WaveSteps * RingSeconds));

        /// <summary>How hard a drop of rain pushes the surface, against the
        /// usual: as hard as usual while the rings last as long as usual or
        /// less, and half as hard when they last four times as long. Rain
        /// goes on and on, and what its drops leave on the surface adds up
        /// for as long as rings last: with the rings at their longest and
        /// the rain at its heaviest the pond stood twice as rough as with
        /// the rings as usual, and looked like water at the boil. The
        /// surface stands as high as the push is hard, so the push is
        /// divided by the square root of how much longer the rings last.
        /// Measured with that (RipplesTest, 28 December 2026; the heights of
        /// the surface about their mean, heaviest rain, on the circle): 0.19
        /// with the rings as usual, 0.18 to 0.19 with them lasting longer,
        /// at every speed of the rings. With rings that last less than
        /// usual the push is not made harder, and the pond in the rain
        /// stands calmer (0.10 at the shortest).</summary>
        public double RainSoft => 1.0 / Math.Sqrt(Math.Max(1.0, RingSeconds / UsualRingSeconds));

        /// <summary>The share of its height the surface keeps at each of its
        /// steps: the same slow return to level in a second whatever the
        /// number of steps.</summary>
        public double WaveLevel => Math.Pow(WaveField.UsualLevel, UsualWaveSteps / (double)WaveSteps);

        /// <summary>How long a stone's bobbing, and each bob of it, lasts in
        /// steps of the surface, against the usual: so that the rings stay as
        /// far apart as they were, however fast they travel.</summary>
        public double StoneSlower => Math.Sqrt(WaveField.UsualSpeed2 / Speed2);

        /// <summary>A push given to the surface all at once (the stick),
        /// against the usual, so that it raises a wave of the same height:
        /// such a wave is as high as the push is strong and as the surface
        /// is slow.</summary>
        public double PushScale => Math.Sqrt(Speed2 / WaveField.UsualSpeed2);

        /// <summary>A push given to the surface step after step (a stone
        /// bobbing), against the usual, for a wave of the same height.</summary>
        public double BobScale => Speed2 / WaveField.UsualSpeed2;

        /// <summary>The colour the stick lets in, against the usual: 0 to 3.</summary>
        public double ColourFactor => Math.Pow(2.0 * Colour, Math.Log(3.0) / Math.Log(2.0));

        /// <summary>How long the colour stays, against the usual: 0.25 to 4.</summary>
        public double StayFactor => Math.Pow(4.0, 2.0 * ColourStay - 1.0);

        /// <summary>The share of its colour the water keeps at each step.</summary>
        public double ColourKeep => Math.Pow(FluidField.UsualColourKeep, 1.0 / StayFactor);

        /// <summary>Colour lost at each step whatever the amount.</summary>
        public double Thin => FluidField.UsualThin / StayFactor;

        /// <summary>How fast the eddies behind the stick turn, against the usual: 0 to 2.5.</summary>
        public double SwirlFactor => Swirl <= 0.5 ? 2.0 * Swirl : 1.0 + 3.0 * (Swirl - 0.5);

        /// <summary>How much of the water's own colour lies over the map,
        /// given the usual share (RipplePainter.WaterVeil).</summary>
        public float WaterVeil(float usual)
        {
            return (float)(MapShows <= 0.5
                ? usual + (LeastMapWaterVeil - usual) * (1.0 - 2.0 * MapShows)
                : usual + (MostMapWaterVeil - usual) * (2.0 * MapShows - 1.0));
        }

        /// <summary>The most the colour let in by the stick can hide of the
        /// map, given the usual share (RipplePainter.ColourVeil).</summary>
        public float ColourVeil(float usual)
        {
            return (float)(MapShows <= 0.5
                ? usual + (LeastMapColourVeil - usual) * (1.0 - 2.0 * MapShows)
                : usual + (MostMapColourVeil - usual) * (2.0 * MapShows - 1.0));
        }

        private const double LeastMapWaterVeil = 0.66, MostMapWaterVeil = 0.05;
        private const double LeastMapColourVeil = 0.97, MostMapColourVeil = 0.42;
    }
}
