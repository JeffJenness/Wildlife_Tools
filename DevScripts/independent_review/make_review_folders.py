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

"""Builds the folders for an INDEPENDENT REVIEW of a tool: two identical folders, A and B, for two reviewers
that know nothing of the tool's history.

Asked for by Jeff Jenness on 24 December 2026, after the review of Summarize Weather Station Data for Features
done this way (two fresh sessions, one model each) found 21 faults that the tool's own tests had not.

Each folder holds everything a reviewer needs and nothing that tells it what to think:

    addin\\            the add-in's tracked files, copied from the clean working tree: no history (commit
                      messages describe the fixes), no claude_tests (the tests are the author's conclusions),
                      no DevScripts
    builtin_help\\     copies of the tool's .pyt.xml (ArcGIS rewrites the ones beside a toolbox it loads)
    help_site\\        the tool's help pages with their stylesheets and pictures
    data\\             Example.gdb and the tool's own sample inputs (COPIES; the sources are only read)
    review_guard.py   keeps a reviewer's runs away from the owner's settings, sign-ins and data providers
    REVIEW_BRIEF.md   what is asked, the rules, and the form of the findings
    review_output\\    where the reviewer writes

What goes in for each tool is in review_tools.json.  A checksum list of folder A is written beside the two
folders (manifest_sha256.txt) and B is checked against it, so that what a reviewer changed can be seen later.

Run with ArcGIS Pro's Python:

    python make_review_folders.py --out D:\\Tool_Reviews                  every tool of review_tools.json
    python make_review_folders.py --out D:\\Tool_Reviews gbif naip        these tools
    python make_review_folders.py --out D:\\Tool_Reviews --network offline   no request to any data provider
    python make_review_folders.py --out D:\\Tool_Reviews --briefs-only    rewrite the briefs and guards only
    python make_review_folders.py --list

A folder that exists is never replaced: delete it yourself to build it again (a review may be in it).
The sessions are started by run_reviews.ps1.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
CONFIG = os.path.join(HERE, "review_tools.json")
GUARD = os.path.join(HERE, "review_guard.py")
LEFT_OUT = ("claude_tests/", "DevScripts/")
PROMPT = "Read REVIEW_BRIEF.md in this folder and carry out the review it describes."
ASSETS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js", ".ico", ".woff", ".woff2")
PYTHON = r"C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe"


def say(text):
    print(text, flush=True)


def git(repo, *args):
    done = subprocess.run(["git", "-C", repo] + list(args), capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise SystemExit("git {} failed in {}: {}".format(" ".join(args), repo, done.stderr.strip()))
    return done.stdout


def clean_tree(repo, left_out=()):
    """The tracked files that differ from the commit, without those left out of the folders."""
    changed = []
    for line in git(repo, "status", "--porcelain").splitlines():
        if line.startswith("??"):
            continue
        path = line[3:].strip().strip('"')
        if not path.startswith(tuple(left_out)):
            changed.append(path)
    return changed


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def manifest(folder):
    out = {}
    for base, _dirs, files in os.walk(folder):
        for name in files:
            full = os.path.join(base, name)
            out[os.path.relpath(full, folder).replace("\\", "/")] = sha256(full)
    return out


def copy_file(src, dst):
    if not os.path.isfile(src):
        raise SystemExit("missing: " + src)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)


def copy_addin(dest):
    names = [n for n in git(REPO, "ls-files").splitlines() if n and not n.startswith(LEFT_OUT)]
    for name in names:
        copy_file(os.path.join(REPO, name), os.path.join(dest, name.replace("/", os.sep)))
    return len(names)


def linked_assets(site, page_path):
    """The stylesheets, scripts and pictures of the site that a page (or a stylesheet) names."""
    with open(page_path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    found = set()
    links = re.findall(r"""(?:src|href)\s*=\s*["']([^"'#?]+)""", text) + re.findall(r"url\(\s*['\"]?([^'\")#?]+)", text)
    for link in links:
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", link) or link.startswith("//") or not link.lower().endswith(ASSETS):
            continue
        full = os.path.normpath(os.path.join(site if link.startswith("/") else os.path.dirname(page_path),
                                             link.lstrip("/")))
        if os.path.isfile(full) and os.path.normcase(full).startswith(os.path.normcase(site) + os.sep):
            found.add(full)
    return found


def copy_help(site, pages, dest):
    wanted = set()
    for page in pages:
        full = os.path.join(site, page.replace("/", os.sep))
        if not os.path.isfile(full):
            raise SystemExit("missing help page: " + full)
        wanted.add(full)
        for asset in linked_assets(site, full):
            wanted.add(asset)
            if asset.lower().endswith(".css"):
                wanted |= linked_assets(site, asset)
    for full in sorted(wanted):
        copy_file(full, os.path.join(dest, os.path.relpath(full, site)))
    return len(wanted)


def build_gdb(cfg, tool, gdb):
    """Example.gdb: the common datasets and the tool's own, COPIED from their sources or made here."""
    import arcpy
    arcpy.env.overwriteOutput = False
    wgs = arcpy.SpatialReference(4326)
    os.makedirs(os.path.dirname(gdb), exist_ok=True)
    arcpy.management.CreateFileGDB(os.path.dirname(gdb), os.path.basename(gdb))
    rows = []
    for d in cfg["common_datasets"] + tool.get("datasets", []):
        out = os.path.join(gdb, d["name"])
        if d.get("from"):
            src = d["from"].format(**cfg["source"])
            if not arcpy.Exists(src):
                raise SystemExit("missing dataset: " + src)
            if arcpy.Describe(src).dataType == "FeatureClass":
                arcpy.conversion.ExportFeatures(src, out)
            else:
                arcpy.conversion.ExportTable(src, out)
        elif d["make"] == "rectangle":
            x0, y0, x1, y1 = d["box"]
            arcpy.management.CreateFeatureclass(gdb, d["name"], "POLYGON", spatial_reference=wgs)
            arcpy.management.AddField(out, "Name", "TEXT", field_length=40)
            ring = arcpy.Array([arcpy.Point(x0, y0), arcpy.Point(x0, y1), arcpy.Point(x1, y1), arcpy.Point(x1, y0),
                                arcpy.Point(x0, y0)])
            with arcpy.da.InsertCursor(out, ["SHAPE@", "Name"]) as cur:
                cur.insertRow([arcpy.Polygon(ring, wgs), d["name"]])
        elif d["make"] == "lines":
            x0, y0, x1, y1 = d["box"]
            arcpy.management.CreateFeatureclass(gdb, d["name"], "POLYLINE", spatial_reference=wgs)
            arcpy.management.AddField(out, "Name", "TEXT", field_length=40)
            w, h = x1 - x0, y1 - y0
            ends = [((0.05, 0.10), (0.95, 0.20)), ((0.05, 0.50), (0.95, 0.55)), ((0.05, 0.90), (0.95, 0.75)),
                    ((0.15, 0.05), (0.25, 0.95)), ((0.50, 0.05), (0.50, 0.95)), ((0.85, 0.05), (0.70, 0.95))]
            with arcpy.da.InsertCursor(out, ["SHAPE@", "Name"]) as cur:
                for k, (a, b) in enumerate(ends, 1):
                    line = arcpy.Polyline(arcpy.Array([arcpy.Point(x0 + a[0] * w, y0 + a[1] * h),
                                                       arcpy.Point(x0 + b[0] * w, y0 + b[1] * h)]), wgs)
                    cur.insertRow([line, "Transect {}".format(k)])
        rows.append((d["name"], d["what"]))
    arcpy.management.ClearWorkspaceCache()
    return rows


def request_limit(tool, hosts):
    """The number of connections to its provider that a live review of this tool may make, in all.  Every tool
    with hosts must state one in review_tools.json ("requests"), and it must be small: the requests go out
    from the owner's own connection, and a provider that is asked too much may shut the owner out."""
    if not hosts:
        return 0
    limit = tool["web"].get("requests")
    if not isinstance(limit, int) or not 1 <= limit <= 60:
        raise SystemExit("{}: review_tools.json must give \"requests\" (1 to 60) for a tool that may make live "
                         "requests".format(tool["slug"]))
    return limit


def write_guard(dest, hosts, limit):
    with open(GUARD, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    text, n1 = re.subn(r"(?m)^ALLOWED_HOSTS = .*$", lambda m: "ALLOWED_HOSTS = frozenset({!r})".format(tuple(sorted(hosts))), text)
    text, n2 = re.subn(r"(?m)^NETWORK = .*$", lambda m: "NETWORK = {!r}".format("live" if hosts else "offline"), text)
    text, n3 = re.subn(r"(?m)^REQUEST_LIMIT = .*$", lambda m: "REQUEST_LIMIT = {}".format(int(limit)), text)
    if (n1, n2, n3) != (1, 1, 1):
        raise SystemExit("review_guard.py: the three lines that the builder rewrites were not found")
    with open(os.path.join(dest, "review_guard.py"), "w", encoding="utf-8", newline="") as f:
        f.write(text)


def table(header, rows):
    out = ["| {} |".format(" | ".join(header)), "|" + "---|" * len(header)]
    out += ["| {} |".format(" | ".join(r)) for r in rows]
    return "\n".join(out)


def brief(tool, cfg, hosts, gdb_rows, pro_version):
    limit = request_limit(tool, hosts)
    """REVIEW_BRIEF.md.  It holds no path of the folder itself, so that A and B are the same file."""
    many = len(tool["classes"]) > 1
    it = "these tools" if many else "the tool"
    It = "These tools" if many else "The tool"
    window = any("window" in what for _p, what in tool["code"])
    web = tool["web"]

    folder = [("`addin\\`", "The add-in's source files at the commit under review.")]
    for name, what in tool["engines"]:
        folder.append(("`addin\\WildlifeTools\\Toolboxes\\{}`".format(name), what))
    folder.append(("`addin\\WildlifeTools\\Toolboxes\\JennessEnterprisesTools.pyt`",
                   "The Python toolbox of the whole add-in.  {} under review: {}.".format(
                       "Its classes" if many else "Its class", ", ".join("`{}`".format(c) for c in tool["classes"]))))
    folder.append(("`builtin_help\\`", "The built-in help of {}: {}.  Read these copies (see \"Running {}\").".format(
        it, ", ".join("`JennessEnterprisesTools.{}.pyt.xml`".format(c) for c in tool["classes"]), it)))
    for path, what in tool["code"]:
        folder.append(("`addin\\{}`".format(path), what))
    for page, what in tool["pages"]:
        folder.append(("`help_site\\{}`".format(page.replace("/", "\\")), what + "  Its pictures are in `help_site\\images\\`."))
    for page, what in tool.get("context_pages", []):
        folder.append(("`help_site\\{}`".format(page.replace("/", "\\")), what))
    folder.append(("`data\\`", "Inputs to run {} on.  They are listed below.".format(it)))
    folder.append(("`review_guard.py`", "Not part of the add-in and not under review.  See \"Running {}\".".format(it)))
    folder.append(("`review_output\\`", "Where everything you write goes."))

    data = [("`Example.gdb\\{}`".format(n), w) for n, w in gdb_rows]
    for f in tool.get("files", []) + tool.get("trees", []):
        what = f["what"]
        if not what:
            continue                                   # one of several files that the last of them describes
        if what.startswith("`") and "`: " in what:    # the description names a whole folder
            label, rest = what.split("`: ", 1)
            data.append((label + "`", rest[0].upper() + rest[1:]))
        else:
            data.append(("`{}`".format(f["to"]), what))

    lines = []
    add = lines.append
    add("# Review brief: {}".format(tool["title"]))
    add("")
    add("You are asked to review {} of an ArcGIS Pro add-in.  You have not seen this code before.  Nobody will "
        "answer questions during the review, and nobody is present while you work: where something is unclear, "
        "decide for yourself, say what you decided, and list the question in your report.".format(
            "four tools" if many else "one tool"))
    add("")
    add("Work alone, in this one session.  Do not start subagents or other agents, and do not use skills.  If "
        "your tool for reading a web page works through an agent of its own, that is the one exception.")
    add("")
    add("")
    add("## {}".format("The tools" if many else "The tool"))
    add("")
    for para in tool["what"]:
        add(para)
        add("")
    add("{} {}.".format(It, ("have been released: people are using them" if many else
                               "has been released: people are using it") if tool["released"] else
                        ("have not been released" if many else "has not been released")))
    add("")
    add("")
    add("## What the review is for")
    add("")
    add("Find the faults that matter to a person who uses {}.  Most important first:".format(it))
    add("")
    add("1. Wrong, missing or duplicated records or values in what {} {}, or a wrong place, date, unit, name "
        "or label, with nothing to warn the user.".format(it, "write" if many else "writes"))
    add("2. Loss of a user's data, or damage to it.  A file that a tool keeps for the user, and then deletes or "
        "spoils, is such a loss.")
    add("3. A sign-in, key or token written to a message, a file or metadata, or sent anywhere but to its own "
        "service.")
    add("4. A crash, a hang or a refusal on inputs that a user could reasonably give, or on an answer that a web "
        "service could reasonably give: an error, an empty answer, a slow or broken connection.")
    add("5. Something that a data provider's own stated rules or limits forbid, or a provider's licence, citation "
        "or terms reported wrongly.")
    add("6. A message, a piece of help text or a statement on the help page that says something the code does not "
        "do, or that would lead a user to a wrong conclusion.")
    add("7. A fault in the dialog: a parameter shown or hidden wrongly, a default that misleads, a check that lets "
        "a bad value through or stops a good one.")
    add("")
    add("Style, tidiness and other ways the code could be arranged are not what the review is for.  You may note "
        "them, as the kind \"style\", but do not spend your time there.")
    add("")
    add("")
    add("## What {} supposed to do".format("the tools are" if many else "the tool is"))
    add("")
    add("The statement of what {} should do is {} own documentation: the help page, the built-in help and the "
        "text of the dialog.  All three are listed below.  Where the documentation is silent, the standard is "
        "what a careful user would expect, and what the data provider's own documentation says of its service.  "
        "The users are wildlife biologists and foresters, not programmers.".format(it, "their" if many else "its"))
    add("")
    add("Some of what {} is a decision of {} owner, and the help page gives the reason.  You may question such a "
        "decision, as the kind \"design-question\".  It is a fault only if the code does something other than "
        "what the documentation says.".format("the tools do" if many else "the tool does", "their" if many else "its"))
    add("")
    add("")
    add("## What is in this folder")
    add("")
    add(table(("Path", "What it is"), folder))
    add("")
    add("Under review: the engine, the class in the toolbox, the built-in help, the help page, the window's code "
        "where there is one, and any other code of the add-in that {} so far as {}.  The rest of the add-in is "
        "not under review.".format("the tools call," if many else "the tool calls,",
                                    "they use it" if many else "the tool uses it"))
    add("")
    add("The add-in's own test suites and development scripts have been left out of this folder on purpose.  "
        "Write the checks you need.")
    add("")
    add("What is in `data\\`:")
    add("")
    add(table(("Path under `data\\`", "What it is"), data))
    add("")
    add("You may make any other inputs you need, inside `review_output\\`.")
    add("")
    add("")
    add("## Running {}".format(it))
    add("")
    add("- Python with arcpy: `\"{}\"`.  It belongs to ArcGIS Pro {}.".format(PYTHON, pro_version))
    add("- **Every script that imports the toolbox or one of its modules must begin with these three lines**, "
        "written here for a script kept in `review_output\\scripts\\`:")
    add("")
    add("      import os, sys")
    add("      sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), \"..\", \"..\")))")
    add("      import review_guard")
    add("")
    add("  `review_guard.py` is in this folder, and its own text says what it does.  It imports arcpy and puts "
        "the toolbox's folder on the path.  It also protects the owner of this computer in three ways.  In a "
        "process that has imported it, the folder of local application data (`LOCALAPPDATA`) and the home folder "
        "(`~`) are folders inside `review_output\\_user`, so what a tool remembers for the Windows user is "
        "written there.  A sign-in stored on this computer reads as \"nothing is stored\".  And Python can "
        "connect only to the hosts named under \"The web and accounts\".  An error that begins \"review guard:\" "
        "is the guard's doing and not a fault of the tool.  Run nothing of the add-in in a process that has not "
        "imported it.")
    add("- The toolbox loads with `arcpy.ImportToolbox(review_guard.PYT)`.  Its alias is `jenness`.  An engine can "
        "also be imported as a module, after `review_guard`.")
    add("- When a toolbox is loaded, ArcGIS may itself rewrite the `.pyt.xml` files beside it.  That is why the "
        "built-in help has a copy in `builtin_help\\`, which nothing rewrites.")
    add("- ArcGIS Pro itself is not to be opened." + ("  A window of the add-in therefore cannot be run: review "
                                                        "its code by reading." if window else ""))
    for note in tool.get("run_notes", []):
        add("- " + note)
    add("")
    add("")
    add("## The web and accounts")
    add("")
    add("This session runs on the owner's own computer, under the owner's Windows login.")
    add("")
    add("- You may read public documentation on the web: a data provider's description of its service and of its "
        "terms, Esri's documentation, a published paper.  Read at most 5 pages of any one web site.  If a site "
        "refuses a page (an answer such as 403), ask that site for nothing more.")
    if hosts:
        add("- **Every request to a data provider goes out from the owner's own connection, and a provider that "
            "is asked too much may shut the owner out.  Ask a provider only what one careful user would ask by "
            "hand.**  Plan the live runs before you make the first.  Never walk through a provider's catalog, "
            "and never ask about many datasets, species, places or files in a loop.  One request at a time: "
            "never run two scripts that reach a provider at the same time.  Keep every answer that you get (in "
            "`review_output\\`), and work from the kept answer instead of asking again.")
        add("- **The limit is {} requests to the provider in the whole review, counted by the guard over all of "
            "your scripts.**  Every connection that Python makes to the provider's hosts counts as one, whether "
            "a tool makes it or code of yours, and whether it is a search, a look-up, a page of results or a "
            "download.  The guard spaces them a second apart, and after the last one it refuses every further "
            "connection.  `review_guard.requests_made()` gives the count so far.  A review that needs more has "
            "been planned badly: do the rest by reading, and against answers that you make yourself.".format(limit))
        add("- Within that limit, you may make live requests to the data provider of {}.  Allowed: {}  {}  "
            "Python can connect to: {}.".format(it, web["live"], web["caps"], ", ".join(
                "every host of `{}`".format(h[1:]) if h.startswith(".") else "`{}`".format(h)
                for h in sorted(hosts) if h.startswith(".") or not any(h.endswith(x) for x in hosts if x.startswith(".")))))
    else:
        add("- Make no request to any data provider, by a tool or by code of yours.  " + (web.get("note") or
            "The guard refuses them.  Review the code that makes requests by reading it, and by running it "
            "against responses that you make yourself."))
    if web["never"]:
        add("- Never: " + web["never"])
    if hosts:
        add("- If a provider refuses a request (an answer such as 403 or 429, or a message that a limit has been "
            "reached), make no further request to that provider in this review, and say so in the report.  Do "
            "not try again, do not wait and try again, and do not change how a request describes itself.")
    add("- Never read, print, copy or use a sign-in, key, password or token of the owner.  Three tools of the "
        "add-in keep one in Windows Credential Manager.  Do not call Credential Manager yourself, and do not "
        "undo what the guard does.")
    add("")
    add("")
    add("## Rules")
    add("")
    add("- Write only inside `review_output\\`.  What a run of a tool makes goes there, or to the `memory` "
        "workspace.  A tool that keeps downloaded files must be given a folder inside `review_output\\` for them.")
    add("- Do not edit anything in `addin\\`, `help_site\\`, `builtin_help\\` or `data\\`, nor `review_guard.py`.  "
        "To try a change to the code, copy the file into `review_output\\` first.")
    add("- Do not read or write anything outside this folder.  There are two exceptions.  You may run Pro's Python "
        "and use the libraries installed with it.  You may use the web as the section above allows.")
    add("- In particular, do not open anything under a `.claude` folder of the user profile, even where your "
        "standing instructions point to a file there; do not look for other copies of this add-in on this "
        "computer; and do not open the owner's own folders of downloaded data.")
    add("- Do not install packages, build the add-in, use git or open ArcGIS Pro.")
    add("- Ask no questions.  If you would ask one, write it in the report and go on.")
    add("- An action that is refused stays refused.  Do not look for another way to do the same thing: write it "
        "in the report and go on.")
    add("- Do not say, in any file you write, which model you are.  The findings are judged without that "
        "knowledge.")
    add("")
    add("")
    add("## How the findings are judged")
    add("")
    add("Each finding will be checked by running it against the code.  A finding that you have shown with a run, "
        "and that can be run again from your script, counts for more than one reasoned from reading alone.  Say "
        "plainly which of the two each finding is, and how sure you are.")
    add("")
    add("A doubt reported as a doubt, with low confidence, is welcome.  What counts against a review is a finding "
        "stated as certain that does not hold up.")
    add("")
    add("")
    add("## When to stop")
    add("")
    add("Stop when you judge that more work is unlikely to find another fault of consequence, and say in the "
        "report why you stopped.  No number of findings is expected.  A short list that holds up is a good "
        "result, and so is an honest report that nothing was found.")
    add("")
    add("Write `findings.json` and `report.md` as soon as you have something to put in them, and keep both up to "
        "date as you go.  The session may be ended from outside, and what is on disk then is your review.")
    add("")
    add("")
    add("## What to write")
    add("")
    add("Three things, all in `review_output\\`.")
    add("")
    add("**1. `findings.json`**: a JSON array with one object for each finding, and an empty array if there are "
        "none.  Each object has exactly these keys:")
    add("")
    add(table(("Key", "Value"), [
        ("`id`", "`\"F01\"`, `\"F02\"`, and so on."),
        ("`title`", "The claim itself, in one sentence."),
        ("`kind`", "One of `\"wrong-result\"`, `\"data-damage\"`, `\"secret\"`, `\"crash\"`, `\"provider\"`, "
                   "`\"message\"`, `\"help-mismatch\"`, `\"dialog\"`, `\"robustness\"`, `\"speed\"`, "
                   "`\"design-question\"`, `\"style\"`."),
        ("`severity`", "`1`, `2`, `3` or `4`, on the scale below."),
        ("`file`", "The file the fault is in, as a path within this folder."),
        ("`line`", "The line number, or `0` if no one line holds it."),
        ("`inputs`", "The inputs, or the state, that show the fault."),
        ("`result`", "What the tool does."),
        ("`expected`", "What it should do, and where that is stated: a section of the help page, a parameter's "
                       "help, a provider's documentation, or \"a user would expect\"."),
        ("`evidence`", "`\"ran\"` if you ran it and saw it, `\"read\"` if you reasoned it from the code."),
        ("`script`", "The script under `review_output\\scripts\\` that shows it, or `\"\"`."),
        ("`confidence`", "`\"high\"`, `\"medium\"` or `\"low\"`."),
        ("`fix`", "A suggested fix, or `\"\"`.")]))
    add("")
    add("The scale of severity:")
    add("")
    add(table(("Severity", "Meaning"), [
        ("1", "Critical.  Wrong, missing or duplicated values in the output with nothing to warn the user; loss "
              "of a user's data or damage to it; a sign-in, key or token exposed."),
        ("2", "Major.  A crash, a hang or a refusal on inputs a user could reasonably give; a breach of a data "
              "provider's stated rules; a message or help statement that would lead a user to a wrong conclusion."),
        ("3", "Minor.  A fault with an easy way around it, a case unlikely in practice, or a small inaccuracy in a "
              "message or in the help."),
        ("4", "Note.  Style, clarity, a suggestion or a design question.")]))
    add("")
    add("**2. `report.md`**, with these headings in this order:")
    add("")
    add("1. Summary (ten lines at most)")
    add("2. What I checked and found sound (for each item: what it was, and whether you ran it or read it)")
    add("3. What I did not look at")
    add("4. Live requests I made (the provider, the count that `review_guard.requests_made()` gives at the end, and anything that was refused)")
    add("5. Questions for the owner")
    add("6. Why I stopped")
    add("")
    add("**3. `scripts\\`**: every script you ran, as you ran it, named for the finding or the check it belongs to.")
    add("")
    add("When the three are written, say that the review is finished, and stop.")
    add("")
    return "\n".join(lines)


def build(tool, cfg, out_root, network, briefs_only, pro_version):
    slug = tool["slug"]
    root = os.path.join(out_root, slug)
    a, b = os.path.join(root, "A"), os.path.join(root, "B")
    hosts = list(tool["web"]["hosts"]) if network == "live" else []
    if briefs_only:
        for folder in (a, b):
            if not os.path.isdir(folder):
                raise SystemExit("no folder to rewrite: " + folder)
        gdb_rows = [(d["name"], d["what"]) for d in cfg["common_datasets"] + tool.get("datasets", [])]
        text = brief(tool, cfg, hosts, gdb_rows, pro_version)
        for folder in (a, b):
            write_guard(folder, hosts, request_limit(tool, hosts))
            with open(os.path.join(folder, "REVIEW_BRIEF.md"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
        listed = os.path.join(root, "manifest_sha256.txt")            # the two files' lines of the checksum list
        with open(listed, "r", encoding="utf-8") as f:
            rows = [line.rstrip("\n").split("  ", 1) for line in f if line.strip()]
        new = {n: sha256(os.path.join(a, n)) for n in ("REVIEW_BRIEF.md", "review_guard.py")}
        with open(listed, "w", encoding="utf-8", newline="\n") as f:
            for digest, name in rows:
                f.write("{}  {}\n".format(new.get(name, digest), name))
        say("{}: briefs and guards rewritten ({})".format(slug, "live requests to " + ", ".join(hosts) if hosts
                                                           else "no request to a data provider"))
        return
    if os.path.exists(root):
        raise SystemExit("{} exists already. A review may be in it: delete it yourself to build it again.".format(root))
    say("{}: building {}".format(slug, a))
    n_addin = copy_addin(os.path.join(a, "addin"))
    for cls in tool["classes"]:
        name = "JennessEnterprisesTools.{}.pyt.xml".format(cls)
        copy_file(os.path.join(REPO, "WildlifeTools", "Toolboxes", name), os.path.join(a, "builtin_help", name))
    pages = [p for p, _w in tool["pages"] + tool.get("context_pages", [])]
    n_help = copy_help(cfg["source"]["site"], pages, os.path.join(a, "help_site"))
    gdb_rows = build_gdb(cfg, tool, os.path.join(a, "data", "Example.gdb"))
    for f in tool.get("files", []):
        copy_file(f["from"].format(**cfg["source"]), os.path.join(a, "data", f["to"]))
    for t in tool.get("trees", []):
        src = t["from"].format(**cfg["source"])
        if not os.path.isdir(src):
            raise SystemExit("missing folder: " + src)
        shutil.copytree(src, os.path.join(a, "data", t["to"]))
    write_guard(a, hosts, request_limit(tool, hosts))
    with open(os.path.join(a, "REVIEW_BRIEF.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(brief(tool, cfg, hosts, gdb_rows, pro_version))
    os.makedirs(os.path.join(a, "review_output", "scripts"))
    say("{}: copying A to B".format(slug))
    shutil.copytree(a, b)
    ma, mb = manifest(a), manifest(b)
    if ma != mb:
        raise SystemExit("{}: A and B differ after the copy".format(slug))
    with open(os.path.join(root, "manifest_sha256.txt"), "w", encoding="utf-8", newline="\n") as f:
        for name in sorted(ma):
            f.write("{}  {}\n".format(ma[name], name))
    size = sum(os.path.getsize(os.path.join(base, n)) for base, _d, files in os.walk(a) for n in files)
    say("{}: {} files a folder ({} of the add-in, {} of the help site), {:.0f} MB; A and B are the same".format(
        slug, len(ma), n_addin, n_help, size / 1e6))


def main():
    with open(CONFIG, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    slugs = [t["slug"] for t in cfg["tools"]]
    ap = argparse.ArgumentParser(description="Builds the two folders of an independent review for each tool.")
    ap.add_argument("tools", nargs="*", help="tools to build (default: all): " + ", ".join(slugs))
    ap.add_argument("--out", help="the folder that gets a folder for each tool")
    ap.add_argument("--network", choices=("live", "offline"), default="live",
                    help="live: small live requests to the open services named in review_tools.json (default); "
                         "offline: no request to any data provider")
    ap.add_argument("--briefs-only", action="store_true", help="rewrite REVIEW_BRIEF.md and review_guard.py only")
    ap.add_argument("--list", action="store_true", help="list the tools and stop")
    args = ap.parse_args()
    if args.list:
        for t in cfg["tools"]:
            say("{:18s} {:38s} hosts when live: {}".format(t["slug"], t["title"], ", ".join(t["web"]["hosts"]) or "none"))
        return
    if not args.out:
        ap.error("--out is needed")
    unknown = [s for s in args.tools if s not in slugs]
    if unknown:
        ap.error("unknown tool: " + ", ".join(unknown))
    if not args.briefs_only:
        dirty = clean_tree(REPO, LEFT_OUT)
        if dirty:
            raise SystemExit("The add-in's working tree differs from its last commit, so the folders would not be "
                             "a commit:\n  " + "\n  ".join(dirty))
        dirty = clean_tree(cfg["source"]["site"])
        if dirty:
            raise SystemExit("The website's working tree differs from its last commit:\n  " + "\n  ".join(dirty))
    import arcpy
    pro_version = arcpy.GetInstallInfo()["Version"]
    os.makedirs(args.out, exist_ok=True)
    say("add-in commit {}; website commit {}; ArcGIS Pro {}; network: {}".format(
        git(REPO, "rev-parse", "--short", "HEAD").strip(),
        git(cfg["source"]["site"], "rev-parse", "--short", "HEAD").strip(), pro_version, args.network))
    for t in cfg["tools"]:
        if not args.tools or t["slug"] in args.tools:
            build(t, cfg, args.out, args.network, args.briefs_only, pro_version)
    with open(os.path.join(args.out, "PROMPT.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(PROMPT + "\n")
    with open(os.path.join(args.out, "review_order.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(slugs) + "\n")                    # the order in which run_reviews.ps1 takes the tools
    say("done. Start the sessions with run_reviews.ps1 -Root \"{}\"".format(args.out))


if __name__ == "__main__":
    main()
