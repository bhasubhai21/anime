"""Offline stand-ins used by the tests (DUB_FAKE=1). No network, no keys."""
import os
import shutil

import numpy as np

from .engines_real import UploadBlocked  # noqa: F401  (re-exported for tests)
from .media import SR, duration, run


class Fake:
    name = "fake"

    def __init__(self, video=None):
        self.video = video or os.environ["DUB_FAKE_VIDEO"]
        self.uploaded = []

    def meta(self, url):
        return {"title": "Test title", "description": "Test description", "tags": ["a", "b"], "duration": None}

    def download_audio(self, url, folder):
        out = f"{folder}/audio.m4a"
        run(["ffmpeg", "-y", "-v", "error", "-i", self.video, "-vn", "-c:a", "aac", out], "fake audio")
        return out

    def download_video(self, url, folder, seconds=None):
        out = f"{folder}/video.mp4"
        shutil.copy(self.video, out)
        return out

    def download_thumb(self, url, folder):
        out = f"{folder}/thumb.jpg"
        run(["ffmpeg", "-y", "-v", "error", "-i", self.video, "-frames:v", "1", out], "fake thumb")
        return out

    def transcribe(self, path, lang):
        d, segs, t = duration(path), [], 0.5
        while t + 6 < d:
            segs.append({"start": t, "end": t + 6, "text": f"line at {int(t)}."})
            t += 8
        return segs

    def translate(self, items, src, tgt, glossary, context):
        return [f"translated line {i['id']}" for i in items]

    def make_metadata(self, meta, tgt, glossary):
        return {"title": "Translated title", "description": "Translated description", "tags": ["x"]}

    def tts(self, text, cfg):
        n = int(max(0.6, len(text) * 0.08) * SR)
        t = np.arange(n) / SR
        return (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)

    def upload(self, path, meta, cfg, thumb=None):
        self.uploaded.append((os.path.getsize(path), meta["title"]))
        return "fake-id"
