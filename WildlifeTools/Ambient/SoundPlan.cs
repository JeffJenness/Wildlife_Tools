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

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// When the sounds that are heard "now and then" begin: plain numbers,
    /// no sound. A sound is given a rule (when it is first heard after the
    /// sounds are switched on, and how long it is silent after each time it
    /// has been heard), the plan is told how long the sound lasts once its
    /// file has been opened, and from then on Due says, at any moment, which
    /// sounds are to begin.
    ///
    /// Jeff Jenness, 28 December 2026, for the nature sounds of the Ripples
    /// window: the coyotes "played randomly, with first play randomly
    /// located between 10 seconds and 3 minutes, then with a random gap
    /// spaced between 5 and 10 minutes per repeat", and "All the rest of the
    /// sound files played randomly, with gaps spaced 3 and 5 times their
    /// time length." A gap is read here as the silence from the END of one
    /// playing to the beginning of the next. He did not say when each of
    /// "the rest" is first heard; see Rule.Others.
    ///
    /// Later that day, when he had heard it: "Let's play one of the bird
    /// calls right at the beginning of the "nature sounds" because otherwise
    /// it starts very quiet and I wasn't even sure if it was running for a
    /// while." So one sound may be named as the opener when the sounds are
    /// switched on (Begin): it is heard at once, and after that by its rule.
    ///
    /// The clock is whatever the caller counts seconds on, and the chance
    /// comes from a Random the caller hands in, so that a test can hand in
    /// both and know what must follow.
    ///
    /// The Ambient Sounds window (28 December 2026) uses the same plan for
    /// sounds whose rules the user sets, and changes while they are heard:
    /// a sound can be taken out of the plan and into it again (SetIn), its
    /// rule can be changed (SetRule), and a playing that the caller began
    /// itself can be told to the plan (After). A plan that is never asked
    /// for any of the three behaves as it did before they were written.
    /// </summary>
    public sealed class SoundPlan
    {
        /// <summary>A length of time: so many seconds and so many times the
        /// sound's own length.</summary>
        public readonly struct Span
        {
            public readonly double Seconds, Lengths;

            public Span(double seconds, double lengths)
            {
                Seconds = seconds;
                Lengths = lengths;
            }

            public static Span OfSeconds(double seconds) => new Span(seconds, 0.0);

            public static Span OfLengths(double lengths) => new Span(0.0, lengths);

            /// <summary>In seconds, for a sound of the given length.</summary>
            public double For(double length) => Seconds + Lengths * length;
        }

        /// <summary>When a sound is first heard after the sounds are
        /// switched on (a time taken at random from FirstLeast to FirstMost)
        /// and how long it is silent after each time it has ended (taken at
        /// random, anew each time, from GapLeast to GapMost).</summary>
        public sealed class Rule
        {
            public readonly Span FirstLeast, FirstMost, GapLeast, GapMost;

            public Rule(Span firstLeast, Span firstMost, Span gapLeast, Span gapMost)
            {
                FirstLeast = firstLeast;
                FirstMost = firstMost;
                GapLeast = gapLeast;
                GapMost = gapMost;
            }

            /// <summary>His rule for the coyotes: first heard between 10
            /// seconds and 3 minutes after the sounds are switched on, then
            /// silent for between 5 and 10 minutes each time.</summary>
            public static readonly Rule Coyotes = new Rule(
                Span.OfSeconds(10.0), Span.OfSeconds(180.0), Span.OfSeconds(300.0), Span.OfSeconds(600.0));

            /// <summary>A rule from the two ends of the silence alone, for
            /// a sound whose silence the user has set: silent each time for
            /// between the one and the other, and first heard between 5
            /// seconds and the longer silence after it is switched on (as
            /// in Others, where the longer silence is 5 times the sound's
            /// length).</summary>
            public static Rule Silent(Span least, Span most) => new Rule(Span.OfSeconds(5.0), most, least, most);

            /// <summary>His rule for every other recording: silent for
            /// between 3 and 5 times its own length each time. When it is
            /// first heard he did not say; it is first heard between 5
            /// seconds and 5 times its own length after the sounds are
            /// switched on (my choice: nothing begins in the moment the box
            /// is checked, and the short recordings are heard before the
            /// long ones, as they are later on).</summary>
            public static readonly Rule Others = new Rule(
                Span.OfSeconds(5.0), Span.OfLengths(5.0), Span.OfLengths(3.0), Span.OfLengths(5.0));
        }

        private sealed class Sound
        {
            public Rule Rule;
            public bool In = true;                  // it has a part in the plan; one that has none is never due
            public bool AtOnce;                     // taken in to be heard at once, while its length was not yet known
            public double Since = double.NaN;       // when it was taken in, if that was after the sounds were switched on
            public double Length = double.NaN;      // seconds; not known until its file has been opened
            public double Next = double.NaN;        // when it is to begin; NaN while nothing is planned for it
            public double Until = double.NaN;       // when the playing that was last begun ends
        }

        private readonly List<Sound> _sounds = new List<Sound>();
        private readonly Random _random;
        private bool _on;
        private double _began;
        private int _opener = -1;       // the sound that is heard at once when the sounds are switched on; -1: none

        public SoundPlan(Random random = null)
        {
            _random = random ?? new Random();
        }

        /// <summary>How many sounds the plan knows.</summary>
        public int Count => _sounds.Count;

        /// <summary>Whether the sounds are switched on.</summary>
        public bool On => _on;

        /// <summary>The sound that was named as the opener when the sounds
        /// were last switched on; -1 when none was, and while they are off.</summary>
        public int Opener => _opener;

        /// <summary>Makes a sound known to the plan and gives the number it
        /// goes by. Nothing is planned for it until its length is known.</summary>
        public int Add(Rule rule)
        {
            _sounds.Add(new Sound { Rule = rule ?? Rule.Others });
            return _sounds.Count - 1;
        }

        /// <summary>The sound's length in seconds, known once its file has
        /// been opened. A length that is not a number above zero is no
        /// length: such a sound is never planned.</summary>
        public void SetLength(int sound, double seconds, double now)
        {
            if (sound < 0 || sound >= _sounds.Count) return;
            Sound s = _sounds[sound];
            if (double.IsNaN(seconds) || double.IsInfinity(seconds) || seconds <= 0.0) return;
            s.Length = seconds;
            // The opener is heard as soon as it can be: the moment its file has been opened.
            if (_on && s.In && double.IsNaN(s.Next))
            {
                double since = double.IsNaN(s.Since) ? _began : s.Since;
                s.Next = sound == _opener || s.AtOnce ? now : Math.Max(now, since + First(s));
            }
            s.AtOnce = false;
        }

        /// <summary>The sounds are switched on: each sound whose length is
        /// known is given the time it is first heard. One sound may be named
        /// as the opener: it is heard at once (or, while its length is not
        /// known, as soon as it is), whatever its rule says of the first
        /// time, and after that by its rule like every other. A number that
        /// is no sound's names no opener.</summary>
        public void Begin(double now, int opener = -1)
        {
            _on = true;
            _began = now;
            _opener = opener >= 0 && opener < _sounds.Count && _sounds[opener].In ? opener : -1;
            for (int k = 0; k < _sounds.Count; k++)
            {
                Sound s = _sounds[k];
                s.Until = double.NaN;
                s.Since = double.NaN;
                s.AtOnce = false;
                s.Next = !s.In || double.IsNaN(s.Length) ? double.NaN : k == _opener ? now : now + First(s);
            }
        }

        /// <summary>The sounds are switched off: nothing is planned.</summary>
        public void End()
        {
            _on = false;
            _opener = -1;
            foreach (Sound s in _sounds)
            {
                s.Next = double.NaN;
                s.Until = double.NaN;
                s.Since = double.NaN;
                s.AtOnce = false;
            }
        }

        /// <summary>Whether the sound has a part in the plan. Every sound
        /// has, until it is taken out with SetIn.</summary>
        public bool IsIn(int sound) => sound >= 0 && sound < _sounds.Count && _sounds[sound].In;

        /// <summary>
        /// Takes a sound out of the plan, or into it again. One that is out
        /// is never due. One that is taken in while the sounds are on is
        /// first heard by its rule, counted from now, or at once if the
        /// caller says so (a sound whose length is not yet known: when it
        /// is). While the sounds are off this only says who has a part when
        /// they are next switched on.
        /// </summary>
        public void SetIn(int sound, bool isIn, double now, bool atOnce = false)
        {
            if (sound < 0 || sound >= _sounds.Count) return;
            Sound s = _sounds[sound];
            if (s.In == isIn) return;
            s.In = isIn;
            s.AtOnce = false;
            s.Since = double.NaN;
            s.Next = double.NaN;
            s.Until = double.NaN;
            if (!isIn || !_on) return;
            s.Since = now;
            if (double.IsNaN(s.Length)) s.AtOnce = atOnce;
            else s.Next = atOnce ? now : now + First(s);
        }

        /// <summary>
        /// Gives a sound another rule. While the sounds are on, the silence
        /// the sound is in is taken anew by the new rule: counted from the
        /// end of its last playing, or, for one that has not been heard yet,
        /// its first time counted from when it was switched on; never before
        /// now. A sound that is due this moment is left to begin.
        /// </summary>
        public void SetRule(int sound, Rule rule, double now)
        {
            if (sound < 0 || sound >= _sounds.Count) return;
            Sound s = _sounds[sound];
            s.Rule = rule ?? Rule.Others;
            if (!_on || !s.In || double.IsNaN(s.Length)) return;
            if (!double.IsNaN(s.Next) && s.Next <= now) return;
            if (double.IsNaN(s.Until))
            {
                double since = double.IsNaN(s.Since) ? _began : s.Since;
                s.Next = Math.Max(now, since + First(s));
            }
            else
            {
                s.Next = Math.Max(now, s.Until + Gap(s));
            }
        }

        /// <summary>
        /// The caller has begun the sound itself (somebody asked to hear it
        /// now), and that playing ends at the given moment: the sound is
        /// next due after the silence of its rule from then. Nothing is done
        /// while the sounds are off, or for a sound that has no part in the
        /// plan or whose length is not known.
        /// </summary>
        public void After(int sound, double until)
        {
            if (sound < 0 || sound >= _sounds.Count) return;
            Sound s = _sounds[sound];
            if (!_on || !s.In || double.IsNaN(s.Length) || double.IsNaN(until)) return;
            s.Until = until;
            s.Next = until + Gap(s);
        }

        /// <summary>
        /// The sounds that are to begin now, each once. A sound that begins
        /// is at once given its next time: the end of this playing and a
        /// silence after it. A caller that comes late (the computer slept)
        /// is given each sound that was due once, and the next times are
        /// counted from now, so nothing piles up.
        /// </summary>
        public IList<int> Due(double now)
        {
            var due = new List<int>();
            if (!_on || double.IsNaN(now)) return due;
            for (int k = 0; k < _sounds.Count; k++)
            {
                Sound s = _sounds[k];
                if (double.IsNaN(s.Next) || s.Next > now) continue;
                due.Add(k);
                s.Until = now + s.Length;
                s.Next = s.Until + Gap(s);
            }
            return due;
        }

        /// <summary>When the sound is next to begin; NaN while nothing is planned for it.</summary>
        public double Next(int sound) => sound < 0 || sound >= _sounds.Count ? double.NaN : _sounds[sound].Next;

        /// <summary>When the playing that was last begun ends; NaN when the sound has not begun.</summary>
        public double Until(int sound) => sound < 0 || sound >= _sounds.Count ? double.NaN : _sounds[sound].Until;

        /// <summary>The sound's length in seconds; NaN while it is not known.</summary>
        public double Length(int sound) => sound < 0 || sound >= _sounds.Count ? double.NaN : _sounds[sound].Length;

        private double First(Sound s) => Between(s.Rule.FirstLeast.For(s.Length), s.Rule.FirstMost.For(s.Length));

        /// <summary>A silence after the sound has ended, by its rule.</summary>
        private double Gap(Sound s) => Between(s.Rule.GapLeast.For(s.Length), s.Rule.GapMost.For(s.Length));

        private double Between(double least, double most)
        {
            if (most < least)
            {
                double t = least;
                least = most;
                most = t;
            }
            return least + (most - least) * _random.NextDouble();
        }
    }
}
