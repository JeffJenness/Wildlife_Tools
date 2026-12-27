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
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace WildlifeTools.OnlineData.BurnSeverity
{
    /// <summary>
    /// What the Burn Severity windows (MTBS, RAVG, BAER) keep for one Windows
    /// user between sessions: the email address of the last request for data
    /// bundles (Jeff, 27 December 2026: "let's save the last used email
    /// address and auto-load it into the tool"). It is kept in
    /// LocalAppData\JennessEnterprises\WildlifeTools\burn_window.json: on
    /// this computer, among this user's own settings, and never in a
    /// project, an output or its metadata. An emptied box forgets it, and
    /// the file is then removed. Loading and saving never throw; a missing
    /// or unreadable file gives nothing. What a file holds is taken only if
    /// it could have been typed into the box. No ArcGIS types here.
    /// </summary>
    internal sealed class BurnSettings
    {
        private const string FileName = "burn_window.json";
        private const string Key = "bundle_email";
        private const int Longest = 254;            // an address is never longer
        private const long LargestFile = 16384;     // the file holds one short line

        /// <summary>The address of the last request for bundles, or null.</summary>
        public string BundleEmail { get; set; }

        /// <summary>For a test: a folder that takes the place of the user's
        /// settings folder, so that no test reads or changes the real file.</summary>
        internal static string FolderOverride { get; set; }

        internal static bool LooksLikeEmail(string s) => Regex.IsMatch(s ?? "", @"^[^@\s]+@[^@\s]+\.[^@\s]+$");

        internal static string FilePath
        {
            get
            {
                if (!string.IsNullOrEmpty(FolderOverride))
                {
                    return Path.Combine(FolderOverride, FileName);
                }
                string local = Environment.GetEnvironmentVariable("LOCALAPPDATA");
                if (string.IsNullOrEmpty(local))
                {
                    local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                }
                return Path.Combine(local, "JennessEnterprises", "WildlifeTools", FileName);
            }
        }

        public static BurnSettings Load()
        {
            var kept = new BurnSettings();
            try
            {
                string path = FilePath;
                if (File.Exists(path) && new FileInfo(path).Length <= LargestFile)
                {
                    using JsonDocument doc = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
                    if (doc.RootElement.ValueKind == JsonValueKind.Object
                        && doc.RootElement.TryGetProperty(Key, out JsonElement e)
                        && e.ValueKind == JsonValueKind.String)
                    {
                        string text = (e.GetString() ?? "").Trim();
                        kept.BundleEmail = text.Length <= Longest && LooksLikeEmail(text) ? text : null;
                    }
                }
            }
            catch (Exception)
            {
                // a file that cannot be read: nothing is remembered
            }
            return kept;
        }

        /// <summary>Writes the address, or removes the file when there is none.</summary>
        public void Save()
        {
            try
            {
                string path = FilePath;
                string email = (BundleEmail ?? "").Trim();
                if (email.Length == 0)
                {
                    if (File.Exists(path))
                    {
                        File.Delete(path);
                    }
                    return;
                }
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                File.WriteAllText(path,
                    JsonSerializer.Serialize(new Dictionary<string, string> { [Key] = email },
                        new JsonSerializerOptions { WriteIndented = true }),
                    new UTF8Encoding(false));
            }
            catch (Exception)
            {
                // an address that cannot be remembered is not worth a message
            }
        }
    }
}
