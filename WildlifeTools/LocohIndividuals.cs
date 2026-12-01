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
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;

namespace WildlifeTools
{
    /// <summary>
    /// The rules by which the LoCoH Parameter Explorer tells one individual
    /// from another when it is given an Individual ID field. They are the
    /// rules of the LoCoH geoprocessing tools (locoh.py, _id_key and
    /// _id_order), so the window and the tools name and order the same
    /// animals the same way. No ArcGIS or WPF types.
    /// </summary>
    internal static class LocohIndividuals
    {
        /// <summary>The name of the individual a value of the ID field
        /// stands for, or null for a value that names no individual: null,
        /// blank text, not a number. Text is compared without the spaces
        /// around it and exactly otherwise ("Owl 7" and "owl 7" are two
        /// individuals, as they are to a query). A whole number kept in a
        /// decimal field reads as the whole number.</summary>
        internal static string Label(object value)
        {
            if (value == null || value is DBNull) return null;
            switch (value)
            {
                case string s:
                    s = s.Trim();
                    return s.Length == 0 ? null : s;
                case double d:
                    return NumberLabel(d);
                case float f:
                    return NumberLabel(f);
                case decimal m:
                    return NumberLabel((double)m);
                case sbyte _:
                case byte _:
                case short _:
                case ushort _:
                case int _:
                case uint _:
                case long _:
                case ulong _:
                    return Convert.ToString(value, CultureInfo.InvariantCulture);
            }
            string text = Convert.ToString(value, CultureInfo.InvariantCulture)?.Trim();
            return string.IsNullOrEmpty(text) ? null : text;
        }

        private static string NumberLabel(double d)
        {
            if (double.IsNaN(d) || double.IsInfinity(d)) return null;
            if (d == Math.Floor(d) && Math.Abs(d) < 9.0e15)
                return ((long)d).ToString(CultureInfo.InvariantCulture);
            return d.ToString("R", CultureInfo.InvariantCulture);
        }

        /// <summary>True when the value of the ID field is a number (the
        /// individuals of a numeric field are ordered by value).</summary>
        internal static bool IsNumber(object value) =>
            value is double || value is float || value is decimal || value is sbyte || value is byte
            || value is short || value is ushort || value is int || value is uint || value is long
            || value is ulong;

        private static readonly Regex Digits = new Regex(@"(\d+)", RegexOptions.Compiled);

        /// <summary>Orders two individuals by name: text without regard to
        /// case, and with the digits in it read as numbers (Owl_2 before
        /// Owl_10); names that differ only in case, by their exact
        /// spelling.</summary>
        internal static int CompareNames(string a, string b)
        {
            // split into text, digits, text, ...: always in that order
            string[] pa = Digits.Split(a ?? ""), pb = Digits.Split(b ?? "");
            for (int i = 0; i < Math.Min(pa.Length, pb.Length); i++)
            {
                int c;
                if (i % 2 == 1)
                {
                    // digit runs: by value, and a run too long for a number by its length
                    string da = pa[i].TrimStart('0'), db = pb[i].TrimStart('0');
                    c = da.Length != db.Length ? da.Length.CompareTo(db.Length)
                        : string.CompareOrdinal(da, db);
                }
                else
                {
                    c = string.CompareOrdinal(pa[i].ToLowerInvariant(), pb[i].ToLowerInvariant());
                }
                if (c != 0) return c;
            }
            if (pa.Length != pb.Length) return pa.Length.CompareTo(pb.Length);
            return string.CompareOrdinal(a, b);
        }

        /// <summary>The order of the individuals: those of a numeric field
        /// by value, those of a text field by <see cref="CompareNames"/>.</summary>
        internal static int Compare(string labelA, double? numberA, string labelB, double? numberB)
        {
            if (numberA.HasValue && numberB.HasValue)
            {
                int c = numberA.Value.CompareTo(numberB.Value);
                return c != 0 ? c : string.CompareOrdinal(labelA, labelB);
            }
            if (numberA.HasValue != numberB.HasValue) return numberA.HasValue ? -1 : 1;
            return CompareNames(labelA, labelB);
        }
    }

    /// <summary>An individual that could not be swept, and why.</summary>
    internal sealed class LocohLeftOut
    {
        public string Label = "";
        public int N;
        public string Reason = "";

        public override string ToString() =>
            "\"" + Label + "\" (" + N.ToString("N0", CultureInfo.InvariantCulture)
            + (N == 1 ? " point" : " points") + "): " + Reason;
    }

    /// <summary>
    /// A run of the LoCoH Parameter Explorer with an Individual ID field:
    /// one sweep for each individual, each made from that individual's own
    /// points, with its own sweep values and its own starting heuristic.
    /// </summary>
    internal sealed class LocohSweepSet
    {
        public string LayerName = "";
        public string Method = "k";             // "k" / "a" / "r"
        public string FieldName = "";
        public bool UsedSelection;
        public long SelectedInLayer;
        /// <summary>How many individuals the field names in the points read.</summary>
        public int IndividualsFound;
        /// <summary>Points whose ID is null or blank: they belong to no
        /// individual and are left out.</summary>
        public long WithoutId;
        /// <summary>The individuals swept, in the order of their IDs.</summary>
        public readonly List<LocohSweepResult> Individuals = new List<LocohSweepResult>();
        /// <summary>The individuals that could not be swept.</summary>
        public readonly List<LocohLeftOut> LeftOut = new List<LocohLeftOut>();

        public string MethodTitle =>
            Method == "k" ? "Standard (k)" : Method == "a" ? "Adaptive (a)" : "Fixed Sphere (r)";

        /// <summary>What the window says under the chart when the run is
        /// over (or was cancelled): how many individuals were swept, on
        /// which points, who was left out and why.</summary>
        public string Summary(IReadOnlyList<LocohSweepResult> swept, bool cancelled)
        {
            long points = swept.Sum(r => (long)r.N);
            var sb = new StringBuilder();
            sb.Append(cancelled ? "Sweep canceled after " : "Swept " + Method + " for ");
            sb.Append(swept.Count.ToString("N0")).Append(" of ").Append(IndividualsFound.ToString("N0"))
              .Append(IndividualsFound == 1 ? " individual" : " individuals");
            sb.Append(" (").Append(points.ToString("N0")).Append(UsedSelection ? " selected points" : " points").Append(").");
            if (LeftOut.Count > 0)
            {
                sb.Append("  Left out: ");
                sb.Append(string.Join("; ", LeftOut.Take(3).Select(x => x.ToString())));
                if (LeftOut.Count > 3)
                    sb.Append("; and ").Append((LeftOut.Count - 3).ToString("N0")).Append(" more (the CSV lists them all)");
                sb.Append('.');
            }
            if (WithoutId > 0)
                sb.Append("  ").Append(WithoutId.ToString("N0"))
                  .Append(WithoutId == 1 ? " point has" : " points have")
                  .Append(" no value in the field and ").Append(WithoutId == 1 ? "was" : "were").Append(" left out.");
            LocohSweepResult offset = swept.FirstOrDefault(r => r.OffsetMeters > 0);
            if (offset != null)
                sb.Append("  ").Append(OffsetLine(swept));
            return sb.ToString();
        }

        /// <summary>"Repeated points were offset by up to 1 m (10,960 in
        /// all, and 9 more whose hull was a line)." for the individuals
        /// swept; "" when the points were swept as they are.</summary>
        internal static string OffsetLine(IReadOnlyList<LocohSweepResult> swept)
        {
            LocohSweepResult offset = swept.FirstOrDefault(r => r.OffsetMeters > 0);
            if (offset == null) return "";
            long repeated = swept.Sum(r => (long)r.OffsetRepeated);
            long inLine = swept.Sum(r => (long)r.OffsetInLine);
            return "Repeated points were offset by up to "
                + offset.OffsetMeters.ToString("0.###", CultureInfo.InvariantCulture) + " m ("
                + repeated.ToString("N0", CultureInfo.InvariantCulture) + " in all"
                + (inLine > 0 ? ", and " + inLine.ToString("N0", CultureInfo.InvariantCulture)
                                + " more whose hull was a line" : "") + ").";
        }
    }

    /// <summary>The sweep table of the LoCoH Parameter Explorer as CSV text.</summary>
    internal static class LocohSweepCsv
    {
        private static string Num(double v) => v.ToString("0.######", CultureInfo.InvariantCulture);

        /// <summary>"# Seconds: building the hulls 41.2, finding the
        /// isopleths 3.1, merging them for the areas 12.4", or "" for
        /// sweeps that were not timed.</summary>
        internal static string Seconds(IReadOnlyList<LocohSweepResult> swept)
        {
            double hulls = swept.Sum(r => r.SecondsHulls), iso = swept.Sum(r => r.SecondsIsopleths),
                   areas = swept.Sum(r => r.SecondsAreas);
            if (!(hulls + iso + areas > 0)) return "";
            string One(double v) => v.ToString("0.0", CultureInfo.InvariantCulture);
            return "# Seconds: building the hulls " + One(hulls) + ", finding the isopleths " + One(iso)
                + ", merging them for the areas " + One(areas);
        }

        /// <summary>One sweep of a whole layer (or of its selection).</summary>
        internal static string ForOne(LocohSweepResult r)
        {
            var sb = new StringBuilder();
            sb.AppendLine("# LoCoH leveling-off sweep -- " + r.MethodTitle);
            sb.AppendLine("# Layer: " + r.LayerName + "; n = " + r.N + "; heuristic: " + r.HeuristicLabel);
            if (r.OffsetMeters > 0)
                sb.AppendLine("# Points at the same location: " + LocohSweepSet.OffsetLine(new[] { r }));
            if (Seconds(new[] { r }).Length > 0)
                sb.AppendLine(Seconds(new[] { r }));
            sb.AppendLine("Parameter,Area50_km2,Area75_km2,Area95_km2");
            foreach (var s in r.Steps.OrderBy(s2 => s2.Param))
                sb.AppendLine(Num(s.Param) + "," + Num(s.AreaKm50) + "," + Num(s.AreaKm75) + "," + Num(s.AreaKm95));
            return sb.ToString();
        }

        /// <summary>One sweep for each individual: a row for every
        /// individual and sweep value, with the individual's number of
        /// points and its own starting heuristic repeated on each row.</summary>
        internal static string ForSet(LocohSweepSet set, IReadOnlyList<LocohSweepResult> swept)
        {
            var sb = new StringBuilder();
            sb.AppendLine("# LoCoH leveling-off sweep -- " + set.MethodTitle + ", one sweep for each individual");
            sb.AppendLine("# Layer: " + set.LayerName + "; Individual ID field: " + set.FieldName + "; "
                + swept.Count + " of " + set.IndividualsFound + " individuals swept; "
                + swept.Sum(r => (long)r.N) + " points");
            foreach (LocohLeftOut x in set.LeftOut)
                sb.AppendLine("# Left out: " + x);
            if (set.WithoutId > 0)
                sb.AppendLine("# Points with no value in the field, left out: " + set.WithoutId);
            sb.AppendLine("# Heuristic = the individual's own starting value ("
                + (set.Method == "k" ? "k1, the square root of its number of points"
                   : set.Method == "a" ? "a1, the maximum distance between its points, in meters"
                   : "r1, half its maximum nearest-neighbor distance, in meters") + ")");
            if (swept.Any(r => r.OffsetMeters > 0))
                sb.AppendLine("# Points at the same location: " + LocohSweepSet.OffsetLine(swept));
            if (Seconds(swept).Length > 0)
                sb.AppendLine(Seconds(swept));
            sb.AppendLine("Individual,N,Heuristic,Parameter,Area50_km2,Area75_km2,Area95_km2");
            foreach (LocohSweepResult r in swept)
                foreach (var s in r.Steps.OrderBy(s2 => s2.Param))
                    sb.AppendLine(Quote(r.Individual) + "," + r.N + "," + Num(r.HeuristicParam) + ","
                        + Num(s.Param) + "," + Num(s.AreaKm50) + "," + Num(s.AreaKm75) + "," + Num(s.AreaKm95));
            return sb.ToString();
        }

        /// <summary>A name as a CSV value: in quotes when it holds a comma,
        /// a quote, a line break, or a space at either end.</summary>
        internal static string Quote(string text)
        {
            text = text ?? "";
            bool needs = text.IndexOfAny(new[] { ',', '"', '\r', '\n' }) >= 0
                || text.Length > 0 && (char.IsWhiteSpace(text[0]) || char.IsWhiteSpace(text[text.Length - 1]));
            return needs ? "\"" + text.Replace("\"", "\"\"") + "\"" : text;
        }
    }
}
