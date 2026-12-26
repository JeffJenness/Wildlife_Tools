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

"""The small helpers written in the pass over the tracker's unchecked lines
(26 December 2026), each asked directly. None of them asks a server
anything, and nothing is written outside a temporary folder.

Needs ArcGIS Pro's Python (the engines import numpy; arcpy is not used).
"""
import datetime
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "WildlifeTools", "Toolboxes"))

import accuracy_assessment as AA                                 # noqa: E402
import gbif_occurrences as G                                     # noqa: E402
import prism_climate as PC                                       # noqa: E402
import prism_summary as PS                                       # noqa: E402
import weather_stations as WS                                    # noqa: E402

PASSED, FAILED = [0], [0]


def check(name, ok, detail=""):
    if ok:
        PASSED[0] += 1
    else:
        FAILED[0] += 1
        print("FAILED: {} {}".format(name, detail))


def error_of(call):
    try:
        call()
    except Exception as e:                                       # noqa: BLE001
        return e
    return None


def main():
    # --- a server's words that repeat the sign-in are never shown (GBIF, Movebank) -----------------------
    acct = ("some.user", "p@ss word/1")
    check("the password as typed", G.holds_sign_in("bad login p@ss word/1 given", acct))
    check("the password URL-encoded", G.holds_sign_in("x=p%40ss%20word%2F1", acct))
    check("the password as a form value", G.holds_sign_in("x=p%40ss+word%2F1", acct))
    import base64
    token = base64.b64encode(b"some.user:p@ss word/1").decode("ascii")
    check("the Basic header's token", G.holds_sign_in("Authorization: Basic " + token, acct))
    check("words without it", not G.holds_sign_in("Unauthorized", acct))
    check("no account, no text", not G.holds_sign_in("x", None) and not G.holds_sign_in("", acct))
    check("an empty password matches nothing", not G.holds_sign_in("anything", ("u", "")))

    # --- the keys of the sources to leave out ---------------------------------------------------------------
    k = "50C9509D-22C7-4A22-A47D-8C48425EF4A7"
    check("a key in capitals becomes GBIF's small letters", G.source_keys([k]) == [k.lower()])
    check("braces and blanks are dropped, a repeat is given once",
          G.source_keys([" {" + k + "} ", k.lower()]) == [k.lower()])
    e = error_of(lambda: G.source_keys(["iNaturalist Research-grade Observations"]))
    check("a title in place of a key stops the tool", isinstance(e, G.GbifError) and "dataset key" in str(e), repr(e))
    check("nothing given", G.source_keys(None) == [] and G.source_keys([]) == [])

    # --- only a time-out is "did not answer in time" -------------------------------------------------------
    check("a time-out", "did not answer in time" in G.silence_words("GBIF", TimeoutError("timed out")))
    check("a reset connection is said as that",
          "broke off the connection or its answer" in G.silence_words("GBIF", ConnectionResetError("reset by peer"))
          and "in time" not in G.silence_words("GBIF", ConnectionResetError("reset by peer")))

    # --- text cut to the bytes of a dBASE column, never through a character ---------------------------------
    check("plain letters", G.cut_utf8("abcdefghijk", 10) == "abcdefghij")
    check("e-acute (2 bytes each): five fit in 10 bytes", G.cut_utf8("\u00e9" * 6, 10) == "\u00e9" * 5)
    check("an odd limit never splits a character", G.cut_utf8("\u00e9" * 6, 9) == "\u00e9" * 4)
    check("emoji (4 bytes each)", G.cut_utf8("\U0001F98C" * 5, 10) == "\U0001F98C" * 2)
    check("a column is sized by the bytes of its longest value",
          PS.dbf_text_length(10, ["abc", "\u00e9" * 8, None]) == 16)
    check("never past 254, never under the field's own length",
          PS.dbf_text_length(10, ["x" * 400]) == 254 and PS.dbf_text_length(20, ["abc"]) == 20
          and PS.dbf_text_length(None, []) == 1)
    check("dbf_text: plain text is cut by characters", PS.dbf_text("abcdefghijk", 10) == "abcdefghij")
    check("dbf_text: text that fits is left alone", PS.dbf_text("\u00e9" * 5, 10) == "\u00e9" * 5)
    check("dbf_text: longer text is cut by bytes, whole characters only",
          PS.dbf_text("\u00e9" * 6, 9) == "\u00e9" * 4 and PS.dbf_text(None, 5) is None)

    # --- a date-time of the naming field loses its fraction of a second ----------------------------------
    late = datetime.datetime(2026, 12, 31, 23, 59, 59, 600000)
    check("23:59:59.6 stays on its own day", PS.id_value(late) == datetime.datetime(2026, 12, 31, 23, 59, 59))
    whole = datetime.datetime(2026, 1, 1, 0, 0, 0)
    check("a whole second is returned as it is", PS.id_value(whole) is whole)
    check("anything else is returned as it is", PS.id_value("A-7") == "A-7" and PS.id_value(7) == 7
          and PS.id_value(None) is None)

    # --- a rectangle's numbers for the metadata --------------------------------------------------------------
    box = [[(-112.5, 34.5), (-111.0, 34.5), (-111.0, 35.5), (-112.5, 35.5), (-112.5, 34.5)]]
    words = G.rectangle_words([box])
    check("a rectangle of degrees", words == "a rectangle (longitude {} to {}, latitude {} to {})".format(
        G._num(-112.5), G._num(-111.0), G._num(34.5), G._num(35.5)), words)
    two = G.rectangle_words([[[(170, -10), (180, -10), (180, 10), (170, 10), (170, -10)]],
                             [[(-180, -10), (-170, -10), (-170, 10), (-180, 10), (-180, -10)]]])
    check("a rectangle on both sides of 180 degrees gives each part", "; and " in two and two.count("longitude") == 2, two)
    lean = G.rectangle_words([[[(0, 0), (2, 1), (1, 3), (-1, 2), (0, 0)]]])
    check("a rectangle whose sides lean is inside its numbers",
          "in a projected coordinate system (inside " in lean, lean)
    check("no polygons", G.rectangle_words([]) == "a rectangle" and G.rectangle_words(None) == "a rectangle")

    # --- PRISM's sentence on a variable's range ------------------------------------------------------------
    check("a small number keeps two digits that say something", PC.range_number(0.04) == "0.04"
          and PC.range_number(0.00123) == "0.0012")
    check("1 or more, and 0, as before", PC.range_number(12.345) == "12.3" and PC.range_number(0) == "0.0"
          and PC.range_number(-3.21) == "-3.2" and PC.range_number(1234.5) == "1,234.5")
    check("a number that rounds to nothing is 0.0, not -0", PC.range_number(-1e-30) == "0.0"
          and PC.range_number(1e-30) == "0.0")
    check("a number that rounds to 1 is written as 1 is", PC.range_number(0.999) == "1.0"
          and PC.range_number(-0.9996) == "-1.0" and PC.range_number(0.5) == "0.5" and PC.range_number(-0.04) == "-0.04")

    # --- Weather Station Data ---------------------------------------------------------------------------------
    check("kilometres in a degree of latitude at the equator", WS.KM_PER_DEGREE_LAT == 110.57)
    e = error_of(lambda: WS.check_dates(WS.STEP_DAILY, "2026-03-01", "2026-02-01"))
    check("dates the wrong way round stop the run", isinstance(e, WS.StationError) and "is before the first" in str(e), repr(e))
    e = error_of(lambda: WS.check_dates(WS.STEP_DAILY, None, "2026-02-01"))
    check("a date not given stops the run", isinstance(e, WS.StationError), repr(e))
    ahead = (datetime.date.today() + datetime.timedelta(days=40)).isoformat()
    e = error_of(lambda: WS.check_dates(WS.STEP_DAILY, ahead, ahead))
    check("a first date after today stops the run", isinstance(e, WS.StationError) and "after today" in str(e), repr(e))
    check("usable dates pass", error_of(lambda: WS.check_dates(WS.STEP_DAILY, "2020-01-01", "2020-12-31")) is None)
    w = WS.not_written_words("D:\\stations", "https://example.org/a.csv", OSError(28, "No space left on device"))
    check("a full drive is said as a fault of the folder, not of NOAA",
          "could not be written to" in w and "not of NOAA" in w and "No space left" in w, w)

    # --- Classification Accuracy: a class named INF or NaN is a class ---------------------------------------
    got = [AA._canon_label(v) for v in [1, 1.0, "1", " 1 ", "INF", "nan", float("nan"), "Forest", None, "1_000"]]
    check("labels", got[:4] == [1, 1, 1, 1] and got[4:6] == ["INF", "nan"] and got[6] is None
          and got[7:] == ["Forest", None, "1_000"], repr(got))
    check("text that only Python reads as a number is not one",
          not AA._is_number("INF") and not AA._is_number("nan") and not AA._is_number("1_000")
          and AA._is_number("1e3") and AA._is_number(" -2.5 ") and not AA._is_number(float("inf")))

    print("{} passed, {} failed".format(PASSED[0], FAILED[0]))
    return 1 if FAILED[0] else 0


if __name__ == "__main__":
    sys.exit(main())
