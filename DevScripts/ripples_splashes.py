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
"""Cuts the recording of ten splashes into ten small files for the Ripples window.

Jeff Jenness, 28 December 2026: "I downloaded water_splash_10shots.wav and I
like it.  When you cut it up, can you also save the pieces in a
lower-resolution format that take less space?  We don't need perfect audio
for this tool, and the original .wav file is 2.64 MB."

The recording is "water_splash_10shots.wav" by vibe_crc, from Freesound
(https://freesound.org/s/50623/), which its page gives under Creative
Commons 0 (the public domain): "Ten various splashes. I recorded sounds
resulted from dropping small stones into a plastic bucket full of water."
It is 15.7 seconds of one channel at 44,100 samples a second, each sample a
32-bit number.

Each splash is written as a WAV file of its own, splash_01.wav to
splash_10.wav: one channel, 22,050 samples a second, 16 bits. That is a
quarter of the bytes for each second of sound, and only the seconds of the
splashes are kept. WAV and not MP3, for two reasons: an MP3 file begins with
a few hundredths of a second of silence that its coding puts there, and a
splash is to be heard at the click; and nothing needs to be installed to
write a WAV file.

What is done to the sound, and nothing else:
  - a sound between two splashes that is less than a twentieth as loud as
    the loudest splash is left out (there is one, at 13.1 seconds: a drip
    or a touch of the bucket, a twenty-eighth as loud);
  - a splash begins 6 thousandths of a second before it is first heard and
    ends when it has died away into the hiss of the recording (or shortly
    before the next splash), with a short fade at each end so that no cut
    is heard as a click;
  - it is brought to half the samples a second (scipy's resample_poly,
    which filters first so that nothing folds back);
  - the splashes are evened out a little: the quietest was an eighth as
    loud as the loudest (peaks 0.09 and 0.70), which would make one click
    near silent and the next startling. Each keeps its place in the order
    of loudness, at about the square root of the old ratio.

Usage:  python ripples_splashes.py <the downloaded WAV file> <folder to write to>
Run with Pro's Python (numpy and scipy; nothing else). The downloaded file
is only ever read as numbers.
"""
import os
import struct
import sys

import numpy as np
from scipy.signal import resample_poly

OUT_RATE = 22050
LEAD = 0.006            # seconds kept before a splash is first heard
FADE_IN = 0.003
FADE_OUT = 0.060
LONGEST = 1.8           # seconds: no splash is kept longer
LOUDEST = 0.80          # the peak of the loudest piece, of full scale
FAINT = 0.05            # of the loudest splash: anything fainter is no splash


def read_wav(path):
    """The samples (one channel, -1 to 1) and the samples a second."""
    b = open(path, "rb").read()
    if b[:4] != b"RIFF" or b[8:12] != b"WAVE":
        raise SystemExit("not a WAV file: " + path)
    i, fmt, data = 12, None, None
    while i + 8 <= len(b):
        cid, n = b[i:i + 4], struct.unpack("<I", b[i + 4:i + 8])[0]
        if cid == b"fmt ":
            fmt = b[i + 8:i + 8 + n]
        elif cid == b"data":
            data = b[i + 8:i + 8 + n]
        i += 8 + n + (n & 1)
    if fmt is None or data is None:
        raise SystemExit("no sound in " + path)
    tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 3 and bits == 32:
        x = np.frombuffer(data, "<f4").astype(np.float64)
    elif tag == 1 and bits == 16:
        x = np.frombuffer(data, "<i2").astype(np.float64) / 32768.0
    else:
        raise SystemExit("a kind of WAV this script does not read: tag %d, %d bits" % (tag, bits))
    x = x[:len(x) // channels * channels].reshape(-1, channels).mean(axis=1)
    return x, rate


def loudness(x, rate, seconds):
    """How loud the sound is around each sample (root mean square)."""
    n = max(1, int(rate * seconds))
    return np.sqrt(np.convolve(x * x, np.ones(n) / n, "same"))


def find(x, rate):
    """Where each splash begins and ends, in samples."""
    fine = loudness(x, rate, 0.004)
    slow = loudness(x, rate, 0.030)
    hiss = float(np.percentile(slow, 20))
    loud = np.flatnonzero(fine > max(hiss * 6.0, fine.max() * 0.02))
    groups, first, last = [], loud[0], loud[0]
    for k in loud[1:]:
        if k - last > rate * 0.25:
            groups.append((first, last))
            first = k
        last = k
    groups.append((first, last))
    groups = [g for g in groups if g[1] - g[0] > rate * 0.05]      # a tick of a hundredth of a second is no splash
    cuts = []
    for n, (a, z) in enumerate(groups):
        begin = a
        while begin > 0 and fine[begin] > hiss * 2.5 and a - begin < rate * 0.05:
            begin -= 1
        begin = max(0, begin - int(rate * LEAD))
        limit = min(len(x), begin + int(rate * LONGEST))
        if n + 1 < len(groups):
            limit = min(limit, groups[n + 1][0] - int(rate * 0.06))
        end = z
        quiet = 0
        while end < limit:
            quiet = quiet + 1 if slow[end] < hiss * 1.6 else 0
            if quiet > rate * 0.05:
                break
            end += 1
        cuts.append((begin, min(limit, end)))
    return cuts, hiss


def write_wav(path, x, rate):
    pcm = np.clip(np.round(x * 32767.0), -32768, 32767).astype("<i2").tobytes()
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVE")
        f.write(b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16))
        f.write(b"data" + struct.pack("<I", len(pcm)))
        f.write(pcm)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    source, folder = sys.argv[1], sys.argv[2]
    x, rate = read_wav(source)
    if rate != 2 * OUT_RATE:
        raise SystemExit("written for a recording of %d samples a second; this one has %d" % (2 * OUT_RATE, rate))
    cuts, hiss = find(x, rate)
    print("%d splashes in %.1f s; the hiss of the recording is %.5f" % (len(cuts), len(x) / rate, hiss))
    peaks = [float(np.abs(x[a:z]).max()) for a, z in cuts]
    most = max(peaks)
    for (a, z), peak in zip(cuts, peaks):
        if peak < FAINT * most:
            print("  left out: a sound at %.3f s, peak %.3f (a splash is at least %.3f)" % (a / rate, peak, FAINT * most))
    cuts = [c for c, peak in zip(cuts, peaks) if peak >= FAINT * most]
    peaks = [peak for peak in peaks if peak >= FAINT * most]
    os.makedirs(folder, exist_ok=True)
    total = 0
    for n, ((a, z), peak) in enumerate(zip(cuts, peaks), 1):
        piece = x[a:z].copy()
        fi, fo = int(rate * FADE_IN), min(int(rate * FADE_OUT), len(piece) // 3)
        piece[:fi] *= 0.5 - 0.5 * np.cos(np.pi * np.arange(fi) / fi)
        piece[len(piece) - fo:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(fo) / fo)
        piece = resample_poly(piece, 1, 2)
        wanted = LOUDEST * (peak / most) ** 0.5
        piece *= wanted / float(np.abs(piece).max())
        name = os.path.join(folder, "splash_%02d.wav" % n)
        write_wav(name, piece, OUT_RATE)
        size = os.path.getsize(name)
        total += size
        print("  splash_%02d.wav  from %6.3f s, %5.3f s long, peak %.3f -> %.3f, %6d bytes"
              % (n, a / rate, (z - a) / rate, peak, wanted, size))
    print("%d files, %d bytes in all (the recording: %d bytes)" % (len(cuts), total, os.path.getsize(source)))


if __name__ == "__main__":
    main()
