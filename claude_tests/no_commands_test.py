# Wildlife and Forestry Tools for ArcGIS Pro
# Copyright (C) 2000-2026 Jeff Jenness, Jenness Enterprises, Flagstaff, Arizona
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version, together with the additional terms
# in LICENSE-ADDITIONAL-TERMS.md (preservation of the Lois Engelman
# Memorial Award notice, marking of modified versions, use of names,
# and an additional permission to link with ArcGIS Pro).
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Nothing a user types, and nothing a provider sends, is ever run as a command.

Jeff, 26 December 2026: "I absolutely do not want my tools to allow users to
enter search text that can break into systems. I can see no circumstance
where search text from our tools should be used as commands. Please make
sure our tools do not allow this, nor any data download tools in the future."

This file reads the add-in's source and fails when a way to run a command
appears in it. It runs nothing and reaches no network.

1. The toolbox (Python): no shell, no evaluation of text as code, and no
   reading of a file in a format that can carry code, except the one place
   listed below, which reads back a temporary file the same run wrote.
2. The add-in (C#): a program is started only in the files listed below.
   Two start ArcGIS Pro's Python on a script of the add-in's own, with the
   arguments as a list and no shell. One hands a web address to Windows,
   and only after testing that it is an http or https address.
3. An archive is never unpacked under the names it holds, except in the one
   place listed below, which tests every name against its own folder.

A new entry in a list below is a decision, not a formality: it needs the
same care as the entries that are there.

The two searches whose provider reads some characters of a search text as
commands of its own (the burn severity catalog and the Movebank Data
Repository) are tested in burn_severity_test.py and movebank_tracks_test.py.
"""
import glob
import io
import os
import re
import sys
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "WildlifeTools")
TOOLBOX = os.path.join(ROOT, "Toolboxes")

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
    else:
        failed += 1
        print("FAIL: %s %s" % (name, detail))


def code_lines(path=None, text=None):
    """(line number, the line without its comments and without the text of its strings) for Python source."""
    if text is None:
        text = open(path, encoding="utf-8").read()
    lines = {}
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type in (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
                        tokenize.ENCODING, tokenize.ENDMARKER):
            continue
        word = '""' if tok.type == tokenize.STRING or tok.type == getattr(tokenize, "FSTRING_MIDDLE", -1) else tok.string
        lines.setdefault(tok.start[0], []).append(word)
    return sorted((n, " ".join(w)) for n, w in lines.items())


# ---------------------------------------------------------------------------
# 1. The toolbox
# ---------------------------------------------------------------------------
FORBIDDEN = [
    ("a shell or another program", re.compile(r"\b(subprocess|popen|spawn[lv]p?e?|startfile)\b|\bos \. system\b|\bshell =")),
    ("text run as code", re.compile(r"(?<!\. )(?<!def )\b(eval|exec|compile|__import__) \(")),
    ("a file format that can carry code", re.compile(r"\b(pickle|cPickle|marshal|shelve|dill) \. loads?\b|\byaml \. (load|unsafe_load)\b")),
    ("an archive unpacked under the names it holds", re.compile(r"\. (extractall|extract) \(|\bunpack_archive\b")),
]
# (file, what) -> why it is allowed
ALLOWED = {
    ("weather_stations.py", "a file format that can carry code"):
        "Rows reads back the temporary file that the same run wrote with pickle.dump",
}
# the patterns themselves: each must catch what it is there for, and pass what is harmless
CAUGHT = ["subprocess.run(['x'])", "os.system(cmd)", "os.popen(cmd)", "run(cmd, shell=True)", "return eval(text)",
          "exec(code)", "m = __import__(name)", "c = compile(text, 'x', 'exec')", "rows = pickle.load(f)",
          "pickle.loads(data)", "yaml.load(f)", "z.extractall(folder)", "z.extract(name, folder)",
          "shutil.unpack_archive(path, folder)", "os.startfile(path)"]
PASSED = ["rx = re.compile(r'x')", "v = ast.literal_eval(text)", "src = t.extractfile(m)", "pickle.dump(rows, f)",
          "x = 'eval(text)'  # exec(code)", "def compile(self):", "yaml.safe_load(f)", "raw = z.open(name)"]
for sample in CAUGHT:
    line = code_lines(text=sample + "\n")[0][1]
    check("the patterns catch: %s" % sample, any(rx.search(line) for _w, rx in FORBIDDEN), line)
for sample in PASSED:
    line = code_lines(text=sample + "\n")[0][1]
    check("the patterns pass: %s" % sample, not any(rx.search(line) for _w, rx in FORBIDDEN), line)

sources = sorted(glob.glob(os.path.join(TOOLBOX, "*.py")) + glob.glob(os.path.join(TOOLBOX, "*.pyt")))
check("the toolbox's source files are found", len(sources) > 40, len(sources))
found = {}
for path in sources:
    for n, line in code_lines(path):
        for what, rx in FORBIDDEN:
            if rx.search(line):
                found.setdefault((os.path.basename(path), what), []).append(n)
for key in sorted(found):
    check("the toolbox: %s in %s" % (key[1], key[0]), key in ALLOWED, "at line %s" % ", ".join(str(n) for n in found[key]))
for key in sorted(ALLOWED):
    check("the list of allowed places is current: %s in %s" % (key[1], key[0]), key in found, "is no longer there")
src = open(os.path.join(TOOLBOX, "weather_stations.py"), encoding="utf-8").read()
check("the one file read back with pickle is the run's own temporary file",
      src.count("pickle.load(self._file)") == 1 and src.count("pickle.dump(self._mem, self._file") == 1
      and "tempfile.TemporaryFile" in src, "the Rows class has changed: read it again")

# the archive that is unpacked to disk tests every name
src = open(os.path.join(TOOLBOX, "burn_severity_bundle.py"), encoding="utf-8").read()
check("Load Burn Severity Bundle: a zip entry outside the bundle's own folder stops the unpacking",
      "holds an entry outside its own folder" in src and "target.startswith(root + os.sep)" in src)
check("Load Burn Severity Bundle: a tar entry is written under its bare file name",
      'name = os.path.basename(m.name.replace("\\\\", "/"))' in src)

# ---------------------------------------------------------------------------
# 2. The add-in (C#)
# ---------------------------------------------------------------------------
STARTS = {
    os.path.join("Corridor", "CorridorMetadataWriter.cs"): "ArcGIS Pro's Python on corridor_write_metadata.py",
    os.path.join("Corridor", "CorridorRasterWriter.cs"): "ArcGIS Pro's Python on corridor_write_raster.py",
    "SafeLink.cs": "a web address handed to Windows",
}
starts = {}
for folder, dirs, files in os.walk(ROOT):
    dirs[:] = [d for d in dirs if d.lower() not in ("bin", "obj")]
    for name in files:
        if name.endswith(".cs"):
            full = os.path.join(folder, name)
            text = open(full, encoding="utf-8-sig", errors="replace").read()
            text = re.sub(r"//[^\n]*", "", text)
            if re.search(r"\bProcessStartInfo\b|\bProcess\s*\.\s*Start\b|\bShellExecute\w*\s*\(|\bCreateProcess\b|\bCSharpScript\b|"
                         r"\bPowerShell\s*\.\s*Create\b", text):
                starts[os.path.relpath(full, ROOT)] = text
for rel in sorted(starts):
    check("the add-in: a program is started in %s" % rel, rel in STARTS, "which is not one of the known places")
for rel in sorted(STARTS):
    check("the list of known places is current: %s" % rel, rel in starts, "starts nothing any more")
for rel in sorted(STARTS)[:2]:
    text = starts.get(rel, "")
    check("%s: no shell, and the arguments go as a list" % rel,
          "UseShellExecute = false" in text and "ArgumentList.Add(" in text
          and not re.search(r"\bArguments\s*=", text) and "UseShellExecute = true" not in text)
text = starts.get("SafeLink.cs", "")
check("SafeLink.cs: only an address that was tested is handed to Windows",
      "string address = Checked(url, allowMail);" in text and "new ProcessStartInfo(address)" in text
      and "Uri.UriSchemeHttps" in text and "Uri.UriSchemeHttp" in text
      and len(re.findall(r"\bProcess\s*\.\s*Start\b", text)) == 1)

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
