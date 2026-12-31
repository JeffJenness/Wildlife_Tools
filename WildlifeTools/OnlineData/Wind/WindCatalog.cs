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
using System.Text;
using System.Text.Json;

namespace WildlifeTools.OnlineData.Wind
{
    /// <summary>One variable of the output file, as a source and a time
    /// step give it.</summary>
    internal sealed class WindVariable
    {
        public string Code = "", Label = "", Units = "", Note = "";
    }

    /// <summary>A link of a source: a page of its provider.</summary>
    internal sealed class WindLink
    {
        public string Label = "", Url = "";
    }

    /// <summary>One source of the wind, with what the engine says of it.</summary>
    internal sealed class WindSource
    {
        public string Key = "", Name = "", Label = "", Provider = "";
        public bool Historic;
        public DateTime FirstDay;
        public DateTime? LastDay;                       // null: the source goes on
        public List<string> TimeSteps = new List<string>();
        public string Coverage = "", Cells = "", Period = "", Kind = "", Direction = "", Steadiness = "", Days = "",
            Asked = "", Citation = "", Terms = "";

        /// <summary>The limit on the requests of one run that this source
        /// opens with: gridMET's and NOAA's servers 120, NASA POWER's data
        /// store 2,500 (Jeff, 30 December 2026).</summary>
        public int MaxRequests;
        public List<WindLink> Links = new List<WindLink>();
        private readonly Dictionary<string, List<WindVariable>> _variables =
            new Dictionary<string, List<WindVariable>>(StringComparer.Ordinal);
        private readonly Dictionary<string, string> _timeNotes = new Dictionary<string, string>(StringComparer.Ordinal);
        private readonly Dictionary<string, string> _notOffered = new Dictionary<string, string>(StringComparer.Ordinal);

        internal void SetVariables(string timeStep, List<WindVariable> variables) => _variables[timeStep] = variables;

        internal void SetTimeNote(string timeStep, string note) => _timeNotes[timeStep] = note;

        internal void SetNotOffered(string timeStep, string why) => _notOffered[timeStep] = why;

        /// <summary>True where the source has the time step.</summary>
        internal bool Has(string timeStep) => timeStep != null && TimeSteps.Contains(timeStep);

        /// <summary>Why the source does not have a time step, in the
        /// engine's words; null where it has it.</summary>
        internal string WhyNot(string timeStep) => Has(timeStep) ? null
            : timeStep != null && _notOffered.TryGetValue(timeStep, out string why) && why.Length > 0 ? why
            : Name + " has no such time step.";

        /// <summary>The variables a file of this source and time step holds.</summary>
        internal List<WindVariable> Variables(string timeStep) =>
            timeStep != null && _variables.TryGetValue(timeStep, out List<WindVariable> v) ? v : new List<WindVariable>();

        /// <summary>What a time step of such a file is.</summary>
        internal string TimeNote(string timeStep) =>
            timeStep != null && _timeNotes.TryGetValue(timeStep, out string note) ? note : "";

        /// <summary>The last day a request may name: the source's own last
        /// day, or today for a source that goes on.</summary>
        internal DateTime LastAllowed(DateTime today) => LastDay ?? today;
    }

    /// <summary>
    /// What Gridded Wind Data offers: the sources with what each one is,
    /// the time steps, and the limits. Read from
    /// gridded_wind_sources.json, which the Python engine writes
    /// (gridded_wind.write_catalog), so the window says of a source what
    /// the engine says and nothing else. No ArcGIS types.
    /// </summary>
    internal sealed class WindCatalog
    {
        internal const string FileName = "gridded_wind_sources.json";

        public List<WindSource> Sources = new List<WindSource>();
        public List<string> TimeSteps = new List<string>();
        public string DefaultSource = "", DefaultTimeStep = "";
        public double DefaultMaxGb = 2.0;
        public int DefaultMaxRequests = 120;

        /// <summary>The limit on the requests of one run cannot be set higher than this.</summary>
        public int MostRequests = 2500;

        /// <summary>The window asks before it starts a run of more requests
        /// than this of a provider's server. Of NASA POWER's data store
        /// the engine says whether to ask (WindPlan.AskFirst): it goes by
        /// the size of the download and the time.</summary>
        public int AskAboveRequests = 30;

        /// <summary>The source of a choice's text, or null.</summary>
        internal WindSource Source(string label) => Sources.FirstOrDefault(s => s.Label == label);

        internal static WindCatalog Load(string path) => Parse(File.ReadAllText(path, Encoding.UTF8));

        internal static WindCatalog Parse(string json)
        {
            var c = new WindCatalog();
            using (JsonDocument doc = JsonDocument.Parse(json))
            {
                JsonElement root = doc.RootElement;
                c.DefaultSource = Text(root, "default_source");
                c.DefaultTimeStep = Text(root, "default_time_step");
                c.DefaultMaxGb = Number(root, "default_max_gb", c.DefaultMaxGb);
                c.DefaultMaxRequests = (int)Number(root, "default_max_requests", c.DefaultMaxRequests);
                c.MostRequests = (int)Number(root, "most_requests", c.MostRequests);
                c.AskAboveRequests = (int)Number(root, "ask_above_requests", c.AskAboveRequests);
                foreach (JsonElement s in Items(root, "time_steps"))
                {
                    c.TimeSteps.Add(s.GetString());
                }
                // the labels and units of the variables are the same for every source
                var labels = new Dictionary<string, WindVariable>(StringComparer.Ordinal);
                foreach (JsonElement v in Items(root, "variables"))
                {
                    labels[Text(v, "code")] = new WindVariable { Code = Text(v, "code"), Label = Text(v, "label"), Units = Text(v, "units") };
                }
                foreach (JsonElement s in Items(root, "sources"))
                {
                    var src = new WindSource
                    {
                        Key = Text(s, "key"),
                        Name = Text(s, "name"),
                        Label = Text(s, "label"),
                        Provider = Text(s, "provider"),
                        Historic = s.TryGetProperty("historic", out JsonElement h) && h.ValueKind == JsonValueKind.True,
                        Coverage = Text(s, "coverage"),
                        Cells = Text(s, "cells"),
                        Period = Text(s, "period"),
                        Kind = Text(s, "kind"),
                        Direction = Text(s, "direction"),
                        Steadiness = Text(s, "steadiness"),
                        Days = Text(s, "days"),
                        Asked = Text(s, "asked"),
                        Citation = Text(s, "citation"),
                        Terms = Text(s, "terms"),
                        MaxRequests = (int)Number(s, "max_requests", c.DefaultMaxRequests),
                    };
                    DateTime.TryParseExact(Text(s, "first_day"), "yyyy-MM-dd", CultureInfo.InvariantCulture,
                        DateTimeStyles.None, out src.FirstDay);
                    if (DateTime.TryParseExact(Text(s, "last_day"), "yyyy-MM-dd", CultureInfo.InvariantCulture,
                        DateTimeStyles.None, out DateTime last))
                    {
                        src.LastDay = last;
                    }
                    foreach (JsonElement t in Items(s, "time_steps"))
                    {
                        src.TimeSteps.Add(t.GetString());
                    }
                    foreach (JsonElement l in Items(s, "links"))
                    {
                        src.Links.Add(new WindLink { Label = Text(l, "label"), Url = Text(l, "url") });
                    }
                    foreach (string step in src.TimeSteps)
                    {
                        var list = new List<WindVariable>();
                        JsonElement notes = Child(Child(s, "variable_notes"), step);
                        foreach (JsonElement code in Items(Child(s, "variables"), step))
                        {
                            string name = code.GetString() ?? "";
                            labels.TryGetValue(name, out WindVariable known);
                            list.Add(new WindVariable
                            {
                                Code = name,
                                Label = known?.Label ?? name,
                                Units = known?.Units ?? "",
                                Note = Text(notes, name),
                            });
                        }
                        src.SetVariables(step, list);
                        src.SetTimeNote(step, Text(Child(s, "time_notes"), step));
                    }
                    JsonElement not = Child(s, "not_offered");
                    if (not.ValueKind == JsonValueKind.Object)
                    {
                        foreach (JsonProperty p in not.EnumerateObject())
                        {
                            if (p.Value.ValueKind == JsonValueKind.String)
                            {
                                src.SetNotOffered(p.Name, p.Value.GetString());
                            }
                        }
                    }
                    c.Sources.Add(src);
                }
            }
            if (c.Sources.Count == 0 || c.TimeSteps.Count == 0 || c.Sources.Any(s => s.Label.Length == 0 || s.TimeSteps.Count == 0))
            {
                throw new InvalidDataException("The list of what Gridded Wind Data offers (" + FileName + ") is empty.");
            }
            if (c.Source(c.DefaultSource) == null)
            {
                c.DefaultSource = c.Sources[0].Label;
            }
            if (!c.TimeSteps.Contains(c.DefaultTimeStep))
            {
                c.DefaultTimeStep = c.TimeSteps[0];
            }
            return c;
        }

        private static JsonElement Child(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) ? v : default;

        private static string Text(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.String
                ? v.GetString() : "";

        private static double Number(JsonElement of, string name, double otherwise) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.Number
                ? v.GetDouble() : otherwise;

        private static IEnumerable<JsonElement> Items(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.Array
                ? v.EnumerateArray().ToList() : new List<JsonElement>();
    }

    /// <summary>
    /// The names of output files that follow one another, so that a run
    /// does not replace the file of the run before it: name.nc, then
    /// name_2.nc, name_3.nc and so on (as the ERA5 Climate Data window
    /// does; Jeff, 5 December 2026). No ArcGIS types.
    /// </summary>
    internal static class WindOutputNames
    {
        /// <summary>Number n of the series that begins with a first name:
        /// the first name itself for 1, else its name with _n added.</summary>
        internal static string Numbered(string first, int n) => n <= 1 ? first
            : Path.Combine(Path.GetDirectoryName(first) ?? "", Path.GetFileNameWithoutExtension(first) + "_"
                + n.ToString(CultureInfo.InvariantCulture) + Path.GetExtension(first));

        /// <summary>The first name of the series, after the number
        /// <paramref name="after"/>, that is not in use. Numbers only go
        /// up, so a later file never takes a lower number than an earlier
        /// one. Null when there is none, or the first name cannot be read.</summary>
        internal static string NextFree(string first, int after, Func<string, bool> exists, out int number)
        {
            number = after;
            try
            {
                if (string.IsNullOrWhiteSpace(first) || string.IsNullOrEmpty(Path.GetFileName(first)))
                {
                    return null;
                }
                int start = Math.Max(1, after + 1);
                for (int n = start; n < start + 10000; n++)
                {
                    string candidate = Numbered(first, n);
                    if (!exists(candidate))
                    {
                        number = n;
                        return candidate;
                    }
                }
            }
            catch (Exception)
            {
            }
            return null;
        }
    }

    /// <summary>
    /// What a run did, or would do: the line of JSON the geoprocessing tool
    /// gives back in its derived output run_summary. No ArcGIS types.
    /// </summary>
    internal sealed class WindPlan
    {
        public bool PlannedOnly;
        public string SourceName = "", TimeStep = "", First = "", Last = "";
        public int Periods, Requests, Cols, Rows, Missing;
        public long BytesBeforeCompression;

        /// <summary>True where a run may make fewer requests than the
        /// count: which of NASA POWER's newest days are in which of its
        /// two sets of data is known only when its store is asked.</summary>
        public bool AtMost;

        /// <summary>The bytes a run downloads, where the tool says them:
        /// an object of NASA POWER's data store holds many years of a
        /// block of cells, far more than a run writes. Else 0.</summary>
        public long DownloadBytes;

        /// <summary>Whether the window asks before it starts the run, as
        /// the tool says it (gridded_wind.asks_first); null where the tool
        /// did not say.</summary>
        public bool? AskFirst;

        /// <summary>The tool's own words on how the requests go ("four at
        /// a time"), whom they go to ("NASA POWER's data store") and what
        /// would make them fewer; empty where it did not say.</summary>
        public string Pace = "", AskedOf = "", Fewer = "";

        /// <summary>The tool's own words on why a run downloads much more
        /// than its file holds; empty where it does not.</summary>
        public string DownloadWhy = "";

        /// <summary>A plain guess at how long the requests of the run take,
        /// all together; 0 when the tool did not say.</summary>
        public double ExpectedSeconds;

        /// <summary>Null when the text is not such a line.</summary>
        internal static WindPlan Parse(string json)
        {
            if (string.IsNullOrWhiteSpace(json))
            {
                return null;
            }
            try
            {
                using (JsonDocument doc = JsonDocument.Parse(json))
                {
                    JsonElement r = doc.RootElement;
                    if (r.ValueKind != JsonValueKind.Object || !r.TryGetProperty("periods", out JsonElement _))
                    {
                        return null;
                    }
                    return new WindPlan
                    {
                        PlannedOnly = r.TryGetProperty("planned_only", out JsonElement p) && p.ValueKind == JsonValueKind.True,
                        SourceName = Word(r, "source_name"),
                        TimeStep = Word(r, "time_step"),
                        First = Word(r, "first"),
                        Last = Word(r, "last"),
                        Periods = (int)Number(r, "periods"),
                        Requests = (int)Number(r, "requests"),
                        Cols = (int)Number(r, "cols"),
                        Rows = (int)Number(r, "rows"),
                        Missing = (int)Number(r, "missing"),
                        BytesBeforeCompression = (long)Number(r, "bytes_before_compression"),
                        ExpectedSeconds = Number(r, "expected_seconds"),
                        AtMost = r.TryGetProperty("requests_at_most", out JsonElement m) && m.ValueKind == JsonValueKind.True,
                        DownloadBytes = (long)Number(r, "download_bytes"),
                        Pace = Word(r, "pace"),
                        AskedOf = Word(r, "asked_of"),
                        Fewer = Word(r, "fewer"),
                        DownloadWhy = Word(r, "download_why"),
                        AskFirst = r.TryGetProperty("ask_first", out JsonElement a)
                            && (a.ValueKind == JsonValueKind.True || a.ValueKind == JsonValueKind.False)
                            ? a.ValueKind == JsonValueKind.True : (bool?)null,
                    };
                }
            }
            catch (Exception)
            {
                return null;
            }
        }

        private static string Word(JsonElement of, string name) =>
            of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.String ? v.GetString() : "";

        private static double Number(JsonElement of, string name) =>
            of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : 0;

        internal static string Size(long n) =>
            n < 1024 ? n.ToString("N0", CultureInfo.CurrentCulture) + " bytes"
            : n < 1024 * 1024 ? (n / 1024.0).ToString("0", CultureInfo.CurrentCulture) + " KB"
            : n < 1024L * 1024 * 1024 ? (n / 1048576.0).ToString("0.0", CultureInfo.CurrentCulture) + " MB"
            : (n / 1073741824.0).ToString("0.00", CultureInfo.CurrentCulture) + " GB";

        /// <summary>A length of time in round words.</summary>
        internal static string TimeWords(double seconds)
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            if (seconds < 45)
            {
                return "less than a minute";
            }
            double minutes = seconds / 60.0;
            if (minutes < 1.5)
            {
                return "about a minute";
            }
            if (minutes < 90)
            {
                return "about " + Math.Round(minutes, MidpointRounding.ToEven).ToString("0", c) + " minutes";
            }
            return "about " + (minutes / 60.0).ToString("0.0", c) + " hours";
        }

        private string Provider => SourceName.Length > 0 ? SourceName : "the provider";

        /// <summary>Whom the run asks: a provider's server, or NASA
        /// POWER's data store.</summary>
        private string Whom => AskedOf.Length > 0 ? AskedOf : "the server of " + Provider;

        /// <summary>True where the requests go out one after another, as
        /// they do to a provider's service.</summary>
        private bool OneAtATime => Pace.Length == 0 || Pace == "one request at a time";

        /// <summary>True where the download is said in a sentence of its
        /// own, with the reason it is much more than the file holds: "825 KB"
        /// for the file beside "62.1 MB to download" read as a contradiction
        /// (Jeff, 29 December 2026).</summary>
        private bool DownloadApart => DownloadBytes > 0 && DownloadWhy.Length > 0;

        private string Download => DownloadBytes > 0 && !DownloadApart ? ", and about " + Size(DownloadBytes) + " to download" : "";

        private string DownloadSentence => DownloadApart
            ? "The download is " + (AtMost ? "up to " : "about ") + Size(DownloadBytes)
              + ", much more than the file will hold: " + DownloadWhy
            : "";

        /// <summary>The line beside the button that starts a run: how many
        /// requests the run makes, of whom, and how they go.</summary>
        internal string RequestLine()
        {
            if (Requests <= 0)
            {
                return NotCountedYet;
            }
            string n = Requests.ToString("N0", CultureInfo.CurrentCulture);
            return Requests == 1
                ? "Requests: one. This run asks " + Whom + " once."
                : "Requests: " + (AtMost ? "at the most " : "") + n + ". This run asks " + Whom + " " + (AtMost ? "up to " : "")
                  + n + " times, " + (OneAtATime ? "one request at a time with a short pause after each" : Pace) + " ("
                  + TimeWords(ExpectedSeconds) + " in all, as a rough figure" + Download + ")."
                  + (DownloadApart ? " " + DownloadSentence : "");
        }

        /// <summary>The look at a request, in one sentence for the window.</summary>
        internal string Words()
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            string steps = Periods == 1 ? "one time step (" + First + ")"
                : Periods.ToString("N0", c) + " time steps (" + First + " to " + Last + ")";
            return "As checked: " + steps + " on " + Cols.ToString("N0", c) + " by " + Rows.ToString("N0", c)
                + " cells. The file would hold " + Size(BytesBeforeCompression) + " before compression.";
        }

        internal const string NotCountedYet = "Requests: not counted yet. They are counted when this tab is opened, by Check "
            + "the request, and by Get the data before it asks for anything.";

        /// <summary>Shown while the look that the opening of the tab starts is going.</summary>
        internal const string BeingCounted = "Requests: being counted...";

        /// <summary>Shown where that look could not be made, or was refused.</summary>
        internal static string NotCountedBecause(string problem) =>
            "Requests: not counted, because the request cannot be checked as it stands. " + (problem ?? "").Trim();

        /// <summary>True when the window asks before it starts the run. The
        /// tool says so itself: of a provider's server, a run of more
        /// requests than <paramref name="askAbove"/>; of NASA POWER's data
        /// store, whose requests are many and small, a run that would
        /// download more than 500 MB or take longer than about 10 minutes
        /// (Jeff, 30 December 2026: a run of 153 requests and 2.5 MB was
        /// asked about as if it were a large one). Where the tool did not
        /// say, the count of the requests decides.</summary>
        internal bool AsksFirst(int askAbove) => AskFirst ?? Requests > askAbove;

        /// <summary>True where the question is about a download from a
        /// store of objects, and is led by its size.</summary>
        private bool OfAStore => !OneAtATime && DownloadBytes > 0;

        /// <summary>The question asked before such a run starts.</summary>
        internal string ManyQuestion()
        {
            string n = Requests.ToString("N0", CultureInfo.CurrentCulture);
            string lead = OfAStore
                ? "This run downloads " + (AtMost ? "up to " : "about ") + Size(DownloadBytes) + " from " + Whom + ", in "
                  + (AtMost ? "up to " : "") + n + " requests, " + Pace + " (" + TimeWords(ExpectedSeconds)
                  + " in all, as a rough figure)."
                  + (DownloadApart ? " That is much more than the file will hold: " + DownloadWhy : "")
                : "This run asks " + Whom + " " + (AtMost ? "up to " : "") + n + " times, "
                  + (OneAtATime ? "one request at a time" : Pace) + " (" + TimeWords(ExpectedSeconds)
                  + " in all, as a rough figure" + Download + "). It is a free service that many people share."
                  + (DownloadApart ? Environment.NewLine + Environment.NewLine + DownloadSentence : "");
            return lead + Environment.NewLine + Environment.NewLine
                + (Fewer.Length > 0 ? Fewer
                    : "A shorter span of dates, the monthly time step or a smaller study area would take fewer requests.")
                + " The run can be cancelled at any time, and nothing is then written." + Environment.NewLine
                + Environment.NewLine + "Start it?";
        }
    }
}
