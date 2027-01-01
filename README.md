# wscs
BBC World Service Content Server

`mdigen` builds a DRM multiplex (FAC, SDC and the MSC streams: audio, text messages, data) from an
XML description and sends it as MDI (DCP/AF packets, ETSI TS 102 820 and TS 102 821) over UDP or to
a file. A DRM modulator takes it from there: Dream (<https://github.com/Drm-tools/dream/tree/rafael2k-main>, `rafael2k-main`)
with `--mdiin`. Dream can also decode the MDI directly, without a modulator, with `--rsiin`.

What is new in this fork, all tested with Dream `rafael2k-main`:

- live audio encoding in `mdigen` itself: AAC, HE-AAC, HE-AAC v2 and xHE-AAC (below);
- several services in one channel (two xHE-AAC audio services on air on 2026-11-30);
- data services: MOT slideshow and Journaline (below). This needed two fixes in `mdigen`: the MOT
  input directory is scanned again (the FAM monitor it relied on is gone, so no file was ever sent),
  and a packet-mode stream with spare room no longer hangs `mdigen` (the filler packet replaced the
  frame instead of being added to it);
- on air through Dream's modulator into an sBitx (radiod), locked to the content server's clock
  (below);
- the fdk-aac fork as a submodule, built by `make` (below);
- builds with current compilers.

## Examples

The examples are in [`examples/`](examples). Each is a complete services file; change the
`source_selector` of the audio to your own file and the `mdi_destination` to your modulator.

| File | Channel | Services |
|---|---|---|
| [`services-drtv.xml`](examples/services-drtv.xml) | mode E, 100 kHz, 16-QAM | [Live DRTV](#live-drtv-audio-and-video), HE-AAC and synchronous video with `5254` (RT) |
| [`services-diveemo-live.xml`](examples/services-diveemo-live.xml) | mode A, 20 kHz, 64-QAM | [Live Diveemo](#live-diveemo), combined AVC and AAC-LC |
| [`services-diveemo.xml`](examples/services-diveemo.xml) | mode A, 20 kHz, 64-QAM | Offline [Diveemo lab replay](#diveemo-lab-replay), FAC 27 and `5456` (TV) |
| `services-mode-e.xml` | mode E, 100 kHz, 4-QAM | HE-AAC, text and MOT slideshow to `dump.mdi` |
| `services-fdk-example.xml` | mode B, 10 kHz, 64-QAM | HE-AAC mono (776 bytes/frame) with a slideshow (272 bytes) |
| `services-xhe-example.xml` | mode B, 10 kHz, 64-QAM | xHE-AAC mono, 1048 bytes/frame |
| `services-two-audio-example.xml` | mode B, 10 kHz, 16-QAM | two xHE-AAC audio services, 291 bytes each (on air 2026-11-30) |
| `services-slideshow-example.xml` | mode B, 10 kHz, 16-QAM | xHE-AAC audio (291 bytes) with a slideshow, and a Journaline news service (sharing 291 bytes) |

`examples/slides/` holds three test images, and `examples/mdigen.conf` runs the slideshow example:

    cd examples && ../mdigen/mdigen mdigen.conf

Relative paths, in `mdigen.conf` and in the services file, are taken from the current directory.
`mdigen` writes `processed.xml` after expanding XInclude and `test.xml` with
parameter comments and resolved stream sizes. To reuse the annotated
configuration, copy `test.xml` to a new name and point `main_config` at
the copy. Each configuration load overwrites both generated files.

## DRM+ over MDI

Use [Dream with Mode E MDI input](https://github.com/Drm-tools/dream/tree/mode-e-mdi).
From `examples/`, put a WAV file in `audio.wav` and set `main_config` in
`mdigen.conf` to `services-mode-e.xml`. For an eight-second file add
`<max_frames>79</max_frames>` inside `<drm>` (the limit is a zero-based index).

```sh
../mdigen/mdigen mdigen.conf
dream -n -t --mode-e --mdiin dump.mdi --iq-out test.iq192
dream -n --mode-e -f test.iq192 -w decoded.wav
```

For continuous UDP, omit the frame limit, use `dcp.udp://127.0.0.1:9998`
as the destination and start Dream with `--mdiin 9998` before mdigen.
Run `python3 tests/mode-e.py` from the repository root to verify the packets.
Pass the path to Dream as an argument to also check audio and slideshow recovery.

[TS 102 820 V4.1.1](https://www.etsi.org/deliver/etsi_ts/102800_102899/102820/04.01.01_60/ts_102820v040101p.pdf)
uses DMDI version 1.0 and four 100 ms packets per Mode E transmission superframe.
Use robustness 4, occupancy 0, interleaver 0, MSC 3 (4-QAM) or 0 (16-QAM),
SDC 1 (4-QAM, rate 1/4) or 0 (4-QAM, rate 1/2), and EEP with protection level 0–3 in part B.
Stream sizes are bytes per 100 ms. Each audio superframe spans two packets.
Use a 24 kHz AAC core with optional SBR, 48 kHz AAC without SBR, or 48 kHz
xHE-AAC. One audio superframe is limited to 4096 bytes here. Use another
stream for spare capacity. Mode E reloads take effect at a superframe
boundary without advance signalling. Restart to switch between DRM30 and DRM+.

## Live audio encoding (FDKAudioSCE, implementor `fdk`)

`mdigen` encodes DRM AAC, HE-AAC (SBR) and HE-AAC v2 (parametric stereo) itself with the DRM object
types of the fdk-aac fork <https://github.com/Drm-tools/fdk-aac_drm> (the plain upstream fdk-aac has no
DRM encoder). xHE-AAC (USAC, `audio_coding` 3) uses the fdk-xhe-aac library of the same fork.
In the audio component:

- `implementor="fdk"`, `audio_coding` 0 (AAC, HE-AAC) or 3 (xHE-AAC)
- `audio_mode`: 0 mono, 1 parametric stereo (needs `sbr` 1), 2 stereo
- DRM30 `sampling_rate`: 12000 or 24000 (the AAC rate; with SBR the encoder runs at twice that); 48000 for xHE-AAC
- xHE-AAC: `audio_mode` 0 (mono) or 2 (stereo, parametric at low rates), `sbr` 0. The SDC audio entity
  carries the xHEAACStaticConfig() which `mdigen` gets from the encoder. The 4-QAM SDC does not have room
  for it on narrow DRM30 channels and in mode D. Use `sdc_mode` 0 (16-QAM) there.
- `<xhe_loudness>-20</xhe_loudness>` sets the xHE-AAC live loudness target per audio
  component in DRM30 and DRM+. Enter a whole number from −31 to −10 LUFS. The default
  is −20 LUFS. Invalid values produce a warning and use the default. Use −23 to retain
  the previous target. The encoder and the SDC type 9 configuration use the same value.
  AAC-LC and HE-AAC ignore this setting.
- `source_selector`: `file:/path/audio.wav` (any libsndfile format, looped, resampled) or
  `alsa:<device>` (live capture)

`bytes_per_frame` of the stream sets the bit rate, `bytes_better_protected` the size of the higher
protected part (header, CRCs and the first bytes of each frame). The streams of a channel must add
up to the MSC capacity; `mdigen` prints "MSC Capacity OK n available and m requested".

A second component in the audio stream, `implementor="FixedText"`, sends its `source_selector` as
the text message.

## Data services

A data stream is a stream with `xsi:type="data_packet_mode"`, with one component of
`xsi:type="data_packet"` per sub-stream (packet id 0, 1, ... in order). `packet_length` (1 to 255)
is the data field of each packet; a packet is 3 bytes longer, and `bytes_per_frame` should be a
multiple of it. A component can ask for a `target_bitrate` (bit/s); the others share the rest.

A service refers to a component by its `id`. A `<data_ref>` in a service which has an `<audio_ref>`
makes it programme associated data (the slideshow of that audio service); a service with only a
`<data_ref>` is a data service.

- **MOT slideshow** (ETSI TS 101 499): `implementor="MOT"`, `directory_mode` 0 (header mode),
  `application_domain` 1, `application_data` `0002`. `source_selector` is a directory, and every file
  in it is sent in turn under its file name: JPEG or PNG, 320x240, a few kB (at 4.5 kbit/s a 10 kB
  image takes 18 s). The directory is scanned every 2 s: new files are added, changed ones are sent
  again under a new transport id, deleted ones are dropped. Names starting with a dot are skipped, so
  write a new image under a dot name and rename it when it is complete.
- **MOT broadcast website**: the same with `directory_mode` 1, `application_data` `0003` and the
  index page in `<profiles>`; files in subdirectories are sent too. See `mdigen/services.xml` (not
  tested here: Dream needs Qt WebEngine to show it).
- **Journaline** (ETSI TS 102 979): `implementor="JML"`, `application_domain` 1, `application_data`
  `044A00000000`. It sends a fixed demonstration carousel of five news pages built into `mdigen`
  (`JMLSCE.cpp`); `source_selector` must be present but is not read yet.
- **Live Journaline from RSS**: in `examples/services-slideshow-example.xml`, set the news
  component to `implementor="PacketFile"` and its `source_selector` to the absolute path of
  `news.pkt`. Keep the Journaline application data and data unit indicator. From the
  [RSS2JML](https://github.com/Drm-tools/RSS2JML) directory, run the following command
  each time the feed changes, using the same state file to track object revisions.

      python3 rss_jml.py wscs feed.xml /path/to/news.pkt --state news.json \
          --packet-length 94 --packet-id 1 --no-wordbreaks --no-intro

  Match the stream's payload length and zero-based component index (1 after the slideshow,
  0 for Journaline alone). Publish the file by atomic replacement, as RSS2JML does.
  On Linux, mdigen watches the parent directory with inotify. If the watch is unavailable,
  it checks file metadata once per second while serving packets. It checks the packet
  length, ID, padding size, CRC and data unit boundaries before switching at the end of
  the current carousel. Missing or malformed files leave the last valid carousel playing.
  Allow memory for both the current and incoming packet files. No restart is required.

In Dream, the slideshow is under View, Multimedia Dialog (Alt+U), and Journaline opens when its
service is selected. Dream hands each slide to the viewer only once, so open the viewer before the
slides come in.

The other implementors in `BBCSceFactory.cpp` (`TextFile`, `DUFile`, `TimedText`,
`TickerText`, `udpText`, `CTAudioFile`, `CTAudioMem`) come from the BBC code and have not been tested
here.

## Sending to a modulator

`mdi_destination` in the services file is `dcp.udp://<host>:<port>?interface=<local address>` or
`dcp.file://<path>`.

On the transmitter, `dream -t --mdiin <port>` modulates it. For radiod on the sBitx, which feeds
Dream's input and takes its I/Q output, add `-I -mono -O -`. The transmitter keeps 1.2 s of frames
in hand and resamples its output to follow the content server's clock. It settles at the offset of
the radio's sample clock from the clock of the PC running `mdigen`: about +300 ppm for the sBitx on
the bench on 2026-12-01, 15 minutes on air with no frame lost. Keep that PC on NTP, and have it slew
its clock rather than step it while running. See `docs/MDI-INPUT-DESIGN.md` in Dream.

To check a multiplex without a modulator, write it to a file and decode it with
`dream --rsiin dump.mdi`.

## Build

Dependencies (Debian names): `cmake libxml2-dev zlib1g-dev libpcap-dev libsndfile1-dev
libsamplerate0-dev libasound2-dev`.

The fdk-aac fork <https://github.com/Drm-tools/fdk-aac_drm> (`main`: the DRM AAC / HE-AAC encoder in
libfdk-aac, the xHE-AAC encoder in libfdk-xhe-aac) is a git submodule in `fdk-aac/`, the same code
Dream vendors in `libs/fdk-aac`. Clone with it and build everything:

    git clone -b rafael2k-main --recurse-submodules https://github.com/Drm-tools/wscs.git
    cd wscs && make -j4

(in an existing clone: `git submodule update --init`). `make` builds fdk-aac static with cmake into
`fdk-aac-build/prefix`, then the library directories, then `mdigen/mdigen`, linked statically
against it. To use a fork installed elsewhere instead: `make FDK_PREFIX=/usr/local` (or
`make -C mdigen mdigen FDK_PREFIX=...` once the library directories are built).
`git submodule update --remote fdk-aac` moves the submodule to the fork's latest `main`.

Licence: fdk-aac is under the Fraunhofer FDK AAC licence (`fdk-aac/NOTICE`), which is not GPL
compatible for binary distribution and gives no patent licence.

The CI build (GitHub Actions, Ubuntu) keeps the binary as the `mdigen-ubuntu-latest` artifact of
each run, with fdk-aac's `NOTICE`.

## Live DRTV audio and video

The optional `mdigen-drtv` build uses the WSCS logical-frame clock to run
the FDK audio encoder and [libdrtv](https://github.com/rafael2k/DRTV/blob/main/docs/libdrtv.md)
0.4.2 or later. A single FFmpeg process sends timestamped video and audio
through a NUT pipe. No intermediate packet carousel or audio file is needed.
The ordinary `mdigen` build retains its existing dependencies.

On Debian 13 (trixie) with the [Hermes repository](https://debian.hermes.radio/hermes/)
configured, install `libvvenc-dev` and then build libdrtv. In addition to the
usual WSCS dependencies, install FFmpeg 6 or later with development files
for libavformat, libavcodec and libavutil, pkg-config and a C++17 compiler.
From the WSCS root, set the libdrtv installation prefix.

```sh
export DRTV_PREFIX=/path/to/DRTV/build/local
export LD_LIBRARY_PATH="$DRTV_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
make -j4 drtv
```

For a local VVenC build, set `VVENC_PREFIX` to its installation prefix and
prepend `$VVENC_PREFIX/lib` to `LD_LIBRARY_PATH` before building and running.

For a local test, build [Dream with DRTV support](https://github.com/Drm-tools/dream/blob/drtv-sync-video/docs/VIDEO.md) and `libvvdec-dev`. In three
terminals in the same working directory, start the receiver, modulator
and content server in that order. Use an unused FIFO name and the absolute
path to the selected Dream executable in `DREAM` in both Dream terminals.
The example sends MDI only to localhost. The proposed application ID
`5254` (ASCII `RT`) is for agreed tests pending registration. Update older
DRTV configurations from `FFFF` to `5254` before transmission. Dream can
still play the earlier synchronous recordings.

```sh
# Receiver. Open the DRM video viewer with Alt+U after service acquisition.
mkfifo live.iq192
"$DREAM" --mode-e -f "$PWD/live.iq192"

# Modulator. No RF output.
"$DREAM" -n -t --mode-e --mdiin 29827 --iq-out "$PWD/live.iq192"

# Content server. Run from the WSCS root.
examples/drtv-capture file /path/to/DRTV/vectors/sync.mkv | mdigen/mdigen-drtv examples/drtv.conf
```

The file source loops at programme speed. For live sources replace the
last command with one of the following.

```sh
examples/drtv-capture stream http://127.0.0.1:8000/live.webm | mdigen/mdigen-drtv examples/drtv.conf
examples/drtv-capture camera /dev/video0 hw:1,0 | mdigen/mdigen-drtv examples/drtv.conf
```

A stream must have both audio and video. For Icecast use a video-capable
mount such as WebM, frequent key frames and an initial burst large enough
to decode on join. Camera mode uses the host clock for V4L2 and ALSA.
FFmpeg normalizes the picture cadence and resamples audio to the source
timeline. The NUT input expects I420 followed by 48 kHz signed 16-bit
little-endian PCM. Both start at zero on the same timeline.

The two streams in `examples/services-drtv.xml` form a dedicated pair.
Keep the FDK audio stream first, using `drtv:stdin` and an AAC configuration
with 48 kHz encoder input. Use `data_stream` for the second stream and
its component. The service's `data_ref` must point to the stream ID `s1`.
SDC type 5 signals the DRM domain, no enhancement and the two-byte lab
identifier `5254`. No packet fields are present. The example uses Mode E,
16-QAM, mono HE-AAC and 1,240 video bytes per 100 ms. Restart to change
the configuration.

For video in a sign language, append the role byte `01` and the three
lowercase ASCII letters of the ISO 639-3 code, encoded as hexadecimal.
For Libras (`bzs`), set `<application_data>525401627A73</application_data>`.
This optional DRTV extension adds four SDC bytes. It leaves audio language
and stream sizes unchanged. Earlier Dream builds only recognise video
with the two-byte identifier alone. Keep `5254` for unlabelled video.

Select `hevc:qp=36` with x265 enabled in libdrtv or `vvc:qp=38` for VVC.
HEVC accepts QP 0 through 51 and VVC 0 through 63. Each active video
field has a 16-byte header. The remaining bytes carry the directory
and pictures of a two-second interval. Unused capacity is zero-filled.

For 10 kbit/s xHE-AAC in the Mode E example, set `audio_coding` to 3,
`sbr` to 0, `sampling_rate` to 48000 and `audio_mode` to 0. Set audio
`bytes_per_frame` to 140 and video `bytes_per_frame` to 1390.
For 48 kHz xHE-AAC, libdrtv marks the video header with the audio sample
position derived from the first audio superframe of each interval. Use a
DRTV 001 V0.7.0 receiver for this video. The DRM audio framing is unchanged.
WSCS sends the USAC configuration in SDC type 9 and splits each 280-byte
audio superframe across two logical frames. The 11.2 kbit/s allocation
includes the variable border directory, CRCs and padding. Access units
can span superframes. Only leading decoded priming samples shift the
audio timeline.

Set `DRTV_SIZE` (default 512x288), `DRTV_FPS` (8, 10, 12.5, 15, 25 or 30,
default 15) and `DRTV_CHANNELS` (1 or 2, matching the audio encoder) on the
capture command. The sample aspect defaults to 1:1. Set `DRTV_DAR` to
`4:3` or `16:9` for anamorphic SD. The capture filter preserves the source
display ratio with padding and passes the sample geometry through NUT.

```sh
DRTV_SIZE=720x576 DRTV_FPS=25 DRTV_DAR=16:9 examples/drtv-capture file programme.mkv | \
  DRTV_BUFFER_SECONDS=10 mdigen/mdigen-drtv examples/drtv.conf
```

For 480p30 use `DRTV_SIZE=720x480 DRTV_FPS=30`. Use progressive input.
The raster remains fixed. The encoder adjusts quality and cadence per two-second
sequence. Moving SD content can require a higher initial QP or a lower rate.

Set `DRTV_BUFFER_SECONDS` on **mdigen-drtv** to an even value from 0 through
60. HEVC defaults to zero extra seconds and VVC to ten, giving nominal
programme delays of six and sixteen seconds respectively. Audio and video
move together. A buffer covers temporary stalls. The encoder still needs
to sustain one sequence every two seconds on average. At 480p30 or 576p25
each pending raw interval uses about 30 MiB. The ten-second reserve allows
six waiting intervals. FDK reports its own encoder delay.
A missed video deadline sends zero-filled video fields until the next complete IDR.
Audio gaps become silence. On clean input EOF the mux drains buffered
media and continues with zero-filled video fields and silence. Restart the pipeline
to reconnect. A finite producer ending UDP causes Dream TX to time out.

Run `python3 tests/drtv-live.py "$DREAM"` for a 12-second local test with
a generated colour field and tone. It checks MDI, synchronous fragment offsets and
interval CRCs, video sequence starts, live I/Q demodulation and audio onset.

Run `python3 tests/drtv-live.py "$DREAM" --libras` to verify the extended
SDC descriptor and its reception by a sign-language-aware Dream build.
Run `python3 tests/drtv-live.py "$DREAM" --xhe` to exercise compact HEVC
and xHE-AAC. This also checks the USAC frame border directory and the
header and access unit CRCs across superframe boundaries.

Run `python3 tests/drtv-live.py "$DREAM" --sd` for a 22-second 480p30
loopback with a ten-second reserve and a three-second capture pause. It
checks the 16:9 signalling at the WSCS input, video sequence starts, audio
onset and the absence of reported late encodes, overflows or missing PCM.

## Live Diveemo

Build `mdigen-drtv` as [above](#live-drtv-audio-and-video) with libdrtv
0.4.2 or later, `-DDRTV_DIVEEMO=ON` and libavcodec with libx264 and AAC.
The [candidate profile](https://github.com/rafael2k/DRTV/blob/main/docs/diveemo.md#live-transmission)
carries AVC and AAC-LC together in one synchronous stream. This requires
a receiver that understands the combined format. Historical receiver
compatibility remains unverified.

Run from the WSCS root. The [example](examples/services-diveemo-live.xml)
writes `dump.mdi` in the current directory. Choose an unused destination
before starting.

```sh
DRTV_PROFILE=diveemo examples/drtv-capture camera /dev/video0 default |
    mdigen/mdigen-drtv examples/diveemo.conf
```

Replace `camera /dev/video0 default` with `file programme.mkv` to loop a
file, `stream URL` for live network input, or `once programme.mkv` to
send the file once and continue with idle fields. The helper supplies
176 × 144 pictures at 8 fps for 4:3 display and 24 kHz mono PCM.
libdrtv encodes both tracks, assigns timestamps and packs the combined
access units into 2,749 bytes every 400 ms. The initial delay is four
seconds. Set `DRTV_BUFFER_SECONDS` on the mdigen side to add an even
number of seconds between 0 and 60.

For an automated Mode A and Mode E test run

```sh
python3 -B tests/diveemo-live.py /path/to/DRTV --dream /path/to/dream
```

Omit `--dream /path/to/dream` to skip the Mode A waveform loopback.
The test uses the independent Python reader in the DRTV checkout and
FFmpeg to decode both elementary streams. No radio hardware is required.

## Diveemo lab replay

The [Mode A example](examples/services-diveemo.xml) uses a single synchronous
data service with FAC value 27 and DRM application identifier `5456` (ASCII
`TV`). The remaining application bytes describe the AVC and AAC-LC streams.
The example follows the [candidate Diveemo profile](https://github.com/rafael2k/DRTV/blob/main/docs/diveemo.md#wire-assumptions).
Historical receiver compatibility and public assignment remain unverified.

Build the ordinary `mdigen` and supply the [synthetic reference multiplex](https://github.com/rafael2k/DRTV/blob/main/vectors/diveemo-lab.mdi).
From the WSCS root run

```sh
python3 -B tests/diveemo.py /path/to/DRTV/vectors/diveemo-lab.mdi
```

The test extracts 51 complete 2,749-byte fields, passes them through the
File encoder, then compares the FAC, SDC, stream allocation and payload
of every frame. It runs offline. The live DRTV encoder uses `5254` (`RT`)
and a separate native audio stream. Exchanging the two identifiers cannot
convert one payload format into the other.

## Memory errors and leaks

    make clean && make -j4 SANITIZE=address && tests/leaks.sh

builds `mdigen` with AddressSanitizer and LeakSanitizer and runs the four examples for a minute,
changing slides and reading the configuration again meanwhile. It fails on any memory error or leak,
and CI runs it on every push. The sanitizers are for tests only: run `make clean` and `make` again
for the `mdigen` to use on air.
