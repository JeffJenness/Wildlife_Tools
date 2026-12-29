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
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;
using WildlifeTools.Ambient;

namespace WildlifeTools.Ripples
{
    /// <summary>
    /// Where the six sliders of the water in the Ripples window, and the three
    /// of the loudness of its sounds, are kept from one use
    /// of the window to the next, so that "once the settings are set, then
    /// the user can just look at the water" (Jeff Jenness, 28 December
    /// 2026). The file is beside the add-in's other kept settings:
    ///     %LOCALAPPDATA%\JennessEnterprises\WildlifeTools\ripples_settings.json
    ///
    /// Kept with them is whether the settings were open when the window was
    /// closed. ArcGIS Pro gives the window back the size it had, and that
    /// size has the width of the open settings in it; so the settings come
    /// back open or closed as they were left, and the water has the room it
    /// had.
    ///
    /// The pictures a second are NOT kept: the window opens on Automatic
    /// each time (his decision, 28 December 2026: "Leave as opening on
    /// automatic each time"). Nor is the shape of the water. Nor is
    /// whether a sound was on: the window always opens silent, so that it
    /// never begins a sound nobody asked for; only how loud each sound was
    /// is kept.
    ///
    /// A file written by build 1.128.151.14, which had a slider for the
    /// thickness of the water, may hold a "viscosity". There is no such
    /// thing any more (28 December 2026), and it is passed over.
    ///
    /// Reading and writing never throw: a window to rest the eyes on must
    /// not be able to trouble the session. A file that cannot be read, or
    /// that holds something that is not a number from 0 to 1, gives the
    /// usual settings.
    /// </summary>
    internal sealed class RipplesStore
    {
        [JsonPropertyName("ring_speed")] public double RingSpeed { get; set; } = RippleSettings.Usual.RingSpeed;
        [JsonPropertyName("ring_life")] public double RingLife { get; set; } = RippleSettings.Usual.RingLife;
        [JsonPropertyName("color")] public double Colour { get; set; } = RippleSettings.Usual.Colour;
        [JsonPropertyName("color_stay")] public double ColourStay { get; set; } = RippleSettings.Usual.ColourStay;
        [JsonPropertyName("swirl")] public double Swirl { get; set; } = RippleSettings.Usual.Swirl;
        [JsonPropertyName("map_shows")] public double MapShows { get; set; } = RippleSettings.Usual.MapShows;
        [JsonPropertyName("rain_volume")] public double RainVolume { get; set; } = AmbientPlayer.UsualVolume;
        [JsonPropertyName("nature_volume")] public double NatureVolume { get; set; } = AmbientPlayer.UsualVolume;
        [JsonPropertyName("splash_volume")] public double SplashVolume { get; set; } = AmbientPlayer.UsualVolume;
        [JsonPropertyName("settings_open")] public bool SideOpen { get; set; }

        /// <summary>The six sliders of the water. RippleSettings takes
        /// whatever it is handed and brings it into 0 to 1.</summary>
        public RippleSettings Dials() => new RippleSettings(RingSpeed, RingLife, Colour, ColourStay, Swirl, MapShows);

        private static double Place(double value) =>
            double.IsNaN(value) || double.IsInfinity(value) ? AmbientPlayer.UsualVolume : Math.Max(0.0, Math.Min(1.0, value));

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
            return Path.Combine(folder, "ripples_settings.json");
        }

        /// <summary>What was kept, or the usual settings with the sidebar closed. Never null.</summary>
        public static RipplesStore Load()
        {
            try
            {
                string p = PathToFile();
                if (File.Exists(p))
                {
                    RipplesStore kept = JsonSerializer.Deserialize<RipplesStore>(File.ReadAllText(p));
                    if (kept != null)
                    {
                        kept.RainVolume = Place(kept.RainVolume);
                        kept.NatureVolume = Place(kept.NatureVolume);
                        kept.SplashVolume = Place(kept.SplashVolume);
                        return kept;
                    }
                }
            }
            catch (Exception)
            {
                // the usual settings
            }
            return new RipplesStore();
        }

        /// <summary>Keeps the sliders, and whether the settings are open.</summary>
        public static void Save(RippleSettings dials, bool sideOpen, double rainVolume, double natureVolume, double splashVolume)
        {
            if (dials == null) return;
            try
            {
                string p = PathToFile();
                Directory.CreateDirectory(Path.GetDirectoryName(p));
                var kept = new RipplesStore
                {
                    RingSpeed = dials.RingSpeed,
                    RingLife = dials.RingLife,
                    Colour = dials.Colour,
                    ColourStay = dials.ColourStay,
                    Swirl = dials.Swirl,
                    MapShows = dials.MapShows,
                    RainVolume = Place(rainVolume),
                    NatureVolume = Place(natureVolume),
                    SplashVolume = Place(splashVolume),
                    SideOpen = sideOpen,
                };
                File.WriteAllText(p, JsonSerializer.Serialize(kept, new JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception)
            {
                // kept if it can be; the window closes all the same
            }
        }
    }
}
