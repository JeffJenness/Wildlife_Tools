# The splashes of the Ripples window

The ten files splash_01.wav to splash_10.wav in this folder are the ten splashes of one recording:

**"water_splash_10shots.wav" by vibe_crc**, at Freesound: https://freesound.org/s/50623/

License, as the recording's page at Freesound gives it: Creative Commons 0 (public domain).

The recordist's description: "Ten various splashes.  I recorded sounds resulted from dropping small stones into a plastic bucket full of water."

## What was changed for this software

The recording (15.7 seconds, 44,100 samples a second) was cut into its ten splashes by `DevScripts/ripples_splashes.py` in the source code of these tools.  Each splash:

- begins just before it is first heard and ends where it has died away, with a short fade at each end;
- was brought to 22,050 samples a second and 16 bits, to make the files small;
- was evened out in loudness a little (the quietest splash was an eighth as loud as the loudest).

A faint sound between two of the splashes, at 13.1 seconds, was left out.

Creative Commons 0 asks for no credit.  The credit is given all the same.
