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

namespace WildlifeTools.OnlineData.Wind
{
    /// <summary>
    /// The content of the Gridded Wind Data window. What it offers (the
    /// sources, what each one is, the time steps, the variables) is read
    /// from gridded_wind_sources.json, which the Python engine writes; and
    /// ArcGIS Pro is reached only through <see cref="WindActions"/>, from
    /// clicks, so the panel can be built and drawn outside Pro.
    ///
    /// The window itself asks nothing of any server: the geoprocessing
    /// tool does, and only in a run that Get the data starts. A look at a
    /// request (Check the request, and the look the opening of tab 3
    /// makes) is arithmetic: it reaches nobody.
    /// </summary>
    public partial class WindPanel : UserControl
    {
        public event EventHandler CloseRequested;

        /// <summary>Where the list of what the tool offers is read from. A
        /// test may point it at a file of its own before a panel is made.</summary>
        internal static string CatalogFile { get; set; }

        /// <summary>Today. A test may give a day of its own.</summary>
        internal static Func<DateTime> Today { get; set; } = () => DateTime.Today;

        private const int GetTab = 2;

        private WindCatalog _catalog;
        private bool _busy, _loadedOnce, _filling, _areaChosenByUser, _datesGivenByUser, _forgetWhenDone;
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
        private WindPlan _plan;                 // what the last look said of the request the tabs now describe
        private DateTime _planShownAt = DateTime.MinValue;     // when that look was shown
        private int _toolMessages;
        private bool _toolSaidCancelled;
        private CancellationTokenSource _workCts;

        private readonly List<RadioButton> _sourceButtons = new List<RadioButton>();
        private readonly List<RadioButton> _stepButtons = new List<RadioButton>();
        private readonly List<TextBlock> _stepNotes = new List<TextBlock>();     // one for each step button

        public WindPanel()
        {
            InitializeComponent();
            ReportCopy.Attach(CopyReportButton, LogBox);
            global::WildlifeTools.PythonCopy.Attach(CopyPythonButton, GetButton, PythonCommandAsync, SetStatus);
            _filling = true;
            try
            {
                _catalog = WindCatalog.Load(CatalogFile ?? DefaultCatalogFile());
            }
            catch (Exception)
            {
                _catalog = null;
            }
            if (_catalog == null)
            {
                CheckButton.IsEnabled = false;
                GetButton.IsEnabled = false;
                SetStatus("The list of what this tool offers (" + WindCatalog.FileName + ") could not be read from the "
                    + "add-in's Toolboxes folder, so the tool cannot be used. Installing the add-in again puts it back.");
            }
            else
            {
                BuildChoices();
                MaxGbBox.Text = _catalog.DefaultMaxGb.ToString("0.###", CultureInfo.CurrentCulture);
                MaxRequestsBox.Text = _catalog.DefaultMaxRequests.ToString(CultureInfo.CurrentCulture);
                MaxRequestsBox.ToolTip = "A run that would need more requests than this stops before anything is asked of the "
                    + "provider's server, and says how many it would take. The number is the source's own until you type "
                    + "another: " + _catalog.DefaultMaxRequests.ToString("N0", CultureInfo.CurrentCulture) + " for gridMET's and "
                    + "NOAA's servers, which are asked one request at a time with a short pause after each, and "
                    + _catalog.MostRequests.ToString("N0", CultureInfo.CurrentCulture) + " for NASA POWER's data store, whose "
                    + "objects are fetched four at a time in many small requests. The servers are free services that many "
                    + "people share. The number here cannot be set above "
                    + _catalog.MostRequests.ToString("N0", CultureInfo.CurrentCulture)
                    + ": get more than that in several runs, on different days.";
            }
            FillAreas(null);
            RequestsText.Text = WindPlan.NotCountedYet;
            _filling = false;
            RefreshChoices();
            Loaded += OnLoaded;
            Unloaded += (_, _) => _workCts?.Cancel();
        }

        // The cancellation source is never disposed: one that has done its
        // work is still the one a late click on Cancel, or the closing of
        // the window, reaches for.

        private static string DefaultCatalogFile() =>
            Path.Combine(Path.GetDirectoryName(typeof(WindPanel).Assembly.Location) ?? "", "Toolboxes", WindCatalog.FileName);

        private async void OnLoaded(object sender, RoutedEventArgs e)
        {
            if (_loadedOnce)
            {
                return;
            }
            _loadedOnce = true;
            try
            {
                string first = WindActions.DefaultFirstName();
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
        //  the choices of tab 1, and what tab 2 says of them, from the engine's own list
        // =====================================================================
        private Style Res(string key) => (Style)FindResource(key);

        private static TextBlock Wrapped(string text) => new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap };

        internal static string StepWords(string step)
        {
            switch (step)
            {
                case "Daily": return "Daily: one value for every day, on the source's own day";
                case "3-day": return "3-day: NOAA's own composites of three days of a satellite's passes";
                case "Monthly": return "Monthly: one value for every calendar month";
                default: return step;
            }
        }

        private void BuildChoices()
        {
            foreach (WindSource s in _catalog.Sources)
            {
                var b = new RadioButton
                {
                    GroupName = "windsource",
                    Tag = s.Label,
                    Content = Wrapped(s.Label),
                    Margin = new Thickness(0, _sourceButtons.Count == 0 ? 0 : 4, 0, 0),
                    IsChecked = s.Label == _catalog.DefaultSource,
                    ToolTip = s.Coverage + " Cells: " + s.Cells + " " + s.Kind,
                };
                b.Checked += OnChoiceChanged;
                _sourceButtons.Add(b);
                SourcePanel.Children.Add(b);
            }
            foreach (string step in _catalog.TimeSteps)
            {
                var b = new RadioButton
                {
                    GroupName = "windstep",
                    Tag = step,
                    Content = Wrapped(StepWords(step)),
                    Margin = new Thickness(0, _stepButtons.Count == 0 ? 0 : 4, 0, 0),
                    IsChecked = step == _catalog.DefaultTimeStep,
                };
                b.Checked += OnChoiceChanged;
                var why = new TextBlock { Style = Res("Note"), Margin = new Thickness(20, 2, 0, 0), Visibility = Visibility.Collapsed };
                _stepButtons.Add(b);
                _stepNotes.Add(why);
                StepPanel.Children.Add(b);
                StepPanel.Children.Add(why);
            }
        }

        /// <summary>The chosen source, or null.</summary>
        private WindSource Source => _catalog?.Source(_sourceButtons.FirstOrDefault(b => b.IsChecked == true)?.Tag as string);

        private string TimeStep => _stepButtons.FirstOrDefault(b => b.IsChecked == true)?.Tag as string;

        private void OnChoiceChanged(object sender, RoutedEventArgs e) => RefreshChoices();

        private void OnDatesChanged(object sender, SelectionChangedEventArgs e)
        {
            if (!_filling)
            {
                _datesGivenByUser = true;       // the user's own dates are never moved by this window
                ForgetPlan();
            }
        }

        /// <summary>An edge of the typed rectangle, or a limit, was typed:
        /// what the last look said is no longer about the request.</summary>
        private void OnRequestTextChanged(object sender, TextChangedEventArgs e)
        {
            if (!_filling)
            {
                if (ReferenceEquals(sender, MaxRequestsBox))
                {
                    // a number that was typed stays when the source changes; an emptied box follows the source again
                    _requestsGivenByUser = (MaxRequestsBox.Text ?? "").Trim().Length > 0;
                }
                ForgetPlan();
            }
        }

        /// <summary>True when the user typed the limit on the requests:
        /// it is then never changed by this window.</summary>
        private bool _requestsGivenByUser;

        /// <summary>Puts everything in step with the source and the time
        /// step now chosen.</summary>
        private void RefreshChoices()
        {
            if (_filling || _catalog == null)
            {
                return;
            }
            WindSource s = Source ?? _catalog.Sources[0];
            _filling = true;
            try
            {
                // a time step the source does not have cannot be chosen, and the line under it says why
                for (int i = 0; i < _stepButtons.Count; i++)
                {
                    RadioButton b = _stepButtons[i];
                    string step = b.Tag as string;
                    bool has = s.Has(step);
                    if (!has && b.IsChecked == true)
                    {
                        b.IsChecked = false;
                    }
                    b.IsEnabled = has;
                    _stepNotes[i].Text = has ? "" : s.WhyNot(step);
                    _stepNotes[i].Visibility = has ? Visibility.Collapsed : Visibility.Visible;
                }
                if (TimeStep == null)
                {
                    RadioButton first = _stepButtons.FirstOrDefault(b => (b.Tag as string) == _catalog.DefaultTimeStep && b.IsEnabled)
                        ?? _stepButtons.First(b => b.IsEnabled);
                    first.IsChecked = true;
                }
                if (!_datesGivenByUser)
                {
                    (DateTime first, DateTime last) = SmallRequest(s, Today());
                    FirstDate.SelectedDate = first;
                    LastDate.SelectedDate = last;
                }
                // the limit on the requests is the source's own, unless the user typed one
                if (!_requestsGivenByUser && s.MaxRequests > 0)
                {
                    MaxRequestsBox.Text = s.MaxRequests.ToString(CultureInfo.CurrentCulture);
                }
            }
            finally
            {
                _filling = false;
            }
            string stepNow = TimeStep;

            SourceNote.Inlines.Clear();
            AddFact(SourceNote, "Covers: ", s.Coverage, false);
            AddFact(SourceNote, "Cells: ", s.Cells, true);
            AddFact(SourceNote, "Period: ", s.Period, true);
            SourceNote.Inlines.Add(new LineBreak());
            SourceNote.Inlines.Add(new Run("Tab 2 says what the values of this source are, and what the file holds."));

            DatesNote.Text = DatesWords(s) + (stepNow == "Monthly" ? " By the month, the whole month of each day is taken."
                : stepNow == "3-day" ? " By the 3-day step, the steps are counted in threes from the first day; days left over "
                    + "after the last whole step are in no step." : "");

            FillFacts(s);
            FillVariables(s, stepNow);
            ShowCredit(s);
            ForgetPlan();
        }

        /// <summary>The days a request of a source may name, in one sentence
        /// for the note under the dates.</summary>
        internal static string DatesWords(WindSource s)
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            string first = s.FirstDay.ToString("d MMMM yyyy", c);
            return s.LastDay.HasValue
                ? "The server holds " + s.Name + " from " + first + " to " + s.LastDay.Value.ToString("d MMMM yyyy", c)
                  + ". It is a historic source: no newer values will come."
                : s.Name + " begins on " + first + ".";
        }

        private static void AddFact(TextBlock to, string head, string text, bool newLine)
        {
            if (newLine)
            {
                to.Inlines.Add(new LineBreak());
            }
            to.Inlines.Add(new Run(head) { FontWeight = FontWeights.SemiBold });
            to.Inlines.Add(new Run(text));
        }

        /// <summary>A small request to begin with: one whole month. For a
        /// source that goes on, the month three months back; for a historic
        /// one, the same month a year before the source's last (within the
        /// time the satellite was at work, whatever the server lists after it).</summary>
        internal static (DateTime First, DateTime Last) SmallRequest(WindSource s, DateTime today)
        {
            DateTime month = s.LastDay.HasValue
                ? new DateTime(s.LastDay.Value.Year, s.LastDay.Value.Month, 1).AddMonths(-12)
                : new DateTime(today.Year, today.Month, 1).AddMonths(-3);
            if (month < s.FirstDay)
            {
                month = new DateTime(s.FirstDay.Year, s.FirstDay.Month, 1).AddMonths(1);
            }
            return (month, month.AddMonths(1).AddDays(-1));
        }

        /// <summary>Tab 2: what the engine says of the source, one row for each thing.</summary>
        private void FillFacts(WindSource s)
        {
            SourceHead.Text = s.Label;
            FactsPanel.Children.Clear();
            foreach ((string head, string text) in new[]
            {
                ("Coverage", s.Coverage),
                ("Cells", s.Cells),
                ("Period", s.Period),
                ("What the values are", s.Kind),
                ("Direction", s.Direction),
                ("Steadiness", s.Steadiness),
                ("A day", s.Days),
                ("Requests", s.Asked),
                ("Use of the data", s.Terms),
                ("Credit", s.Citation),
            })
            {
                if (!string.IsNullOrWhiteSpace(text))
                {
                    FactsPanel.Children.Add(Row(head, text, "windfact"));
                }
            }
            LinksLine.Inlines.Clear();
            LinksLine.Visibility = s.Links.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
            if (s.Links.Count > 0)
            {
                LinksLine.Inlines.Add(new Run("Pages of the provider: ") { FontWeight = FontWeights.SemiBold });
                for (int i = 0; i < s.Links.Count; i++)
                {
                    if (i > 0)
                    {
                        LinksLine.Inlines.Add(new Run("; "));
                    }
                    LinksLine.Inlines.Add(Link(s.Links[i]));
                }
            }
        }

        /// <summary>Tab 2: the variables a file of the source and the time step holds.</summary>
        private void FillVariables(WindSource s, string step)
        {
            VariablesHead.Text = "What the file holds: " + s.Name + ", " + (step ?? "").ToLowerInvariant() + " time step";
            VariablesPanel.Children.Clear();
            foreach (WindVariable v in s.Variables(step))
            {
                VariablesPanel.Children.Add(Row(v.Code, v.Label + " (" + UnitWords(v.Units) + "). " + v.Note, "windcode"));
            }
            TimeNote.Text = s.TimeNote(step);
        }

        private static Grid Row(string head, string text, string group)
        {
            var grid = new Grid { Margin = new Thickness(0, 3, 0, 0) };
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto, SharedSizeGroup = group });
            grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var left = new TextBlock { Text = head, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 0, 12, 0) };
            var right = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap };
            Grid.SetColumn(left, 0);
            Grid.SetColumn(right, 1);
            grid.Children.Add(left);
            grid.Children.Add(right);
            return grid;
        }

        private static string UnitWords(string units) =>
            string.IsNullOrWhiteSpace(units) || units.Trim() == "1" ? "a ratio, no units" : "units: " + units.Trim();

        /// <summary>A link to a page of the provider. The addresses are the
        /// engine's own, and are opened only through SafeLink.</summary>
        private Hyperlink Link(WindLink link)
        {
            var h = new Hyperlink(new Run(link.Label)) { ToolTip = "Open " + link.Url + " in your web browser." };
            string url = link.Url;
            h.Click += (_, _) => OpenUrl(url);
            return h;
        }

        /// <summary>The line at the foot of the window: whose data the chosen source's are.</summary>
        private void ShowCredit(WindSource s)
        {
            CreditLine.Inlines.Clear();
            CreditLine.Inlines.Add(new Run("Data from " + s.Provider + (s.Links.Count > 0 ? ". See " : ".")));
            if (s.Links.Count > 0)
            {
                CreditLine.Inlines.Add(Link(s.Links[0]));
            }
        }

        // =====================================================================
        //  the output name
        // =====================================================================
        /// <summary>Puts in the output box the next name of a series (name.nc,
        /// name_2.nc, ...) after the number <paramref name="after"/> that is
        /// not in use. False when there is none: the box is left as it is.</summary>
        private bool SuggestOutput(string first, int after)
        {
            string next = WindOutputNames.NextFree(first, after, File.Exists, out int number);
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
        /// file just written. A name this window gave goes on with its
        /// series; a name the user gave starts a series of its own. A name
        /// the user put in the box while the run was going is left alone.
        /// Returns the new path, or null when the box was not changed.</summary>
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

        // =====================================================================
        //  the study area
        // =====================================================================
        private static AreaChoice TypedChoice() => new AreaChoice
        {
            Kind = WindActions.KindTyped,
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
                FillAreas(await WindActions.ListAreasAsync());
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
            BoxPanel.Visibility = a != null && a.Kind == WindActions.KindTyped ? Visibility.Visible : Visibility.Collapsed;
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

        /// <summary>What is wrong with the dates of a request, or null:
        /// the rules of the tool's own dialog, so that the window says it
        /// before the tool has to.</summary>
        internal static string DatesProblem(WindSource s, string step, DateTime first, DateTime last, DateTime today)
        {
            CultureInfo c = CultureInfo.CurrentCulture;
            if (last < first)
            {
                return "The last day on tab 1 is before the first day.";
            }
            // by the month, any day of the source's first and last month will do
            DateTime lo = step == "Monthly" ? new DateTime(s.FirstDay.Year, s.FirstDay.Month, 1) : s.FirstDay;
            if (first < lo)
            {
                return s.Name + " begins on " + s.FirstDay.ToString("d MMMM yyyy", c) + ". Give a first day on tab 1 that is "
                    + "no earlier.";
            }
            if (s.LastDay.HasValue)
            {
                DateTime end = s.LastDay.Value;
                DateTime hi = step == "Monthly" ? new DateTime(end.Year, end.Month, 1).AddMonths(1).AddDays(-1) : end;
                if (last > hi)
                {
                    return s.Name + " ends on " + end.ToString("d MMMM yyyy", c) + ": it is a historic source, and no newer "
                        + "values will come. Give a last day on tab 1 that is no later.";
                }
            }
            else if (last > today)
            {
                return "The last day on tab 1 is after today.";
            }
            if (step == "3-day" && (last - first).Days + 1 < 3)
            {
                return "A 3-day time step needs at least three days: give a last day on tab 1 at least two days after the "
                    + "first.";
            }
            return null;
        }

        /// <summary>The request the tabs describe, or null with what is
        /// missing in <paramref name="problem"/> and the tab it is on in
        /// <paramref name="tab"/>.</summary>
        private WindActions.Request BuildRequest(bool planOnly, out string problem, out int tab)
        {
            problem = null;
            tab = 0;
            if (_catalog == null)
            {
                problem = "The list of what this tool offers could not be read.";
                return null;
            }
            WindSource s = Source;
            string step = TimeStep;
            if (s == null || step == null || !s.Has(step))
            {
                problem = "Choose a source and a time step on tab 1.";
                return null;
            }
            var r = new WindActions.Request { PlanOnly = planOnly, Source = s.Label, TimeStep = step };
            var area = AreaBox.SelectedItem as AreaChoice;
            if (area == null)
            {
                problem = "Choose a study area on tab 1.";
                return null;
            }
            if (area.Kind == WindActions.KindTyped)
            {
                if (!Number(WestBox.Text, out double w) || !Number(SouthBox.Text, out double so)
                    || !Number(EastBox.Text, out double e) || !Number(NorthBox.Text, out double n))
                {
                    problem = "Type the four edges of the rectangle on tab 1, in decimal degrees: west, south, east and north.";
                    return null;
                }
                problem = Era5.Era5Panel.RectangleProblem(w, so, e, n);
                if (problem != null)
                {
                    return null;
                }
                r.Box = (w, so, e, n);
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
            problem = DatesProblem(s, step, r.First, r.Last, Today());
            if (problem != null)
            {
                return null;
            }

            tab = GetTab;
            if (!Number(MaxGbBox.Text, out double gb) || gb <= 0)
            {
                LimitsBox.IsExpanded = true;
                problem = "Under Limits on tab 3, the largest output file allowed must be a number above 0.";
                return null;
            }
            if (!int.TryParse((MaxRequestsBox.Text ?? "").Trim(), NumberStyles.Integer, CultureInfo.CurrentCulture, out int most)
                || most < 1 || most > _catalog.MostRequests)
            {
                LimitsBox.IsExpanded = true;
                problem = "Under Limits on tab 3, the most requests of one run must be a whole number from 1 to "
                    + _catalog.MostRequests.ToString("N0", CultureInfo.CurrentCulture) + ". The servers are free services that "
                    + "many people share: get more than that in several runs, on different days.";
                return null;
            }
            r.MaxGb = gb;
            r.MaxRequests = most;
            if (!planOnly)
            {
                string path = (OutputBox.Text ?? "").Trim().Trim('"');
                if (path.Length == 0)
                {
                    problem = "Give the output netCDF file on tab 3.";
                    return null;
                }
                string why = Era5.Era5Panel.OutputProblem(ref path);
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

        // =====================================================================
        //  checking a request, and getting the data
        // =====================================================================
        /// <summary>The choices changed: what the last look said is no longer about them.</summary>
        private void ForgetPlan()
        {
            if (PlanText == null || RequestsText == null)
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
            RequestsText.Text = WindPlan.NotCountedYet;
        }

        /// <summary>Shows what a look said: the number of requests beside the buttons, and the rest under it
        /// (with what the look warned of, where its report is not shown).</summary>
        private void ShowPlan(WindPlan plan, IEnumerable<string> warnings = null)
        {
            _plan = plan;
            _planShownAt = DateTime.UtcNow;
            RequestsText.Text = plan.RequestLine();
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
            if (!(sender is TabControl tabs) || !ReferenceEquals(e.OriginalSource, tabs) || tabs.SelectedIndex != GetTab)
            {
                return;
            }
            // What the active map shows, and the features and the selection of a layer, change without a word to
            // this window: so the look at such a study area is made again when the tab is opened, though not
            // within some seconds of the last one.
            var area = AreaBox.SelectedItem as AreaChoice;
            if (!_busy && _plan != null && area != null && area.Kind != WindActions.KindTyped
                && (DateTime.UtcNow - _planShownAt).TotalSeconds > 15)
            {
                ForgetPlan();
            }
            await LookQuietlyAsync();
        }

        /// <summary>Counts the requests of the run the tabs now describe, without a click. It is the look of
        /// Check the request, made quietly: the report of an earlier run stays as it is, nothing is asked of
        /// the user, and a request that is not complete yet is only named beside the buttons. Nothing is asked
        /// of any server, nothing is downloaded and no file is written. Nothing is done while the last look
        /// still holds.</summary>
        internal async Task LookQuietlyAsync()
        {
            if (_busy || _filling || _plan != null || _catalog == null || RequestsText == null)
            {
                return;
            }
            bool limitsWereOpen = LimitsBox.IsExpanded;
            WindActions.Request r = BuildRequest(true, out string problem, out int _);
            if (r == null)
            {
                LimitsBox.IsExpanded = limitsWereOpen;          // nothing on the tab moves by itself
                RequestsText.Text = WindPlan.NotCountedBecause(problem);
                return;
            }
            double wasValue = Progress.Value;
            string wasText = ProgressText.Text;
            var cts = _workCts = new CancellationTokenSource();
            WindActions.LookResult look;
            _looking = true;
            SetBusy(true);
            RequestsText.Text = WindPlan.BeingCounted;
            PlanText.Visibility = Visibility.Collapsed;
            try
            {
                if (LookStandIn != null)
                {
                    (string summary, string[] warnings, string[] errors) = await LookStandIn(r.Words());
                    look = WindActions.LookResult.From(summary, warnings, errors, false);
                }
                else
                {
                    look = await WindActions.LookAsync(r, cts.Token);
                }
            }
            catch (OperationCanceledException)
            {
                look = new WindActions.LookResult { Cancelled = true };
            }
            catch (Exception ex)
            {
                look = new WindActions.LookResult { Problem = ex.Message };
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
                RequestsText.Text = look.Cancelled ? WindPlan.NotCountedYet : WindPlan.NotCountedBecause(look.Problem);
            }
            _looking = false;
            SetBusy(false);
        }

        /// <summary>Asked before the window closes in the middle of a run.</summary>
        internal const string CloseQuestion = "A run is going. Closing this window stops it: no file is written, and nothing "
            + "more is asked of the provider's server.\n\nStop the run and close?";

        /// <summary>A question with Yes and No; No where nobody can be asked.</summary>
        private static bool Ask(string question)
        {
            try
            {
                return WindActions.Confirm(question);
            }
            catch (Exception)
            {
                return false;
            }
        }

        private void Refuse(string problem, int tab)
        {
            Tabs.SelectedIndex = tab;
            Say(problem);
        }

        /// <summary>A look at what the request would ask of the provider.
        /// Nothing is asked of any server, nothing is downloaded and no
        /// file is written.</summary>
        private async void OnCheck(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            WindActions.Request r = BuildRequest(true, out string problem, out int tab);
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
        /// data. Nothing is run and nothing is asked of any server.</summary>
        private async Task<string> PythonCommandAsync()
        {
            if (_busy)
            {
                return null;
            }
            WindActions.Request r = BuildRequest(false, out string problem, out int tab);
            if (r == null)
            {
                Refuse(problem, tab);
                return null;
            }
            return await WindActions.PythonAsync(r);
        }

        private async void OnGet(object sender, RoutedEventArgs e)
        {
            if (_busy)
            {
                return;
            }
            WindActions.Request r = BuildRequest(false, out string problem, out int tab);
            if (r == null)
            {
                Refuse(problem, tab);
                return;
            }
            SetStatus(null);
            SetBusy(true);
            try
            {
                // The request itself, before anything is asked for: what it takes, and how many requests it
                // makes of the provider's server. A request that would be refused stops here.
                WindPlan plan = await RunToolAsync(r.AsLook());
                if (plan == null)
                {
                    return;                         // refused or cancelled: the report says why
                }
                if (plan.AsksFirst(_catalog.AskAboveRequests) && !Ask(plan.ManyQuestion()))
                {
                    Step(0, "");
                    SetStatus("Nothing was started. " + (plan.Fewer.Length > 0 ? plan.Fewer
                        : "A shorter span of dates, the monthly time step or a smaller study area would take fewer requests."));
                    return;
                }
                string question = Era5.Era5Panel.ReplaceQuestion(r.OutputPath, null);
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
                Say("Nothing was started: " + ex.Message);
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
        private async Task<WindPlan> RunToolAsync(WindActions.Request r)
        {
            SetStatus(null);
            Tabs.SelectedIndex = GetTab;
            var cts = _workCts = new CancellationTokenSource();
            LogBox.Document.Blocks.Clear();
            PlanText.Visibility = Visibility.Collapsed;
            try
            {
                Step(1, r.PlanOnly ? "Checking the request..." : "Starting the geoprocessing tool...");
                _toolMessages = 0;
                _toolSaidCancelled = false;
                var result = await WindActions.RunToolAsync(r,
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
                        OnToolMessage(m.Text ?? "", WindActions.Severity(m));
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
                WindPlan plan = WindPlan.Parse(WindActions.SummaryOf(result)) ?? new WindPlan();
                if (r.PlanOnly)
                {
                    ShowPlan(plan);
                    Step(100, "Checked. Nothing was asked of any server, and no file was written.");
                }
                else
                {
                    Log("This run is recorded in the Geoprocessing History (Analysis tab, History). Right-click its entry there "
                        + "and choose Copy Python Command to repeat the same request from a script. ArcGIS Pro does not record "
                        + "where the toolbox is for a run started from a window, so the first line of the copied command names "
                        + "the wrong toolbox. Replace that line with this one:");
                    Log("    arcpy.ImportToolbox(r\"" + WindActions.ToolboxPath + "\")");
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
                WindActions.Info(message);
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

        private void OnHelp(object sender, RoutedEventArgs e)
        {
            try
            {
                WindActions.Help();
            }
            catch (Exception)
            {
            }
        }

        private void OnBrowse(object sender, RoutedEventArgs e)
        {
            try
            {
                string picked = WindActions.BrowseOutput(OutputBox.Text);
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
