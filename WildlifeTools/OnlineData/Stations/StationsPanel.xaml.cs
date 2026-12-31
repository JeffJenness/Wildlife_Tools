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
using System.Collections.ObjectModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Threading;
using ArcGIS.Desktop.Core.Geoprocessing;

namespace WildlifeTools.OnlineData.Stations
{
    /// <summary>The whole content of the Weather Station Data window.</summary>
    public partial class StationsPanel : UserControl
    {
        internal const string HelpPage = "data-tools/weather-station-data.html";
        internal const string CloseQuestion =
            "The tool is still running. Close the window and stop it? Nothing is written. The files already downloaded are kept, "
            + "unless \"Keep the downloaded files for later runs\" is unchecked: then the files this run downloaded are deleted.";

        private readonly ObservableCollection<StationRow> _rows = new ObservableCollection<StationRow>();
        private CancellationTokenSource _workCts;
        private bool _busy;
        private int _toolMessages;
        private bool _toolSaidCancelled;
        private StationsActions.Request _listed;     // the request the list on tab 2 answers
        private StationListing _listing;             // that list, as the tool wrote it
        private StationsActions.FolderChoice _folder; // the folder the box was last filled in with
        private List<ElementCode> _codes = new List<ElementCode>();
        private ElementCodesWindow _codesWindow;

        public event EventHandler CloseRequested;

        public StationsPanel()
        {
            InitializeComponent();
            StationGrid.ItemsSource = _rows;
            ReportCopy.Attach(CopyReportButton, LogBox);
            global::WildlifeTools.PythonCopy.Attach(CopyPythonButton, GetButton, PythonCommandAsync, SetStatus);
            DateTime today = DateTime.Today;
            LastDay.SelectedDate = today.AddDays(-5);
            FirstDay.SelectedDate = new DateTime(today.Year - 1, 1, 1);
            ShowFolderInUse();
            Loaded += OnLoaded;
            Unloaded += (_, _) => _workCts?.Cancel();
        }

        internal bool IsRunning => _busy;

        private async void OnLoaded(object sender, RoutedEventArgs e)
        {
            try
            {
                List<StationArea> areas = await StationsActions.ListAreasAsync();
                AreaBox.ItemsSource = areas;
                AreaBox.SelectedIndex = 0;
                // where this project's last run saved them; the first time, the project's default geodatabase
                string project = StationsActions.ProjectPath();
                string gdb = StationsActions.DefaultGeodatabase();
                StationOutputs.Place standard = string.IsNullOrEmpty(gdb) ? null : new StationOutputs.Place { Container = gdb };
                StationOutputs.Place stations = StationOutputs.Recall(project, table: false) ?? standard;
                StationOutputs.Place table = StationOutputs.Recall(project, table: true) ?? standard;
                if (stations != null)
                {
                    StationsPathBox.Text = await StationsActions.FreeNameAsync(stations, "Weather_Stations");
                }
                if (table != null)
                {
                    TablePathBox.Text = await StationsActions.FreeNameAsync(table, "Weather_Station_Records");
                }
            }
            catch (Exception ex)
            {
                SetStatus("The map's layers could not be listed: " + ex.Message);
            }
        }

        // ---- the folder of downloaded files: the box always says which one is used
        /// <summary>Fills the box with the folder a run would use now, and
        /// says so when that is not the folder the tool remembers, or when
        /// the remembered one is gone.</summary>
        private void ShowFolderInUse()
        {
            try
            {
                _folder = StationsActions.FolderInUse();
                FolderBox.Text = _folder.Folder;
            }
            catch (Exception)
            {
                _folder = null;      // the box stays as it is; the run says which folder it uses
            }
            ShowFolderWarning();
        }

        private void ShowFolderWarning()
        {
            bool asFilled = _folder != null && StationsActions.SameFolder(FolderBox.Text, _folder.Folder);
            string text = !asFilled ? null
                : _folder.Lost != null
                    ? "The folder the tool remembers, " + _folder.Lost + ", cannot be found. If it is on a drive that is not "
                      + "connected, connect the drive and open this window again. Until then the folder above is used."
                : _folder.Remade && !System.IO.Directory.Exists(_folder.Folder)
                    ? "This folder, remembered from an earlier run, is no longer there. It is made again, and the files are "
                      + "downloaded afresh."
                : null;
            FolderWarning.Text = text ?? "";
            FolderWarning.Visibility = text == null ? Visibility.Collapsed : Visibility.Visible;
        }

        private void OnFolderLeft(object sender, RoutedEventArgs e)
        {
            if (string.IsNullOrWhiteSpace(FolderBox.Text))
            {
                ShowFolderInUse();
            }
        }

        private void OnFolderChanged(object sender, TextChangedEventArgs e) => ShowFolderWarning();

        /// <summary>The folder to give the tool: the one in the box. Only
        /// when the box holds the default folder in place of a remembered
        /// one that cannot be found is nothing given, so that the tool
        /// goes on remembering that folder, and says so.</summary>
        private string FolderForRun()
        {
            if (string.IsNullOrWhiteSpace(FolderBox.Text))
            {
                ShowFolderInUse();
            }
            string text = (FolderBox.Text ?? "").Trim();
            return _folder?.Lost != null && StationsActions.SameFolder(text, _folder.Folder) ? "" : text;
        }

        private void OnCodes(object sender, RoutedEventArgs e)
        {
            try
            {
                if (_codesWindow == null)
                {
                    _codesWindow = new ElementCodesWindow { Owner = Window.GetWindow(this) };
                    _codesWindow.Closed += (_, _) => _codesWindow = null;
                }
                _codesWindow.Fill(_codes, _listed?.TimeStep == StationsActions.StepHourly);
                _codesWindow.Show();
                WindowFit.Refit(_codesWindow);
                _codesWindow.Activate();
            }
            catch (Exception ex)
            {
                SetStatus("The list of codes could not be shown: " + ex.Message);
            }
        }

        private StationArea Area => AreaBox.SelectedItem as StationArea;

        private void OnAreaChanged(object sender, SelectionChangedEventArgs e)
        {
            StationArea a = Area;
            AreaNote.Text = a?.Note ?? "";
            DistancePanel.Visibility = a != null && a.Kind == StationArea.KindLayer ? Visibility.Visible : Visibility.Collapsed;
            IdsBox.Visibility = a != null && a.Kind == StationArea.KindIds ? Visibility.Visible : Visibility.Collapsed;
            if (a != null && a.NeedsDistance && (DistanceBox.Text ?? "").Trim() == "0")
            {
                DistanceBox.Text = "10";
            }
        }

        private string TimeStep => StepMonthly.IsChecked == true ? StationsActions.StepMonthly
            : StepHourly.IsChecked == true ? StationsActions.StepHourly : StationsActions.StepDaily;

        /// <summary>The request of tab 1, or null with the reason shown.</summary>
        private StationsActions.Request RequestOfTab1()
        {
            StationArea a = Area;
            if (a == null)
            {
                SetStatus("Choose a study area.");
                return null;
            }
            if (FirstDay.SelectedDate == null || LastDay.SelectedDate == null)
            {
                SetStatus("Give the first and last days.");
                return null;
            }
            if (FirstDay.SelectedDate > LastDay.SelectedDate)
            {
                SetStatus("The first day is later than the last day.");
                return null;
            }
            var r = new StationsActions.Request
            {
                Area = a,
                TimeStep = TimeStep,
                First = FirstDay.SelectedDate.Value,
                Last = LastDay.SelectedDate.Value,
                Clock = ClockUtc.IsChecked == true ? StationsActions.ClockUtc : StationsActions.ClockLocal,
            };
            if (a.Kind == StationArea.KindIds)
            {
                if (string.IsNullOrWhiteSpace(IdsBox.Text))
                {
                    SetStatus("Give one or more NOAA station IDs, separated by commas.");
                    return null;
                }
                r.Ids = IdsBox.Text.Trim();
            }
            if (a.Kind == StationArea.KindLayer)
            {
                if (!double.TryParse((DistanceBox.Text ?? "").Trim(), NumberStyles.Float, CultureInfo.CurrentCulture, out double km)
                    || km < 0)
                {
                    SetStatus("Give the distance in kilometers: 0 or more.");
                    return null;
                }
                if (a.NeedsDistance && km <= 0)
                {
                    SetStatus("Points and polylines hold no stations of their own: give the distance around them in which stations are used.");
                    return null;
                }
                r.DistanceKm = km;
            }
            return r;
        }

        private async void OnList(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            StationsActions.Request r = RequestOfTab1();
            if (r == null)
            {
                return;
            }
            r.Folder = FolderForRun();
            r.ListFile = Path.Combine(Path.GetTempPath(), "WildlifeTools_stations_" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".json");
            SetBusy(true);
            try
            {
                bool ok = await RunToolAsync(r);
                if (!ok)
                {
                    return;
                }
                StationListing listing = StationListing.Read(r.ListFile);
                _rows.Clear();
                foreach (StationRow row in listing.Rows)
                {
                    _rows.Add(row);
                }
                _listed = r;
                _listing = listing;
                _codes = listing.Codes;
                CodesButton.IsEnabled = _codes.Count > 0;
                _codesWindow?.Fill(_codes, r.TimeStep == StationsActions.StepHourly);
                CultureInfo cc = CultureInfo.CurrentCulture;
                ListSummary.Text = listing.Rows.Count == 0
                    ? "No station of this study area has data for these dates."
                    : listing.Rows.Count.ToString("N0", cc) + " station" + (listing.Rows.Count == 1 ? "" : "s") + " with data from "
                      + listing.From + " to " + listing.To + ". " + listing.DownloadWords
                      + (string.IsNullOrEmpty(listing.InventoryEnds) ? ""
                         : " NOAA's inventory of hourly records ends in " + listing.InventoryEnds + ": records active then are listed, and their files say how far they reach.")
                      + (listing.LeftOut.Count == 0 ? ""
                         : " " + listing.LeftOut.Count.ToString("N0", cc) + " hourly record" + (listing.LeftOut.Count == 1 ? " is" : "s are")
                           + " left out: NOAA's two station lists place the ID more than 5 km apart, so the hourly reports are not taken to continue the daily record of that ID (the report names each one).")
                      // Jeff, 7 December 2026: nothing is removed for being near; the user sees the pairs
                      + (listing.NearCount == 0 ? ""
                         : " " + listing.NearCount.ToString("N0", cc) + " of the stations listed " + (listing.NearCount == 1 ? "has" : "have")
                           + " another record of the list within " + listing.NearKm.ToString("0.##", cc) + " km (the last column names "
                           + "it). NOAA lists some places under more than one ID, and separate instruments can stand at one place: "
                           + "its lists do not say which. To count such a place once, uncheck one of the two.");
                foreach (string line in listing.LeftOut)
                {
                    Log("Left out: " + line);
                }
                GetButton.IsEnabled = listing.Rows.Count > 0;
                Step(100, "Listed. Only NOAA's station lists were downloaded.");
                Tabs.SelectedIndex = 1;
            }
            catch (Exception ex)
            {
                SetStatus("The list could not be read: " + ex.Message);
            }
            finally
            {
                try { File.Delete(r.ListFile); } catch { }
                SetBusy(false);
            }
        }

        /// <summary>The request for the checked stations, read from the window
        /// as it is now, or null with what is missing said. Get the data
        /// and the Copy Python button both take it from here. Only called
        /// with a listing shown.</summary>
        private StationsActions.Request RequestToGet()
        {
            List<string> ids = _rows.Where(x => x.Use).Select(x => x.Id).ToList();
            if (ids.Count == 0)
            {
                SetStatus("Check at least one station.");
                return null;
            }
            if (string.IsNullOrWhiteSpace(StationsPathBox.Text) || string.IsNullOrWhiteSpace(TablePathBox.Text))
            {
                SetStatus("Give the station feature class and the table of values.");
                return null;
            }
            return new StationsActions.Request
            {
                Area = _listed.Area,
                Ids = string.Join(", ", ids),
                TimeStep = _listed.TimeStep,
                First = _listed.First,
                Last = _listed.Last,
                Clock = _listed.Clock,
                StationsPath = StationsPathBox.Text.Trim(),
                TablePath = TablePathBox.Text.Trim(),
                Folder = FolderForRun(),
                KeepDownloads = KeepDownloadsBox.IsChecked == true,
                KeepFlagged = KeepFlaggedBox.IsChecked == true,
            };
        }

        /// <summary>The Python command of the run that Get the data would
        /// start now, for the Copy Python button, or null when a choice is
        /// still missing (the window has then said which). Nothing is run
        /// and nothing is asked of NOAA.</summary>
        private async Task<string> PythonCommandAsync()
        {
            if (_busy || _listed == null)
            {
                return null;
            }
            StationsActions.Request r = RequestToGet();
            return r == null ? null : await StationsActions.PythonAsync(r);
        }

        private async void OnGet(object sender, RoutedEventArgs e)
        {
            if (_busy || _listed == null)
            {
                return;
            }
            StationsActions.Request r = RequestToGet();
            if (r == null)
            {
                return;
            }
            SetBusy(true);
            try
            {
                if (!await OnlineReplace.ConfirmAsync("Weather Station Data", r.StationsPath, r.TablePath))
                {
                    SetStatus(OnlineReplace.NotStarted);
                    return;
                }
                // The window has no box for the largest download: it asks before a large one, and a Yes allows
                // it (Jeff, 29 December 2026).
                string large = StationsActions.LargeDownloadQuestion(_rows.Where(x => x.Use), _listing, r.KeepDownloads,
                                                                     out long mayDownload);
                if (large != null)
                {
                    bool yes;
                    try
                    {
                        yes = StationsActions.Confirm(large);
                    }
                    catch (Exception)
                    {
                        yes = false;            // nobody could be asked: a large download is not started unasked
                    }
                    if (!yes)
                    {
                        SetStatus(StationsActions.LargeNotStarted);
                        return;
                    }
                    r.MaxDownloadGb = StationsActions.MaxGbFor(mayDownload);
                }
                if (await RunToolAsync(r))
                {
                    StationOutputs.Remember(StationsActions.ProjectPath(), r.StationsPath, r.TablePath);
                    // Jeff, 15 December 2026, opened the entry and missed the map extent
                    Log("The window gets the data by station ID, so the Geoprocessing History holds the IDs of the stations you "
                        + "checked, and no study area. Run again from there, the tool gets the same stations, whatever the map "
                        + "shows by then.");
                    Log("This run is recorded in the Geoprocessing History (Analysis tab, History). Right-click its entry there "
                        + "and choose Copy Python Command to repeat it from a script. ArcGIS Pro does not record where the "
                        + "toolbox is for a run started from a window, so the first line of the copied command names the wrong "
                        + "toolbox. Replace that line with this one:");
                    Log("    arcpy.ImportToolbox(r\"" + StationsActions.ToolboxPath + "\")");
                    Step(100, "Done.");
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        /// <summary>Runs the tool and shows its messages and progress as they
        /// come. True when it ended well.</summary>
        private async Task<bool> RunToolAsync(StationsActions.Request r)
        {
            SetStatus(null);
            Tabs.SelectedIndex = 2;
            var cts = _workCts = new CancellationTokenSource();
            LogBox.Document.Blocks.Clear();
            try
            {
                Step(1, r.ListFile != null ? "Listing the stations..." : "Starting the geoprocessing tool...");
                _toolMessages = 0;
                _toolSaidCancelled = false;
                IGPResult result = await StationsActions.RunToolAsync(r,
                    (text, severity) => Dispatcher.BeginInvoke(new Action(() => OnToolMessage(text, severity))),
                    (label, percent) => Dispatcher.BeginInvoke(new Action(() =>
                    {
                        if (!string.IsNullOrEmpty(label))
                        {
                            ProgressText.Text = label;
                        }
                        if (percent >= 0)
                        {
                            Progress.Value = Math.Min(100, percent);
                        }
                    })), cts.Token);
                await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Background);
                if (_toolMessages == 0)
                {
                    foreach (var m in result.Messages)
                    {
                        OnToolMessage(m.Text ?? "", StationsActions.Severity(m));
                    }
                }
                if (result.IsCanceled || cts.IsCancellationRequested)
                {
                    if (!_toolSaidCancelled)
                    {
                        Log("Cancelled.");
                    }
                    Step(0, "Cancelled.");
                    return false;
                }
                if (result.IsFailed)
                {
                    Step(0, "Stopped. The report below says why.");
                    return false;
                }
                return true;
            }
            catch (OperationCanceledException)
            {
                Log("Cancelled.");
                Step(0, "Cancelled.");
                return false;
            }
            catch (Exception ex)
            {
                Log("Stopped: " + ex.Message);
                Step(0, "Stopped: " + ex.Message);
                return false;
            }
        }

        private void OnToolMessage(string text, int severity)
        {
            _toolMessages++;
            if (OnlineReport.IsBoilerplate(text))
            {
                return;
            }
            if (OnlineReport.SaysCancelled(text))
            {
                _toolSaidCancelled = true;
            }
            Log(OnlineReport.Line(text, severity));
        }

        private void OnCheckAll(object sender, RoutedEventArgs e)
        {
            foreach (StationRow row in _rows)
            {
                row.Use = true;
            }
        }

        private void OnCheckNone(object sender, RoutedEventArgs e)
        {
            foreach (StationRow row in _rows)
            {
                row.Use = false;
            }
        }

        // Browse: the folder of downloaded files is a folder on disk outside every project, and may be on a
        // network drive, so Windows' own folder dialog is used (as for the folder of a Movebank dataset) and not
        // ArcGIS Pro's dialog of the project's folders. It opens at the folder in the box, or at the folder the
        // tool remembers. (Jeff, 7 December 2026.)
        private void OnBrowseFolder(object sender, RoutedEventArgs e)
        {
            try
            {
                var dlg = new Microsoft.Win32.OpenFolderDialog
                {
                    Title = "Choose the folder for the files downloaded from NOAA",
                };
                string start = StationsActions.FolderToStartIn(FolderBox.Text);
                if (!string.IsNullOrEmpty(start))
                {
                    dlg.InitialDirectory = start;
                }
                if (dlg.ShowDialog(Window.GetWindow(this)) == true && !string.IsNullOrWhiteSpace(dlg.FolderName))
                {
                    FolderBox.Text = dlg.FolderName;
                }
            }
            catch (Exception ex)
            {
                SetStatus("The folder could not be chosen: " + ex.Message + " Type its path in the box.");
            }
        }

        // Browse for the two outputs: ArcGIS Pro's own save dialog, because these are datasets (a feature class or
        // a table in a geodatabase, or a shapefile, a dBASE table or comma-separated text in a folder). Jeff,
        // 7 December 2026: "A Browse button should be a standard function for all our tools that ask for a
        // location to save or create data."
        private void OnBrowseStations(object sender, RoutedEventArgs e)
        {
            try
            {
                string path = StationsActions.BrowseStations(StationsPathBox.Text);
                if (!string.IsNullOrEmpty(path))
                {
                    StationsPathBox.Text = path;
                }
            }
            catch (Exception)
            {
                // outside ArcGIS Pro there is no such dialog: the path is typed
            }
        }

        private void OnBrowseTable(object sender, RoutedEventArgs e)
        {
            try
            {
                string path = StationsActions.BrowseTable(TablePathBox.Text);
                if (!string.IsNullOrEmpty(path))
                {
                    TablePathBox.Text = path;
                }
            }
            catch (Exception)
            {
                // outside ArcGIS Pro there is no such dialog: the path is typed
            }
        }

        private void OnCancel(object sender, RoutedEventArgs e) => _workCts?.Cancel();

        private void OnClose(object sender, RoutedEventArgs e) => CloseRequested?.Invoke(this, EventArgs.Empty);

        private void SetBusy(bool busy)
        {
            _busy = busy;
            ListButton.IsEnabled = !busy;
            GetButton.IsEnabled = !busy && _listed != null && _rows.Count > 0;
            CancelButton.IsEnabled = busy;
            if (!busy)
            {
                ShowFolderWarning();     // a run makes a folder that was gone
            }
        }

        private void Step(double percent, string text)
        {
            Progress.Value = Math.Max(0, Math.Min(100, percent));
            ProgressText.Text = text;
        }

        /// <summary>Adds one item to the report, as the other Online Data
        /// windows do: a bulleted paragraph; a line that starts with spaces
        /// is a detail of the item above it.</summary>
        private void Log(string line)
        {
            bool detail = line.StartsWith("    ", StringComparison.Ordinal);
            var para = new Paragraph
            {
                Margin = detail ? new Thickness(34, 0, 0, 1) : new Thickness(16, LogBox.Document.Blocks.Count == 0 ? 0 : 8, 0, 0),
                TextIndent = detail ? 0 : -14,
                LineHeight = double.NaN,
            };
            para.Inlines.Add(new Run(detail ? line.Trim() : "•  " + line));
            LogBox.Document.Blocks.Add(para);
            LogBox.ScrollToEnd();
        }

        private void SetStatus(string message)
        {
            StatusText.Text = message ?? "";
            StatusText.Visibility = string.IsNullOrEmpty(message) ? Visibility.Collapsed : Visibility.Visible;
        }

        private void OnLink(object sender, System.Windows.Navigation.RequestNavigateEventArgs e)
        {
            try
            {
                global::WildlifeTools.SafeLink.Open(e.Uri.AbsoluteUri);
            }
            catch (Exception)
            {
            }
            e.Handled = true;
        }

        private void OnHelp(object sender, RoutedEventArgs e)
        {
            try
            {
                global::WildlifeTools.WebHelp.Open(HelpPage);
            }
            catch (Exception)
            {
            }
        }
    }
}
