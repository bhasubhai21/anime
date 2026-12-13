"""Picture handling: remove an old watermark, add a new one (or none), attach the new audio.

If the picture does not need to change, the video stream is copied untouched (fast, no quality loss).
"""
import os
import subprocess

from .media import MediaError, run
from .safe_log import error_hint

POS = {
    "top_right": "W-w-{m}:{m}",
    "top_left": "{m}:{m}",
    "bottom_right": "W-w-{m}:H-h-{m}",
    "bottom_left": "{m}:H-h-{m}",
    "center": "(W-w)/2:(H-h)/2",
}


def video_size(path):
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "csv=s=x:p=0", str(path)], "probe")
    w, h = p.stdout.strip().split("x")[:2]
    return int(w), int(h)


def clamp_box(box, w, h):
    x = max(1, min(int(box["x"]), w - 4))
    y = max(1, min(int(box["y"]), h - 4))
    bw = max(2, min(int(box["w"]), w - x - 2))
    bh = max(2, min(int(box["h"]), h - y - 2))
    return x, y, bw, bh


def build_cmd(video, audio, out, remove=None, add=None, limit=None, force_encode=False):
    w, h = video_size(video)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(video)]
    wm_idx = None
    if add:
        cmd += ["-i", str(add["file"])]
        wm_idx = 1
    cmd += ["-i", str(audio)]
    a_idx = 2 if add else 1
    filters, last = [], "0:v"
    if remove:
        x, y, bw, bh = clamp_box(remove, w, h)
        filters.append(f"[{last}]delogo=x={x}:y={y}:w={bw}:h={bh}[v1]")
        last = "v1"
    if add:
        wm_w = max(16, int(w * float(add.get("scale", 0.15))))
        op = float(add.get("opacity", 0.85))
        pos = POS[add.get("position", "top_right")].format(m=int(add.get("margin", 24)))
        filters.append(f"[{wm_idx}:v]scale={wm_w}:-1,format=rgba,colorchannelmixer=aa={op}[wm]")
        filters.append(f"[{last}][wm]overlay={pos}[v2]")
        last = "v2"
    if filters:
        cmd += ["-filter_complex", ";".join(filters), "-map", f"[{last}]"]
        cmd += ["-c:v", "libx264", "-preset", os.getenv("X264_PRESET", "veryfast"), "-crf", "19", "-pix_fmt", "yuv420p"]
    elif force_encode:
        cmd += ["-map", "0:v:0", "-c:v", "libx264", "-preset", os.getenv("X264_PRESET", "veryfast"),
                "-crf", "19", "-pix_fmt", "yuv420p"]
    else:
        cmd += ["-map", "0:v:0", "-c:v", "copy"]
    cmd += ["-map", f"{a_idx}:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart"]
    if limit:
        cmd += ["-t", str(limit)]
    return cmd + [str(out)]


def encode(video, audio, out, remove=None, add=None, limit=None):
    """Write the final mp4. Falls back to a full re-encode if stream copy is refused."""
    cmd = build_cmd(video, audio, out, remove, add, limit)
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 and not (remove or add):
        p = subprocess.run(build_cmd(video, audio, out, remove, add, limit, force_encode=True),
                           capture_output=True, text=True)
    if p.returncode != 0:
        raise MediaError(f"video encode failed ({error_hint(p.stderr)})")
    return out


def preview_frame(video, out_jpg, at, remove=None, add=None):
    """One frame showing what the watermark settings do (red box = area that will be removed)."""
    tmp = str(out_jpg) + ".clip.mp4"
    silent = str(out_jpg) + ".silent.wav"
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", "1", silent], "silence")
    run(["ffmpeg", "-y", "-v", "error", "-ss", str(at), "-i", str(video), "-t", "1", "-an", "-c:v", "libx264",
         "-pix_fmt", "yuv420p", tmp], "preview clip")
    final = str(out_jpg) + ".final.mp4"
    encode(tmp, silent, final, remove, add)
    run(["ffmpeg", "-y", "-v", "error", "-i", final, "-frames:v", "1", str(out_jpg)], "preview frame")
    for f in (tmp, silent, final):
        try:
            os.remove(f)
        except OSError:
            pass
    return out_jpg
