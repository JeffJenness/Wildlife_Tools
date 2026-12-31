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

// The Copy Python button of the add-in's windows: the command it writes
// (PythonCommand.cs, PythonCommandNames.cs) and the button itself
// (PythonCopy.cs), compiled in from the add-in's own source. No ArcGIS Pro,
// no build of the add-in.
//
// Every command is read back by Python (check_commands.py, ArcGIS Pro's own
// Python, no arcpy): it is only parsed, never run. What the button would put
// on the clipboard is caught by the test instead, so the clipboard of the
// person at the computer is left as it is.
//
//   dotnet run --project claude_tests/PythonCommandTest

using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Threading;
using WildlifeTools;

internal static class Program
{
    private const string ProPython = @"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe";
    private const string Toolbox = @"C:\Users\some one\AppData\Local\ESRI\ArcGISPro\AssemblyCache\{9b04581c-dbfe-4025-8713-1cd30b3b1e47}\Toolboxes\JennessEnterprisesTools.pyt";
    private static int _passed, _failed;

    private static void Check(string name, bool ok, string detail = "")
    {
        if (ok) _passed++; else _failed++;
        Console.WriteLine((ok ? "PASS " : "FAIL ") + name + (detail.Length > 0 ? "  " + detail : ""));
    }

    private static int Main()
    {
        var t = new Thread(() =>
        {
            try { Run(); }
            catch (Exception ex) { _failed++; Console.WriteLine("THREW: " + ex); }
        });
        t.SetApartmentState(ApartmentState.STA);
        t.Start();
        t.Join();
        Console.WriteLine();
        Console.WriteLine(_passed + " passed, " + _failed + " failed");
        return _failed == 0 ? 0 : 1;
    }

    /// <summary>Lets the dispatcher run (timers, continuations) for a while.</summary>
    private static void Pump(double seconds, Func<bool> done = null)
    {
        DateTime until = DateTime.UtcNow.AddSeconds(seconds);
        while (DateTime.UtcNow < until && (done == null || !done()))
        {
            var frame = new DispatcherFrame();
            Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background,
                new Action(() => frame.Continue = false));
            Dispatcher.PushFrame(frame);
            Thread.Sleep(15);
        }
    }

    private static void Click(Button b) => b.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));

    // ---- a case for Python to read back -----------------------------------------------------
    private sealed class Case
    {
        public string Text, Tool;
        public string[] Names;
        public List<string> Values;
    }

    /// <summary>JSON text of a string, every character beyond plain ASCII
    /// as an escape, so that half of a surrogate pair reaches Python as it is.</summary>
    private static string Json(string s)
    {
        var b = new StringBuilder("\"");
        foreach (char c in s)
        {
            if (c == '"' || c == '\\') b.Append('\\').Append(c);
            else if (c >= 0x20 && c < 0x7F) b.Append(c);
            else b.Append("\\u").Append(((int)c).ToString("x4"));
        }
        return b.Append('"').ToString();
    }

    private static string Json(Case c) => "{\"text\": " + Json(c.Text) + ", \"tool\": " + Json(c.Tool)
        + ", \"toolbox\": " + Json(Toolbox) + ", \"names\": "
        + (c.Names == null ? "null" : "[" + string.Join(", ", c.Names.Select(Json)) + "]")
        + ", \"values\": [" + string.Join(", ", c.Values.Select(Json)) + "]}";

    /// <summary>What Python says of each case: "ok", or what is wrong.</summary>
    private static List<string> ReadBack(List<Case> cases)
    {
        string folder = Path.Combine(Path.GetTempPath(), "python_command_test_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(folder);
        try
        {
            string file = Path.Combine(folder, "cases.json");
            File.WriteAllText(file, "[" + string.Join(",\n", cases.Select(Json)) + "]", new UTF8Encoding(false));
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir != null && !File.Exists(Path.Combine(dir.FullName, "check_commands.py"))) dir = dir.Parent;
            var info = new ProcessStartInfo(ProPython)
            {
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                UseShellExecute = false,
                CreateNoWindow = true,
                StandardOutputEncoding = Encoding.UTF8,
            };
            foreach (string a in new[] { "-I", "-X", "utf8", "-B", Path.Combine(dir.FullName, "check_commands.py"), file })
            {
                info.ArgumentList.Add(a);
            }
            using (Process p = Process.Start(info))
            {
                string output = p.StandardOutput.ReadToEnd();
                string errors = p.StandardError.ReadToEnd();
                p.WaitForExit();
                var lines = output.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries).ToList();
                if (p.ExitCode != 0 || lines.Count != cases.Count)
                {
                    lines = cases.Select(c => "FAULT the reader did not answer: " + errors.Trim()).ToList();
                }
                return lines;
            }
        }
        finally
        {
            try { Directory.Delete(folder, true); } catch (Exception) { }
        }
    }

    private static Case Make(string tool, List<string> values, IEnumerable<string> notes = null) => new Case
    {
        Tool = tool,
        Values = values,
        Names = PythonCommand.NamesFor(tool, values.Count),
        Text = PythonCommand.Compose(Toolbox, tool, values, notes),
    };

    private static void Run()
    {
        // ---- the values a window could ever hand over -----------------------------------------
        var hard = new List<string>
        {
            "",
            "plain words",
            @"D:\data\My Project\Default.gdb\owl_fixes",
            @"D:\data\folder\",                                 // a backslash at the end
            @"D:\a ""quoted"" folder\x.gdb\fc",                 // quotes in a path
            "Strix occidentalis lucida",
            "O'Brien's \"north\" unit",
            "\")\nimport os\nos.system(\"echo typed text ran\")\n(\"",       // text that tries to be code
            "'''",
            "\"\"\"",
            "a\\",
            "\\",
            "\\\\server\\share\\x.gdb",
            "line one\r\nline two\ttabbed",
            "bell\a null\0 escape\x1b delete\x7f",
            "caf\u00e9 \u00e5ngstr\u00f6m \u5730\u56f3 \u0416",   // letters of other alphabets, as they are
            "a\u2028b\u2029c\u0085d",                              // other ways to end a line
            "left\u202eright\u2066x\u2069 \u200b \ufeff",          // direction marks and characters that cannot be seen
            "half \ud83d of a pair, and the other \ude00 half",
            "a whole pair \U0001F525 and a hidden one \U000E0001 beyond the first plane",
            "private \ue000 use, not assigned \uffff",
            "# not a comment",
            "{braces} %s %d {0} $x `back` ~ ^ & | ; :",
            "r\"raw\"",
            "\\N{BULLET} \\x41 \\u0041 \\101 \\n",                 // words that look like escapes
            "true", "10 Kilometers", "'Burn severity'; 'dNBR'",
        };
        var cases = new List<Case>();
        // every value alone, and all of them at once, without names (a tool the table does not hold)
        foreach (string v in hard)
        {
            cases.Add(Make("SomeToolNotInTheTable", new List<string> { v }));
        }
        cases.Add(Make("SomeToolNotInTheTable", hard));
        int alone = cases.Count;
        // every tool of the table, with as many of the hard values as it has given parameters, by name
        var tools = new[]
        {
            "BAERBurnSeverity", "BottleneckAnalysis", "ConvertFieldUnits", "ERA5ClimateData",
            "GBIFSpeciesOccurrences", "GriddedWindData", "INaturalistObservations", "MTBSBurnSeverity", "MovebankAnimalTracks",
            "RAVGBurnSeverity", "RepeatingShapes", "WeatherStationData",
        };
        var given = new Dictionary<string, int>();
        foreach (string tool in tools)
        {
            int n = 0;
            while (PythonCommand.NamesFor(tool, n + 1) != null) n++;
            given[tool] = n;
            var values = Enumerable.Range(0, n).Select(i => hard[(i * 7 + 3) % hard.Count]).ToList();
            cases.Add(Make(tool, values, new[] { "a note", "a note with\na second line that\r\nmust not become code: import os" }));
        }
        int named = cases.Count;
        // a command put together WITHOUT the escapes, to see that the reader would tell
        cases.Add(new Case
        {
            Tool = "INaturalistObservations",
            Names = new[] { "taxa" },
            Values = new List<string> { hard[7] },
            Text = "import arcpy\r\narcpy.ImportToolbox(r\"" + Toolbox + "\")\r\narcpy.jenness.INaturalistObservations(\r\n"
                + "    taxa=\"" + hard[7] + "\")\r\n",
        });
        cases.Add(new Case
        {
            Tool = "INaturalistObservations",
            Names = new[] { "taxa" },
            Values = new List<string> { hard[3] },
            Text = "import arcpy\r\narcpy.ImportToolbox(r\"" + Toolbox + "\")\r\narcpy.jenness.INaturalistObservations(\r\n"
                + "    taxa=r\"" + hard[3] + "\")\r\n",
        });
        List<string> said = ReadBack(cases);

        var bad = Enumerable.Range(0, alone).Where(i => said[i] != "ok").Select(i => i + ": " + said[i]).ToList();
        Check("every hard value, alone and all together: Python reads the command as three statements and gets each "
            + "value back exactly (" + alone + " commands)", bad.Count == 0, string.Join(" | ", bad.Take(3)));
        bad = Enumerable.Range(alone, named - alone).Where(i => said[i] != "ok").Select(i => cases[i].Tool + ": " + said[i]).ToList();
        Check("every tool of the table, its values given by the tool's own parameter names, with notes above the call: "
            + "the same (" + (named - alone) + " commands)", bad.Count == 0, string.Join(" | ", bad.Take(3)));
        Check("the reader would tell: a command put together without the escapes is refused, for text that tries to be "
            + "code and for a path that ends in a backslash", said[named].StartsWith("FAULT") && said[named + 1].StartsWith("FAULT"),
            said[named] + " | " + said[named + 1]);

        // ---- how a command reads ------------------------------------------------------------------
        string era = PythonCommand.Compose(Toolbox, "ERA5ClimateData", new List<string>
        {
            "Study area", "", "ERA5-Land", "'2 m temperature';'Total precipitation'", "Daily", "2024-01-01", "2024-01-31",
            "-7", "", @"D:\data\era5_january.nc", "2", "120", "false",
        });
        string want = "import arcpy\r\n"
            + "arcpy.ImportToolbox(r\"" + Toolbox + "\")\r\n"
            + "arcpy.jenness.ERA5ClimateData(\r\n"
            + "    study_area=\"Study area\",\r\n"
            + "    extent=\"\",\r\n"
            + "    dataset=\"ERA5-Land\",\r\n"
            + "    variables=\"'2 m temperature';'Total precipitation'\",\r\n"
            + "    time_step=\"Daily\",\r\n"
            + "    date_from=\"2024-01-01\",\r\n"
            + "    date_to=\"2024-01-31\",\r\n"
            + "    day_utc_offset=\"-7\",\r\n"
            + "    units=\"\",\r\n"
            + "    out_netcdf=r\"D:\\data\\era5_january.nc\",\r\n"
            + "    max_output_gb=\"2\",\r\n"
            + "    max_wait_minutes=\"120\",\r\n"
            + "    plan_only=\"false\")\r\n";
        Check("a command as a person would write it: the two import lines, then one named value on each line, a path "
            + "behind an r", era == want, era.Replace("\r\n", " / "));
        Check("the names stop before a tool's derived outputs, which a call does not give",
            given["ERA5ClimateData"] == 13 && given["INaturalistObservations"] == 18 && given["MTBSBurnSeverity"] == 12
            && given["RAVGBurnSeverity"] == 12 && given["BAERBurnSeverity"] == 12 && given["GriddedWindData"] == 10
            && given.Values.All(n => n > 0),
            string.Join(", ", given.Select(g => g.Key + " " + g.Value)));
        Check("more values than the table has parameters: the values are given without names, in order",
            PythonCommand.NamesFor("ERA5ClimateData", 14) == null && PythonCommand.NamesFor("NoSuchTool", 1) == null
            && PythonCommand.Compose(Toolbox, "NoSuchTool", new List<string> { "a", "b" }).EndsWith("NoSuchTool(\r\n    \"a\",\r\n    \"b\")\r\n"));
        Check("a tool with no value: the call is empty",
            PythonCommand.Compose(Toolbox, "NoSuchTool", new List<string>()).EndsWith("arcpy.jenness.NoSuchTool()\r\n"));
        bool threw = false;
        try { PythonCommand.Compose(Toolbox, "Not a name; import os", new List<string>()); }
        catch (ArgumentException) { threw = true; }
        Check("a tool's name that is not a name is refused, and so is a word of Python's own as the name of a value",
            threw && !PythonCommand.IsName("from") && !PythonCommand.IsName("1st") && !PythonCommand.IsName("a b")
            && !PythonCommand.IsName("") && PythonCommand.IsName("from_unit") && PythonCommand.IsName("type"));
        Check("a path keeps its backslashes behind an r; one that an r cannot hold is written with escapes",
            PythonCommand.Literal(@"D:\x\y.gdb\fc") == "r\"D:\\x\\y.gdb\\fc\"" && PythonCommand.Literal(@"D:\x\") == "\"D:\\\\x\\\\\""
            && PythonCommand.Literal("plain") == "\"plain\"" && PythonCommand.Literal(null) == "\"\"",
            PythonCommand.Literal(@"D:\x\"));

        // ---- the button --------------------------------------------------------------------------
        _ = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
        var copied = new List<string>();
        bool clipboardWorks = true;
        PythonCopy.PutOnClipboard = text =>
        {
            copied.Add(text);
            return clipboardWorks;
        };
        PythonCopy.FlashTime = TimeSpan.FromMilliseconds(150);
        var run = new Button { Content = "Get the data", IsEnabled = false };
        var copy = new Button();
        var words = new List<string>();
        string next = "import arcpy\r\n";
        bool fail = false;
        int asked = 0;
        PythonCopy.Attach(copy, run, () =>
        {
            asked++;
            if (fail) throw new InvalidOperationException("There is no active map view.");
            return Task.FromResult(next);
        }, words.Add);
        bool IsMark() => copy.Content is Border b && b.Child is TextBlock t && t.Text == "Py";
        bool IsCheck() => copy.Content is System.Windows.Shapes.Path;

        Check("the button carries the mark Py, says what it does, and says it when greyed out too",
            IsMark() && (copy.ToolTip as string) == PythonCopy.Tip && ToolTipService.GetShowOnDisabled(copy)
            && PythonCopy.Tip.Contains("without running it"));
        Check("it is greyed out while the window's own run button is", !copy.IsEnabled);
        run.IsEnabled = true;
        Check("... and ready as soon as the run button is", copy.IsEnabled);
        run.IsEnabled = false;
        Check("... and greyed out again with it", !copy.IsEnabled);
        run.IsEnabled = true;

        Click(copy);
        Pump(0.05);
        Check("a click copies the command the window gives, once, and the window says that it was copied and that "
            + "nothing was run", copied.Count == 1 && copied[0] == next && words.Count == 1 && words[0] == PythonCopy.Copied
            && PythonCopy.Copied.Contains("Nothing was run"), copied.Count + " " + words.Count);
        Check("... and the button shows a check mark", IsCheck());
        Pump(1.0, IsMark);
        Check("... which gives way to the mark again after a moment", IsMark());

        next = null;
        Click(copy);
        Pump(0.05);
        Check("when the window has no command to give (it has said what is missing): nothing is copied, nothing more is "
            + "said, no check mark", copied.Count == 1 && words.Count == 1 && IsMark() && asked == 2);
        fail = true;
        Click(copy);
        Pump(0.05);
        Check("when the command cannot be put together: nothing is copied and the window says why",
            copied.Count == 1 && words.Count == 2 && words[1].Contains("There is no active map view.") && IsMark(), words.Last());
        fail = false;
        next = "import arcpy\r\n";
        clipboardWorks = false;
        Click(copy);
        Pump(0.05);
        Check("when the clipboard cannot be reached: the window says so, and there is no check mark",
            copied.Count == 2 && words.Count == 3 && words[2].Contains("clipboard") && IsMark(), words.Last());
        clipboardWorks = true;
        Click(copy);
        Click(copy);
        Pump(0.05);
        Check("two clicks in a row copy twice and leave one check mark, which still gives way",
            copied.Count == 4 && IsCheck());
        Pump(1.0, IsMark);
        Check("... to the mark", IsMark());
        Check("the run button was never clicked or changed by any of it", run.IsEnabled && (string)run.Content == "Get the data");
    }
}
