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
    /// At which of WPF's askings for a frame a new picture of the water is
    /// shown, and how far the water is moved on for each picture.
    ///
    /// A screen shows a new picture at fixed moments: every 16.68
    /// thousandths of a second on a screen that turns 60 times a second,
    /// every 6.94 on one of 144. With each asking for a frame WPF says which
    /// of those moments the frame is for, and it may ask more than once for
    /// the same moment. One picture is shown for each moment WPF names. On a
    /// screen faster than the water is stepped, a picture is shown at every
    /// second, third or fourth turn: a whole number of turns, found from the
    /// length of a turn as the askings show it, so that a turn that comes a
    /// little early or late changes nothing.
    ///
    /// WPF does not name every turn of the screen (measured on 28 December
    /// 2026: 49 to 55 of 60 a second while the water was drawn). The picture
    /// on the screen then stays for a turn longer, and nothing the window
    /// does can change that. What the window can choose is the picture that
    /// comes next. If the water were moved on by all the time that passed,
    /// that picture would show a jump of two steps after the pause. So the
    /// water is moved on by the USUAL time from one picture to the next, the
    /// same for every picture: a turn that WPF leaves out is a short pause
    /// with no jump after it, and the water runs a little slow while turns
    /// are being left out. Jeff Jenness judged the jumps by eye on that day:
    /// with them the water "definitely has a jerkiness to it".
    ///
    /// Plain arithmetic, so that it can be tested without a window.
    /// </summary>
    internal sealed class FramePace
    {
        /// <summary>The least time from one picture to the next, in seconds,
        /// when the water is to be shown as often as it is stepped. A screen
        /// of up to 90 turns a second gets a picture at every turn. A faster
        /// one gets a picture at the fewest whole turns that take this long
        /// (100 turns a second: 50 pictures; 120: 60; 144: 72; 165: 82.5;
        /// 240: 80), since the water itself is stepped only sixty times a
        /// second.</summary>
        public const double LeastSeconds = 0.0105;

        /// <summary>The least time from one picture to the next for about
        /// thirty pictures a second: every second turn of a screen of 60
        /// turns a second, every fourth of one of 120 or 144.</summary>
        public const double ThirtySeconds = 0.027;

        private const int Remembered = 15;      // the steps from moment to moment that the length of a turn is taken from
        private const int Enough = 5;           // how many of them there must be before it is taken

        private readonly double[] _steps = new double[Remembered];
        private readonly double[] _sorted = new double[Remembered];
        private int _count, _next;
        private double _seen = double.NaN;      // the last moment WPF named, in seconds
        private double _last = double.NaN;      // the moment the last picture was shown for, in seconds
        private double _usual;                  // the usual time from one picture to the next, in seconds: a running mean
        private int _whole;                     // the whole steps of the water each picture is given while that holds, or 0
        private int _dueTurns, _heldTurns;      // turns at which a picture was due, and those of them at which none was ready

        /// <summary>How many turns at which a picture was due are looked at
        /// together (two seconds at sixty a second), how many of them
        /// without a picture are too many (two pauses a second), and the
        /// share of the time from one picture to the next that the making
        /// of a picture may take.</summary>
        public const int Block = 120, TooManyHeld = 4;
        public const double TooLong = 0.85;

        /// <summary>The least time from one picture to the next, in seconds.</summary>
        public double Least { get; set; } = LeastSeconds;

        /// <summary>The length of one turn of the screen as the askings show
        /// it, in seconds: the middle one of the last steps from one moment
        /// to the next, so that a turn WPF missed here and there does not
        /// count. Zero while too few have been seen.</summary>
        public double Turn { get; private set; }

        /// <summary>The time from one picture to the next when all goes
        /// well, in seconds: the whole turns of the screen that a picture is
        /// given. Zero while too few askings have been seen.</summary>
        public double Picture => Turn > 0.0 ? Math.Max(1.0, Math.Ceiling(Least / Turn)) * Turn : 0.0;

        /// <summary>The usual time from one picture to the next as it has
        /// turned out, in seconds: a running mean over about the last twenty
        /// pictures. Zero before the second picture, and until the length of
        /// a turn of the screen is known.</summary>
        public double Usual => _usual;

        /// <summary>Forgets the last picture: the next asking is answered at
        /// once. What is known of the screen is kept.</summary>
        public void Restart()
        {
            _last = double.NaN;
        }

        /// <summary>
        /// Takes note of an asking, whether or not a picture is shown at it:
        /// this is how the length of a turn of the screen is learned.
        /// </summary>
        public void Seen(double moment)
        {
            if (double.IsNaN(moment)) return;
            if (!double.IsNaN(_seen))
            {
                double step = moment - _seen;
                if (step < 0.0)
                {
                    _count = 0;                 // a clock that has gone back: what was learned is dropped
                    _next = 0;
                    Turn = 0.0;
                }
                else if (step < 0.0005) return; // the same turn again
                else if (step <= 0.25)          // a longer step is a rest, and says nothing of the screen
                {
                    _steps[_next] = step;
                    _next = (_next + 1) % Remembered;
                    if (_count < Remembered) _count++;
                    if (_count >= Enough)
                    {
                        Array.Copy(_steps, _sorted, _count);
                        Array.Sort(_sorted, 0, _count);
                        Turn = _sorted[_count / 2];
                    }
                }
            }
            _seen = moment;
        }

        /// <summary>The least time that must have passed since the last
        /// picture for a new one to be due. A turn counts once more than
        /// half of it has passed, so one that comes early or late is still
        /// the same turn.</summary>
        private double LeastGap()
        {
            if (Turn > 0.0) return (Math.Max(1.0, Math.Ceiling(Least / Turn)) - 0.5) * Turn;
            return Least;
        }

        /// <summary>Whether a picture is due at this asking. Nothing is
        /// changed: when there is no picture to show, the asking after it
        /// is asked the same.</summary>
        /// <param name="moment">The moment the frame is for, in seconds, as WPF gives it.</param>
        public bool Owing(double moment)
        {
            if (double.IsNaN(moment)) return false;
            if (double.IsNaN(_last) || moment < _last) return true;     // the first picture, or a clock that has gone back
            return moment - _last >= LeastGap();
        }

        /// <summary>
        /// A picture is shown at this asking, if one is due: the turn of the
        /// screen is then taken, and the askings that follow for the same
        /// turn are not answered.
        /// </summary>
        /// <param name="moment">The moment the frame is for, in seconds, as WPF gives it.</param>
        /// <param name="seconds">The time since the picture before, in
        /// seconds; one step of the water for the first picture.</param>
        public bool Due(double moment, out double seconds)
        {
            seconds = 0.0;
            if (double.IsNaN(moment)) return false;
            Seen(moment);
            if (double.IsNaN(_last) || moment < _last)
            {
                _last = moment;
                seconds = RippleEngine.StepSeconds;
                return true;
            }
            double since = moment - _last;
            if (since < LeastGap()) return false;       // the same turn of the screen again, or a screen faster than the water
            _last = moment;
            seconds = since;
            // A longer time is a rest, and says nothing of the usual. Nor is the usual begun before the
            // length of a turn of the screen is known: begun from the one wait for a late second picture
            // after a start, it gave the water three steps a picture where two were meant, for about
            // twenty pictures (found 28 December 2026).
            if (since <= 0.25 && Picture > 0.0)
            {
                if (!(_usual > 0.0)) _usual = Picture;
                _usual += (since - _usual) * 0.05;
            }
            return true;
        }

        /// <summary>
        /// Whether this computer is failing to make the pictures in time:
        /// to be told of every turn of the screen at which a picture was
        /// due. True at the end of a block of such turns in which too many
        /// found no picture ready AND the making of a picture takes nearly
        /// all the time there is for it or more. Pauses alone are not
        /// enough: the window's thread may have been late, which a slower
        /// pace would not cure. A long making time alone is not enough
        /// either: with two pictures made ahead, a computer that needs
        /// nine tenths of the time still shows every picture.
        /// </summary>
        /// <param name="held">No picture was ready at this turn.</param>
        /// <param name="makeSeconds">What the making of a picture takes, in seconds on the clock.</param>
        public bool Behind(bool held, double makeSeconds)
        {
            _dueTurns++;
            if (held) _heldTurns++;
            if (_dueTurns < Block) return false;
            bool behind = _heldTurns >= TooManyHeld && Picture > 0.0 && makeSeconds > TooLong * Picture;
            _dueTurns = 0;
            _heldTurns = 0;
            return behind;
        }

        /// <summary>
        /// For how long the water is moved on for one picture, in seconds:
        /// the same for every picture, whether or not the turn before it was
        /// left out.
        ///
        /// While the pictures come at about the rate of a whole number of
        /// steps of the water (one step for sixty pictures a second, two for
        /// thirty), each picture gets exactly that many steps, and the
        /// water's speed follows the rate of the pictures: at 52 pictures a
        /// second where sixty were meant, it runs at 52 sixtieths of its
        /// speed. Where the rate fits no whole number of steps (a screen of
        /// 144 turns a second shows 72 pictures), the water is moved on by
        /// the usual time and keeps its speed, with a picture now and then
        /// that has one step more or less than its neighbours.
        /// </summary>
        public double Water()
        {
            double basis = _usual > 0.0 ? _usual : Picture;
            if (!(basis > 0.0)) return Math.Max(1.0, Math.Round(Least / RippleEngine.StepSeconds)) * RippleEngine.StepSeconds;
            double steps = basis / RippleEngine.StepSeconds;
            // Kept until the rate has clearly left it, so that a rate at the edge does not go back and forth.
            if (_whole > 0 && (steps < 0.85 * _whole || steps > 1.40 * _whole)) _whole = 0;
            if (_whole == 0)
            {
                int n = (int)Math.Round(steps);
                if (n >= 1 && n <= 3 && steps >= 0.92 * n && steps <= 1.25 * n) _whole = n;
            }
            return _whole > 0 ? _whole * RippleEngine.StepSeconds : basis;
        }
    }
}
