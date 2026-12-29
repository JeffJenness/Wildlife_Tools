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
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// What the user has chosen for one sound file in the Ambient Sounds
    /// window (Jeff Jenness, 28 December 2026: "letting them pick which ones
    /// to play, how often, and with random gap settings if they don't want
    /// it run in a continuous loop"): whether it is played, whether over and
    /// over or now and then, how long it is silent between two times it is
    /// heard (a time taken by chance, anew each time, between two ends), and
    /// how loud it is.
    /// </summary>
    public sealed class SoundChoice
    {
        /// <summary>The units a silence is counted in. "lengths" is the
        /// sound's own length: his rule for the nature sounds of the Ripples
        /// window was "gaps spaced 3 and 5 times their time length".</summary>
        public const string Seconds = "seconds", Minutes = "minutes", Lengths = "lengths";

        /// <summary>The units, in the order the window lists them.</summary>
        public static readonly string[] Units = { Seconds, Minutes, Lengths };

        /// <summary>The file's name, without its folder.</summary>
        [JsonPropertyName("file")] public string File { get; set; }

        /// <summary>It is one of the sounds that are played.</summary>
        [JsonPropertyName("on")] public bool On { get; set; }

        /// <summary>Played over and over; otherwise now and then, with a silence between.</summary>
        [JsonPropertyName("over_and_over")] public bool Loop { get; set; }

        /// <summary>The shortest silence between two times it is heard, in Unit.</summary>
        [JsonPropertyName("silent_least")] public double Least { get; set; } = 3.0;

        /// <summary>The longest silence between two times it is heard, in Unit.</summary>
        [JsonPropertyName("silent_most")] public double Most { get; set; } = 5.0;

        [JsonPropertyName("silent_unit")] public string Unit { get; set; } = Lengths;

        /// <summary>Where the slider of its loudness stands, 0 to 1.</summary>
        [JsonPropertyName("volume")] public double Volume { get; set; } = AmbientPlayer.UsualVolume;

        /// <summary>The longest silence that can be asked for, in a unit: a
        /// day, or a thousand times the sound's length.</summary>
        public static double Limit(string unit) =>
            unit == Seconds ? 86400.0 : unit == Minutes ? 1440.0 : 1000.0;

        /// <summary>Whether a number is a silence that can be asked for in a unit.</summary>
        public static bool Fits(double value, string unit) =>
            !double.IsNaN(value) && !double.IsInfinity(value) && value >= 0.0 && value <= Limit(unit);

        /// <summary>Brings what was read from a file into what the window
        /// can show: a unit that is one of the three, silences that are
        /// numbers within the limit, a loudness from 0 to 1.</summary>
        public void Mend()
        {
            if (Unit != Seconds && Unit != Minutes && Unit != Lengths) Unit = Lengths;
            if (!Fits(Least, Unit)) Least = Math.Min(3.0, Limit(Unit));
            if (!Fits(Most, Unit)) Most = Math.Min(5.0, Limit(Unit));
            if (double.IsNaN(Volume) || double.IsInfinity(Volume)) Volume = AmbientPlayer.UsualVolume;
            Volume = Math.Max(0.0, Math.Min(1.0, Volume));
        }

        private SoundPlan.Span SpanOf(double value)
        {
            if (!Fits(value, Unit)) value = 0.0;
            return Unit == Seconds ? SoundPlan.Span.OfSeconds(value)
                : Unit == Minutes ? SoundPlan.Span.OfSeconds(value * 60.0)
                : SoundPlan.Span.OfLengths(value);
        }

        /// <summary>The rule the plan goes by for this sound when it is
        /// heard now and then. The two ends may have been typed the wrong
        /// way round: the smaller is the shortest silence.</summary>
        public SoundPlan.Rule Rule()
        {
            double least = Fits(Least, Unit) ? Least : 0.0, most = Fits(Most, Unit) ? Most : 0.0;
            return SoundPlan.Rule.Silent(SpanOf(Math.Min(least, most)), SpanOf(Math.Max(least, most)));
        }
    }

    /// <summary>
    /// The arrangement of the Ambient Sounds window: what was chosen for
    /// each sound file, and the loudness of all of them together. It is
    /// kept from one use of the window to the next, beside the add-in's
    /// other kept settings:
    ///     %LOCALAPPDATA%\JennessEnterprises\WildlifeTools\ambient_sounds.json
    ///
    /// Kept with it are the names of the recordings that come with the
    /// add-in and have been copied into the user's folder (SoundFolder), so
    /// that each is copied there once.
    ///
    /// What was chosen for a file stays in the list when the file is no
    /// longer in the folder: if the file comes back, so do its settings.
    ///
    /// Whether the sounds were playing is NOT kept: the window always opens
    /// silent, as the Ripples window does, so that it never begins a sound
    /// nobody asked for.
    ///
    /// Reading and writing never throw. A file that cannot be read, or that
    /// holds something that makes no sense, gives the usual settings.
    /// </summary>
    public sealed class SoundSetup
    {
        [JsonPropertyName("sounds")] public List<SoundChoice> Sounds { get; set; } = new List<SoundChoice>();

        /// <summary>Where the slider of the loudness of all the sounds stands, 0 to 1.</summary>
        [JsonPropertyName("all_volume")] public double AllVolume { get; set; } = 1.0;

        /// <summary>The recordings that come with the add-in and have been copied into the user's folder.</summary>
        [JsonPropertyName("originals_put")] public List<string> OriginalsPut { get; set; } = new List<string>();

        private static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

        /// <summary>
        /// What a file is given when nothing has been chosen for it: not
        /// played. Of the recordings that come with the add-in, the lake at
        /// night and the rain with thunder are over and over, the coyotes
        /// now and then with 5 to 10 minutes of silence, and the birds now
        /// and then with a silence of 3 to 5 times their own length: as the
        /// Ripples window plays them. Any other file: now and then, silent
        /// for 3 to 5 times its own length.
        /// </summary>
        public static SoundChoice Usual(string fileName)
        {
            var c = new SoundChoice { File = fileName };
            switch (SoundFolder.KnownAs(fileName)?.Part ?? SoundFolder.Part.None)
            {
                case SoundFolder.Part.Lake:
                case SoundFolder.Part.Rain:
                    c.Loop = true;
                    break;
                case SoundFolder.Part.Coyotes:
                    c.Least = 5.0;
                    c.Most = 10.0;
                    c.Unit = SoundChoice.Minutes;
                    break;
            }
            return c;
        }

        /// <summary>What was chosen for a file: found by the file's name,
        /// or made with the usual settings and kept. Never null for a name.</summary>
        public SoundChoice For(string fileName)
        {
            if (string.IsNullOrEmpty(fileName)) return null;
            foreach (SoundChoice c in Sounds)
            {
                if (c != null && Same(c.File, fileName)) return c;
            }
            SoundChoice made = Usual(fileName);
            Sounds.Add(made);
            return made;
        }

        /// <summary>
        /// The example (Jeff Jenness, 28 December 2026: "We can give them an
        /// example setup by letting them load up the current arrangment that
        /// creates the "Nature Sounds" from the Ripples tool"). Of the files
        /// that are named, the lake at night is played over and over, the
        /// coyotes now and then with 5 to 10 minutes of silence, and each of
        /// the six birds now and then with a silence of 3 to 5 times its own
        /// length, every one at the usual loudness; the rain with thunder,
        /// which is the other sound of the Ripples window, and every file
        /// that did not come with the add-in are not played.
        /// </summary>
        public void RipplesNatureSounds(IEnumerable<string> fileNames)
        {
            if (fileNames == null) return;
            foreach (string name in fileNames)
            {
                SoundChoice c = For(name);
                if (c == null) continue;
                SoundFolder.Part part = SoundFolder.KnownAs(name)?.Part ?? SoundFolder.Part.None;
                if (part == SoundFolder.Part.None || part == SoundFolder.Part.Rain)
                {
                    c.On = false;
                    continue;
                }
                SoundChoice usual = Usual(name);
                c.On = true;
                c.Loop = usual.Loop;
                c.Least = usual.Least;
                c.Most = usual.Most;
                c.Unit = usual.Unit;
                c.Volume = AmbientPlayer.UsualVolume;
            }
        }

        // ---- kept from one use to the next ----------------------------------

        /// <summary>For tests only: a folder that stands in for the add-in's
        /// own, so that a test never reads or writes the user's file. Null
        /// in the add-in.</summary>
        internal static string FolderOverride;

        internal static string PathToFile()
        {
            string folder = FolderOverride;
            if (string.IsNullOrEmpty(folder))
            {
                string b = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                if (string.IsNullOrEmpty(b)) b = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                folder = Path.Combine(b, "JennessEnterprises", "WildlifeTools");
            }
            return Path.Combine(folder, "ambient_sounds.json");
        }

        /// <summary>What was kept, or a new arrangement in which nothing is chosen. Never null.</summary>
        public static SoundSetup Load()
        {
            try
            {
                string p = PathToFile();
                if (File.Exists(p))
                {
                    SoundSetup kept = JsonSerializer.Deserialize<SoundSetup>(File.ReadAllText(p));
                    if (kept != null)
                    {
                        kept.Mend();
                        return kept;
                    }
                }
            }
            catch (Exception)
            {
                // a new arrangement
            }
            return new SoundSetup();
        }

        /// <summary>Brings what was read into what the window can show.</summary>
        internal void Mend()
        {
            if (Sounds == null) Sounds = new List<SoundChoice>();
            if (OriginalsPut == null) OriginalsPut = new List<string>();
            Sounds.RemoveAll(c => c == null || string.IsNullOrEmpty(c.File));
            OriginalsPut.RemoveAll(string.IsNullOrEmpty);
            // One choice to a file: the first that is found.
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            Sounds.RemoveAll(c => !seen.Add(c.File));
            foreach (SoundChoice c in Sounds) c.Mend();
            if (double.IsNaN(AllVolume) || double.IsInfinity(AllVolume)) AllVolume = 1.0;
            AllVolume = Math.Max(0.0, Math.Min(1.0, AllVolume));
        }

        /// <summary>Keeps the arrangement.</summary>
        public void Save()
        {
            try
            {
                Mend();
                string p = PathToFile();
                Directory.CreateDirectory(Path.GetDirectoryName(p));
                File.WriteAllText(p, JsonSerializer.Serialize(this, new JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception)
            {
                // kept if it can be; the window closes all the same
            }
        }
    }
}
