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
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace WildlifeTools.OnlineData.Era5
{
    /// <summary>
    /// The user's account at the Copernicus Climate Data Store, as far as the
    /// ERA5 Climate Data window needs it: whether a key (a "personal access
    /// token") is saved on this computer, whether Copernicus accepts it, and
    /// whether the account has accepted the licence of a dataset.
    ///
    /// The key is kept in Windows Credential Manager (the entry
    /// "JennessWildlifeTools.Copernicus", user name "token"), where the
    /// geoprocessing tool reads it for itself. It goes only to
    /// cds.climate.copernicus.eu, over https, in a request header, never in
    /// an address; it is never written to a file, a message or an error text
    /// by this class, and the answer to the key check, which names the
    /// account, is not read.
    ///
    /// THIS CLASS NEVER ACCEPTS A LICENCE. Copernicus's service has a call
    /// that would; it is not made here or anywhere in the add-in. A licence
    /// is accepted by the user, on Copernicus's own page.
    ///
    /// No ArcGIS types here: the class is compiled into the headless tests.
    /// </summary>
    internal sealed class CopernicusAccount : IDisposable
    {
        internal const string Service = "Copernicus";           // the name in CredentialStore
        internal const string TokenUser = "token";              // the entry's user name: a label, not an account
        internal const string Site = "https://cds.climate.copernicus.eu";
        internal const string KeyPage = Site + "/how-to-api";

        /// <summary>The service's address. A test points it at a stand-in.</summary>
        internal static string Api { get; set; } = Site + "/api";

        internal const string NoKey = "No Copernicus key is saved on this computer. Save one on the tab Copernicus account.";

        private readonly HttpClient _http;          // for the requests that carry the key: it follows no redirect
        private readonly HttpClient _plain;         // for the question that carries none

        internal CopernicusAccount()
        {
            // A redirect is not followed with the key. .NET sends a request's own headers on to the address it
            // is pointed to, so the key would reach another computer (independent review, 25 December 2026;
            // Copernicus was never seen to answer so).
            _http = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false }) { Timeout = TimeSpan.FromSeconds(60) };
            _plain = new HttpClient { Timeout = TimeSpan.FromSeconds(60) };
            foreach (HttpClient client in new[] { _http, _plain })
            {
                client.DefaultRequestHeaders.UserAgent.ParseAdd("WildlifeTools-AddIn (Jenness Enterprises; ArcGIS Pro)");
                client.DefaultRequestHeaders.Accept.ParseAdd("application/json");
            }
        }

        public void Dispose()
        {
            _http.Dispose();
            _plain.Dispose();
        }

        /// <summary>The page of a dataset where its licence is accepted.</summary>
        internal static string LicencePage(string dataset) =>
            Site + "/datasets/" + dataset + "?tab=download#manage-licences";

        // ------------------------------------------------------------------
        //  the key on this computer
        // ------------------------------------------------------------------
        /// <summary>The environment variable Copernicus's own Python client
        /// reads. The geoprocessing tool reads it when Credential Manager
        /// holds no key (an account that runs scheduled tasks, say).</summary>
        internal const string KeyVariable = "ECMWF_DATASTORES_KEY";

        internal const int KeyNowhere = 0, KeyInCredentialManager = 1, KeyInVariable = 2;

        /// <summary>Where the key the tool would use is kept, if anywhere.
        /// The key is not read out to the caller and nothing is asked of
        /// Copernicus.</summary>
        internal static int KeyPlace() => KeyReader().Place;

        /// <summary>True when the tool has a key to use on this computer.</summary>
        internal static bool HasKey() => KeyPlace() != KeyNowhere;

        /// <summary>Reads the key and says where it was. A test puts a
        /// stand-in here before anything else, so that it never touches
        /// the user's real key.</summary>
        internal static Func<(int Place, string Key)> KeyReader { get; set; } = ReadKey;

        /// <summary>The key the tool would use: the one in Credential
        /// Manager, else the one in the environment variable (the order
        /// of era5_climate.stored_key).</summary>
        private static (int Place, string Key) ReadKey()
        {
            try
            {
                if (CredentialStore.TryRead(Service, out string _, out string saved) && !string.IsNullOrWhiteSpace(saved))
                {
                    return (KeyInCredentialManager, saved.Trim());
                }
            }
            catch (Exception)
            {
                // no Credential Manager to ask: the variable is still worth a look
            }
            string key = (Environment.GetEnvironmentVariable(KeyVariable) ?? "").Trim();
            return key.Length == 0 ? (KeyNowhere, null) : (KeyInVariable, key);
        }

        private static string StoredKey() => KeyReader().Key;

        internal static void SaveKey(string key) => CredentialStore.Save(Service, TokenUser, (key ?? "").Trim());

        /// <summary>Removes the key from Windows Credential Manager. True
        /// when there was one. (A key in the environment variable is the
        /// user's own to remove: this add-in did not put it there.)</summary>
        internal static bool RemoveKey() => CredentialStore.Delete(Service);

        /// <summary>False for text that cannot be a key at all (empty, with
        /// a space or a line break in it, or with a character that cannot
        /// go into a request header): it is then not sent anywhere.</summary>
        internal static bool CouldBeKey(string text)
        {
            string t = (text ?? "").Trim();
            return t.Length >= 8 && t.Length <= 200 && t.All(c => c > 32 && c < 127);
        }

        /// <summary>The key in the file of one of Copernicus's own Python
        /// clients (.cdsapirc or .ecmwfdatastoresrc in the user's folder):
        /// the line "key: ...". Null, with the reason in
        /// <paramref name="problem"/>, when there is none. The key is
        /// returned to be checked and saved; it is not shown.</summary>
        internal static string ReadClientFile(out string file, out string problem) =>
            ReadClientFile(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), out file, out problem);

        internal static string ReadClientFile(string home, out string file, out string problem)
        {
            file = null;
            problem = null;
            string[] names = { ".cdsapirc", ".ecmwfdatastoresrc" };
            foreach (string name in names)
            {
                string path = Path.Combine(home ?? "", name);
                if (!File.Exists(path))
                {
                    continue;
                }
                file = path;
                string key = null;
                try
                {
                    foreach (string raw in File.ReadAllLines(path))
                    {
                        string line = raw.Trim();
                        int colon = line.IndexOf(':');
                        if (line.StartsWith("#", StringComparison.Ordinal) || colon <= 0)
                        {
                            continue;
                        }
                        if (line.Substring(0, colon).Trim().Equals("key", StringComparison.OrdinalIgnoreCase))
                        {
                            key = line.Substring(colon + 1).Trim().Trim('"', '\'').Trim();
                        }
                    }
                }
                catch (Exception)
                {
                    problem = "The file " + path + " could not be read.";
                    return null;
                }
                if (string.IsNullOrEmpty(key))
                {
                    problem = "The file " + path + " has no line that begins with \"key:\".";
                    return null;
                }
                if (!CouldBeKey(key))
                {
                    problem = "The line \"key:\" of " + path + " does not hold a key.";
                    return null;
                }
                return key;
            }
            problem = "No file of Copernicus's Python client was found in " + home + " (it would be named .cdsapirc). "
                + "Paste the key into the box instead: the page " + KeyPage + " shows it when you are signed in.";
            return null;
        }

        // ------------------------------------------------------------------
        //  what Copernicus says
        // ------------------------------------------------------------------
        /// <summary>True when Copernicus accepts the key, false when it
        /// refuses it. Throws <see cref="InvalidOperationException"/>, in
        /// words for the user, when Copernicus cannot be asked.</summary>
        internal async Task<bool> CheckKeyAsync(string key, CancellationToken ct)
        {
            if (!CouldBeKey(key))
            {
                return false;
            }
            using (var req = new HttpRequestMessage(HttpMethod.Post, Api + "/profiles/v1/account/verification/pat"))
            {
                req.Headers.TryAddWithoutValidation("PRIVATE-TOKEN", key.Trim());
                using (HttpResponseMessage resp = await SendAsync(req, ct).ConfigureAwait(false))
                {
                    // the answer names the account (an email address, a number): it is not read
                    if (resp.StatusCode == HttpStatusCode.Unauthorized || resp.StatusCode == HttpStatusCode.Forbidden)
                    {
                        return false;
                    }
                    if (!resp.IsSuccessStatusCode)
                    {
                        throw new InvalidOperationException(Problem(resp.StatusCode));
                    }
                    return true;
                }
            }
        }

        /// <summary>The licences the account of the SAVED key has accepted (their ids).</summary>
        internal async Task<HashSet<string>> AcceptedLicencesAsync(CancellationToken ct)
        {
            string key = StoredKey() ?? throw new InvalidOperationException(NoKey);
            if (!CouldBeKey(key))
            {
                throw new KeyRefusedException();          // a saved text that cannot be a key is not sent anywhere
            }
            using (var req = new HttpRequestMessage(HttpMethod.Get, Api + "/profiles/v1/account/licences"))
            {
                req.Headers.TryAddWithoutValidation("PRIVATE-TOKEN", key);
                using (HttpResponseMessage resp = await SendAsync(req, ct).ConfigureAwait(false))
                {
                    if (resp.StatusCode == HttpStatusCode.Unauthorized || resp.StatusCode == HttpStatusCode.Forbidden)
                    {
                        throw new KeyRefusedException();
                    }
                    if (!resp.IsSuccessStatusCode)
                    {
                        throw new InvalidOperationException(Problem(resp.StatusCode));
                    }
                    string text = await resp.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                    var got = new HashSet<string>(StringComparer.Ordinal);
                    try
                    {
                        using (JsonDocument doc = JsonDocument.Parse(text))
                        {
                            if (doc.RootElement.ValueKind == JsonValueKind.Object
                                && doc.RootElement.TryGetProperty("licences", out JsonElement list)
                                && list.ValueKind == JsonValueKind.Array)
                            {
                                foreach (JsonElement item in list.EnumerateArray())
                                {
                                    if (item.ValueKind == JsonValueKind.Object && item.TryGetProperty("id", out JsonElement id)
                                        && id.ValueKind == JsonValueKind.String)
                                    {
                                        got.Add(id.GetString());
                                    }
                                }
                            }
                        }
                    }
                    catch (JsonException)
                    {
                        throw new InvalidOperationException("Copernicus returned something that is not the expected data.");
                    }
                    return got;
                }
            }
        }

        /// <summary>The licences a dataset asks for (their ids), from
        /// Copernicus's public catalogue. No key is sent.</summary>
        internal async Task<List<string>> RequiredLicencesAsync(string dataset, CancellationToken ct)
        {
            using (var req = new HttpRequestMessage(HttpMethod.Get, Api + "/catalogue/v1/collections/" + Uri.EscapeDataString(dataset)))
            using (HttpResponseMessage resp = await SendAsync(req, ct, keyed: false).ConfigureAwait(false))
            {
                if (!resp.IsSuccessStatusCode)
                {
                    throw new InvalidOperationException(Problem(resp.StatusCode));
                }
                string text = await resp.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                var got = new List<string>();
                try
                {
                    using (JsonDocument doc = JsonDocument.Parse(text))
                    {
                        if (doc.RootElement.ValueKind == JsonValueKind.Object
                            && doc.RootElement.TryGetProperty("links", out JsonElement links) && links.ValueKind == JsonValueKind.Array)
                        {
                            foreach (JsonElement link in links.EnumerateArray())
                            {
                                if (link.ValueKind == JsonValueKind.Object
                                    && link.TryGetProperty("rel", out JsonElement rel) && rel.ValueKind == JsonValueKind.String
                                    && rel.GetString() == "license"
                                    && link.TryGetProperty("id", out JsonElement id) && id.ValueKind == JsonValueKind.String)
                                {
                                    got.Add(id.GetString());
                                }
                            }
                        }
                    }
                }
                catch (JsonException)
                {
                    throw new InvalidOperationException("Copernicus returned something that is not the expected data.");
                }
                return got;
            }
        }

        /// <summary>How the account stands for a set of datasets.</summary>
        internal sealed class State
        {
            public bool HasKey;
            public bool KeyAccepted;
            /// <summary>The datasets whose licence the account has not accepted.</summary>
            public List<string> NotAccepted = new List<string>();
            /// <summary>Why Copernicus could not be asked, when it could not.</summary>
            public string Problem;
            public bool Ready => HasKey && KeyAccepted && NotAccepted.Count == 0 && Problem == null;
        }

        /// <summary>Asks Copernicus how the saved key stands for these
        /// datasets (their ids at the Climate Data Store). Never throws.</summary>
        internal async Task<State> StateAsync(IEnumerable<string> datasets, CancellationToken ct)
        {
            var state = new State { HasKey = HasKey() };
            if (!state.HasKey)
            {
                return state;
            }
            try
            {
                HashSet<string> have;
                try
                {
                    have = await AcceptedLicencesAsync(ct).ConfigureAwait(false);
                    state.KeyAccepted = true;
                }
                catch (KeyRefusedException)
                {
                    return state;
                }
                foreach (string dataset in datasets.Distinct(StringComparer.Ordinal))
                {
                    List<string> need = await RequiredLicencesAsync(dataset, ct).ConfigureAwait(false);
                    if (need.Any(id => !have.Contains(id)))
                    {
                        state.NotAccepted.Add(dataset);
                    }
                }
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                state.Problem = "The check was cancelled.";
            }
            catch (Exception ex)
            {
                state.Problem = Short(ex);
            }
            return state;
        }

        /// <summary>Copernicus refused the saved key.</summary>
        internal sealed class KeyRefusedException : InvalidOperationException
        {
            internal KeyRefusedException()
                : base("Copernicus did not accept the saved key. Copy the key again from " + KeyPage
                       + " (signed in) and save it on the tab Copernicus account.")
            {
            }
        }

        private async Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken ct, bool keyed = true)
        {
            return await (keyed ? _http : _plain).SendAsync(req, HttpCompletionOption.ResponseHeadersRead, ct).ConfigureAwait(false);
        }

        private static string Problem(HttpStatusCode status)
        {
            int code = (int)status;
            if (code >= 300 && code < 400)
            {
                return "Copernicus answered by pointing to another address. The window sends your key to Copernicus's own "
                    + "address only, so it did not follow. Try again later; if it goes on, please report it.";
            }
            return code == 429
                ? "Copernicus is limiting requests from this account or this computer. Wait a few minutes and try again."
                : code >= 500
                    ? "The Copernicus Climate Data Store is busy or out of service right now. Try again later."
                    : "Copernicus returned an error (" + code.ToString(CultureInfo.InvariantCulture) + ").";
        }

        /// <summary>An error in words for the user. The key is in no
        /// exception this class raises, and none is added here.</summary>
        internal static string Short(Exception ex)
        {
            if (ex is TaskCanceledException || ex is OperationCanceledException)
            {
                return "Copernicus did not answer in time. Try again.";
            }
            if (ex is HttpRequestException)
            {
                return "The Copernicus Climate Data Store could not be reached. Check the internet connection; in an "
                    + "office, the proxy settings are a question for the IT staff.";
            }
            return ex.Message;
        }
    }
}
