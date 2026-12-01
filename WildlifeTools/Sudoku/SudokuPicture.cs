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
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace WildlifeTools.Sudoku
{
    /// <summary>Which ink a digit of the puzzle is written in.</summary>
    internal enum SudokuInk
    {
        /// <summary>A digit the player entered.</summary>
        Entry,
        /// <summary>A digit the puzzle gave.</summary>
        Given,
        /// <summary>An entry that Check (or Reveal Cell) marked correct.</summary>
        Correct,
        /// <summary>An entry that Check marked incorrect.</summary>
        Wrong,
    }

    /// <summary>A puzzle as it stands: the digits, which of them were given,
    /// the ink of each, and the candidate notes.</summary>
    internal sealed class SudokuSnapshot
    {
        /// <summary>The digit in each cell; 0 for an empty cell.</summary>
        public readonly int[,] Entry = new int[9, 9];
        public readonly bool[,] Given = new bool[9, 9];
        public readonly SudokuInk[,] Ink = new SudokuInk[9, 9];
        /// <summary>Notes[r, c, d - 1]: digit d is noted in the cell.</summary>
        public readonly bool[,,] Notes = new bool[9, 9, 9];
    }

    /// <summary>
    /// A picture of the Sudoku puzzle by itself, for the window's Copy Image
    /// and Print buttons (Jeff, 30 November 2026): the board with its digits
    /// and candidate notes, and nothing of the window around it (no buttons,
    /// no difficulty or skin, no status line).
    ///
    /// The picture is drawn afresh from a <see cref="SudokuSnapshot"/>, in
    /// the same way the window builds its board (the same cell size, lines,
    /// fonts and note slots), and not taken from the screen. So it does not
    /// depend on how large the window is, it prints as lines and letters at
    /// the printer's own sharpness, and it leaves out what belongs to the
    /// moment at the keyboard: the highlighted cell with its tinted row and
    /// column, and the SOLVED! plaque. The inks stay: a digit that Check
    /// marked correct or incorrect keeps that color.
    ///
    /// Copy Image uses the colors of the skin in use. Print uses
    /// <see cref="OnPaper"/>: the skin's lettering on white cells with black
    /// lines, because two of the three skins are dark boards, which cost a
    /// page of ink and cannot be written on with a pencil.
    ///
    /// Plain WPF, no ArcGIS types, so it can be tested outside ArcGIS Pro
    /// (claude_tests/SudokuPictureTest).
    /// </summary>
    internal static class SudokuPicture
    {
        /// <summary>The side of one cell, as in the window.</summary>
        internal const double CellSize = 44.0;
        /// <summary>The side of the nine-by-nine grid.</summary>
        internal const double GridSide = CellSize * 9;
        /// <summary>The frame around the grid.</summary>
        internal const double FrameWidth = 4.0;
        /// <summary>The side of the whole picture: the grid and its frame.</summary>
        internal const double PictureSide = GridSide + 2 * FrameWidth;
        /// <summary>The size of a candidate note: a quarter of a cell, as in
        /// the window.</summary>
        internal const double NoteFontSize = CellSize / 4.0;

        /// <summary>A copied picture has this many pixels to each of the
        /// window's units (two: 808 pixels on a side, marked 192 to the
        /// inch), so that it stays sharp when it is pasted and enlarged.</summary>
        internal const double CopyScale = 2.0;

        /// <summary>The printed puzzle is no wider than this (6.5 inches: the
        /// width between one-inch margins on letter paper; a cell is then
        /// about 0.7 inch, room for a pencil).</summary>
        internal const double LargestPrintedSide = 6.5 * 96.0;
        /// <summary>The printed puzzle keeps at least this far from each edge
        /// of the paper (half an inch), and farther where the printer cannot
        /// print that close.</summary>
        internal const double LeastMargin = 0.5 * 96.0;

        /// <summary>How long the Copy Image button says "Image Copied" before
        /// it reads as before (the time of the Copy report buttons).</summary>
        internal static TimeSpan FlashTime { get; set; } = TimeSpan.FromSeconds(1.6);

        /// <summary>What puts a picture on the clipboard. Tests replace it, so
        /// that a test run never touches the clipboard of the person at the
        /// computer.</summary>
        internal static Func<BitmapSource, bool> PutOnClipboard { get; set; } = SetClipboardImage;

        private static Color C(string hex) => (Color)ColorConverter.ConvertFromString(hex);

        /// <summary>The colors of a puzzle on paper, with the lettering of
        /// <paramref name="like"/>: white cells, black lines and given
        /// digits, and the Parchment skin's inks for entries, checked entries
        /// and notes (dark enough to read from a printer that has only
        /// black).</summary>
        internal static SudokuSkin OnPaper(SudokuSkin like)
        {
            return new SudokuSkin
            {
                BoardFrame = Colors.Black, BoardBg = Colors.White,
                CellBase = Colors.White, CellGiven = Colors.White,
                CellCross = Colors.White, CellSelected = Colors.White,
                GridLine = Colors.Black,
                InkGiven = Colors.Black, InkEntry = C("#3A4A5C"),
                InkCorrect = C("#0F62C2"), InkWrong = C("#C22718"),
                InkNote = C("#8E2318"),
                CorrectName = "blue", WrongName = "red",
                DigitFont = like.DigitFont, LabelFont = like.LabelFont,
                DisplayFont = like.DisplayFont, DigitSize = like.DigitSize,
            };
        }

        /// <summary>The board by itself, laid out and ready to be drawn or
        /// printed: <see cref="PictureSide"/> on a side.</summary>
        internal static FrameworkElement Board(SudokuSnapshot s, SudokuSkin skin)
        {
            Brush Solid(Color c)
            {
                var b = new SolidColorBrush(c);
                b.Freeze();
                return b;
            }
            Brush line = Solid(skin.GridLine);
            Brush inkGiven = Solid(skin.InkGiven), inkEntry = Solid(skin.InkEntry);
            Brush inkCorrect = Solid(skin.InkCorrect), inkWrong = Solid(skin.InkWrong);
            Brush inkNote = Solid(skin.InkNote);
            Brush cellBase = Solid(skin.CellBase), cellGiven = Solid(skin.CellGiven);

            var grid = new Grid { Width = GridSide, Height = GridSide };
            for (int i = 0; i < 9; i++)
            {
                grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(CellSize) });
                grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(CellSize) });
            }
            for (int r = 0; r < 9; r++)
                for (int c = 0; c < 9; c++)
                {
                    bool given = s.Given[r, c];
                    int digit = s.Entry[r, c];
                    Brush ink = given ? inkGiven
                        : s.Ink[r, c] == SudokuInk.Correct ? inkCorrect
                        : s.Ink[r, c] == SudokuInk.Wrong ? inkWrong
                        : inkEntry;
                    var text = new TextBlock
                    {
                        Text = digit == 0 ? "" : digit.ToString(),
                        HorizontalAlignment = HorizontalAlignment.Center,
                        VerticalAlignment = VerticalAlignment.Center,
                        FontFamily = skin.DigitFont,
                        FontSize = skin.DigitSize,
                        FontWeight = given ? FontWeights.Bold : FontWeights.Normal,
                        Foreground = ink,
                    };
                    // the notes: each digit in its own slot of a 3-by-3 grid,
                    // 1 at the top left to 9 at the bottom right
                    var noteGrid = new Grid();
                    for (int i = 0; i < 3; i++)
                    {
                        noteGrid.RowDefinitions.Add(new RowDefinition());
                        noteGrid.ColumnDefinitions.Add(new ColumnDefinition());
                    }
                    for (int d = 0; d < 9; d++)
                    {
                        var note = new TextBlock
                        {
                            Text = digit == 0 && s.Notes[r, c, d] ? (d + 1).ToString() : "",
                            HorizontalAlignment = HorizontalAlignment.Center,
                            VerticalAlignment = VerticalAlignment.Center,
                            FontFamily = skin.DigitFont,
                            FontSize = NoteFontSize,
                            Foreground = inkNote,
                        };
                        Grid.SetRow(note, d / 3);
                        Grid.SetColumn(note, d % 3);
                        noteGrid.Children.Add(note);
                    }
                    var host = new Grid();
                    host.Children.Add(noteGrid);
                    host.Children.Add(text);
                    var cell = new Border
                    {
                        Background = given ? cellGiven : cellBase,
                        BorderBrush = line,
                        BorderThickness = new Thickness(
                            c % 3 == 0 ? 2.5 : 0.75, r % 3 == 0 ? 2.5 : 0.75,
                            c == 8 ? 2.5 : 0, r == 8 ? 2.5 : 0),
                        Child = host,
                        SnapsToDevicePixels = true,
                    };
                    Grid.SetRow(cell, r);
                    Grid.SetColumn(cell, c);
                    grid.Children.Add(cell);
                }

            var frame = new Border
            {
                BorderBrush = Solid(skin.BoardFrame),
                BorderThickness = new Thickness(FrameWidth),
                Background = Solid(skin.BoardBg),
                SnapsToDevicePixels = true,
                Child = grid,
                HorizontalAlignment = HorizontalAlignment.Left,
                VerticalAlignment = VerticalAlignment.Top,
            };
            frame.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
            frame.Arrange(new Rect(frame.DesiredSize));
            frame.UpdateLayout();
            return frame;
        }

        /// <summary>The board as a picture, <paramref name="scale"/> pixels to
        /// each of the window's units, with no transparent part (so that it
        /// pastes the same everywhere).</summary>
        internal static BitmapSource Bitmap(SudokuSnapshot s, SudokuSkin skin, double scale = CopyScale)
        {
            FrameworkElement board = Board(s, skin);
            int side = (int)Math.Round(PictureSide * scale);
            var drawn = new RenderTargetBitmap(side, side, 96.0 * scale, 96.0 * scale, PixelFormats.Pbgra32);
            drawn.Render(board);
            var flat = new FormatConvertedBitmap(drawn, PixelFormats.Bgr24, null, 0);
            flat.Freeze();
            return flat;
        }

        /// <summary>The margins a printed puzzle keeps on a page of this size:
        /// <see cref="LeastMargin"/>, or the edge of what the printer can
        /// print where that is farther in (never more than twice
        /// <see cref="LeastMargin"/>, whatever a printer reports). The four
        /// numbers are the printer's printable part of the page: where it
        /// begins and how large it is.</summary>
        internal static Thickness Margins(Size page, double originX, double originY, double extentWidth, double extentHeight)
        {
            double Held(double reported) =>
                double.IsNaN(reported) ? LeastMargin : Math.Min(Math.Max(LeastMargin, reported), 2 * LeastMargin);
            return new Thickness(
                Held(originX), Held(originY),
                Held(page.Width - originX - extentWidth), Held(page.Height - originY - extentHeight));
        }

        /// <summary>One page with the puzzle on it, laid out and ready to
        /// print: the board in the middle of the room inside the margins, as
        /// large as fits and no larger than
        /// <see cref="LargestPrintedSide"/>. Nothing else is on the page.</summary>
        internal static FrameworkElement Page(SudokuSnapshot s, SudokuSkin skin, Size page, Thickness margins)
        {
            FrameworkElement board = Board(s, skin);
            double room = Math.Min(page.Width - margins.Left - margins.Right,
                                   page.Height - margins.Top - margins.Bottom);
            double side = Math.Max(PictureSide / 4.0, Math.Min(room, LargestPrintedSide));
            double factor = side / PictureSide;
            board.LayoutTransform = new ScaleTransform(factor, factor);
            board.HorizontalAlignment = HorizontalAlignment.Center;
            board.VerticalAlignment = VerticalAlignment.Center;
            board.Margin = margins;
            var sheet = new Grid { Width = page.Width, Height = page.Height };
            sheet.Children.Add(board);
            sheet.Measure(page);
            sheet.Arrange(new Rect(page));
            sheet.UpdateLayout();
            return sheet;
        }

        /// <summary>Asks which printer (the usual print box of Windows, with
        /// every printer the computer has) and prints the puzzle on one page.
        /// Returns the printer's name, "" when the name cannot be read, or
        /// null when the box was cancelled.</summary>
        internal static string Print(SudokuSnapshot s, SudokuSkin skin)
        {
            var box = new PrintDialog();
            if (box.ShowDialog() != true)
            {
                return null;
            }
            var page = new Size(box.PrintableAreaWidth, box.PrintableAreaHeight);
            Thickness margins = new Thickness(LeastMargin);
            try
            {
                var area = box.PrintQueue.GetPrintCapabilities(box.PrintTicket).PageImageableArea;
                if (area != null)
                {
                    margins = Margins(page, area.OriginWidth, area.OriginHeight, area.ExtentWidth, area.ExtentHeight);
                }
            }
            catch (Exception)
            {
                // a printer that will not say what it can print: the least margin
            }
            box.PrintVisual(Page(s, OnPaper(skin), page, margins), "Sudoku");
            try
            {
                return box.PrintQueue?.FullName ?? "";
            }
            catch (Exception)
            {
                return "";
            }
        }

        private static bool SetClipboardImage(BitmapSource image)
        {
            // another program can hold the clipboard for a moment: try a few times
            for (int attempt = 0; attempt < 4; attempt++)
            {
                try
                {
                    Clipboard.SetImage(image);
                    return true;
                }
                catch (System.Runtime.InteropServices.COMException)
                {
                    System.Threading.Thread.Sleep(40);
                }
                catch (Exception)
                {
                    return false;
                }
            }
            return false;
        }
    }
}
