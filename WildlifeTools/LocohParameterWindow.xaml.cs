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
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using ArcGIS.Core.Geometry;
using ArcGIS.Desktop.Framework.Threading.Tasks;
using ArcGIS.Desktop.Layouts;
using ArcGIS.Desktop.Mapping;
using WildlifeTools.PolarPlots;
using MessageBox = ArcGIS.Desktop.Framework.Dialogs.MessageBox;

namespace WildlifeTools
{
    /// <summary>
    /// LoCoH Parameter Explorer: the Getz et al. (2007) leveling-off
    /// analysis as an interactive window. Sweep k, a or r across a sequence
    /// of values for a point layer (selection honored) and chart the areas
    /// of the 50 / 75 / 95 percent cumulative isopleths against the
    /// parameter, with the published starting heuristic marked -- the
    /// parameter-selection procedure of the LoCoH literature, ready to run
    /// before committing to the LoCoH geoprocessing tools.
    /// </summary>
    public partial class LocohParameterWindow
        : ArcGIS.Desktop.Framework.Controls.ProWindow
    {
        private sealed class LayerItem
        {
            public FeatureLayer Layer;
            public override string ToString() => Layer?.Name ?? "";
        }

        /// <summary>A field the individuals can be told apart by; the first
        /// item of the list has no name and stands for "no field".</summary>
        private sealed class FieldItem
        {
            public string Name;         // null = all the points are one animal
            public override string ToString() => Name ?? NoField;
        }

        /// <summary>One swept individual in the picker.</summary>
        private sealed class IndividualItem
        {
            public LocohSweepResult Result;
            public override string ToString() =>
                Result.Individual + "  (" + Result.N.ToString("N0",
                    CultureInfo.CurrentCulture) + " points)";
        }

        // short enough to be read whole in the box; the hover help says the rest
        internal const string NoField = "(none: one animal)";
        internal static readonly string[] ChartKinds =
        {
            "This individual: 50%, 75% and 95%",
            "All individuals: the 50% isopleth",
            "All individuals: the 75% isopleth",
            "All individuals: the 95% isopleth",
        };

        // the sweep on the chart: of the whole layer, or of the individual
        // picked in the list
        private LocohSweepResult _result;
        // a run made with an Individual ID field, and its individuals as
        // they are finished (this list belongs to the window's thread; the
        // engine fills its own on the MCT); null and empty for a run of the
        // whole layer
        private LocohSweepSet _set;
        private readonly System.Collections.Generic.List<LocohSweepResult>
            _individuals = new System.Collections.Generic.List<LocohSweepResult>();
        private string _wantField;      // the ID field chosen, kept across a refresh of the layers
        private bool _fillingFields;
        private PolarPlotModel _model;
        private CancellationTokenSource _cts;
        private bool _closedDown;
        private double _chartWIn = 8.5, _chartHIn = 5.2;
        private ArcGIS.Core.Events.SubscriptionToken _appClosingToken;
        private ArcGIS.Core.Events.SubscriptionToken _selectionToken;
        // "Use the selected points only": the user's own choice, remembered
        // while the layer has no selection and the box is greyed out
        private bool _wantSelected = true;
        private bool _settingCheck;

        public LocohParameterWindow()
        {
            InitializeComponent();
            WindowFit.Apply(this);     // never larger than the screen
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            foreach (string kind in ChartKinds) cboChart.Items.Add(kind);
            cboChart.SelectedIndex = 0;
            _fillingFields = true;
            cboIdField.Items.Add(new FieldItem());
            cboIdField.SelectedIndex = 0;
            _fillingFields = false;
            Loaded += (_, __) =>
            {
                OnRefreshLayers(null, null);
                // when Pro closes with this window open, stop the sweep and
                // close immediately (standing shutdown rule)
                if (_appClosingToken == null)
                    _appClosingToken = ArcGIS.Desktop.Framework.Events
                        .ApplicationClosingEvent.Subscribe(args =>
                        {
                            _closedDown = true;
                            try { _cts?.Cancel(); } catch { }
                            try { Close(); } catch { }
                            return Task.CompletedTask;
                        });
                // the count in the check box follows the selection in the map
                if (_selectionToken == null)
                    _selectionToken = ArcGIS.Desktop.Mapping.Events
                        .MapSelectionChangedEvent.Subscribe(args =>
                        {
                            if (_closedDown) return;
                            Dispatcher.BeginInvoke(
                                new Action(RefreshSelectionNote));
                        });
            };
            Closed += (_, __) =>
            {
                _closedDown = true;
                try { _cts?.Cancel(); } catch { }
                if (_selectionToken != null)
                {
                    try
                    {
                        ArcGIS.Desktop.Mapping.Events
                            .MapSelectionChangedEvent
                            .Unsubscribe(_selectionToken);
                    }
                    catch { }
                    _selectionToken = null;
                }
                if (_appClosingToken != null)
                {
                    try
                    {
                        ArcGIS.Desktop.Framework.Events
                            .ApplicationClosingEvent
                            .Unsubscribe(_appClosingToken);
                    }
                    catch { }
                    _appClosingToken = null;
                }
            };
        }

        // =================================================================
        // layer list
        // =================================================================
        private void OnRefreshLayers(object sender, RoutedEventArgs e)
        {
            var keep = (cboLayer.SelectedItem as LayerItem)?.Layer;
            cboLayer.Items.Clear();
            var map = MapView.Active?.Map;
            if (map == null)
            {
                txtStatus.Text = "No active map.";
                RefreshSelectionNote();
                return;
            }
            foreach (var lyr in map.GetLayersAsFlattenedList()
                .OfType<FeatureLayer>()
                .Where(l => l.ShapeType ==
                    ArcGIS.Core.CIM.esriGeometryType.esriGeometryPoint ||
                    l.ShapeType ==
                    ArcGIS.Core.CIM.esriGeometryType.esriGeometryMultipoint))
            {
                var item = new LayerItem { Layer = lyr };
                cboLayer.Items.Add(item);
                if (lyr == keep) cboLayer.SelectedItem = item;
            }
            if (cboLayer.SelectedIndex < 0 && cboLayer.Items.Count > 0)
                cboLayer.SelectedIndex = 0;
            RefreshSelectionNote();
        }

        // =================================================================
        // the selected points, or all of them
        // =================================================================
        private void OnLayerPicked(object sender,
            System.Windows.Controls.SelectionChangedEventArgs e)
        {
            RefreshSelectionNote();
            RefreshFields();
        }

        // =================================================================
        // the Individual ID field
        // =================================================================
        /// <summary>Fills the list of fields that can name individuals:
        /// whole numbers, decimal numbers and text, as in the LoCoH
        /// geoprocessing tools. The field chosen before is chosen again
        /// when the layer still has it.</summary>
        private async void RefreshFields()
        {
            var lyr = (cboLayer.SelectedItem as LayerItem)?.Layer;
            var names = new System.Collections.Generic.List<string>();
            if (lyr != null)
            {
                try
                {
                    names = await QueuedTask.Run(() => lyr.GetFieldDescriptions()
                        .Where(f =>
                            f.Type == ArcGIS.Core.Data.FieldType.SmallInteger ||
                            f.Type == ArcGIS.Core.Data.FieldType.Integer ||
                            f.Type == ArcGIS.Core.Data.FieldType.BigInteger ||
                            f.Type == ArcGIS.Core.Data.FieldType.Single ||
                            f.Type == ArcGIS.Core.Data.FieldType.Double ||
                            f.Type == ArcGIS.Core.Data.FieldType.String)
                        .Select(f => f.Name).ToList());
                }
                catch { names.Clear(); }
            }
            if (_closedDown) return;
            if (!ReferenceEquals(lyr,
                    (cboLayer.SelectedItem as LayerItem)?.Layer)) return;
            _fillingFields = true;
            try
            {
                cboIdField.Items.Clear();
                cboIdField.Items.Add(new FieldItem());
                cboIdField.SelectedIndex = 0;
                foreach (string name in names)
                {
                    var item = new FieldItem { Name = name };
                    cboIdField.Items.Add(item);
                    if (string.Equals(name, _wantField,
                            StringComparison.OrdinalIgnoreCase))
                        cboIdField.SelectedItem = item;
                }
            }
            finally { _fillingFields = false; }
        }

        private void OnIdFieldPicked(object sender,
            System.Windows.Controls.SelectionChangedEventArgs e)
        {
            // only the user's own pick is remembered, not the refilling
            if (!_fillingFields)
                _wantField = (cboIdField.SelectedItem as FieldItem)?.Name;
        }

        // =================================================================
        // the individuals of a run, and which of them is on the chart
        // =================================================================
        /// <summary>A run for each individual begins: the list is emptied
        /// and its controls shown.</summary>
        internal void BeginIndividuals(LocohSweepSet set)
        {
            _set = set;
            _individuals.Clear();
            cboIndividual.Items.Clear();
            pnlIndividuals.Visibility = Visibility.Visible;
            _result = null;
        }

        /// <summary>A run of the whole layer begins: no individuals.</summary>
        internal void NoIndividuals()
        {
            _set = null;
            _individuals.Clear();
            cboIndividual.Items.Clear();
            pnlIndividuals.Visibility = Visibility.Collapsed;
        }

        /// <summary>An individual is finished: it joins the list, and the
        /// first one goes on the chart at once. The overview of all the
        /// individuals gains its line.</summary>
        internal void AddIndividual(LocohSweepResult r)
        {
            if (_closedDown || r == null) return;
            _individuals.Add(r);
            cboIndividual.Items.Add(new IndividualItem { Result = r });
            if (cboIndividual.SelectedIndex < 0)
                cboIndividual.SelectedIndex = 0;        // shows it
            else if (OverviewLevel() > 0)
                RebuildChart();
        }

        private void OnIndividualPicked(object sender,
            System.Windows.Controls.SelectionChangedEventArgs e)
        {
            if (cboIndividual.SelectedItem is IndividualItem item)
            {
                _result = item.Result;
                RebuildChart();
            }
        }

        private void OnPrevIndividual(object sender, RoutedEventArgs e)
            => StepIndividual(-1);

        private void OnNextIndividual(object sender, RoutedEventArgs e)
            => StepIndividual(1);

        /// <summary>The individual before or after the one shown; from the
        /// last it goes on to the first, and back.</summary>
        internal void StepIndividual(int by)
        {
            int n = cboIndividual.Items.Count;
            if (n == 0) return;
            int i = cboIndividual.SelectedIndex < 0 ? 0
                : ((cboIndividual.SelectedIndex + by) % n + n) % n;
            cboIndividual.SelectedIndex = i;
        }

        private void OnChartKindPicked(object sender,
            System.Windows.Controls.SelectionChangedEventArgs e)
            => RebuildChart();

        /// <summary>0 for the chart of one individual; 50, 75 or 95 for the
        /// overview of all the individuals at that isopleth.</summary>
        private int OverviewLevel()
        {
            if (_individuals.Count == 0) return 0;
            switch (cboChart.SelectedIndex)
            {
                case 1: return 50;
                case 2: return 75;
                case 3: return 95;
                default: return 0;
            }
        }

        private void OnSelectedOnlyChanged(object sender, RoutedEventArgs e)
        {
            // only a click of the user's is a choice; the code's own
            // setting of the box (no selection in the layer) is not
            if (!_settingCheck)
                _wantSelected = chkSelected.IsChecked == true;
        }

        /// <summary>The caption of the check box: how many of the layer's
        /// points are selected. See <see cref="SelectionCaption"/>.</summary>
        private async void RefreshSelectionNote()
        {
            var lyr = (cboLayer.SelectedItem as LayerItem)?.Layer;
            long selected = 0;
            if (lyr != null)
            {
                try
                {
                    selected = await QueuedTask.Run(
                        () => (long)lyr.SelectionCount);
                }
                catch { selected = 0; }
            }
            if (_closedDown) return;
            // another layer was picked while the count was being read
            if (!ReferenceEquals(lyr,
                    (cboLayer.SelectedItem as LayerItem)?.Layer)) return;
            _settingCheck = true;
            try
            {
                chkSelected.Content = SelectionCaption(selected);
                chkSelected.IsChecked = selected > 0 && _wantSelected;
                chkSelected.IsEnabled = selected > 0 && btnRun.IsEnabled;
            }
            finally { _settingCheck = false; }
        }

        /// <summary>What the check box says for a layer with this many
        /// selected points.</summary>
        internal static string SelectionCaption(long selected)
            => selected <= 0
                ? "Use the selected points only (no points are selected " +
                  "in this layer, so all of them are used)"
                : "Use the selected points only (" +
                  selected.ToString("N0", CultureInfo.CurrentCulture) +
                  (selected == 1 ? " point is" : " points are") +
                  " selected in this layer)";

        // =================================================================
        // the sweep
        // =================================================================
        private async void OnRun(object sender, RoutedEventArgs e)
        {
            var lyr = (cboLayer.SelectedItem as LayerItem)?.Layer;
            if (lyr == null)
            {
                MessageBox.Show("Pick a point feature layer first.", Title);
                return;
            }
            string method = radA.IsChecked == true ? "a"
                : radR.IsChecked == true ? "r" : "k";
            if (!int.TryParse(txtSteps.Text.Trim(), out int steps))
                steps = 12;
            steps = Math.Max(4, Math.Min(steps, 40));
            txtSteps.Text = steps.ToString(CultureInfo.InvariantCulture);
            // the selected points only, unless the user unchecked the box
            bool selectedOnly = chkSelected.IsChecked == true ||
                                !chkSelected.IsEnabled && _wantSelected;
            // with an Individual ID field: one sweep for each individual
            string idField = (cboIdField.SelectedItem as FieldItem)?.Name;
            // points at the same location: offset as the LoCoH tools offset
            // them, or (0) swept as they are recorded
            double offsetMeters = 0;
            if (chkOffset.IsChecked == true)
            {
                string typed = txtOffset.Text.Trim();
                if (!(double.TryParse(typed, NumberStyles.Float, CultureInfo.CurrentCulture, out offsetMeters)
                      || double.TryParse(typed, NumberStyles.Float, CultureInfo.InvariantCulture, out offsetMeters))
                    || !(offsetMeters > 0) || double.IsInfinity(offsetMeters))
                {
                    MessageBox.Show("Enter the greatest offset distance in meters: a number above zero.", Title);
                    return;
                }
            }

            _cts = new CancellationTokenSource();
            var ct = _cts.Token;
            SetRunning(true);
            txtStatus.Text = "Reading points...";
            Action<int, int, string> progress = (done, total, label) =>
            {
                if (_closedDown) return;
                Dispatcher.BeginInvoke(new Action(() =>
                {
                    prgRun.Maximum = total;
                    prgRun.Value = Math.Min(done, total);
                    txtStatus.Text = label;
                }));
            };
            LocohSweepSet set = null;
            try
            {
                if (idField == null)
                {
                    var result = await QueuedTask.Run(() =>
                        LocohSweepEngine.Run(lyr, method, steps, progress,
                                             ct, selectedOnly, offsetMeters));
                    if (_closedDown) return;
                    NoIndividuals();
                    _result = result;
                    RebuildChart();
                    txtStatus.Text = "Swept " + result.Steps.Count +
                        " values of " + result.Method + " over " +
                        result.PointsPhrase + "." +
                        (result.OffsetSentence.Length > 0 ? "  " + result.OffsetSentence : "") +
                        (result.Note.Length > 0 ? "  " + result.Note : "");
                }
                else
                {
                    set = new LocohSweepSet();
                    BeginIndividuals(set);
                    var mine = set;
                    await QueuedTask.Run(() =>
                        LocohSweepEngine.RunByIndividual(lyr, method, steps,
                            idField, mine, progress, ct, selectedOnly,
                            // each individual joins the list the moment it
                            // is finished, while the rest are swept
                            r => Dispatcher.BeginInvoke(new Action(() =>
                            {
                                if (ReferenceEquals(_set, mine))
                                    AddIndividual(r);
                            })),
                            offsetMeters));
                    if (_closedDown) return;
                    // the last individuals may still be on their way here
                    await Dispatcher.InvokeAsync(() => { },
                        System.Windows.Threading.DispatcherPriority
                            .ApplicationIdle);
                    txtStatus.Text = set.Summary(_individuals, false);
                }
            }
            catch (OperationCanceledException)
            {
                if (set != null && !_closedDown)
                {
                    // the individuals finished before the cancel are kept
                    await Dispatcher.InvokeAsync(() => { },
                        System.Windows.Threading.DispatcherPriority
                            .ApplicationIdle);
                    txtStatus.Text = set.Summary(_individuals, true);
                }
                else txtStatus.Text = "Sweep canceled.";
            }
            catch (Exception ex)
            {
                // a run for each individual that swept no one leaves no list
                if (set != null && !_closedDown && _individuals.Count == 0)
                    NoIndividuals();
                txtStatus.Text = "Sweep failed: " + ex.Message;
                MessageBox.Show(ex.Message, Title);
            }
            finally
            {
                if (!_closedDown) SetRunning(false);
                _cts.Dispose();
                _cts = null;
            }
        }

        private void OnCancel(object sender, RoutedEventArgs e)
        {
            try { _cts?.Cancel(); } catch { }
        }

        private void SetRunning(bool running)
        {
            btnRun.IsEnabled = !running;
            btnCancel.Visibility = running ? Visibility.Visible
                                           : Visibility.Collapsed;
            prgRun.Visibility = running ? Visibility.Visible
                                        : Visibility.Collapsed;
            if (running) { prgRun.Value = 0; }
            cboLayer.IsEnabled = !running;
            radK.IsEnabled = radA.IsEnabled = radR.IsEnabled = !running;
            txtSteps.IsEnabled = !running;
            // the field cannot change under a run; the list of individuals
            // and the kind of chart stay live, to look at those finished
            cboIdField.IsEnabled = !running;
            chkOffset.IsEnabled = txtOffset.IsEnabled = !running;
            if (running) chkSelected.IsEnabled = false;
            else RefreshSelectionNote();   // enabled again if points are selected
        }

        // =================================================================
        // chart
        // =================================================================
        private void RebuildChart()
        {
            if (_closedDown) return;
            int level = OverviewLevel();
            if (level > 0)
                // all the individuals, one isopleth, the picked one heavy
                _model = LocohSweepChart.BuildOverview(_individuals, level,
                    _result?.Individual, _chartWIn, _chartHIn, MeasureInches);
            else if (_result != null)
                _model = LocohSweepChart.Build(_result, _chartWIn, _chartHIn,
                                               MeasureInches);
            else return;
            var dg = PolarPlotWpf.Render(_model);
            dg.Freeze();
            imgChart.Source = new DrawingImage(dg);
            txtChartHint.Visibility = Visibility.Collapsed;
            btnSaveGraph.IsEnabled = btnExportCsv.IsEnabled =
                btnAddToLayout.IsEnabled = true;
        }

        private void OnChartSized(object sender, SizeChangedEventArgs e)
        {
            double win = Math.Max(e.NewSize.Width, 200) / 96.0;
            double hin = Math.Max(e.NewSize.Height, 150) / 96.0;
            win = Math.Min(Math.Max(win, 3.0), 14.0);
            hin = Math.Min(Math.Max(hin, 2.4), 10.0);
            if (Math.Abs(win - _chartWIn) < 0.06 &&
                Math.Abs(hin - _chartHIn) < 0.06) return;
            _chartWIn = win;
            _chartHIn = hin;
            RebuildChart();
        }

        private double MeasureInches(string text, double sizePt, string family)
        {
            try
            {
                var tf = new Typeface(
                    new FontFamily(string.IsNullOrEmpty(family)
                        ? "Segoe UI" : family),
                    FontStyles.Normal, FontWeights.Normal,
                    FontStretches.Normal);
                var ft = new FormattedText(text ?? "",
                    CultureInfo.InvariantCulture, FlowDirection.LeftToRight,
                    tf, sizePt * 96.0 / 72.0, Brushes.Black,
                    VisualTreeHelper.GetDpi(this).PixelsPerDip);
                return ft.WidthIncludingTrailingWhitespace / 96.0;
            }
            catch
            {
                return 0.075 * (text?.Length ?? 0) * sizePt / 9.0;
            }
        }

        // =================================================================
        // exports
        // =================================================================
        private void OnSaveGraph(object sender, RoutedEventArgs e)
        {
            if (_model == null) return;
            var dlg = new Microsoft.Win32.SaveFileDialog
            {
                Title = "Save the sweep chart",
                Filter = "PNG image (*.png)|*.png|SVG vector (*.svg)|*.svg",
                FileName = SafeName() + "_locoh_sweep.png",
                InitialDirectory = ImageSaveFolder.Initial(),
                DefaultExt = ".png",
                AddExtension = true,
            };
            if (dlg.ShowDialog() != true) return;
            if (string.IsNullOrEmpty(Path.GetExtension(dlg.FileName)))
                dlg.FileName += ".png";   // typed without an extension
            ImageSaveFolder.Remember(dlg.FileName);
            try
            {
                if (Path.GetExtension(dlg.FileName)
                        .Equals(".svg", StringComparison.OrdinalIgnoreCase))
                {
                    File.WriteAllText(dlg.FileName,
                        PolarPlotSvg.Render(_model));
                }
                else
                {
                    const double scale = 300.0 / 96.0;   // 300 dpi
                    var dg = PolarPlotWpf.Render(_model);
                    int pxW = (int)Math.Ceiling(
                        _model.HalfWidthIn * 2 * 96 * scale);
                    int pxH = (int)Math.Ceiling(
                        _model.HalfHeightIn * 2 * 96 * scale);
                    var dv = new DrawingVisual();
                    using (var dc = dv.RenderOpen())
                    {
                        dc.DrawRectangle(Brushes.White, null,
                            new Rect(0, 0, pxW, pxH));
                        dc.PushTransform(new ScaleTransform(scale, scale));
                        dc.DrawDrawing(dg);
                        dc.Pop();
                    }
                    var rtb = new RenderTargetBitmap(pxW, pxH, 96, 96,
                        PixelFormats.Pbgra32);
                    rtb.Render(dv);
                    var enc = new PngBitmapEncoder();
                    enc.Frames.Add(BitmapFrame.Create(rtb));
                    using (var fs = File.Create(dlg.FileName)) enc.Save(fs);
                }
                txtStatus.Text = "Graph saved: " + dlg.FileName;
            }
            catch (Exception ex)
            {
                txtStatus.Text = "Graph save failed: " + ex.Message;
                MessageBox.Show(ex.Message, Title);
            }
        }

        private void OnExportCsv(object sender, RoutedEventArgs e)
        {
            if (_result == null) return;
            var dlg = new Microsoft.Win32.SaveFileDialog
            {
                Title = "Export the sweep table",
                Filter = "CSV file (*.csv)|*.csv",
                FileName = SafeName(table: true) + "_locoh_sweep.csv",
                DefaultExt = ".csv",
                AddExtension = true,
            };
            if (dlg.ShowDialog() != true) return;
            if (string.IsNullOrEmpty(Path.GetExtension(dlg.FileName)))
                dlg.FileName += ".csv";   // typed without an extension
            try
            {
                // a run for each individual: every individual's rows in one
                // table; a run of the whole layer: its one table, as before
                File.WriteAllText(dlg.FileName,
                    _set != null && _individuals.Count > 0
                        ? LocohSweepCsv.ForSet(_set, _individuals)
                        : LocohSweepCsv.ForOne(_result));
                txtStatus.Text = "Table saved: " + dlg.FileName;
            }
            catch (Exception ex)
            {
                txtStatus.Text = "CSV export failed: " + ex.Message;
                MessageBox.Show(ex.Message, Title);
            }
        }

        private async void OnAddToLayout(object sender, RoutedEventArgs e)
        {
            if (_model == null) return;
            try
            {
                string where = await LayoutPlacement.AddChart(this, _model,
                    "LoCoH Parameter Sweep");
                if (where != null) txtStatus.Text = "✓ " + where;
            }
            catch (Exception ex)
            { MessageBox.Show(ex.Message, Title); }
        }

        private void OnHelp(object sender, RoutedEventArgs e)
            => WebHelp.Open("home-range/locoh-parameter-explorer.html");

        /// <summary>The start of a file name for what is being saved: the
        /// layer, and for a run made for each individual either the
        /// individual on the chart or "all_individuals".</summary>
        private string SafeName(bool table = false)
        {
            var name = _result?.LayerName ?? "points";
            if (_set != null && _individuals.Count > 0)
            {
                int level = OverviewLevel();
                name += table ? "_all_individuals"
                    : level > 0 ? "_all_individuals_" + level
                    : "_" + (_result?.Individual ?? "");
            }
            foreach (var c in Path.GetInvalidFileNameChars())
                name = name.Replace(c, '_');
            return name.Replace(' ', '_');
        }

        private void OnClose(object sender, RoutedEventArgs e) => Close();
    }
}
