"""Assemble local Blender PNG frames and a final audio mix into a vertical MP4.

Run with Python 3.10+, FFmpeg (libx264, AAC) and ffprobe. No network required.
Use --check to validate timing and find missing frames before encoding.
"""
import argparse
import json
import math
import re
import struct
import subprocess
import tempfile
from pathlib import Path


def probe(path, kind):
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", kind + ":0",
        "-show_entries", "stream=duration,width,height,nb_frames", "-of", "json",
        str(path.resolve()),
    ])
    streams = json.loads(raw)["streams"]
    if not streams or "duration" not in streams[0]:
        raise ValueError(f"Missing {kind} stream or duration in {path.name}")
    return streams[0]


def check(folder, mix, fps, first, count):
    if not folder.is_dir() or not mix.is_file():
        raise ValueError("Supply a frame folder and a local audio file")
    if fps <= 0 or first < 0 or (count is not None and count <= 0):
        raise ValueError("Invalid frame rate, first frame or count")
    files = {}
    for path in folder.iterdir():
        match = re.fullmatch(r"([0-9]+)\.png", path.name)
        if match:
            index = int(match[1])
            if index in files:
                raise ValueError(f"Duplicate frame {index}")
            files[index] = path
    seconds = float(probe(mix, "a")["duration"])
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Invalid audio duration")
    needed = math.ceil(seconds * fps - 1e-6)
    total = count if count is not None else max(max(files, default=first-1)-first+1, needed)
    if total < needed:
        raise ValueError(f"Audio needs {needed} frames. Refusing to cut speech.")
    if total > fps * 3600:
        raise ValueError("Split exports longer than one hour into shorter sequences")
    missing = [i for i in range(first, first+total) if i not in files]
    if missing:
        raise ValueError(f"{len(missing)} missing frames, starting with {missing[:12]}")
    ordered = [files[i] for i in range(first, first+total)]
    size = None
    for path in ordered:
        with path.open("rb") as src:
            header = src.read(26)
        if len(header) != 26 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            raise ValueError(f"Invalid PNG header in {path.name}")
        w, h = struct.unpack(">II", header[16:24])
        if not w or not h or w*16 != h*9 or w%2 or h%2:
            raise ValueError(f"{path.name} must be 9:16 with even dimensions")
        if size and size != header[16:26]:
            raise ValueError(f"Frame dimensions, depth or color type changed at {path.name}")
        size = header[16:26]
    tail = total/fps - seconds
    print(f"{w}x{h}, {fps} fps, {total} frames, {total/fps:.3f}s picture, "
          f"{seconds:.3f}s audio, {tail:.3f}s silence to add")
    if tail > 0.5:
        print("Warning: confirm the silent ending or supply --count with the intended frame count.")
    return ordered


def export(frames, mix, fps, target):
    if target.suffix.lower() != ".mp4" or target.exists():
        raise ValueError("Use a new .mp4 output path")
    target.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent.resolve()) as scratch:
        temp = Path(scratch)
        # Stage links only. Source files are never renamed or rewritten.
        for n, source in enumerate(frames):
            (temp / f"{n:08}.png").symlink_to(source.resolve())
        out = temp / "result.mp4"
        subprocess.run([
            "ffmpeg", "-v", "error", "-nostdin", "-xerror", "-n",
            "-framerate", str(fps), "-start_number", "0", "-i", "%08d.png",
            "-i", str(mix.resolve()), "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-crf", "17", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000", "-b:a", "192k",
            "-af", f"apad,atrim=duration={len(frames)/fps:.9f}",
            "-movflags", "+faststart", out.name,
        ], cwd=temp, check=True)
        video = probe(out, "v")
        audio = probe(out, "a")
        if int(video["nb_frames"]) != len(frames) or any(
            abs(float(track["duration"])-len(frames)/fps) > 1/fps for track in (video, audio)
        ):
            raise ValueError("Encoded video failed the timing check")
        target.hardlink_to(out)
        print(f"Verified {target.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("frames", type=Path)
    parser.add_argument("mix", type=Path)
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--first", type=int, default=1)
    parser.add_argument("--count", type=int)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not args.output and not args.check:
        parser.error("Provide an output path or --check")
    try:
        frames = check(args.frames, args.mix, args.fps, args.first, args.count)
        if not args.check:
            export(frames, args.mix, args.fps, args.output)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
