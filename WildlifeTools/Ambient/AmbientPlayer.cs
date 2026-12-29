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
    /// The sounds of the Ripples window (Jeff Jenness, 27 and 28 December
    /// 2026): "two checkboxes for general sound, each with a volume
    /// slider", and a third for the splash of a stone.
    ///
    ///   Rain: the recording of thunder and rain "on repeat".
    ///
    ///   Nature sounds, "for now": the recording of the lake "played on
    ///   repeat"; the coyotes "played randomly, with first play randomly
    ///   located between 10 seconds and 3 minutes, then with a random gap
    ///   spaced between 5 and 10 minutes per repeat"; and "All the rest of
    ///   the sound files played randomly, with gaps spaced 3 and 5 times
    ///   their time length." (SoundPlan holds those rules.) And, when he
    ///   had heard it: "Let's play one of the bird calls right at the
    ///   beginning of the "nature sounds" because otherwise it starts very
    ///   quiet and I wasn't even sure if it was running for a while." So one
    ///   of the recordings in OpenerFiles, by chance, is heard as soon as
    ///   the box is checked.
    ///
    /// The recordings are the MP3 files in the folder "Sounds" beside the
    /// add-in's own files: public-domain recordings of the U.S. National
    /// Park Service, which asks to be credited as "National Park Service";
    /// Audio_Citations.md in that folder says where each comes from. "All
    /// the rest" is every MP3 file in that folder that is not one of the
    /// three that are named here, so a recording added to the folder joins
    /// them without a change to this code.
    ///
    ///   Splash: "I'd like that sound when people click the pond" ... "let's
    ///   add a box and volume slider and see how that works." One of ten
    ///   splashes, by chance, at each click on the water. They are the WAV
    ///   files in the folder "Splashes" inside "Sounds": the ten splashes of
    ///   "water_splash_10shots.wav" by vibe_crc (freesound.org/s/50623),
    ///   given to the public domain (Creative Commons 0), each cut out as a
    ///   small file of its own (DevScripts/ripples_splashes.py;
    ///   Splash_Citation.md in that folder).
    ///
    /// Each recording is played by a MediaPlayer of its own, the player that
    /// is part of WPF: nothing is installed for it, several play together,
    /// and each has a loudness of its own. A file is only ever opened as
    /// sound. Nothing is opened, and no player is made, until one of the
    /// sounds is first switched on.
    ///
    /// Everything here is done on the thread of the window that made it (a
    /// MediaPlayer belongs to one thread). It costs that thread next to
    /// nothing: the playing is done by Windows on threads of its own, and
    /// while the nature sounds are on this class looks at its plan four
    /// times a second.
    ///
    /// Nothing here throws: a window to rest the eyes on must not be able to
    /// trouble the session. On a computer that cannot play the files (a
    /// Windows edition without its media parts, a missing file) Trouble says
    /// so in a sentence, and there is silence.
    /// </summary>
    public sealed class AmbientPlayer : IDisposable
    {
        /// <summary>Thunder and rain: played over and over while the rain is on.</summary>
        public const string RainFile = "Yellowstone_Thunder_Low.mp3";

        /// <summary>The lake at night: played over and over while the nature sounds are on.</summary>
        public const string LakeFile = "yell-YELLLakeSoundscape20160914T14ms_Low_Repeat.mp3";

        /// <summary>The coyotes: heard now and then, by a rule of their own.</summary>
        public const string CoyotesFile = "yell-YELLCoyotes20160505SM31_Low.mp3";

        /// <summary>
        /// The bird calls one of which is heard at once when the nature
        /// sounds are switched on, so that the user hears that they are on
        /// (the lake at night is quiet). They are the four that are heard
        /// soon after they begin. Measured on the files themselves, as
        /// Windows decodes them (28 December 2026): the first tenth of a
        /// second in which the recording is twice as loud as the lake
        /// usually is comes 0.3 s into the dawn chorus, 0.6 s into the
        /// red-winged blackbird, 1.6 s into the warbling vireos and 2.5 s
        /// into the Savannah sparrow. The other two bird calls begin with
        /// a silence and are left to their rule: the green-tailed towhee
        /// (3.4 s) and the loon (19.5 s; its calls are distant ones).
        /// </summary>
        internal static readonly string[] OpenerFiles =
        {
            "yell-YELLDawnChorus_Low.mp3",
            "yell-YELLredwingedblackbird20150427_Low.mp3",
            "yell-YELLWarblingVireoMammoth20150614T29ms_Low.mp3",
            "yell-YELLSavannahSparrow20150617T22_Low.mp3",
        };

        /// <summary>Where a volume slider stands when the tool is new, from 0 to 1.</summary>
        public const double UsualVolume = 0.7;

        /// <summary>For tests only: every player is muted, so that a test
        /// opens and plays the real files and nothing is heard.</summary>
        internal static bool Silent;

        /// <summary>For tests only: a folder that stands in for the add-in's "Sounds".</summary>
        internal static string FolderOverride;

        /// <summary>One recording and its player.</summary>
        internal sealed class Voice
        {
            public string Name, File;
            public bool Rain;               // it belongs to the rain; otherwise to the nature sounds
            public bool Splash;             // one of the splashes of a stone
            public double Began;            // when it was last begun (a splash)
            public bool Loop;               // played over and over; otherwise now and then, by the plan
            public bool Opens;              // it may be the one that is heard at once when the nature sounds are switched on
            public int InPlan = -1;         // the number it goes by in the plan
            public MediaPlayer Player;      // made when it is first needed
            public bool Opened, Failed, Playing;
            public double Seconds = double.NaN;     // its length, known once it has been opened
        }

        /// <summary>The folder, inside that of the recordings, of the splashes: one WAV file to a splash.</summary>
        public const string SplashFolder = "Splashes";

        private readonly List<Voice> _voices = new List<Voice>();
        private readonly List<Voice> _splashes = new List<Voice>();
        private readonly Random _pick;              // which splash is heard, and which bird call opens the nature sounds
        private int _lastSplash = -1;
        private readonly SoundPlan _plan;
        private readonly Stopwatch _watch = Stopwatch.StartNew();
        private readonly Func<double> _clock;       // a test's own clock; null in the add-in
        private DispatcherTimer _timer;
        private bool _found, _splashFound, _rainOn, _natureOn, _splashOn, _disposed;
        private double _rainPlace = UsualVolume, _naturePlace = UsualVolume, _splashPlace = UsualVolume;

        /// <summary>The chance and the clock are the computer's own unless
        /// a test hands in its own, to know what must follow.</summary>
        public AmbientPlayer(Random random = null, Func<double> clock = null)
        {
            _pick = random != null ? new Random(random.Next()) : new Random();
            _plan = new SoundPlan(random);
            _clock = clock;
        }

        /// <summary>Null, or a sentence that says why there is no sound.</summary>
        public string Trouble { get; private set; }

        /// <summary>Trouble has something new to say.</summary>
        public event Action TroubleChanged;

        internal IReadOnlyList<Voice> Voices => _voices;

        /// <summary>The splashes: empty until the splash is first switched on.</summary>
        internal IReadOnlyList<Voice> Splashes => _splashes;

        internal SoundPlan Plan => _plan;

        /// <summary>The seconds the plan counts in.</summary>
        internal double Now => _clock != null ? _clock() : _watch.Elapsed.TotalSeconds;

        internal bool Disposed => _disposed;

        /// <summary>The folder of the recordings: "Sounds" beside the add-in's own files.</summary>
        public static string Folder()
        {
            if (!string.IsNullOrEmpty(FolderOverride)) return FolderOverride;
            string beside = Path.GetDirectoryName(typeof(AmbientPlayer).Assembly.Location);
            return Path.Combine(beside ?? ".", "Sounds");
        }

        /// <summary>How loud a player is (0 to 1, as MediaPlayer counts it)
        /// for a place of the slider (0 to 1). The square: the ear hears
        /// equal steps of the slider as nearer to equal steps of loudness
        /// that way, and the left part of the slider is of use.</summary>
        public static double Loudness(double place)
        {
            if (double.IsNaN(place)) place = UsualVolume;
            place = Math.Max(0.0, Math.Min(1.0, place));
            return place * place;
        }

        /// <summary>Thunder and rain, over and over.</summary>
        public bool RainOn
        {
            get => _rainOn;
            set
            {
                if (_disposed || value == _rainOn) return;
                _rainOn = value;
                try
                {
                    Find();
                    bool any = false;
                    foreach (Voice v in _voices)
                    {
                        if (!v.Rain) continue;
                        any = true;
                        if (value) Play(v);
                        else Pause(v);
                    }
                    if (value && !any) Say("Sound is not available: the recording of the rain was not found.");
                }
                catch (Exception)
                {
                    Say("This computer could not play the sound.");
                }
            }
        }

        /// <summary>The lake over and over, and the other recordings now and then.</summary>
        public bool NatureOn
        {
            get => _natureOn;
            set
            {
                if (_disposed || value == _natureOn) return;
                _natureOn = value;
                try
                {
                    Find();
                    if (value)
                    {
                        bool any = false;
                        // A recording whose length is not yet known is planned when it has opened, and
                        // the one that opens is heard then: the first time, a moment after the box is checked.
                        _plan.Begin(Now, Opener());
                        foreach (Voice v in _voices)
                        {
                            if (v.Rain) continue;
                            if (v.Loop)
                            {
                                any = true;
                                Play(v);
                            }
                            else
                            {
                                Ready(v);       // opened now, so that its length is known; heard when the plan says
                            }
                        }
                        if (!any) Say("Sound is not available: the recording of the lake was not found.");
                        if (_timer == null)
                        {
                            _timer = new DispatcherTimer(DispatcherPriority.Background) { Interval = TimeSpan.FromMilliseconds(250) };
                            _timer.Tick += (_, __) => Advance(Now);
                        }
                        _timer.Start();
                    }
                    else
                    {
                        _timer?.Stop();
                        _plan.End();
                        foreach (Voice v in _voices)
                        {
                            if (v.Rain) continue;
                            if (v.Loop) Pause(v);
                            else Halt(v);
                        }
                    }
                }
                catch (Exception)
                {
                    Say("This computer could not play the sound.");
                }
            }
        }

        /// <summary>The splash of a stone, at each click on the water (Splash).</summary>
        public bool SplashOn
        {
            get => _splashOn;
            set
            {
                if (_disposed || value == _splashOn) return;
                _splashOn = value;
                try
                {
                    if (value)
                    {
                        FindSplashes();
                        // Opened now, so that a splash is heard at the click and not when its file has been read.
                        foreach (Voice v in _splashes) Ready(v);
                        if (_splashes.Count == 0) Say("Sound is not available: the recordings of the splash were not found.");
                    }
                    else
                    {
                        foreach (Voice v in _splashes) Halt(v);
                    }
                }
                catch (Exception)
                {
                    Say("This computer could not play the sound.");
                }
            }
        }

        /// <summary>Where the slider of the rain stands, 0 to 1.</summary>
        public double RainVolume
        {
            get => _rainPlace;
            set
            {
                _rainPlace = Place(value);
                SetLoudness();
            }
        }

        /// <summary>Where the slider of the nature sounds stands, 0 to 1.</summary>
        public double NatureVolume
        {
            get => _naturePlace;
            set
            {
                _naturePlace = Place(value);
                SetLoudness();
            }
        }

        /// <summary>Where the slider of the splash stands, 0 to 1.</summary>
        public double SplashVolume
        {
            get => _splashPlace;
            set
            {
                _splashPlace = Place(value);
                SetLoudness();
            }
        }

        /// <summary>Splashes begun since this was made (none while the splash is off).</summary>
        public int SplashesHeard { get; private set; }

        /// <summary>
        /// A stone has gone into the water: one of the splashes is heard, if
        /// the splash is on. Which one is of chance, and never the one heard
        /// last. One that is still sounding is left to end while another is
        /// free, so stones thrown quickly are heard one over another; when
        /// every one is sounding, the one that began first begins again.
        /// </summary>
        public void Splash()
        {
            if (_disposed || !_splashOn) return;
            try
            {
                Voice chosen = null, first = null;
                int free = 0;
                for (int k = 0; k < _splashes.Count; k++)
                {
                    Voice v = _splashes[k];
                    if (v.Failed) continue;
                    if (first == null || v.Began < first.Began) first = v;
                    if (v.Playing || k == _lastSplash) continue;
                    free++;
                    if (_pick.Next(free) == 0) chosen = v;      // each of the free ones with the same chance
                }
                if (chosen == null) chosen = first;
                if (chosen == null || !Ready(chosen)) return;
                chosen.Player.Stop();           // from its beginning
                chosen.Player.Play();
                chosen.Playing = true;
                chosen.Began = Now;
                _lastSplash = _splashes.IndexOf(chosen);
                SplashesHeard++;
            }
            catch (Exception)
            {
                // nothing is heard this time
            }
        }

        /// <summary>One of the recordings that may open the nature sounds,
        /// each with the same chance: the number it goes by in the plan, or
        /// -1 when none of them is there to be played.</summary>
        private int Opener()
        {
            int chosen = -1, among = 0;
            foreach (Voice v in _voices)
            {
                if (!v.Opens || v.Failed || v.InPlan < 0) continue;
                among++;
                if (_pick.Next(among) == 0) chosen = v.InPlan;
            }
            return chosen;
        }

        /// <summary>Begins whatever the plan says is to begin at this
        /// moment. The timer calls it four times a second while the nature
        /// sounds are on.</summary>
        internal void Advance(double now)
        {
            if (_disposed || !_natureOn) return;
            try
            {
                foreach (int k in _plan.Due(now))
                {
                    foreach (Voice v in _voices)
                    {
                        if (v.InPlan != k) continue;
                        if (!Ready(v)) break;
                        v.Player.Stop();        // from its beginning
                        v.Player.Play();
                        v.Playing = true;
                        break;
                    }
                }
            }
            catch (Exception)
            {
                // nothing is heard this time; the plan goes on
            }
        }

        public void Dispose()
        {
            if (_disposed) return;
            _disposed = true;
            _rainOn = false;
            _natureOn = false;
            _splashOn = false;
            try { _timer?.Stop(); } catch (Exception) { /* closing all the same */ }
            _plan.End();
            foreach (List<Voice> voices in new[] { _voices, _splashes })
            {
                foreach (Voice v in voices)
                {
                    try
                    {
                        v.Player?.Stop();
                        v.Player?.Close();
                    }
                    catch (Exception)
                    {
                        // closing all the same
                    }
                    v.Player = null;
                    v.Playing = false;
                }
            }
        }

        // ---- the recordings ------------------------------------------------

        /// <summary>Lists the recordings, once: every MP3 file in the folder, by its name.</summary>
        private void Find()
        {
            if (_found) return;
            _found = true;
            string folder = Folder();
            if (!Directory.Exists(folder))
            {
                Say("Sound is not available: the recordings were not found.");
                return;
            }
            string[] files = Directory.GetFiles(folder, "*.mp3");
            Array.Sort(files, StringComparer.OrdinalIgnoreCase);
            foreach (string file in files)
            {
                string name = Path.GetFileName(file);
                var v = new Voice { Name = name, File = file };
                if (Same(name, RainFile))
                {
                    v.Rain = true;
                    v.Loop = true;
                }
                else if (Same(name, LakeFile))
                {
                    v.Loop = true;
                }
                else
                {
                    v.InPlan = _plan.Add(Same(name, CoyotesFile) ? SoundPlan.Rule.Coyotes : SoundPlan.Rule.Others);
                    v.Opens = Array.Exists(OpenerFiles, opener => Same(name, opener));
                }
                _voices.Add(v);
            }
        }

        /// <summary>Lists the splashes, once: every WAV file in their folder, by its name.</summary>
        private void FindSplashes()
        {
            if (_splashFound) return;
            _splashFound = true;
            string folder = Path.Combine(Folder(), SplashFolder);
            if (!Directory.Exists(folder)) return;
            string[] files = Directory.GetFiles(folder, "*.wav");
            Array.Sort(files, StringComparer.OrdinalIgnoreCase);
            foreach (string file in files) _splashes.Add(new Voice { Name = Path.GetFileName(file), File = file, Splash = true });
        }

        private static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

        /// <summary>Makes the recording's player and opens its file, if that
        /// has not been done. False when the file could not be played.</summary>
        private bool Ready(Voice v)
        {
            if (v.Failed) return false;
            if (v.Player != null) return true;
            var player = new MediaPlayer { IsMuted = Silent, Volume = Loudness(PlaceOf(v)) };
            player.MediaOpened += (_, __) => WhenOpened(v);
            player.MediaEnded += (_, __) => WhenEnded(v);
            player.MediaFailed += (_, __) => WhenFailed(v);
            v.Player = player;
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
            v.Player?.Pause();
        }

        /// <summary>Stops, and is at its beginning again.</summary>
        private static void Halt(Voice v)
        {
            v.Playing = false;
            v.Player?.Stop();
        }

        private bool On(Voice v) => v.Splash ? _splashOn : v.Rain ? _rainOn : _natureOn;

        /// <summary>Where the slider of a recording's loudness stands.</summary>
        private double PlaceOf(Voice v) => v.Splash ? _splashPlace : v.Rain ? _rainPlace : _naturePlace;

        private void WhenOpened(Voice v)
        {
            if (_disposed || v.Player == null) return;
            try
            {
                v.Opened = true;
                if (v.Player.NaturalDuration.HasTimeSpan) v.Seconds = v.Player.NaturalDuration.TimeSpan.TotalSeconds;
                if (v.InPlan >= 0) _plan.SetLength(v.InPlan, v.Seconds, Now);
            }
            catch (Exception)
            {
                // its length stays unknown, and it is not planned
            }
        }

        private void WhenEnded(Voice v)
        {
            if (_disposed || v.Player == null) return;
            try
            {
                if (v.Loop && On(v))
                {
                    v.Player.Position = TimeSpan.Zero;      // over again
                    v.Player.Play();
                }
                else
                {
                    v.Player.Stop();
                    v.Playing = false;
                }
            }
            catch (Exception)
            {
                v.Playing = false;
            }
        }

        private void WhenFailed(Voice v)
        {
            v.Failed = true;
            v.Playing = false;
            if (_disposed) return;
            // One of the recordings heard now and then is left out in silence, and so is one splash
            // of several. Without the recording that is played over and over, or with no splash left,
            // there is no sound to speak of, and the user is told.
            if (v.Loop || (v.Splash && _splashes.TrueForAll(s => s.Failed))) Say("This computer could not play the sound.");
        }

        /// <summary>Every player as loud as its slider says.</summary>
        private void SetLoudness()
        {
            foreach (List<Voice> voices in new[] { _voices, _splashes })
            {
                foreach (Voice v in voices)
                {
                    if (v.Player == null) continue;
                    try { v.Player.Volume = Loudness(PlaceOf(v)); } catch (Exception) { /* as loud as it was */ }
                }
            }
        }

        private static double Place(double value) =>
            double.IsNaN(value) ? UsualVolume : Math.Max(0.0, Math.Min(1.0, value));

        private void Say(string trouble)
        {
            if (Trouble == trouble) return;
            Trouble = trouble;
            try { TroubleChanged?.Invoke(); } catch (Exception) { /* told if it can be */ }
        }
    }
}
