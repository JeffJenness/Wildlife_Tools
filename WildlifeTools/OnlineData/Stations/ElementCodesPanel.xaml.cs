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
using System.Windows;
using System.Windows.Controls;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>The content of <see cref="ElementCodesWindow"/>.</summary>
    public partial class ElementCodesPanel : UserControl
    {
        internal const string HelpPlace = StationsPanel.HelpPage + "#elements";

        private IReadOnlyList<ElementCode> _codes = new List<ElementCode>();

        public event EventHandler CloseRequested;

        public ElementCodesPanel()
        {
            InitializeComponent();
        }

        /// <summary>Shows the codes of a listing. For an hourly one they are
        /// the columns of the hourly table, which has no list of elements
        /// for each station.</summary>
        internal void Fill(IReadOnlyList<ElementCode> codes, bool hourly)
        {
            _codes = codes ?? new List<ElementCode>();
            Intro.Text = hourly
                ? "The columns an hourly table can have, with the units the tool writes. NOAA's lists do not say which of them "
                  + "a station reports."
                : "The codes of the Elements column are NOAA's names for what a station records each day. A daily table has a "
                  + "column for each, under the same code, in the units given here.";
            bool some = !hourly && _codes.Any(c => c.Listed);
            ListedBox.Visibility = hourly ? Visibility.Collapsed : Visibility.Visible;
            ListedBox.IsEnabled = some;
            ListedBox.IsChecked = some;
            HelpLink.IsEnabled = !hourly;
            Show();
        }

        private void Show()
        {
            string find = (FindBox.Text ?? "").Trim();
            bool listed = ListedBox.IsChecked == true;
            List<ElementCode> rows = _codes.Where(c => (!listed || c.Listed)
                && (find.Length == 0 || Has(c.Code, find) || Has(c.Meaning, find) || Has(c.Units, find))).ToList();
            CodeGrid.ItemsSource = rows;
            CountRun.Text = rows.Count.ToString("N0", CultureInfo.CurrentCulture) + (rows.Count == 1 ? " code. " : " codes. ");
        }

        private static bool Has(string text, string find) =>
            (text ?? "").IndexOf(find, StringComparison.CurrentCultureIgnoreCase) >= 0;

        private void OnFind(object sender, TextChangedEventArgs e) => Show();

        private void OnListed(object sender, RoutedEventArgs e) => Show();

        private void OnHelp(object sender, RoutedEventArgs e) => global::WildlifeTools.WebHelp.Open(HelpPlace);

        private void OnClose(object sender, RoutedEventArgs e) => CloseRequested?.Invoke(this, EventArgs.Empty);
    }
}
