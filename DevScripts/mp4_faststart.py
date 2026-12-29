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
"""Puts the index of an MP4 video before its pictures, and says what the file holds.

    python mp4_faststart.py <video.mp4> [<new file.mp4>]

With one file named, the file is only described. With two, the second is
written and both are described.

An MP4 file is a row of boxes. One of them ("moov") is the index: which
tracks there are, and where in the file each picture lies. Another ("mdat")
holds the pictures. The encoder of Windows (frames_to_mp4.ps1) writes the
index last. A browser that plays a video from a web page needs the index
before it can show anything, so with the index last it has to ask the
server for the end of the file first. With the index first it plays as the
file arrives. Moving the index pushes the pictures further into the file by
the length of the index, so every place the index names is raised by that
length. Nothing else is changed: the pictures are the same bytes.

Only the Python that ships with ArcGIS Pro is needed (no packages).
"""
import struct
import sys

CONTAINERS = {"moov", "trak", "mdia", "minf", "stbl", "edts", "udta"}


def boxes(buf, start, end):
    """The boxes between two places: (kind, where it begins, where its content begins, where it ends)."""
    at = start
    while at + 8 <= end:
        size, kind = struct.unpack(">I4s", buf[at:at + 8])
        head = 8
        if size == 1:
            size = struct.unpack(">Q", buf[at + 8:at + 16])[0]
            head = 16
        elif size == 0:
            size = end - at
        if size < head or at + size > end:
            raise ValueError("a box of the file is not whole: %r at %d" % (kind, at))
        yield kind.decode("latin1"), at, at + head, at + size
        at += size


def raise_places(moov, start, end, by):
    """Adds `by` to every place in the file that the index names (boxes stco and co64)."""
    count = 0
    for kind, _, inner, stop in boxes(moov, start, end):
        if kind in CONTAINERS:
            count += raise_places(moov, inner, stop, by)
        elif kind == "stco":
            n = struct.unpack(">I", moov[inner + 4:inner + 8])[0]
            for i in range(n):
                at = inner + 8 + 4 * i
                place = struct.unpack(">I", moov[at:at + 4])[0] + by
                if place >= 1 << 32:
                    raise ValueError("the file is too large for its kind of index")
                moov[at:at + 4] = struct.pack(">I", place)
            count += n
        elif kind == "co64":
            n = struct.unpack(">I", moov[inner + 4:inner + 8])[0]
            for i in range(n):
                at = inner + 8 + 8 * i
                moov[at:at + 8] = struct.pack(">Q", struct.unpack(">Q", moov[at:at + 8])[0] + by)
            count += n
    return count


def faststart(data):
    """The same video with its index before its pictures; the same bytes if it already is so."""
    tops = list(boxes(data, 0, len(data)))
    kinds = [t[0] for t in tops]
    if kinds.count("moov") != 1 or kinds.count("mdat") != 1:
        raise ValueError("expected one index and one box of pictures, found: " + ", ".join(kinds))
    moov = tops[kinds.index("moov")]
    mdat = tops[kinds.index("mdat")]
    if moov[1] < mdat[1]:
        return data
    index = bytearray(data[moov[1]:moov[3]])
    raise_places(index, 8, len(index), len(index))
    out = bytearray()
    for kind, begin, _, stop in tops:
        if kind == "moov":
            continue
        if kind == "mdat":
            out += index
        out += data[begin:stop]
    return bytes(out)


def describe(data):
    """Lines that say what the file holds."""
    lines = ["boxes, in order: " + ", ".join("%s %d" % (k, stop - begin) for k, begin, _, stop in boxes(data, 0, len(data)))]

    def find(start, end, *path):
        for kind, _, inner, stop in boxes(data, start, end):
            if kind == path[0]:
                if len(path) == 1:
                    yield inner, stop
                else:
                    yield from find(inner, stop, *path[1:])

    for a, b in find(0, len(data), "moov", "trak"):
        kind = codec = "?"
        wide = high = samples = keys = scale = length = 0
        first_place = None
        for inner, _ in find(a, b, "mdia", "hdlr"):
            kind = data[inner + 8:inner + 12].decode("latin1")
        for inner, _ in find(a, b, "mdia", "mdhd"):
            if data[inner] == 1:
                scale, length = struct.unpack(">IQ", data[inner + 20:inner + 32])
            else:
                scale, length = struct.unpack(">II", data[inner + 12:inner + 20])
        for sa, sb in find(a, b, "mdia", "minf", "stbl"):
            for k, _, inner, _ in boxes(data, sa, sb):
                if k == "stsd":
                    codec = data[inner + 12:inner + 16].decode("latin1")
                    if kind == "vide":
                        wide, high = struct.unpack(">HH", data[inner + 40:inner + 44])
                elif k == "stsz":
                    samples = struct.unpack(">I", data[inner + 8:inner + 12])[0]
                elif k == "stss":
                    keys = struct.unpack(">I", data[inner + 4:inner + 8])[0]
                elif k == "stco" and struct.unpack(">I", data[inner + 4:inner + 8])[0]:
                    first_place = struct.unpack(">I", data[inner + 8:inner + 12])[0]
                elif k == "co64" and struct.unpack(">I", data[inner + 4:inner + 8])[0]:
                    first_place = struct.unpack(">Q", data[inner + 8:inner + 16])[0]
        lines.append("track %s: %s, %d by %d, %d pictures (%d of them whole ones), %.4f s; its first picture lies at byte %s"
                     % (kind, codec, wide, high, samples, keys, length / scale if scale else 0.0, first_place))
    return lines


def main(argv):
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    data = open(argv[1], "rb").read()
    print(argv[1])
    for line in describe(data):
        print("  " + line)
    if len(argv) == 3:
        new = faststart(data)
        with open(argv[2], "wb") as f:
            f.write(new)
        print(argv[2] + ("  (the index was first already: a copy)" if new == data else ""))
        for line in describe(new):
            print("  " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
