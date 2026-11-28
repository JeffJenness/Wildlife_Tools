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
using System.Runtime.CompilerServices;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Threading;

namespace WildlifeTools.OnlineData
{
    /// <summary>
    /// The "Copy report" button of the Online Data windows, one copy for all
    /// of them.
    ///
    /// A report box in these windows is a read-only RichTextBox: its text
    /// can be selected with the mouse and copied with Ctrl+C or the
    /// right-click menu, and it cannot be changed. The button beside the box
    /// copies the whole report as plain text, laid out the way the box shows
    /// it: a blank line where the box leaves a gap between items, four
    /// spaces before a detail line that the box indents, and the address of
    /// a link after the link's words.
    ///
    /// Plain WPF, no ArcGIS types, so it can be tested outside ArcGIS Pro.
    /// </summary>
    internal static class ReportCopy
    {
        /// <summary>A paragraph with at least this much space above it starts
        /// a new item of the report (a blank line in the copied text).</summary>
        private const double GapAbove = 4.0;

        /// <summary>A paragraph indented at least this far is a detail of the
        /// item above it (four spaces in the copied text).</summary>
        private const double DetailIndent = 24.0;

        /// <summary>What puts text on the clipboard. Tests replace it, so that
        /// a test run never touches the clipboard of the person at the
        /// computer.</summary>
        internal static Func<string, bool> PutOnClipboard { get; set; } = SetClipboardText;

        /// <summary>How long the button says "Copied" before it reads as before.</summary>
        internal static TimeSpan FlashTime { get; set; } = TimeSpan.FromSeconds(1.6);

        /// <summary>Makes <paramref name="button"/> the Copy report button of
        /// <paramref name="box"/>: a click copies the whole report, and the
        /// button is greyed out while the box holds no text.</summary>
        internal static void Attach(Button button, RichTextBox box)
        {
            button.Click += (s, e) => Copy(button, PlainText(box.Document));
            void Refresh() => button.IsEnabled = HasText(box.Document);
            box.TextChanged += (s, e) => Refresh();
            Refresh();
        }

        /// <summary>True when the document holds anything but white space.</summary>
        internal static bool HasText(FlowDocument doc)
        {
            if (doc == null)
            {
                return false;
            }
            foreach (Block block in doc.Blocks)
            {
                if (new TextRange(block.ContentStart, block.ContentEnd).Text.Trim().Length > 0)
                {
                    return true;
                }
            }
            return false;
        }

        /// <summary>The report as plain text, laid out as the box shows it.</summary>
        internal static string PlainText(FlowDocument doc)
        {
            var sb = new StringBuilder();
            if (doc == null)
            {
                return "";
            }
            bool first = true;
            foreach (Block block in doc.Blocks)
            {
                string text = block is Paragraph p
                    ? InlineText(p.Inlines)
                    : new TextRange(block.ContentStart, block.ContentEnd).Text;
                text = text.TrimEnd();
                if (text.Trim().Length == 0)
                {
                    continue;                       // an empty paragraph is not a line of the report
                }
                Thickness m = block.Margin;         // NaN ("automatic") compares false both times
                if (!first && m.Top >= GapAbove)
                {
                    sb.AppendLine();
                }
                if (m.Left >= DetailIndent)
                {
                    sb.Append("    ");
                }
                sb.AppendLine(text);
                first = false;
            }
            return sb.ToString();
        }

        private static string InlineText(InlineCollection inlines)
        {
            var sb = new StringBuilder();
            foreach (Inline inline in inlines)
            {
                switch (inline)
                {
                    case Hyperlink link:                    // a Hyperlink is a Span: it must come first
                        string shown = InlineText(link.Inlines);
                        sb.Append(shown);
                        string address = link.NavigateUri?.OriginalString;
                        if (!string.IsNullOrEmpty(address)
                            && shown.IndexOf(address, StringComparison.OrdinalIgnoreCase) < 0)
                        {
                            sb.Append(" (").Append(address).Append(')');
                        }
                        break;
                    case Run run:
                        sb.Append(run.Text);
                        break;
                    case LineBreak _:
                        sb.Append(Environment.NewLine);
                        break;
                    case Span span:
                        sb.Append(InlineText(span.Inlines));
                        break;
                    default:
                        sb.Append(new TextRange(inline.ContentStart, inline.ContentEnd).Text);
                        break;
                }
            }
            return sb.ToString();
        }

        /// <summary>Puts <paramref name="text"/> on the clipboard and says on
        /// the button, for a moment, what happened. Returns true when the
        /// text is on the clipboard.</summary>
        internal static bool Copy(Button button, string text)
        {
            bool empty = string.IsNullOrWhiteSpace(text);
            bool ok = !empty && PutOnClipboard(text);
            Flash(button, ok ? "Copied" : empty ? "Nothing to copy" : "Could not copy");
            return ok;
        }

        private static bool SetClipboardText(string text)
        {
            // another program can hold the clipboard for a moment: try a few times
            for (int attempt = 0; attempt < 4; attempt++)
            {
                try
                {
                    Clipboard.SetText(text);
                    return true;
                }
                catch (System.Runtime.InteropServices.COMException)
                {
                    System.Threading.Thread.Sleep(40);
                }
                catch (Exception)
                {
                    return false;
                }
            }
            return false;
        }

        // ---- the word on the button -------------------------------------------------
        private sealed class Flashing
        {
            public object Content;
            public DispatcherTimer Timer;
        }

        private static readonly ConditionalWeakTable<Button, Flashing> Active =
            new ConditionalWeakTable<Button, Flashing>();

        private static void Flash(Button button, string word)
        {
            if (!Active.TryGetValue(button, out Flashing f))
            {
                f = new Flashing { Content = button.Content };
                Active.Add(button, f);
                if (button.ActualWidth > 0)
                {
                    // the button keeps its width while it says something shorter
                    button.MinWidth = Math.Max(button.MinWidth, button.ActualWidth);
                }
                Flashing mine = f;
                f.Timer = new DispatcherTimer(DispatcherPriority.Normal, button.Dispatcher) { Interval = FlashTime };
                f.Timer.Tick += (s, e) =>
                {
                    mine.Timer.Stop();
                    button.Content = mine.Content;
                    Active.Remove(button);
                };
            }
            button.Content = word;
            f.Timer.Stop();
            f.Timer.Interval = FlashTime;
            f.Timer.Start();
        }
    }
}
