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
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Threading;
using AreaChoice = WildlifeTools.OnlineData.Gbif.GbifActions.AreaChoice;

namespace WildlifeTools.OnlineData.Era5
{
    /// <summary>
    /// The content of the ERA5 Climate Data window. What it offers (the
    /// datasets, the time steps, the variables with their units and
    /// cautions) is read from era5_elements.json, which the Python engine
    /// writes; the Copernicus account is <see cref="CopernicusAccount"/>;
    /// and ArcGIS Pro is reached only through <see cref="Era5Actions"/>,
    /// from clicks, so the panel can be built and drawn outside Pro.
    ///
    /// The window never accepts a licence: it opens Copernicus's page.
    /// </summary>
    public partial class Era5Panel : UserControl
    {
        public event EventHandler CloseRequested;

        /// <summary>Where the list of what the tool offers is read from. A
        /// test may point it at a file of its own before a panel is made.</summary>
        internal static string CatalogFile { get; set; }

        private const int AccountTab = 3;

        private readonly CopernicusAccount _account = new CopernicusAccount();
        private Era5Catalog _catalog;
        private bool _busy, _accountBusy, _loadedOnce, _filling, _areaChosenByUser, _forgetWhenDone;
        private bool _looking;                  // the look that the opening of tab 3 starts is going
        // the output names this window gives by itself: the first name of the series, the number the series
        // has reached, and the path this window last put in the box (null when it has put none there)
        private string _nameFirst, _nameGiven;
        private int _nameNumber;

        /// <summary>For the suite that runs outside ArcGIS Pro: stands in for
        /// the geoprocessing tool in the look that the opening of tab 3
        /// starts. Given the request in one line, it gives back the tool's
        /// summary line, its warnings and its errors.</summary>
        internal Func<string, Task<(string Summary, string[] Warnings, string[] Errors)>> LookStandIn { get; set; }
        private Era5Plan _plan;                 // what the last look said of the request the tabs now describe
        private DateTime _planShownAt = DateTime.MinValue;     // when that look was shown
        private int _toolMessages;
        private bool _toolSaidCancelled;
        private CancellationTokenSource _workCts, _accountCts;

        private readonly List<RadioButton> _datasetButtons = new List<RadioButton>();
        private readonly List<RadioButton> _stepButtons = new List<RadioButton>();
        private readonly List<RadioButton> _unitButtons = new List<RadioButton>();
        private readonly List<ElementRow> _elementRows = new List<ElementRow>();
        private readonly List<ProductRow> _productRows = new List<ProductRow>();

        // what Copernicus said of the account since the window opened
        private const int KeyNotAsked = 0, KeyAccepted = 1, KeyRefused = 2;
        private int _keyState = KeyNotAsked;
        private string _accountProblem;

        private sealed class ElementRow
        {
            public Era5Element Element;
            public CheckBox Box;
            public TextBlock Why;
            public StackPanel Details;          // the variables and the caution: shown while the box is checked
            public StackPanel Variables;
            public bool TurnedOffByUs;          // unchecked because it is not offered, not by the user
        }

        private sealed class ProductRow
        {
            public string Product, Name;
            public TextBlock State;
            public bool? Accepted;              // null: not asked since the window opened
        }

        private sealed class ClockChoice
        {
            public int? Offset;                 // null: the local standard time of the study area
            public string Label;
            public override string ToString() => Label;
        }

        public Era5Panel()
        {
            InitializeComponent();
            ReportCopy.Attach(CopyReportButton, LogBox);
            global::WildlifeTools.PythonCopy.Attach(CopyPythonButton, GetButton, PythonCommandAsync, SetStatus);
            _filling = true;
            try
            {
                _catalog = Era5Catalog.Load(CatalogFile ?? DefaultCatalogFile());
            }
            catch (Exception)
            {
                _catalog = null;
            }
            if (_catalog == null)
            {
                CheckButton.IsEnabled = false;
                GetButton.IsEnabled = false;
                SetStatus("The list of what this tool offers (" + Era5Catalog.FileName + ") could not be read from the "
                    + "add-in's Toolboxes folder, so the tool cannot be used. Installing the add-in again puts it back.");
            }
            else
            {
                BuildChoices();
                MaxGbBox.Text = _catalog.DefaultMaxGb.ToString("0.###", CultureInfo.CurrentCulture);
                MaxWaitBox.Text = _catalog.DefaultWaitMinutes.ToString(CultureInfo.CurrentCulture);
            }
            FillAreas(null);
            FillClock();
            // a small request to begin with: the whole of the month three months back
            DateTime today = DateTime.Today;
            DateTime month = new DateTime(today.Year, today.Month, 1).AddMonths(-3);
            FirstDate.SelectedDate = month;
            LastDate.SelectedDate = month.AddMonths(1).AddDays(-1);
            SelfHelpBox.Text = SelfHelp();
            WaitText.Text = Era5Plan.NoWaitYet;
            _filling = false;
            RefreshChoices();
            ShowAccount();
            Loaded += OnLoaded;
            Unloaded += (_, _) =>
            {
                _workCts?.Cancel();
                _accountCts?.Cancel();
            };
        }

        // The cancellation sources are never disposed: one that has done its
        // work is still the one a late click on Cancel, or the closing of
        // the window, reaches for.

        private static string DefaultCatalogFile() =>
            Path.Combine(Path.GetDirectoryName(typeof(Era5Panel).Assembly.Location) ?? "", "Toolboxes", Era5Catalog.FileName);

        private async void OnLoaded(object sender, RoutedEventArgs e)
        {
            if (_loadedOnce)
            {
                return;
            }
            _loadedOnce = true;
            try
            {
                string first = Era5Actions.DefaultFirstName();
                if (first.Length > 0)
                {
                    SuggestOutput(first, 0);
                }
            }
            catch (Exception)
            {
                // outside Pro, or no project: the user types the path
            }
            await LoadAreasAsync();
        }

        // =====================================================================
        //  the choices of tabs 1 and 2, from the engine's own list
        // =====================================================================
        private Style Res(string key) => (Style)FindResource(key);

        private static TextBlock Wrapped(string text) => new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap };

        private static string StepWords(string step)
        {
            switch (step)
            {
                case "Daily": return "Daily: one value for every day, on a clock you choose";
                case "Monthly": return "Monthly: one value for every month, on the clock of UTC";
                case "Hourly": return "Hourly: one value for every hour, on the clock of UTC";
                default: return step;
            }
        }

        private void BuildChoices()
        {
            foreach (Era5Dataset d in _catalog.Datasets)
            {
                var b = new RadioButton
                {
                    GroupName = "era5dataset",
                    Tag = d.Name,
                    Content = Wrapped(d.Name + ": " + d.Comment),
                    Margin = new Thickness(0, _datasetButtons.Count == 0 ? 0 : 4, 0, 0),
                    IsChecked = d.Name == _catalog.DefaultDataset,
                };
                b.Checked += OnChoiceChanged;
                _datasetButtons.Add(b);
                DatasetPanel.Children.Add(b);
            }
            foreach (string s in _catalog.TimeSteps)
            {
                var b = new RadioButton
                {
                    GroupName = "era5step",
                    Tag = s,
                    Content = Wrapped(StepWords(s)),
                    Margin = new Thickness(0, _stepButtons.Count == 0 ? 0 : 4, 0, 0),
                    IsChecked = s == _catalog.DefaultTimeStep,
                };
                b.Checked += OnChoiceChanged;
                _stepButtons.Add(b);
                StepPanel.Children.Add(b);
            }
            foreach (string u in _catalog.Units)
            {
                var b = new RadioButton
                {
                    GroupName = "era5units",
                    Tag = u,
                    Content = Wrapped(u),
                    Margin = new Thickness(0, _unitButtons.Count == 0 ? 0 : 4, 0, 0),
                    IsChecked = u == _catalog.DefaultUnits,
                };
                b.Checked += OnChoiceChanged;
                _unitButtons.Add(b);
                UnitsPanel.Children.Add(b);
            }
            WhatNote.Text = "Every choice checked here is written to the output netCDF file as the variables listed under it, "
                + "each with a value in every cell for every time step. The names in bold are the names of the variables in "
                + "the file. Check a choice to see its variables and what to be careful of; point at one to see what it writes.";
            string group = null;
            foreach (Era5Element e in _catalog.Elements)
            {
                if (e.Group != group)
                {
                    group = e.Group;
                    ElementsPanel.Children.Add(new TextBlock { Text = group, Style = Res("Head"), Margin = new Thickness(0, 12, 0, 4) });
                }
                var row = new ElementRow { Element = e };
                row.Box = new CheckBox
                {
                    IsChecked = e.Default,
                    Content = Wrapped(e.Label),
                    Margin = new Thickness(0, 2, 0, 0),
                    ToolTip = Writes(e),
                };
                row.Box.Checked += OnElementChanged;
                row.Box.Unchecked += OnElementChanged;
                row.Why = new TextBlock { Style = Res("Note"), Margin = new Thickness(20, 2, 0, 0), Visibility = Visibility.Collapsed };
                // with every choice the engine has, the list is long: a choice shows what it writes while it is checked
                row.Details = new StackPanel { Margin = new Thickness(0, 0, 0, 6), Visibility = Visibility.Collapsed };
                row.Variables = new StackPanel { Margin = new Thickness(20, 4, 0, 0) };
                Grid.SetIsSharedSizeScope(row.Variables, true);
                row.Details.Children.Add(row.Variables);
                ElementsPanel.Children.Add(row.Box);
                ElementsPanel.Children.Add(row.Why);
                ElementsPanel.Children.Add(row.Details);
                if (!string.IsNullOrEmpty(e.Caution))
                {
                    var caution = new TextBlock { Style = Res("Note"), Margin = new Thickness(20, 6, 0, 0) };
                    caution.Inlines.Add(new Run("What to be careful of: ") { FontWeight = FontWeights.SemiBold });
                    caution.Inlines.Add(new Run(e.Caution));
                    row.Details.Children.Add(caution);
                }
                _elementRows.Add(row);
            }
            foreach (Era5Dataset d in _catalog.Datasets)
            {
                AddProduct(d.HourlyProduct, d.Name + ", values by the hour",
                    "Read for the daily and hourly time steps, and wherever the values of a month are worked out from hours.");
                AddProduct(d.MonthlyProduct, d.Name + ", monthly means",
                    "Read for the monthly time step, where Copernicus's own monthly means are used.");
            }
        }

        /// <summary>What a choice writes, in one line for its tooltip. The
        /// variable of a day and the one of a month can share a name: each
        /// name is said once.</summary>
        private static string Writes(Era5Element e)
        {
            List<string> names = e.Variables.GroupBy(v => v.Code).Select(g => g.Key + " (" + g.First().Label + ")").ToList();
            return (names.Count == 1 ? "Writes the variable " : "Writes the variables ") + string.Join("; ", names)
                + ". Check it to see what a value is and what to be careful of.";
        }

        private void AddProduct(string product, string name, string tip)
        {
            if (string.IsNullOrEmpty(product) || _productRows.Any(p => p.Product == product))
            {
                return;
            }
            var row = new ProductRow { Product = product, Name = name };
            var dock = new DockPanel { Margin = new Thickness(0, 4, 0, 0) };
            var open = new Button
            {
                Content = "Open its page",
                Height = 24,
                Padding = new Thickness(12, 0, 12, 0),
                Margin = new Thickness(8, 0, 0, 0),
                VerticalAlignment = VerticalAlignment.Top,
                ToolTip = "Open the page of this dataset at the Copernicus Climate Data Store in your web browser, at the place "
                    + "where its licence is accepted. Sign in there first if the page asks for it.",
            };
            open.Click += (_, _) => OpenUrl(CopernicusAccount.LicencePage(product));
            DockPanel.SetDock(open, Dock.Right);
            dock.Children.Add(open);
            row.State = new TextBlock { TextWrapping = TextWrapping.Wrap, VerticalAlignment = VerticalAlignment.Center, ToolTip = tip };
            dock.Children.Add(row.State);
            LicencePanel.Children.Add(dock);
            _productRows.Add(row);
        }

        private string Dataset => _datasetButtons.FirstOrDefault(b => b.IsChecked == true)?.Tag as string;

        private string TimeStep => _stepButtons.FirstOrDefault(b => b.IsChecked == true)?.Tag as string;

        /// <summary>The units chosen, by the tool's own words for them; null where the engine's list names none.</summary>
        private string UnitsChoice => _unitButtons.FirstOrDefault(b => b.IsChecked == true)?.Tag as string;

        /// <summary>True when the values are written in the common units (the first choice of the engine's list).</summary>
        private bool CommonUnits => _catalog != null && _catalog.Units.Count > 0 && UnitsChoice == _catalog.Units[0];

        private List<Era5Element> ChosenElements() =>
            _elementRows.Where(r => r.Box.IsEnabled && r.Box.IsChecked == true).Select(r => r.Element).ToList();

        private void OnChoiceChanged(object sender, RoutedEventArgs e) => RefreshChoices();

        private void OnElementChanged(object sender, RoutedEventArgs e)
        {
            if (_filling)
            {
                return;
            }
            // the user's own click: the box is no longer one that this window turned off
            ElementRow row = _elementRows.FirstOrDefault(r => ReferenceEquals(r.Box, sender));
            if (row != null)
            {
                row.TurnedOffByUs = false;
            }
            RefreshChoices();
        }

        private void OnDatesChanged(object sender, SelectionChangedEventArgs e) => ForgetPlan();

        /// <summary>An edge of the typed rectangle, or a limit, was typed: what the last look said is no longer
        /// about the request. (Until 25 December 2026 these six boxes said nothing, and tab 3 went on showing
        /// the check of the request as it was before; independent review.)</summary>
        private void OnRequestTextChanged(object sender, TextChangedEventArgs e)
        {
            if (!_filling)
            {
                ForgetPlan();
            }
        }

        private void OnClockChanged(object sender, SelectionChangedEventArgs e)
        {
            if (!_filling)
            {
                ShowClockNote();
                ForgetPlan();
            }
        }

        /// <summary>Puts every note in step with the dataset, the time step
        /// and the variables now chosen.</summary>
        private void RefreshChoices()
        {
            if (_filling || _catalog == null)
            {
                return;
            }
            string dataset = Dataset, step = TimeStep;
            Era5Dataset d = _catalog.Dataset(dataset);
            if (d == null || step == null)
            {
                return;
            }
            _filling = true;
            try
            {
                foreach (ElementRow row in _elementRows)
                {
                    string why = row.Element.WhyNot(dataset, step);
                    if (why != null)
                    {
                        if (row.Box.IsChecked == true)
                        {
                            row.TurnedOffByUs = true;
                            row.Box.IsChecked = false;
                        }
                        row.Box.IsEnabled = false;
                        row.Why.Text = "Not offered for " + dataset + " with the " + step.ToLowerInvariant() + " time step: " + why;
                        row.Why.Visibility = Visibility.Visible;
                    }
                    else
                    {
                        row.Box.IsEnabled = true;
                        if (row.TurnedOffByUs)
                        {
                            row.TurnedOffByUs = false;
                            row.Box.IsChecked = true;
                        }
                        row.Why.Visibility = Visibility.Collapsed;
                    }
                    FillVariables(row, dataset, step);
                    row.Details.Visibility = row.Box.IsEnabled && row.Box.IsChecked == true ? Visibility.Visible : Visibility.Collapsed;
                }
            }
            finally
            {
                _filling = false;
            }
            CultureInfo c = CultureInfo.CurrentCulture;
            string span = step == "Monthly" ? "Every month from the month of the first day to the month of the last day is taken, whole."
                : step == "Hourly" ? "Every hour of UTC from 00:00 of the first day to 23:00 of the last day is taken."
                : "Every day from the first to the last is taken.";
            DatesNote.Text = span + " " + dataset + " begins on " + d.FirstDay.ToString("d MMMM yyyy", c)
                + ". Its newest days come some days after they happen: Check the request on tab 3 reports what can be had.";
            FirstDate.DisplayDateStart = d.FirstDay;
            LastDate.DisplayDateStart = d.FirstDay;
            FirstDate.DisplayDateEnd = DateTime.Today;
            LastDate.DisplayDateEnd = DateTime.Today;

            // only a day has a clock to choose: hours are hours of UTC, and so is every month. The exception is
            // a month of days (the mean of the days' highest and lowest temperature): its days run on the clock too
            bool days = step == "Daily";
            bool daysOfMonth = step == "Monthly" && ChosenElements().Any(el => el.OfDays);
            ClockPanel.Visibility = days || daysOfMonth ? Visibility.Visible : Visibility.Collapsed;
            if (days)
            {
                NoClockNote.Visibility = Visibility.Collapsed;
                ShowClockNote();
            }
            else
            {
                const string months = "Months are months of UTC, the clock ERA5 is kept on: a month begins at 00:00 UTC on its "
                    + "first day, whatever the local time of the study area";
                NoClockNote.Text = step == "Hourly"
                    ? "Hours are hours of UTC, the clock ERA5 is kept on: there is no clock to choose."
                    : daysOfMonth
                        ? months + ". The exception is the highest and lowest temperature of the day, checked on tab 2: of a "
                          + "month they are means of days, so their days run on the clock chosen above, and their month begins "
                          + "and ends at that clock's midnight."
                        : months + ", and there is no clock to choose. Copernicus's own monthly "
                          + "values are months of UTC, and the months this tool works out from hours are made to match them.";
                NoClockNote.Visibility = Visibility.Visible;
                if (daysOfMonth)
                {
                    ShowClockNote();
                }
            }
            ShowSecondFile();
            ForgetPlan();
        }

        /// <summary>Says, under the output file, where the second file of the run would be (the ocean waves,
        /// chosen with other things), or nothing.</summary>
        private void ShowSecondFile()
        {
            if (SecondFileNote == null || _catalog == null || OutputBox == null)
            {
                return;
            }
            string second = _catalog.SecondFile((OutputBox.Text ?? "").Trim().Trim('"'), ChosenElements());
            SecondFileNote.Text = second == null ? ""
                : "The ocean waves are on larger cells of their own, so they go to a second file beside this one: " + second
                  + ". If that file exists, it is replaced when the run ends well.";
            SecondFileNote.Visibility = second == null ? Visibility.Collapsed : Visibility.Visible;
        }

        private void OnOutputChanged(object sender, TextChangedEventArgs e) => ShowSecondFile();

        /// <summary>Puts in the output box the next name of a series (name.nc,
        /// name_2.nc, ...) after the number <paramref name="after"/> that is
        /// not in use. False when there is none: the box is left as it is.</summary>
        private bool SuggestOutput(string first, int after)
        {
            string next = Era5OutputNames.NextFree(first, after, _catalog?.WavesSuffix ?? Era5OutputNames.DefaultWavesSuffix,
                File.Exists, out int number);
            if (next == null)
            {
                return false;
            }
            _nameFirst = first;
            _nameNumber = number;
            _nameGiven = next;
            OutputBox.Text = next;
            return true;
        }

        /// <summary>After a run that ended well: the output box moves on to
        /// the next name not in use, so that another run does not replace the
        /// file just written. A name this window gave goes on with its series; a name
        /// the user gave starts a series of its own (rain.nc, rain_2.nc). A
        /// name the user put in the box while the run was going is left
        /// alone. Returns the new path, or null when the box was not changed.
        /// (Jeff, 5 December 2026.)</summary>
        internal string MoveOutputOn(string written)
        {
            if (string.IsNullOrWhiteSpace(written) || !SamePath((OutputBox.Text ?? "").Trim().Trim('"'), written))
            {
                return null;
            }
            bool ours = _nameGiven != null && SamePath(written, _nameGiven);
            return SuggestOutput(ours ? _nameFirst : written, ours ? _nameNumber : 1) ? _nameGiven : null;
        }

        private static bool SamePath(string a, string b)
        {
            try
            {
                return string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase);
            }
            catch (Exception)
            {
                return false;
            }
        }

        private void FillVariables(ElementRow row, string dataset, string step)
        {
            row.Variables.Children.Clear();
            foreach (Era5Variable v in row.Element.Variables)
            {
                bool written = v.TimeSteps.Contains(step);
                if (!written && row.Element.Variables.Any(o => o.Code == v.Code && o.TimeSteps.Contains(step)))
                {
                    continue;                   // its namesake of this time step is listed (a day's, or a month's)
                }
                var grid = new Grid { Margin = new Thickness(0, 2, 0, 0), Opacity = written ? 1.0 : 0.55 };
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto, SharedSizeGroup = "era5code" });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                var code = new TextBlock { Text = v.Code, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 12, 0) };
                var text = new TextBlock { TextWrapping = TextWrapping.Wrap };
                text.Inlines.Add(new Run(v.Label + " ("
                    + UnitWords(CommonUnits && !string.IsNullOrEmpty(v.CommonUnits) ? v.CommonUnits : v.Units) + "). "));
                text.Inlines.Add(new Run(written ? row.Element.NoteFor(v, dataset, step)
                                                 : "Not written for the " + step.ToLowerInvariant() + " time step."));
                Grid.SetColumn(code, 0);
                Grid.SetColumn(text, 1);
                grid.Children.Add(code);
                grid.Children.Add(text);
                row.Variables.Children.Add(grid);
            }
        }

        private static string UnitWords(string units) =>
            string.IsNullOrWhiteSpace(units) || units.Trim() == "1" ? "a ratio, no units" : "units: " + units.Trim();

        // =====================================================================
        //  the study area
        // =====================================================================
        private static AreaChoice TypedChoice() => new AreaChoice
        {
            Kind = Era5Actions.KindTyped,
            Label = "A rectangle of longitude and latitude that I type",
            Note = "Decimal degrees on WGS 84. West of Greenwich and south of the equator are negative.",
        };

        // the study area layer that is no longer in the active map, until the user chooses again
        private string _areaLost;

        private void FillAreas(List<AreaChoice> fromMap)
        {
            bool was = _filling;
            bool lost = false;
            _filling = true;
            try
            {
                // what the user chose is kept; what this window put there to begin with is not
                var keep = _areaChosenByUser ? AreaBox.SelectedItem as AreaChoice : null;
                AreaBox.Items.Clear();
                foreach (AreaChoice a in fromMap ?? new List<AreaChoice>())
                {
                    AreaBox.Items.Add(a);
                }
                AreaBox.Items.Add(TypedChoice());
                AreaChoice pick = null;
                if (keep != null)
                {
                    pick = AreaBox.Items.OfType<AreaChoice>().FirstOrDefault(a => a.Kind == keep.Kind
                        && (a.Kind != AreaChoice.KindLayer || ReferenceEquals(a.Layer, keep.Layer)));
                    // A study area LAYER that is no longer in the list (another map became active, or the layer
                    // was removed) cannot be kept. Until 29 December 2026 another choice took its place without
                    // a word, the fault the independent review of 25 December 2026 found in four other
                    // windows: the note under the box now says so, until the user chooses a study area again.
                    if (pick == null && keep.Kind == AreaChoice.KindLayer)
                    {
                        _areaLost = keep.Label;
                        lost = true;
                    }
                }
                // a layer selected in the Contents pane is the likeliest study area; else the first choice
                pick = pick ?? AreaBox.Items.OfType<AreaChoice>().FirstOrDefault(a => a.IsSelectedInContents)
                    ?? AreaBox.Items.OfType<AreaChoice>().First();
                AreaBox.SelectedItem = pick;
            }
            finally
            {
                _filling = was;
            }
            ShowArea();
            if (lost)
            {
                ForgetPlan();                   // what the last look said was about the study area that is gone
            }
        }

        private async Task LoadAreasAsync()
        {
            try
            {
                FillAreas(await Era5Actions.ListAreasAsync());
            }
            catch (Exception)
            {
                // outside Pro, or no map: the typed rectangle is all there is
            }
        }

        private async void OnAreaDropDown(object sender, EventArgs e) => await LoadAreasAsync();

        private void OnAreaChanged(object sender, SelectionChangedEventArgs e)
        {
            if (!_filling)
            {
                _areaChosenByUser = true;
                _areaLost = null;               // the user chose for themselves
                ShowArea();
                ForgetPlan();
            }
        }

        private void ShowArea()
        {
            var a = AreaBox.SelectedItem as AreaChoice;
            AreaNote.Text = (_areaLost == null || a == null ? ""
                : "The study area \"" + _areaLost + "\" is not in the map that is active now, so the study area is now \""
                  + a.Label + "\". ") + (a?.Note ?? "");
            BoxPanel.Visibility = a != null && a.Kind == Era5Actions.KindTyped ? Visibility.Visible : Visibility.Collapsed;
        }

        // =====================================================================
        //  the clock of the days
        // =====================================================================
        private void FillClock()
        {
            ClockBox.Items.Add(new ClockChoice { Offset = null, Label = "The local standard time at the study area's longitude" });
            ClockBox.Items.Add(new ClockChoice { Offset = 0, Label = "UTC" });
            for (int h = -12; h <= 14; h++)
            {
                if (h != 0)
                {
                    int n = Math.Abs(h);
                    ClockBox.Items.Add(new ClockChoice
                    {
                        Offset = h,
                        Label = "UTC" + (h > 0 ? "+" : "-") + n.ToString(CultureInfo.InvariantCulture) + "  (" + n.ToString(CultureInfo.CurrentCulture)
                            + (n == 1 ? " hour " : " hours ") + (h > 0 ? "ahead of" : "behind") + " UTC)",
                    });
                }
            }
            ClockBox.SelectedIndex = 0;
        }

        private void ShowClockNote()
        {
            var c = ClockBox.SelectedItem as ClockChoice;
            const string what = "Days run from midnight to midnight";
            ClockNote.Text = c == null ? ""
                : c.Offset == null
                    ? what + " of the local standard time at the middle of the study area: one hour for every 15 degrees of "
                      + "longitude, the same all year (no daylight saving time). The report names the clock that was used."
                : c.Offset == 0
                    ? what + " of UTC. Away from the longitude of Greenwich that is not local midnight: at 105 degrees "
                      + "west, midnight of UTC is 5 in the afternoon of the day before."
                    : what + " of this clock, the same all year (no daylight saving time).";
        }

        // =====================================================================
        //  what the window hands the tool
        // =====================================================================
        private static bool Number(string text, out double value)
        {
            string t = (text ?? "").Trim();
            return double.TryParse(t, NumberStyles.Float, CultureInfo.CurrentCulture, out value)
                || double.TryParse(t, NumberStyles.Float, CultureInfo.InvariantCulture, out value);
        }

        /// <summary>The request the tabs describe, or null with what is
        /// missing in <paramref name="problem"/> and the tab it is on in
        /// <paramref name="tab"/>.</summary>
        private Era5Actions.Request BuildRequest(bool planOnly, out string problem, out int tab)
        {
            problem = null;
            tab = 0;
            if (_catalog == null)
            {
                problem = "The list of what this tool offers could not be read.";
                return null;
            }
            var r = new Era5Actions.Request { PlanOnly = planOnly, Dataset = Dataset, TimeStep = TimeStep };
            Era5Dataset d = _catalog.Dataset(r.Dataset);
            if (d == null || r.TimeStep == null)
            {
                problem = "Choose a dataset and a time step on tab 1.";
                return null;
            }
            var area = AreaBox.SelectedItem as AreaChoice;
            if (area == null)
            {
                problem = "Choose a study area on tab 1.";
                return null;
            }
            if (area.Kind == Era5Actions.KindTyped)
            {
                if (!Number(WestBox.Text, out double w) || !Number(SouthBox.Text, out double s)
                    || !Number(EastBox.Text, out double e) || !Number(NorthBox.Text, out double n))
                {
                    problem = "Type the four edges of the rectangle on tab 1, in decimal degrees: west, south, east and north.";
                    return null;
                }
                problem = RectangleProblem(w, s, e, n);
                if (problem != null)
                {
                    return null;
                }
                r.Box = (w, s, e, n);
            }
            else
            {
                r.Area = area;
            }
            if (FirstDate.SelectedDate == null || LastDate.SelectedDate == null)
            {
                problem = "Give the first day and the last day on tab 1.";
                return null;
            }
            r.First = FirstDate.SelectedDate.Value.Date;
            r.Last = LastDate.SelectedDate.Value.Date;
            if (r.Last < r.First)
            {
                problem = "The last day on tab 1 is before the first day.";
                return null;
            }
            if (r.First < d.FirstDay)
            {
                problem = d.Name + " begins on " + d.FirstDay.ToString("d MMMM yyyy", CultureInfo.CurrentCulture)
                    + ". Give a first day on tab 1 that is no earlier.";
                return null;
            }
            List<Era5Element> chosen = ChosenElements();
            if (chosen.Count == 0)
            {
                tab = 1;
                problem = "Check at least one choice on tab 2.";
                return null;
            }
            r.Elements = chosen.Select(el => el.Label).ToList();
            // only a day has a clock of its own, and a month of days (the days' highest and lowest temperature)
            r.ClockOffset = r.TimeStep == "Daily" || (r.TimeStep == "Monthly" && chosen.Any(el => el.OfDays))
                ? (ClockBox.SelectedItem as ClockChoice)?.Offset : null;
            r.Units = UnitsChoice;

            tab = 2;
            if (!Number(MaxGbBox.Text, out double gb) || gb <= 0)
            {
                LimitsBox.IsExpanded = true;
                problem = "Under Limits on tab 3, the largest output file allowed must be a number above 0.";
                return null;
            }
            if (!int.TryParse((MaxWaitBox.Text ?? "").Trim(), NumberStyles.Integer, CultureInfo.CurrentCulture, out int wait) || wait < 1)
            {
                LimitsBox.IsExpanded = true;
                problem = "Under Limits on tab 3, the longest wait for one request must be a whole number of minutes, 1 or more.";
                return null;
            }
            r.MaxGb = gb;
            r.MaxWaitMinutes = wait;
            if (!planOnly)
            {
                string path = (OutputBox.Text ?? "").Trim().Trim('"');
                if (path.Length == 0)
                {
                    problem = "Give the output netCDF file on tab 3.";
                    return null;
                }
                string why = OutputProblem(ref path);
                if (why != null)
                {
                    problem = why;
                    return null;
                }
                OutputBox.Text = path;
                r.OutputPath = path;
            }
            return r;
        }

        /// <summary>Why a path cannot be the output file, or null. A name
        /// without an extension gets ".nc".</summary>
        internal static string OutputProblem(ref string path)
        {
            string folder, name;
            try
            {
                path = path.Replace('/', '\\');
                folder = Path.GetDirectoryName(path);
                name = Path.GetFileName(path);
            }
            catch (Exception)
            {
                return "The output file's path cannot be read. Use Browse on tab 3.";
            }
            if (string.IsNullOrEmpty(folder) || string.IsNullOrEmpty(name) || !Path.IsPathRooted(path))
            {
                return "Give the output file on tab 3 with its whole path: the folder, then the name of the file.";
            }
            string ext = Path.GetExtension(name);
            if (ext.Length == 0)
            {
                path += ".nc";
            }
            else if (!ext.Equals(".nc", StringComparison.OrdinalIgnoreCase))
            {
                return "The output is a netCDF file: its name on tab 3 must end in .nc.";
            }
            // inside a geodatabase: ".gdb" or ".sde" followed by a separator or the end of the folder's path
            string low = folder.ToLowerInvariant().TrimEnd('\\') + "\\";
            if (low.Contains(".gdb\\") || low.Contains(".sde\\"))
            {
                return "A netCDF file cannot be written inside a geodatabase. Choose a folder on tab 3.";
            }
            if (!Directory.Exists(folder))
            {
                return "The folder of the output file on tab 3 does not exist: " + folder;
            }
            return null;
        }

        // =====================================================================
        //  checking a request, and getting the data
        // =====================================================================
        /// <summary>The choices changed: what the last look said is no longer about them.</summary>
        private void ForgetPlan()
        {
            if (PlanText == null || WaitText == null)
            {
                return;
            }
            if (_busy)
            {
                _forgetWhenDone = true;         // a run is going: its own lines stay until it is over
                return;
            }
            _plan = null;
            PlanText.Visibility = Visibility.Collapsed;
            WaitText.Text = Era5Plan.NoWaitYet;
        }

        /// <summary>Shows what a look said: the expected wait beside the buttons, and the rest under it
        /// (with what the look warned of, where its report is not shown).</summary>
        private void ShowPlan(Era5Plan plan, IEnumerable<string> warnings = null)
        {
            _plan = plan;
            _planShownAt = DateTime.UtcNow;
            WaitText.Text = plan.WaitLine();
            List<string> notes = (warnings ?? Enumerable.Empty<string>()).Select(w => "Note: " + w).ToList();
            if (plan.Periods > 0 || notes.Count > 0)
            {
                PlanText.Text = string.Join(Environment.NewLine, (plan.Periods > 0 ? new[] { plan.Words() } : new string[0]).Concat(notes));
                PlanText.Visibility = Visibility.Visible;
            }
        }

        /// <summary>True while a look or a run that the user started is going. (The look that the opening of
        /// tab 3 starts by itself is not one: nothing is lost when the window closes on it.)</summary>
        internal bool IsRunning => _busy && !_looking;

        /// <summary>Tab 3 was opened.</summary>
        private async void OnTabChanged(object sender, SelectionChangedEventArgs e)
        {
            // the lists and date pickers inside the tabs raise this event too
            if (!(sender is TabControl tabs) || !ReferenceEquals(e.OriginalSource, tabs) || tabs.SelectedIndex != 2)
            {
                return;
            }
            // What the active map shows, and the features and the selection of a layer, change without a word to
            // this window. So the look at such a study area is made again when the tab is opened (independent
            // review, 25 December 2026: the check of the earlier area stayed). Not within some seconds of the
            // last look: going back and forth between the tabs must not send Copernicus a run of questions.
            var area = AreaBox.SelectedItem as AreaChoice;
            if (!_busy && _plan != null && area != null && area.Kind != Era5Actions.KindTyped
                && (DateTime.UtcNow - _planShownAt).TotalSeconds > 15)
            {
                ForgetPlan();
            }
            await LookQuietlyAsync();
        }

        /// <summary>Works out the expected wait of the request the tabs now describe, without a click (Jeff,
        /// 5 December 2026: "check request by itself when it opens"). It is the look of Check the request, made
        /// quietly: the report of an earlier run stays as it is, nothing is asked of the user, and a request
        /// that is not complete yet is only named beside the buttons. Nothing is downloaded, no file is written
        /// and no key is used. Nothing is done while the last look still holds.</summary>
        internal async Task LookQuietlyAsync()
        {
            if (_busy || _filling || _plan != null || _catalog == null || WaitText == null)
            {
                return;
            }
            bool limitsWereOpen = LimitsBox.IsExpanded;
            Era5Actions.Request r = BuildRequest(true, out string problem, out int _);
            if (r == null)
            {
                LimitsBox.IsExpanded = limitsWereOpen;          // nothing on the tab moves by itself
                WaitText.Text = Era5Plan.NoWaitBecause(problem);
                return;
            }
            double wasValue = Progress.Value;
            string wasText = ProgressText.Text;
            var cts = _workCts = new CancellationTokenSource();
            Era5Actions.LookResult look;
            _looking = true;
            SetBusy(true);
            WaitText.Text = Era5Plan.WaitBeingWorkedOut;
            PlanText.Visibility = Visibility.Collapsed;
            try
            {
                if (LookStandIn != null)
                {
                    (string summary, string[] warnings, string[] errors) = await LookStandIn(r.Words());
                    look = Era5Actions.LookResult.From(summary, warnings, errors, false);
                }
                else
                {
                    look = await Era5Actions.LookAsync(r, cts.Token);
                }
            }
            catch (OperationCanceledException)
            {
                look = new Era5Actions.LookResult { Cancelled = true };
            }
            catch (Exception ex)
            {
                look = new Era5Actions.LookResult { Problem = ex.Message };
            }
            // what the bar and its line said of an earlier run stays
            Progress.Value = wasValue;
            ProgressText.Text = wasText;
            if (look.Plan != null)
            {
                ShowPlan(look.Plan, look.Warnings);
            }
            else
            {
                WaitText.Text = look.Cancelled ? Era5Plan.NoWaitYet : Era5Plan.NoWaitBecause(look.Problem);
            }
            _looking = false;
            SetBusy(false);
        }

        /// <summary>Asked before the window closes in the middle of a run.</summary>
        internal const string CloseQuestion = "A run is going. Closing this window stops it: no file is written, and a "
            + "request that is waiting at Copernicus is taken out of its queue.\n\nStop the run and close?";

        /// <summary>A question with Yes and No; No where nobody can be asked.</summary>
        private static bool Ask(string question)
        {
            try
            {
                return Era5Actions.Confirm(question);
            }
            catch (Exception)
            {
                return false;
            }
        }

        /// <summary>What is wrong with a typed rectangle, or null. Its longitudes may run past 180
        /// degrees: a rectangle across the 180th meridian is typed with an east edge past 180 (170 and
        /// 190) or a west edge below -180 (-190 and -170), and a rectangle may be up to 360 degrees wide
        /// (the rule of era5_climate.window_for_box; Jeff, 25 December 2026).</summary>
        internal static string RectangleProblem(double w, double s, double e, double n)
        {
            if (w < -360 || e > 360 || e - w > 360 || s < -90 || n > 90 || !(w < e) || !(s < n))
            {
                return "The rectangle on tab 1 needs a west edge less than its east edge and a south edge less than its "
                    + "north edge, the latitudes from -90 to 90. West of Greenwich and south of the equator are negative. "
                    + "For a rectangle across the 180th meridian, type an east edge past 180: west 170 and east 190 run "
                    + "from 170 E to 170 W. No longitude may be past 360 or below -360, and a rectangle may be up to 360 "
                    + "degrees wide.";
            }
            return null;
        }

        /// <summary>The question asked before a run that would replace files, or null when none of its
        /// files exists. The tool replaces a file only when the new one is complete (until 25 December
        /// 2026 ArcGIS removed the output file when the run started).</summary>
        internal static string ReplaceQuestion(string output, string second)
        {
            bool first = !string.IsNullOrEmpty(output) && File.Exists(output);
            bool other = !string.IsNullOrEmpty(second) && File.Exists(second);
            if (!first && !other)
            {
                return null;
            }
            string nl = Environment.NewLine;
            string text = "";
            if (first)
            {
                text = "This file exists:" + nl + output + nl + nl + "It is replaced when the new file is complete. A run "
                    + "that fails or is cancelled leaves it as it is. Layers of the project that show it are taken out of "
                    + "their maps at that moment, and the new file's layers are added.";
            }
            if (other)
            {
                text += (first ? nl + nl + "The file of the ocean waves exists too:" : "The ocean waves are written to a file of "
                    + "their own, and that file exists:") + nl + second + nl + nl + "It is replaced when the run ends well. A run "
                    + "that fails or is cancelled leaves it as it is.";
            }
            return text + nl + nl + (first && other ? "Replace them?" : "Replace it?");
        }

        private void Refuse(string problem, int tab)
        {
            Tabs.SelectedIndex = tab;
            Say(problem);
        }

        /// <summary>A look at what the request would ask of Copernicus.
        /// Nothing is downloaded, no file is written and no key is used.</summary>
        private async void OnCheck(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            Era5Actions.Request r = BuildRequest(true, out string problem, out int tab);
            if (r == null)
            {
                Refuse(problem, tab);
                return;
            }
            SetBusy(true);
            try
            {
                await RunToolAsync(r);
            }
            finally
            {
                SetBusy(false);
            }
        }

        /// <summary>The Python command of the run that Get the data would
        /// start now, for the Copy Python button, or null when a choice is
        /// still missing: the window then says which, as it does for Get the
        /// data. Nothing is run and nothing is asked of Copernicus.</summary>
        private async Task<string> PythonCommandAsync()
        {
            if (_busy)
            {
                return null;
            }
            Era5Actions.Request r = BuildRequest(false, out string problem, out int tab);
            if (r == null)
            {
                Refuse(problem, tab);
                return null;
            }
            return await Era5Actions.PythonAsync(r);
        }

        private async void OnGet(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            Era5Actions.Request r = BuildRequest(false, out string problem, out int tab);
            if (r == null)
            {
                Refuse(problem, tab);
                return;
            }
            List<Era5Element> chosen = ChosenElements();
            SetStatus(null);
            SetBusy(true);
            try
            {
                // The account first: a run that is bound to be refused is not started at all.
                Step(1, "Asking Copernicus about the account...");
                List<string> products = _catalog.Products(r.Dataset, r.TimeStep, chosen);
                var cts = _workCts = new CancellationTokenSource();
                CopernicusAccount.State state = await _account.StateAsync(products, cts.Token);
                Remember(state, products);
                if (!state.Ready)
                {
                    Step(0, "");
                    if (state.HasKey && state.KeyAccepted && state.Problem == null)
                    {
                        Refuse("The account has not accepted the licence of " + Names(state.NotAccepted) + ", so Copernicus "
                            + "would refuse this request. Click Open its page under Licences on this tab, accept the terms "
                            + "of use on Copernicus's page, and then click Get the data again.", AccountTab);
                    }
                    else if (state.Problem != null)
                    {
                        Say("Nothing was started, because Copernicus could not be asked about the account: " + state.Problem);
                    }
                    else
                    {
                        Refuse(state.HasKey ? new CopernicusAccount.KeyRefusedException().Message : CopernicusAccount.NoKey, AccountTab);
                    }
                    return;
                }
                // The request itself, before anything is asked for: what it takes, and how long it is
                // expected to wait in Copernicus's queue. A request that would be refused stops here.
                Era5Plan plan = await RunToolAsync(r.AsLook());
                if (plan == null)
                {
                    return;                         // refused or cancelled: the report says why
                }
                if (plan.IsLongWait(_catalog.LongWaitMinutes) && !Ask(plan.LongWaitQuestion()))
                {
                    Step(0, "");
                    SetStatus("Nothing was started. A shorter span of dates, fewer choices or a smaller study area would "
                        + "shorten the wait.");
                    return;
                }
                string question = ReplaceQuestion(r.OutputPath, _catalog.SecondFile(r.OutputPath, chosen));
                if (question != null && !Ask(question))
                {
                    Step(0, "");
                    SetStatus("Nothing was started. Give another file name on this tab to keep what exists.");
                    return;
                }
                if (await RunToolAsync(r) != null)
                {
                    // the run ended well: the next run gets a name of its own
                    string next = MoveOutputOn(r.OutputPath);
                    if (next != null)
                    {
                        Step(100, "Done. The output name above has moved on to " + Path.GetFileName(next)
                            + ", so that another run does not replace the file just written.");
                    }
                }
            }
            catch (Exception ex)
            {
                Step(0, "");
                Say("Nothing was started: " + CopernicusAccount.Short(ex));
            }
            finally
            {
                SetBusy(false);
            }
        }

        /// <summary>Runs the geoprocessing tool and shows its messages and
        /// progress as they come. Returns what the tool said of the request
        /// when it ended well (for a look, that is shown too), and null when
        /// it failed or was cancelled. The caller has set the window busy.</summary>
        private async Task<Era5Plan> RunToolAsync(Era5Actions.Request r)
        {
            SetStatus(null);
            Tabs.SelectedIndex = 2;
            var cts = _workCts = new CancellationTokenSource();
            LogBox.Document.Blocks.Clear();
            PlanText.Visibility = Visibility.Collapsed;
            try
            {
                Step(1, r.PlanOnly ? "Checking the request..." : "Starting the geoprocessing tool...");
                _toolMessages = 0;
                _toolSaidCancelled = false;
                var result = await Era5Actions.RunToolAsync(r,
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
                        OnToolMessage(m.Text ?? "", Era5Actions.Severity(m));
                    }
                }
                if (result.IsCanceled || cts.IsCancellationRequested)
                {
                    if (!_toolSaidCancelled)
                    {
                        Log("Cancelled.");
                    }
                    Step(0, "Cancelled.");
                    return null;
                }
                if (result.IsFailed)
                {
                    Step(0, "Stopped. The report below says why.");
                    return null;
                }
                // a summary that cannot be read is no reason to stop: the look, or the run, ended well
                Era5Plan plan = Era5Plan.Parse(Era5Actions.SummaryOf(result)) ?? new Era5Plan();
                if (r.PlanOnly)
                {
                    ShowPlan(plan);
                    Step(100, "Checked. Nothing was downloaded and no file was written.");
                }
                else
                {
                    Log("This run is recorded in the Geoprocessing History (Analysis tab, History). Right-click its entry there "
                        + "and choose Copy Python Command to repeat the same request from a script. ArcGIS Pro does not record "
                        + "where the toolbox is for a run started from a window, so the first line of the copied command names "
                        + "the wrong toolbox. Replace that line with this one:");
                    Log("    arcpy.ImportToolbox(r\"" + Era5Actions.ToolboxPath + "\")");
                    Step(100, "Done.");
                }
                return plan;
            }
            catch (OperationCanceledException)
            {
                Log("Cancelled.");
                Step(0, "Cancelled.");
                return null;
            }
            catch (Exception ex)
            {
                Log("Stopped: " + ex.Message);
                Step(0, "Stopped: " + ex.Message);
                return null;
            }
        }

        private void OnCancel(object sender, RoutedEventArgs e) => _workCts?.Cancel();

        private void SetBusy(bool busy)
        {
            _busy = busy;
            GetButton.IsEnabled = !busy && _catalog != null;
            CheckButton.IsEnabled = !busy && _catalog != null;
            CancelButton.IsEnabled = busy;
            if (!busy && _forgetWhenDone)
            {
                // the choices were changed while the run was going: what was checked is no longer about them
                _forgetWhenDone = false;
                ForgetPlan();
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

        // =====================================================================
        //  the Copernicus account
        // =====================================================================
        private string Names(IEnumerable<string> products)
        {
            List<string> names = products.Select(p => _productRows.FirstOrDefault(row => row.Product == p)?.Name ?? p).ToList();
            return names.Count == 0 ? "a dataset"
                : names.Count == 1 ? names[0]
                : string.Join(", ", names.Take(names.Count - 1)) + " and " + names[names.Count - 1];
        }

        /// <summary>Keeps what Copernicus said of the key and of these products.</summary>
        private void Remember(CopernicusAccount.State state, IEnumerable<string> asked)
        {
            _accountProblem = state.Problem;
            if (!state.HasKey)
            {
                _keyState = KeyNotAsked;
                foreach (ProductRow row in _productRows)
                {
                    row.Accepted = null;
                }
            }
            else if (state.Problem == null)
            {
                _keyState = state.KeyAccepted ? KeyAccepted : KeyRefused;
                foreach (ProductRow row in _productRows)
                {
                    if (!state.KeyAccepted)
                    {
                        row.Accepted = null;
                    }
                    else if (asked.Contains(row.Product))
                    {
                        row.Accepted = !state.NotAccepted.Contains(row.Product);
                    }
                }
            }
            ShowAccount();
        }

        /// <summary>The account in words: on its tab, and in the line under every tab.</summary>
        private void ShowAccount()
        {
            int place = CopernicusAccount.KeyPlace();
            string where = place == CopernicusAccount.KeyInVariable
                ? "A key is set in the environment variable " + CopernicusAccount.KeyVariable + ", and the tool uses it."
                : "A key is saved on this computer, in Windows Credential Manager.";
            string tabText, line;
            if (place == CopernicusAccount.KeyNowhere)
            {
                tabText = "No key is saved on this computer.";
                line = "no key is saved on this computer. A run needs one.";
            }
            else if (_accountProblem != null)
            {
                tabText = where + " Copernicus could not be asked about it: " + _accountProblem;
                line = "a key is saved, but Copernicus could not be asked about it.";
            }
            else if (_keyState == KeyRefused)
            {
                tabText = where + " Copernicus does not accept it. Copy the key again from the page of step 2 and save it here.";
                line = "Copernicus does not accept the saved key.";
            }
            else if (_keyState == KeyNotAsked)
            {
                tabText = where + " It has not been checked with Copernicus since this window opened.";
                line = "a key is saved. It is checked with Copernicus when a run starts.";
            }
            else
            {
                List<ProductRow> missing = _productRows.Where(p => p.Accepted == false).ToList();
                bool all = _productRows.Count > 0 && _productRows.All(p => p.Accepted == true);
                tabText = where + " Copernicus accepts it."
                    + (missing.Count > 0 ? " The licence of " + Names(missing.Select(p => p.Product)) + " is not accepted yet: see Licences below."
                       : all ? " The account has accepted the licence of every dataset this tool reads." : "");
                line = missing.Count > 0 ? "the key is good, but a licence is not accepted yet."
                    : all ? "ready." : "the key is good.";
            }
            AccountState.Text = tabText;
            // beside the box itself: an empty box must not read as "no key" (Jeff, 5 December 2026). The key
            // is never put back in the box.
            KeyNote.Text = place == CopernicusAccount.KeyInCredentialManager
                ? "A key is already saved, in Windows Credential Manager. The box stays empty on purpose: paste a key only to "
                    + "replace the saved one."
                : place == CopernicusAccount.KeyInVariable
                ? "The tool uses the key in the environment variable " + CopernicusAccount.KeyVariable + ". A key saved here "
                    + "would be used in its place."
                : "No key is saved on this computer yet. Paste your key in the box, then click Check and save.";
            AccountLineText.Text = "Copernicus account: " + line + "  ";
            RemoveKeyButton.IsEnabled = place == CopernicusAccount.KeyInCredentialManager && !_accountBusy;
            foreach (ProductRow row in _productRows)
            {
                row.State.Text = row.Name + ": " + (row.Accepted == true ? "licence accepted."
                    : row.Accepted == false ? "LICENCE NOT ACCEPTED. Open its page, accept the terms of use there, and check again."
                    : "not checked since this window opened.");
                row.State.FontWeight = row.Accepted == false ? FontWeights.SemiBold : FontWeights.Normal;
            }
        }

        private void SetAccountBusy(bool busy)
        {
            _accountBusy = busy;
            SaveKeyButton.IsEnabled = !busy;
            ClientFileButton.IsEnabled = !busy;
            CheckAccountButton.IsEnabled = !busy;
            RemoveKeyButton.IsEnabled = !busy && CopernicusAccount.KeyPlace() == CopernicusAccount.KeyInCredentialManager;
        }

        private void OnShowAccountTab(object sender, RoutedEventArgs e) => Tabs.SelectedIndex = AccountTab;

        /// <summary>Asks Copernicus about the saved key and every licence.
        /// Nothing is changed at Copernicus.</summary>
        private async Task CheckAccountAsync(string saidFirst)
        {
            List<string> products = _productRows.Select(p => p.Product).ToList();
            var cts = _accountCts = new CancellationTokenSource();
            CopernicusAccount.State state = await _account.StateAsync(products, cts.Token);
            Remember(state, products);
            SetStatus(!state.HasKey ? CopernicusAccount.NoKey
                : state.Problem != null ? (saidFirst ?? "") + "Copernicus could not be asked about the account: " + state.Problem
                : !state.KeyAccepted ? new CopernicusAccount.KeyRefusedException().Message
                : state.NotAccepted.Count > 0
                    ? (saidFirst ?? "") + "The licence of " + Names(state.NotAccepted) + " is not accepted yet. Click Open its page "
                      + "under Licences, accept the terms of use on Copernicus's page, and click Check with Copernicus again."
                    : (saidFirst ?? "") + "The account is ready: Copernicus accepts the key, and the licence of every dataset "
                      + "this tool reads is accepted.");
        }

        private async void OnCheckAccount(object sender, RoutedEventArgs e)
        {
            if (_accountBusy)
            {
                return;
            }
            SetAccountBusy(true);
            SetStatus("Asking Copernicus...");
            try
            {
                await CheckAccountAsync(null);
            }
            catch (Exception ex)
            {
                SetStatus(CopernicusAccount.Short(ex));
            }
            finally
            {
                SetAccountBusy(false);
            }
        }

        /// <summary>Asks Copernicus whether it accepts a key; saves it only if it does.</summary>
        private async Task CheckAndSaveAsync(string key, string from)
        {
            SetAccountBusy(true);
            SetStatus("Asking Copernicus whether it accepts the key...");
            try
            {
                var cts = _accountCts = new CancellationTokenSource();
                bool ok = await _account.CheckKeyAsync(key, cts.Token);
                if (!ok)
                {
                    Say("Copernicus did not accept " + from + ", and nothing was saved. Copy the key again from "
                        + CopernicusAccount.KeyPage + " (signed in): it is the text after the word key.");
                    return;
                }
                try
                {
                    CopernicusAccount.SaveKey(key);
                }
                catch (Exception ex)
                {
                    Say("Copernicus accepts the key, but Windows could not save it in Credential Manager: " + ex.Message);
                    return;
                }
                KeyBox.Clear();
                _keyState = KeyAccepted;
                _accountProblem = null;
                ShowAccount();
                await CheckAccountAsync("Copernicus accepts " + from + ", and it is saved in Windows Credential Manager. ");
            }
            catch (Exception ex)
            {
                SetStatus("Nothing was saved. " + CopernicusAccount.Short(ex));
            }
            finally
            {
                SetAccountBusy(false);
            }
        }

        private async void OnSaveKey(object sender, RoutedEventArgs e)
        {
            if (_accountBusy)
            {
                return;
            }
            string key = (KeyBox.Password ?? "").Trim();
            if (key.Length == 0)
            {
                Say("Paste your key into the box first. The page " + CopernicusAccount.KeyPage + " shows it when you are signed in.");
                return;
            }
            if (!CopernicusAccount.CouldBeKey(key))
            {
                Say("What is in the box cannot be a key: a key is one piece of text with no spaces or line breaks in it. "
                    + "Copy only the text after the word key.");
                return;
            }
            await CheckAndSaveAsync(key, "the key");
        }

        private async void OnReadClientFile(object sender, RoutedEventArgs e)
        {
            if (_accountBusy)
            {
                return;
            }
            string key = CopernicusAccount.ReadClientFile(out string file, out string problem);
            if (key == null)
            {
                Say(problem);
                return;
            }
            await CheckAndSaveAsync(key, "the key in " + file);
        }

        private void OnRemoveKey(object sender, RoutedEventArgs e)
        {
            if (_accountBusy)
            {
                return;
            }
            bool yes;
            try
            {
                yes = Era5Actions.Confirm("Remove the Copernicus key from this computer?" + Environment.NewLine + Environment.NewLine
                    + "It is taken out of Windows Credential Manager. Your account at Copernicus is not changed, and the "
                    + "key can be saved here again at any time.");
            }
            catch (Exception)
            {
                yes = false;
            }
            if (!yes)
            {
                return;
            }
            try
            {
                CopernicusAccount.RemoveKey();
            }
            catch (Exception ex)
            {
                Say("Windows could not remove the key: " + ex.Message);
                return;
            }
            _keyState = KeyNotAsked;
            _accountProblem = null;
            foreach (ProductRow row in _productRows)
            {
                row.Accepted = null;
            }
            ShowAccount();
            SetStatus(CopernicusAccount.KeyPlace() == CopernicusAccount.KeyInVariable
                ? "The key was removed from Windows Credential Manager. The environment variable " + CopernicusAccount.KeyVariable
                  + " still holds a key, and the tool will use that one."
                : "The key was removed from this computer.");
        }

        private static string SelfHelp()
        {
            string entry = CredentialStore.TargetName(CopernicusAccount.Service);
            return "You can make the entry yourself, so that you never paste the key into this window:\n"
                + "1. Open the Windows Start menu, type Credential Manager and open it.\n"
                + "2. Click Windows Credentials, then Add a generic credential.\n"
                + "3. Internet or network address:  " + entry + "\n"
                + "4. User name:  " + CopernicusAccount.TokenUser + "     Password:  your key.  Click OK.\n"
                + "Then click Check with Copernicus on this tab.\n\n"
                + "Or, in a Command Prompt or PowerShell window, type this line as it is; Windows then asks for the "
                + "password, which is your key, without showing it:\n"
                + "cmdkey /generic:" + entry + " /user:" + CopernicusAccount.TokenUser + " /pass\n\n"
                + "To remove the entry, click Remove the key from this computer, or find it in the same list in "
                + "Credential Manager and click Remove.\n\n"
                + "The geoprocessing tool reads the key from that entry. Where there is none (a Windows account that only "
                + "runs scheduled scripts, say), it reads the environment variable " + CopernicusAccount.KeyVariable + ".";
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

        /// <summary>The report as plain text (for tests).</summary>
        internal string LogText() => new TextRange(LogBox.Document.ContentStart, LogBox.Document.ContentEnd).Text;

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
                Era5Actions.Info(message);
            }
            catch (Exception)
            {
                // outside Pro the status line is all there is
            }
        }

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
                Era5Actions.Help();
            }
            catch (Exception)
            {
            }
        }

        private void OnBrowse(object sender, RoutedEventArgs e)
        {
            try
            {
                string picked = Era5Actions.BrowseOutput(OutputBox.Text);
                if (picked != null)
                {
                    OutputBox.Text = picked;
                }
            }
            catch (Exception ex)
            {
                SetStatus("The dialog could not be opened: " + ex.Message);
            }
        }

        private void OnClose(object sender, RoutedEventArgs e) => CloseRequested?.Invoke(this, EventArgs.Empty);
    }
}
