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

namespace WildlifeTools.OnlineData.Era5
{
    /// <summary>One of the two reanalyses: ERA5 or ERA5-Land.</summary>
    internal sealed class Era5Dataset
    {
        public string Name, Comment, HourlyProduct, MonthlyProduct;
        public DateTime FirstDay;
        public double CellDegrees;
    }

    /// <summary>One variable of the output file.</summary>
    internal sealed class Era5Variable
    {
        public string Code, Label, Units, Note;

        /// <summary>The units the values are written in when the common
        /// units are chosen (the same as <see cref="Units"/> where there is
        /// nothing to change).</summary>
        public string CommonUnits = "";

        /// <summary>What a value is in a file of hours, and in a month
        /// taken from Copernicus's own monthly means. Each is empty where
        /// <see cref="Note"/> serves.</summary>
        public string HourlyNote = "", MonthlyProductNote = "";

        public List<string> TimeSteps = new List<string>();

        /// <summary>What a value of the variable is, for a time step.
        /// <paramref name="fromHours"/> says whether the tool works the
        /// step's values out from hourly values (see
        /// <see cref="Era5Element.FromHours"/>).</summary>
        internal string NoteFor(string timeStep, bool fromHours)
        {
            if (timeStep == "Hourly" && HourlyNote.Length > 0)
            {
                return HourlyNote;
            }
            if (timeStep == "Monthly" && !fromHours && MonthlyProductNote.Length > 0)
            {
                return MonthlyProductNote;
            }
            return Note;
        }
    }

    /// <summary>One choice of the window's "What" tab: a group of
    /// variables that are fetched together (the wind at 10 m, ...).</summary>
    internal sealed class Era5Element
    {
        public string Key, Label, Group, Caution;

        /// <summary>Checked when the window opens.</summary>
        public bool Default;

        /// <summary>On cells of its own (the ocean waves): written to a
        /// second file when it is chosen with other things.</summary>
        public bool OwnFile;

        /// <summary>Its values are values of DAYS at the monthly time step
        /// too (the mean of the days' highest and lowest temperature), so
        /// the clock the days run on applies to a month of it.</summary>
        public bool OfDays;

        public List<Era5Variable> Variables = new List<Era5Variable>();
        private readonly Dictionary<string, string> _notOffered = new Dictionary<string, string>(StringComparer.Ordinal);
        private readonly HashSet<string> _fromHours = new HashSet<string>(StringComparer.Ordinal);
        private readonly Dictionary<string, string> _notes = new Dictionary<string, string>(StringComparer.Ordinal);

        private static string Pair(string dataset, string timeStep) => dataset + "|" + timeStep;

        internal void SetNotOffered(string dataset, string timeStep, string why) => _notOffered[Pair(dataset, timeStep)] = why;

        internal void SetFromHours(string dataset, string timeStep) => _fromHours.Add(Pair(dataset, timeStep));

        /// <summary>Why the element is not offered for a dataset and time step, or null when it is.</summary>
        internal string WhyNot(string dataset, string timeStep) =>
            _notOffered.TryGetValue(Pair(dataset, timeStep), out string why) ? why : null;

        /// <summary>True when the tool works the element's values out from
        /// the HOURLY values of the dataset (many values to fetch, and a
        /// day's or month's clock to choose); false when it takes
        /// Copernicus's own monthly values.</summary>
        internal bool FromHours(string dataset, string timeStep) => _fromHours.Contains(Pair(dataset, timeStep));

        internal void SetNote(string dataset, string timeStep, string code, string note) =>
            _notes[Pair(dataset, timeStep) + "|" + code] = note;

        /// <summary>What a value of one of its variables is, for a dataset
        /// and a time step. Where a variable is worked out, or defined,
        /// differently in one dataset, the engine's list says so.</summary>
        internal string NoteFor(Era5Variable v, string dataset, string timeStep) =>
            _notes.TryGetValue(Pair(dataset, timeStep) + "|" + v.Code, out string own) ? own
                : v.NoteFor(timeStep, FromHours(dataset, timeStep));

        /// <summary>The variables it writes at a time step. The variable of
        /// a day and the one of a month can share a name; no two of one
        /// time step do.</summary>
        internal List<Era5Variable> Written(string timeStep) => Variables.Where(v => v.TimeSteps.Contains(timeStep)).ToList();
    }

    /// <summary>
    /// What ERA5 Climate Data offers: the datasets, the time steps and the
    /// variables, read from the file era5_elements.json that the Python
    /// engine writes beside the toolbox (era5_climate.write_catalog). The
    /// window lists what the engine has and nothing else, so a variable
    /// added to the engine needs no change here. No ArcGIS types.
    /// </summary>
    internal sealed class Era5Catalog
    {
        internal const string FileName = "era5_elements.json";

        public List<Era5Dataset> Datasets = new List<Era5Dataset>();
        public List<string> TimeSteps = new List<string>();
        public List<Era5Element> Elements = new List<Era5Element>();
        public string DefaultDataset, DefaultTimeStep;
        public double DefaultMaxGb = 5.0;
        public int DefaultWaitMinutes = 120;

        /// <summary>The choices of units, by the tool's own words for them;
        /// the first is the common units.</summary>
        public List<string> Units = new List<string>();
        public string DefaultUnits = "";

        /// <summary>What is added to the output file's name for the file of
        /// the choices that are on cells of their own.</summary>
        public string WavesSuffix = "_waves";

        /// <summary>An expected wait above this many minutes is asked about
        /// before a run starts.</summary>
        public int LongWaitMinutes = 15;

        /// <summary>The second file of a run that writes the given choices
        /// to the given output file, or null when the run writes one file:
        /// the choices on cells of their own go to a second file only when
        /// they are chosen with others.</summary>
        internal string SecondFile(string outputPath, IEnumerable<Era5Element> chosen)
        {
            List<Era5Element> all = chosen.ToList();
            if (string.IsNullOrWhiteSpace(outputPath) || !all.Any(e => e.OwnFile) || all.All(e => e.OwnFile))
            {
                return null;
            }
            try
            {
                return Path.Combine(Path.GetDirectoryName(outputPath) ?? "",
                    Path.GetFileNameWithoutExtension(outputPath) + WavesSuffix + Path.GetExtension(outputPath));
            }
            catch (Exception)
            {
                return null;
            }
        }

        internal Era5Dataset Dataset(string name) => Datasets.FirstOrDefault(d => d.Name == name);

        /// <summary>The Climate Data Store's products that a run of these
        /// elements asks for: their licences must have been accepted.</summary>
        internal List<string> Products(string dataset, string timeStep, IEnumerable<Era5Element> elements)
        {
            Era5Dataset d = Dataset(dataset);
            var got = new List<string>();
            if (d == null)
            {
                return got;
            }
            foreach (Era5Element e in elements)
            {
                // what is not worked out from hours is taken from Copernicus's monthly means
                string product = e.FromHours(dataset, timeStep) ? d.HourlyProduct : d.MonthlyProduct;
                if (!string.IsNullOrEmpty(product) && !got.Contains(product))
                {
                    got.Add(product);
                }
            }
            return got;
        }

        internal static Era5Catalog Load(string path) => Parse(File.ReadAllText(path, Encoding.UTF8));

        internal static Era5Catalog Parse(string json)
        {
            var c = new Era5Catalog();
            using (JsonDocument doc = JsonDocument.Parse(json))
            {
                JsonElement root = doc.RootElement;
                c.DefaultDataset = Text(root, "default_dataset");
                c.DefaultTimeStep = Text(root, "default_time_step");
                if (root.TryGetProperty("default_max_gb", out JsonElement gb) && gb.ValueKind == JsonValueKind.Number)
                {
                    c.DefaultMaxGb = gb.GetDouble();
                }
                if (root.TryGetProperty("default_wait_minutes", out JsonElement wait) && wait.ValueKind == JsonValueKind.Number)
                {
                    c.DefaultWaitMinutes = wait.GetInt32();
                }
                if (root.TryGetProperty("long_wait_minutes", out JsonElement longWait) && longWait.ValueKind == JsonValueKind.Number)
                {
                    c.LongWaitMinutes = longWait.GetInt32();
                }
                foreach (JsonElement u in Items(root, "units"))
                {
                    c.Units.Add(u.GetString());
                }
                c.DefaultUnits = Text(root, "default_units");
                string suffix = Text(root, "waves_suffix");
                if (suffix.Length > 0)
                {
                    c.WavesSuffix = suffix;
                }
                foreach (JsonElement s in Items(root, "time_steps"))
                {
                    c.TimeSteps.Add(s.GetString());
                }
                foreach (JsonElement d in Items(root, "datasets"))
                {
                    var ds = new Era5Dataset
                    {
                        Name = Text(d, "name"),
                        Comment = Text(d, "comment"),
                        HourlyProduct = Text(d, "hourly_product"),
                        MonthlyProduct = Text(d, "monthly_product"),
                        CellDegrees = d.TryGetProperty("cell_degrees", out JsonElement cell) ? cell.GetDouble() : 0,
                    };
                    DateTime.TryParseExact(Text(d, "first_day"), "yyyy-MM-dd", CultureInfo.InvariantCulture,
                        DateTimeStyles.None, out ds.FirstDay);
                    c.Datasets.Add(ds);
                }
                foreach (JsonElement e in Items(root, "elements"))
                {
                    var el = new Era5Element
                    {
                        Key = Text(e, "key"),
                        Label = Text(e, "label"),
                        Group = Text(e, "group"),
                        Caution = Text(e, "caution"),
                        Default = Flag(e, "default"),
                        OwnFile = Flag(e, "own_file"),
                        OfDays = Flag(e, "of_days"),
                    };
                    foreach (JsonElement v in Items(e, "variables"))
                    {
                        var va = new Era5Variable
                        {
                            Code = Text(v, "code"),
                            Label = Text(v, "label"),
                            Units = Text(v, "units"),
                            CommonUnits = Text(v, "common_units"),
                            Note = Text(v, "note"),
                            HourlyNote = Text(v, "hourly_note"),
                            MonthlyProductNote = Text(v, "monthly_product_note"),
                        };
                        foreach (JsonElement s in Items(v, "time_steps"))
                        {
                            va.TimeSteps.Add(s.GetString());
                        }
                        el.Variables.Add(va);
                    }
                    foreach (JsonElement n in Items(e, "not_offered"))
                    {
                        el.SetNotOffered(Text(n, "dataset"), Text(n, "time_step"), Text(n, "why"));
                    }
                    foreach (JsonElement h in Items(e, "from_hours"))
                    {
                        el.SetFromHours(Text(h, "dataset"), Text(h, "time_step"));
                    }
                    foreach (JsonElement n in Items(e, "notes_where"))
                    {
                        el.SetNote(Text(n, "dataset"), Text(n, "time_step"), Text(n, "code"), Text(n, "note"));
                    }
                    c.Elements.Add(el);
                }
            }
            if (c.Datasets.Count == 0 || c.TimeSteps.Count == 0 || c.Elements.Count == 0)
            {
                throw new InvalidDataException("The list of what ERA5 Climate Data offers (" + FileName + ") is empty.");
            }
            if (string.IsNullOrEmpty(c.DefaultDataset) || c.Dataset(c.DefaultDataset) == null)
            {
                c.DefaultDataset = c.Datasets[0].Name;
            }
            if (string.IsNullOrEmpty(c.DefaultTimeStep) || !c.TimeSteps.Contains(c.DefaultTimeStep))
            {
                c.DefaultTimeStep = c.TimeSteps[0];
            }
            if (c.Units.Count > 0 && !c.Units.Contains(c.DefaultUnits))
            {
                c.DefaultUnits = c.Units[0];
            }
            return c;
        }

        private static bool Flag(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.True;

        private static string Text(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.String
                ? v.GetString() : "";

        private static IEnumerable<JsonElement> Items(JsonElement of, string name) =>
            of.ValueKind == JsonValueKind.Object && of.TryGetProperty(name, out JsonElement v) && v.ValueKind == JsonValueKind.Array
                ? v.EnumerateArray().ToList() : new List<JsonElement>();
    }

    /// <summary>
    /// The names of output files that follow one another, so that a run
    /// does not replace the file of the run before it: name.nc, then
    /// name_2.nc, name_3.nc and so on. (Jeff, 5 December 2026: "have the box
    /// move to the next free name after each run that ends well.") No
    /// ArcGIS types.
    /// </summary>
    internal static class Era5OutputNames
    {
        internal const string DefaultWavesSuffix = "_waves";

        /// <summary>Number n of the series that begins with a first name:
        /// the first name itself for 1, else its name with _n added.</summary>
        internal static string Numbered(string first, int n) => n <= 1 ? first
            : Path.Combine(Path.GetDirectoryName(first) ?? "", Path.GetFileNameWithoutExtension(first) + "_"
                + n.ToString(CultureInfo.InvariantCulture) + Path.GetExtension(first));

        /// <summary>The file of the ocean waves that a run may write beside
        /// an output file.</summary>
        internal static string Companion(string path, string wavesSuffix) => Path.Combine(Path.GetDirectoryName(path) ?? "",
            Path.GetFileNameWithoutExtension(path) + wavesSuffix + Path.GetExtension(path));

        /// <summary>The first name of the series, after the number
        /// <paramref name="after"/>, that is not in use: neither it nor its
        /// companion for the ocean waves exists. Numbers only go up, so a
        /// later file never takes a lower number than an earlier one. Null
        /// when there is none, or the first name cannot be read.</summary>
        internal static string NextFree(string first, int after, string wavesSuffix, Func<string, bool> exists, out int number)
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
                    if (!exists(candidate) && !exists(Companion(candidate, wavesSuffix ?? DefaultWavesSuffix)))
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
    internal sealed class Era5Plan
    {
        public bool PlannedOnly;
        public string TimeStep = "", First = "", Last = "", Clock = "";
        public int Periods, Requests, Cols, Rows;
        public long BytesBeforeCompression;

        /// <summary>How long the run is expected to wait in Copernicus's
        /// queue, all its requests together; 0 when the tool did not say.</summary>
        public double ExpectedSeconds;

        /// <summary>How many files the run writes (two when the ocean waves
        /// are chosen with other things).</summary>
        public int Files = 1;

        /// <summary>The cells of the second file; 0 when there is none.</summary>
        public int SecondCols, SecondRows;

        /// <summary>Null when the text is not such a line.</summary>
        internal static Era5Plan Parse(string json)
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
                    int files = 1, cols2 = 0, rows2 = 0;
                    if (r.TryGetProperty("files", out JsonElement fs) && fs.ValueKind == JsonValueKind.Array && fs.GetArrayLength() > 1)
                    {
                        files = fs.GetArrayLength();
                        JsonElement second = fs[1];
                        if (second.ValueKind == JsonValueKind.Object)
                        {
                            cols2 = (int)Number(second, "cols");
                            rows2 = (int)Number(second, "rows");
                        }
                    }
                    return new Era5Plan
                    {
                        Files = files,
                        SecondCols = cols2,
                        SecondRows = rows2,
                        ExpectedSeconds = Number(r, "expected_seconds"),
                        PlannedOnly = r.TryGetProperty("planned_only", out JsonElement p) && p.ValueKind == JsonValueKind.True,
                        TimeStep = Word(r, "time_step"),
                        First = Word(r, "first"),
                        Last = Word(r, "last"),
                        Clock = Word(r, "clock"),
                        Periods = (int)Number(r, "periods"),
                        Requests = (int)Number(r, "requests"),
                        Cols = (int)Number(r, "cols"),
                        Rows = (int)Number(r, "rows"),
                        BytesBeforeCompression = (long)Number(r, "bytes_before_compression"),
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

        /// <summary>The look at a request, in one sentence for the window.
        /// Each request to Copernicus has a wait of its own, so their
        /// number is what tells how long a run will be.</summary>
        internal string Words()
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            string steps = Periods == 1 ? "one time step (" + First + ")"
                : Periods.ToString("N0", c) + " time steps (" + First + " to " + Last + ")";
            string asked = Requests == 1 ? "Copernicus would be asked once"
                : "Copernicus would be asked " + Requests.ToString("N0", c) + " times, one request after the other, "
                  + "each with a wait of its own";
            string second = Files > 1 && SecondCols > 0
                ? ", and the ocean waves on " + SecondCols.ToString("N0", c) + " by " + SecondRows.ToString("N0", c)
                  + " cells of their own, in a second file"
                : "";
            return "As checked: " + steps + " on " + Cols.ToString("N0", c) + " by " + Rows.ToString("N0", c)
                + " cells" + second + ". " + asked + ". " + (Files > 1 ? "The two files together" : "The file")
                + " would hold " + Size(BytesBeforeCompression) + " before compression.";
        }

        /// <summary>A wait in round words, as the engine says it
        /// (era5_climate.wait_words): nothing finer than a queue allows.</summary>
        internal static string WaitWords(double seconds)
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            double minutes = seconds / 60.0;
            if (minutes < 1.5)
            {
                return "about a minute";
            }
            if (minutes < 90)
            {
                return "about " + Math.Round(minutes, MidpointRounding.ToEven).ToString("0", c) + " minutes";
            }
            double hours = minutes / 60.0;
            return hours < 10 ? "about " + hours.ToString("0.0", c) + " hours"
                : "about " + Math.Round(hours, MidpointRounding.ToEven).ToString("0", c) + " hours";
        }

        /// <summary>True when the tool gave an expected wait.</summary>
        internal bool HasWait => ExpectedSeconds > 0;

        internal string RequestWords() => Requests == 1 ? "the one request"
            : "the " + Requests.ToString("N0", CultureInfo.CurrentCulture) + " requests";

        /// <summary>The line beside the button that starts a run.</summary>
        internal string WaitLine() => !HasWait ? NoWaitYet
            : "Expected wait: " + WaitWords(ExpectedSeconds) + " for " + RequestWords() + " in Copernicus's queue. The figure is "
              + "rough: the queue decides, and at a busy hour it takes much longer.";

        internal const string NoWaitYet = "Expected wait: not worked out yet. It is worked out when this tab is opened, by "
            + "Check the request, and by Get the data before it asks for anything.";

        /// <summary>Shown while the look that the opening of the tab starts is going.</summary>
        internal const string WaitBeingWorkedOut = "Expected wait: being worked out...";

        /// <summary>Shown where that look could not be made, or was refused.</summary>
        internal static string NoWaitBecause(string problem) =>
            "Expected wait: not worked out, because the request cannot be checked as it stands. " + (problem ?? "").Trim();

        /// <summary>True when the wait is long enough to ask about before a run starts.</summary>
        internal bool IsLongWait(int longWaitMinutes) => ExpectedSeconds > longWaitMinutes * 60.0;

        /// <summary>The question asked before a run with a long wait starts.</summary>
        internal string LongWaitQuestion() =>
            "This looks like a long wait: " + WaitWords(ExpectedSeconds) + " for " + RequestWords() + ", each waiting its turn in "
            + "Copernicus's queue. The figure is rough, and at a busy hour it takes much longer." + Environment.NewLine
            + Environment.NewLine + "A shorter span of dates, fewer choices or a smaller study area would shorten it. The run can "
            + "be cancelled at any time, and nothing is then written." + Environment.NewLine + Environment.NewLine + "Start it?";
    }
}
