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
using WildlifeTools.Corridor;
using WildlifeTools.PolarPlots;

namespace WildlifeTools
{
    /// <summary>
    /// Builds the LoCoH Parameter Explorer chart as a PolarPlotModel (the
    /// suite's shared resolution-independent primitive list): the 50 / 75 /
    /// 95 percent isopleth-area curves against the swept parameter, a dashed
    /// reference line at the published starting heuristic, axes with nice
    /// 1-2-5 ticks, title and legend. Pure geometry -- no ArcGIS or WPF
    /// types -- so the live preview, PNG/SVG export and layout graphic all
    /// render the identical model.
    /// </summary>
    internal static class LocohSweepChart
    {
        // Okabe-Ito colorblind-safe: blue, orange, green
        private static readonly RgbaColor C50 = new RgbaColor(0, 114, 178, 255);
        private static readonly RgbaColor C75 = new RgbaColor(230, 159, 0, 255);
        private static readonly RgbaColor C95 = new RgbaColor(0, 158, 115, 255);
        private static readonly RgbaColor Axis = new RgbaColor(60, 60, 60, 255);
        private static readonly RgbaColor Grid = new RgbaColor(225, 225, 225, 255);
        private static readonly RgbaColor Heur = new RgbaColor(120, 120, 120, 255);

        public static PolarPlotModel Build(LocohSweepResult r,
            double widthIn, double heightIn,
            Func<string, double, string, double> measureIn)
        {
            double W = Math.Max(widthIn, 3.0), H = Math.Max(heightIn, 2.4);
            var m = new PolarPlotModel { HalfWidthIn = W / 2, HalfHeightIn = H / 2 };
            PtIn P(double x, double y) => new PtIn(x - W / 2, H / 2 - y);

            var titleFont = new FontSpec { SizePt = 13, Bold = true };
            var labelFont = new FontSpec { SizePt = 10 };
            var tickFont = new FontSpec { SizePt = 8.5 };
            var legendFont = new FontSpec { SizePt = 9 };

            double top = 0.58;                       // title + n line
            double left = 0.26 + 0.60;               // y label + y ticks
            double right = 0.15;
            double bottom = 0.24 + 0.30 + 0.34;      // x ticks + x label + legend
            double plotX = left, plotY = top;
            double plotW = Math.Max(W - left - right, 0.5);
            double plotH = Math.Max(H - top - bottom, 0.5);

            // ---- ranges -------------------------------------------------
            var steps = r.Steps.Where(s => !double.IsNaN(s.AreaKm95)
                || !double.IsNaN(s.AreaKm75)
                || !double.IsNaN(s.AreaKm50)).ToList();
            double xMax = Math.Max(r.Steps.Max(s => s.Param),
                                   r.HeuristicParam) * 1.05;
            if (xMax <= 0) xMax = 1;
            double yMax = 0;
            foreach (var s in steps)
                foreach (var v in new[] { s.AreaKm50, s.AreaKm75, s.AreaKm95 })
                    if (!double.IsNaN(v)) yMax = Math.Max(yMax, v);
            if (yMax <= 0) yMax = 1;
            int yTicks = Math.Max(2, (int)(plotH / 0.42));
            double yStep = HistogramMath.NiceStep(yMax * 1.05, yTicks);
            double yTop = Math.Ceiling(yMax * 1.05 / yStep) * yStep;
            double xStep = HistogramMath.NiceStep(xMax, Math.Max(3,
                (int)(plotW / 0.7)));

            double XPos(double v) => plotX + v / xMax * plotW;
            double YPos(double v) => plotY + plotH - v / yTop * plotH;

            // ---- grid + y ticks ----------------------------------------
            for (double yv = 0; yv <= yTop + yStep * 0.001; yv += yStep)
            {
                double y = YPos(yv);
                if (yv > 0)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Line,
                        Points = new List<PtIn>
                        { P(plotX, y), P(plotX + plotW, y) },
                        Stroke = Grid,
                        StrokeWidthPt = 0.7,
                    });
                m.Elements.Add(Text(P(plotX - 0.07, y),
                    HistogramMath.AxisNumber(yv, yStep), tickFont, Axis,
                    TextAnchor.End));
            }

            // ---- x ticks ------------------------------------------------
            for (double xv = 0; xv <= xMax + xStep * 0.001; xv += xStep)
            {
                double x = XPos(xv);
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn>
                    { P(x, plotY + plotH), P(x, plotY + plotH + 0.05) },
                    Stroke = Axis,
                    StrokeWidthPt = 0.9,
                });
                m.Elements.Add(Text(P(x, plotY + plotH + 0.16),
                    HistogramMath.AxisNumber(xv, xStep), tickFont, Axis,
                    TextAnchor.Middle));
            }

            // ---- heuristic reference line ------------------------------
            if (r.HeuristicParam > 0 && r.HeuristicParam <= xMax)
            {
                double hx = XPos(r.HeuristicParam);
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn>
                    { P(hx, plotY), P(hx, plotY + plotH) },
                    Stroke = Heur,
                    StrokeWidthPt = 1.1,
                    Dash = PolarDash.Dash,
                });
                // label flips to the LEFT of the line when the line sits in
                // the right part of the plot, so it never clips off the edge
                bool leftSide = hx > plotX + plotW * 0.62;
                m.Elements.Add(Text(
                    P(hx + (leftSide ? -0.05 : 0.05), plotY + 0.12),
                    r.HeuristicLabel, tickFont, Heur,
                    leftSide ? TextAnchor.End : TextAnchor.Start));
            }

            // ---- the three curves --------------------------------------
            void Curve(Func<LocohSweepStep, double> pick, RgbaColor color)
            {
                var pts = new List<PtIn>();
                foreach (var s in r.Steps.OrderBy(s2 => s2.Param))
                {
                    double v = pick(s);
                    if (double.IsNaN(v)) continue;
                    pts.Add(P(XPos(s.Param), YPos(Math.Min(v, yTop))));
                }
                if (pts.Count >= 2)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Polyline,
                        Points = pts,
                        Stroke = color,
                        StrokeWidthPt = 1.8,
                    });
                foreach (var p in pts)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Circle,
                        Center = p,
                        Radius = 0.030,
                        Fill = color,
                    });
            }
            Curve(s => s.AreaKm50, C50);
            Curve(s => s.AreaKm75, C75);
            Curve(s => s.AreaKm95, C95);

            // ---- axes ---------------------------------------------------
            m.Elements.Add(new PolarElement
            {
                Kind = PolarElementKind.Polyline,
                Points = new List<PtIn>
                {
                    P(plotX, plotY), P(plotX, plotY + plotH),
                    P(plotX + plotW, plotY + plotH),
                },
                Stroke = Axis,
                StrokeWidthPt = 1.1,
            });

            // ---- title, n, axis labels ---------------------------------
            m.Elements.Add(Text(P(plotX + plotW / 2, 0.20),
                "LoCoH leveling-off — " + r.MethodTitle, titleFont, Axis,
                TextAnchor.Middle));
            m.Elements.Add(Text(P(plotX + plotW / 2, 0.44),
                r.LayerName +
                (r.Individual != null ? " — " + r.Individual : "") +
                "   (n = " +
                r.N.ToString("N0", CultureInfo.InvariantCulture) +
                " points" + (r.OffsetMeters > 0 ? "; " + r.OffsetPhrase : "") +
                ")", legendFont, Axis, TextAnchor.Middle));
            m.Elements.Add(Text(P(plotX + plotW / 2, plotY + plotH + 0.42),
                r.ParamAxisLabel, labelFont, Axis, TextAnchor.Middle));
            var yl = Text(P(0.16, plotY + plotH / 2),
                "Isopleth area (km²)", labelFont, Axis, TextAnchor.Middle);
            yl.RotationDeg = -90;
            m.Elements.Add(yl);

            // ---- legend (one centered row) ------------------------------
            double MeasureText(string t, FontSpec f) =>
                measureIn != null ? measureIn(t ?? "", f.SizePt, f.Family)
                : 0.075 * (t?.Length ?? 0) * f.SizePt / 9.0;
            var entries = new (string label, RgbaColor color)[]
            {
                ("50% of points", C50),
                ("75% of points", C75),
                ("95% of points", C95),
            };
            double totalW = entries.Sum(e =>
                0.30 + MeasureText(e.label, legendFont) + 0.22);
            double lx = plotX + (plotW - totalW) / 2;
            double ly = H - 0.26;
            foreach (var (label, color) in entries)
            {
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn>
                    { P(lx, ly + 0.08), P(lx + 0.24, ly + 0.08) },
                    Stroke = color,
                    StrokeWidthPt = 2.0,
                });
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Circle,
                    Center = P(lx + 0.12, ly + 0.08),
                    Radius = 0.030,
                    Fill = color,
                });
                m.Elements.Add(Text(P(lx + 0.30, ly + 0.075), label,
                    legendFont, Axis, TextAnchor.Start));
                lx += 0.30 + MeasureText(label, legendFont) + 0.22;
            }
            return m;
        }

        // =================================================================
        //  all the individuals on one chart, one isopleth level
        // =================================================================
        private static readonly RgbaColor Others = new RgbaColor(165, 165, 165, 255);
        private static readonly RgbaColor OthersDot = new RgbaColor(95, 95, 95, 255);

        /// <summary>
        /// The overview of a run made for each individual: one line for
        /// every individual, all for the SAME isopleth level (50, 75 or 95
        /// percent), so one can judge whether a single parameter value
        /// would serve all the animals. The individual named by
        /// <paramref name="highlight"/> is drawn heavy and in the level's
        /// color, with its own starting heuristic as a dashed line; the
        /// others are thin and grey, each with a dot at ITS own starting
        /// heuristic.
        ///
        /// Both axes are LOGARITHMIC, and say so. The individuals' sweeps
        /// differ widely in both directions (k runs to each animal's own
        /// number of points, and one animal's range can be a hundred times
        /// another's), and on plain axes most of the lines would lie
        /// crushed in one corner. A plateau is a level stretch on either
        /// kind of axis.
        /// </summary>
        public static PolarPlotModel BuildOverview(
            IReadOnlyList<LocohSweepResult> all, int level, string highlight,
            double widthIn, double heightIn,
            Func<string, double, string, double> measureIn)
        {
            double W = Math.Max(widthIn, 3.0), H = Math.Max(heightIn, 2.4);
            var m = new PolarPlotModel { HalfWidthIn = W / 2, HalfHeightIn = H / 2 };
            PtIn P(double x, double y) => new PtIn(x - W / 2, H / 2 - y);

            var titleFont = new FontSpec { SizePt = 13, Bold = true };
            var labelFont = new FontSpec { SizePt = 10 };
            var tickFont = new FontSpec { SizePt = 8.5 };
            var legendFont = new FontSpec { SizePt = 9 };
            Func<LocohSweepStep, double> pick =
                level == 50 ? (Func<LocohSweepStep, double>)(s => s.AreaKm50)
                : level == 75 ? (s => s.AreaKm75) : (s => s.AreaKm95);
            RgbaColor color = level == 50 ? C50 : level == 75 ? C75 : C95;

            double top = 0.58, left = 0.26 + 0.60, right = 0.15;
            double bottom = 0.24 + 0.30 + 0.34;
            double plotX = left, plotY = top;
            double plotW = Math.Max(W - left - right, 0.5);
            double plotH = Math.Max(H - top - bottom, 0.5);

            LocohSweepResult first = all.Count > 0 ? all[0] : null;
            LocohSweepResult lit = all.FirstOrDefault(
                r => r.Individual == highlight) ?? first;
            string methodTitle = first?.MethodTitle ?? "";
            m.Elements.Add(Text(P(plotX + plotW / 2, 0.20),
                "LoCoH leveling-off — " + methodTitle + " — the " + level +
                "% isopleth of each individual", titleFont, Axis,
                TextAnchor.Middle));

            // ---- what there is to draw ---------------------------------
            var lines = new List<(LocohSweepResult r, List<(double x, double y)> pts)>();
            foreach (LocohSweepResult r in all)
            {
                var pts = r.Steps.OrderBy(s => s.Param)
                    .Select(s => (x: s.Param, y: pick(s)))
                    .Where(p => p.x > 0 && p.y > 0 && !double.IsNaN(p.y)
                                && !double.IsInfinity(p.y)).ToList();
                if (pts.Count > 0) lines.Add((r, pts));
            }
            m.Elements.Add(Text(P(plotX + plotW / 2, 0.44),
                (first?.LayerName ?? "") + "   (" +
                lines.Count.ToString("N0", CultureInfo.InvariantCulture) +
                (lines.Count == 1 ? " individual" : " individuals") +
                (lit != null && lines.Any(l => l.r == lit)
                    ? "; highlighted: " + lit.Individual + ", n = " +
                      lit.N.ToString("N0", CultureInfo.InvariantCulture) +
                      " points" : "") +
                (first != null && first.OffsetMeters > 0 ? "; " + first.OffsetPhrase : "") + ")",
                legendFont, Axis, TextAnchor.Middle));
            if (lines.Count == 0)
            {
                m.Elements.Add(Text(P(plotX + plotW / 2, plotY + plotH / 2),
                    "No individual's cumulative isopleths reached " + level +
                    "% of its points.", labelFont, Axis, TextAnchor.Middle));
                return m;
            }

            // ---- logarithmic ranges, a little wider than the data -------
            double xLo = lines.Min(l => l.pts.Min(p => p.x));
            double xHi = lines.Max(l => Math.Max(l.pts.Max(p => p.x),
                                                 l.r.HeuristicParam));
            double yLo = lines.Min(l => l.pts.Min(p => p.y));
            double yHi = lines.Max(l => l.pts.Max(p => p.y));
            (double lo, double hi) Widen(double lo, double hi)
            {
                double a = Math.Log10(lo), b = Math.Log10(hi);
                double pad = Math.Max((b - a) * 0.04, 0.02);
                return (a - pad, b + pad);
            }
            var (lx0, lx1) = Widen(xLo, xHi);
            var (ly0, ly1) = Widen(yLo, yHi);
            double XPos(double v) => plotX +
                (Math.Log10(v) - lx0) / (lx1 - lx0) * plotW;
            double YPos(double v) => plotY + plotH -
                (Math.Log10(v) - ly0) / (ly1 - ly0) * plotH;

            // ---- grid, ticks --------------------------------------------
            foreach (double yv in LogTicks(ly0, ly1, Math.Max(3, (int)(plotH / 0.36))))
            {
                double y = YPos(yv);
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn> { P(plotX, y), P(plotX + plotW, y) },
                    Stroke = Grid,
                    StrokeWidthPt = 0.7,
                });
                m.Elements.Add(Text(P(plotX - 0.07, y), LogLabel(yv), tickFont,
                    Axis, TextAnchor.End));
            }
            foreach (double xv in LogTicks(lx0, lx1, Math.Max(3, (int)(plotW / 0.75))))
            {
                double x = XPos(xv);
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn>
                    { P(x, plotY + plotH), P(x, plotY + plotH + 0.05) },
                    Stroke = Axis,
                    StrokeWidthPt = 0.9,
                });
                m.Elements.Add(Text(P(x, plotY + plotH + 0.16), LogLabel(xv),
                    tickFont, Axis, TextAnchor.Middle));
            }

            // ---- the highlighted individual's own starting value -------
            bool litDrawn = lit != null && lines.Any(l => l.r == lit);
            if (litDrawn && lit.HeuristicParam > 0)
            {
                double hx = XPos(lit.HeuristicParam);
                m.Elements.Add(new PolarElement
                {
                    Kind = PolarElementKind.Line,
                    Points = new List<PtIn> { P(hx, plotY), P(hx, plotY + plotH) },
                    Stroke = Heur,
                    StrokeWidthPt = 1.1,
                    Dash = PolarDash.Dash,
                });
                bool leftSide = hx > plotX + plotW * 0.62;
                m.Elements.Add(Text(
                    P(hx + (leftSide ? -0.05 : 0.05), plotY + 0.12),
                    lit.Individual + ": " + lit.HeuristicLabel, tickFont, Heur,
                    leftSide ? TextAnchor.End : TextAnchor.Start));
            }

            // ---- the lines: the others first, the highlighted one on top
            (double x, double y)? AtHeuristic(LocohSweepResult r,
                List<(double x, double y)> pts)
            {
                // the starting value is always one of the sweep's own values
                foreach (var p in pts)
                    if (Math.Abs(p.x - r.HeuristicParam) <=
                        1e-9 * Math.Max(1.0, Math.Abs(r.HeuristicParam)))
                        return p;
                return null;
            }
            foreach (var (r, pts) in lines.Where(l => l.r != lit || !litDrawn))
            {
                if (pts.Count >= 2)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Polyline,
                        Points = pts.Select(p => P(XPos(p.x), YPos(p.y))).ToList(),
                        Stroke = Others,
                        StrokeWidthPt = 0.9,
                    });
                var h = AtHeuristic(r, pts);
                if (h.HasValue)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Circle,
                        Center = P(XPos(h.Value.x), YPos(h.Value.y)),
                        Radius = 0.024,
                        Fill = OthersDot,
                    });
            }
            if (litDrawn)
            {
                var pts = lines.First(l => l.r == lit).pts;
                var at = pts.Select(p => P(XPos(p.x), YPos(p.y))).ToList();
                if (at.Count >= 2)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Polyline,
                        Points = at,
                        Stroke = color,
                        StrokeWidthPt = 2.4,
                    });
                foreach (var p in at)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Circle,
                        Center = p,
                        Radius = 0.032,
                        Fill = color,
                    });
            }

            // ---- axes, labels -------------------------------------------
            m.Elements.Add(new PolarElement
            {
                Kind = PolarElementKind.Polyline,
                Points = new List<PtIn>
                {
                    P(plotX, plotY), P(plotX, plotY + plotH),
                    P(plotX + plotW, plotY + plotH),
                },
                Stroke = Axis,
                StrokeWidthPt = 1.1,
            });
            m.Elements.Add(Text(P(plotX + plotW / 2, plotY + plotH + 0.42),
                (first?.ParamAxisLabel ?? "") + " — logarithmic scale",
                labelFont, Axis, TextAnchor.Middle));
            var yl = Text(P(0.16, plotY + plotH / 2),
                "Area of the " + level + "% isopleth (km²) — logarithmic scale",
                labelFont, Axis, TextAnchor.Middle);
            yl.RotationDeg = -90;
            m.Elements.Add(yl);

            // ---- legend (one centered row) ------------------------------
            double MeasureText(string t, FontSpec f) =>
                measureIn != null ? measureIn(t ?? "", f.SizePt, f.Family)
                : 0.075 * (t?.Length ?? 0) * f.SizePt / 9.0;
            int others = lines.Count - (litDrawn ? 1 : 0);
            var entries = new List<(string label, int kind)>();
            if (litDrawn) entries.Add((lit.Individual, 0));
            if (others > 0)
            {
                entries.Add((others == 1 ? "the other individual"
                    : "the other " + others.ToString("N0",
                        CultureInfo.InvariantCulture) + " individuals", 1));
                entries.Add(("each one's own starting value", 2));
            }
            double totalW = entries.Sum(e =>
                0.30 + MeasureText(e.label, legendFont) + 0.22);
            double lx = plotX + (plotW - totalW) / 2;
            double ly = H - 0.26;
            foreach (var (label, kind) in entries)
            {
                if (kind != 2)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Line,
                        Points = new List<PtIn>
                        { P(lx, ly + 0.08), P(lx + 0.24, ly + 0.08) },
                        Stroke = kind == 0 ? color : Others,
                        StrokeWidthPt = kind == 0 ? 2.4 : 0.9,
                    });
                if (kind != 1)
                    m.Elements.Add(new PolarElement
                    {
                        Kind = PolarElementKind.Circle,
                        Center = P(lx + 0.12, ly + 0.08),
                        Radius = kind == 0 ? 0.032 : 0.024,
                        Fill = kind == 0 ? color : OthersDot,
                    });
                m.Elements.Add(Text(P(lx + 0.30, ly + 0.075), label,
                    legendFont, Axis, TextAnchor.Start));
                lx += 0.30 + MeasureText(label, legendFont) + 0.22;
            }
            return m;
        }

        /// <summary>The values to mark on a logarithmic axis that runs from
        /// 10^<paramref name="log0"/> to 10^<paramref name="log1"/>: the
        /// powers of ten; with room for more, 2 and 5 times each as well;
        /// and for an axis that spans less than one power of ten, round
        /// values in plain steps.</summary>
        internal static List<double> LogTicks(double log0, double log1, int want)
        {
            want = Math.Max(want, 3);
            int e0 = (int)Math.Floor(log0) - 1, e1 = (int)Math.Ceiling(log1) + 1;
            List<double> Marks(double[] mult, int everyNthPower)
            {
                var list = new List<double>();
                for (int e = e0; e <= e1; e++)
                {
                    if (((e % everyNthPower) + everyNthPower) % everyNthPower != 0) continue;
                    foreach (double k in mult)
                    {
                        double v = k * Math.Pow(10, e);
                        double lv = Math.Log10(v);
                        if (lv >= log0 - 1e-9 && lv <= log1 + 1e-9) list.Add(v);
                    }
                }
                return list;
            }
            // 1, 2 and 5 times each power of ten while they fit; else the
            // powers of ten alone; else every second or third power
            List<double> ticks = Marks(new[] { 1.0, 2.0, 5.0 }, 1);
            if (ticks.Count > want) ticks = Marks(new[] { 1.0 }, 1);
            for (int nth = 2; ticks.Count > want && nth <= 6; nth++)
                ticks = Marks(new[] { 1.0 }, nth);
            if (ticks.Count < 3)
            {
                // too narrow a range for that: round values in plain steps
                double lo = Math.Pow(10, log0), hi = Math.Pow(10, log1);
                double step = HistogramMath.NiceStep(hi - lo, Math.Min(want, 5));
                var plain = new List<double>();
                for (double v = Math.Ceiling(lo / step) * step; v <= hi + step * 1e-9; v += step)
                    if (v > 0) plain.Add(v);
                if (plain.Count >= ticks.Count) ticks = plain;
            }
            return ticks;
        }

        /// <summary>A tick value of a logarithmic axis, written plainly:
        /// 0.05, 0.5, 5, 50, 2,000.</summary>
        internal static string LogLabel(double v) =>
            v >= 1000 ? v.ToString("#,##0", CultureInfo.InvariantCulture)
            : v >= 1 ? v.ToString("0.##", CultureInfo.InvariantCulture)
            : v.ToString("0.#####", CultureInfo.InvariantCulture);

        private static PolarElement Text(PtIn at, string text, FontSpec f,
            RgbaColor color, TextAnchor anchor) => new PolarElement
        {
            Kind = PolarElementKind.Text,
            Center = at,
            Text = text,
            FontFamily = string.IsNullOrEmpty(f.Family) ? "Segoe UI" : f.Family,
            FontSizePt = f.SizePt,
            Bold = f.Bold,
            Italic = f.Italic,
            Fill = color,
            Anchor = anchor,
        };
    }
}
