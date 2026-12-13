"""Audio helpers (ffmpeg + numpy). Raw tool output is never printed."""
import os
import re
import subprocess
import tempfile

import numpy as np
import soundfile as sf

from .safe_log import error_hint

SR = 24000  # internal speech sample rate


class MediaError(RuntimeError):
    pass


def run(cmd, what):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise MediaError(f"{what} failed ({error_hint(p.stderr + p.stdout)})")
    return p


def duration(path):
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], "probe")
    return float(p.stdout.strip())


def cut_audio(src, dst, start=0.0, dur=None):
    """Cut a piece as small mono mp3 (good enough for speech recognition)."""
    cmd = ["ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}"]
    if dur:
        cmd += ["-t", f"{dur:.3f}"]
    cmd += ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", str(dst)]
    run(cmd, "audio cut")


def silence_midpoints(path, noise_db=-35, min_len=0.4):
    p = subprocess.run(
        ["ffmpeg", "-v", "info", "-i", str(path), "-af", f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    return [(a + b) / 2 for a, b in zip(starts, ends)]


def plan_parts(total, mids, target=600, window=90):
    """Split [0,total] into parts of about `target` seconds, cutting in silences."""
    bounds, t = [0.0], float(target)
    while t < total - target * 0.4:
        near = [m for m in mids if abs(m - t) <= window and m > bounds[-1] + 60]
        cut = min(near, key=lambda m: abs(m - t)) if near else t
        bounds.append(cut)
        t = cut + target
    bounds.append(float(total))
    return [{"i": i, "start": round(a, 2), "end": round(b, 2), "status": "waiting"}
            for i, (a, b) in enumerate(zip(bounds, bounds[1:]))]


def decode_to_array(data, suffix=".mp3"):
    """Decode audio bytes (any format ffmpeg knows) to a mono float32 array at SR."""
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "in" + suffix), os.path.join(d, "out.wav")
        with open(src, "wb") as f:
            f.write(data)
        run(["ffmpeg", "-y", "-v", "error", "-i", src, "-ac", "1", "-ar", str(SR), dst], "audio decode")
        return read_wav(dst)


def read_wav(path):
    arr, sr = sf.read(str(path), dtype="float32", always_2d=True)
    arr = arr.mean(axis=1)
    if sr != SR:
        raise MediaError("unexpected sample rate")
    return arr


def stretch(arr, factor):
    """Speed speech up by `factor` (1.0 = unchanged) without changing the pitch."""
    if factor <= 1.001:
        return arr
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "a.wav"), os.path.join(d, "b.wav")
        sf.write(src, arr, SR, subtype="PCM_16")
        run(["ffmpeg", "-y", "-v", "error", "-i", src, "-filter:a", f"atempo={factor:.4f}", dst], "tempo change")
        return read_wav(dst)


def assemble(clips, part_len, max_speedup=1.3):
    """Place spoken clips on a silent timeline that is exactly `part_len` seconds long.

    clips: [{"start": seconds, "audio": float32 array}] sorted by start.
    A clip that is longer than its slot is sped up (up to max_speedup); if it still
    does not fit it is trimmed with a short fade. Returns (array, stats).
    """
    total = int(round(part_len * SR))
    buf = np.zeros(total, dtype=np.float32)
    stats = {"clips": len(clips), "sped_up": 0, "trimmed": 0}
    for k, c in enumerate(clips):
        start = float(c["start"])
        nxt = clips[k + 1]["start"] if k + 1 < len(clips) else part_len
        slot = max(0.3, nxt - start)
        wav = c["audio"]
        if len(wav) / SR > slot:
            wav = stretch(wav, min(max_speedup, (len(wav) / SR) / slot))
            stats["sped_up"] += 1
        room = int((nxt - start) * SR) if k + 1 < len(clips) else total - int(start * SR)
        if len(wav) > room:
            wav = wav[:max(room, 0)].copy()
            fade = min(int(0.02 * SR), len(wav))
            if fade:
                wav[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
            stats["trimmed"] += 1
        a = int(start * SR)
        b = min(a + len(wav), total)
        if b > a:
            buf[a:b] += wav[: b - a]
    return np.clip(buf, -1.0, 1.0), stats


def write_flac(path, arr):
    sf.write(str(path), arr, SR, format="FLAC", subtype="PCM_16")


def read_flac(path):
    return read_wav(path)


def write_wav(path, arr):
    sf.write(str(path), arr, SR, subtype="PCM_16")


def mix_music(voice_wav, music_path, out_wav, db=-22):
    run(["ffmpeg", "-y", "-v", "error", "-i", str(voice_wav), "-stream_loop", "-1", "-i", str(music_path),
         "-filter_complex", f"[1:a]volume={db}dB[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
         "-map", "[a]", str(out_wav)], "music mix")
