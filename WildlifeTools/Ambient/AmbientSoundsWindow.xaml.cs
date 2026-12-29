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
using System.IO;
using System.Linq;
using System.Windows;
using System.Windows.Controls;

namespace WildlifeTools.Ambient
{
    /// <summary>
    /// The Ambient Sounds window ("Take a Break" group). Jeff Jenness, 28
    /// December 2026: "This should offer a nice window, using Parchment skin
    /// again, listing all the current sound files in the user's permanent
    /// folder location, and letting them pick which ones to play, how often,
    /// and with random gap settings if they don't want it run in a
    /// continuous loop.  This is the place where the user can download their
    /// own sound files if they want. ... Then they can pick it from the list
    /// provided by this tool, say how often they want to hear it, and hit
    /// go.  We can give them an example setup by letting them load up the
    /// current arrangment that creates the "Nature Sounds" from the Ripples
    /// tool."
    ///
    /// The list is the sound files of the user's folder (SoundFolder), read
    /// again each time the window comes to the front, so that a file put
    /// into the folder is there when the user comes back from it. What is
    /// chosen for each file is kept from one use to the next (SoundSetup).
    /// The window always opens silent, and the sounds stop when it is
    /// closed; they go on while it is minimized.
    ///
    /// Nothing in the map or the project is read or changed.
    /// </summary>
    public partial class AmbientSoundsWindow : ArcGIS.Desktop.Framework.Controls.ProWindow
    {
        /// <summary>The tool's page on the help site.</summary>
        internal const string HelpPage = "take-a-break/ambient-sounds.html";

        private const string UsualNote = "Check the sounds you want to hear, say how each one plays, and press Play.";
        private const string Caption = "Ambient Sounds";

        private readonly SoundSetup _setup;
        private readonly SetupPlayer _player;
        private readonly ObservableCollection<SoundRow> _rows = new ObservableCollection<SoundRow>();
        private bool _setting;          // the window itself is moving a control
        private bool _closed;

        /// <summary>A question with the answers yes and no. A test puts its
        /// own answer here; in the add-in it is a message box.</summary>
        internal Func<string, bool> Ask;

        public AmbientSoundsWindow()
        {
            InitializeComponent();
            WindowFit.Apply(this);     // never larger than the screen
            global::WildlifeTools.Corridor.JennessIcon.Apply(this);
            Ask = AskInBox;

            _setup = SoundSetup.Load();
            _player = new SetupPlayer { AllVolume = _setup.AllVolume };
            _player.Moved += ShowStatus;
            list.ItemsSource = _rows;
            _setting = true;
            slAll.Value = _setup.AllVolume;
            _setting = false;
            txtFolder.Text = SoundFolder.PlaceAsTyped();
            txtFolder.ToolTip = SoundFolder.Place();

            // The recordings that come with the tool are copied into the user's folder, each one once.
            SoundFolder.PutOriginals(_setup.OriginalsPut);
            Relist();
            Say(null);

            Activated += (_, __) => Relist();       // a file put into the folder meanwhile is listed
            scroll.ScrollChanged += (_, __) => AlignHead();
            Closed += OnClosed;
        }

        // ---- for tests --------------------------------------------------------

        internal IList<SoundRow> Rows => _rows;

        internal SetupPlayer Player => _player;

        internal SoundSetup Setup => _setup;

        internal string Note => txtNote.Text;

        internal void PressPlay() => OnPlay(this, null);

        // ---- the list ---------------------------------------------------------

        /// <summary>Reads the folder again. The rows of files that are still
        /// there are kept as they are.</summary>
        internal void Relist()
        {
            if (_closed) return;
            try
            {
                IList<string> files = SoundFolder.List();
                _player.SetSounds(files, _setup);
                bool same = files.Count == _rows.Count;
                for (int k = 0; same && k < files.Count; k++)
                {
                    same = string.Equals(Path.GetFileName(files[k]), _rows[k].FileName, StringComparison.OrdinalIgnoreCase);
                }
                if (!same)
                {
                    var old = _rows.ToList();
                    _rows.Clear();
                    foreach (string file in files)
                    {
                        string name = Path.GetFileName(file);
                        SoundRow row = old.FirstOrDefault(r => string.Equals(r.FileName, name, StringComparison.OrdinalIgnoreCase));
                        if (row == null)
                        {
                            row = new SoundRow(file, _setup.For(name));
                            row.Changed += OnRowChanged;
                        }
                        _rows.Add(row);
                    }
                }
                txtEmpty.Visibility = _rows.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                btnRestore.Visibility = SoundFolder.Missing() > 0 ? Visibility.Visible : Visibility.Collapsed;
            }
            catch (Exception)
            {
                // the list as it was
            }
            ShowStatus();
        }

        private void OnRowChanged(SoundRow row, SoundRow.Change what)
        {
            if (_setting || _closed) return;
            switch (what)
            {
                case SoundRow.Change.Choice: _player.ChoiceChanged(row.FileName); break;
                case SoundRow.Change.Silence: _player.SilenceChanged(row.FileName); break;
                default: _player.VolumeChanged(row.FileName); break;
            }
        }

        /// <summary>Each row says what its sound is doing, and the Play
        /// button says what a press of it does.</summary>
        private void ShowStatus()
        {
            if (_closed) return;
            foreach (SoundRow row in _rows) row.Show(_player.StatusOf(row.FileName));
            bool running = _player.Running;
            playGo.Visibility = running ? Visibility.Collapsed : Visibility.Visible;
            playHalt.Visibility = running ? Visibility.Visible : Visibility.Collapsed;
            playWord.Text = running ? "Stop" : "Play";
            btnPlay.ToolTip = running
                ? "Stops every sound. A sound that is played over and over goes on from where it stopped when you press Play again."
                : "Starts the sounds that are checked. One of the sounds that are heard now and then is heard at once, so that you know the sounds are on; the others begin after a wait.";
        }

        /// <summary>The heading of the columns stays over the columns when
        /// the list has a scroll bar beside it.</summary>
        private void AlignHead()
        {
            double bar = scroll.ComputedVerticalScrollBarVisibility == Visibility.Visible
                ? Math.Max(0.0, scroll.ActualWidth - scroll.ViewportWidth)
                : 0.0;
            var want = new Thickness(10, 5, 6 + bar, 4);
            if (headRow.Padding != want) headRow.Padding = want;
        }

        private void Say(string note) => txtNote.Text = string.IsNullOrEmpty(note) ? UsualNote : note;

        private static string Count(int n, string one, string many) => n == 1 ? "1 " + one : n + " " + many;

        // ---- the buttons ------------------------------------------------------

        private void OnPlay(object sender, RoutedEventArgs e)
        {
            if (_player.Running)
            {
                _player.Stop();
                Say(null);
            }
            else if (_player.Start())
            {
                Keep();
                Say(null);
            }
            else
            {
                Say(_rows.Count == 0
                    ? "There are no sound files in the folder."
                    : _rows.Any(r => r.On)
                        ? "None of the checked sounds could be played."
                        : "No sound is checked. Check one or more sounds, then press Play.");
            }
            ShowStatus();
        }

        private void OnAllVolume(object sender, RoutedPropertyChangedEventArgs<double> e)
        {
            if (_setting || _player == null) return;
            _player.AllVolume = slAll.Value;
            _setup.AllVolume = _player.AllVolume;
        }

        private void OnListen(object sender, RoutedEventArgs e)
        {
            if ((sender as FrameworkElement)?.DataContext is SoundRow row) _player.Listen(row.FileName);
        }

        private void OnNone(object sender, RoutedEventArgs e)
        {
            foreach (SoundRow row in _rows) row.On = false;
            Say(null);
        }

        private void OnExample(object sender, RoutedEventArgs e)
        {
            if (_rows.Any(r => r.On) && !Ask(
                "This sets the list to the arrangement of the Nature sounds of the Ripples tool. "
                + "What you have checked and set for the sounds in the list will be replaced." + Environment.NewLine + Environment.NewLine
                + "Go on?"))
            {
                return;
            }
            LoadExample();
        }

        /// <summary>Sets the list to the arrangement that makes the Nature
        /// sounds of the Ripples tool. Recordings that came with the tool
        /// and are no longer in the folder are put back first: the
        /// arrangement is made of them.</summary>
        internal void LoadExample()
        {
            bool was = _player.Running;
            if (was) _player.Stop();
            int put = SoundFolder.Missing() > 0 ? SoundFolder.Restore() : 0;
            Relist();
            _setting = true;
            try
            {
                _setup.RipplesNatureSounds(_rows.Select(r => r.FileName));
                foreach (SoundRow row in _rows) row.Refresh();
            }
            finally
            {
                _setting = false;
            }
            foreach (SoundRow row in _rows)
            {
                _player.ChoiceChanged(row.FileName);
                _player.SilenceChanged(row.FileName);
            }
            // A new beginning, as when Play is pressed: one sound at once, the others after a wait.
            if (was) _player.Start();
            Keep();
            Say("The list is set as the Ripples tool plays its Nature sounds."
                + (put > 0 ? " " + Count(put, "original recording was", "original recordings were") + " put back into the folder." : "")
                + (was ? "" : " Press Play to hear it."));
            ShowStatus();
        }

        private void OnFolder(object sender, RoutedEventArgs e)
        {
            if (!SoundFolder.Open()) Say("The folder could not be opened: " + SoundFolder.Place());
        }

        private void OnRestore(object sender, RoutedEventArgs e)
        {
            int put = SoundFolder.Restore();
            Relist();
            Say(put > 0
                ? Count(put, "original recording was", "original recordings were") + " put back into the folder."
                : "The original recordings could not be put back into the folder.");
        }

        private void OnAdd(object sender, RoutedEventArgs e)
        {
            try
            {
                var dialog = new Microsoft.Win32.OpenFileDialog
                {
                    Title = "Add sound files",
                    Multiselect = true,
                    CheckFileExists = true,
                    Filter = "Sound files (*.mp3;*.wav)|*.mp3;*.wav",
                };
                if (dialog.ShowDialog(this) != true) return;
                AddFiles(dialog.FileNames);
            }
            catch (Exception)
            {
                Say("The files could not be added.");
            }
        }

        /// <summary>Copies the chosen files into the folder. A file whose
        /// name is taken there is replaced only when the user says so.</summary>
        internal void AddFiles(IEnumerable<string> files)
        {
            int added = 0;
            var notAdded = new List<string>();
            foreach (string file in files ?? Enumerable.Empty<string>())
            {
                string name = Path.GetFileName(file);
                SoundFolder.Added result = SoundFolder.Add(file, false);
                if (result == SoundFolder.Added.NameTaken)
                {
                    if (!Ask("A file named " + name + " is already in the sounds folder." + Environment.NewLine + Environment.NewLine + "Replace it?")) continue;
                    result = SoundFolder.Add(file, true);
                    if (result == SoundFolder.Added.Failed)
                    {
                        notAdded.Add(name + " (the file in the folder is in use: uncheck it or press Stop, then add it again)");
                        continue;
                    }
                }
                if (result == SoundFolder.Added.Yes) added++;
                else if (result == SoundFolder.Added.NotASound) notAdded.Add(name + " (not an MP3 or WAV file)");
                else if (result == SoundFolder.Added.Failed) notAdded.Add(name + " (it could not be copied)");
            }
            Relist();
            string note = added > 0 ? Count(added, "file was", "files were") + " added to the folder." : "";
            if (notAdded.Count > 0) note += (note.Length > 0 ? " " : "") + "Not added: " + string.Join("; ", notAdded) + ".";
            Say(note);
        }

        private void OnHelp(object sender, RoutedEventArgs e) => WebHelp.Open(HelpPage);

        private bool AskInBox(string question) =>
            ArcGIS.Desktop.Framework.Dialogs.MessageBox.Show(question, Caption, MessageBoxButton.YesNo, MessageBoxImage.Question)
            == MessageBoxResult.Yes;

        // ---- kept, and the end ------------------------------------------------

        private void Keep()
        {
            _setup.AllVolume = _player.AllVolume;
            _setup.Save();
        }

        private void OnClosed(object sender, EventArgs e)
        {
            if (_closed) return;
            _closed = true;
            try
            {
                Keep();
            }
            finally
            {
                _player.Dispose();
            }
        }
    }
}
