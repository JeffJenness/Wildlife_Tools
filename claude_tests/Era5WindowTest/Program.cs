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

// The ERA5 Climate Data window, without ArcGIS Pro and without Copernicus.
//
// THE USER'S REAL KEY IS NEVER READ HERE, AND NOTHING GOES TO COPERNICUS.
// Before anything else the place the key is read from is replaced by a
// stand-in, in the classes compiled into this test and in the built add-in
// alike, and the address of the service is replaced by a small stand-in
// server on this computer (or, for the panel, by an address where nothing
// listens). No button of the panel is clicked.
//
//   dotnet build WildlifeTools -c Release        (ArcGIS Pro closed)
//   dotnet run --project claude_tests/Era5WindowTest

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Reflection;
using System.Runtime.Loader;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using System.Windows.Threading;
using WildlifeTools.OnlineData.Era5;

internal static class Program
{
    private const string ProBin = @"C:\Program Files\ArcGIS\Pro\bin";
    private const string StandInKey = "stand-in-key-0123456789abcdef";
    private static int _passed, _failed;
    private static string _renderTo;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length == 0 ? "" : "  [" + detail + "]"));
    }

    private static int Main(string[] args)
    {
        if (args.Length == 2 && args[0] == "render")
        {
            _renderTo = args[1];
        }
        int rc = 1;
        var t = new Thread(() =>
        {
            try { rc = Run(); }
            catch (Exception ex) { Console.WriteLine("THREW: " + ex); }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        return rc;
    }

    private static string Repo()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !Directory.Exists(Path.Combine(dir.FullName, "WildlifeTools"))) dir = dir.Parent;
        return dir?.FullName;
    }

    // =========================================================================
    //  a stand-in for Copernicus, on this computer
    // =========================================================================
    private sealed class Asked
    {
        public string Method, Path, Line, Token;
        public bool HasToken;
    }

    private sealed class StandIn : IDisposable
    {
        private readonly TcpListener _listener = new TcpListener(IPAddress.Loopback, 0);
        private readonly CancellationTokenSource _stop = new CancellationTokenSource();
        public readonly List<Asked> Requests = new List<Asked>();
        /// <summary>(status, body) for a request; a status of 0 closes the connection without an answer.</summary>
        public Func<Asked, (int Status, string Body)> Answer = _ => (200, "{}");

        public string Api { get; }

        public StandIn()
        {
            _listener.Start();
            Api = "http://127.0.0.1:" + ((IPEndPoint)_listener.LocalEndpoint).Port + "/api";
            _ = Task.Run(Loop);
        }

        private async Task Loop()
        {
            while (!_stop.IsCancellationRequested)
            {
                TcpClient client;
                try { client = await _listener.AcceptTcpClientAsync(_stop.Token); }
                catch (Exception) { return; }
                _ = Task.Run(() => Serve(client));
            }
        }

        private void Serve(TcpClient client)
        {
            using (client)
            {
                try
                {
                    NetworkStream s = client.GetStream();
                    var head = new StringBuilder();
                    var one = new byte[1];
                    while (!head.ToString().EndsWith("\r\n\r\n", StringComparison.Ordinal) && s.Read(one, 0, 1) == 1)
                    {
                        head.Append((char)one[0]);
                    }
                    string[] lines = head.ToString().Split(new[] { "\r\n" }, StringSplitOptions.RemoveEmptyEntries);
                    if (lines.Length == 0) return;
                    string[] first = lines[0].Split(' ');
                    var asked = new Asked { Line = lines[0], Method = first[0], Path = first.Length > 1 ? first[1] : "" };
                    int length = 0;
                    foreach (string line in lines.Skip(1))
                    {
                        int colon = line.IndexOf(':');
                        if (colon <= 0) continue;
                        string name = line.Substring(0, colon).Trim(), value = line.Substring(colon + 1).Trim();
                        if (name.Equals("PRIVATE-TOKEN", StringComparison.OrdinalIgnoreCase)) { asked.HasToken = true; asked.Token = value; }
                        if (name.Equals("Content-Length", StringComparison.OrdinalIgnoreCase)) int.TryParse(value, out length);
                    }
                    var body = new byte[length];
                    for (int got = 0; got < length;)
                    {
                        int n = s.Read(body, got, length - got);
                        if (n <= 0) break;
                        got += n;
                    }
                    lock (Requests) Requests.Add(asked);
                    (int status, string text) = Answer(asked);
                    if (status == 0) return;                        // cut: no answer at all
                    byte[] payload = Encoding.UTF8.GetBytes(text ?? "");
                    byte[] top = Encoding.ASCII.GetBytes("HTTP/1.1 " + status + " X\r\nContent-Type: application/json\r\nContent-Length: "
                        + payload.Length + "\r\nConnection: close\r\n\r\n");
                    s.Write(top, 0, top.Length);
                    s.Write(payload, 0, payload.Length);
                    s.Flush();
                }
                catch (Exception)
                {
                }
            }
        }

        public void Dispose()
        {
            _stop.Cancel();
            _listener.Stop();
        }
    }

    private static T Wait<T>(Task<T> task)
    {
        // the tests run on a thread with a dispatcher: wait on another thread's result without deadlock
        return Task.Run(() => task).GetAwaiter().GetResult();
    }

    private static Exception Throws(Func<Task> act)
    {
        try { Task.Run(act).GetAwaiter().GetResult(); return null; }
        catch (Exception ex) { return ex; }
    }

    private const string LicencesBody = "{\"licences\":[{\"id\":\"cc-by\",\"revision\":1},{\"id\":\"another\",\"revision\":3},\"junk\"]}";

    private static string Collection(string licence) =>
        "{\"id\":\"x\",\"title\":\"T\",\"links\":[{\"rel\":\"self\",\"href\":\"h\"},{\"rel\":\"license\",\"id\":\"" + licence
        + "\",\"href\":\"h\"},{\"rel\":\"license\"},\"junk\"]}";

    private static void AccountChecks()
    {
        var everything = new List<Asked>();
        var said = new List<string>();                              // every message this class made for a user
        using (var web = new StandIn())
        using (var account = new CopernicusAccount())
        {
            CopernicusAccount.Api = web.Api;
            var ct = CancellationToken.None;

            // ---- what cannot be a key goes nowhere
            bool a = Wait(account.CheckKeyAsync("two words", ct)), b = Wait(account.CheckKeyAsync("", ct)),
                 c = Wait(account.CheckKeyAsync("short", ct)), d = Wait(account.CheckKeyAsync("line\nbreak-in-the-key", ct));
            Check("text that cannot be a key is refused here, and sent nowhere", !a && !b && !c && !d && web.Requests.Count == 0);
            Check("a key is one piece of text", CopernicusAccount.CouldBeKey(StandInKey) && CopernicusAccount.CouldBeKey("  " + StandInKey + " ")
                && !CopernicusAccount.CouldBeKey(null) && !CopernicusAccount.CouldBeKey("with\ttab-in-it-1234"));

            // ---- the key check
            web.Answer = _ => (200, "{\"email\":\"someone@example.org\",\"sub\":\"12345\"}");
            bool ok = Wait(account.CheckKeyAsync("  " + StandInKey + "  ", ct));
            Asked r = web.Requests.Last();
            Check("a key Copernicus accepts: asked with one POST to the key check, the key in the header PRIVATE-TOKEN",
                ok && web.Requests.Count == 1 && r.Method == "POST" && r.Path == "/api/profiles/v1/account/verification/pat"
                && r.Token == StandInKey, r.Line);
            Check("... and never in the address", !r.Line.Contains(StandInKey));
            web.Answer = _ => (401, "{\"detail\":\"no\"}");
            bool no401 = Wait(account.CheckKeyAsync(StandInKey, ct));
            web.Answer = _ => (403, "{}");
            bool no403 = Wait(account.CheckKeyAsync(StandInKey, ct));
            Check("a key Copernicus refuses (401 or 403): false, no error", !no401 && !no403);
            foreach ((int status, string want) in new[] { (500, "out of service"), (503, "out of service"), (429, "limiting requests"), (404, "(404)") })
            {
                web.Answer = _ => (status, "<html>oops</html>");
                Exception ex = Throws(() => account.CheckKeyAsync(StandInKey, ct));
                said.Add(ex?.Message ?? "");
                Check("the key check answered with " + status + ": said in words, and nothing is called accepted",
                    ex is InvalidOperationException && ex.Message.Contains(want), ex?.Message ?? "(no error)");
            }
            web.Answer = _ => (0, null);
            Exception cut = Throws(() => account.CheckKeyAsync(StandInKey, ct));
            said.Add(cut == null ? "" : CopernicusAccount.Short(cut));
            Check("the connection is cut: an error, in words about the connection",
                cut != null && CopernicusAccount.Short(cut).Contains("could not be reached"), cut == null ? "(no error)" : CopernicusAccount.Short(cut));

            // ---- the accepted licences
            CopernicusAccount.KeyReader = () => (CopernicusAccount.KeyInCredentialManager, StandInKey);
            web.Answer = _ => (200, LicencesBody);
            HashSet<string> have = Wait(account.AcceptedLicencesAsync(ct));
            r = web.Requests.Last();
            Check("the licences the account has accepted: one GET with the key in the header, and their ids",
                have.SetEquals(new[] { "cc-by", "another" }) && r.Method == "GET" && r.Path == "/api/profiles/v1/account/licences"
                && r.Token == StandInKey && !r.Line.Contains(StandInKey), string.Join(",", have));
            web.Answer = _ => (401, "{}");
            Exception refused = Throws(() => account.AcceptedLicencesAsync(ct));
            said.Add(refused?.Message ?? "");
            Check("... a refused key is told apart from every other failure", refused is CopernicusAccount.KeyRefusedException
                && refused.Message.Contains("how-to-api"), refused?.Message ?? "(no error)");
            web.Answer = _ => (200, "<html>a page, not data</html>");
            Exception page = Throws(() => account.AcceptedLicencesAsync(ct));
            said.Add(page?.Message ?? "");
            Check("... a web page in place of data is an error, not an empty list",
                page is InvalidOperationException && page.Message.Contains("not the expected data"), page?.Message ?? "(no error)");

            // ---- what a dataset asks for: the public catalogue, without the key
            web.Answer = _ => (200, Collection("cc-by"));
            List<string> need = Wait(account.RequiredLicencesAsync("reanalysis-era5-single-levels", ct));
            r = web.Requests.Last();
            Check("the licence a dataset asks for: read from the public catalogue, and THE KEY IS NOT SENT",
                need.SequenceEqual(new[] { "cc-by" }) && r.Method == "GET"
                && r.Path == "/api/catalogue/v1/collections/reanalysis-era5-single-levels" && !r.HasToken, r.Line + " token:" + r.HasToken);

            // ---- the whole question, as the window asks it
            lock (web.Requests) { everything.AddRange(web.Requests); web.Requests.Clear(); }
            web.Answer = q => q.Path.EndsWith("/licences", StringComparison.Ordinal) ? (200, LicencesBody) : (200, Collection("cc-by"));
            CopernicusAccount.State state = Wait(account.StateAsync(new[] { "ds-a", "ds-b", "ds-a" }, ct));
            Check("an account that is ready: the key accepted and every licence too",
                state.Ready && state.HasKey && state.KeyAccepted && state.NotAccepted.Count == 0 && state.Problem == null);
            Check("... asked with one question about the account and one for each dataset, each once",
                web.Requests.Count == 3 && web.Requests.Count(q => q.HasToken) == 1
                && web.Requests.Count(q => q.Path.EndsWith("/ds-a", StringComparison.Ordinal)) == 1,
                string.Join(" | ", web.Requests.Select(q => q.Line)));
            web.Answer = q => q.Path.EndsWith("/licences", StringComparison.Ordinal) ? (200, LicencesBody)
                : (200, Collection(q.Path.EndsWith("/ds-b", StringComparison.Ordinal) ? "not-accepted-yet" : "cc-by"));
            state = Wait(account.StateAsync(new[] { "ds-a", "ds-b" }, ct));
            Check("a licence not accepted: the dataset is named, and the account is not called ready",
                !state.Ready && state.KeyAccepted && state.NotAccepted.SequenceEqual(new[] { "ds-b" }) && state.Problem == null,
                string.Join(",", state.NotAccepted));
            lock (web.Requests) { everything.AddRange(web.Requests); web.Requests.Clear(); }
            web.Answer = _ => (401, "{}");
            state = Wait(account.StateAsync(new[] { "ds-a" }, ct));
            Check("a refused key: said, and no more is asked", !state.Ready && state.HasKey && !state.KeyAccepted
                && state.Problem == null && web.Requests.Count == 1);
            web.Answer = q => q.Path.EndsWith("/licences", StringComparison.Ordinal) ? (200, LicencesBody) : (503, "busy");
            state = Wait(account.StateAsync(new[] { "ds-a" }, ct));
            said.Add(state.Problem ?? "");
            Check("Copernicus out of service: a problem in words, never an error thrown at the window, and not ready",
                !state.Ready && state.Problem != null && state.Problem.Contains("out of service"), state.Problem ?? "(none)");
            using (var gone = new CancellationTokenSource())
            {
                gone.Cancel();
                state = Wait(account.StateAsync(new[] { "ds-a" }, gone.Token));
                Check("a cancelled check: said, not thrown", !state.Ready && state.Problem != null, state.Problem ?? "(none)");
            }
            lock (web.Requests) { everything.AddRange(web.Requests); web.Requests.Clear(); }
            CopernicusAccount.KeyReader = () => (CopernicusAccount.KeyNowhere, null);
            state = Wait(account.StateAsync(new[] { "ds-a" }, ct));
            Exception nokey = Throws(() => account.AcceptedLicencesAsync(ct));
            Check("no key on the computer: said at once, and nothing is asked of Copernicus",
                !state.HasKey && !state.Ready && web.Requests.Count == 0 && nokey != null && nokey.Message == CopernicusAccount.NoKey
                && !CopernicusAccount.HasKey());
            CopernicusAccount.KeyReader = () => (CopernicusAccount.KeyInVariable, StandInKey);
            Check("a key in the environment variable counts as a key", CopernicusAccount.HasKey()
                && CopernicusAccount.KeyPlace() == CopernicusAccount.KeyInVariable);
            lock (web.Requests) { everything.AddRange(web.Requests); }
        }

        // ---- over everything this class sent
        Check("NO LICENCE IS EVER ACCEPTED: nothing but GET was sent, and POST only to the key check",
            everything.Count > 10 && everything.All(q => q.Method == "GET" || (q.Method == "POST" && q.Path.EndsWith("/verification/pat", StringComparison.Ordinal)))
            && !everything.Any(q => q.Method == "PUT" || q.Method == "DELETE" || q.Method == "PATCH"),
            string.Join(",", everything.Select(q => q.Method).Distinct()));
        Check("the key was in no address, and went only to the account's own two questions",
            everything.All(q => !q.Line.Contains(StandInKey))
            && everything.Where(q => q.HasToken).All(q => q.Path.Contains("/profiles/v1/account/")));
        Check("the key is in no message made for the user", said.Count > 6 && said.All(m => !m.Contains(StandInKey)));
        Check("the page where a licence is accepted", CopernicusAccount.LicencePage("reanalysis-era5-land")
            == "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=download#manage-licences");

        // ---- the file of Copernicus's own Python client
        string home = Path.Combine(Path.GetTempPath(), "era5_window_test_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(home);
        try
        {
            string key = CopernicusAccount.ReadClientFile(home, out string file, out string problem);
            Check("no client file: said, with the name the file would have", key == null && file == null && problem.Contains(".cdsapirc"), problem);
            File.WriteAllText(Path.Combine(home, ".cdsapirc"), "url: https://cds.climate.copernicus.eu/api\n# key: commented-out-0000\nkey: " + StandInKey + "\n");
            key = CopernicusAccount.ReadClientFile(home, out file, out problem);
            Check("the key of .cdsapirc is read from its line \"key:\"", key == StandInKey && file.EndsWith(".cdsapirc", StringComparison.Ordinal) && problem == null, problem ?? "");
            File.WriteAllText(Path.Combine(home, ".cdsapirc"), "URL: x\r\nKEY:   \"" + StandInKey + "\"  \r\n");
            key = CopernicusAccount.ReadClientFile(home, out file, out problem);
            Check("... whatever the case of the word, with or without quotation marks", key == StandInKey, problem ?? "");
            File.WriteAllText(Path.Combine(home, ".cdsapirc"), "url: https://cds.climate.copernicus.eu/api\n");
            key = CopernicusAccount.ReadClientFile(home, out file, out problem);
            Check("a client file without a key: said, and the file is named", key == null && problem.Contains("has no line") && problem.Contains(".cdsapirc"), problem);
            File.WriteAllText(Path.Combine(home, ".cdsapirc"), "key: two words here\n");
            key = CopernicusAccount.ReadClientFile(home, out file, out problem);
            Check("a line \"key:\" that holds no key: said, and what it holds is not repeated",
                key == null && problem.Contains("does not hold a key") && !problem.Contains("two words"), problem);
            File.Delete(Path.Combine(home, ".cdsapirc"));
            File.WriteAllText(Path.Combine(home, ".ecmwfdatastoresrc"), "key: " + StandInKey + "\n");
            key = CopernicusAccount.ReadClientFile(home, out file, out problem);
            Check("the newer client's file is read as well", key == StandInKey && file.EndsWith(".ecmwfdatastoresrc", StringComparison.Ordinal));
        }
        finally
        {
            try { Directory.Delete(home, true); } catch (Exception) { }
        }
    }

    // =========================================================================
    //  the catalog the window lists its choices from
    // =========================================================================
    private static void CatalogChecks(string repo)
    {
        string path = Path.Combine(repo, "WildlifeTools", "Toolboxes", Era5Catalog.FileName);
        Era5Catalog c = Era5Catalog.Load(path);
        Check("the engine's list is read: the two reanalyses, with where they begin and the size of their cells",
            c.Datasets.Select(d => d.Name).SequenceEqual(new[] { "ERA5", "ERA5-Land" })
            && c.Dataset("ERA5").FirstDay == new DateTime(1940, 1, 1) && c.Dataset("ERA5-Land").FirstDay == new DateTime(1950, 1, 1)
            && Math.Abs(c.Dataset("ERA5").CellDegrees - 0.25) < 1e-9 && Math.Abs(c.Dataset("ERA5-Land").CellDegrees - 0.1) < 1e-9
            && c.Datasets.All(d => d.Comment.Length > 10 && d.HourlyProduct.Length > 0 && d.MonthlyProduct.Length > 0));
        Check("... the time steps and the defaults", c.TimeSteps.SequenceEqual(new[] { "Daily", "Monthly", "Hourly" })
            && c.DefaultDataset == "ERA5" && c.DefaultTimeStep == "Daily" && c.DefaultMaxGb > 0 && c.DefaultWaitMinutes > 0);
        List<Era5Variable> all = c.Elements.SelectMany(e => e.Variables).ToList();
        Check("... every choice (27) with its group and its variables (51 names; the day's highest and lowest temperature "
            + "have a variable of the day and one of the month under one name), units in both forms and a note",
            c.Elements.Count == 27 && c.Elements.All(e => e.Key.Length > 0 && e.Label.Length > 0 && e.Group.Length > 0
                && e.Variables.Count > 0 && e.Variables.All(v => v.Code.Length > 0 && v.Label.Length > 0 && v.Units.Length > 0
                    && v.CommonUnits.Length > 0 && v.Note.Length > 0 && v.TimeSteps.Count > 0))
            && all.Count == 53 && all.Select(v => v.Code).Distinct().Count() == 51
            && c.TimeSteps.All(t => c.Elements.SelectMany(e => e.Written(t)).GroupBy(v => v.Code).All(g => g.Count() == 1))
            && c.Elements.Select(e => e.Label).Distinct().Count() == 27
            && c.Elements.All(e => e.Label.IndexOfAny(new[] { ';', '\'', '"' }) < 0),
            c.Elements.Count + " choices, " + all.Count + " variables");
        Check("... the choices checked when the window opens are the air temperature and the precipitation, and only "
            + "the ocean waves have a file of their own",
            c.Elements.Where(e => e.Default).Select(e => e.Key).SequenceEqual(new[] { "t2m", "tp" })
            && c.Elements.Where(e => e.OwnFile).Select(e => e.Key).SequenceEqual(new[] { "waves" }));
        string UnitsOf(string code, bool common) =>
            all.Where(v => v.Code == code).Select(v => common ? v.CommonUnits : v.Units).Single();
        Check("... the two choices of units, the common ones first and the default; and what they change",
            c.Units.Count == 2 && c.Units[0].StartsWith("Common units", StringComparison.Ordinal)
            && c.Units[1].StartsWith("Units of the source", StringComparison.Ordinal) && c.DefaultUnits == c.Units[0]
            && UnitsOf("t2m", false) == "K" && UnitsOf("t2m", true) == "degree_Celsius"
            && UnitsOf("tp", false) == "m" && UnitsOf("tp", true) == "mm"
            && UnitsOf("sp", false) == "Pa" && UnitsOf("sp", true) == "hPa"
            && UnitsOf("ssrd", false) == "J m-2" && UnitsOf("ssrd", true) == "MJ m-2"
            && UnitsOf("ws10", false) == "m s-1" && UnitsOf("ws10", true) == "m s-1",
            string.Join(" | ", c.Units));
        Check("... a wait of more than 15 minutes is asked about, and the second file's name is the output's with _waves",
            c.LongWaitMinutes == 15 && c.WavesSuffix == "_waves");
        Era5Element airT = c.Elements.First(e => e.Key == "t2m"), waves = c.Elements.First(e => e.Key == "waves");
        Check("the second file of a run: the ocean waves chosen with something else, beside the output file; none "
            + "when the waves are the only choice, when they are not chosen, or when no file is named",
            c.SecondFile(@"C:\data\out.nc", new[] { airT, waves }) == @"C:\data\out_waves.nc"
            && c.SecondFile(@"C:\data\out.NC", new[] { waves, airT }) == @"C:\data\out_waves.NC"
            && c.SecondFile(@"C:\data\out.nc", new[] { waves }) == null && c.SecondFile(@"C:\data\out.nc", new[] { airT }) == null
            && c.SecondFile("", new[] { airT, waves }) == null && c.SecondFile(null, new[] { airT, waves }) == null,
            c.SecondFile(@"C:\data\out.nc", new[] { airT, waves }) ?? "(none)");
        Era5Element wind = c.Elements.First(e => e.Key == "wind10");
        Check("the wind: worked out from hours everywhere but the months of ERA5; steadiness not by the hour",
            wind.FromHours("ERA5", "Daily") && wind.FromHours("ERA5", "Hourly") && !wind.FromHours("ERA5", "Monthly")
            && wind.FromHours("ERA5-Land", "Monthly") && wind.WhyNot("ERA5", "Daily") == null
            && !wind.Variables.First(v => v.Code == "steady10").TimeSteps.Contains("Hourly")
            && wind.Variables.First(v => v.Code == "ws10").TimeSteps.Contains("Hourly"));
        Era5Variable ws = wind.Variables.First(v => v.Code == "ws10"), steady = wind.Variables.First(v => v.Code == "steady10");
        Check("a variable says what a value is for the time step: the hour's own, the mean of hours, or Copernicus's monthly mean",
            ws.NoteFor("Hourly", true).Contains("at that hour") && ws.NoteFor("Daily", true) == ws.Note
            && ws.NoteFor("Monthly", true) == ws.Note && ws.NoteFor("Monthly", false).Contains("Copernicus's own monthly mean")
            && steady.NoteFor("Monthly", false) == steady.Note && steady.Note.Length > 0,
            ws.NoteFor("Hourly", true) + " | " + ws.NoteFor("Monthly", false));
        Era5Dataset era5 = c.Dataset("ERA5"), land = c.Dataset("ERA5-Land");
        Check("the products a run reads, whose licences it needs: the monthly means only for the months of ERA5",
            c.Products("ERA5", "Monthly", new[] { wind }).SequenceEqual(new[] { era5.MonthlyProduct })
            && c.Products("ERA5", "Daily", new[] { wind }).SequenceEqual(new[] { era5.HourlyProduct })
            && c.Products("ERA5-Land", "Monthly", new[] { wind }).SequenceEqual(new[] { land.HourlyProduct })
            && c.Products("ERA5-Land", "Hourly", new[] { wind, wind }).SequenceEqual(new[] { land.HourlyProduct })
            && c.Products("nothing", "Daily", new[] { wind }).Count == 0);
        Era5Element extremes = c.Elements.First(e => e.Key == "t2m_extremes");
        Check("the day's highest and lowest temperature: the one choice of days; of a month it is the mean of the days', "
            + "worked out from hours in both datasets; not by the hour",
            c.Elements.Where(e => e.OfDays).Select(e => e.Key).SequenceEqual(new[] { "t2m_extremes" })
            && c.Datasets.All(d => extremes.WhyNot(d.Name, "Monthly") == null && extremes.WhyNot(d.Name, "Daily") == null
                && extremes.FromHours(d.Name, "Monthly")
                && (extremes.WhyNot(d.Name, "Hourly") ?? "").Contains("choose the daily or the monthly time step"))
            && extremes.Written("Daily").Select(v => v.Code + ": " + v.Label).SequenceEqual(new[] {
                "t2m_max: Highest air temperature of the day at 2 m", "t2m_min: Lowest air temperature of the day at 2 m" })
            && extremes.Written("Monthly").Select(v => v.Code + ": " + v.Label).SequenceEqual(new[] {
                "t2m_max: Mean of the days' highest air temperature at 2 m", "t2m_min: Mean of the days' lowest air temperature at 2 m" })
            && extremes.Written("Hourly").Count == 0
            && extremes.NoteFor(extremes.Written("Monthly")[0], "ERA5", "Monthly").StartsWith(
                "The mean, over the days of the month, of the day's highest temperature.", StringComparison.Ordinal)
            && extremes.Caution.Contains("the days' clock applies to a month of them"),
            string.Join(" | ", extremes.Written("Monthly").Select(v => v.Code + ": " + v.Label)));
        Era5Element depth = c.Elements.First(e => e.Key == "sde"), pev = c.Elements.First(e => e.Key == "pet");
        Era5Variable sde = depth.Variables.Single();
        Check("the depth of the snow: offered for both datasets; for ERA5 worked out from hours at every time step, and "
            + "the variable says how, with ECMWF's page; ERA5-Land's is its own variable",
            c.Datasets.All(d => c.TimeSteps.All(t => depth.WhyNot(d.Name, t) == null))
            && c.TimeSteps.All(t => depth.FromHours("ERA5", t)) && !depth.FromHours("ERA5-Land", "Monthly")
            && depth.NoteFor(sde, "ERA5", "Daily").Contains("RW x SD / RSN")
            && depth.NoteFor(sde, "ERA5", "Daily").Contains("https://confluence.ecmwf.int/spaces/CKB/pages/76414402/ERA5+data+documentation")
            && depth.NoteFor(sde, "ERA5", "Daily").EndsWith("The mean of the day's 24 hourly depths.", StringComparison.Ordinal)
            && depth.NoteFor(sde, "ERA5", "Monthly").EndsWith("The mean of the month's hourly depths.", StringComparison.Ordinal)
            && depth.NoteFor(sde, "ERA5", "Hourly").EndsWith("The value at that hour.", StringComparison.Ordinal)
            && depth.NoteFor(sde, "ERA5-Land", "Daily") == sde.Note && !sde.Note.Contains("RW x SD")
            && depth.NoteFor(sde, "ERA5-Land", "Monthly").Contains("Copernicus's own monthly mean")
            && c.Products("ERA5", "Monthly", new[] { depth }).SequenceEqual(new[] { era5.HourlyProduct })
            && c.Products("ERA5-Land", "Monthly", new[] { depth }).SequenceEqual(new[] { land.MonthlyProduct })
            && depth.Caution.Contains("10 cm wherever the cell's mean depth is under 10 cm"), depth.NoteFor(sde, "ERA5", "Daily"));
        Check("potential evapotranspiration is ECMWF's name for it; the choice names Copernicus's too, and the variable "
            + "says which page of ECMWF's gives it so, for each dataset",
            pev.Label == "Potential evapotranspiration (named potential evaporation by Copernicus)"
            && pev.Variables.Single().Label == "Potential evapotranspiration" && pev.Variables.Single().Code == "pet"
            && pev.NoteFor(pev.Variables[0], "ERA5", "Daily").Contains("writes it as pet. Copernicus's own name for it is potential evaporation (pev)")
            && pev.NoteFor(pev.Variables[0], "ERA5", "Daily").Contains("pages/76414402/ERA5+data+documentation")
            && pev.NoteFor(pev.Variables[0], "ERA5-Land", "Monthly").Contains("pages/140385202/ERA5-Land+data+documentation")
            && pev.Caution.StartsWith("Copernicus lists this variable under the name potential evaporation.", StringComparison.Ordinal),
            pev.Label);
        Check("what a value is can differ by dataset: the potential evapotranspiration of ERA5 and of ERA5-Land",
            pev.NoteFor(pev.Variables[0], "ERA5", "Daily").Contains("well watered")
            && pev.NoteFor(pev.Variables[0], "ERA5-Land", "Daily").Contains("pan evaporation")
            && !pev.NoteFor(pev.Variables[0], "ERA5-Land", "Daily").Contains("well watered"));
        Era5Element gust = c.Elements.First(e => e.Key == "gust10");
        Check("... and both products where a month takes some values from Copernicus's monthly means and others from hours "
            + "(the highest gust)", c.Products("ERA5", "Monthly", new[] { wind, gust }).SequenceEqual(new[] { era5.MonthlyProduct, era5.HourlyProduct })
            && gust.WhyNot("ERA5-Land", "Daily") != null && gust.WhyNot("ERA5", "Monthly") == null);
        Exception empty = null;
        try { Era5Catalog.Parse("{}"); } catch (Exception ex) { empty = ex; }
        Check("an empty list is an error, not a window with nothing in it", empty is InvalidDataException, empty?.Message ?? "(no error)");

        Era5Plan p = Era5Plan.Parse("{\"bytes_before_compression\": 3920.0, \"clock\": \"UTC-7\", \"cols\": 7, \"first\": \"2025-01-30\", "
            + "\"last\": \"2025-02-02\", \"periods\": 4, \"planned_only\": true, \"requests\": 2, \"rows\": 7, \"time_step\": \"Daily\"}");
        Check("the tool's summary of a look is read", p != null && p.PlannedOnly && p.Periods == 4 && p.Requests == 2 && p.Cols == 7
            && p.Rows == 7 && p.BytesBeforeCompression == 3920 && p.Clock == "UTC-7" && p.First == "2025-01-30");
        string words = p?.Words() ?? "";
        Check("... and said in one sentence: the time steps, the cells, the number of requests and the size",
            words.Contains("4 time steps (2025-01-30 to 2025-02-02)") && words.Contains("7 by 7 cells") && words.Contains("asked 2 times")
            && words.Contains("each with a wait of its own") && words.Contains("KB before compression"), words);
        Era5Plan one = Era5Plan.Parse("{\"periods\": 1, \"requests\": 1, \"cols\": 3, \"rows\": 3, \"first\": \"2025-01\", \"last\": \"2025-01\", \"bytes_before_compression\": 500}");
        Check("... one time step and one request are said as such", one != null && one.Words().Contains("one time step (2025-01)")
            && one.Words().Contains("asked once") && one.Words().Contains("500 bytes"), one?.Words() ?? "");
        Check("what is not such a summary is not read as one", Era5Plan.Parse("nonsense") == null && Era5Plan.Parse(null) == null
            && Era5Plan.Parse("{\"other\": 1}") == null && Era5Plan.Parse("[1, 2]") == null);

        // the expected wait
        System.Globalization.CultureInfo cu = System.Globalization.CultureInfo.CurrentCulture;
        Check("a wait in round words, the same words the engine uses",
            new[] { 20.0, 89, 600, 5340, 3 * 3600, 30 * 3600 }.Select(Era5Plan.WaitWords).SequenceEqual(new[] {
                "about a minute", "about a minute", "about 10 minutes", "about 89 minutes",
                "about " + 3.0.ToString("0.0", cu) + " hours", "about 30 hours" }),
            string.Join(" | ", new[] { 20.0, 89, 600, 5340, 3 * 3600, 30 * 3600 }.Select(Era5Plan.WaitWords)));
        Check("a summary without an expected wait: the line by the button says that it is not worked out yet",
            p != null && !p.HasWait && p.WaitLine() == Era5Plan.NoWaitYet && Era5Plan.NoWaitYet.Contains("not worked out yet")
            && Era5Plan.NoWaitYet.Contains("when this tab is opened") && !p.IsLongWait(15) && p.Files == 1);
        var taken = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        string InData(string name) => Path.Combine(@"C:\data", name);
        string Next(string first, int after, out int n) => Era5OutputNames.NextFree(InData(first), after, "_waves", taken.Contains, out n);
        bool namesOk = Next("rain.nc", 0, out int n1) == InData("rain.nc") && n1 == 1;
        taken.Add(InData("rain.nc"));
        namesOk = namesOk && Next("rain.nc", 0, out n1) == InData("rain_2.nc") && n1 == 2 && Next("rain.nc", 1, out n1) == InData("rain_2.nc");
        taken.Add(InData("rain_2.nc"));
        taken.Add(InData("rain_3_waves.nc"));
        Check("output names that follow one another: the name itself while it is free, then _2, _3 ...; a name whose file of "
            + "the ocean waves exists is in use too", namesOk && Next("rain.nc", 2, out n1) == InData("rain_4.nc") && n1 == 4,
            Next("rain.nc", 2, out n1));
        taken.Remove(InData("rain_2.nc"));
        Check("... numbers only go up: a later file never takes the number of an earlier one that was deleted",
            Next("rain.nc", 4, out n1) == InData("rain_5.nc") && n1 == 5 && Next("rain.nc", 0, out n1) == InData("rain_2.nc"));
        taken.Add(InData("maine_2025.nc"));
        Check("... a name that ends in a number of its own keeps it: maine_2025.nc is followed by maine_2025_2.nc",
            Next("maine_2025.nc", 1, out n1) == InData("maine_2025_2.nc") && n1 == 2
            && Era5OutputNames.Companion(InData("maine_2025_2.nc"), "_waves") == InData("maine_2025_2_waves.nc")
            && Era5OutputNames.NextFree("", 0, "_waves", taken.Contains, out n1) == null);
        Check("... and the lines for a look that is going, and for one that could not be made",
            Era5Plan.WaitBeingWorkedOut == "Expected wait: being worked out..."
            && Era5Plan.NoWaitBecause(" Give the first day. ") == "Expected wait: not worked out, because the request cannot be "
                + "checked as it stands. Give the first day.");
        Era5Plan two = Era5Plan.Parse("{\"periods\": 31, \"requests\": 2, \"cols\": 6, \"rows\": 4, \"first\": \"2025-01-01\", "
            + "\"last\": \"2025-01-31\", \"bytes_before_compression\": 2048000, \"expected_seconds\": 266.5, \"planned_only\": true, "
            + "\"units\": \"Common units (degrees C, mm, hPa, MJ m-2)\", \"files\": [{\"grid\": \"main\", \"cols\": 6, \"rows\": 4}, "
            + "{\"grid\": \"waves\", \"cols\": 3, \"rows\": 2}]}");
        Check("a look at a run of two files: the expected wait is read, and the second file's cells are said",
            two != null && two.HasWait && Math.Abs(two.ExpectedSeconds - 266.5) < 1e-9 && two.Files == 2 && two.SecondCols == 3
            && two.Words().Contains("on 6 by 4 cells, and the ocean waves on 3 by 2 cells of their own, in a second file")
            && two.Words().Contains("The two files together would hold"), two?.Words() ?? "(not read)");
        Check("... the line by the button: the wait, the number of requests, and that the figure is rough",
            two.WaitLine() == "Expected wait: about 4 minutes for the 2 requests in Copernicus's queue. The figure is rough: the "
                + "queue decides, and at a busy hour it takes much longer." && !two.IsLongWait(15), two.WaitLine());
        Era5Plan slow = Era5Plan.Parse("{\"periods\": 1, \"requests\": 1, \"expected_seconds\": 901}");
        Era5Plan edge = Era5Plan.Parse("{\"periods\": 1, \"requests\": 1, \"expected_seconds\": 900}");
        Check("a wait is long above 15 minutes, not at 15: the question names the wait, how to shorten it and that the "
            + "run can be cancelled", slow.IsLongWait(15) && !edge.IsLongWait(15)
            && slow.LongWaitQuestion().StartsWith("This looks like a long wait: about 15 minutes for the one request", StringComparison.Ordinal)
            && slow.LongWaitQuestion().Contains("A shorter span of dates, fewer choices or a smaller study area would shorten it")
            && slow.LongWaitQuestion().Contains("cancelled at any time") && slow.LongWaitQuestion().EndsWith("Start it?", StringComparison.Ordinal),
            slow.LongWaitQuestion());
    }

    // =========================================================================
    //  the panel, from the built add-in
    // =========================================================================
    private static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background, new Action(() => frame.Continue = false));
        Dispatcher.PushFrame(frame);
    }

    private static void Layout(FrameworkElement host, double width, double height)
    {
        host.Width = width;
        host.Height = height;
        for (int pass = 0; pass < 3; pass++)
        {
            host.Measure(new Size(width, height));
            host.Arrange(new Rect(0, 0, width, height));
            host.UpdateLayout();
            Pump();
        }
    }

    private static Point FarCorner(FrameworkElement element, Visual host) =>
        element.TransformToAncestor(host).Transform(new Point(element.ActualWidth, element.ActualHeight));

    private static void Walk(DependencyObject root, Action<DependencyObject> visit)
    {
        visit(root);
        int n = VisualTreeHelper.GetChildrenCount(root);
        for (int i = 0; i < n; i++) Walk(VisualTreeHelper.GetChild(root, i), visit);
    }

    private static bool Shown(FrameworkElement element, DependencyObject top)
    {
        for (DependencyObject d = element; d != null; d = VisualTreeHelper.GetParent(d))
        {
            if (d is UIElement ui && ui.Visibility != Visibility.Visible) return false;
            if (ReferenceEquals(d, top)) return true;
        }
        return false;                       // not in the tree under the panel: a tab that is not open
    }

    /// <summary>The text that is shown under an element: nothing of a part that is collapsed or hidden.</summary>
    private static string AllText(DependencyObject root)
    {
        var sb = new StringBuilder();
        void Visit(DependencyObject d)
        {
            if (d is UIElement ui && ui.Visibility != Visibility.Visible)
            {
                return;
            }
            if (d is TextBlock t)
            {
                sb.Append(new System.Windows.Documents.TextRange(t.ContentStart, t.ContentEnd).Text).Append('\n');
            }
            int n = VisualTreeHelper.GetChildrenCount(d);
            for (int i = 0; i < n; i++) Visit(VisualTreeHelper.GetChild(d, i));
        }
        Visit(root);
        return sb.ToString();
    }

    private static void PanelChecks(string repo)
    {
        string bin = Path.Combine(repo, "WildlifeTools", "bin", "Release", "net10.0-windows");
        string dll = Path.Combine(bin, "WildlifeTools.dll");
        if (!File.Exists(dll))
        {
            Check("the built add-in is there (dotnet build WildlifeTools -c Release, ArcGIS Pro closed)", false, dll);
            return;
        }
        string source = Path.Combine(repo, "WildlifeTools", "Toolboxes", Era5Catalog.FileName);
        string shipped = Path.Combine(bin, "Toolboxes", Era5Catalog.FileName);
        Check("the build carries the engine's list as it is now (if not: build again)",
            File.Exists(shipped) && File.ReadAllBytes(shipped).SequenceEqual(File.ReadAllBytes(source)));

        AssemblyLoadContext.Default.Resolving += (ctx, name) =>
        {
            string hit = Directory.EnumerateFiles(ProBin, name.Name + ".dll", SearchOption.AllDirectories).FirstOrDefault();
            return hit == null ? null : ctx.LoadFromAssemblyPath(hit);
        };
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        Assembly asm = Assembly.LoadFrom(dll);

        // BEFORE a panel is made: the add-in's own account class is given a stand-in for the key, and an
        // address where nothing listens. The real key is never read, and nothing can reach Copernicus.
        const BindingFlags Any = BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        Type account = asm.GetType("WildlifeTools.OnlineData.Era5.CopernicusAccount", true);
        PropertyInfo reader = account.GetProperty("KeyReader", Any);
        PropertyInfo api = account.GetProperty("Api", Any);
        reader.SetValue(null, (Func<(int, string)>)(() => (0, null)));
        api.SetValue(null, "http://127.0.0.1:9/api");

        Type panelType = asm.GetType("WildlifeTools.OnlineData.Era5.Era5Panel", true);
        var panel = (FrameworkElement)Activator.CreateInstance(panelType);
        var host = new Border { Background = Brushes.White, Child = panel };
        T Named<T>(string name) where T : class => panel.FindName(name) as T
            ?? throw new InvalidOperationException("The panel has nothing named " + name + ".");
        var tabs = Named<TabControl>("Tabs");
        var log = Named<RichTextBox>("LogBox");
        var status = Named<TextBlock>("StatusText");
        var accountLine = Named<TextBlock>("AccountLine");
        var clockPanel = Named<StackPanel>("ClockPanel");
        var noClock = Named<TextBlock>("NoClockNote");
        var datasets = Named<StackPanel>("DatasetPanel").Children.OfType<RadioButton>().ToList();
        var steps = Named<StackPanel>("StepPanel").Children.OfType<RadioButton>().ToList();
        var elements = Named<StackPanel>("ElementsPanel");
        Button close = null;
        Walk(panel, d => { });              // (the tree is not made until the first layout)
        Layout(host, 938, 620);
        Walk(panel, d => { if (d is Button b && (b.Content as string) == "Close") close = b; });

        Era5Catalog c = Era5Catalog.Load(source);
        Check("the panel lists what the engine has: its datasets, its time steps and one box for every choice",
            datasets.Select(b => (string)b.Tag).SequenceEqual(c.Datasets.Select(d => d.Name))
            && steps.Select(b => (string)b.Tag).SequenceEqual(c.TimeSteps)
            && elements.Children.OfType<CheckBox>().Count() == c.Elements.Count,
            elements.Children.OfType<CheckBox>().Count() + " boxes");
        List<CheckBox> boxes = elements.Children.OfType<CheckBox>().ToList();
        Check("... of which the air temperature and the precipitation are checked, and no other",
            boxes.Select(b => b.IsChecked == true).SequenceEqual(c.Elements.Select(e => e.Default))
            && boxes.Count(b => b.IsChecked == true) == 2);
        Check("... each box says, when pointed at, which variables it writes",
            boxes.Select(b => b.ToolTip as string).Zip(c.Elements, (tip, e) =>
            {
                // a name is said once, though a day's variable and a month's share it
                List<string> names = e.Variables.GroupBy(v => v.Code).Select(g => g.Key + " (" + g.First().Label + ")").ToList();
                return tip != null && names.All(tip.Contains) && tip.Split(new[] { " (" }, StringSplitOptions.None).Length - 1 >= names.Count
                    && tip.StartsWith(names.Count == 1 ? "Writes the variable " : "Writes the variables ", StringComparison.Ordinal)
                    && e.Variables.GroupBy(v => v.Code).All(g => tip.Split(new[] { g.Key + " (" }, StringSplitOptions.None).Length == 2);
            }).All(ok => ok));
        var units = Named<StackPanel>("UnitsPanel").Children.OfType<RadioButton>().ToList();
        Check("... and the two choices of units, the common ones chosen", units.Select(b => (string)b.Tag).SequenceEqual(c.Units)
            && (string)units.Single(b => b.IsChecked == true).Tag == c.DefaultUnits);
        var waitText = Named<TextBlock>("WaitText");
        Check("by the button that starts a run: the expected wait, which is not worked out until the request is checked",
            waitText.Text == Era5Plan.NoWaitYet && waitText.Visibility == Visibility.Visible, waitText.Text);
        const BindingFlags Members = BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        Check("at rest no run is going, so the window closes without a question; the question it would ask in a run",
            (bool)panelType.GetProperty("IsRunning", Members).GetValue(panel) == false
            && ((string)panelType.GetField("CloseQuestion", Members).GetValue(null)).Contains("Stop the run and close?")
            && ((string)panelType.GetField("CloseQuestion", Members).GetValue(null)).Contains("taken out of its queue"));
        Check("... with the default dataset and time step chosen", (string)datasets.Single(b => b.IsChecked == true).Tag == c.DefaultDataset
            && (string)steps.Single(b => b.IsChecked == true).Tag == c.DefaultTimeStep);
        var first = Named<DatePicker>("FirstDate").SelectedDate;
        var last = Named<DatePicker>("LastDate").SelectedDate;
        Check("it opens on a small request: one whole month, well before today",
            first.HasValue && last.HasValue && first.Value.Day == 1 && last.Value == first.Value.AddMonths(1).AddDays(-1)
            && last.Value < DateTime.Today.AddDays(-40), first + " to " + last);
        Check("with no key on the computer the line under the tabs says so, on every tab",
            new System.Windows.Documents.TextRange(accountLine.ContentStart, accountLine.ContentEnd).Text.Contains("no key is saved"));

        // ---- every tab at the sizes the window can have. The room inside the window: its size less the
        // title bar (about 34) and the border.
        (string what, double w, double h, bool laptop)[] sizes =
        {
            ("fitted to a laptop's screen (940 by 656)", 938, 620, true),
            ("the smallest it can be made (780 by 600)", 778, 564, false),
            ("as it opens (940 by 720)", 938, 684, false),
            ("on a large monitor (1900 by 1040)", 1898, 1004, false),
        };
        string[] tabNames = { "Where and when", "What", "Get the data", "Copernicus account" };
        foreach (var s in sizes)
        {
            for (int tab = 0; tab < tabs.Items.Count; tab++)
            {
                tabs.SelectedIndex = tab;
                Layout(host, s.w, s.h);
                string where = s.what + ", tab " + (tab + 1) + " (" + tabNames[tab] + ")";
                Point corner = FarCorner(close, host);
                Check(where + ": the Close button and the account line are in view",
                    corner.X <= s.w + 0.5 && corner.Y <= s.h + 0.5 && close.ActualHeight >= 18
                    && accountLine.ActualHeight >= 12 && FarCorner(accountLine, host).Y <= s.h,
                    string.Format("Close ends at {0:0}, {1:0}", corner.X, corner.Y));
                // nothing that is shown runs off the right edge
                var wide = new List<string>();
                Walk(panel, d =>
                {
                    if (d is FrameworkElement fe && (fe is Button || fe is TextBox || fe is PasswordBox || fe is ComboBox || fe is DatePicker
                        || fe is CheckBox || fe is RadioButton) && Shown(fe, panel) && fe.ActualWidth > 0)
                    {
                        double right = FarCorner(fe, host).X;
                        if (right > s.w + 0.5) wide.Add((string.IsNullOrEmpty(fe.Name) ? fe.GetType().Name : fe.Name) + " to " + right.ToString("0"));
                    }
                });
                Check(where + ": no button or box runs off the right edge", wide.Count == 0, string.Join(", ", wide));
                var scroll = ((TabItem)tabs.Items[tab]).Content as ScrollViewer;
                if (scroll != null)
                {
                    string room = string.Format("content {0:0} high in {1:0}", scroll.ExtentHeight, scroll.ViewportHeight);
                    if (s.laptop && (tab == 0 || tab == 3))
                    {
                        Check(where + ": everything is in view without scrolling", scroll.ScrollableHeight < 1, room);
                    }
                    else
                    {
                        Console.WriteLine("NOTE " + where + ": " + room + (scroll.ScrollableHeight < 1 ? "" : " (it scrolls)"));
                    }
                }
                else
                {
                    double bottom = FarCorner(log, host).Y, tabsBottom = FarCorner(tabs, host).Y;
                    Check(where + ": the report has room to be read, and nothing is cut off under it",
                        log.ActualHeight >= (s.laptop ? 150 : 110) && bottom <= tabsBottom + 0.5,
                        string.Format("report {0:0} high, ends at {1:0} of {2:0}", log.ActualHeight, bottom, tabsBottom));
                }
            }
        }

        // ---- pictures of the four tabs at the laptop size, to be looked at: dotnet run ... -- render <folder>
        if (_renderTo != null)
        {
            Directory.CreateDirectory(_renderTo);
            for (int tab = 0; tab < tabs.Items.Count; tab++)
            {
                tabs.SelectedIndex = tab;
                Layout(host, 938, 620);
                var picture = new System.Windows.Media.Imaging.RenderTargetBitmap(938, 620, 96, 96, PixelFormats.Pbgra32);
                picture.Render(host);
                var png = new System.Windows.Media.Imaging.PngBitmapEncoder();
                png.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(picture));
                using (FileStream f = File.Create(Path.Combine(_renderTo, "era5_tab" + (tab + 1) + ".png")))
                {
                    png.Save(f);
                }
            }
            Console.WriteLine("NOTE pictures of the four tabs written to " + _renderTo);
        }

        // ---- a long message under the tabs takes its room from the report, not from the buttons
        tabs.SelectedIndex = 2;
        status.Text = string.Join(" ", Enumerable.Repeat("The account has not accepted the licence of ERA5, values by the hour, so "
            + "Copernicus would refuse this request.", 3));
        status.Visibility = Visibility.Visible;
        Layout(host, 778, 564);
        Check("the smallest window with a three-line message: the report still has room, and Close is in view",
            log.ActualHeight >= 110 && FarCorner(close, host).Y <= 564.5 && status.ActualHeight > 30,
            string.Format("report {0:0} high, message {1:0} high", log.ActualHeight, status.ActualHeight));
        status.Visibility = Visibility.Collapsed;

        // ---- the notes follow the choices
        tabs.SelectedIndex = 0;
        Layout(host, 938, 620);
        Check("days have a clock to choose: the clock of the days is offered",
            clockPanel.Visibility == Visibility.Visible && noClock.Visibility != Visibility.Visible
            && Named<TextBlock>("ClockNote").Text.StartsWith("Days run from midnight to midnight", StringComparison.Ordinal));
        steps.Single(b => (string)b.Tag == "Monthly").IsChecked = true;
        Layout(host, 938, 620);
        Check("months are months of UTC: no clock to choose, and the panel says so and why",
            clockPanel.Visibility != Visibility.Visible && noClock.Visibility == Visibility.Visible
            && noClock.Text.StartsWith("Months are months of UTC", StringComparison.Ordinal)
            && noClock.Text.Contains("00:00 UTC on its first day"), noClock.Text);
        datasets.Single(b => (string)b.Tag == "ERA5-Land").IsChecked = true;
        Layout(host, 938, 620);
        Check("... of ERA5-Land too, though some of its months are worked out from hours",
            clockPanel.Visibility != Visibility.Visible && noClock.Text.StartsWith("Months are months of UTC", StringComparison.Ordinal));
        steps.Single(b => (string)b.Tag == "Hourly").IsChecked = true;
        Layout(host, 938, 620);
        Check("hours are hours of UTC: no clock", clockPanel.Visibility != Visibility.Visible && noClock.Text.Contains("hours of UTC"), noClock.Text);
        steps.Single(b => (string)b.Tag == "Daily").IsChecked = true;
        datasets.Single(b => (string)b.Tag == "ERA5").IsChecked = true;

        // ---- the What tab: a choice shows what it writes while it is checked
        tabs.SelectedIndex = 1;
        Layout(host, 938, 620);
        string what = AllText(elements);
        Era5Variable t2m = c.Elements.First(e => e.Key == "t2m").Variables[0], tp = c.Elements.First(e => e.Key == "tp").Variables[0];
        Era5Variable ws10 = c.Elements.First(e => e.Key == "wind10").Variables.First(v => v.Code == "ws10");
        Check("as it opens, the What tab lists every choice and shows the variables of the two that are checked, in the "
            + "common units", c.Elements.All(e => what.Contains(e.Label)) && what.Contains(t2m.Note) && what.Contains(tp.Note)
            && what.Contains(t2m.Label + " (units: degree_Celsius).") && what.Contains(tp.Label + " (units: mm).")
            && !what.Contains(ws10.Note) && !what.Contains("What to be careful of"), what.Length + " characters");
        units.Single(b => (string)b.Tag == c.Units[1]).IsChecked = true;
        Layout(host, 938, 620);
        what = AllText(elements);
        Check("... and in the units of the source when those are chosen",
            what.Contains(t2m.Label + " (units: K).") && what.Contains(tp.Label + " (units: m).") && !what.Contains("degree_Celsius"));
        units.Single(b => (string)b.Tag == c.Units[0]).IsChecked = true;
        foreach (CheckBox b in boxes.Where(b => b.IsEnabled))
        {
            b.IsChecked = true;
        }
        Layout(host, 938, 620);
        what = AllText(elements);
        List<Era5Element> offered = c.Elements.Where(e => e.WhyNot("ERA5", "Daily") == null).ToList();
        Check("with every choice checked: every variable of the 26 choices ERA5 offers by the day is named, with its units, "
            + "and every caution is shown", offered.Count == 26 && boxes.Count(b => b.IsChecked == true) == 26
            && offered.SelectMany(e => e.Written("Daily")).All(v => what.Contains(v.Code) && what.Contains(v.Label))
            && offered.Where(e => e.Caution.Length > 0).All(e => what.Contains(e.Caution))
            && what.Contains("units: m s-1") && what.Contains("a ratio, no units") && what.Contains("units: hPa")
            && what.Contains("What to be careful of"));
        Era5Element cover = c.Elements.First(e => e.Key == "snowc"), depth = c.Elements.First(e => e.Key == "sde");
        Check("... a choice the dataset does not hold cannot be checked, and says why",
            !boxes[c.Elements.IndexOf(cover)].IsEnabled && boxes[c.Elements.IndexOf(cover)].IsChecked != true
            && what.Contains("Not offered for ERA5 with the daily time step: " + cover.WhyNot("ERA5", "Daily")));
        Check("... the depth of the snow can be checked for ERA5, and says how it is worked out there and where ECMWF "
            + "gives the formula", boxes[c.Elements.IndexOf(depth)].IsEnabled && boxes[c.Elements.IndexOf(depth)].IsChecked == true
            && what.Contains("so this tool works it out at every hour as RW x SD / RSN")
            && what.Contains("ERA5+data+documentation, read 5 December 2026). The mean of the day's 24 hourly depths.")
            && what.Contains(depth.Caution));
        Check("... and the day's highest and lowest temperature are listed once each, as a day's",
            what.Contains("Highest air temperature of the day at 2 m (units: degree_Celsius).")
            && !what.Contains("Mean of the days' highest") && what.Split(new[] { "t2m_max" }, StringSplitOptions.None).Length == 2);
        Check("... and a day's value is said to be worked out from its hours",
            what.Contains("The mean of the hourly wind speeds.") && !what.Contains("at that hour.") && !what.Contains("Not written for"));
        steps.Single(b => (string)b.Tag == "Hourly").IsChecked = true;
        Layout(host, 938, 620);
        string hourly = AllText(elements);
        Check("at the hourly time step: which variable is not written is said, a value is the value at that hour, and the "
            + "day's highest and lowest temperature are not offered",
            hourly.Contains("Not written for the hourly time step.") && hourly.Contains("The wind speed at that hour")
            && hourly.Contains("The value at that hour.") && !hourly.Contains("The mean of the hourly")
            && !boxes[c.Elements.FindIndex(e => e.Key == "t2m_extremes")].IsEnabled
            && hourly.Contains("It is a value of a whole day: choose the daily or the monthly time step."));
        steps.Single(b => (string)b.Tag == "Monthly").IsChecked = true;
        Layout(host, 938, 620);
        string monthly = AllText(elements);
        Check("at the monthly time step: a mean is Copernicus's own monthly mean, a total its mean daily total times the "
            + "days of the month, and the wind at 100 m, which the monthly means do not hold, is worked out from hours",
            monthly.Contains("Copernicus's own monthly mean of the wind speed.") && monthly.Contains("The mean of the hourly wind speeds.")
            && monthly.Contains("multiplied by the number of days in the month")
            && c.Elements.First(e => e.Key == "wind100").FromHours("ERA5", "Monthly")
            && !c.Elements.First(e => e.Key == "wind10").FromHours("ERA5", "Monthly"));
        CheckBox extremesBox = boxes[c.Elements.FindIndex(e => e.Key == "t2m_extremes")];
        Check("... the day's highest and lowest temperature are offered by the month as the mean of the days', and the "
            + "depth of the snow as the mean of the month's hourly depths",
            extremesBox.IsEnabled && extremesBox.IsChecked == true
            && monthly.Contains("Mean of the days' highest air temperature at 2 m (units: degree_Celsius).")
            && monthly.Contains("Mean of the days' lowest air temperature at 2 m (units: degree_Celsius).")
            && !monthly.Contains("Highest air temperature of the day at 2 m (")
            && monthly.Split(new[] { "t2m_max" }, StringSplitOptions.None).Length == 2
            && monthly.Contains("The mean of the month's hourly depths."),
            (extremesBox.IsEnabled ? "" : "not enabled ") + monthly.Split(new[] { "t2m_max" }, StringSplitOptions.None).Length);
        tabs.SelectedIndex = 0;
        Layout(host, 938, 620);
        Check("... and with them checked, a month has a clock after all: the clock of the days is offered, and the panel "
            + "says which values it is for",
            clockPanel.Visibility == Visibility.Visible && noClock.Visibility == Visibility.Visible
            && noClock.Text.StartsWith("Months are months of UTC", StringComparison.Ordinal)
            && noClock.Text.Contains("The exception is the highest and lowest temperature of the day, checked on tab 2")
            && noClock.Text.Contains("their days run on the clock chosen above") && !noClock.Text.Contains("no clock to choose")
            && Named<TextBlock>("ClockNote").Text.StartsWith("Days run from midnight to midnight", StringComparison.Ordinal), noClock.Text);
        var scrollOne = ((TabItem)tabs.Items[0]).Content as ScrollViewer;
        Check("... with both notes shown, tab 1 still fits a laptop's screen without scrolling",
            scrollOne != null && scrollOne.ScrollableHeight < 1,
            scrollOne == null ? "" : string.Format("content {0:0} high in {1:0}", scrollOne.ExtentHeight, scrollOne.ViewportHeight));
        extremesBox.IsChecked = false;
        Layout(host, 938, 620);
        Check("... and none again when they are not checked",
            clockPanel.Visibility != Visibility.Visible && noClock.Text.Contains("there is no clock to choose"), noClock.Text);
        extremesBox.IsChecked = true;
        tabs.SelectedIndex = 1;
        steps.Single(b => (string)b.Tag == "Daily").IsChecked = true;
        Layout(host, 938, 620);
        Check("back at the daily time step the choices that were switched off for the other steps are checked again",
            boxes[c.Elements.FindIndex(e => e.Key == "t2m_extremes")].IsChecked == true && boxes.Count(b => b.IsChecked == true) == 26);

        // ---- the second file, said under the output file
        var outputBox = Named<TextBox>("OutputBox");
        var secondNote = Named<TextBlock>("SecondFileNote");
        outputBox.Text = @"C:\data\climate.nc";
        Check("the ocean waves checked with other choices: the second file is named under the output file",
            secondNote.Visibility == Visibility.Visible && secondNote.Text.Contains(@"C:\data\climate_waves.nc")
            && secondNote.Text.Contains("larger cells of their own"), secondNote.Text);
        outputBox.Text = @"C:\data\other.nc";
        Check("... and follows the output file's name as it is typed", secondNote.Text.Contains(@"C:\data\other_waves.nc"), secondNote.Text);
        CheckBox wavesBox = boxes[c.Elements.FindIndex(e => e.Key == "waves")];
        wavesBox.IsChecked = false;
        Check("... and is gone when the waves are not chosen", secondNote.Visibility != Visibility.Visible);
        foreach (CheckBox b in boxes)
        {
            b.IsChecked = ReferenceEquals(b, wavesBox);
        }
        Check("... or are the only choice (they then go to the output file itself)", secondNote.Visibility != Visibility.Visible
            && boxes.Count(b => b.IsChecked == true) == 1);
        outputBox.Text = "";
        for (int i = 0; i < boxes.Count; i++)
        {
            boxes[i].IsChecked = c.Elements[i].Default;
        }
        tabs.SelectedIndex = 2;
        Layout(host, 938, 620);
        Check("with the window as it opens, the report has room though the expected wait takes a line",
            log.ActualHeight >= 150 && FarCorner(waitText, host).Y < FarCorner(log, host).Y - log.ActualHeight + 0.5,
            string.Format("report {0:0} high", log.ActualHeight));

        // ---- tab 3 checks the request by itself when it is opened
        var planText = Named<TextBlock>("PlanText");
        string Report() => new System.Windows.Documents.TextRange(log.Document.ContentStart, log.Document.ContentEnd).Text.Trim();
        bool Running() => (bool)panelType.GetProperty("IsRunning", Members).GetValue(panel);
        Check("tab 3 opened on a request that is not complete (no rectangle typed): the line by the buttons says what is "
            + "missing; no message is put up, nothing is written to the report, and nothing is asked of anyone",
            waitText.Text.StartsWith("Expected wait: not worked out, because the request cannot be checked as it stands. "
                + "Type the four edges of the rectangle on tab 1", StringComparison.Ordinal)
            && status.Visibility != Visibility.Visible && Report().Length == 0 && planText.Visibility != Visibility.Visible
            && !Running() && Named<Button>("GetButton").IsEnabled && Named<Button>("CheckButton").IsEnabled, waitText.Text);
        var asked = new List<string>();
        string summary = "{\"planned_only\": true, \"periods\": 28, \"first\": \"2025-02-01\", \"last\": \"2025-02-28\", \"requests\": 2, "
            + "\"cols\": 5, \"rows\": 4, \"bytes_before_compression\": 4480, \"expected_seconds\": 130, \"time_step\": \"Daily\"}";
        string[] warned = { "ERA5 reaches only to 2025-02-20 so far: the file stops there." };
        string[] refused = new string[0];
        bool fail = false;
        Func<string, Task<(string, string[], string[])>> standIn = words =>
        {
            asked.Add(words);
            if (fail)
            {
                throw new InvalidOperationException("There is no active map view.");
            }
            return Task.FromResult((summary, warned, refused));
        };
        panelType.GetProperty("LookStandIn", Members).SetValue(panel, standIn);
        Named<TextBox>("WestBox").Text = "-112.5";
        Named<TextBox>("SouthBox").Text = "35";
        Named<TextBox>("EastBox").Text = "-111";
        Named<TextBox>("NorthBox").Text = "36.5";
        log.Document.Blocks.Add(new System.Windows.Documents.Paragraph(new System.Windows.Documents.Run("the report of an earlier run")));
        Named<TextBlock>("ProgressText").Text = "Done.";
        tabs.SelectedIndex = 0;
        Check("the rectangle typed, on another tab: nothing has been checked yet", asked.Count == 0);
        tabs.SelectedIndex = 2;
        Pump();
        Layout(host, 938, 620);
        Check("tab 3 opened on a complete request: the request is checked by itself, once, as a look (the stand-in for "
            + "the tool is handed the choices of tabs 1 and 2)",
            asked.Count == 1 && asked[0].StartsWith("ERA5|Daily|Air temperature at 2 m;Total precipitation|", StringComparison.Ordinal)
            && asked[0].EndsWith("|clock by longitude or none|" + c.DefaultUnits + "|-112.5 35 -111 36.5|look", StringComparison.Ordinal),
            string.Join(" || ", asked));
        Check("... the expected wait is by the buttons, with one line on the request and what the look warned of",
            waitText.Text == "Expected wait: about 2 minutes for the 2 requests in Copernicus's queue. The figure is rough: the "
                + "queue decides, and at a busy hour it takes much longer."
            && planText.Visibility == Visibility.Visible && planText.Text.StartsWith("As checked: 28 time steps (2025-02-01 to 2025-02-28)", StringComparison.Ordinal)
            && planText.Text.Contains("Note: ERA5 reaches only to 2025-02-20 so far"), waitText.Text + " || " + planText.Text);
        Check("... the report of the earlier run is as it was, and so is the line under the bar; no message is put up, "
            + "and the buttons can be used", Report() == "the report of an earlier run" && Named<TextBlock>("ProgressText").Text == "Done."
            && status.Visibility != Visibility.Visible && !Running() && Named<Button>("GetButton").IsEnabled
            && Named<Button>("CheckButton").IsEnabled && !Named<Button>("CancelButton").IsEnabled, Report());
        Check("... with those lines the report still has room at the laptop size", log.ActualHeight >= 110
            && FarCorner(log, host).Y <= FarCorner(tabs, host).Y + 0.5, string.Format("report {0:0} high", log.ActualHeight));
        tabs.SelectedIndex = 1;
        tabs.SelectedIndex = 2;
        Pump();
        Check("opened again with nothing changed: what was checked still holds, and nothing is checked a second time",
            asked.Count == 1 && planText.Visibility == Visibility.Visible);
        tabs.SelectedIndex = 0;
        steps.Single(b => (string)b.Tag == "Monthly").IsChecked = true;
        Check("a choice changed on another tab: what was checked is forgotten",
            waitText.Text == Era5Plan.NoWaitYet && planText.Visibility != Visibility.Visible && asked.Count == 1);
        tabs.SelectedIndex = 2;
        Pump();
        Check("... and tab 3, opened again, checks the new request: months have no clock of their own",
            asked.Count == 2 && asked[1].StartsWith("ERA5|Monthly|Air temperature at 2 m;Total precipitation|", StringComparison.Ordinal)
            && asked[1].Contains("|clock by longitude or none|"), asked.Last());
        tabs.SelectedIndex = 1;
        extremesBox.IsChecked = true;
        tabs.SelectedIndex = 0;
        var clockBox = Named<ComboBox>("ClockBox");
        clockBox.SelectedItem = clockBox.Items.Cast<object>().First(i => i.ToString().StartsWith("UTC-7 ", StringComparison.Ordinal));
        Check("the clock chosen on tab 1 (its list is inside the tabs): choosing it checks nothing", asked.Count == 2);
        tabs.SelectedIndex = 2;
        Pump();
        Check("... a month of the days' highest and lowest temperature is handed the clock of the days",
            asked.Count == 3 && asked[2].Contains("Highest and lowest air temperature of the day") && asked[2].Contains("|clock -7|"),
            asked.Last());
        refused = new[] { "ERA5 reaches only to 2025-02-20 so far: give earlier dates." };
        tabs.SelectedIndex = 0;
        steps.Single(b => (string)b.Tag == "Daily").IsChecked = true;
        tabs.SelectedIndex = 2;
        Pump();
        Check("a request the tool refuses: the line by the buttons gives the tool's own reason, and nothing else moves",
            asked.Count == 4 && asked[3].Contains("|clock -7|") && waitText.Text == Era5Plan.NoWaitBecause(refused[0])
            && planText.Visibility != Visibility.Visible && status.Visibility != Visibility.Visible
            && Report() == "the report of an earlier run" && !Running() && Named<Button>("GetButton").IsEnabled, waitText.Text);
        fail = true;
        tabs.SelectedIndex = 1;
        tabs.SelectedIndex = 2;
        Pump();
        Check("... it is tried again when the tab is opened again; a look that cannot be made at all says why, the same way",
            asked.Count == 5 && waitText.Text == Era5Plan.NoWaitBecause("There is no active map view.") && !Running()
            && Named<Button>("CheckButton").IsEnabled, waitText.Text);
        panelType.GetProperty("LookStandIn", Members).SetValue(panel, null);
        // ---- a study area layer that is no longer in the active map is NAMED (the independent review's fault 102)
        {
            Type choiceType = asm.GetType("WildlifeTools.OnlineData.Gbif.GbifActions+AreaChoice", true);
            Func<int, string, object, object> choice = (kind, label, layer) =>
            {
                object c = Activator.CreateInstance(choiceType, true);
                choiceType.GetProperty("Kind").SetValue(c, kind);
                choiceType.GetProperty("Label").SetValue(c, label);
                choiceType.GetProperty("Note").SetValue(c, "note of " + label);
                choiceType.GetProperty("Layer").SetValue(c, layer);
                return c;
            };
            Func<object[], object> listOf = items =>
            {
                var list = (System.Collections.IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(choiceType));
                foreach (object item in items)
                {
                    list.Add(item);
                }
                return list;
            };
            MethodInfo fillAreas = panelType.GetMethod("FillAreas", Members);
            var areaBox = Named<ComboBox>("AreaBox");
            var areaNote = Named<TextBlock>("AreaNote");
            object parks = new object(), roads = new object();
            const int extentKind = 1, layerKind = 2;
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Parks", parks), choice(layerKind, "Roads", roads) }) });
            areaBox.SelectedIndex = 1;
            Check("study area: a layer the user chose is the study area", (areaBox.SelectedItem?.ToString() ?? "") == "Parks"
                && areaNote.Text == "note of Parks", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Roads", roads), choice(layerKind, "Parks", parks) }) });
            Check("... and stays so while the layer is in the active map, with no note about it",
                (areaBox.SelectedItem?.ToString() ?? "") == "Parks" && areaNote.Text == "note of Parks", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Rivers", new object()) }) });
            Check("... a layer that is no longer in the active map is named, with the study area that took its place",
                areaNote.Text == "The study area \"Parks\" is not in the map that is active now, so the study area is now "
                + "\"The current map extent\". note of The current map extent", areaNote.Text);
            fillAreas.Invoke(panel, new object[] { listOf(new[] { choice(extentKind, "The current map extent", null),
                choice(layerKind, "Rivers", new object()) }) });
            Check("... and the note stays until the user chooses a study area",
                areaNote.Text.StartsWith("The study area \"Parks\" is not in the map that is active now", StringComparison.Ordinal),
                areaNote.Text);
            areaBox.SelectedIndex = 1;
            Check("... which ends it", (areaBox.SelectedItem?.ToString() ?? "") == "Rivers" && areaNote.Text == "note of Rivers",
                areaNote.Text);
            areaBox.SelectedIndex = areaBox.Items.Count - 1;      // the typed rectangle again, for what follows
        }

        extremesBox.IsChecked = false;
        clockBox.SelectedIndex = 0;
        foreach (string box in new[] { "WestBox", "SouthBox", "EastBox", "NorthBox" })
        {
            Named<TextBox>(box).Text = "";
        }
        log.Document.Blocks.Clear();
        Named<TextBlock>("ProgressText").Text = "";

        // ---- after a run that ended well, the output box moves on to the next name not in use
        MethodInfo moveOn = panelType.GetMethod("MoveOutputOn", Members);
        string boxWas = outputBox.Text;
        string namesFolder = Path.Combine(Path.GetTempPath(), "era5_window_names_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(namesFolder);
        try
        {
            string In(string name) => Path.Combine(namesFolder, name);
            void Touch(string name) => File.WriteAllText(In(name), "");
            string Move(string written) => (string)moveOn.Invoke(panel, new object[] { written });
            Check("the build has the step that moves the output name on (if not: build again)", moveOn != null);
            Touch("rain.nc");
            outputBox.Text = In("rain.nc");
            string moved = moveOn == null ? null : Move(In("rain.nc"));
            Check("a run that ended well wrote rain.nc: the box now holds rain_2.nc, a name not in use",
                moved == In("rain_2.nc") && outputBox.Text == In("rain_2.nc") && !File.Exists(In("rain_2.nc")), outputBox.Text);
            Touch("rain_2.nc");
            Touch("rain_3_waves.nc");
            moved = moveOn == null ? null : Move(In("rain_2.nc"));
            Check("... the next run wrote rain_2.nc: the box goes on with the same series, past a name whose file of the ocean "
                + "waves exists", moved == In("rain_4.nc") && outputBox.Text == In("rain_4.nc"), outputBox.Text);
            outputBox.Text = In("other.nc");
            Check("a name the user typed while the run was going is left alone",
                moveOn != null && Move(In("rain_4.nc")) == null && outputBox.Text == In("other.nc"), outputBox.Text);
            Touch("maine_2025.nc");
            outputBox.Text = In("maine_2025.nc");
            moved = moveOn == null ? null : Move(In("maine_2025.nc"));
            Check("a name of the user's own starts a series of its own, and a number that was in the name stays in it",
                moved == In("maine_2025_2.nc") && outputBox.Text == In("maine_2025_2.nc"), outputBox.Text);
            Check("... and the tip of the box says that the name moves on",
                ((string)outputBox.ToolTip).Contains("After a run that ends well, the name here moves on to the next one not in use"));
        }
        finally
        {
            outputBox.Text = boxWas;
            try { Directory.Delete(namesFolder, true); } catch (Exception) { }
        }

        // ---- the account tab's own words
        tabs.SelectedIndex = 3;
        Layout(host, 938, 620);
        string accountText = AllText((DependencyObject)((TabItem)tabs.Items[3]).Content);
        Check("the account tab says the tool never accepts a licence, and where the key goes",
            accountText.Contains("This tool never accepts a licence for you") && accountText.Contains("It is sent nowhere else")
            && accountText.Contains("No key is saved on this computer."));
        var keyNote = (TextBlock)panel.FindName("KeyNote");
        Check("... and at the box for the key itself: no key is saved yet, and what to do",
            keyNote != null && keyNote.Text == "No key is saved on this computer yet. Paste your key in the box, then click "
                + "Check and save." && FarCorner(keyNote, host).Y <= FarCorner(Named<PasswordBox>("KeyBox"), host).Y - 24
                && keyNote.ActualHeight > 0 && keyNote.ActualHeight < 20,
            keyNote == null ? "the build has no such line: build again" : keyNote.Text);
        Check("... with one line and one button for each of the four products",
            Named<StackPanel>("LicencePanel").Children.Count == 4 && accountText.Contains("ERA5, values by the hour")
            && accountText.Contains("ERA5-Land, monthly means") && accountText.Contains("not checked since this window opened"));
        string self = Named<TextBox>("SelfHelpBox").Text;
        Check("... and how to store the key without this window, with the entry's exact name",
            self.Contains("JennessWildlifeTools.Copernicus") && self.Contains("cmdkey /generic:JennessWildlifeTools.Copernicus /user:token /pass")
            && self.Contains("ECMWF_DATASTORES_KEY"));

        // ---- a second panel, as on a computer where a key is saved (a stand-in: nothing is read or asked)
        reader.SetValue(null, (Func<(int, string)>)(() => (1, StandInKey)));
        var withKey = (FrameworkElement)Activator.CreateInstance(panelType);
        var host2 = new Border { Background = Brushes.White, Child = withKey };
        Layout(host2, 938, 620);
        var line2 = (TextBlock)withKey.FindName("AccountLine");
        string said2 = new System.Windows.Documents.TextRange(line2.ContentStart, line2.ContentEnd).Text;
        Check("with a key saved the panel says so, says it is not yet checked, and shows the key nowhere",
            said2.Contains("a key is saved") && !AllText(withKey).Contains(StandInKey)
            && ((PasswordBox)withKey.FindName("KeyBox")).Password.Length == 0, said2.Trim());
        Check("... and the button that removes it can be used", ((Button)withKey.FindName("RemoveKeyButton")).IsEnabled
            && !Named<Button>("RemoveKeyButton").IsEnabled);
        var keyNote2 = (TextBlock)withKey.FindName("KeyNote");
        ((TabControl)withKey.FindName("Tabs")).SelectedIndex = 3;
        Layout(host2, 938, 620);
        Check("... at the box for the key, which is empty, a line says that a key IS saved, where, and why the box is empty",
            keyNote2 != null && keyNote2.Text == "A key is already saved, in Windows Credential Manager. The box stays empty on "
                + "purpose: paste a key only to replace the saved one." && !keyNote2.Text.Contains(StandInKey)
            && ((string)((PasswordBox)withKey.FindName("KeyBox")).ToolTip).Contains("never put back in this box"),
            keyNote2 == null ? "the build has no such line: build again" : keyNote2.Text);
        var scrollFour = ((TabItem)((TabControl)withKey.FindName("Tabs")).Items[3]).Content as ScrollViewer;
        Check("... the line is beside the heading and takes one line, so the tab is no taller for it",
            keyNote2 != null && keyNote2.ActualHeight > 0 && keyNote2.ActualHeight < 20 && scrollFour != null,
            keyNote2 == null || scrollFour == null ? "" : string.Format("line {0:0} high; with a key saved the tab's content is {1:0} "
                + "high in {2:0}", keyNote2.ActualHeight, scrollFour.ExtentHeight, scrollFour.ViewportHeight));
        Console.WriteLine("NOTE with a key saved (938 by 620), tab 4: content {0:0} high in {1:0}{2}", scrollFour?.ExtentHeight,
            scrollFour?.ViewportHeight, scrollFour != null && scrollFour.ScrollableHeight >= 1 ? " (it scrolls)" : "");
        reader.SetValue(null, (Func<(int, string)>)(() => (2, StandInKey)));
        var withVariable = (FrameworkElement)Activator.CreateInstance(panelType);
        Layout(new Border { Background = Brushes.White, Child = withVariable }, 938, 620);
        var keyNote3 = (TextBlock)withVariable.FindName("KeyNote");
        Check("... and where the key is in the environment variable, the line names the variable",
            keyNote3 != null && keyNote3.Text == "The tool uses the key in the environment variable ECMWF_DATASTORES_KEY. A key "
                + "saved here would be used in its place." && !keyNote3.Text.Contains(StandInKey)
            && ((PasswordBox)withVariable.FindName("KeyBox")).Password.Length == 0
            && !((Button)withVariable.FindName("RemoveKeyButton")).IsEnabled,
            keyNote3 == null ? "the build has no such line: build again" : keyNote3.Text);
        reader.SetValue(null, (Func<(int, string)>)(() => (1, StandInKey)));

        // ---- a typed rectangle may lie across the 180th meridian (25 December 2026)
        MethodInfo rectangle = panelType.GetMethod("RectangleProblem", Any);
        if (rectangle == null)
        {
            Check("a typed rectangle: the rule can be asked", false, "the build has no RectangleProblem: build again");
        }
        else
        {
            string Wrong(double w, double s, double e, double n) => (string)rectangle.Invoke(null, new object[] { w, s, e, n });
            Check("a typed rectangle between -180 and 180 is taken, as before", Wrong(-112.5, 35, -111, 36.5) == null);
            Check("a typed rectangle across the 180th meridian is taken: 170 to 190, -190 to -170, and one wider than "
                + "half the globe (100 to 300)", Wrong(170, -20, 190, -10) == null && Wrong(-190, -20, -170, -10) == null
                && Wrong(100, 10, 300, 20) == null && Wrong(-180, -90, 180, 90) == null);
            Check("a typed rectangle that cannot be is refused, and told how one across the meridian is typed",
                new[] { Wrong(10, 0, 5, 1), Wrong(170, 0, -170, 1), Wrong(-200, 0, 170, 1), Wrong(0, 0, 361, 1),
                        Wrong(0, 5, 10, 1), Wrong(0, 0, 10, 91) }
                    .All(p => p != null && p.Contains("west 170 and east 190") && p.Contains("tab 1")));
        }
        Check("the east box says how a rectangle across the 180th meridian is typed",
            ((Named<TextBox>("EastBox").ToolTip as string) ?? "").Contains("east edge past 180"),
            Named<TextBox>("EastBox").ToolTip as string);

        // ---- the question before files are replaced
        MethodInfo replace = panelType.GetMethod("ReplaceQuestion", Any);
        string there = Path.Combine(Path.GetTempPath(), "era5_window_replace_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(there);
        try
        {
            string main = Path.Combine(there, "out.nc"), second = Path.Combine(there, "out_waves.nc");
            string Question(string a, string b) => (string)replace.Invoke(null, new object[] { a, b });
            Check("no file of the run exists: nothing is asked", Question(main, second) == null && Question(main, null) == null);
            File.WriteAllText(second, "x");
            string q = Question(main, second) ?? "";
            Check("only the ocean waves' file exists: the question names it, and says it is replaced when the run ends well",
                q.Contains(second) && !q.Contains("ArcGIS removes it") && q.Contains("It is replaced when the run ends well")
                && q.Contains("leaves it as it is") && q.EndsWith("Replace it?", StringComparison.Ordinal), q);
            Check("... and is not asked about where the run writes no second file", Question(main, null) == null);
            File.WriteAllText(main, "x");
            q = Question(main, second) ?? "";
            // (25 December 2026: the tool replaces the file only when the new one is complete; ArcGIS no longer
            // removes it when the run starts)
            Check("both exist: both are named, each with what happens to it",
                q.Contains(main) && q.Contains(second) && q.Contains("It is replaced when the new file is complete")
                && !q.Contains("ArcGIS removes it") && !q.Contains("the file is gone")
                && q.Contains("The file of the ocean waves exists too") && q.EndsWith("Replace them?", StringComparison.Ordinal), q);
            q = Question(main, null) ?? "";
            Check("only the output file exists: it is replaced when the new file is complete, and a run that fails "
                + "leaves it", q.Contains(main) && q.Contains("It is replaced when the new file is complete")
                && q.Contains("leaves it as it is") && q.Contains("Layers of the project that show it")
                && !q.Contains("waves") && q.EndsWith("Replace it?", StringComparison.Ordinal), q);
        }
        finally
        {
            try { Directory.Delete(there, true); } catch (Exception) { }
        }

        // ---- a typed rectangle goes to the tool with its coordinate system (27 December 2026: bare numbers were
        // reported as 3 by 3 cells in a map with a projected coordinate system)
        Type actions = asm.GetType("WildlifeTools.OnlineData.Era5.Era5Actions", true);
        MethodInfo boxArgument = actions.GetMethod("BoxArgument", Any);
        string boxText = (string)boxArgument.Invoke(null, new object[] { -100.0, 10.0, 100.0, 60.0 });
        Check("a typed rectangle is passed as its four numbers and then WGS 84, never as bare numbers",
            boxText.StartsWith("-100 10 100 60 GEOGCS[\"GCS_WGS_1984\",", StringComparison.Ordinal)
            && boxText.EndsWith("UNIT[\"Degree\",0.0174532925199433]]", StringComparison.Ordinal), boxText);
        var before = Thread.CurrentThread.CurrentCulture;
        string past;
        try
        {
            Thread.CurrentThread.CurrentCulture = new System.Globalization.CultureInfo("de-DE");
            past = (string)boxArgument.Invoke(null, new object[] { 170.0, 50.5, 190.25, 60.0 });
        }
        finally
        {
            Thread.CurrentThread.CurrentCulture = before;
        }
        Check("... past 180 as typed, with a period for the decimals in any language of Windows",
            past.StartsWith("170 50.5 190.25 60 GEOGCS[", StringComparison.Ordinal), past);

        // ---- the question the other Online Data windows ask before a run replaces datasets (27 December 2026)
        Type replaceAll = asm.GetType("WildlifeTools.OnlineData.OnlineReplace", true);
        MethodInfo existing = replaceAll.GetMethod("Existing", Any);
        MethodInfo ask = replaceAll.GetMethod("Question", Any);
        MethodInfo onDiskOf = replaceAll.GetMethod("OnDisk", Any);
        var opened = new List<string>();
        Func<string, IEnumerable<string>> namesIn = g =>
        {
            opened.Add(g);
            return g.EndsWith("locked.gdb", StringComparison.OrdinalIgnoreCase) ? null : new[] { "Stations", "values" };
        };
        Func<string, bool> onDisk = p => p.EndsWith(@"\old.dbf", StringComparison.OrdinalIgnoreCase);
        var found = (List<string>)existing.Invoke(null, new object[]
        {
            new[]
            {
                @"D:\a\Data.gdb\stations", "\"D:/a/Data.gdb/VALUES/\"", @"D:\a\Data.gdb\new_one", @"D:\a\Data.gdb\stations", "", null,
                @"memory\stations", @"D:\a\old.dbf", @"D:\a\new.dbf", @"D:\a\Data.gdb", @"D:\a\locked.gdb\stations",
                @"D:\a\My.gdb_exports\old.dbf", @"D:\a\Data.gdb\group\Values",
            },
            namesIn, onDisk,
        });
        Check("of a run's outputs, those that exist: in a geodatabase by name, in any case and inside a feature dataset; "
            + "in a folder by its file; each once and in order; nothing for the memory workspace, a geodatabase itself, "
            + "a geodatabase that cannot be read, or an empty box",
            found.SequenceEqual(new[]
            {
                @"D:\a\Data.gdb\stations", @"D:\a\Data.gdb\VALUES", @"D:\a\old.dbf", @"D:\a\My.gdb_exports\old.dbf",
                @"D:\a\Data.gdb\group\Values",
            }) && opened.Count(g => g == @"D:\a\Data.gdb") == 1, string.Join(" | ", found));
        string Ask(params string[] outs) => (string)ask.Invoke(null, new object[] { outs.ToList() });
        string one = Ask(@"D:\a\Data.gdb\stations") ?? "", two = Ask(@"D:\a\Data.gdb\stations", @"D:\a\old.dbf") ?? "";
        Check("none exists: nothing is asked", Ask() == null);
        Check("one exists: it is named, with what ArcGIS does to it and how to keep it",
            one.StartsWith("This dataset exists:", StringComparison.Ordinal) && one.Contains(@"D:\a\Data.gdb\stations")
            && one.Contains("ArcGIS removes it when the run starts") && one.Contains("leaves nothing in its place")
            && one.Contains("answer No and give another name") && one.EndsWith("Replace it?", StringComparison.Ordinal), one);
        Check("two exist: both are named",
            two.StartsWith("These datasets exist:", StringComparison.Ordinal) && two.Contains(@"D:\a\Data.gdb\stations")
            && two.Contains(@"D:\a\old.dbf") && two.Contains("ArcGIS removes them") && two.EndsWith("Replace them?", StringComparison.Ordinal), two);
        string tables = Path.Combine(Path.GetTempPath(), "online_replace_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tables);
        try
        {
            File.WriteAllText(Path.Combine(tables, "values.dbf"), "x");
            File.WriteAllText(Path.Combine(tables, "stations.shp"), "x");
            bool There(string name) => (bool)onDiskOf.Invoke(null, new object[] { Path.Combine(tables, name) });
            Check("in a folder: a table or shapefile typed without its extension is found by the file the tool would make",
                There("values.dbf") && There("values") && There("stations") && !There("values.csv") && !There("other")
                && (bool)onDiskOf.Invoke(null, new object[] { tables }));
        }
        finally
        {
            try { Directory.Delete(tables, true); } catch (Exception) { }
        }

        // ---- GBIF: the note under the names found says which are older names, before one is added
        Type gbifPanel = asm.GetType("WildlifeTools.OnlineData.Gbif.GbifPanel", true);
        Type taxonType = asm.GetType("WildlifeTools.OnlineData.Gbif.GbifTaxon", true);
        MethodInfo olderNote = gbifPanel.GetMethod("OlderNamesNote", Any);
        string Older(params string[] statuses)
        {
            var list = (System.Collections.IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(taxonType));
            foreach (string s in statuses)
            {
                object t = Activator.CreateInstance(taxonType);
                taxonType.GetField("Status", Any).SetValue(t, s);
                list.Add(t);
            }
            return (string)olderNote.Invoke(null, new object[] { list });
        }
        Check("GBIF names found: no word when none is an older name",
            Older() == "" && Older("ACCEPTED", null, "DOUBTFUL") == "");
        Check("... all of them older names, or some: said, with what Add does",
            Older("SYNONYM", "HETEROTYPIC_SYNONYM", "MISAPPLIED").StartsWith("All of these are older names (synonyms) in GBIF. Add one,", StringComparison.Ordinal)
            && Older("SYNONYM").StartsWith("This is an older name (a synonym) in GBIF.", StringComparison.Ordinal)
            && Older("ACCEPTED", "SYNONYM").StartsWith("1 of these is an older name (a synonym) in GBIF.", StringComparison.Ordinal)
            && Older("ACCEPTED", "SYNONYM", "synonym").StartsWith("2 of these are older names (synonyms) in GBIF.", StringComparison.Ordinal)
            && Older("SYNONYM").EndsWith("its records include those filed under the older name.", StringComparison.Ordinal),
            Older("ACCEPTED", "SYNONYM", "synonym"));

        // ---- iNaturalist: the window's limit is the engine's
        Type inatPanel = asm.GetType("WildlifeTools.OnlineData.INaturalist.INatPanel", true);
        long most = (long)inatPanel.GetField("MaxObservations", Any).GetRawConstantValue();
        string engine = File.ReadAllText(Path.Combine(repo, "WildlifeTools", "Toolboxes", "inaturalist_observations.py"));
        Check("iNaturalist: the window stops at 1,900,000 observations, the number the engine holds",
            most == 1900000 && engine.Contains("\nMAX_OBSERVATIONS = 1900000\n"), most.ToString());

        // ---- the output file's name
        MethodInfo problemOf = panelType.GetMethod("OutputProblem", Any);
        string Why(string path, out string made)
        {
            object[] args = { path };
            string why = (string)problemOf.Invoke(null, args);
            made = (string)args[0];
            return why;
        }
        string folder = Path.Combine(Path.GetTempPath(), "era5_window_out_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(folder, "My.gdb_exports"));
        Directory.CreateDirectory(Path.Combine(folder, "data.gdb"));
        try
        {
            string w1 = Why(Path.Combine(folder, "wind"), out string p1);
            string w2 = Why(Path.Combine(folder, "wind.NC").Replace('\\', '/'), out string p2);
            Check("an output name without an extension gets .nc; .nc in any case and with either slash is taken",
                w1 == null && p1.EndsWith(@"\wind.nc", StringComparison.Ordinal) && w2 == null && p2.EndsWith(@"\wind.NC", StringComparison.Ordinal), w1 + " | " + w2);
            Check("another extension is refused", (Why(Path.Combine(folder, "wind.tif"), out _) ?? "").Contains(".nc"));
            Check("a file inside a geodatabase is refused, in any case of its extension",
                (Why(Path.Combine(folder, "data.gdb", "wind.nc"), out _) ?? "").Contains("geodatabase")
                && (Why(Path.Combine(folder, "DATA.GDB", "wind.nc"), out _) ?? "").Contains("geodatabase"));
            Check("a folder that only has .gdb in its name is a folder", Why(Path.Combine(folder, "My.gdb_exports", "wind.nc"), out _) == null);
            Check("a folder that does not exist, and a name without a folder, are said",
                (Why(Path.Combine(folder, "nowhere", "wind.nc"), out _) ?? "").Contains("does not exist")
                && (Why("wind.nc", out _) ?? "").Contains("whole path"));
        }
        finally
        {
            try { Directory.Delete(folder, true); } catch (Exception) { }
        }
    }

    private static int Run()
    {
        // first of all: the key is a stand-in, and the service is nowhere
        CopernicusAccount.KeyReader = () => (CopernicusAccount.KeyNowhere, null);
        CopernicusAccount.Api = "http://127.0.0.1:9/api";
        string repo = Repo();
        if (repo == null)
        {
            Console.WriteLine("The repository was not found above " + AppContext.BaseDirectory);
            return 1;
        }
        AccountChecks();
        CatalogChecks(repo);
        PanelChecks(repo);
        Console.WriteLine();
        Console.WriteLine("Era5WindowTest: " + _passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }
}
