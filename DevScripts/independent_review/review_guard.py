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

"""The guard of an independent review folder.  It is NOT part of the add-in and is not under review.

A review runs the add-in's tools on the owner's own computer, under the owner's own Windows login, with nobody
watching.  Three things on that computer must stay as they are, whatever a script of the review does:

  1. THE OWNER'S SETTINGS.  PRISM Climate Data and Weather Station Data remember the folder a run is given
     for its downloaded files, in a file of the Windows user, and use a folder of the user's home when none is
     given.  In a process that has imported this module, the folder of local application data (the
     LOCALAPPDATA variable) and the home folder ("~") are folders inside ``review_output\\_user``, so both
     land there.
  2. THE OWNER'S SIGN-INS.  Three tools read a sign-in from Windows Credential Manager (GBIF, Copernicus,
     Movebank).  Here every such read answers "nothing is stored", as on a computer where the user never
     signed in, and nothing can be written to Credential Manager or deleted from it.
  3. THE DATA PROVIDERS.  A connection made by Python goes through only to the hosts in ALLOWED_HOSTS, which
     the review brief lists for this tool.  Any other connection is refused with an error that names this
     guard.  The connections that are allowed are COUNTED, for the whole review and over all of its scripts,
     in ``review_output\\_user\\provider_requests.log``: after REQUEST_LIMIT of them every further one is
     refused, and they are spaced REQUEST_SPACING seconds apart, also between scripts that run at the same
     time.  The requests go out from the owner's own connection, and a provider that is asked too much may
     shut the owner out.  (Reads that GDAL makes on its own are not seen here: the brief's rules cover those.)

Every tool of the toolbox reloads its engine modules when it runs (importlib.reload), which would undo a change
made to a module.  So the three are done beneath the modules: in the environment of the process, in the calls to
Windows, and in Python's socket module.  They hold for a module that was reloaded and for a copy of a module.

It is a net under the brief's rules, to catch a mistake.  It is not a wall: code that set out to pass it could.

USE: the first lines of every script that imports the toolbox or one of its modules put this folder on the path
and then:

    import review_guard

It imports arcpy, puts the add-in's Toolboxes folder on the path, and makes the three changes above.  The
toolbox then loads as usual:  arcpy.ImportToolbox(review_guard.PYT)  ->  arcpy.jenness.<Tool>(...)
"""
import ctypes
import importlib
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ADDIN = os.path.join(HERE, "addin")
TOOLBOXES = os.path.join(ADDIN, "WildlifeTools", "Toolboxes")
PYT = os.path.join(TOOLBOXES, "JennessEnterprisesTools.pyt")
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "review_output")
USER = os.path.join(OUT, "_user")
LOCAL = os.path.join(USER, "LocalAppData")
HOME = os.path.join(USER, "home")

# Written by the builder of the folder: the hosts this review may reach from Python, and the policy in words.
ALLOWED_HOSTS = frozenset(())          # the builder rewrites this line for each tool
NETWORK = "offline"                     # the builder rewrites this line: "live" or "offline"
REQUEST_LIMIT = 0                       # the builder rewrites this line: connections to the providers, in all
REQUEST_SPACING = 1.0                   # seconds between two connections to a provider

_LOCAL = ("localhost", "::1", socket.gethostname().lower())
_LEDGER = os.path.join(USER, "provider_requests.log")

import arcpy  # noqa: E402,F401   ArcGIS starts, and takes out its licence, before anything is changed

if TOOLBOXES not in sys.path:
    sys.path.insert(0, TOOLBOXES)


# ---- 1. the owner's settings ----------------------------------------------------------------------------

os.makedirs(LOCAL, exist_ok=True)
os.makedirs(HOME, exist_ok=True)
os.environ["LOCALAPPDATA"] = LOCAL

_expanduser = os.path.expanduser


def _guarded_expanduser(path):
    """"~" is the review's own home folder.  ("~name" and everything else go to Python's own function.)"""
    text = os.fspath(path)
    if isinstance(text, str) and (text == "~" or text[:2] in ("~/", "~\\")):
        return HOME + text[1:]
    return _expanduser(path)


os.path.expanduser = _guarded_expanduser


# ---- 2. the owner's sign-ins ----------------------------------------------------------------------------

_CREDENTIAL_CALLS = ("CredReadW", "CredReadA", "CredEnumerateW", "CredEnumerateA", "CredReadDomainCredentialsW",
                     "CredReadDomainCredentialsA", "CredWriteW", "CredWriteA", "CredDeleteW", "CredDeleteA")


def _nothing_stored():
    def call(*_args, **_kwargs):
        ctypes.set_last_error(1168)           # ERROR_NOT_FOUND: what Windows says when there is no such sign-in
        return 0
    return call


class _GuardedWinDLL(ctypes.WinDLL):
    """advapi32 as on a computer where nothing is stored.  Every other library is as it was."""

    def __init__(self, name, *args, **kwargs):
        super().__init__(name, *args, **kwargs)
        if "advapi32" in str(name).lower():
            for call in _CREDENTIAL_CALLS:
                setattr(self, call, _nothing_stored())


ctypes.WinDLL = _GuardedWinDLL
ctypes.windll = ctypes.LibraryLoader(_GuardedWinDLL)


def shield(module):
    """The same three things done to one module directly, as a second layer.  A reload undoes them, so the
    reload below does them again."""
    name = getattr(module, "SETTINGS_NAME", None)
    folder = getattr(module, "FOLDER_NAME", None)
    if name and hasattr(module, "settings_path"):
        module.settings_path = lambda n=name: os.path.join(LOCAL, "JennessEnterprises", "WildlifeTools", n)
    if folder and hasattr(module, "default_folder"):
        module.default_folder = lambda f=folder: os.path.join(HOME, f)
    if hasattr(module, "_read_windows_credential"):
        module._read_windows_credential = lambda target: None
    return module


_reload = importlib.reload


def _guarded_reload(module):
    return shield(_reload(module))


importlib.reload = _guarded_reload


# ---- 3. the data providers ------------------------------------------------------------------------------

def _allowed(host):
    """A host named in ALLOWED_HOSTS (a name that begins with a period allows every host that ends with it),
    or this computer itself."""
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip().lower().rstrip(".")
    if host in _LOCAL or host == "" or host.startswith("127."):
        return True
    return any(host == a or (a.startswith(".") and host.endswith(a)) for a in ALLOWED_HOSTS)


def _refuse(host):
    raise OSError("review guard: a connection to {} is not allowed in this review (see \"The web and "
                  "accounts\" in REVIEW_BRIEF.md). This refusal is the guard's, not the tool's.".format(host))


def _is_local(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host or "").strip().lower().rstrip(".")
    return host in _LOCAL or host == "" or host.startswith("127.")


def requests_made():
    """How many connections to the providers this review has made so far, over all of its scripts."""
    try:
        with open(_LEDGER, "r", encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())
    except OSError:
        return 0


def _count_request(host):
    """One more connection to a provider: written to the ledger, refused past REQUEST_LIMIT, and held back until
    REQUEST_SPACING seconds have passed since the one before it.  The ledger is locked while this is done, so
    two scripts that run at the same time take their turns."""
    import msvcrt
    import time
    os.makedirs(USER, exist_ok=True)
    with open(_LEDGER, "a+", encoding="utf-8") as f:
        f.seek(0)
        for _ in range(12):                       # each try waits up to ten seconds for the other script
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                break
            except OSError:
                f.seek(0)
        else:
            raise OSError("review guard: the count of requests could not be read, so the connection to {} was "
                          "not made. This refusal is the guard's, not the tool's.".format(host))
        try:
            f.seek(0)
            lines = [line for line in f.read().splitlines() if line.strip()]
            if len(lines) >= REQUEST_LIMIT:
                raise OSError("review guard: this review has made its {} requests to the data provider, which is "
                              "the limit (see \"The web and accounts\" in REVIEW_BRIEF.md), so the connection to "
                              "{} was not made. Make no further request: work from the answers already kept. "
                              "This refusal is the guard's, not the tool's.".format(REQUEST_LIMIT, host))
            try:
                last = float(lines[-1].split("\t")[0]) if lines else 0.0
            except ValueError:
                last = 0.0
            wait = last + REQUEST_SPACING - time.time()
            if wait > 0:
                time.sleep(min(wait, REQUEST_SPACING))
            f.seek(0, os.SEEK_END)
            f.write("{:.3f}\t{}\t{}\n".format(time.time(), host, os.path.basename(sys.argv[0] or "")))
            f.flush()
        finally:
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass


_create_connection = socket.create_connection
_getaddrinfo = socket.getaddrinfo


def _guarded_connection(address, *args, **kwargs):
    host = address[0] if isinstance(address, (tuple, list)) and address else address
    if not _allowed(host):
        _refuse(host)
    if not _is_local(host):
        _count_request(host)
    return _create_connection(address, *args, **kwargs)


def _guarded_getaddrinfo(host, *args, **kwargs):
    """Every library that connects by name asks for the address first, whichever way it then connects."""
    if not _allowed(host):
        _refuse(host)
    return _getaddrinfo(host, *args, **kwargs)


socket.create_connection = _guarded_connection
socket.getaddrinfo = _guarded_getaddrinfo

import gbif_occurrences  # noqa: E402
import prism_climate  # noqa: E402
import weather_stations  # noqa: E402

for _m in (gbif_occurrences, prism_climate, weather_stations):
    shield(_m)

sys.stderr.write("review guard: settings and default folders are in review_output\\_user; stored sign-ins read "
                 "as none; Python may connect to: {}.\n".format(", ".join(sorted(ALLOWED_HOSTS)) or "no host"))
if ALLOWED_HOSTS:
    sys.stderr.write("review guard: {} of the {} requests to the data provider allowed in this review have been "
                     "made.\n".format(requests_made(), REQUEST_LIMIT))
