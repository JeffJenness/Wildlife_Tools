# -*- coding: utf-8 -*-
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

"""A table written as comma-separated text (.csv).

Jeff, 2 December 2026: "I want tools that output tables to create .CSV files if the user types that and if
they specify a folder ... Then we can have the tool load the CSV file as a table." His four decisions: a value
that could not be worked out is an EMPTY CELL (not the -999 of a dBASE table); columns keep their names at FULL
LENGTH; the types of the columns go into the folder's schema.ini, in a section of the table's own, every other
section left as it is; only .csv is written, and .txt and other endings are refused with a sentence.

1. The names: which paths are a .csv table, a dBASE table, or refused.
2. The file itself (mahalanobis.table_to_csv): its bytes, and what ArcGIS reads back from it.
3. The folder's schema.ini: the table's own section is put in or replaced, the others are left as they are.
4. A file that cannot be replaced, and what is left behind.
5. The dialog of every tool that writes a table, with REAL ArcGIS parameters.
6. Each tool run through arcpy with a .csv output, from a COPY of the toolbox (never the source), and its
   table compared cell by cell with the one the same run writes to a geodatabase. (Summarize PRISM Data for
   Features and Load Burn Severity Bundle are run in their own suites, which have their data.)

Run with Pro's Python:
  "C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe" -X utf8 -B csv_tables_test.py
"""
import datetime
import importlib.machinery
import importlib.util
import os
import shutil
import stat
import sys
import tempfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLBOXES = os.path.join(HERE, "..", "WildlifeTools", "Toolboxes")
import arcpy  # noqa: E402
from osgeo import gdal, osr  # noqa: E402

arcpy.env.overwriteOutput = True
work = tempfile.mkdtemp(prefix="csv_tables_")
passed = failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
    print("%s %s%s" % ("PASS" if cond else "FAIL", name, ("  [%s]" % (detail,)) if (detail != "" and not cond) else ""))


# a COPY of the toolbox, as every test that runs or loads it uses
copy_dir = os.path.join(work, "Toolboxes_copy")
shutil.copytree(TOOLBOXES, copy_dir, ignore=shutil.ignore_patterns("__pycache__"))
pyt_copy = os.path.join(copy_dir, "JennessEnterprisesTools.pyt")
sys.path.insert(0, copy_dir)
loader = importlib.machinery.SourceFileLoader("jenness_pyt_copy", pyt_copy)
spec = importlib.util.spec_from_loader("jenness_pyt_copy", loader)
pyt = importlib.util.module_from_spec(spec)
loader.exec_module(pyt)
import mahalanobis as MH  # noqa: E402    (the copy's)

gdb = arcpy.management.CreateFileGDB(work, "data.gdb").getOutput(0)
folder = os.path.join(work, "my tables")              # a space in the FOLDER's name is no fault
os.makedirs(folder)


def in_memory():
    """The tables a .csv was built in that are still in the memory workspace."""
    was = arcpy.env.workspace
    arcpy.env.workspace = "memory"
    try:
        return list(arcpy.ListTables("csv_*") or [])
    finally:
        arcpy.env.workspace = was


def read(table, names=None):
    """(the column names, the rows) of a table, without its object ID."""
    names = names or [f.name for f in arcpy.ListFields(table) if f.type != "OID"]
    with arcpy.da.SearchCursor(table, names) as cur:
        return names, [tuple(r) for r in cur]


def same_cell(a, b, tol=1e-12):
    if a in (None, "") or b in (None, ""):
        return a in (None, "") and b in (None, "")       # an empty text and no text are one empty cell
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(a)), abs(float(b)))
    return a == b


def differences(rows_a, rows_b):
    out = []
    if len(rows_a) != len(rows_b):
        return ["%d rows against %d" % (len(rows_a), len(rows_b))]
    for i, (ra, rb) in enumerate(zip(rows_a, rows_b)):
        for j, (a, b) in enumerate(zip(ra, rb)):
            if not same_cell(a, b):
                out.append((i, j, a, b))
    return out[:4]


# ---- 1. the names ------------------------------------------------------------------------------------------
t = os.path.join(folder, "t")
check("a .csv table is a name ending .csv in a plain folder, in capitals or with forward slashes too; in a "
      "geodatabase or the memory workspace, or with no folder, it is not",
      MH.is_csv_table(t + ".csv") and MH.is_csv_table(t + ".CSV") and MH.is_csv_table((t + ".csv").replace("\\", "/"))
      and not any(MH.is_csv_table(x) for x in (os.path.join(gdb, "t.csv"), "memory\\t.csv", "t.csv", t + ".dbf", t,
                                               t + ".csv.dbf", "", None)))
check("a table in a folder gets .dbf unless it is a .csv, which keeps its name",
      MH.dbf_table_path(t) == t + ".dbf" and MH.dbf_table_path(t + ".csv") == t + ".csv"
      and MH.dbf_table_path(t + ".dbf") == t + ".dbf" and MH.dbf_table_path(os.path.join(gdb, "t")) == os.path.join(gdb, "t"),
      (MH.dbf_table_path(t), MH.dbf_table_path(t + ".csv")))
check("which tables are dBASE tables (no NULL, ten letters to a name): a folder table that is not a .csv",
      MH.is_dbf_table(t) and MH.is_dbf_table(t + ".dbf")
      and not any(MH.is_dbf_table(x) for x in (t + ".csv", os.path.join(gdb, "t"), "memory\\t")))
said = MH.folder_table_ending_problem(t + ".txt") or ""
check("a table in a folder under another ending is refused with a sentence that names .dbf and .csv: .txt, .xlsx, "
      "a dot in the name; not .dbf, .csv, no ending, a geodatabase, memory, or a path with a model's variable",
      "t.txt" in said and ".dbf" in said and ".csv" in said and "geodatabase" in said
      and all(MH.folder_table_ending_problem(x) for x in (t + ".xlsx", t + ".TXT", os.path.join(folder, "v1.2")))
      and not any(MH.folder_table_ending_problem(x) for x in (
          t, t + ".dbf", t + ".csv", t + ".CSV", os.path.join(gdb, "t.txt"), "memory\\t.txt", "t.txt",
          "%scratchFolder%\\t.txt", "", None)), said)
check("a space in a .csv table's own name is refused as in any folder table, with the name that would do",
      "my_table would do" in (MH.folder_table_name_problem(os.path.join(folder, "my table.csv")) or "")
      and MH.folder_table_name_problem(os.path.join(folder, "plain.csv")) is None,
      MH.folder_table_name_problem(os.path.join(folder, "my table.csv")))
check("a period inside a folder table's own name is refused in the same words under .dbf (ArcGIS cannot make "
      "a.b.dbf) and under .csv, with the name that would do; the period of the ending itself is none",
      "a.b is not a name" in (MH.folder_table_name_problem(os.path.join(folder, "a.b.dbf")) or "")
      and "a_b would do" in (MH.folder_table_name_problem(os.path.join(folder, "a.b.dbf")) or "")
      and "v1_2 would do" in (MH.folder_table_name_problem(os.path.join(folder, "v1.2.csv")) or "")
      and "my_t_1 would do" in (MH.folder_table_name_problem(os.path.join(folder, "my t.1.CSV")) or "")
      and not any(MH.folder_table_name_problem(os.path.join(folder, x))
                  for x in ("plain.dbf", "plain.CSV", "plain", "t.txt")),
      MH.folder_table_name_problem(os.path.join(folder, "a.b.dbf")))
said_gdb = MH.container_table_name_problem(os.path.join(gdb, "t.csv")) or ""
said_mem = MH.container_table_name_problem("memory\\t.csv") or ""
check("name.csv in a geodatabase or in the memory workspace, where ArcGIS lets the name through and then cannot "
      "make the table, is refused with a sentence that sends comma-separated text to a folder; any other name "
      "with a period is refused there too; not a name without one, a table in a folder (one named memory or "
      "My.gdb_exports too), an enterprise geodatabase, a bare name, or a path with a model's variable",
      "t.csv" in said_gdb and "written to a folder" in said_gdb and "a geodatabase" in said_gdb
      and "t.csv" in said_mem and "written to a folder" in said_mem and "the memory workspace" in said_mem
      and "period" in (MH.container_table_name_problem(os.path.join(gdb, "a.b")) or "")
      and "period" in (MH.container_table_name_problem("in_memory/a.b") or "")
      and bool(MH.container_table_name_problem(os.path.join(gdb, "T.CSV").replace("\\", "/")))
      and bool(MH.container_table_name_problem(os.path.join(gdb, "t.csv") + "\\"))
      and bool(MH.container_table_name_problem(os.path.join(gdb, "a_dataset", "t.csv")))
      and not any(MH.container_table_name_problem(x) for x in (
          os.path.join(gdb, "t"), "memory\\t", t + ".csv", t + ".dbf", "C:\\conn\\prod.sde\\gis.owner.table",
          "t.csv", "%scratchGDB%\\t.csv", os.path.join(work, "memory", "t.csv"),
          os.path.join(work, "My.gdb_exports", "t.csv"), "", None)), (said_gdb, said_mem))
check("a separator typed after a table's name is taken off: tables\\t\\ is the table t.dbf, not a table named "
      ".dbf in a folder t; a folder, a geodatabase, a drive or the memory workspace given by itself is left as "
      "it is, and so is a path with a model's variable",
      MH.dbf_table_path(t + "\\") == t + ".dbf" and MH.dbf_table_path(t + ".dbf/") == t + ".dbf"
      and MH.dbf_table_path(t + ".csv\\") == t + ".csv"
      and MH.dbf_table_path(os.path.join(gdb, "t") + "\\") == os.path.join(gdb, "t")
      and MH.TableTarget(t + ".csv\\").final == t + ".csv" and MH.TableTarget(t + "\\").final == t + ".dbf"
      and MH.without_trailing_separator(t + "\\") == t and MH.without_trailing_separator(t + ".csv/") == t + ".csv"
      and MH.without_trailing_separator(os.path.join(gdb, "t") + "\\") == os.path.join(gdb, "t")
      and MH.without_trailing_separator("memory\\t\\") == "memory\\t"
      and not any(MH.without_trailing_separator(x) for x in (
          t, folder + "\\", gdb + "\\", "memory\\", "C:\\", "%scratchFolder%\\t\\", "", None)),
      (MH.dbf_table_path(t + "\\"), MH.without_trailing_separator(t + "\\")))
MH.discard_unfinished_tables()                    # (the two targets just made wrote nothing)
nowhere = os.path.join(work, "a folder that is not there")
check("a table asked for in a folder that is not there: a sentence for the dialog's warning, for a .csv and a "
      "dBASE table alike; none for a folder that is there, a geodatabase, or a path with a model's variable",
      "does not exist" in (MH.folder_table_missing_folder(os.path.join(nowhere, "t.csv")) or "")
      and nowhere in (MH.folder_table_missing_folder(os.path.join(nowhere, "t.dbf")) or "")
      and not any(MH.folder_table_missing_folder(x) for x in (
          t + ".csv", t + ".dbf", t, os.path.join(gdb, "t"), "memory\\t", "%scratchFolder%\\t.csv", "", None)),
      MH.folder_table_missing_folder(os.path.join(nowhere, "t.csv")))
about_to = MH.folder_table_missing_folder(os.path.join(nowhere, "t.csv"), running=True) or ""
check("and for a run about to begin the sentence is the one of a run that cannot go on: the table cannot be "
      "written, the folder does not exist",
      "t.csv cannot be written: the folder" in about_to and nowhere in about_to and "does not exist" in about_to
      and MH.folder_table_missing_folder(t + ".csv", running=True) is None, about_to)
iz = os.path.join("D:\\", "\u0130zmir")                    # a capital dotted I: two characters in lower case
check("where a geodatabase ends is found in the path AS WRITTEN: under a folder named with a capital dotted I the "
      "cut is not a letter late, so the folder for a layer file is the one that holds the geodatabase and the "
      "dataset's name is whole; a folder merely named like a geodatabase has no end; the search is blind to case",
      len(iz.lower()) == len(iz) + 1
      and MH.container_end(os.path.join(iz, "x.gdb", "fds")) == len(os.path.join(iz, "x.gdb"))
      and MH.container_end(os.path.join(iz, "X.GDB")) == len(os.path.join(iz, "X.GDB"))
      and MH.container_end(os.path.join(iz, "conn.SDE", "owner.t")) == len(os.path.join(iz, "conn.SDE"))
      and MH.container_end(os.path.join(iz, "My.gdb_exports", "t")) == -1 and MH.container_end("") == -1
      and MH.container_end(os.path.join(iz, "a.gdb", "b.gdb", "t")) == len(os.path.join(iz, "a.gdb", "b.gdb"))
      and MH.lyrx_dir_for(os.path.join(iz, "x.gdb", "fds")) == iz and MH.lyrx_dir_for(os.path.join(iz, "x.gdb")) == iz
      and MH.lyrx_dir_for(os.path.join(iz, "pack.gpkg")) == iz
      and MH.split_gdb_dataset(os.path.join(iz, "x.gdb", "dem")) == (os.path.join(iz, "x.gdb"), "dem")
      and MH.split_gdb_dataset(os.path.join(iz, "x.gdb", "fds", "dem")) == (os.path.join(iz, "x.gdb"), "fds\\dem")
      and MH.split_gdb_dataset(os.path.join(iz, "x.gdb")) is None
      and MH.split_gdb_dataset(os.path.join(iz, "My.gdb_exports", "dem")) is None,
      (MH.container_end(os.path.join(iz, "x.gdb", "fds")), len(os.path.join(iz, "x.gdb")),
       MH.lyrx_dir_for(os.path.join(iz, "x.gdb", "fds")), MH.split_gdb_dataset(os.path.join(iz, "x.gdb", "dem"))))
one_file = [os.path.join(work, n_) for n_ in ("p.gpkg", "p.GPKG", "s.sqlite", "m.geodatabase")]
check("a table of a database kept in one file, asked for as ArcGIS itself lists it (main.name), is the table "
      "name: Create Table given main.name makes a table called main. Elsewhere the name is left as it is",
      all(MH.one_file_database_table(os.path.join(d_, "main.t")) == os.path.join(d_, "t")
          and MH.one_file_database_table(os.path.join(d_, "MAIN.t")) == os.path.join(d_, "t")
          and MH.one_file_database_table(os.path.join(d_, "t")) == os.path.join(d_, "t")
          and MH.one_file_database_table(os.path.join(d_, "main.")) == os.path.join(d_, "main.")
          and MH.one_file_database_table(os.path.join(d_, "maintenance")) == os.path.join(d_, "maintenance")
          and MH.TableTarget(os.path.join(d_, "main.t")).build == os.path.join(d_, "t")
          and MH.TableTarget(os.path.join(d_, "main.t")).final == os.path.join(d_, "t") for d_ in one_file)
      and MH.one_file_database_table(os.path.join(gdb, "main.t")) == os.path.join(gdb, "main.t")
      and MH.one_file_database_table(os.path.join(folder, "main.dbf")) == os.path.join(folder, "main.dbf")
      and MH.one_file_database_table(os.path.join(folder, "main.csv")) == os.path.join(folder, "main.csv"),
      [MH.one_file_database_table(os.path.join(d_, "main.t")) for d_ in one_file])
check("a table in a mobile geodatabase is no dBASE table, as one in a GeoPackage or an SQLite database is none: no "
      ".dbf on its name, NULL where there is no value",
      all(MH.dbf_table_path(os.path.join(d_, "w1")) == os.path.join(d_, "w1")
          and not MH.is_dbf_table(os.path.join(d_, "w1")) and not MH.TableTarget(os.path.join(d_, "w1")).is_dbf
          and not MH.is_shapefile_target(os.path.join(d_, "w1")) for d_ in one_file)
      and MH.is_dbf_table(os.path.join(folder, "w1")),
      [MH.dbf_table_path(os.path.join(d_, "w1")) for d_ in one_file])
said_one_file = {(d_, n_): MH.container_table_name_problem(os.path.join(d_, n_)) or ""
                 for d_ in one_file for n_ in ("t.csv", "T.CSV", "t.dbf", "main.t.csv", "t", "main.t", "csv", "main.t_dbf",
                                               "main.csv", "MAIN.dbf")}
check("name.csv or name.dbf in a database kept in one file is refused beforehand with the sentence that sends it "
      "to a folder, and the kind of database is named; a table named plainly, or as ArcGIS lists it (main.name), "
      "is not refused",
      all(("is written to a folder" in said_one_file[(d_, n_)] and n_ in said_one_file[(d_, n_)])
          for d_ in one_file for n_ in ("t.csv", "T.CSV", "t.dbf", "main.t.csv"))
      and all(said_one_file[(d_, n_)] == "" for d_ in one_file
              for n_ in ("t", "main.t", "csv", "main.t_dbf", "main.csv", "MAIN.dbf"))
      and "Comma-separated text (.csv)" in said_one_file[(one_file[0], "t.csv")]
      and "a GeoPackage" in said_one_file[(one_file[0], "t.csv")]
      and "a GeoPackage" in said_one_file[(one_file[1], "t.csv")]
      and "A dBASE table (.dbf)" in said_one_file[(one_file[2], "t.dbf")]
      and "an SQLite database" in said_one_file[(one_file[2], "t.dbf")]
      and "a mobile geodatabase" in said_one_file[(one_file[3], "t.csv")]
      and "take .dbf off" in said_one_file[(one_file[3], "t.dbf")],
      [said_one_file[(one_file[0], "t.csv")], said_one_file[(one_file[3], "t.dbf")], said_one_file[(one_file[0], "main.t")]])
plain_folder = os.path.join(work, "exports.gpkg")                # a FOLDER that is merely named like a GeoPackage
os.makedirs(plain_folder)
check("a plain folder merely named like a GeoPackage is a folder: t.dbf and t.csv in it are not told they are in a "
      "GeoPackage (t.dbf was written there before the name check knew such databases, and is again)",
      MH.container_table_name_problem(os.path.join(plain_folder, "t.dbf")) is None
      and MH.container_table_name_problem(os.path.join(plain_folder, "t.csv")) is None
      and "a GeoPackage" in (MH.container_table_name_problem(os.path.join(work, "no_such.gpkg", "t.dbf")) or ""),
      (MH.container_table_name_problem(os.path.join(plain_folder, "t.dbf")),
       MH.container_table_name_problem(os.path.join(work, "no_such.gpkg", "t.dbf"))))
check("a path that ends in a line break does not end in a geodatabase",
      MH.container_end("C:\\d\\x.gdb\n") == -1 and MH.container_end("C:\\d\\x.gdb") == 10,
      (MH.container_end("C:\\d\\x.gdb\n"), MH.container_end("C:\\d\\x.gdb")))
check("one cell: no value, and a number that is no number, are an empty cell; numbers are written at their shortest",
      MH._csv_cell(None, "Double") == "" and MH._csv_cell(float("nan"), "Double") == ""
      and MH._csv_cell(float("inf"), "Double") == "" and MH._csv_cell(None, "String") == ""
      and MH._csv_cell(0.1, "Double") == "0.1" and MH._csv_cell(1e-05, "Double") == "1e-05"
      and MH._csv_cell(7, "Integer") == "7" and MH._csv_cell(12345678901234, "BigInteger") == "12345678901234"
      and MH._csv_cell("two\r\nlines", "String") == "two lines"
      and MH._csv_cell(datetime.datetime(2026, 12, 2, 18, 30, 5), "Date") == "2026-12-02 18:30:05")

# ---- 2. the file itself -------------------------------------------------------------------------------------
LONG = "A_Column_Name_Of_More_Than_Ten_Letters"
src = arcpy.management.CreateTable("memory", "test_source_of_csv").getOutput(0)
arcpy.management.AddFields(src, [["Site", "TEXT", "", 40], ["Code", "TEXT", "", 12], ["N", "LONG"], ["Small", "SHORT"],
                                 ["Big", "BIGINTEGER"], ["X", "DOUBLE"], ["F", "FLOAT"], ["Seen", "DATE"],
                                 ["Day", "DATEONLY"], [LONG, "DOUBLE"]])
COLS = ["Site", "Code", "N", "Small", "Big", "X", "F", "Seen", "Day", LONG]
ROWS = [
    ("caf\u00e9, \"north\"", "00123", 5, 7, 12345678901234, 0.1, 1.5, datetime.datetime(2026, 12, 2, 18, 30, 5),
     datetime.date(2026, 12, 2), 2.5),
    (None, None, None, None, None, None, None, None, None, None),
    ("two\nlines", "A", -5, -3, -6, 1e-05, 0.25, datetime.datetime(1999, 1, 1), datetime.date(1999, 1, 1), -1.234e-06),
    ("x", "", 0, 0, 0, 1.5e+20, -2.0, datetime.datetime(2020, 2, 29, 23, 59, 59), datetime.date(2020, 2, 29),
     0.30000000000000004),
]
with arcpy.da.InsertCursor(src, COLS) as ins:
    for row in ROWS:
        ins.insertRow(row)
out_csv = os.path.join(folder, "caf\u00e9_sites.csv")
n_rows = MH.table_to_csv(src, out_csv)
raw = open(out_csv, "rb").read()
text = raw[3:].decode("utf-8")
lines = text.split("\r\n")
check("the file: UTF-8 with a byte order mark, lines that end CR LF, a first line of column names with no object "
      "ID, the long name at full length, and a line for each row",
      n_rows == 4 and raw[:3] == b"\xef\xbb\xbf" and "\n" not in text.replace("\r\n", "") and lines[-1] == ""
      and lines[0] == ",".join(COLS) and len(lines) == 6, (n_rows, raw[:3], lines[0]))
check("the file: text with a comma or a quotation mark is quoted, a code with leading zeros is as written, numbers "
      "are at their shortest, a date is year-month-day with its time, no value is an empty cell, and a line break "
      "inside a text is a space",
      lines[1] == "\"caf\u00e9, \"\"north\"\"\",00123,5,7,12345678901234,0.1,1.5,2026-12-02 18:30:05,2026-12-02,2.5"
      and lines[2] == ",,,,,,,,,"
      and lines[3] == "two lines,A,-5,-3,-6,1e-05,0.25,1999-01-01 00:00:00,1999-01-01,-1.234e-06"
      and lines[4].startswith("x,,0,0,0,1.5e+20,-2.0,2020-02-29 23:59:59,2020-02-29,0.30000000000000004"), lines[1:5])
got_fields = [(f.name, f.type, f.length if f.type == "String" else None) for f in arcpy.ListFields(out_csv)]
check("ArcGIS reads the columns as the types the table had (the date alone as text): the folder's schema.ini says "
      "which, and no object ID is made up",
      got_fields == [("Site", "String", 40), ("Code", "String", 12), ("N", "Integer", None), ("Small", "SmallInteger", None),
                     ("Big", "BigInteger", None), ("X", "Double", None), ("F", "Single", None), ("Seen", "Date", None),
                     ("Day", "String", 40), (LONG, "Double", None)]
      and not arcpy.Describe(out_csv).hasOID, got_fields)
_n, back = read(out_csv, COLS)
want = [ROWS[0][:8] + ("2026-12-02", 2.5), ROWS[1], ("two lines",) + ROWS[2][1:8] + ("1999-01-01", -1.234e-06),
        ROWS[3][:8] + ("2020-02-29", 0.30000000000000004)]
check("ArcGIS reads the values back: the accents, the code 00123 as text, every number exactly (17 digits too), "
      "the dates, and NULL for every empty cell",
      not differences(back, want) and back[1] == (None,) * 10 and back[0][1] == "00123"
      and back[3][9] == 0.30000000000000004 and back[0][0] == "caf\u00e9, \"north\"", differences(back, want))
ini = open(os.path.join(folder, "schema.ini"), "rb").read().decode("utf-8")
check("schema.ini: a section named for the file, comma-delimited with a header line, a line for each column in "
      "ArcGIS's own words, and NO CharacterSet line (with one ArcGIS cannot open the table)",
      "[caf\u00e9_sites.csv]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=Site Text Width 40\r\n"
      "Col2=Code Text Width 12\r\nCol3=N Long\r\nCol4=Small Short\r\nCol5=Big LongLong\r\nCol6=X Double\r\n"
      "Col7=F Single\r\nCol8=Seen DateTime\r\nCol9=Day Text Width 40\r\nCol10=%s Double\r\n" % LONG == ini
      and "characterset" not in ini.lower(), ini)

# ---- 3. the folder's schema.ini belongs to every text file in it --------------------------------------------
shared = os.path.join(work, "shared folder")
os.makedirs(shared)
THEIRS = ("[\u00e9t\u00e9.csv]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=a Long\r\n"
          "[notes.txt]\r\nFormat=TabDelimited\r\nColNameHeader=False\r\n").encode("cp1252")
MINE_OLD = "[T.CSV]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=old Long\r\nCol2=older Long\r\n".encode("cp1252")
AFTER = "[zz.csv]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=z Double".encode("cp1252")     # no line end
open(os.path.join(shared, "schema.ini"), "wb").write(THEIRS + MINE_OLD + AFTER)
MH.table_to_csv(src, os.path.join(shared, "t.csv"))
now = open(os.path.join(shared, "schema.ini"), "rb").read()
check("a schema.ini that was there keeps every other section byte for byte and its own encoding (here the "
      "computer's code page, with accents); the table's section, under whatever capitals, is replaced, not added to",
      now.startswith(THEIRS + AFTER + b"\r\n[t.csv]\r\nFormat=CSVDelimited\r\n") and b"old Long" not in now
      and now.lower().count(b"[t.csv]") == 1 and now.count(b"Col1=Site Text Width 40") == 1, now[:400])
MH.table_to_csv(src, os.path.join(shared, "t.csv"))
check("written again: still one section for the table, and the others as they were",
      open(os.path.join(shared, "schema.ini"), "rb").read() == now)
marked = os.path.join(work, "marked folder")
os.makedirs(marked)
open(os.path.join(marked, "schema.ini"), "wb").write(b"\xef\xbb\xbf[other.csv]\r\nFormat=CSVDelimited\r\n")
MH.table_to_csv(src, os.path.join(marked, "t.csv"))
now = open(os.path.join(marked, "schema.ini"), "rb").read()
check("a schema.ini that began with a byte order mark keeps it, once",
      now.startswith(b"\xef\xbb\xbf[other.csv]\r\nFormat=CSVDelimited\r\n[t.csv]\r\n") and now.count(b"\xef\xbb\xbf") == 1,
      now[:80])
check("and ArcGIS reads the table in both folders with its types",
      all([f.type for f in arcpy.ListFields(os.path.join(d_, "t.csv"))][:3] == ["String", "String", "Integer"]
          for d_ in (shared, marked)))

# A schema.ini saved as "Unicode" (UTF-16 with its mark), which ArcGIS reads. The table's section was put after
# it in single bytes: unreadable, and the table's types were lost with no word said.
THEIRS_16 = "[été.csv]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=a Long\r\n"
for mark_, enc_ in ((b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
    wide = os.path.join(work, "a %s folder" % enc_)
    os.makedirs(wide)
    open(os.path.join(wide, "schema.ini"), "wb").write(mark_ + THEIRS_16.encode(enc_))
    MH.table_to_csv(src, os.path.join(wide, "t.csv"))
    now = open(os.path.join(wide, "schema.ini"), "rb").read()
    try:
        read_16 = now[len(mark_):].decode(enc_)
    except UnicodeDecodeError as e_:
        read_16 = "NOT %s: %s" % (enc_, e_)
    check("a schema.ini in %s keeps its mark, its encoding and the section that was there, and the table's "
          "section is written in that encoding after it" % enc_,
          now.startswith(mark_ + THEIRS_16.encode(enc_)) and now.count(mark_) >= 1 and len(now) % 2 == 0
          and read_16.startswith(THEIRS_16 + "[t.csv]\r\nFormat=CSVDelimited\r\nColNameHeader=True\r\nCol1=Site Text Width 40\r\n")
          and read_16.count("[t.csv]") == 1, read_16[:200])
    if enc_ == "utf-16-le":
        # (the types alone do not tell: ArcGIS works the same three out from these values with no schema.ini
        # at all, as the second reader found. The WIDTHS of the text columns come from schema.ini only.)
        seen_16 = [(f.type, f.length) for f in arcpy.ListFields(os.path.join(wide, "t.csv"))][:3]
        check("and ArcGIS reads the table beside such a schema.ini as the section says: text 40 and 12 letters "
              "wide, which nothing but schema.ini tells it, and the code 00123 as text",
              [x[0] for x in seen_16] == ["String", "String", "Integer"] and [x[1] for x in seen_16[:2]] == [40, 12]
              and read(os.path.join(wide, "t.csv"), ["Code"])[1][0] == ("00123",), seen_16)


class Heard(object):
    """The messages of a run."""

    def __init__(self):
        self.warnings, self.said = [], []

    def addWarningMessage(self, text):
        self.warnings.append(text)

    def addMessage(self, text):
        self.said.append(text)

    addErrorMessage = addMessage


locked = os.path.join(work, "a folder with a locked schema")
os.makedirs(locked)
LOCKED = b"[other.csv]\r\nFormat=CSVDelimited\r\n"
open(os.path.join(locked, "schema.ini"), "wb").write(LOCKED)
os.chmod(os.path.join(locked, "schema.ini"), stat.S_IREAD)
heard = Heard()
try:
    MH.table_to_csv(src, os.path.join(locked, "t.csv"), heard)
    wrote = "written"
except Exception as e_:                                          # noqa: BLE001
    wrote = "raised %s" % e_
os.chmod(os.path.join(locked, "schema.ini"), stat.S_IWRITE)
check("a schema.ini that cannot be replaced (read-only): the table is written all the same, a warning says that "
      "its types could not be recorded, the schema.ini is as it was, and no copy of it is left in the folder",
      wrote == "written" and os.path.isfile(os.path.join(locked, "t.csv")) and len(heard.warnings) == 1
      and "schema.ini" in heard.warnings[0] and open(os.path.join(locked, "schema.ini"), "rb").read() == LOCKED
      and sorted(os.listdir(locked)) == ["schema.ini", "t.csv"], (wrote, heard.warnings, sorted(os.listdir(locked))))

# ---- 4. replacing a file, and a file that cannot be replaced ------------------------------------------------
again = os.path.join(folder, "again.csv")
two = arcpy.management.CreateTable("memory", "test_two_of_csv").getOutput(0)
arcpy.management.AddFields(two, [["a", "LONG"], ["b", "LONG"]])
with arcpy.da.InsertCursor(two, ["a", "b"]) as ins:
    ins.insertRow((1, 2))
MH.table_to_csv(two, again)
open(again + ".xml", "w").write("<metadata>of the table that was there</metadata>")
first = ([f.name for f in arcpy.ListFields(again)], read(again)[1])
MH.table_to_csv(src, again)
check("a table written again under the same name with other columns: ArcGIS reads the new columns and rows, there is "
      "one section for it in schema.ini, and the metadata of the table that was there is gone",
      first == (["a", "b"], [(1, 2)]) and [f.name for f in arcpy.ListFields(again)] == COLS
      and len(read(again)[1]) == 4 and not os.path.exists(again + ".xml")
      and open(os.path.join(folder, "schema.ini"), encoding="utf-8").read().count("[again.csv]") == 1,
      (first, [f.name for f in arcpy.ListFields(again)]))

target = MH.TableTarget(again)
check("the target of a .csv: built in the memory workspace, not a dBASE table, and the file is what it gives back",
      target.is_csv and not target.is_dbf and target.build.startswith("memory\\csv_") and target.final == again
      and MH.TableTarget(again).build == target.build
      and MH.TableTarget(os.path.join(folder, "other.csv")).build != target.build, (target.build, target.final))
g = MH.TableTarget(os.path.join(gdb, "t"))
d_ = MH.TableTarget(t)
m_ = MH.TableTarget("memory\\t")
check("the target of any other table is the table itself: in a geodatabase and in memory as given, in a folder with "
      ".dbf, and only that one is a dBASE table",
      (g.build, g.final, g.is_csv, g.is_dbf) == (os.path.join(gdb, "t"),) * 2 + (False, False)
      and (d_.build, d_.final, d_.is_csv, d_.is_dbf) == (t + ".dbf",) * 2 + (False, True)
      and (m_.build, m_.final, m_.is_csv, m_.is_dbf) == ("memory\\t",) * 2 + (False, False))
arcpy.management.CreateTable("memory", os.path.basename(target.build))
arcpy.management.AddFields(target.build, [["only", "LONG"]])
with arcpy.da.InsertCursor(target.build, ["only"]) as ins:
    ins.insertRow((9,))
before = open(again, "rb").read()
held = open(again, "rb")                        # as a spreadsheet holds a file it has open
try:
    try:
        target.finish()
        refused = "it was written"
    except arcpy.ExecuteError as e:
        refused = str(e)
finally:
    held.close()
check("a file that is open in another program: the run stops with a sentence that says so, the file that was there "
      "is untouched, and nothing of the attempt is left in the folder or in memory",
      "could not be written" in refused and "open in another program" in refused and again in refused
      and open(again, "rb").read() == before and not [f for f in os.listdir(folder) if f.endswith(".writing")]
      and not arcpy.Exists(target.build), (refused, os.listdir(folder)))
arcpy.management.CreateTable("memory", os.path.basename(target.build))          # left by a run that failed midway
check("a memory table left by a run that failed is removed by the next run that writes the same file",
      arcpy.Exists(target.build) and MH.TableTarget(again).build == target.build and not arcpy.Exists(target.build))
arcpy.management.CreateTable("memory", "csv_test_left")
seen_there = list(in_memory())
arcpy.management.Delete("memory\\csv_test_left")
check("the test's own check of the memory workspace works: it finds a table that is there, and not one that is gone",
      seen_there == ["csv_test_left"] and in_memory() == [], (seen_there, in_memory()))

# a run that fails between making its table and writing it (the reader of 2 December 2026): the memory table
# stayed for as long as ArcGIS Pro was open
MH.discard_unfinished_tables()
left = MH.TableTarget(os.path.join(folder, "never_written.csv"))
arcpy.management.CreateTable("memory", os.path.basename(left.build))
done = MH.TableTarget(os.path.join(folder, "written.csv"))
arcpy.management.CreateTable("memory", os.path.basename(done.build))
arcpy.management.AddFields(done.build, [["a", "LONG"]])
done.finish()
MH.TableTarget(os.path.join(gdb, "plain_table"))                  # not a .csv: it has nothing in memory
MH.TableTarget(t + ".dbf")
was_there, pending = arcpy.Exists(left.build), list(MH._UNFINISHED_TABLES)
removed = MH.discard_unfinished_tables()
check("the memory table of a .csv that was being built and never written is on a list, and is removed when the "
      "run ends; a .csv that was written, and a table that is no .csv, are not on it",
      was_there and pending == [left.build] and removed == 1 and not arcpy.Exists(left.build)
      and MH._UNFINISHED_TABLES == [] and os.path.isfile(done.final) and in_memory() == [],
      (was_there, pending, removed, in_memory()))
kept = MH.TableTarget(os.path.join(folder, "through_a_reload.csv"))
arcpy.management.CreateTable("memory", os.path.basename(kept.build))
importlib.reload(MH)                                              # as every tool does when its run begins
check("the list outlives a reload of the module, which the tools do as a run begins",
      MH._UNFINISHED_TABLES == [kept.build] and MH.discard_unfinished_tables() == 1 and not arcpy.Exists(kept.build),
      MH._UNFINISHED_TABLES)

try:
    MH.table_to_csv(src, os.path.join(nowhere, "t.csv"))
    ended = "written"
except arcpy.ExecuteError as e_:
    ended = str(e_)
except Exception as e_:                                          # noqa: BLE001
    ended = "RAW %s: %s" % (type(e_).__name__, e_)
check("a .csv asked for in a folder that is not there: the run stops with a sentence that names the folder (it "
      "was a FileNotFoundError, and the page for errors nobody foresaw); the folder is not made",
      "could not be written" in ended and "does not exist" in ended and nowhere in ended
      and not ended.startswith("RAW") and not os.path.exists(nowhere), ended)
long_csv = os.path.join(work, "n" * 246 + ".csv")                # 250 letters; 9 more were too many for Windows
try:
    open(long_csv, "w").close()
    os.remove(long_csv)
    takes_it = True
except OSError:
    takes_it = False
try:
    MH.table_to_csv(src, long_csv)
    ended = "written"
except arcpy.ExecuteError as e_:
    ended = "a sentence: %s" % e_
except Exception as e_:                                          # noqa: BLE001
    ended = "RAW %s: %s" % (type(e_).__name__, e_)
check("a name of 250 letters: written when Windows takes a file of that name here (the file a table is written "
      "under on its way has a short name of its own, not the table's name with nine letters more), and refused "
      "with a sentence when Windows does not",
      (takes_it and ended == "written" and os.path.isfile(long_csv))
      or (not takes_it and ended.startswith("a sentence:") and "could not be written" in ended),
      (takes_it, ended[:160]))
# (the name of 250 letters tells the two apart only where Windows takes long paths; this one where it does not:
# a path of 255 letters is within the 260 of Windows, and nine letters more are not)
near_dir = os.path.join(work, "p")
os.makedirs(near_dir)
near_csv = os.path.join(near_dir, "n" * (255 - len(near_dir) - 5) + ".csv")
try:
    MH.table_to_csv(src, near_csv)
    ended = "written"
except Exception as e_:                                          # noqa: BLE001
    ended = "%s: %s" % (type(e_).__name__, e_)
check("a table whose whole path is 255 letters long is written",
      len(near_csv) == 255 and ended == "written" and os.path.isfile(near_csv), (len(near_csv), ended[:160]))
on_its_way = []
real_replace = os.replace


def watched_replace(a, b):
    on_its_way.append(os.path.basename(a))
    return real_replace(a, b)


os.replace = watched_replace
try:
    MH.table_to_csv(src, os.path.join(near_dir, "ab.csv"))
    MH.table_to_csv(src, os.path.join(near_dir, "a_table_with_a_longer_name.csv"))
finally:
    os.replace = real_replace
on_its_way = [n_ for n_ in on_its_way if n_.startswith("~")]
check("the name a table is written under on its way is never longer than 21 letters, and for a short table name "
      "it is the table's own name with nine letters more, the shorter of the two (a path that was short enough "
      "before the fix round is short enough now)",
      len(on_its_way) == 2 and on_its_way[0] == "~ab.csv.writing" and len(on_its_way[1]) == 21
      and on_its_way[1].endswith(".writing") and "longer" not in on_its_way[1], on_its_way)
check("and no file a table was written under on its way is left anywhere",
      not [f for d_ in (work, folder) for f in os.listdir(d_) if f.endswith(".writing")])

# ---- 5. the dialog of every tool that writes a table ---------------------------------------------------------
TOOLS = ["MahalanobisRaster", "MahalanobisPoints", "MahalanobisCovariance", "AspectZonalStatisticsAsTable",
         "SlopeZonalStatisticsAsTable", "WeightedSummaryStatistics", "ClassificationAccuracy",
         "LoadBurnSeverityBundle", "SummarizePRISMData", "SummarizeERA5Data", "WeatherStationData",
         "SummarizeWeatherStationData"]
wrong, n_tables = [], 0
later, n_later = [], 0


def ticked(params):
    """The Mahalanobis tools empty a table's box until its "Generate ..." box is ticked."""
    for p_ in params:
        if p_.name.startswith("gen_"):
            p_.value = True


def through_dialog(tool_, which, value):
    params_ = tool_.getParameterInfo()
    tp = pyt._output_tables(params_)[which]
    ticked(params_)
    tp.value = value
    tool_.updateParameters(params_)
    tool_.updateMessages(params_)
    return tp


for name_ in TOOLS:
    tool_ = getattr(pyt, name_)()
    for which in range(len(pyt._output_tables(tool_.getParameterInfo()))):
        n_tables += 1
        try:
            tp = through_dialog(tool_, which, os.path.join(folder, "t_%d.csv" % which))
            if tp.valueAsText != os.path.join(folder, "t_%d.csv" % which) or tp.hasError():
                wrong.append((name_, tp.name, ".csv: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(folder, "t_%d.txt" % which))
            if not (tp.hasError() and ".csv" in (tp.message or "") and tp.valueAsText.endswith(".txt")):
                wrong.append((name_, tp.name, ".txt: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(folder, "my table.csv"))
            if not (tp.hasError() and "my_table would do" in (tp.message or "")):
                wrong.append((name_, tp.name, "a space: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(gdb, "t_%d" % which))
            if tp.hasError() or tp.valueAsText != os.path.join(gdb, "t_%d" % which):
                wrong.append((name_, tp.name, "geodatabase: %s | %s" % (tp.valueAsText, tp.message)))
            # the fix round of 2 December 2026
            for place in (os.path.join(gdb, "t_%d.csv" % which), "memory\\t_%d.csv" % which):
                tp = through_dialog(tool_, which, place)
                if not (tp.hasError() and "written to a folder" in (tp.message or "")):
                    later.append((name_, tp.name, "%s: %s | %s" % (place[-16:], tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(folder, "a.b.csv"))
            if not (tp.hasError() and "a_b would do" in (tp.message or "")):
                later.append((name_, tp.name, "a.b.csv: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(folder, "a.b.dbf"))
            if not (tp.hasError() and ("a_b would do" in (tp.message or "") or name_ == "LoadBurnSeverityBundle")):
                later.append((name_, tp.name, "a.b.dbf: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(folder, "sep_%d.csv" % which) + "\\")
            if tp.hasError() or tp.valueAsText != os.path.join(folder, "sep_%d.csv" % which):
                later.append((name_, tp.name, "a separator after .csv: %s | %s" % (tp.valueAsText, tp.message)))
            if name_ != "LoadBurnSeverityBundle":               # (its summary is never a dBASE table)
                tp = through_dialog(tool_, which, os.path.join(folder, "sep_%d" % which) + "\\")
                if tp.hasError() or tp.valueAsText != os.path.join(folder, "sep_%d.dbf" % which):
                    later.append((name_, tp.name, "a separator: %s | %s" % (tp.valueAsText, tp.message)))
            tp = through_dialog(tool_, which, os.path.join(nowhere, "t_%d.csv" % which))
            if tp.hasError() or not (tp.hasWarning() and "does not exist" in (tp.message or "")):
                later.append((name_, tp.name, "no folder: %s | %s" % (tp.valueAsText, tp.message)))
            n_later += 1
        except Exception as e_:                                  # noqa: BLE001
            wrong.append((name_, tp.name if "tp" in dir() else "?", "raised: %s" % e_))
check("the dialog of each of the eleven tools, with REAL ArcGIS parameters through the tool's own updateParameters "
      "and updateMessages: a name ending .csv in a folder is kept as typed and is no error; .txt is an error that "
      "names .csv; a space in the .csv's own name is an error with the name that would do; a geodatabase table is "
      "as before (%d table parameters)" % n_tables, not wrong and n_tables >= 17, wrong)
check("the same dialogs, the fix round: name.csv in a geodatabase or in memory is an error that sends "
      "comma-separated text to a folder; a period inside the name of a table in a folder is an error with the name "
      "that would do; a separator typed after the name is taken off (and the bare name gets its .dbf); a folder that "
      "is not there is a warning, not an error (%d table parameters)" % n_later,
      not later and n_later == n_tables and n_later >= 17, later)


@pyt._folder_tables
class FailsMidway(object):
    """A tool that writes a table, and fails between making it and writing it."""
    built, there = None, False

    def updateParameters(self, parameters):
        return

    def updateMessages(self, parameters):
        return

    def execute(self, parameters, messages):
        mine = MH.TableTarget(os.path.join(folder, "fails_midway.csv"))
        arcpy.management.CreateTable("memory", os.path.basename(mine.build))
        FailsMidway.built, FailsMidway.there = mine.build, arcpy.Exists(mine.build)
        raise RuntimeError("between making the table and writing it")


try:
    FailsMidway().execute([], None)
    ended = "no error"
except RuntimeError as e_:
    ended = str(e_)


def _ends_by_removing(f, depth=0):
    """True when ``f`` is the execute that _folder_tables gives a tool, or wraps it. Since 26 December 2026 the
    toolbox wraps every tool's execute once more, for the check of its output names (_guard_output_names), so
    the one of _folder_tables is no longer the outermost: this check looked at the outermost only and failed
    for every tool, though nothing in what the tools do had changed (found 27 December 2026)."""
    if getattr(f, "__qualname__", "").startswith("_folder_tables."):
        return True
    if depth > 4:
        return False
    for cell in getattr(f, "__closure__", None) or ():
        try:
            inner = cell.cell_contents
        except ValueError:
            continue
        if callable(inner) and _ends_by_removing(inner, depth + 1):
            return True
    return False


check("a tool that writes a table and fails between making it and writing it leaves nothing in the memory "
      "workspace: the run of each of the eleven tools ends, however it ends, by removing what was not written",
      FailsMidway.there and "between making" in ended and not arcpy.Exists(FailsMidway.built) and in_memory() == []
      and all(_ends_by_removing(getattr(pyt, n_).execute) for n_ in TOOLS)
      and not _ends_by_removing(lambda *a: None),
      (FailsMidway.there, ended, in_memory(),
       [n_ for n_ in TOOLS if not _ends_by_removing(getattr(pyt, n_).execute)]))

# The three Mahalanobis tools know their own suggestion again by its WHOLE path. They knew it by its name alone,
# without folder or ending: a user who typed .csv in place of .dbf, or moved the table to another folder or
# geodatabase under the suggested name, had the suggestion put back on the next pass.
elsewhere = os.path.join(work, "other tables")
os.makedirs(elsewhere)
gdb_two = arcpy.management.CreateFileGDB(work, "another.gdb").getOutput(0)
was_ws = arcpy.env.workspace
undone, n_typed = [], 0
for name_ in ("MahalanobisRaster", "MahalanobisPoints", "MahalanobisCovariance"):
    for ws_ in (folder, gdb):
        arcpy.env.workspace = ws_
        tool_ = getattr(pyt, name_)()                            # ONE tool object for all the passes
        params_ = tool_.getParameterInfo()
        ticked(params_)
        for _i in range(2):
            tool_.updateParameters(params_)
        for tp in pyt._output_tables(params_):
            suggested = tp.valueAsText or ""
            stem = os.path.splitext(os.path.basename(suggested))[0]
            if not stem:
                continue                                         # a table the tool suggests no name for
            if os.path.normcase(os.path.dirname(suggested)) != os.path.normcase(ws_):
                undone.append((name_, tp.name, "suggested %s" % suggested))
            places = [os.path.join(elsewhere, stem + ".csv"), os.path.join(elsewhere, stem + ".dbf")]
            places.insert(0, os.path.join(folder, stem + ".csv") if ws_ == folder else os.path.join(gdb_two, stem))
            for typed in places:
                tp.value = typed
                for _i in range(3):
                    tool_.updateParameters(params_)
                    tool_.updateMessages(params_)
                n_typed += 1
                if tp.valueAsText != typed or tp.hasError():
                    undone.append((name_, tp.name, "%s became %s | %s" % (typed, tp.valueAsText, tp.message)))
            tp.value = suggested
            tool_.updateParameters(params_)
check("the three Mahalanobis tools, one tool object through all the passes: .csv typed in place of the suggested "
      "table's .dbf stays; so does the suggested name moved to another folder (as .csv and as .dbf) or to another "
      "geodatabase (%d typed values)" % n_typed, not undone and n_typed >= 30, undone)
arcpy.env.workspace = gdb
tool_ = pyt.MahalanobisRaster()
params_ = tool_.getParameterInfo()
ticked(params_)
for _i in range(2):
    tool_.updateParameters(params_)
by_name = {p_.name: p_ for p_ in params_}
by_name["out_raster"].value = os.path.join(gdb, "habitat")
tool_.updateParameters(params_)
follows = by_name["save_mean"].valueAsText
arcpy.management.CreateTable(gdb, "habitat_Means")
tool_.updateParameters(params_)
check("and a suggestion nobody touched is still the tool's: it follows the output raster's name, and goes on to "
      "the free name when a table of its name is there",
      os.path.normcase(follows or "") == os.path.normcase(os.path.join(gdb, "habitat_Means"))
      and os.path.normcase(by_name["save_mean"].valueAsText or "") == os.path.normcase(os.path.join(gdb, "habitat_Means_2")),
      (follows, by_name["save_mean"].valueAsText))
# A period in the output's name (habitat_v1.2.tif) went into the four tables' names, ArcGIS cut each of them at
# the period, and the four tables had ONE name, habitat_v1.dbf: three of them were written over, with no word
# said (the second reader of 2 December 2026, through arcpy).
arcpy.env.workspace = folder
same_name = []
for name_, out_name_, given in (("MahalanobisRaster", "out_raster", os.path.join(folder, "habitat_v1.2.tif")),
                                ("MahalanobisPoints", "out_points", os.path.join(folder, "sites_v1.2.shp"))):
    tool_ = getattr(pyt, name_)()
    params_ = tool_.getParameterInfo()
    ticked(params_)
    by_name = {p_.name: p_ for p_ in params_}
    by_name[out_name_].value = given
    for _i in range(2):
        tool_.updateParameters(params_)
        tool_.updateMessages(params_)
    tables = [os.path.basename(by_name[n_].valueAsText or "") for n_ in ("save_mean", "save_cov", "save_invcov", "save_corr")]
    stem_ = os.path.splitext(os.path.basename(given))[0].replace(".", "_")
    if not (len(set(tables)) == 4 and all(x.startswith(stem_ + "_") and x.endswith(".dbf") and x.count(".") == 1
                                          for x in tables)
            and not any(by_name[n_].hasError() for n_ in ("save_mean", "save_cov", "save_invcov", "save_corr"))):
        same_name.append((name_, tables))
check("Mahalanobis Distance Raster and for Points, beside an output whose name has a period: the four tables of "
      "statistics have four names, with the period turned to an underscore, and none is an error",
      not same_name, same_name)
arcpy.env.workspace = was_ws
P_ = {"x": type("B", (), {"valueAsText": t + ".csv", "value": t + ".csv"})(),
      "y": type("B", (), {"valueAsText": t, "value": t})()}
pyt._writeback_dbf_tables(P_, ["x", "y"])
check("after a run, the output a tool points ArcGIS at is the .csv itself, as a bare name in a folder is its .dbf",
      P_["x"].value == t + ".csv" and P_["y"].value == t + ".dbf", (P_["x"].value, P_["y"].value))

# ---- 6. each tool through arcpy, to a .csv and to a geodatabase ---------------------------------------------
arcpy.ImportToolbox(pyt_copy)
sr = arcpy.SpatialReference(26912)
X0, YTOP, CELL, W, H = 440000.0, 3893000.0, 30.0, 60, 60
rng = np.random.default_rng(20261202)


def write_tif(name, a, kind=gdal.GDT_Float32, nodata=None):
    path = os.path.join(work, name)
    ds = gdal.GetDriverByName("GTiff").Create(path, W, H, 1, kind)
    ds.SetGeoTransform((X0, CELL, 0.0, YTOP, 0.0, -CELL))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(26912)
    ds.SetProjection(srs.ExportToWkt())
    band = ds.GetRasterBand(1)
    band.WriteArray(a)
    if nodata is not None:
        band.SetNoDataValue(nodata)
    ds.FlushCache()
    ds = None                                    # noqa: F841
    return path


rows_, cols_ = np.mgrid[0:H, 0:W]
aspect = (rng.uniform(0, 360, (H, W))).astype(np.float32)
aspect[40:, 40:] = -1.0                                           # a zone that is all flat: no direction at all
slope = (10.0 + 20.0 * rng.random((H, W))).astype(np.float32)
var1 = (rows_ * 0.5 + rng.normal(0, 3, (H, W))).astype(np.float32)
var2 = (cols_ * 0.25 + rng.normal(0, 2, (H, W))).astype(np.float32)
aspect_tif, slope_tif = write_tif("aspect.tif", aspect), write_tif("slope.tif", slope)
var1_tif, var2_tif = write_tif("elev.tif", var1), write_tif("cover.tif", var2)


def square(c0, r0, c1, r1):
    return arcpy.Polygon(arcpy.Array([arcpy.Point(X0 + c * CELL, YTOP - r * CELL)
                                      for c, r in ((c0, r0), (c1, r0), (c1, r1), (c0, r1), (c0, r0))]), sr)


zones = arcpy.management.CreateFeatureclass(gdb, "zones", "POLYGON", spatial_reference=sr).getOutput(0)
arcpy.management.AddFields(zones, [["Zone", "TEXT", "", 20], ["Val", "DOUBLE"], ["Other", "DOUBLE"]])
with arcpy.da.InsertCursor(zones, ["SHAPE@", "Zone", "Val", "Other"]) as ins:
    ins.insertRow((square(0, 0, 30, 30), "007", 2.0, 10.0))        # a zone named in digits: text, not the number 7
    ins.insertRow((square(30, 0, 60, 30), "007", 6.0, None))
    ins.insertRow((square(0, 30, 40, 60), "North, upper", 5.0, 30.0))
    ins.insertRow((square(40, 40, 60, 60), "flat", 9.0, 40.0))     # one record: no standard deviation
pts = arcpy.management.CreateFeatureclass(gdb, "pts", "POINT", spatial_reference=sr).getOutput(0)
arcpy.management.AddFields(pts, [["Pred", "TEXT", "", 20], ["Obs", "TEXT", "", 20]])
classes = ["007", "12", "shrub, tall"]
with arcpy.da.InsertCursor(pts, ["SHAPE@XY", "Pred", "Obs"]) as ins:
    for i in range(120):
        x = X0 + CELL * float(rng.uniform(1, W - 1))
        y = YTOP - CELL * float(rng.uniform(1, H - 1))
        obs = classes[i % 3]
        ins.insertRow(((x, y), obs if rng.random() < 0.7 else classes[(i + 1) % 3], obs))


def run(label, fn):
    try:
        return fn()
    except Exception as e:                                       # noqa: BLE001
        print("   %s did not run: %s | %s" % (label, str(e)[:300], arcpy.GetMessages(2)[:600]))
        return None


def compare(label, csv_path, gdb_path, text_columns=(), must_have_empty=True, full_names=()):
    """A tool's .csv against the same run's geodatabase table."""
    if not (os.path.isfile(csv_path) and arcpy.Exists(gdb_path)):
        check("%s: a .csv and a geodatabase table were written" % label, False,
              (os.path.isfile(csv_path), arcpy.Exists(gdb_path)))
        return
    names_g, rows_g = read(gdb_path)
    names_c, rows_c = read(csv_path)
    diff = differences(rows_c, rows_g) if names_c == names_g else ["columns: %s | %s" % (names_c, names_g)]
    empty = sum(1 for row in rows_c for v in row if v is None)
    check("%s as .csv: the same columns under the same names and the same rows and values as the geodatabase table"
          "%s" % (label, ", with an empty cell wherever the geodatabase table has no value" if must_have_empty else ""),
          not diff and bool(rows_c) and (empty > 0 or not must_have_empty)
          and not any(v == -999 for row in rows_c for v in row), (diff, empty))
    types_c = {f.name: f.type for f in arcpy.ListFields(csv_path)}
    types_g = {f.name: f.type for f in arcpy.ListFields(gdb_path) if f.type != "OID"}
    check("%s as .csv: ArcGIS reads every column as the type the geodatabase table has%s, and the table's metadata "
          "is beside it when the tool stamps any" % (label, " (%s as text)" % ", ".join(text_columns) if text_columns else ""),
          types_c == types_g and all(types_c.get(c) == "String" for c in text_columns)
          and all(n in names_c for n in full_names),
          {k: (types_c.get(k), v) for k, v in types_g.items() if types_c.get(k) != v})


# Weighted Summary Statistics
ws_csv, ws_gdb, ws_dbf = os.path.join(folder, "weighted.csv"), os.path.join(gdb, "weighted"), os.path.join(folder, "weighted_d.dbf")
got = run("Weighted Summary Statistics", lambda: arcpy.jenness.WeightedSummaryStatistics(zones, "Val;Other", "Zone", ws_csv))
run("Weighted Summary Statistics", lambda: arcpy.jenness.WeightedSummaryStatistics(zones, "Val;Other", "Zone", ws_gdb))
run("Weighted Summary Statistics", lambda: arcpy.jenness.WeightedSummaryStatistics(zones, "Val;Other", "Zone", ws_dbf))
check("Weighted Summary Statistics: the tool's output is the .csv file itself, for ArcGIS Pro to load as a table",
      got is not None and os.path.normcase(got.getOutput(0)) == os.path.normcase(ws_csv), got and got.getOutput(0))
compare("Weighted Summary Statistics", ws_csv, ws_gdb, text_columns=("CASE_VAL", "FIELD_NAME"))


def refused(out_table, everything=False):
    """What a script is told when it asks Weighted Summary Statistics for this table: the error and the messages
    of error severity or, with ``everything``, every message of the run."""
    try:
        arcpy.jenness.WeightedSummaryStatistics(zones, "Val", "Zone", out_table)
        return "RAN"
    except Exception as e_:                                      # noqa: BLE001
        return " ".join(("%s %s" % (e_, arcpy.GetMessages() if everything else arcpy.GetMessages(2))).split())


said_gdb, said_dot = refused(os.path.join(gdb, "w_refused.csv")), refused(os.path.join(folder, "a.b.dbf"))
said_nowhere = refused(os.path.join(nowhere, "w.csv"))
said_nowhere_dbf = refused(os.path.join(nowhere, "w.dbf"))
check("from a script, a table in a folder that is not there, .csv or .dbf: the run stops BEFORE its work with the "
      "tool's own sentence (it was said after all the work, and for a dBASE table by ArcGIS's ERROR 000732)",
      all("cannot be written: the folder" in x and nowhere in x and "does not exist" in x and "000732" not in x
          for x in (said_nowhere, said_nowhere_dbf)),
      (said_nowhere[:300], said_nowhere_dbf[:300]))
# (the messages of error severity never held a word of the work, done or not: the third reader. Every message
# of the run does, and a run that works shows which words those are.)
w_ref = os.path.join(gdb, "w_ref_val")
ran_ref = refused(w_ref)
work_words = arcpy.GetMessages()
all_nowhere = [refused(os.path.join(nowhere, n_), everything=True) for n_ in ("w3.csv", "w3.dbf")]
check("and among ALL the messages of such a run there is no word of the work (a run that works begins by saying "
      "its weight basis and that it read the features)",
      ran_ref == "RAN" and "Weight basis" in work_words and "Read " in work_words
      and all("Weight basis" not in x and "Read " not in x and "Created the output table" not in x
              and "cannot be written: the folder" in x for x in all_nowhere), [x[:300] for x in all_nowhere])
try:
    pack = arcpy.management.CreateSQLiteDatabase(os.path.join(work, "pack.gpkg"), "GEOPACKAGE").getOutput(0)
    said_pack = refused(os.path.join(pack, "w_in_pack"))
    arcpy.env.workspace = pack
    in_pack = sorted(arcpy.ListTables() or [])
    arcpy.env.workspace = None
except Exception as e_:                                          # noqa: BLE001
    pack, said_pack, in_pack = None, "NO GEOPACKAGE: %s" % e_, []


def listed(database):
    was_ = arcpy.env.workspace
    arcpy.env.workspace = database
    try:
        return sorted(arcpy.ListTables() or [])
    finally:
        arcpy.env.workspace = was_


def as_reference(table, reference):
    """[] when ``table`` holds the columns of ``reference`` in their order (a database may put an underscore
    after a name that is one of its own words) and the same rows; else what differs."""
    try:
        names_t, rows_t = read(table)
        names_r, rows_r = read(reference)
    except Exception as e_:                                      # noqa: BLE001
        return ["cannot be read: %s" % str(e_)[:200]]
    if [n_.rstrip("_").lower() for n_ in names_t] != [n_.rstrip("_").lower() for n_ in names_r]:
        return ["columns: %s | %s" % (names_t, names_r)]
    return differences(rows_t, rows_r) if rows_r else ["the reference has no rows"]


# (Jeff, 3 December 2026: the tools do not write into a GeoPackage or a mobile geodatabase. Until then these
# checks were of tables written there; what is refused, and for every tool, is in output_places_test.py.)
check("Weighted Summary Statistics does not write its table to a GeoPackage: the run is refused with the sentence "
      "that names the GeoPackage and sends the table to a file geodatabase or a folder, and no table is left",
      bool(pack) and "does not write into a GeoPackage" in said_pack and pack in said_pack
      and not any(n_.lower().endswith("w_in_pack") for n_ in in_pack), (said_pack[:300], in_pack))
said_main = refused(os.path.join(pack, "main.w_as_listed")) if pack else "NO GEOPACKAGE"
again_main = refused(os.path.join(pack, "main.w_as_listed")) if pack else "NO GEOPACKAGE"
in_pack = listed(pack) if pack else []
check("nor a GeoPackage table asked for as ArcGIS lists it, main.name: refused, twice running, and no table of "
      "that name and none called main is left",
      "does not write into a GeoPackage" in said_main and "does not write into a GeoPackage" in again_main
      and "main.w_as_listed" not in in_pack and "main.main" not in in_pack, (said_main[:300], again_main[:300], in_pack))
try:
    mobile = arcpy.management.CreateMobileGDB(work, "mobile.geodatabase").getOutput(0)
    said_mobile = refused(os.path.join(mobile, "w_in_mobile"))
    again_mobile = refused(os.path.join(mobile, "w_in_mobile"))
    in_mobile = listed(mobile)
except Exception as e_:                                          # noqa: BLE001
    mobile, said_mobile, again_mobile, in_mobile = None, "NO MOBILE GEODATABASE: %s" % e_, "", []
check("nor to a mobile geodatabase: refused, twice running, with the sentence that names it, and no table is "
      "left in it (none called dbf either: the name once got .dbf, ERROR 000732, and ERROR 002869 ever after)",
      bool(mobile) and "does not write into a mobile geodatabase" in said_mobile
      and "does not write into a mobile geodatabase" in again_mobile
      and not [n_ for n_ in in_mobile if "w_in_mobile" in n_.lower() or n_.lower() == "main.dbf"],
      (said_mobile[:300], again_mobile[:300], in_mobile))
check("from a script: name.csv in a geodatabase is refused before the run, with the sentence that sends it to a "
      "folder, and a.b.dbf with the name that would do; a .csv in a folder that is not there stops the run with a "
      "sentence that names the folder, not with the page for an error nobody foresaw; nothing is left in memory",
      "written to a folder" in said_gdb and not arcpy.Exists(os.path.join(gdb, "w_refused.csv"))
      and "a_b would do" in said_dot and "does not exist" in said_nowhere and nowhere in said_nowhere
      and "unexpected error" not in said_nowhere and not os.path.exists(nowhere) and in_memory() == [],
      (said_gdb[:200], said_dot[:200], said_nowhere[:300], in_memory()))
sep_d = run("Weighted Summary Statistics", lambda: arcpy.jenness.WeightedSummaryStatistics(
    zones, "Val", "Zone", os.path.join(folder, "sep_w") + "\\"))
sep_c = run("Weighted Summary Statistics", lambda: arcpy.jenness.WeightedSummaryStatistics(
    zones, "Val", "Zone", os.path.join(folder, "sep_c.csv") + "\\"))
check("from a script, a separator typed after the table's name: the table is written, and the tool names the "
      "table that is there as its output (sep_w.dbf, sep_c.csv), not a path that ArcGIS cannot find",
      sep_d is not None and sep_c is not None
      and os.path.normcase(sep_d.getOutput(0)) == os.path.normcase(os.path.join(folder, "sep_w.dbf"))
      and os.path.normcase(sep_c.getOutput(0)) == os.path.normcase(os.path.join(folder, "sep_c.csv"))
      and os.path.isfile(os.path.join(folder, "sep_w.dbf")) and os.path.isfile(os.path.join(folder, "sep_c.csv")),
      (sep_d and sep_d.getOutput(0), sep_c and sep_c.getOutput(0)))
if os.path.isfile(ws_csv) and arcpy.Exists(ws_dbf):
    _n, rc = read(ws_csv, ["CASE_VAL", "FIELD_NAME", "STD_DEV"])
    _n, rd = read(ws_dbf, ["CASE_VAL", "FIELD_NAME", "STD_DEV"])
    key = lambda r: (str(r[0]).strip(), str(r[1]).strip())      # noqa: E731
    sd_c = {key(r): r[2] for r in rc}
    sd_d = {key(r): r[2] for r in rd}
    check("Weighted Summary Statistics: where the dBASE table has -999 (the standard deviation of one record), the "
          ".csv has an empty cell; and the case value 007 is still the text 007",
          sd_d.get(("flat", "Val")) == -999 and sd_c.get(("flat", "Val"), 0) is None and ("007", "Val") in sd_c,
          (sd_d.get(("flat", "Val")), sd_c.get(("flat", "Val"), "absent"), sorted(sd_c)[:3]))

# Aspect Zonal Statistics as Table, Slope Zonal Statistics as Table
az_csv, az_gdb = os.path.join(folder, "aspect_zonal.csv"), os.path.join(gdb, "aspect_zonal")
run("Aspect Zonal Statistics", lambda: arcpy.jenness.AspectZonalStatisticsAsTable(zones, "Zone", aspect_tif, az_csv))
run("Aspect Zonal Statistics", lambda: arcpy.jenness.AspectZonalStatisticsAsTable(zones, "Zone", aspect_tif, az_gdb))
compare("Aspect Zonal Statistics as Table", az_csv, az_gdb, text_columns=("Zone",))
sz_csv, sz_gdb, sz_dbf = os.path.join(folder, "slope_zonal.csv"), os.path.join(gdb, "slope_zonal"), os.path.join(folder, "slope_d")
run("Slope Zonal Statistics", lambda: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, sz_csv))
run("Slope Zonal Statistics", lambda: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, sz_gdb))
run("Slope Zonal Statistics", lambda: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, sz_dbf))
compare("Slope Zonal Statistics as Table", sz_csv, sz_gdb, text_columns=("Zone",), must_have_empty=False,
        full_names=("CI95_HALF_DEG",))
check("Slope Zonal Statistics as Table: the column CI95_HALF_DEG has its whole name in the .csv, and the ten "
      "letters CI95_HALF in the dBASE table written beside it",
      os.path.isfile(sz_csv) and "CI95_HALF_DEG" in [f.name for f in arcpy.ListFields(sz_csv)]
      and arcpy.Exists(sz_dbf + ".dbf") and "CI95_HALF" in [f.name for f in arcpy.ListFields(sz_dbf + ".dbf")]
      and "CI95_HALF_DEG" not in [f.name for f in arcpy.ListFields(sz_dbf + ".dbf")])


def indexed_columns(table):
    """The columns of a table that have an attribute index of their own (the object ID's aside)."""
    if not arcpy.Exists(table):
        return None
    return sorted(i_.fields[0].name for i_ in arcpy.ListIndexes(table)
                  if len(i_.fields) == 1 and i_.fields[0].type != "OID")


check("the two zonal tables have an attribute index on the column that names the zones (Jeff, 9 December 2026): in "
      "the geodatabase, and in a file beside the dBASE table; comma-separated text has none",
      indexed_columns(az_gdb) == ["Zone"] and indexed_columns(sz_gdb) == ["Zone"]
      and os.path.isfile(os.path.join(folder, "slope_d.Zone.atx"))
      and not [f_ for f_ in os.listdir(folder) if f_.lower().endswith(".atx") and "zonal" in f_.lower()],
      (indexed_columns(az_gdb), indexed_columns(sz_gdb), sorted(f_ for f_ in os.listdir(folder) if "slope" in f_.lower())))

# Classification Accuracy: two tables
ca = {k: (os.path.join(folder, "acc_%s.csv" % k), os.path.join(gdb, "acc_%s" % k)) for k in ("class", "matrix")}
run("Classification Accuracy", lambda: arcpy.jenness.ClassificationAccuracy(
    in_features=pts, predicted_field="Pred", observed_field="Obs", out_class_table=ca["class"][0],
    out_matrix_table=ca["matrix"][0]))
run("Classification Accuracy", lambda: arcpy.jenness.ClassificationAccuracy(
    in_features=pts, predicted_field="Pred", observed_field="Obs", out_class_table=ca["class"][1],
    out_matrix_table=ca["matrix"][1]))
compare("Classification Accuracy, the per-class table", ca["class"][0], ca["class"][1], text_columns=("Class",))
compare("Classification Accuracy, the error matrix", ca["matrix"][0], ca["matrix"][1],
        text_columns=("Predicted", "Observed"), must_have_empty=False)
if os.path.isfile(ca["matrix"][0]):
    _n, rm = read(ca["matrix"][0], ["Predicted", "Observed", "Count"])
    # (the tool itself takes 007, 7 and 7.0 for one class, named 7, whatever it writes to: _canon_label)
    check("Classification Accuracy: the class names are text in the .csv, as in the geodatabase table, a class with "
          "a comma in its name is whole, and the counts add up to the samples",
          {r[0] for r in rm} == {"7", "12", "shrub, tall"} and sum(r[2] for r in rm) == 120,
          sorted({r[0] for r in rm}))

# the three Mahalanobis tools: four tables each
VARS = "%s;%s" % (var1_tif, var2_tif)
BY_POINTS = "Calculate directly from sample point features"
kinds = ("mean", "cov", "invcov", "corr")
cv_csv = {k: os.path.join(folder, "maha_%s.csv" % k) for k in kinds}
cv_gdb = {k: os.path.join(gdb, "maha_%s" % k) for k in kinds}
cv_dbf = {k: os.path.join(folder, "mahadbf_%s.dbf" % k) for k in kinds}
for where in (cv_csv, cv_gdb, cv_dbf):
    run("Calculate Statistical Matrices", lambda where=where: arcpy.jenness.MahalanobisCovariance(
        raster_vars=VARS, stats_source=BY_POINTS, points=pts, out_mean=where["mean"], out_cov=where["cov"],
        out_invcov=where["invcov"], out_corr=where["corr"]))
for k in kinds:
    compare("Calculate Statistical Matrices, the %s table" % k, cv_csv[k], cv_gdb[k], text_columns=("Variable",),
            must_have_empty=False)
meta = run("metadata", lambda: MH.decode_variable_metadata(cv_csv["mean"]))
meta_g = run("metadata", lambda: MH.decode_variable_metadata(cv_gdb["mean"]))
check("Calculate Statistical Matrices: the .csv carries the list of variables in its metadata as the geodatabase "
      "table does, which is what lets another tool take the tables in again",
      bool(meta) and meta == meta_g and os.path.isfile(cv_csv["mean"] + ".xml"), (meta, meta_g))
d2 = {}
for label, where in (("csv", cv_csv), ("gdb", cv_gdb), ("dbf", cv_dbf)):
    out_r = os.path.join(work, "d2_from_%s.tif" % label)
    run("Mahalanobis Distance Raster from existing tables", lambda where=where, out_r=out_r: arcpy.jenness.MahalanobisRaster(
        raster_vars=VARS, stats_source="Existing tables", mean_table=where["mean"], cov_table=where["cov"],
        out_raster=out_r))
    d2[label] = arcpy.RasterToNumPyArray(out_r, nodata_to_value=-1) if arcpy.Exists(out_r) else None
check("Mahalanobis Distance Raster takes the .csv tables of means and covariances as its statistics, and makes the "
      "raster it makes from the geodatabase tables",
      d2["csv"] is not None and d2["gdb"] is not None and d2["csv"].shape == (H, W)
      and np.allclose(d2["csv"], d2["gdb"], rtol=1e-6, atol=1e-6) and float(d2["csv"].max()) > 0,
      None if d2["csv"] is None or d2["gdb"] is None else float(np.abs(d2["csv"] - d2["gdb"]).max()))
check("and the dBASE tables of a folder serve it as well (the help says either kind of folder table can be taken "
      "in again)",
      d2["dbf"] is not None and d2["gdb"] is not None and np.allclose(d2["dbf"], d2["gdb"], rtol=1e-6, atol=1e-6),
      None if d2["dbf"] is None or d2["gdb"] is None else float(np.abs(d2["dbf"] - d2["gdb"]).max()))
mr_csv = {k: os.path.join(folder, "mr_%s.csv" % k) for k in kinds}
run("Mahalanobis Distance Raster", lambda: arcpy.jenness.MahalanobisRaster(
    raster_vars=VARS, stats_source=BY_POINTS, points=pts, out_raster=os.path.join(work, "d2_tables.tif"),
    gen_mean=True, save_mean=mr_csv["mean"], gen_cov=True, save_cov=mr_csv["cov"], gen_invcov=True,
    save_invcov=mr_csv["invcov"], gen_corr=True, save_corr=mr_csv["corr"]))
mp_csv = {k: os.path.join(folder, "mp_%s.csv" % k) for k in kinds}
run("Mahalanobis Distance for Points", lambda: arcpy.jenness.MahalanobisPoints(
    target_points=pts, raster_vars=VARS, stats_source=BY_POINTS, stats_points=pts,
    out_points=os.path.join(gdb, "pts_d2"), gen_mean=True, save_mean=mp_csv["mean"], gen_cov=True,
    save_cov=mp_csv["cov"], gen_invcov=True, save_invcov=mp_csv["invcov"], gen_corr=True, save_corr=mp_csv["corr"]))
for label, where in (("Mahalanobis Distance Raster", mr_csv), ("Mahalanobis Distance for Points", mp_csv)):
    bad = []
    for k in kinds:
        if not os.path.isfile(where[k]):
            bad.append((k, "not written"))
            continue
        d = differences(read(where[k])[1], read(cv_gdb[k])[1])
        if d or read(where[k])[0] != read(cv_gdb[k])[0]:
            bad.append((k, d))
    check("%s: its four tables of statistics as .csv hold what Calculate Statistical Matrices wrote to the "
          "geodatabase from the same points" % label, not bad, bad)

before_typed = (listed(pack) if pack else [], listed(mobile) if mobile else [])
typed_pack = refused(os.path.join(pack, "w_typed.csv")) if pack else ""
typed_mobile = refused(os.path.join(mobile, "w_typed.dbf")) if mobile else ""
check("from a script: name.csv in a GeoPackage and name.dbf in a mobile geodatabase are refused before the run "
      "with the sentence that sends them to a folder, and nothing is left in either database (the run ended on "
      "the page for an error nobody foresaw, with tables left behind)",
      "Comma-separated text (.csv) is written to a folder" in typed_pack and "a GeoPackage" in typed_pack
      and "A dBASE table (.dbf) is written to a folder" in typed_mobile and "a mobile geodatabase" in typed_mobile
      and (listed(pack), listed(mobile)) == before_typed,
      (typed_pack[:300], typed_mobile[:300], [n_ for n_ in listed(pack) + listed(mobile) if n_ not in sum(before_typed, [])]))

# ---- 6b. a zone field named as one of the tool's own columns -----------------------------------------------
# (the fourth reader: a whole-number zone field named COUNT left the table with the cell counts and NO zone
# column, and no word said; a text zone field named RANGE stopped the run at its end)
zones_named = arcpy.management.CopyFeatures(zones, os.path.join(gdb, "zones_named")).getOutput(0)
arcpy.management.AddFields(zones_named, [["COUNT", "LONG"], ["RANGE", "TEXT", "", 20], ["FLAT_COUNT", "LONG"]])
zone_numbers, zone_texts = set(), set()
with arcpy.da.UpdateCursor(zones_named, ["OID@", "COUNT", "RANGE", "FLAT_COUNT"]) as cur_:
    for row_ in cur_:
        zone_numbers.add(1000 + row_[0])
        zone_texts.add("R%dE" % row_[0])
        cur_.updateRow([row_[0], 1000 + row_[0], "R%dE" % row_[0], 1000 + row_[0]])
zones_cased = arcpy.management.CopyFeatures(zones, os.path.join(gdb, "zones_cased")).getOutput(0)
arcpy.management.AddFields(zones_cased, [["Range", "TEXT", "", 20]])       # the tool's column is RANGE
with arcpy.da.UpdateCursor(zones_cased, ["OID@", "Range"]) as cur_:
    for row_ in cur_:
        cur_.updateRow([row_[0], "R%dE" % row_[0]])


def zone_column(table, name, wanted):
    """'' when ``table`` has a column ``name`` holding exactly the zones ``wanted`` and a COUNT that is not a zone
    number; else what is there."""
    names_ = [f.name for f in arcpy.ListFields(table) if f.type != "OID"]
    if name not in names_ or "COUNT" not in names_:
        return "columns %s" % names_[:6]
    _n, rows_ = read(table, [name, "COUNT"])
    got_ = {r_[0] if isinstance(r_[0], str) else int(r_[0]) for r_ in rows_}
    if got_ != wanted or any(r_[1] is None or r_[1] in zone_numbers for r_ in rows_):
        return "values %s" % rows_[:3]
    return ""


more_zone = []
for label_, call, name_, wanted in (
        ("Aspect, zone field FLAT_COUNT, a geodatabase",
         lambda: arcpy.jenness.AspectZonalStatisticsAsTable(zones_named, "FLAT_COUNT", aspect_tif, os.path.join(gdb, "zn_flat")),
         (os.path.join(gdb, "zn_flat"), "FLAT_COUNT_1"), zone_numbers),
        ("Aspect, zone field FLAT_COUNT, a dBASE table (ten letters: FLAT_COU_1)",
         lambda: arcpy.jenness.AspectZonalStatisticsAsTable(zones_named, "FLAT_COUNT", aspect_tif, os.path.join(folder, "zn_flat.dbf")),
         (os.path.join(folder, "zn_flat.dbf"), "FLAT_COU_1"), zone_numbers),
        ("Slope, zone field Range (the tool's column is RANGE), a geodatabase",
         lambda: arcpy.jenness.SlopeZonalStatisticsAsTable(zones_cased, "Range", slope_tif, os.path.join(gdb, "zn_cased")),
         (os.path.join(gdb, "zn_cased"), "Range_1"), zone_texts),
        ("Slope, zone field RANGE, the mean only: the name is kept",
         lambda: arcpy.jenness.SlopeZonalStatisticsAsTable(zones_named, "RANGE", slope_tif, os.path.join(gdb, "zn_mean"),
                                                           statistics_type="Mean Slope"),
         (os.path.join(gdb, "zn_mean"), "RANGE"), zone_texts)):
    try:
        call()
        why_ = zone_column(name_[0], name_[1], wanted)
    except Exception as e_:                                      # noqa: BLE001
        why_ = " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]
    if why_:
        more_zone.append((label_, why_))
check("the zone column again: a ten-letter zone field that is the aspect table's own column is FLAT_COUNT_1 in a "
      "geodatabase and FLAT_COU_1 in a dBASE table (the numbered name is cut to ten letters there); a zone field "
      "Range, which differs from the slope table's RANGE in case only, is Range_1; and a zone field RANGE keeps "
      "its name when the range is not among the statistics asked for", not more_zone, more_zone)
zone_ids = {n_ - 1000 for n_ in zone_numbers}
by_id = []
for label_, call, out_ in (
        ("Slope", lambda o_: arcpy.jenness.SlopeZonalStatisticsAsTable(zones_named, "OBJECTID", slope_tif, o_),
         os.path.join(gdb, "zn_oid_slope")),
        ("Aspect", lambda o_: arcpy.jenness.AspectZonalStatisticsAsTable(zones_named, "OBJECTID", aspect_tif, o_),
         os.path.join(gdb, "zn_oid_aspect"))):
    try:
        call(out_)
        why_ = zone_column(out_, "OBJECTID_1", zone_ids)
    except Exception as e_:                                      # noqa: BLE001
        why_ = " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]
    if why_:
        by_id.append((label_, why_))
check("zones by their object ID: the zone column is OBJECTID_1 in a geodatabase, as it always was, in both "
      "tools (the table's own OBJECTID is not among the names asked of the workspace)", not by_id, by_id)
wrong_zone = []
for tool_label, call in (
        ("Slope Zonal Statistics as Table", lambda zf, o: arcpy.jenness.SlopeZonalStatisticsAsTable(zones_named, zf, slope_tif, o)),
        ("Aspect Zonal Statistics as Table", lambda zf, o: arcpy.jenness.AspectZonalStatisticsAsTable(zones_named, zf, aspect_tif, o))):
    for zf, wanted in (("COUNT", zone_numbers), ("RANGE", zone_texts)):
        clashes = zf == "COUNT" or tool_label.startswith("Slope")      # the aspect table has no RANGE column
        for where in (os.path.join(gdb, "zn"), os.path.join(folder, "zn.dbf"), os.path.join(folder, "zn.csv")):
            out_ = where.replace("zn", "zn_%s_%s" % (tool_label[:1].lower(), zf.lower()))
            try:
                call(zf, out_)
            except Exception as e_:                              # noqa: BLE001
                wrong_zone.append((tool_label, zf, os.path.basename(out_),
                                   " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]))
                continue
            names_ = [f.name for f in arcpy.ListFields(out_) if f.type != "OID"]
            zone_col = zf + "_1" if clashes else zf
            if zone_col not in names_ or "COUNT" not in names_ or (clashes and zf not in names_):
                wrong_zone.append((tool_label, zf, os.path.basename(out_), "columns", names_[:6]))
                continue
            _n, rows_ = read(out_, [zone_col, "COUNT"])
            got_zones = {r_[0] if isinstance(r_[0], str) else int(r_[0]) for r_ in rows_}
            # (a count may be 0: a zone that is all flat has no cell with a direction)
            if got_zones != wanted or any(r_[1] is None or r_[1] in zone_numbers for r_ in rows_):
                wrong_zone.append((tool_label, zf, os.path.basename(out_), "values", rows_[:3]))
check("Slope and Aspect Zonal Statistics as Table with a zone field named as one of the tool's own columns "
      "(a whole-number field COUNT, a text field RANGE), into a geodatabase, a dBASE table and a .csv: the zone "
      "has its own column, named with _1 where the name was the tool's, holding the zones; COUNT holds the "
      "counts; a zone field named RANGE keeps its name in the aspect table, which has no such column",
      not wrong_zone, wrong_zone)

# ---- 6b2. a plain FOLDER merely named like a GeoPackage or an SQLite database ----------------------------------
# (the sixth reader: the name check rightly said nothing of such a folder, and the run then handed t.csv to
# ArcGIS as a table's name: ERROR 000499, and schema.ini, t.csv and t.csv.xml left. A .dbf there was filled as
# a geodatabase table is. A folder is a folder, whatever its name ends in.)
def own_section(folder_, file_name):
    """The lines of the file's own section in the folder's schema.ini."""
    try:
        lines_ = open(os.path.join(folder_, "schema.ini"), "rb").read().decode("utf-8-sig").splitlines()
    except Exception as e_:                                      # noqa: BLE001
        return ["NO schema.ini: %s" % e_]
    out_, inside = [], False
    for line_ in lines_:
        if line_.startswith("["):
            inside = line_.strip().lower() == "[%s]" % file_name.lower()
        if inside:
            out_.append(line_)
    return out_


said_plain = {os.path.join(folder, n_): refused(os.path.join(folder, n_)) for n_ in ("w_plain.csv", "w_plain.dbf")}
so_named = []
for ending in (".gpkg", ".sqlite"):
    there = os.path.join(work, "exports" + ending)
    if not os.path.isdir(there):
        os.makedirs(there)
    said_ = {n_: refused(os.path.join(there, n_)) for n_ in ("w_plain.csv", "w_plain.dbf", "w_bare")}
    if any(v_ != "RAN" for v_ in said_.values()):
        so_named.append((ending, {k_: v_[:200] for k_, v_ in said_.items()}))
        continue
    try:
        if (open(os.path.join(there, "w_plain.csv"), "rb").read()
                != open(os.path.join(folder, "w_plain.csv"), "rb").read()):
            so_named.append((ending, "the .csv is not the file an ordinary folder gets"))
        if own_section(there, "w_plain.csv") != own_section(folder, "w_plain.csv") or not own_section(there, "w_plain.csv"):
            so_named.append((ending, "schema.ini", own_section(there, "w_plain.csv")[:3]))
        if os.path.exists(os.path.join(there, "w_plain.csv.xml")) != os.path.exists(os.path.join(folder, "w_plain.csv.xml")):
            so_named.append((ending, "the files beside the .csv differ", sorted(os.listdir(there))))
        for n_ in ("w_plain.dbf", "w_bare.dbf"):                 # a bare name gets .dbf, as in any folder
            names_t, rows_t = read(os.path.join(there, n_))
            names_r, rows_r = read(os.path.join(folder, "w_plain.dbf"))
            if names_t != names_r or differences(rows_t, rows_r) or not rows_r:
                so_named.append((ending, n_, names_t, names_r, differences(rows_t, rows_r)[:2]))
        if not (MH.is_csv_table(os.path.join(there, "w.csv")) and MH.is_dbf_table(os.path.join(there, "w"))
                and MH.TableTarget(os.path.join(there, "w.dbf")).is_dbf):
            so_named.append((ending, "not taken for a folder"))
    except Exception as e_:                                      # noqa: BLE001
        so_named.append((ending, "cannot be read: %s" % str(e_)[:200]))
check("a plain folder merely named like a GeoPackage or an SQLite database is a folder: Weighted Summary "
      "Statistics writes name.csv there as the same file an ordinary folder gets, with its section in "
      "schema.ini, and name.dbf and a bare name as the dBASE table an ordinary folder gets (the .csv ended in "
      "ERROR 000499 with three files left)",
      all(v_ == "RAN" for v_ in said_plain.values()) and not so_named, (said_plain, so_named))
check("and a real GeoPackage, a GeoPackage that is not there yet, and a path that ENDS in such a folder are "
      "still read as databases",
      bool(pack) and not MH.is_csv_table(os.path.join(pack, "w.csv"))
      and not MH.is_shapefile_target(os.path.join(pack, "w"))
      and not MH.is_shapefile_target(os.path.join(work, "no_such.gpkg", "w"))
      and not MH.is_shapefile_target(os.path.join(work, "exports.gpkg"))
      and not MH.is_shapefile_target(os.path.join(work, "x.geodatabase", "w"))
      and MH.one_file_database_table(os.path.join(pack, "main.w")) == os.path.join(pack, "w")
      and MH.one_file_database_table(os.path.join(work, "exports.gpkg", "main.w")).endswith("main.w"),
      (pack, MH.is_shapefile_target(os.path.join(work, "exports.gpkg"))))

# ---- 6c. the same tools into a database kept in one file ---------------------------------------------------
# (the fifth reader: there the workspace itself renames. A zone field Range comes out of ValidateFieldName as
# Range_, and the tool's RANGE becomes RANGE_ in the table: the two met, ERROR 000013 at the end of the run.)
zone_there = []
for label_, database in (("GeoPackage", pack), ("mobile geodatabase", mobile)):
    if not database:
        zone_there.append((label_, "could not be made"))
        continue
    out_ = os.path.join(database, "zn_range_all")
    try:
        arcpy.jenness.SlopeZonalStatisticsAsTable(zones_cased, "Range", slope_tif, out_)
        zone_there.append((label_, "RAN"))
    except Exception as e_:                                      # noqa: BLE001
        told_ = " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())
        if "does not write into" not in told_ or arcpy.Exists(out_):
            zone_there.append((label_, told_[:300]))
check("Slope Zonal Statistics as Table with a zone field named Range, into a GeoPackage and a mobile geodatabase "
      "(where the database renames such a column, and the two once met in ERROR 000013 at the end of the run): "
      "refused before the run with the sentence, and no table is made", not zone_there, zone_there)
# (the third reader: Classification Accuracy put .dbf on a GeoPackage table by a rule of its own, and every
# tool on a mobile geodatabase's)
wrong_there = []
for label_, database in (("GeoPackage", pack), ("mobile geodatabase", mobile)):
    if not database:
        wrong_there.append((label_, "could not be made"))
        continue
    runs = [
        ("Aspect Zonal Statistics as Table", {"az": az_gdb},
         lambda o: arcpy.jenness.AspectZonalStatisticsAsTable(zones, "Zone", aspect_tif, o["az"])),
        ("Slope Zonal Statistics as Table", {"sz": sz_gdb},
         lambda o: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, o["sz"])),
        ("Classification Accuracy", {"acc_class": ca["class"][1], "acc_matrix": ca["matrix"][1]},
         lambda o: arcpy.jenness.ClassificationAccuracy(
             in_features=pts, predicted_field="Pred", observed_field="Obs", out_class_table=o["acc_class"],
             out_matrix_table=o["acc_matrix"])),
        ("Calculate Statistical Matrices", {"maha_%s" % k: cv_gdb[k] for k in kinds},
         lambda o: arcpy.jenness.MahalanobisCovariance(
             raster_vars=VARS, stats_source=BY_POINTS, points=pts, out_mean=o["maha_mean"], out_cov=o["maha_cov"],
             out_invcov=o["maha_invcov"], out_corr=o["maha_corr"])),
    ]
    for tool_label, tables, call in runs:
        there = {n_: os.path.join(database, "db_" + n_) for n_ in tables}
        try:
            call(there)
            wrong_there.append((label_, tool_label, "RAN"))
        except Exception as e_:                                  # noqa: BLE001
            told_ = " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())
            if "does not write into" not in told_:
                wrong_there.append((label_, tool_label, told_[:400]))
    left = [n_ for n_ in listed(database) if n_.lower() in ("main.dbf", "main.main") or "db_" in n_.lower()
            or n_.lower().endswith("_dbf")]
    if left:
        wrong_there.append((label_, "left behind", left))
check("the other table tools into a GeoPackage and into a mobile geodatabase (Aspect and Slope Zonal Statistics "
      "as Table, Classification Accuracy's two tables, Calculate Statistical Matrices' four): each run is "
      "refused with the sentence, and no table is left in the database, none called dbf or main either",
      not wrong_there, wrong_there)

# ---- 6c2. ArcGIS's own column Field1 --------------------------------------------------------------------------
# (Create Table gives a new dBASE table a whole-number column Field1, 0 in every row, since a dBASE table cannot
# be without a column. Jeff, 3 December 2026: taken out, as it is used for nothing and ArcGIS reads the table
# without it. mahalanobis.drop_placeholder_field.)
plain = os.path.join(work, "no_field1")
os.makedirs(plain)
dbf_runs = [
    ("Aspect Zonal Statistics as Table", ["az.dbf"],
     lambda o: arcpy.jenness.AspectZonalStatisticsAsTable(zones, "Zone", aspect_tif, o[0])),
    ("Slope Zonal Statistics as Table", ["sz.dbf"],
     lambda o: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, o[0])),
    ("Weighted Summary Statistics", ["ws.dbf"],
     lambda o: arcpy.jenness.WeightedSummaryStatistics(zones, "Val;Other", "Zone", o[0])),
    ("Classification Accuracy", ["acc_class.dbf", "acc_matrix.dbf"],
     lambda o: arcpy.jenness.ClassificationAccuracy(
         in_features=pts, predicted_field="Pred", observed_field="Obs", out_class_table=o[0],
         out_matrix_table=o[1])),
    ("Calculate Statistical Matrices", ["m_mean.dbf", "m_cov.dbf", "m_invcov.dbf", "m_corr.dbf"],
     lambda o: arcpy.jenness.MahalanobisCovariance(
         raster_vars=VARS, stats_source=BY_POINTS, points=pts, out_mean=o[0], out_cov=o[1], out_invcov=o[2],
         out_corr=o[3])),
]
with_field1, looked = [], 0
for tool_label, names_d, call in dbf_runs:
    paths_d = [os.path.join(plain, n_) for n_ in names_d]
    try:
        call(paths_d)
    except Exception as e_:                                      # noqa: BLE001
        with_field1.append((tool_label, " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]))
        continue
    for p_ in paths_d:
        got_d = [f.name for f in arcpy.ListFields(p_)]
        looked += 1
        if "Field1" in got_d or len(got_d) < 3 or int(arcpy.management.GetCount(p_)[0]) < 1:
            with_field1.append((tool_label, os.path.basename(p_), got_d[:6]))
try:
    mean_d, cov_d = MH.read_stats_tables(os.path.join(plain, "m_mean.dbf"), os.path.join(plain, "m_cov.dbf"))
    mean_g, cov_g = MH.read_stats_tables(cv_gdb["mean"], cv_gdb["cov"])
    if not (np.allclose(mean_d, mean_g) and np.allclose(cov_d, cov_g)):
        with_field1.append(("the matrices read back", mean_d[:3], mean_g[:3]))
except Exception as e_:                                          # noqa: BLE001
    with_field1.append(("the matrices read back", str(e_)[:300]))
check("no dBASE table a tool writes carries ArcGIS's own column Field1 (0 in every row), and ArcGIS lists and "
      "counts each without it: Aspect and Slope Zonal Statistics as Table, Weighted Summary Statistics, "
      "Classification Accuracy's two tables, Calculate Statistical Matrices' four (%d tables); the mean vector "
      "and the covariance matrix are read back from their dBASE tables as from the geodatabase's" % looked,
      not with_field1 and looked == 9, with_field1)

# ---- 6d. what ArcGIS leaves for a table named without an extension: folder\info\arc.dir ------------------
# (3 December 2026. ArcGIS reads folder\t as an INFO table and, to look for it, makes folder\info with an empty
# arc.dir in it. When a script leaves out an optional parameter it looks BEFORE the toolbox has put .dbf on the
# name, and the empty folder stayed beside t.dbf. Jeff: "if our action created that empty info folder, we
# should remove it." His standing rule comes first: a tool never deletes or changes anything that was there
# before it was asked to do something. The eighth reader: a folder named info that a PERSON made a moment
# before went with it. The ninth: so did a pair ArcGIS's own Table To Table had left two seconds before, and a
# person's own empty arc.dir. Now the tool notes the moment it is asked, and touches nothing older.)
import _winapi  # noqa: E402
import ctypes  # noqa: E402
import time  # noqa: E402
from ctypes import wintypes  # noqa: E402


def set_times(path_, when, made=None):
    """Sets the times Windows keeps for a file or a folder: last read and last written at ``when``, made at
    ``made`` (at ``when`` when left out)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.SetFileTime.restype = wintypes.BOOL
    k32.SetFileTime.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.FILETIME),
                                ctypes.POINTER(wintypes.FILETIME), ctypes.POINTER(wintypes.FILETIME)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]

    def stamp(t_):
        ticks = int(round((t_ + 11644473600) * 10000000))
        return wintypes.FILETIME(ticks & 0xFFFFFFFF, ticks >> 32)

    handle = k32.CreateFileW(path_, 0x100, 7, None, 3, 0x02000000, None)     # write attributes; a folder too
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError("cannot open %s: %d" % (path_, ctypes.get_last_error()))
    try:
        born_, other_ = stamp(when if made is None else made), stamp(when)
        if not k32.SetFileTime(handle, ctypes.byref(born_), ctypes.byref(other_), ctypes.byref(other_)):
            raise OSError("cannot set the times of %s: %d" % (path_, ctypes.get_last_error()))
    finally:
        k32.CloseHandle(handle)


def info_folder(parent_, files=(("arc.dir", b""),), folder_age=0.0, index_age=0.0, index_made_age=None):
    """A folder ``parent_\\info`` holding ``files``. Returns the time its arc.dir was last written (None when
    it has none). The folder was made ``folder_age`` seconds ago; its arc.dir was last written ``index_age``
    seconds ago and made ``index_made_age`` seconds ago (the same, when left out). Negative: in the future."""
    info_ = os.path.join(parent_, "info")
    os.makedirs(info_)
    for n_, bytes_ in files:
        with open(os.path.join(info_, n_), "wb") as fh_:
            fh_.write(bytes_)
    now_, written_ = time.time(), None
    if any(n_ == "arc.dir" for n_, _b in files):
        written_ = now_ - index_age
        set_times(os.path.join(info_, "arc.dir"), written_,
                  None if index_made_age is None else now_ - index_made_age)
    set_times(info_, now_ - folder_age)
    return written_


def holds(parent_):
    """What a folder's info folder holds: {name: bytes}, or None when there is none."""
    info_ = os.path.join(parent_, "info")
    if not os.path.isdir(info_):
        return None
    return {n_: open(os.path.join(info_, n_), "rb").read() for n_ in sorted(os.listdir(info_))
            if os.path.isfile(os.path.join(info_, n_))}


MONTH = 30 * 86400.0
info_work = os.path.join(work, "info_folders")
os.makedirs(info_work)
junctions = []


def junction_to_pair(d_):
    """``d_\\info`` is a junction to another folder's info folder, which holds a new empty arc.dir."""
    target_ = d_ + "_elsewhere"
    os.makedirs(target_)
    written_ = info_folder(target_)
    _winapi.CreateJunction(os.path.join(target_, "info"), os.path.join(d_, "info"))
    junctions.append(os.path.join(d_, "info"))
    return written_


def asked_before(seconds_, began_after=None):
    """The tool was asked ``seconds_`` before the arc.dir was written (after it, when negative); the pass of
    the dialog code began ``began_after`` seconds after it was written (now, when left out)."""
    return lambda now_, written_: (written_ - seconds_, None if began_after is None else written_ + began_after)


EMPTY, MINE = {"arc.dir": b""}, {"notes.txt": b"mine"}
unit, wanted_unit = {}, {}
for key_, make_, when_, wanted_ in (
        # (what the helper says, whether info is still there, what it holds afterwards)
        ("ArcGIS's pair, the folder and an empty arc.dir of one instant, 0.15 s after the tool was asked",
         lambda d_: info_folder(d_), asked_before(0.15), (True, False, None)),
        ("the same with the two 0.07 s apart, as on a busy processor",
         lambda d_: info_folder(d_, folder_age=0.07), asked_before(0.15), (True, False, None)),
        ("a pair 0.03 s after the tool was asked",
         lambda d_: info_folder(d_), asked_before(0.03), (True, False, None)),
        ("a pair 0.01 s after the tool was asked: too near to be told from before",
         lambda d_: info_folder(d_), asked_before(0.01), (False, True, EMPTY)),
        ("a pair that was there 0.15 s BEFORE the tool was asked, as another tool leaves one",
         lambda d_: info_folder(d_), asked_before(-0.15), (False, True, EMPTY)),
        ("a pair, and the moment the tool was asked is not known",
         lambda d_: info_folder(d_), lambda now_, written_: (None, None), (False, True, EMPTY)),
        ("a pair written a second and a half before the pass began",
         lambda d_: info_folder(d_), asked_before(0.15, 1.5), (True, False, None)),
        ("a pair written three seconds before the pass began",
         lambda d_: info_folder(d_), asked_before(0.15, 3.0), (False, True, EMPTY)),
        ("a pair stamped an hour in the future",
         lambda d_: info_folder(d_, folder_age=-3600.0, index_age=-3600.0),
         lambda now_, written_: (now_ - 0.15, None), (False, True, EMPTY)),
        ("an index with a table in it",
         lambda d_: info_folder(d_, (("arc.dir", b"x" * 380),)), asked_before(0.15),
         (False, True, {"arc.dir": b"x" * 380})),
        ("an empty index beside a table's file",
         lambda d_: info_folder(d_, (("arc.dir", b""), ("arc0000.dat", b""))), asked_before(0.15),
         (False, True, {"arc.dir": b"", "arc0000.dat": b""})),
        ("a person's old folder holding archive.txt, and the arc.dir just put into it",
         lambda d_: info_folder(d_, (("arc.dir", b""), ("archive.txt", b"mine")), folder_age=MONTH),
         asked_before(0.15), (True, True, {"archive.txt": b"mine"})),
        ("a person's own EMPTY folder made 0.1 s before the tool was asked, and the arc.dir put into it",
         lambda d_: info_folder(d_, folder_age=0.2), asked_before(0.1), (True, True, {})),
        ("an empty folder made 0.01 s after the tool was asked: too near to be told from before",
         lambda d_: info_folder(d_, folder_age=0.09), asked_before(0.1), (True, True, {})),
        ("a person's own empty arc.dir, written two seconds before the tool was asked, beside their notes.txt",
         lambda d_: info_folder(d_, (("arc.dir", b""), ("notes.txt", b"mine")), folder_age=MONTH, index_age=2.0),
         asked_before(-2.0), (False, True, {"arc.dir": b"", "notes.txt": b"mine"})),
        ("an arc.dir written just now that Windows says was MADE thirty days ago, in a person's old folder",
         lambda d_: info_folder(d_, folder_age=MONTH, index_made_age=MONTH), asked_before(0.15), (True, True, {})),
        ("an arc.dir made just now and last WRITTEN thirty days ago, as a copy of an old one is",
         lambda d_: info_folder(d_, folder_age=MONTH, index_age=MONTH, index_made_age=0.0),
         lambda now_, written_: (now_ - 0.15, None), (False, True, EMPTY)),
        ("a pair made thirty days ago",
         lambda d_: info_folder(d_, folder_age=MONTH, index_age=MONTH),
         lambda now_, written_: (now_ - 0.15, None), (False, True, EMPTY)),
        ("a person's folder with a file of theirs only",
         lambda d_: info_folder(d_, (("notes.txt", b"mine"),)), lambda now_, written_: (now_ - 0.15, None),
         (False, True, MINE)),
        ("nothing in it",
         lambda d_: info_folder(d_, ()), lambda now_, written_: (now_ - 0.15, None), (False, True, {})),
        ("a FILE named info",
         lambda d_: open(os.path.join(d_, "info"), "wb").close(), lambda now_, written_: (now_ - 0.15, None),
         (False, True, None)),
        ("a junction named info that leads to another folder's new pair",
         junction_to_pair, asked_before(0.15), (False, True, EMPTY))):
    d_ = os.path.join(info_work, "u%02d" % len(unit))
    os.makedirs(d_)
    asked_, since_ = when_(time.time(), make_(d_))
    said_ = MH.remove_new_empty_info_folder(os.path.join(d_, "t.dbf"), asked_, since_)
    unit[key_] = (said_, os.path.exists(os.path.join(d_, "info")), holds(d_))
    wanted_unit[key_] = wanted_
for link_ in junctions:
    try:
        os.rmdir(link_)                                          # the junction itself, not what it leads to
    except OSError:
        pass
wrong_unit = {k_: (unit[k_][0], unit[k_][1], None if unit[k_][2] is None else sorted(unit[k_][2]))
              for k_ in unit if unit[k_] != wanted_unit[k_]}
check("the helper that takes away what ArcGIS has left since the tool was asked: the folder info and its empty "
      "arc.dir go when both came after that moment, be they of one instant or 0.07 s apart; a pair that was "
      "there before the tool was asked, as another tool leaves one, stays, and so does everything when that "
      "moment is not known, is too near (0.01 s), or the arc.dir was written three seconds before the pass, a "
      "month ago or in the future; an index with a table in it and an empty index beside a table's file stay; "
      "a person's own folder named info STAYS, old or new, empty or not, and loses only the arc.dir put into "
      "it since; their own empty arc.dir stays; the arc.dir is judged by when it was written, not made; a "
      "folder with nothing, a FILE named info and a junction named info are not touched (%d cases)" % len(unit),
      not wrong_unit and len(unit) == 22, wrong_unit)
in_gdb = os.path.join(work, "info_holder.gdb")
arcpy.management.CreateFileGDB(work, "info_holder.gdb")
nowhere = os.path.join(info_work, "cwd")
os.makedirs(nowhere)
asked_ = min(info_folder(place_) for place_ in (in_gdb, nowhere)) - 0.15    # pairs the helper WOULD remove
was_cwd = os.getcwd()
os.chdir(nowhere)
try:
    other_places = {
        "a geodatabase's own folder": MH.remove_new_empty_info_folder(os.path.join(in_gdb, "t"), asked_),
        "a bare name with no folder": MH.remove_new_empty_info_folder("t", asked_),
        "no value": MH.remove_new_empty_info_folder("", asked_),
    }
finally:
    os.chdir(was_cwd)
still_there = {place_: holds(place_) == EMPTY for place_ in (in_gdb, nowhere)}
would_go = MH.remove_new_empty_info_folder(os.path.join(nowhere, "t.dbf"), asked_)
check("and it looks only beside a table in a plain folder: a pair it would remove there (and does, once the "
      "table is named in that folder) is left alone in a geodatabase's own folder, and in the current folder "
      "when the name is bare or empty", not any(other_places.values()) and all(still_there.values())
      and would_go and holds(nowhere) is None, (other_places, still_there, would_go, holds(nowhere)))
shutil.rmtree(os.path.join(in_gdb, "info"), ignore_errors=True)

# ... and through the toolbox: a table named without an extension, the optional parameters left out
info_runs = []
for label_, call in (
        ("Slope Zonal Statistics as Table", lambda o_: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, o_)),
        ("Aspect Zonal Statistics as Table", lambda o_: arcpy.jenness.AspectZonalStatisticsAsTable(zones, "Zone", aspect_tif, o_))):
    for case_, prepare, name_, same_as_before in (
            ("a folder with nothing in it", lambda d_: None, "t", None),
            ("a folder with an INFO table in it", lambda d_: arcpy.management.CreateTable(d_, "kept"), "t", True),
            ("a folder with an empty INFO workspace made thirty days ago",
             lambda d_: info_folder(d_, folder_age=MONTH, index_age=MONTH), "t", True),
            ("a person's own empty folder named info, made in the line before the call",
             lambda d_: os.makedirs(os.path.join(d_, "info")), "t", True),
            ("a person's folder named info with a file of theirs",
             lambda d_: info_folder(d_, (("notes.txt", b"mine"),), folder_age=MONTH), "t", True),
            ("a pair something else left in the line before the call",
             lambda d_: info_folder(d_), "t", True),
            ("a pair ArcGIS's own Table To Table left in the line before the call",
             lambda d_: arcpy.conversion.TableToTable(zones, d_, "other"), "t", True),
            ("a person's own empty arc.dir, written in the line before the call, beside their notes.txt",
             lambda d_: info_folder(d_, (("arc.dir", b""), ("notes.txt", b"mine")), folder_age=MONTH), "t", True),
            ("a pair something else left in the line before, the table named t.dbf",
             lambda d_: info_folder(d_), "t.dbf", True)):
        d_ = os.path.join(info_work, "r%02d" % len(os.listdir(info_work)))
        os.makedirs(d_)
        prepare(d_)
        before_ = holds(d_)
        try:
            call(os.path.join(d_, name_))
        except Exception as e_:                                  # noqa: BLE001
            info_runs.append((label_, case_, " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]))
            continue
        if not os.path.isfile(os.path.join(d_, "t.dbf")):
            info_runs.append((label_, case_, "no t.dbf", sorted(os.listdir(d_))))
        after_ = holds(d_)
        if same_as_before is None and after_ is not None:
            info_runs.append((label_, case_, "an info folder was left", sorted(after_)))
        if same_as_before and after_ != before_:
            info_runs.append((label_, case_, "the info folder that was there is changed",
                              None if before_ is None else {k_: len(v_) for k_, v_ in before_.items()},
                              None if after_ is None else {k_: len(v_) for k_, v_ in after_.items()}))
check("Slope and Aspect Zonal Statistics as Table, asked from a script for a table named without an extension "
      "and with the optional parameters left out: the table is t.dbf and no info folder is left beside it; a "
      "folder that already had an INFO table keeps its info folder byte for byte, as does an empty INFO "
      "workspace made thirty days ago; a person's own folder named info, empty and made in the line before the "
      "call, is still there and still empty, and one with a file of theirs holds that file and nothing more; "
      "an empty info folder that something else left in the line before the call (ArcGIS's own Table To Table "
      "among them) is still there with its arc.dir, and so is a person's own empty arc.dir",
      not info_runs, info_runs)
spaced = os.path.join(work, "info spaced")
os.makedirs(spaced)
try:
    arcpy.jenness.SlopeZonalStatisticsAsTable(zones, "Zone", slope_tif, os.path.join(spaced, "t"))
    said_spaced = "RAN %s" % sorted(os.listdir(spaced))
except Exception as e_:                                          # noqa: BLE001
    said_spaced = " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]
print("     (measured, not judged: the same call into a folder with a space in its name: %s)" % said_spaced)


# ... and what the table tools' wrapper hands to that helper
@pyt._folder_tables
class NotesItsTime(object):
    """A table tool whose own dialog code takes a while and notes the time in the middle of it."""
    inside = None

    def getParameterInfo(self):
        return []

    def updateParameters(self, parameters):
        time.sleep(0.05)
        NotesItsTime.inside = time.time()
        time.sleep(0.05)

    def updateMessages(self, parameters):
        return

    def execute(self, parameters, messages):
        return


handed = []
p_bare = arcpy.Parameter(displayName="Output table", name="out_table", datatype="DETable",
                         parameterType="Required", direction="Output")
p_named = arcpy.Parameter(displayName="Second table", name="out_table_2", datatype="DETable",
                          parameterType="Optional", direction="Output")
p_bare.value, p_named.value = os.path.join(info_work, "t"), os.path.join(info_work, "u.dbf")
real_helper = MH.remove_new_empty_info_folder
MH.remove_new_empty_info_folder = lambda *a_, **k_: handed.append((a_, k_)) or False
try:
    t_before = time.time()
    time.sleep(0.02)
    tool_ = NotesItsTime()
    tool_.getParameterInfo()
    time.sleep(0.02)
    t_between = time.time()
    time.sleep(0.02)
    tool_.updateParameters([p_bare, p_named])
finally:
    MH.remove_new_empty_info_folder = real_helper
one_ = handed[0][0] if len(handed) == 1 and len(handed[0][0]) == 3 and not handed[0][1] else (None, None, None)
check("the wrapper of the table tools asks the helper once in a pass, about the table that came with no "
      "extension and not about the one that came as u.dbf, and hands it two times: the moment the tool was "
      "asked for its parameters, and the moment the pass began, which is BEFORE the tool's own dialog code "
      "ran; the bare name has its .dbf afterwards",
      one_[0] == os.path.join(info_work, "t")
      and isinstance(one_[1], float) and isinstance(one_[2], float)
      and t_before < one_[1] < t_between < one_[2] < NotesItsTime.inside
      and (p_bare.valueAsText or "").endswith("t.dbf") and (p_named.valueAsText or "").endswith("u.dbf"),
      (handed, t_before, t_between, NotesItsTime.inside, p_bare.valueAsText, p_named.valueAsText))

# ---- 6e. a zone field named by a script ------------------------------------------------------------------
# (the eighth reader: zone_field="zone" where the field is Zone, or a field that is not there, was silently
# replaced by the first field, the ObjectID: every feature a zone of its own, and no word said)
zone_values = {r_[0] for r_ in arcpy.da.SearchCursor(zones, ["Zone"])}
given_field = []
for label_, call in (
        ("Slope, the optional parameters left out",
         lambda zf_, o_: arcpy.jenness.SlopeZonalStatisticsAsTable(zones, zf_, slope_tif, o_)),
        ("Slope, every parameter given",
         lambda zf_, o_: arcpy.jenness.SlopeZonalStatisticsAsTable(
             in_zone_data=zones, zone_field=zf_, in_raster=slope_tif, out_table=o_, ignore_nodata=True,
             statistics_type="All statistics", slope_units="Degrees (-90 to 90)", use_absolute=True)),
        ("Aspect, the optional parameters left out",
         lambda zf_, o_: arcpy.jenness.AspectZonalStatisticsAsTable(zones, zf_, aspect_tif, o_))):
    for zf_ in ("zone", "ZONE"):
        out_ = arcpy.CreateUniqueName("zf_given", gdb)
        try:
            call(zf_, out_)
            names_ = [f.name for f in arcpy.ListFields(out_) if f.type != "OID"]
            if "Zone" not in names_ or "OBJECTID_1" in names_:
                given_field.append((label_, zf_, "columns", names_[:5]))
            elif {r_[0] for r_ in arcpy.da.SearchCursor(out_, ["Zone"])} != zone_values:
                given_field.append((label_, zf_, "zones", sorted({r_[0] for r_ in arcpy.da.SearchCursor(out_, ["Zone"])})[:5]))
        except Exception as e_:                                  # noqa: BLE001
            given_field.append((label_, zf_, " ".join(("%s %s" % (e_, arcpy.GetMessages(2))).split())[:300]))
    out_ = arcpy.CreateUniqueName("zf_nope", gdb)
    try:
        call("Nope", out_)
        given_field.append((label_, "Nope", "RAN", [f.name for f in arcpy.ListFields(out_)][:4]))
    except Exception as e_:                                      # noqa: BLE001
        if "000800" not in str(e_) or arcpy.Exists(out_):
            given_field.append((label_, "Nope", " ".join(str(e_).split())[:300], arcpy.Exists(out_)))
check("a zone field named by a script: zone or ZONE where the field is Zone gives the zones of that field, in a "
      "column named Zone; a field that is not there is refused by ArcGIS (ERROR 000800) and no table is "
      "written; in neither case are the zones silently the features' object IDs. Both zonal tools, with the "
      "optional parameters left out and with every parameter given", not given_field, given_field)


class Flagged(object):
    """A parameter as the dialog code meets it: a real arcpy.Parameter for the value, and the two flags that
    only ArcGIS can set, held here."""

    def __init__(self, value_, altered_, validated_):
        self.p = arcpy.Parameter(displayName="p", name="p", datatype="GPString", parameterType="Optional",
                                 direction="Input")
        self.p.value = value_
        self.altered, self.hasBeenValidated = altered_, validated_

    valueAsText = property(lambda self: self.p.valueAsText)
    value = property(lambda self: self.p.value, lambda self, v_: setattr(self.p, "value", v_))


kept, wanted_kept = {}, {}
for key_, value_, altered_, other_validated, names_, wanted_ in (
        ("the field as it is named, first pass", "Zone", True, False, ["OBJECTID", "Zone"], "Zone"),
        ("other letters, first pass", "zone", True, False, ["OBJECTID", "Zone"], "Zone"),
        ("other letters, a later pass", "ZONE", True, True, ["OBJECTID", "Zone"], "Zone"),
        ("no field of the data, first pass", "Nope", True, False, ["OBJECTID", "Zone"], "Nope"),
        ("no field of the data, a later pass (other data were just chosen in the dialog)", "Nope", True, True,
         ["OBJECTID", "Zone"], "OBJECTID"),
        ("a value nobody gave, first pass", "Nope", False, False, ["OBJECTID", "Zone"], "OBJECTID"),
        ("nothing yet, first pass", None, False, False, ["OBJECTID", "Zone"], "OBJECTID"),
        ("no field of the data, and the data have no fields to offer", "Nope", True, True, [], "Nope")):
    data_, field_ = Flagged("zones", True, other_validated), Flagged(value_, altered_, False)
    pyt._keep_given_field([data_, field_], field_, names_)
    kept[key_], wanted_kept[key_] = field_.valueAsText, wanted_
wrong_kept = {k_: kept[k_] for k_ in kept if kept[k_] != wanted_kept[k_]}
check("the rule for a field parameter whose list has just been filled (flags held by stand-ins around real "
      "parameters): the field as named stays; other letters become the field's own name on any pass; a name "
      "that is no field stays on the first pass, for ArcGIS to refuse, and gives way to the first name on a "
      "later pass, when other data were just chosen in the dialog; a value nobody gave, or none, becomes the "
      "first name; with no names to offer nothing is changed", not wrong_kept, wrong_kept)

check("after all the runs no table a .csv was built in is left in the memory workspace, and no half-written file "
      "in the folder", in_memory() == [] and not [f for f in os.listdir(folder) if f.endswith(".writing")],
      (in_memory(), [f for f in os.listdir(folder) if f.endswith(".writing")]))
sections = open(os.path.join(folder, "schema.ini"), encoding="utf-8").read()
csvs = sorted(f for f in os.listdir(folder) if f.lower().endswith(".csv"))
check("the folder's schema.ini has one section for each .csv the tools wrote there",
      all(sections.count("[%s]" % f) == 1 for f in csvs) and len(csvs) >= 18, [f for f in csvs if sections.count("[%s]" % f) != 1])

print()
print("%d passed, %d failed" % (passed, failed))
for leftover in (src, two):
    try:
        arcpy.management.Delete(leftover)
    except Exception:                                            # noqa: BLE001
        pass
shutil.rmtree(work, ignore_errors=True)
sys.exit(0 if failed == 0 else 1)
