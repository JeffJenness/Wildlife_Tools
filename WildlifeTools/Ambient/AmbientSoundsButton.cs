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
using ArcGIS.Desktop.Framework;
using ArcGIS.Desktop.Framework.Contracts;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// Ribbon button for the Ambient Sounds window ("Take a Break" group).
    /// Opens ONE shared window that is not modal (like Ripples, Sudoku and
    /// the Sliding Puzzle), so the user can keep working in ArcGIS Pro while
    /// the sounds play; clicking the button again brings the window forward.
    /// </summary>
    internal sealed class AmbientSoundsButton : Button
    {
        private static AmbientSoundsWindow _window;

        protected override void OnClick()
        {
            try
            {
                if (_window != null)
                {
                    if (_window.WindowState == System.Windows.WindowState.Minimized) _window.WindowState = System.Windows.WindowState.Normal;
                    _window.Activate();
                    return;
                }
                _window = new AmbientSoundsWindow { Owner = FrameworkApplication.Current.MainWindow };
                _window.Closed += (_, __) => _window = null;
                _window.Show();                     // not modal
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    $"Could not open the Ambient Sounds window:{Environment.NewLine}{Environment.NewLine}{ex.Message}",
                    "Ambient Sounds");
            }
        }
    }
}
