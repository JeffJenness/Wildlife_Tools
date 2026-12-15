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

using System.Collections.Generic;
using ArcGIS.Desktop.Framework.Controls;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>What the codes of the Elements column mean: a ProWindow
    /// shell around <see cref="ElementCodesPanel"/>, opened by the button on
    /// the second tab of Weather Station Data. Non-modal, so that it can
    /// stay open beside the list (Jeff, 15 December 2026).</summary>
    public partial class ElementCodesWindow : ProWindow
    {
        public ElementCodesWindow()
        {
            InitializeComponent();
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            WindowFit.Apply(this);     // never larger than the screen
            panel.CloseRequested += (_, _) => Close();
        }

        internal void Fill(IReadOnlyList<ElementCode> codes, bool hourly) => panel.Fill(codes, hourly);
    }
}
