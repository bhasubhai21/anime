# Vertical animation export

Use this offline after rendering a shot or an episode. The tool assembles
existing frames, preserves their dimensions and checks the final timing.
It never changes the narration speed, publishes media or calls a model.

## Quick start

Use Linux with Python 3.10 or newer, FFmpeg with libx264 and AAC, and ffprobe.
Run these commands from the repository root. Keep private files outside
the repository, on a filesystem supporting symbolic and hard links.

1. Lock the final audio mix first. Include deliberate pauses and the ending.
2. In Blender choose a 9:16 resolution such as 1080 × 1920, square pixels,
   24 fps and opaque RGB PNG output. Render into a clean folder with
   numeric names such as 0001.png. Use one continuous numbering sequence.
3. Check the timeline, render any missing frames, then assemble the MP4.

```sh
python3 shorts/finish.py ../frames ../mix.wav --check
python3 shorts/finish.py ../frames ../mix.wav ../short.mp4
```

At 24 fps a 30-second cut has 720 frames. To select exactly that range,
add `--first 1 --count 720`. Set `--fps 30` for 30 fps sources. By default
the last numbered PNG determines the end or the mix extends the required
range, whichever is longer. Use an uncompressed WAV for precise timing.
A short mix gets silence at the end. Speech beyond the specified cut
stops export so the edit can be corrected. No stretching, automatic
cropping or replacement of existing outputs occurs.

The check reads PNG headers and audio duration. The export decodes the
frames, encodes H.264 and AAC, checks the frame count and checks both
stream durations within one frame. Review shot composition, lip sync
and audio levels separately. If a scene changes, render just those
numbered PNGs again and export to a fresh filename.

Run `python3 shorts/test_finish.py` for a one-second synthetic test.
No credentials, paid services, remote workflows or video uploads are used.
