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
using System.ComponentModel;
using System.Globalization;
using System.Windows;

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// One row of the list in the Ambient Sounds window: a sound file, what
    /// the user has chosen for it (SoundChoice), and what it is doing. The
    /// controls of the row read and write this; the window is told of each
    /// change (Changed) and passes it on to the player.
    ///
    /// The two silences are typed. What is typed is only ever read as a
    /// number: text that is no number, or a number that cannot be used,
    /// marks its box and changes nothing, and the last number that could be
    /// used stays in force.
    /// </summary>
    public sealed class SoundRow : INotifyPropertyChanged
    {
        /// <summary>What was changed, as the window is told it.</summary>
        public enum Change
        {
            /// <summary>Whether the sound is checked, or how it plays.</summary>
            Choice,
            /// <summary>The silence between two times it is heard.</summary>
            Silence,
            /// <summary>Its loudness.</summary>
            Volume,
        }

        private readonly SoundChoice _c;
        private string _least, _most, _length = "", _status = "";
        private bool _leastBad, _mostBad, _listening, _failed;

        public SoundRow(string file, SoundChoice choice)
        {
            _c = choice ?? throw new ArgumentNullException(nameof(choice));
            FileName = System.IO.Path.GetFileName(file);
            Title = SoundFolder.TitleOf(FileName);
            SoundFolder.Known known = SoundFolder.KnownAs(FileName);
            About = known == null
                ? "File: " + FileName
                : known.About + Environment.NewLine + SoundFolder.KnownCredit + Environment.NewLine + "File: " + FileName;
            _least = Text(_c.Least);
            _most = Text(_c.Most);
        }

        public event PropertyChangedEventHandler PropertyChanged;

        /// <summary>The user has changed something in the row.</summary>
        public event Action<SoundRow, Change> Changed;

        /// <summary>The file's name, without its folder.</summary>
        public string FileName { get; }

        /// <summary>The name the sound is listed under.</summary>
        public string Title { get; }

        /// <summary>Where the sound comes from, and its file's name.</summary>
        public string About { get; }

        public SoundChoice Choice => _c;

        /// <summary>The sound is one of those that are played.</summary>
        public bool On
        {
            get => _c.On;
            set
            {
                if (_c.On == value) return;
                _c.On = value;
                Raise(nameof(On));
                Changed?.Invoke(this, Change.Choice);
            }
        }

        /// <summary>0: over and over. 1: now and then.</summary>
        public int HowIndex
        {
            get => _c.Loop ? 0 : 1;
            set
            {
                if (value != 0 && value != 1) return;
                bool loop = value == 0;
                if (_c.Loop == loop) return;
                _c.Loop = loop;
                Raise(nameof(HowIndex));
                Raise(nameof(SilenceVisibility));
                Changed?.Invoke(this, Change.Choice);
            }
        }

        /// <summary>The silence is shown only for a sound that is heard now
        /// and then. Hidden keeps its place, so that the rows stay in line.</summary>
        public Visibility SilenceVisibility => _c.Loop ? Visibility.Hidden : Visibility.Visible;

        /// <summary>The shortest silence, as it is typed.</summary>
        public string LeastText
        {
            get => _least;
            set
            {
                _least = value ?? "";
                bool good = Read(_least, out double number) && SoundChoice.Fits(number, _c.Unit);
                SetBad(ref _leastBad, !good, nameof(LeastTag));
                Raise(nameof(LeastText));
                if (!good || number == _c.Least) return;
                _c.Least = number;
                Changed?.Invoke(this, Change.Silence);
            }
        }

        /// <summary>The longest silence, as it is typed.</summary>
        public string MostText
        {
            get => _most;
            set
            {
                _most = value ?? "";
                bool good = Read(_most, out double number) && SoundChoice.Fits(number, _c.Unit);
                SetBad(ref _mostBad, !good, nameof(MostTag));
                Raise(nameof(MostText));
                if (!good || number == _c.Most) return;
                _c.Most = number;
                Changed?.Invoke(this, Change.Silence);
            }
        }

        /// <summary>"bad" marks the box of the shortest silence: its text cannot be used.</summary>
        public string LeastTag => _leastBad ? "bad" : null;

        /// <summary>"bad" marks the box of the longest silence.</summary>
        public string MostTag => _mostBad ? "bad" : null;

        /// <summary>What the two numbers count: 0 seconds, 1 minutes, 2
        /// times the sound's own length. The numbers stay as they are typed.</summary>
        public int UnitIndex
        {
            get => Math.Max(0, Array.IndexOf(SoundChoice.Units, _c.Unit));
            set
            {
                if (value < 0 || value >= SoundChoice.Units.Length || SoundChoice.Units[value] == _c.Unit) return;
                _c.Unit = SoundChoice.Units[value];
                Raise(nameof(UnitIndex));
                // A number that could be used in the old unit may be too large for the new one, and the other way round.
                Reread();
                Changed?.Invoke(this, Change.Silence);
            }
        }

        /// <summary>Where the slider of its loudness stands, 0 to 1.</summary>
        public double Volume
        {
            get => _c.Volume;
            set
            {
                double place = double.IsNaN(value) ? AmbientPlayer.UsualVolume : Math.Max(0.0, Math.Min(1.0, value));
                if (place == _c.Volume) return;
                _c.Volume = place;
                Raise(nameof(Volume));
                Changed?.Invoke(this, Change.Volume);
            }
        }

        /// <summary>Its length, in minutes and seconds; empty while that is not known.</summary>
        public string LengthText => _length;

        /// <summary>What it is doing, in a word or two.</summary>
        public string StatusText => _status;

        /// <summary>It is being heard because the user asked to hear it once.</summary>
        public bool IsListening => _listening;

        /// <summary>Its file can be played, as far as is known.</summary>
        public bool CanBePlayed => !_failed;

        public string ListenTip => _failed
            ? "This file could not be played."
            : _listening ? "Stop it." : "Hear this sound once now, from its beginning.";

        /// <summary>Shows what the player says the sound is doing.</summary>
        public void Show(SetupPlayer.Status status)
        {
            string length = double.IsNaN(status.Seconds) ? "" : Clock(status.Seconds);
            string words;
            switch (status.State)
            {
                case SetupPlayer.State.Failed: words = "Cannot be played"; break;
                case SetupPlayer.State.Playing: words = "Playing"; break;
                case SetupPlayer.State.Opening: words = "Opening"; break;
                case SetupPlayer.State.Waiting: words = "Next in " + Clock(Math.Ceiling(status.NextIn)); break;
                default: words = ""; break;
            }
            if (length != _length)
            {
                _length = length;
                Raise(nameof(LengthText));
            }
            if (words != _status)
            {
                _status = words;
                Raise(nameof(StatusText));
            }
            bool failed = status.State == SetupPlayer.State.Failed;
            if (failed != _failed)
            {
                _failed = failed;
                Raise(nameof(CanBePlayed));
                Raise(nameof(ListenTip));
            }
            if (status.Listening != _listening)
            {
                _listening = status.Listening;
                Raise(nameof(IsListening));
                Raise(nameof(ListenTip));
            }
        }

        /// <summary>What was chosen has been changed from outside the row
        /// (the example was loaded): the row shows it. Nobody is told.</summary>
        public void Refresh()
        {
            _least = Text(_c.Least);
            _most = Text(_c.Most);
            _leastBad = false;
            _mostBad = false;
            foreach (string name in new[]
            {
                nameof(On), nameof(HowIndex), nameof(SilenceVisibility), nameof(LeastText), nameof(MostText),
                nameof(LeastTag), nameof(MostTag), nameof(UnitIndex), nameof(Volume),
            })
            {
                Raise(name);
            }
        }

        /// <summary>Reads the two boxes again, by the unit there is now.</summary>
        private void Reread()
        {
            bool good = Read(_least, out double number) && SoundChoice.Fits(number, _c.Unit);
            SetBad(ref _leastBad, !good, nameof(LeastTag));
            if (good) _c.Least = number;
            good = Read(_most, out number) && SoundChoice.Fits(number, _c.Unit);
            SetBad(ref _mostBad, !good, nameof(MostTag));
            if (good) _c.Most = number;
            // A number that is too large for the new unit was in force in the old one: the largest the new one allows.
            if (!SoundChoice.Fits(_c.Least, _c.Unit)) _c.Least = SoundChoice.Limit(_c.Unit);
            if (!SoundChoice.Fits(_c.Most, _c.Unit)) _c.Most = SoundChoice.Limit(_c.Unit);
        }

        private void SetBad(ref bool field, bool bad, string tagName)
        {
            if (field == bad) return;
            field = bad;
            Raise(tagName);
        }

        /// <summary>Text as a number: as numbers are written on this
        /// computer, or with a point. Nothing else is read out of it.</summary>
        internal static bool Read(string text, out double number)
        {
            number = double.NaN;
            if (string.IsNullOrWhiteSpace(text)) return false;
            string t = text.Trim();
            const NumberStyles style = NumberStyles.AllowDecimalPoint | NumberStyles.AllowLeadingWhite | NumberStyles.AllowTrailingWhite;
            if (!double.TryParse(t, style, CultureInfo.CurrentCulture, out number)
                && !double.TryParse(t, style, CultureInfo.InvariantCulture, out number))
            {
                number = double.NaN;
                return false;
            }
            return !double.IsNaN(number) && !double.IsInfinity(number);
        }

        internal static string Text(double number) =>
            double.IsNaN(number) ? "" : number.ToString("0.###", CultureInfo.CurrentCulture);

        /// <summary>Seconds as minutes and seconds (1:05), or hours, minutes and seconds.</summary>
        internal static string Clock(double seconds)
        {
            if (double.IsNaN(seconds) || double.IsInfinity(seconds) || seconds < 0.0) return "";
            long whole = (long)Math.Round(seconds);
            long h = whole / 3600, m = whole % 3600 / 60, s = whole % 60;
            return h > 0
                ? h.ToString(CultureInfo.InvariantCulture) + ":" + m.ToString("00", CultureInfo.InvariantCulture) + ":" + s.ToString("00", CultureInfo.InvariantCulture)
                : m.ToString(CultureInfo.InvariantCulture) + ":" + s.ToString("00", CultureInfo.InvariantCulture);
        }

        private void Raise(string name) => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
    }
}
