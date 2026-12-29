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

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// The user's own folder of sound files, which the Ambient Sounds window
    /// lists (Jeff Jenness, 28 December 2026: "listing all the current sound
    /// files in the user's permanent folder location ... This is the place
    /// where the user can download their own sound files if they want").
    /// It is in the add-in's settings area, beside the other things the
    /// add-in keeps from one use to the next (his words of 27 December: "the
    /// add-in's settings area where all the other permanent things are
    /// stored"):
    ///     %LOCALAPPDATA%\JennessEnterprises\WildlifeTools\Ambient_Sounds
    ///
    /// The recordings that come with the add-in (the MP3 files in "Sounds"
    /// beside the add-in's own files, which ArcGIS Pro owns and may replace)
    /// are copied into the folder the first time, so that the list begins
    /// with them. Each is put there once: one that the user has deleted is
    /// not put back unless the user asks (Restore). A file that is in the
    /// folder is never replaced by one of these copies.
    ///
    /// A file counts as a sound by the end of its name alone (Kinds), and a
    /// sound file is only ever handed to the player to be opened as sound:
    /// nothing in a file or in its name is run. Nothing here throws.
    /// </summary>
    public static class SoundFolder
    {
        /// <summary>The folder's name inside the add-in's settings area.</summary>
        public const string Name = "Ambient_Sounds";

        /// <summary>The ends of the names of the files that are listed. Both
        /// kinds were opened and played here by the player that is part of
        /// WPF (28 December 2026).</summary>
        public static readonly string[] Kinds = { ".mp3", ".wav" };

        /// <summary>For tests only: a folder that stands in for the user's.</summary>
        internal static string FolderOverride;

        /// <summary>What a recording that comes with the add-in is in the
        /// nature sounds of the Ripples window.</summary>
        public enum Part
        {
            /// <summary>Not one of the recordings that come with the add-in.</summary>
            None,
            /// <summary>The lake at night: over and over.</summary>
            Lake,
            /// <summary>Thunder and rain: the other sound of the Ripples window, not one of its nature sounds.</summary>
            Rain,
            /// <summary>The coyotes: now and then, by a rule of their own.</summary>
            Coyotes,
            /// <summary>A bird: now and then.</summary>
            Bird,
        }

        /// <summary>One of the recordings that come with the add-in: the
        /// name it is listed under, and where it comes from (the words of
        /// Audio_Citations.md, which is beside the recordings).</summary>
        public sealed class Known
        {
            public readonly string File, Title, About;
            public readonly Part Part;

            public Known(string file, string title, Part part, string about)
            {
                File = file;
                Title = title;
                Part = part;
                About = about;
            }
        }

        /// <summary>The nine recordings of the U.S. National Park Service
        /// that come with the add-in.</summary>
        public static readonly Known[] Recordings =
        {
            new Known(AmbientPlayer.LakeFile, "Lake at night", Part.Lake,
                "Soundscape - Lake. Yellowstone Lake, Yellowstone National Park. NPS & MSU Acoustic Atlas/Jennifer Jerrett, September 14, 2016."),
            new Known(AmbientPlayer.RainFile, "Rain and thunder", Part.Rain,
                "Thunder (and American robin). Yellowstone National Park. NPS/Jennifer Jerrett, July 4, 2014."),
            new Known(AmbientPlayer.CoyotesFile, "Coyotes", Part.Coyotes,
                "Coyotes Howl. Yellowstone National Park. NPS & MSU Acoustic Atlas/Jennifer Jerrett, May 5, 2016."),
            new Known("yell-YELLDawnChorus_Low.mp3", "Dawn chorus", Part.Bird,
                "Dawn Chorus. Near Mammoth Hot Springs, Yellowstone National Park. NPS/Jennifer Jerrett, June 28, 2014."),
            new Known("romo-GTTOROMO5192016AlluvialFan_Low.mp3", "Green-tailed towhee", Part.Bird,
                "Green-tailed Towhee (song). Alluvial Fan, Rocky Mountain National Park. J. Job, May 19, 2016."),
            new Known("yell-YELLCOLO20160913T18ms_Low.mp3", "Common loon", Part.Bird,
                "Common Loon. Yellowstone Lake, Yellowstone National Park. NPS & MSU Acoustic Atlas/Jennifer Jerrett, September 13, 2016."),
            new Known("yell-YELLredwingedblackbird20150427_Low.mp3", "Red-winged blackbird", Part.Bird,
                "Red-Winged Blackbird. Swan Lake, Yellowstone National Park. NPS & MSU Acoustic Atlas/Jennifer Jerrett, April 27, 2015."),
            new Known("yell-YELLSavannahSparrow20150617T22_Low.mp3", "Savannah sparrow", Part.Bird,
                "Savannah Sparrow. Lower Slough Creek Valley, Yellowstone National Park. NPS & MSU Acoustic Atlas/Jennifer Jerrett, June 17, 2015."),
            new Known("yell-YELLWarblingVireoMammoth20150614T29ms_Low.mp3", "Warbling vireos", Part.Bird,
                "Warbling Vireos. Mammoth Hot Springs, Yellowstone National Park. NPS/Jennifer Jerrett, June 14, 2015."),
        };

        /// <summary>The words that follow where a recording of the National
        /// Park Service comes from, in the list.</summary>
        public const string KnownCredit = "A recording of the National Park Service, in the public domain, edited for this software.";

        private static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

        /// <summary>The recording that comes with the add-in under this file
        /// name, or null.</summary>
        public static Known KnownAs(string fileName)
        {
            string name = JustName(fileName);
            foreach (Known k in Recordings)
            {
                if (Same(k.File, name)) return k;
            }
            return null;
        }

        /// <summary>The name a file is listed under: that of a recording
        /// that comes with the add-in, or the file's own name without its
        /// ending, an underscore read as a space.</summary>
        public static string TitleOf(string fileName)
        {
            Known k = KnownAs(fileName);
            if (k != null) return k.Title;
            string name = JustName(fileName);
            try
            {
                string bare = Path.GetFileNameWithoutExtension(name) ?? name;
                bare = bare.Replace('_', ' ').Trim();
                return bare.Length == 0 ? name : bare;
            }
            catch (Exception)
            {
                return name;
            }
        }

        private static string JustName(string fileName)
        {
            if (string.IsNullOrEmpty(fileName)) return "";
            try
            {
                return Path.GetFileName(fileName) ?? fileName;
            }
            catch (Exception)
            {
                return fileName;
            }
        }

        /// <summary>Whether a file counts as a sound: by the end of its name.</summary>
        public static bool IsSound(string fileName)
        {
            if (string.IsNullOrEmpty(fileName)) return false;
            try
            {
                string end = Path.GetExtension(fileName);
                foreach (string kind in Kinds)
                {
                    if (Same(end, kind)) return true;
                }
            }
            catch (Exception)
            {
                // a name that is no file name is no sound
            }
            return false;
        }

        /// <summary>The folder's full path.</summary>
        public static string Place()
        {
            if (!string.IsNullOrEmpty(FolderOverride)) return FolderOverride;
            string b = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrEmpty(b)) b = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            return Path.Combine(b, "JennessEnterprises", "WildlifeTools", Name);
        }

        /// <summary>The folder as it can be typed into the address bar of a
        /// folder window on any computer, without the user's own name in it.</summary>
        public static string PlaceAsTyped() => @"%LOCALAPPDATA%\JennessEnterprises\WildlifeTools\" + Name;

        /// <summary>The folder is there after this, if it can be made.</summary>
        public static bool Make()
        {
            try
            {
                Directory.CreateDirectory(Place());
                return Directory.Exists(Place());
            }
            catch (Exception)
            {
                return false;
            }
        }

        /// <summary>The recordings that come with the add-in, as files
        /// beside the add-in: full paths. Only the nine that are named here,
        /// and only those that are there.</summary>
        public static IList<string> Originals()
        {
            var found = new List<string>();
            try
            {
                string beside = AmbientPlayer.Folder();
                foreach (Known k in Recordings)
                {
                    string file = Path.Combine(beside, k.File);
                    if (File.Exists(file)) found.Add(file);
                }
            }
            catch (Exception)
            {
                // none
            }
            return found;
        }

        /// <summary>
        /// Copies into the folder each recording that comes with the add-in
        /// and has not been put there before. "Before" is what the caller
        /// keeps (already): the names are added to it, so that a recording
        /// the user deletes later is not put back by itself. A file that is
        /// in the folder is never replaced. Returns how many were copied.
        /// </summary>
        public static int PutOriginals(ICollection<string> already)
        {
            int put = 0;
            if (already == null || !Make()) return 0;
            foreach (string source in Originals())
            {
                string name = Path.GetFileName(source);
                bool before = false;
                foreach (string a in already)
                {
                    if (Same(a, name)) before = true;
                }
                if (before) continue;
                if (Copy(source, name) == 1) put++;
                // Written down only when the recording is in the folder now, so that one that could
                // not be copied this time is tried again the next time.
                if (File.Exists(Path.Combine(Place(), name))) already.Add(name);
            }
            return put;
        }

        /// <summary>How many of the recordings that come with the add-in are
        /// not in the folder.</summary>
        public static int Missing()
        {
            int missing = 0;
            try
            {
                foreach (string source in Originals())
                {
                    if (!File.Exists(Path.Combine(Place(), Path.GetFileName(source)))) missing++;
                }
            }
            catch (Exception)
            {
                // none known to be missing
            }
            return missing;
        }

        /// <summary>Puts back every recording that comes with the add-in and
        /// is not in the folder. A file that is there is never replaced.
        /// Returns how many were copied.</summary>
        public static int Restore()
        {
            int put = 0;
            if (!Make()) return 0;
            foreach (string source in Originals())
            {
                if (Copy(source, Path.GetFileName(source)) == 1) put++;
            }
            return put;
        }

        /// <summary>1: copied. 0: a file of that name is there already. -1: it could not be copied.</summary>
        private static int Copy(string source, string name)
        {
            try
            {
                string target = Path.Combine(Place(), name);
                if (File.Exists(target)) return 0;
                File.Copy(source, target, false);
                // The copy belongs to the user: not read-only, whatever the add-in's own file is.
                File.SetAttributes(target, File.GetAttributes(target) & ~FileAttributes.ReadOnly);
                return 1;
            }
            catch (Exception)
            {
                return -1;
            }
        }

        /// <summary>The sound files in the folder: full paths, in the order
        /// of the names they are listed under. Files in folders inside it
        /// are not listed.</summary>
        public static IList<string> List()
        {
            var files = new List<string>();
            try
            {
                string folder = Place();
                if (!Directory.Exists(folder)) return files;
                foreach (string file in Directory.GetFiles(folder))
                {
                    if (IsSound(file)) files.Add(file);
                }
                files.Sort((a, b) =>
                {
                    int byTitle = string.Compare(TitleOf(a), TitleOf(b), StringComparison.OrdinalIgnoreCase);
                    return byTitle != 0 ? byTitle : string.Compare(a, b, StringComparison.OrdinalIgnoreCase);
                });
            }
            catch (Exception)
            {
                // what was found before the trouble
            }
            return files;
        }

        /// <summary>What became of a file the user chose to add.</summary>
        public enum Added
        {
            /// <summary>It is in the folder now.</summary>
            Yes,
            /// <summary>Its name does not end as a sound file's does.</summary>
            NotASound,
            /// <summary>It is the file of that name in the folder itself.</summary>
            ItIsThere,
            /// <summary>Another file of that name is in the folder, and the caller did not say to replace it.</summary>
            NameTaken,
            /// <summary>It could not be copied (it is not there, it is in use, the disk is full).</summary>
            Failed,
        }

        /// <summary>Copies a sound file of the user's into the folder, under
        /// its own name. A file of that name is replaced only if the caller
        /// says so.</summary>
        public static Added Add(string source, bool replace)
        {
            try
            {
                if (string.IsNullOrEmpty(source) || !IsSound(source)) return Added.NotASound;
                if (!File.Exists(source) || !Make()) return Added.Failed;
                string target = Path.Combine(Place(), Path.GetFileName(source));
                if (Same(Path.GetFullPath(source), Path.GetFullPath(target))) return Added.ItIsThere;
                if (File.Exists(target) && !replace) return Added.NameTaken;
                File.Copy(source, target, true);
                File.SetAttributes(target, File.GetAttributes(target) & ~FileAttributes.ReadOnly);
                return Added.Yes;
            }
            catch (Exception)
            {
                return Added.Failed;
            }
        }

        /// <summary>
        /// Opens the folder in a folder window of Windows, so that the user
        /// can put files into it and take them out. What is started is
        /// Windows' own explorer.exe, by its full path, and what it is
        /// handed is this folder and nothing else: a path this code makes
        /// itself, never text that somebody typed.
        /// </summary>
        public static bool Open()
        {
            try
            {
                if (!Make()) return false;
                string windows = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
                string explorer = Path.Combine(windows, "explorer.exe");
                if (!File.Exists(explorer)) return false;
                var start = new ProcessStartInfo(explorer) { UseShellExecute = false };
                start.ArgumentList.Add(Place());
                using (Process.Start(start))
                {
                }
                return true;
            }
            catch (Exception)
            {
                return false;
            }
        }
    }
}
