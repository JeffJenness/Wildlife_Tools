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
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Media;
using System.Windows.Shapes;
using System.Windows.Threading;

namespace WildlifeTools
{
    /// <summary>
    /// The Copy Python button of the add-in's windows, one copy for all of
    /// them (Jeff, 24 and 27 December 2026).
    ///
    /// It stands beside the button that runs the window's tool. A click puts
    /// the Python command of the run on the clipboard and runs nothing: no
    /// tool is started, nothing is asked of an online service, and no
    /// dataset is written or replaced. The button is greyed out whenever the
    /// window's own run button is, so it follows the window's own idea of
    /// when its tool can be run.
    ///
    /// After a copy the button shows a check mark for a moment, and the
    /// window says in its own words that the command is on the clipboard.
    ///
    /// The mark on the button is the add-in's own (the letters Py). It is
    /// made in one place, <see cref="Mark"/>, so that another picture can
    /// take its place in every window at once.
    ///
    /// Plain WPF, no ArcGIS types, so it can be tested outside ArcGIS Pro.
    /// </summary>
    internal static class PythonCopy
    {
        /// <summary>What the button says of itself.</summary>
        internal const string Tip = "Copy the Python command for these settings to the clipboard, without running it. "
            + "The command begins with the lines that import this toolbox from where it is on this computer, so it "
            + "can be pasted into the Python window, a notebook or a script as it is.";

        /// <summary>What the window says after a copy.</summary>
        internal const string Copied = "The Python command for these settings was copied to the clipboard. Nothing was "
            + "run. Paste it into the Python window, a notebook or a script.";

        /// <summary>What puts text on the clipboard. Tests replace it, so that
        /// a test run never touches the clipboard of the person at the
        /// computer.</summary>
        internal static Func<string, bool> PutOnClipboard { get; set; } = SetClipboardText;

        /// <summary>How long the button shows its check mark.</summary>
        internal static TimeSpan FlashTime { get; set; } = TimeSpan.FromSeconds(1.6);

        /// <summary>Makes <paramref name="button"/> the Copy Python button
        /// beside <paramref name="runButton"/>. <paramref name="command"/>
        /// gives the command of the run the window would start now, or null
        /// when the window has already said why there is none (a choice
        /// still to be made); <paramref name="say"/> shows a sentence in the
        /// window.</summary>
        internal static void Attach(Button button, Button runButton, Func<Task<string>> command, Action<string> say)
        {
            if (button == null || command == null)
            {
                return;
            }
            button.Content = Mark(button);
            button.ToolTip = Tip;
            ToolTipService.SetShowOnDisabled(button, true);
            AutomationProperties.SetName(button, "Copy Python command");
            if (runButton != null)
            {
                // the window's own idea of when its tool can be run
                button.SetBinding(UIElement.IsEnabledProperty,
                    new Binding(nameof(UIElement.IsEnabled)) { Source = runButton, Mode = BindingMode.OneWay });
            }
            bool working = false;
            DispatcherTimer back = null;
            button.Click += async (s, e) =>
            {
                if (working)
                {
                    return;
                }
                working = true;
                try
                {
                    string text;
                    try
                    {
                        text = await command();
                    }
                    catch (Exception ex)
                    {
                        say?.Invoke("The Python command could not be put together: " + ex.Message);
                        return;
                    }
                    if (string.IsNullOrEmpty(text))
                    {
                        return;                     // the window has said what is still missing
                    }
                    if (!PutOnClipboard(text))
                    {
                        say?.Invoke("The Python command could not be copied: the clipboard is in use by another "
                            + "program. Click the button again.");
                        return;
                    }
                    button.Content = CheckMark(button);
                    back?.Stop();
                    back = new DispatcherTimer(DispatcherPriority.Normal, button.Dispatcher) { Interval = FlashTime };
                    DispatcherTimer mine = back;
                    mine.Tick += (t, a) =>
                    {
                        mine.Stop();
                        button.Content = Mark(button);
                    };
                    mine.Start();
                    say?.Invoke(Copied);
                }
                finally
                {
                    working = false;
                }
            };
        }

        /// <summary>The mark on the button: the letters Py in a thin frame,
        /// in the color of the button's own text.</summary>
        internal static FrameworkElement Mark(Button button)
        {
            var letters = new TextBlock
            {
                Text = "Py",
                FontWeight = FontWeights.Bold,
                FontSize = 12,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center,
            };
            var frame = new Border
            {
                BorderThickness = new Thickness(1),
                CornerRadius = new CornerRadius(3),
                Padding = new Thickness(3, 0, 3, 1),
                Child = letters,
                SnapsToDevicePixels = true,
            };
            frame.SetBinding(Border.BorderBrushProperty,
                new Binding(nameof(Control.Foreground)) { Source = button, Mode = BindingMode.OneWay });
            return frame;
        }

        /// <summary>The check mark the button shows after a copy.</summary>
        internal static FrameworkElement CheckMark(Button button)
        {
            var mark = new Path
            {
                Data = Geometry.Parse("M 1,8 L 6,13 L 15,2"),
                StrokeThickness = 2.2,
                StrokeStartLineCap = PenLineCap.Round,
                StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round,
                Width = 16,
                Height = 15,
                VerticalAlignment = VerticalAlignment.Center,
                HorizontalAlignment = HorizontalAlignment.Center,
            };
            mark.SetBinding(Shape.StrokeProperty,
                new Binding(nameof(Control.Foreground)) { Source = button, Mode = BindingMode.OneWay });
            return mark;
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
    }
}
