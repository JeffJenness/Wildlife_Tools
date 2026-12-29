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
using System.Windows.Media;
using System.Windows.Threading;

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// Plays the arrangement of the Ambient Sounds window (Jeff Jenness, 28
    /// December 2026): the sound files of the user's folder that are
    /// checked, each over and over or now and then, with the silences the
    /// user has set (SoundSetup, SoundChoice). When the sounds are switched
    /// on, one of those that are heard now and then, by chance, is heard at
    /// once, as in the Ripples window, where he asked for it: "otherwise it
    /// starts very quiet and I wasn't even sure if it was running for a
    /// while". The others are first heard by their rule (SoundPlan).
    ///
    /// The arrangement can be changed while it is heard. A sound that is
    /// checked is heard at once; one that is unchecked stops; a silence that
    /// is changed is taken anew; a loudness is that of the sound's own
    /// slider times that of the slider of all the sounds.
    ///
    /// A sound can also be heard once by itself, whether the arrangement is
    /// playing or not (Listen), so that the user can hear what a file is.
    ///
    /// Each file is played by a MediaPlayer of its own, the player that is
    /// part of WPF, as in AmbientPlayer: nothing is installed for it. A file
    /// is only ever opened as sound. Each file is opened once when it is
    /// listed, to learn its length, and closed again unless it is wanted:
    /// a file that is open cannot be replaced by another of its name.
    /// (Measured on 28 December 2026: Windows lets a file that a player has
    /// open be renamed and deleted, but not written to.)
    ///
    /// Everything here is done on the thread of the window that made it.
    /// Nothing here throws: a file that cannot be played is said to be so
    /// (Status), and the others go on.
    /// </summary>
    public sealed class SetupPlayer : IDisposable
    {
        /// <summary>What a sound is doing.</summary>
        public enum State
        {
            /// <summary>Nothing: not checked, or the sounds are not playing.</summary>
            Idle,
            /// <summary>It is to be heard, and its file is being opened.</summary>
            Opening,
            /// <summary>It is being heard.</summary>
            Playing,
            /// <summary>Silent now; NextIn says in how many seconds it begins.</summary>
            Waiting,
            /// <summary>Its file could not be played.</summary>
            Failed,
        }

        /// <summary>What a sound is doing, and what is known of it.</summary>
        public readonly struct Status
        {
            public readonly State State;
            /// <summary>Seconds until it begins, while it waits; NaN otherwise.</summary>
            public readonly double NextIn;
            /// <summary>Its length in seconds; NaN while that is not known.</summary>
            public readonly double Seconds;
            /// <summary>It is being heard because the user asked to hear it once.</summary>
            public readonly bool Listening;

            public Status(State state, double nextIn, double seconds, bool listening)
            {
                State = state;
                NextIn = nextIn;
                Seconds = seconds;
                Listening = listening;
            }
        }

        /// <summary>One sound file and its player.</summary>
        internal sealed class Voice
        {
            public string Name;             // the file's name: what its settings are kept by
            public string File;             // its full path
            public SoundChoice Choice;      // what the user has chosen for it
            public int InPlan = -1;         // the number it goes by in the plan
            public MediaPlayer Player;      // there only while the file is wanted
            public bool Opened, Failed, Playing, Listening;
            public double Seconds = double.NaN;     // its length, known once it has been opened
            public long Size = -1;          // the file as it was when it was last opened, to know one
            public DateTime Written;        // that has been replaced by another of its name
        }

        private List<Voice> _voices = new List<Voice>();
        private readonly Random _pick;              // which sound is heard at once
        private readonly SoundPlan _plan;
        private readonly Stopwatch _watch = Stopwatch.StartNew();
        private readonly Func<double> _clock;       // a test's own clock; null in the add-in
        private DispatcherTimer _timer;
        private bool _running, _disposed;
        private double _allPlace = 1.0;

        /// <summary>The chance and the clock are the computer's own unless
        /// a test hands in its own, to know what must follow.</summary>
        public SetupPlayer(Random random = null, Func<double> clock = null)
        {
            _pick = random != null ? new Random(random.Next()) : new Random();
            _plan = new SoundPlan(random);
            _clock = clock;
        }

        /// <summary>The arrangement is playing.</summary>
        public bool Running => _running;

        /// <summary>Something that a window shows of the sounds may have
        /// changed: told four times a second while anything is heard or
        /// planned, and when a file has been opened or has ended.</summary>
        public event Action Moved;

        internal IReadOnlyList<Voice> Voices => _voices;

        internal SoundPlan Plan => _plan;

        /// <summary>The seconds the plan counts in.</summary>
        internal double Now => _clock != null ? _clock() : _watch.Elapsed.TotalSeconds;

        internal bool Disposed => _disposed;

        private static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

        private Voice Find(string name)
        {
            foreach (Voice v in _voices)
            {
                if (Same(v.Name, name)) return v;
            }
            return null;
        }

        /// <summary>
        /// The sound files there are (full paths), and the arrangement that
        /// says what is chosen for each. A file that was listed before keeps
        /// its player and its place in the plan; one that is no longer
        /// listed falls silent; a new one, and one that has been replaced by
        /// another file of its name, is opened to learn its length.
        /// </summary>
        public void SetSounds(IList<string> files, SoundSetup setup)
        {
            if (_disposed || setup == null) return;
            try
            {
                double now = Now;
                var listed = new List<Voice>();
                foreach (string file in files ?? new List<string>())
                {
                    string name = Path.GetFileName(file);
                    if (string.IsNullOrEmpty(name) || listed.Exists(o => Same(o.Name, name))) continue;
                    Voice v = Find(name);
                    if (v == null)
                    {
                        v = new Voice { Name = name, File = file, Choice = setup.For(name) };
                        v.InPlan = _plan.Add(v.Choice.Rule());
                        _plan.SetIn(v.InPlan, false, now);
                        Stamp(v);
                        Ready(v);       // to learn its length; closed again when that is known, unless it is wanted
                    }
                    else
                    {
                        v.File = file;
                        v.Choice = setup.For(name);
                        if (Replaced(v))
                        {
                            // Another file under the same name: what was known of the old one is forgotten.
                            bool wanted = Wanted(v);
                            Release(v);
                            v.Failed = false;
                            v.Seconds = double.NaN;
                            Stamp(v);
                            Ready(v);
                            if (wanted && _running && v.Choice.On) Set(v, now, false);
                        }
                    }
                    listed.Add(v);
                }
                foreach (Voice v in _voices)
                {
                    if (listed.Contains(v)) continue;
                    _plan.SetIn(v.InPlan, false, now);
                    Release(v);
                }
                _voices = listed;
            }
            catch (Exception)
            {
                // the list as far as it came
            }
            Tell();
        }

        /// <summary>
        /// Switches the sounds on. False, and nothing is switched on, when
        /// no sound that can be played is checked.
        /// </summary>
        public bool Start()
        {
            if (_disposed) return false;
            if (_running) return true;
            try
            {
                if (!_voices.Exists(v => v.Choice.On && !v.Failed)) return false;
                double now = Now;
                foreach (Voice v in _voices)
                {
                    v.Listening = false;
                    _plan.SetRule(v.InPlan, v.Choice.Rule(), now);
                    _plan.SetIn(v.InPlan, v.Choice.On && !v.Choice.Loop && !v.Failed, now);
                }
                _running = true;
                // A sound whose length is not yet known is planned when its file has opened, and the
                // one that is heard at once is heard then.
                _plan.Begin(now, Opener());
                foreach (Voice v in _voices)
                {
                    if (!v.Choice.On || v.Failed)
                    {
                        LetGo(v);
                    }
                    else if (v.Choice.Loop)
                    {
                        Play(v);        // from where it was stopped, if it was
                    }
                    else
                    {
                        Halt(v);
                        Ready(v);       // opened now; heard when the plan says
                    }
                }
                Tick();
                Tell();
                return true;
            }
            catch (Exception)
            {
                return _running;
            }
        }

        /// <summary>Switches the sounds off. A sound that is played over
        /// and over stops where it is, to go on from there; the others stop
        /// and are at their beginning.</summary>
        public void Stop()
        {
            if (!_running) return;
            _running = false;
            try
            {
                _plan.End();
                foreach (Voice v in _voices)
                {
                    v.Listening = false;
                    if (v.Choice.On && v.Choice.Loop && !v.Failed && v.Player != null)
                    {
                        Pause(v);
                    }
                    else
                    {
                        LetGo(v);
                    }
                }
                _timer?.Stop();
            }
            catch (Exception)
            {
                // off all the same
            }
            Tell();
        }

        /// <summary>Whether a sound is checked, or is played over and over
        /// or now and then, has been changed by the user.</summary>
        public void ChoiceChanged(string name)
        {
            if (_disposed) return;
            try
            {
                Voice v = Find(name);
                if (v == null) return;
                SetLoudness(v);
                if (_running) Set(v, Now, true);
                else if (!Wanted(v)) LetGo(v);
            }
            catch (Exception)
            {
                // as it was
            }
            Tell();
        }

        /// <summary>The silence of a sound has been changed by the user.</summary>
        public void SilenceChanged(string name)
        {
            if (_disposed) return;
            try
            {
                Voice v = Find(name);
                if (v != null) _plan.SetRule(v.InPlan, v.Choice.Rule(), Now);
            }
            catch (Exception)
            {
                // as it was
            }
            Tell();
        }

        /// <summary>The loudness of a sound has been changed by the user.</summary>
        public void VolumeChanged(string name)
        {
            if (_disposed) return;
            Voice v = Find(name);
            if (v != null) SetLoudness(v);
        }

        /// <summary>Where the slider of the loudness of all the sounds stands, 0 to 1.</summary>
        public double AllVolume
        {
            get => _allPlace;
            set
            {
                _allPlace = double.IsNaN(value) ? 1.0 : Math.Max(0.0, Math.Min(1.0, value));
                foreach (Voice v in _voices) SetLoudness(v);
            }
        }

        /// <summary>
        /// The user asks to hear a sound once, now, from its beginning; or,
        /// while it is being heard for that reason, to stop it. Nothing is
        /// done for a sound that the arrangement is playing over and over:
        /// it is being heard already.
        /// </summary>
        public void Listen(string name)
        {
            if (_disposed) return;
            try
            {
                Voice v = Find(name);
                if (v == null || v.Failed) return;
                bool looping = _running && v.Choice.On && v.Choice.Loop;
                if (v.Listening)
                {
                    v.Listening = false;
                    if (!looping)
                    {
                        Halt(v);
                        if (!Wanted(v)) LetGo(v);
                    }
                }
                else if (!(looping && v.Playing))
                {
                    if (!Ready(v)) return;
                    v.Player.Stop();        // from its beginning
                    v.Player.Play();
                    v.Playing = true;
                    v.Listening = true;
                    // In a playing arrangement its next time is counted from the end of this one.
                    if (!double.IsNaN(v.Seconds)) _plan.After(v.InPlan, Now + v.Seconds);
                    Tick();
                }
            }
            catch (Exception)
            {
                // nothing is heard this time
            }
            Tell();
        }

        /// <summary>What a sound is doing.</summary>
        public Status StatusOf(string name)
        {
            Voice v = Find(name);
            if (v == null) return new Status(State.Idle, double.NaN, double.NaN, false);
            if (v.Failed) return new Status(State.Failed, double.NaN, v.Seconds, false);
            if (v.Playing) return new Status(State.Playing, double.NaN, v.Seconds, v.Listening);
            if (_running && v.Choice.On)
            {
                double next = v.Choice.Loop ? double.NaN : _plan.Next(v.InPlan);
                if (double.IsNaN(next)) return new Status(State.Opening, double.NaN, v.Seconds, false);
                return new Status(State.Waiting, Math.Max(0.0, next - Now), v.Seconds, false);
            }
            return new Status(State.Idle, double.NaN, v.Seconds, false);
        }

        /// <summary>The sound's length in seconds; NaN while it is not known.</summary>
        public double SecondsOf(string name) => Find(name)?.Seconds ?? double.NaN;

        /// <summary>Begins whatever the plan says is to begin at this
        /// moment. The timer calls it four times a second while anything is
        /// heard or planned.</summary>
        internal void Advance(double now)
        {
            if (_disposed) return;
            try
            {
                if (_running)
                {
                    foreach (int k in _plan.Due(now))
                    {
                        Voice v = _voices.Find(o => o.InPlan == k);
                        if (v == null || !Ready(v)) continue;
                        v.Player.Stop();        // from its beginning
                        v.Player.Play();
                        v.Playing = true;
                        v.Listening = false;
                    }
                }
                else if (!_voices.Exists(v => v.Playing))
                {
                    _timer?.Stop();         // nothing is heard and nothing is planned
                }
            }
            catch (Exception)
            {
                // nothing is heard this time; the plan goes on
            }
            Tell();
        }

        public void Dispose()
        {
            if (_disposed) return;
            _disposed = true;
            _running = false;
            try { _timer?.Stop(); } catch (Exception) { /* closing all the same */ }
            _plan.End();
            foreach (Voice v in _voices) Release(v);
        }

        // ---- the sounds -----------------------------------------------------

        /// <summary>In a playing arrangement, does for one sound what its
        /// choice says. heardAtOnce: a sound that comes into the plan is
        /// heard now (the user has just checked it) and not after a wait.</summary>
        private void Set(Voice v, double now, bool heardAtOnce)
        {
            _plan.SetRule(v.InPlan, v.Choice.Rule(), now);
            if (!v.Choice.On || v.Failed)
            {
                _plan.SetIn(v.InPlan, false, now);
                if (!v.Listening) LetGo(v);
            }
            else if (v.Choice.Loop)
            {
                _plan.SetIn(v.InPlan, false, now);
                v.Listening = false;
                if (!v.Playing) Play(v);
            }
            else if (!_plan.IsIn(v.InPlan))
            {
                if (v.Playing && v.Player != null)
                {
                    // It was being heard over and over, or by itself: left to end, then silent by its rule.
                    _plan.SetIn(v.InPlan, true, now);
                    double left = double.IsNaN(v.Seconds) ? 0.0 : Math.Max(0.0, v.Seconds - v.Player.Position.TotalSeconds);
                    _plan.After(v.InPlan, now + left);
                }
                else
                {
                    _plan.SetIn(v.InPlan, true, now, heardAtOnce);
                    Ready(v);
                }
            }
        }

        /// <summary>One of the checked sounds that are heard now and then,
        /// each with the same chance: the number it goes by in the plan, or
        /// -1 when there is none.</summary>
        private int Opener()
        {
            int chosen = -1, among = 0;
            foreach (Voice v in _voices)
            {
                if (!v.Choice.On || v.Choice.Loop || v.Failed) continue;
                among++;
                if (_pick.Next(among) == 0) chosen = v.InPlan;
            }
            return chosen;
        }

        /// <summary>The file is wanted open: it is being heard, or it is
        /// one of the sounds of the playing arrangement.</summary>
        private bool Wanted(Voice v) => v.Playing || v.Listening || (_running && v.Choice.On && !v.Failed);

        /// <summary>Writes down what the file is like, to know later whether
        /// another file has been put in its place.</summary>
        private static void Stamp(Voice v)
        {
            try
            {
                var info = new FileInfo(v.File);
                v.Size = info.Exists ? info.Length : -1;
                v.Written = info.Exists ? info.LastWriteTimeUtc : default;
            }
            catch (Exception)
            {
                v.Size = -1;
            }
        }

        private static bool Replaced(Voice v)
        {
            try
            {
                var info = new FileInfo(v.File);
                return info.Exists && (info.Length != v.Size || info.LastWriteTimeUtc != v.Written);
            }
            catch (Exception)
            {
                return false;
            }
        }

        private double LoudnessOf(Voice v) => AmbientPlayer.Loudness(v.Choice.Volume) * AmbientPlayer.Loudness(_allPlace);

        private void SetLoudness(Voice v)
        {
            if (v.Player == null) return;
            try { v.Player.Volume = LoudnessOf(v); } catch (Exception) { /* as loud as it was */ }
        }

        /// <summary>Makes the sound's player and opens its file, if that has
        /// not been done. False when the file could not be played.</summary>
        private bool Ready(Voice v)
        {
            if (v.Failed) return false;
            if (v.Player != null) return true;
            var player = new MediaPlayer { IsMuted = AmbientPlayer.Silent, Volume = LoudnessOf(v) };
            // A player that has been let go may still tell of itself: only the voice's own is heeded.
            player.MediaOpened += (_, __) => { if (v.Player == player) WhenOpened(v); };
            player.MediaEnded += (_, __) => { if (v.Player == player) WhenEnded(v); };
            player.MediaFailed += (_, __) => { if (v.Player == player) WhenFailed(v); };
            v.Player = player;
            v.Opened = false;
            player.Open(new Uri(v.File, UriKind.Absolute));
            return true;
        }

        private void Play(Voice v)
        {
            if (!Ready(v)) return;
            v.Player.Play();
            v.Playing = true;
        }

        /// <summary>Stops where it is, to go on from there.</summary>
        private static void Pause(Voice v)
        {
            v.Playing = false;
            try { v.Player?.Pause(); } catch (Exception) { /* silent all the same */ }
        }

        /// <summary>Stops, and is at its beginning again.</summary>
        private static void Halt(Voice v)
        {
            v.Playing = false;
            try { v.Player?.Stop(); } catch (Exception) { /* silent all the same */ }
        }

        /// <summary>The sound falls silent, and its file is let go, unless
        /// the file is still being opened: then it is left to open, so that
        /// its length is learned, and let go after that (WhenOpened).</summary>
        private static void LetGo(Voice v)
        {
            if (v.Player != null && !v.Opened && !v.Failed)
            {
                Halt(v);
                v.Listening = false;
                return;
            }
            Release(v);
        }

        /// <summary>Lets go, a moment from now, of a file that is not
        /// wanted then: a player is not closed while it is telling of
        /// itself.</summary>
        private void LetGoLater(Voice v)
        {
            try
            {
                Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() =>
                {
                    if (_disposed || v.Player == null || Wanted(v)) return;
                    Release(v);
                    Tell();
                }));
            }
            catch (Exception)
            {
                // it stays open until the window closes
            }
        }

        /// <summary>Lets the file go: its player is closed.</summary>
        private static void Release(Voice v)
        {
            MediaPlayer player = v.Player;
            v.Player = null;
            v.Opened = false;
            v.Playing = false;
            v.Listening = false;
            if (player == null) return;
            try
            {
                player.Stop();
                player.Close();
            }
            catch (Exception)
            {
                // let go all the same
            }
        }

        private void WhenOpened(Voice v)
        {
            if (_disposed) return;
            try
            {
                v.Opened = true;
                if (v.Player.NaturalDuration.HasTimeSpan) v.Seconds = v.Player.NaturalDuration.TimeSpan.TotalSeconds;
                _plan.SetLength(v.InPlan, v.Seconds, Now);
                if (!Wanted(v)) LetGoLater(v);
            }
            catch (Exception)
            {
                // its length stays unknown
            }
            Tell();
        }

        private void WhenEnded(Voice v)
        {
            if (_disposed) return;
            try
            {
                if (_running && v.Choice.On && v.Choice.Loop && !v.Failed)
                {
                    v.Listening = false;
                    v.Player.Position = TimeSpan.Zero;      // over again
                    v.Player.Play();
                }
                else
                {
                    v.Player.Stop();
                    v.Playing = false;
                    v.Listening = false;
                    if (!Wanted(v)) LetGoLater(v);
                }
            }
            catch (Exception)
            {
                v.Playing = false;
                v.Listening = false;
            }
            Tell();
        }

        private void WhenFailed(Voice v)
        {
            v.Failed = true;
            v.Playing = false;
            v.Listening = false;
            if (_disposed) return;
            try { _plan.SetIn(v.InPlan, false, Now); } catch (Exception) { /* never due all the same */ }
            Tell();
        }

        /// <summary>The timer runs while anything is heard or planned.</summary>
        private void Tick()
        {
            if (_timer == null)
            {
                _timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(250) };
                _timer.Tick += (_, __) => Advance(Now);
            }
            _timer.Start();
        }

        private void Tell()
        {
            try { Moved?.Invoke(); } catch (Exception) { /* told if it can be */ }
        }
    }
}
