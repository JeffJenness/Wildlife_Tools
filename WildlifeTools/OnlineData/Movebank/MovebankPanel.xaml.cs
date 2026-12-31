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
using System.Windows.Threading;

namespace WildlifeTools.OnlineData.Movebank
{
    /// <summary>
    /// The content of the Movebank Animal Tracks window. It searches the
    /// Movebank Data Repository itself, and reaches ArcGIS Pro only through
    /// <see cref="MovebankActions"/>, from clicks, so the panel can be built
    /// and drawn outside Pro.
    /// </summary>
    public partial class MovebankPanel : UserControl
    {
        public event EventHandler CloseRequested;

        private const int PageSize = 25;
        private readonly MovebankClient _mb = new MovebankClient();
        private readonly MovebankAccount _account = new MovebankAccount();
        private readonly ObservableCollection<StudyRow> _studyRows = new ObservableCollection<StudyRow>();
        private MovebankStudy _study;           // the study selected on tab 1 (in place of _chosen)
        private bool _studyMode;                // tab 1 lists studies in Movebank, not the repository
        // Tab 1 lists the studies the account may NOT download (a study mode too). Nothing is fetched from
        // that list: it shows who owns a study, and the Choose button opens the study's page at Movebank.
        private bool _noAccess;
        private readonly ObservableCollection<StudyRow> _otherRows = new ObservableCollection<StudyRow>();
        private MovebankStudy _lockedStudy;     // the one selected in that list (never _study: it cannot go to tab 2)
        private object _chooseTip;              // the Choose button's own hover help
        private int _terms;                     // of _study: 0 not yet asked, 1 shown and to be accepted, 2 already accepted
        private string _noteA, _noteB;          // the repository's notes, kept while the studies' notes are shown
        private readonly ObservableCollection<PackageRow> _rows = new ObservableCollection<PackageRow>();
        private CancellationTokenSource _searchCts, _filesCts, _workCts;
        private string _searchText, _searchSensor;
        private int _page;
        private long _total;
        private MovebankPackage _chosen;        // the dataset selected on tab 1
        private string _folder;                 // a folder on disk, used in place of _chosen
        private bool _busy, _loadedOnce;
        private int _toolMessages;
        private bool _toolSaidCancelled;

        // sensor names as the repository writes them
        private static readonly string[] Sensors =
        {
            "Any sensor", "GPS", "Argos Doppler Shift", "Radio Transmitter", "Solar Geolocator", "Bird Ring",
        };

        public MovebankPanel()
        {
            InitializeComponent();
            foreach (string s in Sensors)
            {
                SensorBox.Items.Add(s);
            }
            SensorBox.SelectedIndex = 0;
            ResultsGrid.ItemsSource = _rows;
            _noteA = NoteA.Text;
            _noteB = NoteB.Text;
            var anywhere = Gbif.GbifActions.AreaChoice.World();
            anywhere.Label = "Anywhere";
            AreaBox.Items.Add(anywhere);
            AreaBox.SelectedIndex = 0;
            ShowAccount();
            ReportCopy.Attach(CopyReportButton, LogBox);
            global::WildlifeTools.PythonCopy.Attach(CopyPythonButton, GetButton, PythonCommandAsync, SetStatus);
            DrawDetail();                           // the details box says what to click
            Loaded += OnLoaded;
            Unloaded += (_, _) =>
            {
                _searchCts?.Cancel();
                _filesCts?.Cancel();
                _workCts?.Cancel();
            };
        }

        private async void OnLoaded(object sender, RoutedEventArgs e)
        {
            if (_loadedOnce)
            {
                return;
            }
            _loadedOnce = true;
            try
            {
                PointsBox.Text = await MovebankActions.DefaultOutputPathAsync("Movebank_points");
                LinesBox.Text = await MovebankActions.DefaultOutputPathAsync("Movebank_tracks");
            }
            catch (Exception)
            {
                // outside Pro, or no project: the user types the paths
            }
        }

        // =====================================================================
        //  finding a dataset
        // =====================================================================
        private async void OnSearch(object sender, RoutedEventArgs e)
        {
            if (_studyMode)
            {
                await SearchStudiesAsync();
                return;
            }
            _searchText = SearchBox.Text.Trim();
            _searchSensor = SensorBox.SelectedIndex > 0 ? (string)SensorBox.SelectedItem : null;
            _page = 0;
            _rows.Clear();
            await SearchPageAsync();
        }

        private async void OnMore(object sender, RoutedEventArgs e)
        {
            _page++;
            await SearchPageAsync();
        }

        private async Task SearchPageAsync()
        {
            _searchCts?.Cancel();
            var cts = _searchCts = new CancellationTokenSource();
            SearchNote.Text = "Asking the Movebank Data Repository...";
            MoreButton.IsEnabled = false;
            try
            {
                var (list, total) = await _mb.SearchAsync(_searchText, _searchSensor, _page, PageSize, cts.Token);
                if (cts.IsCancellationRequested)
                {
                    return;
                }
                _total = total;
                foreach (MovebankPackage p in list)
                {
                    _rows.Add(new PackageRow(p));
                }
                SearchNote.Text = _rows.Count == 0
                    ? "No published dataset matches. Try a scientific name, a common name, or fewer words."
                    : _total.ToString("N0", CultureInfo.CurrentCulture) + (_total == 1 ? " published dataset matches" : " published datasets match")
                      + (_rows.Count < _total ? "; showing the newest " + _rows.Count.ToString("N0", CultureInfo.CurrentCulture) + "." : ", newest first.");
                MoreButton.IsEnabled = _rows.Count < _total;
            }
            catch (OperationCanceledException)
            {
            }
            catch (Exception ex)
            {
                SearchNote.Text = Short(ex);
                if (_page > 0)
                {
                    // Show more failed: the page is asked for again by the next click. The button stayed
                    // disabled, and the rest of the list could be had only by searching again.
                    _page--;
                    MoreButton.IsEnabled = _rows.Count < _total;
                }
            }
        }

        private async void OnResultSelected(object sender, SelectionChangedEventArgs e)
        {
            if (ResultsGrid.SelectedItem is StudyRow srow)
            {
                ShowStudy(srow.Study);
                return;
            }
            if (!(ResultsGrid.SelectedItem is PackageRow row))
            {
                // nothing is selected (the list was cleared or searched again): the details go with it
                NoDataset();
                return;
            }
            MovebankPackage p = row.Package;
            _chosen = p;
            _study = null;
            ChooseButton.IsEnabled = true;
            ShowDetail(
                p.Title,
                string.Join("   ", new[]
                {
                    p.Taxa.Count > 0 ? string.Join(", ", p.Taxa) : null,
                    p.Animals >= 0 ? p.Animals.ToString("N0", CultureInfo.CurrentCulture) + " animals" : null,
                    p.Locations >= 0 ? p.Locations.ToString("N0", CultureInfo.CurrentCulture) + " locations" : null,
                    p.Sensors.Count > 0 ? string.Join(", ", p.Sensors) : null,
                    string.IsNullOrEmpty(p.License) ? null : "License: " + p.License,
                    string.IsNullOrEmpty(p.Doi) ? null : "DOI " + p.Doi,
                }.Where(s => s != null)),
                "Looking up its files...",
                string.IsNullOrEmpty(p.Citation) ? "" : "Cite as: " + p.Citation,
                string.Join(Environment.NewLine, new[]
                {
                    p.Authors.Count > 0 ? "Authors: " + string.Join("; ", p.Authors) : null,
                    string.IsNullOrEmpty(p.Issued) ? null : "Published: " + p.Issued,
                    p.Keywords.Count > 0 ? "Keywords: " + string.Join("; ", p.Keywords) : null,
                    p.Papers.Count == 0 ? null : (p.Papers.Count == 1 ? "Related publication: " : "Related publications: ")
                        + string.Join("; ", p.Papers) + (string.IsNullOrEmpty(p.Journal) ? "" : " (" + p.Journal + ")"),
                    "Where: the record holds no coordinates. Look for the place in the title, the keywords and the summary below.",
                }.Where(s => s != null)),
                p.Abstract ?? "");
            ShowChosen();
            _filesCts?.Cancel();
            var cts = _filesCts = new CancellationTokenSource();
            try
            {
                List<MovebankFile> files = await _mb.FilesAsync(p, cts.Token);
                if (cts.IsCancellationRequested || !ReferenceEquals(_chosen, p))
                {
                    return;
                }
                row.Files = files;
                SetDetailFiles(FilesSentence(files));
            }
            catch (OperationCanceledException)
            {
            }
            catch (Exception ex)
            {
                SetDetailFiles(Short(ex));
            }
        }

        /// <summary>No dataset is selected: the details box and tab 2 say so.</summary>
        private void NoDataset()
        {
            _filesCts?.Cancel();
            _chosen = null;
            _study = null;
            _lockedStudy = null;
            ChooseButton.IsEnabled = false;
            _detail = null;
            DrawDetail();
            ShowChosen();
        }

        // =====================================================================
        //  the details box
        // =====================================================================
        // The details of the dataset or study selected in the list: title, facts, files, citation, more,
        // summary. Null while nothing is selected, when the box says what to click.
        private string[] _detail;
        private System.Windows.Documents.Run _detailFiles;      // the sentence about the files, which arrives later

        /// <summary>Shows the details of what is selected in the list. They go
        /// into ONE read-only box, so that the user can select any part of
        /// the text and copy it, or copy all of it with the Copy report
        /// button, and cannot change it.</summary>
        private void ShowDetail(string title, string facts, string files, string citation, string more, string summary)
        {
            _detail = new[] { title ?? "", facts ?? "", files ?? "", citation ?? "", more ?? "", summary ?? "" };
            DrawDetail();
        }

        /// <summary>The sentence about the files of a published dataset is
        /// looked up after the rest is shown. It is put in place without
        /// redrawing the box, which would lose what the user has selected.</summary>
        private void SetDetailFiles(string files)
        {
            if (_detail == null)
            {
                return;
            }
            _detail[2] = files ?? "";
            if (_detailFiles != null && _detail[2].Length > 0)
            {
                _detailFiles.Text = _detail[2];
            }
            else
            {
                DrawDetail();
            }
        }

        private void DrawDetail()
        {
            var blocks = DetailBox.Document.Blocks;
            blocks.Clear();
            _detailFiles = null;
            if (_detail == null)
            {
                blocks.Add(DetailLine(_noAccess
                    ? "Click a study in the list to see who owns it. Then click Open the study's page at Movebank to read more about it."
                    : _studyMode
                    ? "Click a study in the list to see its details here. Then click Choose this study to go on to tab 2."
                    : "Click a dataset in the list to see its details here. Then click Choose this dataset to go on to tab 2.", 0));
                CopyDetailButton.IsEnabled = false;
                return;
            }
            // In ReportCopy.PlainText a paragraph with space above it starts after a blank line.
            var titleLine = DetailLine(_detail[0], 0);
            titleLine.FontWeight = FontWeights.SemiBold;
            blocks.Add(titleLine);
            if (_detail[1].Length > 0)
            {
                blocks.Add(DetailLine(_detail[1], 2));
            }
            if (_detail[2].Length > 0)
            {
                var filesLine = DetailLine(_detail[2], 2);
                _detailFiles = (System.Windows.Documents.Run)filesLine.Inlines.FirstInline;
                blocks.Add(filesLine);
            }
            if (_detail[3].Length > 0)
            {
                blocks.Add(DetailLine(_detail[3], 8));
            }
            bool firstMore = true;
            foreach (string line in _detail[4].Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries))
            {
                blocks.Add(DetailLine(line, firstMore ? 8 : 1));
                firstMore = false;
            }
            if (_detail[5].Length > 0)
            {
                blocks.Add(DetailLine(_detail[5], 8));
            }
            DetailBox.ScrollToHome();
            CopyDetailButton.IsEnabled = true;
        }

        private static System.Windows.Documents.Paragraph DetailLine(string text, double spaceAbove) =>
            new System.Windows.Documents.Paragraph(new System.Windows.Documents.Run(text))
            {
                Margin = new Thickness(0, spaceAbove, 0, 0),
                LineHeight = double.NaN,
            };

        /// <summary>Copy report, beside the details box: the details as plain text.</summary>
        private void OnCopyDetail(object sender, RoutedEventArgs e) =>
            ReportCopy.Copy(CopyDetailButton, DetailText());

        /// <summary>The details box as plain text (for copying, and for tests).</summary>
        internal string DetailText() => _detail == null ? "" : ReportCopy.PlainText(DetailBox.Document);

        /// <summary>Choose this dataset: on to tab 2 with the dataset whose details are shown.</summary>
        private void OnChoose(object sender, RoutedEventArgs e)
        {
            if (_noAccess)
            {
                // a study the account may not download cannot go to tab 2: the button opens its page instead
                if (_lockedStudy == null)
                {
                    SetStatus("Click a study in the list first.");
                    return;
                }
                SetStatus(null);
                OpenUrl(_lockedStudy.Page);
                return;
            }
            if (_chosen == null && _study == null)
            {
                SetStatus(_studyMode ? "Click a study in the list first." : "Click a dataset in the list first.");
                return;
            }
            if (_folder != null)
            {
                _folder = null;                      // the dataset just chosen replaces a folder on disk
            }
            ShowChosen();
            SetStatus(null);
            Tabs.SelectedIndex = 1;
        }

        private void OnResultDoubleClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
        {
            // a double-click on a row chooses it; on a header or the empty part, nothing
            var from = e.OriginalSource as DependencyObject;
            while (from != null && !(from is DataGridRow))
            {
                from = from is System.Windows.Media.Visual || from is System.Windows.Media.Media3D.Visual3D
                    ? System.Windows.Media.VisualTreeHelper.GetParent(from) : LogicalTreeHelper.GetParent(from);
            }
            if (((from as DataGridRow)?.Item is PackageRow && _chosen != null)
                || ((from as DataGridRow)?.Item is StudyRow && (_study != null || (_noAccess && _lockedStudy != null))))
            {
                OnChoose(sender, e);
            }
        }

        /// <summary>Clear: the search box, the list and the chosen dataset.</summary>
        private void OnClear(object sender, RoutedEventArgs e)
        {
            _searchCts?.Cancel();
            SearchBox.Text = "";
            SensorBox.SelectedIndex = 0;
            _page = 0;
            _total = 0;
            _rows.Clear();
            _studyRows.Clear();
            _otherRows.Clear();
            MoreButton.IsEnabled = false;
            SearchNote.Text = _noAccess
                ? "The list is empty. Type a species, a place or any other word and click Search, or click Search with the "
                  + "box empty to list every study your account can see and may not download."
                : _studyMode
                ? "The list is empty. Type a species, a place or any other word and click Search, or click Search with the "
                  + "box empty to list every study your account may download."
                : "The list is empty. Type a species, a place or any other word and click Search, or click Search "
                  + "with the box empty to list every published dataset.";
            NoDataset();
            SetStatus(null);
            SearchBox.Focus();
        }

        // above this many bytes the window says, as soon as a dataset is selected, that the dataset is large
        // (the tool warns at the same size when it runs: movebank_tracks.LARGE_FETCH)
        internal const long LargeFetch = 500L * 1024 * 1024;

        /// <summary>What a dataset's files are and how much will be fetched.</summary>
        internal static string FilesSentence(List<MovebankFile> files)
        {
            List<MovebankFile> data = files.Where(f => f.Kind == "data").ToList();
            List<MovebankFile> zipped = files.Where(f => f.Kind == "zipped").ToList();
            List<MovebankFile> other = files.Where(f => f.Kind == "other").ToList();
            if (data.Count == 0 && zipped.Count == 0)
            {
                return "This dataset has no data file in Movebank's CSV format, so it cannot be loaded here. Its files: "
                    + (files.Count == 0 ? "none" : string.Join("; ", files.Select(f => f.Name + " (" + Bytes(f.Size) + ")"))) + "."
                    + (other.Count > 0 ? " Check \"Also fetch the dataset's other files\" on tab 2 to fetch them all the same." : "");
            }
            // What is certain to be fetched, and what may be: a zipped data file is looked into by the tool when it
            // runs (its first 64 KB), and fetched only if it has location columns.
            long sure = files.Where(f => f.Kind != "other" && f.Kind != "zipped").Sum(f => f.Size);
            long zip = zipped.Sum(f => f.Size);
            string text = data.Count == 0 ? "" : "Files to fetch: " + (data.Count == 1 ? "1 data file" : data.Count + " data files")
                + (files.Any(f => f.Kind == "reference") ? ", the reference data about the animals and tags" : "")
                + (files.Any(f => f.Kind == "readme") ? ", the README" : "")
                + " (" + Bytes(sure) + " in all).";
            if (zipped.Count > 0)
            {
                text += (text.Length > 0 ? " " : "") + (zipped.Count == 1 ? "1 data file is zipped" : zipped.Count + " data files are zipped")
                    + " (" + Bytes(zip) + "). The tool looks into " + (zipped.Count == 1 ? "it" : "each one") + " when it runs: a zipped file "
                    + "with location columns is fetched and read inside the zip file, and one without (accelerometer data, for example) is "
                    + "named in the report and not fetched.";
            }
            if (other.Count > 0)
            {
                text += " " + (other.Count == 1 ? "1 other file" : other.Count + " other files") + " (" + Bytes(other.Sum(f => f.Size))
                    + ") " + (other.Count == 1 ? "is" : "are") + " not fetched.";
            }
            if (zipped.Count > 0 || other.Count > 0)
            {
                text += " Check \"Also fetch the dataset's other files\" on tab 2 to have every file of the dataset in the folder.";
            }
            if (sure + zip > LargeFetch)
            {
                text += " THIS IS A LARGE DATASET: as much as " + Bytes(sure + zip) + " may be fetched, and fetching and reading it will "
                    + "take a while. The run can be cancelled at any time: files that have come whole are kept and are not fetched again.";
            }
            return text;
        }

        private void OnTitleLink(object sender, RoutedEventArgs e)
        {
            if ((sender as FrameworkContentElement)?.DataContext is PackageRow row)
            {
                OpenUrl(row.Package.DoiUrl);
            }
            else if ((sender as FrameworkContentElement)?.DataContext is StudyRow srow)
            {
                OpenUrl(srow.Study.Page);
            }
        }

        // =====================================================================
        //  getting the data
        // =====================================================================
        private void ShowChosen()
        {
            if (_folder != null)
            {
                ChosenText.Text = "The Movebank data files in the folder " + _folder + " (nothing will be fetched).";
            }
            else if (_study != null)
            {
                ChosenText.Text = _study.Name + "  (Movebank study " + _study.Id + ", read with the Movebank account "
                    + (MovebankAccount.SignedInAs() ?? "?") + ")";
            }
            else if (_chosen != null)
            {
                ChosenText.Text = _chosen.Title + (string.IsNullOrEmpty(_chosen.Doi) ? "" : "  (DOI " + _chosen.Doi + ")");
            }
            else
            {
                ChosenText.Text = "No dataset is chosen. Click one in the list on tab 1 and then Choose this dataset, or load a dataset that is already on disk.";
            }
            // the license terms belong to a study in use: not to a published dataset, not to files on disk
            TermsPanel.Visibility = _folder == null && _study != null ? Visibility.Visible : Visibility.Collapsed;
            // a published dataset's other files: not for a study, which Movebank hands over as one file, nor for files on disk
            OtherFilesBox.Visibility = _folder == null && _study == null && _chosen != null ? Visibility.Visible : Visibility.Collapsed;
            // shown only while a folder on disk is in use: it is the way back to the dataset of tab 1
            ClearFolderButton.Visibility = _folder != null ? Visibility.Visible : Visibility.Collapsed;
        }

        private void OnUseFolder(object sender, RoutedEventArgs e)
        {
            var dlg = new Microsoft.Win32.OpenFolderDialog
            {
                Title = "Choose the folder that holds a Movebank dataset's files",
            };
            if (dlg.ShowDialog(Window.GetWindow(this)) == true)
            {
                _folder = dlg.FolderName;
                ShowChosen();
            }
        }

        private void OnClearFolder(object sender, RoutedEventArgs e)
        {
            _folder = null;
            ShowChosen();
        }

        private void OnOutputChanged(object sender, RoutedEventArgs e)
        {
            if (PointsBox == null || LinesBox == null)
            {
                return;                         // still being built
            }
            PointsBox.IsEnabled = OutLines.IsChecked != true;
            LinesBox.IsEnabled = OutPoints.IsChecked != true;
        }

        /// <summary>What Get the data has checked before it starts.</summary>
        private sealed class Ready
        {
            internal string Dataset, OutPoints, OutLines;
            internal bool Study, Points, Lines, OtherFiles;
        }

        /// <summary>What Get the data checks before it starts, or null with
        /// what is missing said. Get the data and the Copy Python button
        /// both begin here.</summary>
        private Ready ReadyOrSay()
        {
            bool study = _folder == null && _study != null;
            string dataset = _folder ?? (_study != null ? "study " + _study.Id
                : _chosen == null ? null : (string.IsNullOrEmpty(_chosen.Doi) ? _chosen.Uuid : _chosen.Doi));
            if (string.IsNullOrEmpty(dataset))
            {
                Say("Choose a dataset first: click one in the list on tab 1 and then Choose this dataset.");
                return null;
            }
            if (study && _terms != 2 && AcceptBox.IsChecked != true)
            {
                Say(_terms == 0
                    ? "Movebank hands over a study only after your account has accepted its license terms. Click Show the "
                      + "license terms, read them, and check the box if you accept them."
                    : "Check \"I have read and accept this study's license terms\" if you accept them. Without that, "
                      + "Movebank does not hand over the study.");
                return null;
            }
            bool points = OutLines.IsChecked != true, lines = OutPoints.IsChecked != true;
            string outPoints = points ? PointsBox.Text.Trim().Trim('"') : "";
            string outLines = lines ? LinesBox.Text.Trim().Trim('"') : "";
            if ((points && outPoints.Length == 0) || (lines && outLines.Length == 0))
            {
                Say("Give the output feature class for the " + (points && outPoints.Length == 0 ? "points" : "track lines") + ".");
                return null;
            }
            if (points && lines && string.Equals(outPoints, outLines, StringComparison.OrdinalIgnoreCase))
            {
                Say("The points and the track lines need different output names.");
                return null;
            }
            bool otherFiles = _folder == null && !study && OtherFilesBox.IsChecked == true;
            if (_folder == null && ResultsGrid.SelectedItem is PackageRow row && row.Files != null
                && row.Files.All(f => f.Kind != "data" && f.Kind != "zipped") && !otherFiles)
            {
                Say("This dataset has no data file in Movebank's CSV format, so it cannot be loaded here. Check \"Also fetch the "
                    + "dataset's other files\" to fetch its files all the same.");
                return null;
            }
            return new Ready
            {
                Dataset = dataset, OutPoints = outPoints, OutLines = outLines,
                Study = study, Points = points, Lines = lines, OtherFiles = otherFiles,
            };
        }

        /// <summary>The eight values of the tool, read from the window as it
        /// is now. Get the data and the Copy Python button both take them
        /// from here.</summary>
        private (string Dataset, string Output, string OutPoints, string OutLines, string Animals, bool Flagged,
            bool Accept, bool Other) ToolChoices(Ready r) =>
            (r.Dataset,
                r.Points && r.Lines ? MovebankActions.OutBoth : r.Points ? MovebankActions.OutPoints : MovebankActions.OutLines,
                r.OutPoints, r.OutLines, AnimalsBox.Text.Trim(), FlaggedBox.IsChecked == true,
                r.Study && AcceptBox.IsChecked == true,
                r.OtherFiles);

        /// <summary>The Python command of the run that Get the data would
        /// start now, for the Copy Python button, or null when a choice is
        /// still missing (the window has then said which). Nothing is run
        /// and nothing is asked of Movebank.</summary>
        private Task<string> PythonCommandAsync()
        {
            Ready ready = _busy ? null : ReadyOrSay();
            if (ready == null)
            {
                return Task.FromResult<string>(null);
            }
            var c = ToolChoices(ready);
            return Task.FromResult(MovebankActions.Python(c.Dataset, c.Output, c.OutPoints, c.OutLines, c.Animals,
                c.Flagged, c.Accept, c.Other));
        }

        private async void OnGet(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            Ready ready = ReadyOrSay();
            if (ready == null)
            {
                return;
            }
            bool study = ready.Study;
            string outPoints = ready.OutPoints, outLines = ready.OutLines;
            SetStatus(null);
            SetBusy(true);
            var cts = _workCts = new CancellationTokenSource();
            try
            {
                if (!await OnlineReplace.ConfirmAsync(MovebankActions.Title, outPoints, outLines))
                {
                    SetStatus(OnlineReplace.NotStarted);
                    return;
                }
                LogBox.Document.Blocks.Clear();
                Step(1, "Starting the geoprocessing tool...");
                _toolMessages = 0;
                _toolSaidCancelled = false;
                var c = ToolChoices(ready);
                var result = await MovebankActions.RunToolAsync(c.Dataset, c.Output, c.OutPoints, c.OutLines, c.Animals,
                    c.Flagged, c.Accept, c.Other,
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
                // let the messages still queued for this thread be shown first
                await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Background);
                if (_toolMessages == 0)
                {
                    foreach (var m in result.Messages)
                    {
                        OnToolMessage(m.Text ?? "", MovebankActions.Severity(m));
                    }
                }
                if (result.IsCanceled || cts.IsCancellationRequested)
                {
                    if (!_toolSaidCancelled)
                    {
                        Log("Cancelled.");
                    }
                    Step(0, "Cancelled.");
                }
                else if (result.IsFailed)
                {
                    Step(0, "Stopped. The report below says why.");
                }
                else
                {
                    if (study)
                    {
                        _terms = 2;                  // Movebank has them accepted now
                        ShowTermsState();
                    }
                    Log("This run is recorded in the Geoprocessing History (Analysis tab, History). Right-click its entry there "
                        + "and choose Copy Python Command to repeat the same request from a script. ArcGIS Pro does not record "
                        + "where the toolbox is for a run started from a window, so the first line of the copied command names "
                        + "the wrong toolbox. Replace that line with this one:");
                    Log("    arcpy.ImportToolbox(r\"" + MovebankActions.ToolboxPath + "\")");
                    Step(100, "Done.");
                }
            }
            catch (OperationCanceledException)
            {
                Log("Cancelled.");
                Step(0, "Cancelled.");
            }
            catch (Exception ex)
            {
                Log("Stopped: " + Short(ex));
                Step(0, "Stopped: " + Short(ex));
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void OnCancel(object sender, RoutedEventArgs e) => _workCts?.Cancel();

        /// <summary>True while a run is going: the window asks before it
        /// closes then (OnlineClose).</summary>
        internal bool IsRunning => _busy;

        private void SetBusy(bool busy)
        {
            _busy = busy;
            GetButton.IsEnabled = !busy;
            CancelButton.IsEnabled = busy;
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

        // =====================================================================
        //  small things
        // =====================================================================
        private void Step(double percent, string text)
        {
            Progress.Value = Math.Max(0, Math.Min(100, percent));
            ProgressText.Text = text;
        }

        /// <summary>Adds one item to the report: a bulleted paragraph with a
        /// hanging indent. A line that starts with spaces is a detail of
        /// the item above it: indented, no bullet.</summary>
        private void Log(string line)
        {
            bool detail = line.StartsWith("    ", StringComparison.Ordinal);
            var para = new System.Windows.Documents.Paragraph
            {
                Margin = detail ? new Thickness(34, 0, 0, 1) : new Thickness(16, LogBox.Document.Blocks.Count == 0 ? 0 : 8, 0, 0),
                TextIndent = detail ? 0 : -14,
                LineHeight = double.NaN,
            };
            para.Inlines.Add(new System.Windows.Documents.Run(detail ? line.Trim() : "•  " + line));
            LogBox.Document.Blocks.Add(para);
            LogBox.ScrollToEnd();
        }

        /// <summary>The report as plain text (for tests).</summary>
        internal string LogText() =>
            new System.Windows.Documents.TextRange(LogBox.Document.ContentStart, LogBox.Document.ContentEnd).Text;

        private void SetStatus(string message)
        {
            StatusText.Text = message ?? "";
            StatusText.Visibility = string.IsNullOrEmpty(message) ? Visibility.Collapsed : Visibility.Visible;
        }

        private void Say(string message)
        {
            SetStatus(message);
            try
            {
                MovebankActions.Info(message);
            }
            catch (Exception)
            {
                // outside Pro the status line is all there is
            }
        }

        private static string Short(Exception ex)
        {
            if (ex is TaskCanceledException || ex is OperationCanceledException)
            {
                return "The Movebank Data Repository did not answer in time. Try again.";
            }
            if (ex is System.Net.Http.HttpRequestException)
            {
                return "The Movebank Data Repository could not be reached. Check the internet connection.";
            }
            return ex.Message;
        }

        internal static string Bytes(long n) =>
            n < 1024 ? n + " bytes"
            : n < 1024 * 1024 ? (n / 1024.0).ToString("0", CultureInfo.CurrentCulture) + " KB"
            : n < 1024L * 1024 * 1024 ? (n / 1048576.0).ToString("0.0", CultureInfo.CurrentCulture) + " MB"
            : (n / 1073741824.0).ToString("0.00", CultureInfo.CurrentCulture) + " GB";

        private static void OpenUrl(string url)
        {
            if (string.IsNullOrEmpty(url))
            {
                return;
            }
            try
            {
                global::WildlifeTools.SafeLink.Open(url);
            }
            catch (Exception)
            {
            }
        }

        private void OnLink(object sender, System.Windows.Navigation.RequestNavigateEventArgs e)
        {
            OpenUrl(e.Uri.AbsoluteUri);
            e.Handled = true;
        }

        private void OnHelp(object sender, RoutedEventArgs e)
        {
            try
            {
                MovebankActions.Help();
            }
            catch (Exception)
            {
            }
        }

        // Browse: choose where an output goes, with ArcGIS Pro's own dialog
        private void OnBrowsePoints(object sender, RoutedEventArgs e)
        {
            try
            {
                string path = MovebankActions.BrowseOutput(PointsBox.Text, "Save the points as");
                if (!string.IsNullOrEmpty(path))
                {
                    PointsBox.Text = path;
                }
            }
            catch (Exception)
            {
                // outside ArcGIS Pro there is no such dialog: the path is typed
            }
        }

        private void OnBrowseLines(object sender, RoutedEventArgs e)
        {
            try
            {
                string path = MovebankActions.BrowseOutput(LinesBox.Text, "Save the track lines as");
                if (!string.IsNullOrEmpty(path))
                {
                    LinesBox.Text = path;
                }
            }
            catch (Exception)
            {
                // outside ArcGIS Pro there is no such dialog: the path is typed
            }
        }

        private void OnClose(object sender, RoutedEventArgs e) => CloseRequested?.Invoke(this, EventArgs.Empty);

        // =====================================================================
        //  Movebank itself, with the user's own account
        // =====================================================================
        private void ShowAccount()
        {
            string user = MovebankAccount.SignedInAs();
            AccountText.Text = user == null
                ? "Not signed in to Movebank. The published datasets need no sign-in."
                : "Signed in to Movebank as " + user + ". The sign-in is kept in Windows Credential Manager on this computer.";
            SignInButton.Content = user == null ? "Sign in to Movebank..." : "Switch account...";
            SignOutButton.Visibility = user == null ? Visibility.Collapsed : Visibility.Visible;
        }

        private async void OnSignIn(object sender, RoutedEventArgs e)
        {
            var dlg = new MovebankSignInWindow(MovebankAccount.SignedInAs()) { Owner = Window.GetWindow(this) };
            if (dlg.ShowDialog() != true)
            {
                return;
            }
            SetStatus("Checking the sign-in with Movebank...");
            try
            {
                if (!await _account.CheckAsync(dlg.UserName, dlg.Password, CancellationToken.None))
                {
                    Say("Movebank did not accept that user name and password. Use your Movebank user name, not your email "
                        + "address, and check both by signing in at www.movebank.org. A new account works here only after "
                        + "Movebank has activated it.");
                    return;
                }
                CredentialStore.Save(MovebankAccount.Service, dlg.UserName, dlg.Password);
                _account.Forget();
                SetStatus(null);
                ShowAccount();
                if (_studyMode)
                {
                    await SearchStudiesAsync();
                }
            }
            catch (Exception ex)
            {
                Say("The sign-in could not be checked: " + Short(ex));
            }
        }

        private void OnSignOut(object sender, RoutedEventArgs e)
        {
            try
            {
                CredentialStore.Delete(MovebankAccount.Service);
            }
            catch (Exception)
            {
            }
            _account.Forget();
            ShowAccount();
            _otherRows.Clear();
            if (_studyMode)
            {
                _studyRows.Clear();
                NoDataset();
                SearchNote.Text = "Signed out. " + SignInFirst();
            }
        }

        /// <summary>Tab 1 lists either the repository's published datasets
        /// or the studies the account may download.</summary>
        private async void OnSourceChanged(object sender, RoutedEventArgs e)
        {
            if (NoteA == null || SourceStudies == null || ResultsGrid == null)
            {
                return;                         // still being built
            }
            if (SourceOthers == null)
            {
                return;                         // still being built
            }
            bool others = SourceOthers.IsChecked == true;
            bool studies = others || SourceStudies.IsChecked == true;
            if (studies == _studyMode && others == _noAccess)
            {
                return;
            }
            _studyMode = studies;
            _noAccess = others;
            _searchCts?.Cancel();
            if (others)
            {
                ResultsGrid.ItemsSource = _otherRows;
            }
            else if (studies)
            {
                ResultsGrid.ItemsSource = _studyRows;
            }
            else
            {
                ResultsGrid.ItemsSource = _rows;
            }
            TitleColumn.Header = studies ? "Study" : "Dataset";
            if (studies)
            {
                DateColumn.Header = new TextBlock
                {
                    Text = "Years of fixes",
                    ToolTip = "The year of the study's first location fix and the year of its last, as Movebank records "
                        + "them. A year with a question mark is from a date that cannot be right: later than today, or "
                        + "earlier than 1900. It is the date Movebank gives for the study. A study whose last fix is dated "
                        + "later than today is listed after the others.",
                };
                DateColumn.Width = new DataGridLength(104);
            }
            else
            {
                DateColumn.Header = "Published";
                DateColumn.Width = new DataGridLength(86);
            }
            if (_chooseTip == null)
            {
                _chooseTip = ChooseButton.ToolTip;
            }
            ChooseButton.Content = others ? "Open the study's page at Movebank" : studies ? "Choose this study" : "Choose this dataset";
            DetailHead.Text = studies ? "Details of the study selected in the list" : "Details of the dataset selected in the list";
            ChooseButton.ToolTip = others
                ? "Open the page of the study whose details are shown here, at Movebank, in your web browser, to read more "
                  + "about the study and its owner. Nothing can be fetched from this list. A double-click on a row of the "
                  + "list does the same."
                : _chooseTip;
            AreaRow.Visibility = studies ? Visibility.Visible : Visibility.Collapsed;
            NoteC.Visibility = studies ? Visibility.Collapsed : Visibility.Visible;
            MoreButton.Visibility = studies ? Visibility.Collapsed : Visibility.Visible;
            NoteA.Text = others
                ? "These are the studies in Movebank that your account can see and may not download. Search them by species "
                  + "(scientific name), place, owner or any other word, and limit the list to the studies whose main "
                  + "location is in a study area. The list is for finding a study and the people to ask for its data. "
                  + "The studies' names are in red, because nothing can be fetched from them."
                : studies
                ? "These are the studies in Movebank whose owners let your account download their data. Search by species "
                  + "(scientific name), place, owner or any other word, and limit the list to the studies whose main "
                  + "location is in a study area."
                : _noteA;
            NoteB.Text = others
                ? "Nothing can be fetched from this list. A study's data belong to the people who collected them, and they "
                  + "decide who may have them. Click a study to see who owns it, then open its page at Movebank to read "
                  + "more. Movebank asks that you tell a study's owner what you intend to do with the data, and credit them. "
                  + "This list is slow to load the first time: Movebank sends its whole table of studies for it."
                : studies
                ? "Caution: A study is not a published dataset. Its owner can add to it and correct it, so the same request "
                  + "made later may return different data, and it has no DOI. Before a study's data are fetched you must "
                  + "read and accept its license terms, on tab 2. Movebank asks that you contact a study's owner about "
                  + "what you intend to do with the data, and credit them."
                : _noteB;
            NoDataset();
            if (studies)
            {
                ObservableCollection<StudyRow> rows = others ? _otherRows : _studyRows;
                if (MovebankAccount.SignedInAs() == null)
                {
                    rows.Clear();
                    SearchNote.Text = SignInFirst();
                }
                else if (rows.Count == 0)
                {
                    await SearchStudiesAsync();
                }
                else
                {
                    SearchNote.Text = rows.Count.ToString("N0", CultureInfo.CurrentCulture)
                        + (rows.Count == 1 ? " study is listed." : " studies are listed.");
                }
            }
            else
            {
                SearchNote.Text = _rows.Count == 0 ? "" : _rows.Count.ToString("N0", CultureInfo.CurrentCulture) + " published datasets are listed.";
            }
        }

        private async void OnAreaDropDown(object sender, EventArgs e)
        {
            // read from the map each time the box is opened, so the list is never out of date
            object keep = (AreaBox.SelectedItem as Gbif.GbifActions.AreaChoice)?.Layer;
            int keepKind = (AreaBox.SelectedItem as Gbif.GbifActions.AreaChoice)?.Kind ?? Gbif.GbifActions.AreaChoice.KindWorld;
            string keepLabel = (AreaBox.SelectedItem as Gbif.GbifActions.AreaChoice)?.Label ?? "";
            List<Gbif.GbifActions.AreaChoice> list;
            try
            {
                list = await MovebankActions.ListAreasAsync();
            }
            catch (Exception)
            {
                return;                         // outside Pro, or no map: "anywhere" is all there is
            }
            var fresh = new List<Gbif.GbifActions.AreaChoice> { Gbif.GbifActions.AreaChoice.World() };
            fresh.AddRange(list.Where(a => a.Kind != Gbif.GbifActions.AreaChoice.KindWorld));
            fresh[0].Label = "Anywhere";
            int pick = fresh.FindIndex(a => a.Kind == keepKind && ReferenceEquals(a.Layer, keep));
            _fillingAreas = true;
            AreaBox.Items.Clear();
            foreach (Gbif.GbifActions.AreaChoice a in fresh)
            {
                AreaBox.Items.Add(a);
            }
            AreaBox.SelectedIndex = pick < 0 ? 0 : pick;
            _fillingAreas = false;
            if (pick < 0 && keepKind != Gbif.GbifActions.AreaChoice.KindWorld)
            {
                // The study area that was chosen is not in the map that is active now. The box went to
                // "Anywhere" without a word, and the list stayed as the lost area had left it: the list is
                // made anew, and the change is said.
                if (_studyMode && IsLoaded && MovebankAccount.SignedInAs() != null)
                {
                    await SearchStudiesAsync();
                }
                Say("The study area \"" + keepLabel + "\" is not in the map that is active now, so no study area is chosen. "
                    + "Choose it again when its map is active.");
            }
        }

        private bool _fillingAreas;

        private async void OnAreaChanged(object sender, SelectionChangedEventArgs e)
        {
            if (_fillingAreas || !_studyMode || !IsLoaded || MovebankAccount.SignedInAs() == null)
            {
                return;
            }
            await SearchStudiesAsync();
        }

        /// <summary>Lists the account's studies that match the words, the
        /// sensor and the study area. The whole list is read from Movebank
        /// once for a sign-in, and searched here.</summary>
        private async Task SearchStudiesAsync()
        {
            bool others = _noAccess;
            ObservableCollection<StudyRow> rows = others ? _otherRows : _studyRows;
            string which = others ? "studies your account can see and may not download" : "studies your account may download";
            if (MovebankAccount.SignedInAs() == null)
            {
                rows.Clear();
                SearchNote.Text = SignInFirst();
                Say("Sign in to Movebank first: click Sign in to Movebank at the top of this tab.");
                return;
            }
            _searchCts?.Cancel();
            var cts = _searchCts = new CancellationTokenSource();
            SearchNote.Text = others
                ? "Asking Movebank for its whole table of studies. This takes a while the first time; after that the list "
                  + "is searched on this computer, and searching is quick. Choose another list above to stop waiting."
                : "Asking Movebank for the studies your account may download...";
            try
            {
                List<MovebankStudy> all = others
                    ? await _account.OtherStudiesAsync(cts.Token)
                    : await _account.StudiesAsync(cts.Token);
                if (cts.IsCancellationRequested || others != _noAccess)
                {
                    return;
                }
                string[] words = SearchBox.Text.Split(new[] { ' ', ',', ';' }, StringSplitOptions.RemoveEmptyEntries);
                string sensor = SensorBox.SelectedIndex > 0 ? (string)SensorBox.SelectedItem : null;
                var area = AreaBox.SelectedItem as Gbif.GbifActions.AreaChoice;
                (double West, double South, double East, double North)? box = null;
                string areaWords = "";
                if (area != null && area.Kind != Gbif.GbifActions.AreaChoice.KindWorld)
                {
                    try
                    {
                        box = await MovebankActions.AreaBoxAsync(area);
                    }
                    catch (Exception)
                    {
                        box = null;
                    }
                    if (box == null)
                    {
                        SearchNote.Text = "The study area could not be read from the map. Choose another, or Anywhere.";
                        return;
                    }
                    // The test below is of the longitude-latitude rectangle around the study area: a layer's
                    // polygons are not tested, and the extent of a projected map is not such a rectangle. The
                    // words named the study area itself (tracker entry 103, as the iNaturalist window).
                    string label = area.Label ?? "";
                    if (label.StartsWith("The ", StringComparison.Ordinal))
                    {
                        label = "the " + label.Substring(4);        // "The current map extent", inside a sentence
                    }
                    areaWords = " with a main location in the longitude-latitude rectangle around " + label;
                }
                IEnumerable<MovebankStudy> hits = all;
                if (words.Length > 0)
                {
                    hits = hits.Where(s =>
                    {
                        string hay = string.Join(" ", s.Name, s.Taxa, s.Investigator, s.Contact, s.Objective, s.Citation, s.Id,
                            s.InvestigatorAddress, s.InvestigatorEmail);
                        return words.All(w => hay.IndexOf(w, StringComparison.OrdinalIgnoreCase) >= 0);
                    });
                }
                if (sensor != null)
                {
                    hits = hits.Where(s => (s.Sensors ?? "").IndexOf(sensor, StringComparison.OrdinalIgnoreCase) >= 0);
                }
                if (box != null)
                {
                    var b = box.Value;
                    hits = hits.Where(s => !double.IsNaN(s.Lat) && s.Lat >= b.South && s.Lat <= b.North
                        && (b.West <= b.East ? s.Lon >= b.West && s.Lon <= b.East : s.Lon >= b.West || s.Lon <= b.East));
                }
                // The most recent fixes first. A last fix dated later than today cannot be right, and such a
                // study must not head the list: it goes last, with the studies that give no date.
                List<MovebankStudy> list = hits
                    .OrderByDescending(s => Doubtful(s.Last) ? "" : (s.Last ?? ""), StringComparer.Ordinal).ToList();
                bool anyDoubtful = list.Any(s => Doubtful(s.Last));
                rows.Clear();
                foreach (MovebankStudy s in list)
                {
                    rows.Add(new StudyRow(s));
                }
                SearchNote.Text = list.Count == 0
                    ? "None of the " + all.Count.ToString("N0", CultureInfo.CurrentCulture) + " " + which + " matches"
                      + areaWords + ". Try a scientific name, fewer words, or a larger area."
                    : list.Count.ToString("N0", CultureInfo.CurrentCulture) + " of the " + all.Count.ToString("N0", CultureInfo.CurrentCulture)
                      + " " + which + " " + (list.Count == 1 ? "matches" : "match") + areaWords
                      + ", the most recent fixes first."
                      + (anyDoubtful ? " Studies whose last fix is dated later than today are listed last." : "");
            }
            catch (OperationCanceledException)
            {
            }
            catch (Exception ex)
            {
                SearchNote.Text = ShortAccount(ex);
            }
        }

        /// <summary>The sentence that asks for a sign-in, for the list now shown.</summary>
        private string SignInFirst() => _noAccess
            ? "Sign in to Movebank to list the studies your account can see and may not download."
            : "Sign in to Movebank to list the studies your account may download.";

        /// <summary>The details of a study the account may NOT download:
        /// who owns it and how to learn more. It is never made the study of
        /// tab 2.</summary>
        private void ShowLockedStudy(MovebankStudy s)
        {
            _filesCts?.Cancel();
            _study = null;
            _chosen = null;
            _lockedStudy = s;
            ChooseButton.IsEnabled = true;          // in this list it opens the study's page
            ShowDetail(
                s.Name,
                string.Join("   ", new[]
                {
                    string.IsNullOrEmpty(s.Taxa) ? null : s.Taxa,
                    s.Animals >= 0 ? s.Animals.ToString("N0", CultureInfo.CurrentCulture) + " animals" : null,
                    s.Locations >= 0 ? s.Locations.ToString("N0", CultureInfo.CurrentCulture) + " locations" : null,
                    string.IsNullOrEmpty(s.Sensors) ? null : s.Sensors,
                    "License: " + s.LicenseName,
                    "Movebank study " + s.Id,
                }.Where(x => x != null)),
                "Your Movebank account may not download this study, so nothing can be fetched from it here."
                    + (s.CanSeeTracks ? " Your account may look at its tracks on Movebank's own map." : ""),
                "To ask for its data, write to the study's owner and say what you intend to do with them. "
                    + "Open the study's page at Movebank (the button above, or the study's name in the list) to read more about "
                    + "the study and its owner.",
                string.Join(Environment.NewLine, new[]
                {
                    string.IsNullOrEmpty(s.Investigator) ? null : "Principal investigator: " + s.Investigator,
                    string.IsNullOrEmpty(s.InvestigatorAddress) ? null : "Address: " + s.InvestigatorAddress,
                    string.IsNullOrEmpty(s.InvestigatorEmail) ? null : "Email: " + s.InvestigatorEmail,
                    string.IsNullOrEmpty(s.Contact) ? null : "Contact person: " + s.Contact,
                    FixesSentence(s),
                    double.IsNaN(s.Lat) ? null : "Main location: latitude " + s.Lat.ToString("0.###", CultureInfo.CurrentCulture)
                        + ", longitude " + s.Lon.ToString("0.###", CultureInfo.CurrentCulture)
                        + " (one point for the whole study, set by its owner; the animals may travel far from it)",
                    string.IsNullOrEmpty(s.Citation) ? null : "Citation the study gives: " + s.Citation,
                }.Where(x => x != null)),
                s.Objective ?? "");
            ShowChosen();
        }

        private void ShowStudy(MovebankStudy s)
        {
            if (!s.CanDownload)
            {
                ShowLockedStudy(s);
                return;
            }
            _lockedStudy = null;
            _filesCts?.Cancel();
            bool changed = !ReferenceEquals(_study, s);
            _study = s;
            _chosen = null;
            ChooseButton.IsEnabled = true;
            ShowDetail(
                s.Name,
                string.Join("   ", new[]
                {
                    string.IsNullOrEmpty(s.Taxa) ? null : s.Taxa,
                    s.Animals >= 0 ? s.Animals.ToString("N0", CultureInfo.CurrentCulture) + " animals" : null,
                    s.Locations >= 0 ? s.Locations.ToString("N0", CultureInfo.CurrentCulture) + " locations" : null,
                    string.IsNullOrEmpty(s.Sensors) ? null : s.Sensors,
                    "License: " + s.LicenseName,
                    "Movebank study " + s.Id,
                }.Where(x => x != null)),
                s.Locations < 0 ? "" : "The data file to fetch will be about " + Bytes((long)(s.Locations * 190.0)) + "."
                    + (s.Locations > 2000000 ? " This is a large study: fetching and reading it will take a while." : ""),
                string.IsNullOrEmpty(s.Citation)
                    ? "The study gives no citation. Ask its owner how to credit it."
                    : "Cite as: " + s.Citation,
                string.Join(Environment.NewLine, new[]
                {
                    string.IsNullOrEmpty(s.Investigator) ? null : "Principal investigator: " + s.Investigator,
                    string.IsNullOrEmpty(s.Contact) ? null : "Contact person: " + s.Contact,
                    FixesSentence(s),
                    double.IsNaN(s.Lat) ? null : "Main location: latitude " + s.Lat.ToString("0.###", CultureInfo.CurrentCulture)
                        + ", longitude " + s.Lon.ToString("0.###", CultureInfo.CurrentCulture)
                        + " (one point for the whole study, set by its owner; the animals may travel far from it)",
                }.Where(x => x != null)),
                s.Objective ?? "");
            if (changed)
            {
                _terms = 0;
                AcceptBox.IsChecked = false;
            }
            ShowTermsState();
            ShowChosen();
        }

        private void ShowTermsState()
        {
            AcceptBox.IsEnabled = _terms == 1;
            AcceptBox.Visibility = _terms == 2 ? Visibility.Collapsed : Visibility.Visible;   // nothing to accept
            if (_terms == 2)
            {
                AcceptBox.IsChecked = false;
            }
            TermsNote.Text = _terms == 2
                ? "Your Movebank account has already accepted this study's license terms, so there is nothing to accept. "
                  + "The terms still apply: they are in the study's page at Movebank, and the tool records the study's license with the output."
                : _terms == 1
                    ? "The terms have been shown. If you accept them, check the box: they are then accepted in the name of your "
                      + "Movebank account when you click Get the data."
                    : "Movebank hands over a study only after your account has accepted the study's license terms. Click Show "
                      + "the license terms and read them. If you accept them, check the box.";
        }

        private async void OnShowTerms(object sender, RoutedEventArgs e)
        {
            MovebankStudy s = _study;
            if (s == null)
            {
                return;
            }
            TermsButton.IsEnabled = false;
            SetStatus("Asking Movebank for the study's license terms...");
            try
            {
                string terms = await _account.TermsAsync(s.Id, CancellationToken.None);
                if (!ReferenceEquals(_study, s))
                {
                    return;
                }
                SetStatus(null);
                if (terms == null)
                {
                    _terms = 2;
                    ShowTermsState();
                    return;
                }
                _terms = 1;
                ShowTermsState();
                new MovebankTermsWindow(s.Name, terms) { Owner = Window.GetWindow(this) }.ShowDialog();
            }
            catch (Exception ex)
            {
                Say("The license terms could not be read: " + ShortAccount(ex));
            }
            finally
            {
                TermsButton.IsEnabled = true;
            }
        }

        private static string Day(string stamp) => string.IsNullOrEmpty(stamp) ? "?" : stamp.Length >= 10 ? stamp.Substring(0, 10) : stamp;

        /// <summary>True for a date of a first or last fix that cannot be
        /// right: later than today, or before 1900. Movebank's table of
        /// studies holds such dates (seen 2026-11-18: last fixes dated up
        /// to the year 2105, a first fix in the year 0015).</summary>
        internal static bool Doubtful(string stamp)
        {
            if (string.IsNullOrEmpty(stamp) || stamp.Length < 4)
            {
                return false;
            }
            string day = stamp.Length >= 10 ? stamp.Substring(0, 10) : stamp;
            string tomorrow = DateTime.UtcNow.AddDays(1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
            return string.CompareOrdinal(day, tomorrow) > 0
                || string.CompareOrdinal(stamp.Substring(0, 4), "1900") < 0;
        }

        /// <summary>The dates of a study's first and last fix, in a
        /// sentence, saying so when one of them cannot be right.</summary>
        private static string FixesSentence(MovebankStudy s)
        {
            if (string.IsNullOrEmpty(s.First))
            {
                return null;
            }
            return "Fixes from " + Day(s.First) + " to " + Day(s.Last) + " (UTC)"
                + (Doubtful(s.First) || Doubtful(s.Last)
                    ? ". One of these dates cannot be right. They are the dates Movebank gives for the study."
                    : "");
        }

        private static string ShortAccount(Exception ex)
        {
            if (ex is TaskCanceledException || ex is OperationCanceledException)
            {
                return "Movebank did not answer in time. Try again.";
            }
            if (ex is System.Net.Http.HttpRequestException)
            {
                return "Movebank could not be reached. Check the internet connection.";
            }
            return ex.Message;
        }

        /// <summary>One row of the list of studies.</summary>
        internal sealed class StudyRow
        {
            public MovebankStudy Study { get; }
            public StudyRow(MovebankStudy s) { Study = s; }
            public string Title => Study.Name;
            public string Species => Study.Taxa;
            public string AnimalsText => Study.Animals >= 0 ? Study.Animals.ToString("N0", CultureInfo.CurrentCulture) : "";
            public string LocationsText => Study.Locations >= 0 ? Study.Locations.ToString("N0", CultureInfo.CurrentCulture) : "";
            /// <summary>The year of the first fix and the year of the last
            /// ("2014–2026", or one year when they are the same). A year
            /// that cannot be right is followed by a question mark.</summary>
            public string Issued
            {
                get
                {
                    if (string.IsNullOrEmpty(Study.First))
                    {
                        return "";
                    }
                    string first = Study.First.Substring(0, Math.Min(4, Study.First.Length)) + (Doubtful(Study.First) ? "?" : "");
                    if (string.IsNullOrEmpty(Study.Last))
                    {
                        return first;
                    }
                    string last = Study.Last.Substring(0, Math.Min(4, Study.Last.Length)) + (Doubtful(Study.Last) ? "?" : "");
                    return first == last ? first : first + "–" + last;
                }
            }
            public string LicenseShort => Study.LicenseName;
            /// <summary>The account may not download the study: its name is drawn in red.</summary>
            public bool Locked => !Study.CanDownload;
        }

        /// <summary>One row of the results list.</summary>
        internal sealed class PackageRow
        {
            public MovebankPackage Package { get; }
            public List<MovebankFile> Files { get; set; }
            public PackageRow(MovebankPackage p) { Package = p; }
            public string Title => Package.Title.StartsWith("Data from: ", StringComparison.Ordinal)
                ? Package.Title.Substring(11) : Package.Title;
            public string Species => string.Join(", ", Package.Taxa);
            public string AnimalsText => Package.Animals >= 0 ? Package.Animals.ToString("N0", CultureInfo.CurrentCulture) : "";
            public string LocationsText => Package.Locations >= 0 ? Package.Locations.ToString("N0", CultureInfo.CurrentCulture) : "";
            public string Issued => Package.Issued;
            public bool Locked => false;            // a published dataset can always be loaded
            public string LicenseShort
            {
                get
                {
                    string l = Package.License ?? "";
                    return l.StartsWith("CC0", StringComparison.Ordinal) ? "CC0"
                        : l.IndexOf("NonCommercial", StringComparison.OrdinalIgnoreCase) >= 0 ? "CC BY-NC"
                        : l.StartsWith("Attribution", StringComparison.Ordinal) ? "CC BY" : l;
                }
            }
        }
    }
}
