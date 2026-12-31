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
using System.ComponentModel;
using System.Windows;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData
{
    /// <summary>
    /// The question a window asks before it closes in the middle of a run
    /// (Jeff, 29 December 2026, of the iNaturalist Observations window:
    /// "Have it confirm if the user wants to cancel the request"). A
    /// window's panel cancels its run when the window closes, so until this
    /// question a click on the window's X ended a run without a word. The
    /// ERA5 Climate Data, Gridded Wind Data and Weather Station Data
    /// windows ask in words of their own.
    /// </summary>
    internal static class OnlineClose
    {
        /// <summary>What is asked.</summary>
        internal const string Question = "A run is going. Closing this window stops it.\n\nStop the run and close?";

        /// <summary>Makes <paramref name="window"/> ask before it closes
        /// while <paramref name="isRunning"/> says a run is going. On No the
        /// window stays open and the run goes on. On Yes it closes, and the
        /// panel, unloaded, cancels the run.</summary>
        internal static void AskBeforeClosing(Window window, Func<bool> isRunning, string title)
        {
            if (window == null || isRunning == null)
            {
                return;
            }
            window.Closing += (object sender, CancelEventArgs e) =>
            {
                if (e.Cancel || !Running(isRunning))
                {
                    return;
                }
                if (!MayClose(title))
                {
                    e.Cancel = true;
                }
            };
        }

        private static bool Running(Func<bool> isRunning)
        {
            try
            {
                return isRunning();
            }
            catch (Exception)
            {
                return false;
            }
        }

        /// <summary>The answer to the question; Yes where it could not be
        /// shown, since a window is never held open for that.</summary>
        private static bool MayClose(string title)
        {
            try
            {
                return MessageBox.Show(Question, title ?? "", MessageBoxButton.YesNo, MessageBoxImage.Warning,
                                       MessageBoxResult.No) == MessageBoxResult.Yes;
            }
            catch (Exception)
            {
                return true;
            }
        }
    }
}
