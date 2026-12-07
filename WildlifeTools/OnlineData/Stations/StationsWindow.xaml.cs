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
using ArcGIS.Desktop.Framework.Controls;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>The Weather Station Data window: a ProWindow shell around
    /// <see cref="StationsPanel"/>. Non-modal, one shared instance.</summary>
    public partial class StationsWindow : ProWindow
    {
        private static StationsWindow _instance;

        public StationsWindow()
        {
            InitializeComponent();
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            WindowFit.Apply(this);     // never larger than the screen
            panel.CloseRequested += (_, _) => Close();
            Closing += OnClosing;
        }

        /// <summary>A window closed in the middle of a run would stop the run: so it asks first.</summary>
        private void OnClosing(object sender, System.ComponentModel.CancelEventArgs e)
        {
            if (!panel.IsRunning)
            {
                return;
            }
            bool yes;
            try
            {
                yes = MessageBox.Show(StationsPanel.CloseQuestion, "Weather Station Data", System.Windows.MessageBoxButton.YesNo,
                    System.Windows.MessageBoxImage.Warning, System.Windows.MessageBoxResult.No) == System.Windows.MessageBoxResult.Yes;
            }
            catch (Exception)
            {
                yes = true;
            }
            if (!yes)
            {
                e.Cancel = true;
            }
        }

        internal static void ShowWindow()
        {
            if (_instance == null)
            {
                _instance = new StationsWindow
                {
                    Owner = FrameworkApplication.Current.MainWindow,
                };
                _instance.Closed += (_, _) => _instance = null;
            }
            _instance.Show();
            WindowFit.Refit(_instance);
            _instance.Activate();
        }
    }

    /// <summary>Data Tools group, Online Data, Climate row: opens the Weather Station Data window.</summary>
    internal sealed class StationsButton : Button
    {
        protected override void OnClick()
        {
            try
            {
                StationsWindow.ShowWindow();
            }
            catch (Exception ex)
            {
                MessageBox.Show("Could not open the Weather Station Data window:" + Environment.NewLine + Environment.NewLine
                    + ex.Message, "Weather Station Data");
            }
        }
    }
}
