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

namespace WildlifeTools.OnlineData.Era5
{
    /// <summary>
    /// The ERA5 Climate Data window: a ProWindow shell around
    /// <see cref="Era5Panel"/>. Non-modal, one shared instance.
    /// </summary>
    public partial class Era5Window : ProWindow
    {
        private static Era5Window _instance;

        public Era5Window()
        {
            InitializeComponent();
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            WindowFit.Apply(this);     // never larger than the screen
            panel.CloseRequested += (_, _) => Close();
            Closing += OnClosing;
        }

        /// <summary>A window closed in the middle of a run would stop the
        /// run (and a wait of many minutes with it): so it asks first.</summary>
        private void OnClosing(object sender, System.ComponentModel.CancelEventArgs e)
        {
            if (!panel.IsRunning)
            {
                return;
            }
            bool yes;
            try
            {
                yes = Era5Actions.Confirm(Era5Panel.CloseQuestion);
            }
            catch (Exception)
            {
                yes = true;             // the question could not be shown: a window is never held open for that
            }
            if (!yes)
            {
                e.Cancel = true;
            }
            // on Yes the window closes, and the panel, unloaded, cancels the run: no file is written, and a
            // request that waits at Copernicus is taken out of its queue
        }

        internal static void ShowWindow()
        {
            if (_instance == null)
            {
                _instance = new Era5Window
                {
                    Owner = FrameworkApplication.Current.MainWindow,
                };
                _instance.Closed += (_, _) => _instance = null;
            }
            _instance.Show();
            _instance.Activate();
        }
    }

    /// <summary>Data Tools group, Online Data: opens the ERA5 Climate Data window.</summary>
    internal sealed class Era5Button : Button
    {
        protected override void OnClick()
        {
            try
            {
                Era5Window.ShowWindow();
            }
            catch (Exception ex)
            {
                MessageBox.Show(
                    "Could not open the ERA5 Climate Data window:"
                    + Environment.NewLine + Environment.NewLine + ex.Message,
                    "ERA5 Climate Data");
            }
        }
    }
}
