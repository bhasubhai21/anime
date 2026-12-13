"""The dubbing job: plan -> dub part by part (resumable) -> finish and upload.

Everything private (progress, audio parts) lives in private storage, never in the repo.
A run stops cleanly when its time budget is nearly used up; the next run continues.
"""
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import media, video
from .engines_real import UploadBlocked
from .safe_log import log
from .state import save_state
from .text import merge_segments
from .thumbnail import frame_with_text

PART_SECONDS = int(os.getenv("PART_SECONDS", "600"))
FINALIZE_RESERVE = int(os.getenv("FINALIZE_RESERVE_MIN", "90")) * 60
MAX_SPEEDUP = float(os.getenv("MAX_SPEEDUP", "1.3"))
TRANSLATE_BATCH = 40


class Pause(Exception):
    def __init__(self, reason, resume):
        super().__init__(reason)
        self.reason, self.resume = reason, resume


@dataclass
class Ctx:
    storage: object
    eng: object
    cfg: dict
    state: dict
    budget: object
    usage: object
    tmp: Path
    _src_audio: Path = field(default=None)

    @property
    def base(self):
        return f"jobs/{self.state['job']}"

    @property
    def settings(self):
        return self.state["settings"]

    @property
    def src_cfg(self):
        return self.cfg["channels"][self.settings["source_channel"]]

    @property
    def tgt_cfg(self):
        return self.cfg["channels"][self.settings["target_channel"]]

    def glossary(self):
        s = self.settings
        return self.cfg["glossary"].get(f"{s['source_lang']}>{s['target_lang']}", {})

    def source_audio(self):
        if self._src_audio is None:
            p = self.tmp / "source.mp3"
            if not self.storage.get_file(f"{self.base}/source.mp3", p):
                raise RuntimeError("source audio missing from storage")
            self._src_audio = p
        return self._src_audio

    def save(self):
        save_state(self.storage, self.state)


def run_job(ctx):
    """Returns 'done', 'resume' (continue in a new run) or 'wait' (stopped; needs you)."""
    st = ctx.state
    try:
        if st["stage"] == "plan":
            stage_plan(ctx)
        if st["stage"] == "parts":
            stage_parts(ctx)
        if st["stage"] == "finalize":
            stage_finalize(ctx)
    except Pause as p:
        ctx.usage.save()
        ctx.save()
        log(f"Paused: {p.reason}")
        return "resume" if p.resume else "wait"
    ctx.usage.save()
    ctx.save()
    return "done"


def stage_plan(ctx):
    st, s = ctx.state, ctx.settings
    log("Planning: getting the audio")
    st["meta"] = ctx.eng.meta(st["url"])
    raw = ctx.eng.download_audio(st["url"], str(ctx.tmp))
    limit = s.get("limit_seconds")
    total = media.duration(raw)
    if limit:
        total = min(total, float(limit))
    src = ctx.tmp / "source.mp3"
    media.cut_audio(raw, src, 0, total if limit else None)
    total = media.duration(src)
    mids = media.silence_midpoints(src)
    st["parts"] = media.plan_parts(total, mids, PART_SECONDS)
    st["duration"] = total
    ctx.storage.put_file(f"{ctx.base}/source.mp3", src)
    try:
        thumb = ctx.eng.download_thumb(st["url"], str(ctx.tmp))
        ctx.storage.put_file(f"{ctx.base}/thumb.jpg", thumb)
    except Exception:
        log("original thumbnail not available")
    os.remove(raw)
    st["stage"] = "parts"
    ctx.save()
    log(f"Planned {len(st['parts'])} parts, {total / 60:.1f} minutes of audio")


def stage_parts(ctx):
    st = ctx.state
    done_times = st["part_times"]
    n = len(st["parts"])
    for p in st["parts"]:
        if p["status"] == "done":
            continue
        avg = sum(done_times) / len(done_times) if done_times else 0
        need = max(600, 1.5 * avg)
        if ctx.budget.left() < need:
            raise Pause("time budget used, continuing in a new run", True)
        t0 = time.time()
        process_part(ctx, p)
        p["status"] = "done"
        done_times.append(time.time() - t0)
        ctx.usage.save()
        ctx.save()
        log(f"part {p['i'] + 1}/{n} done")
    st["stage"] = "finalize"
    ctx.save()


def process_part(ctx, p):
    st, s = ctx.state, ctx.settings
    chunk = ctx.tmp / f"chunk{p['i']}.mp3"
    plen = p["end"] - p["start"]
    media.cut_audio(ctx.source_audio(), chunk, p["start"], plen)
    segs = merge_segments(ctx.eng.transcribe(str(chunk), s["source_lang"]))
    texts, tail = [], list(st.get("tail", []))
    for i in range(0, len(segs), TRANSLATE_BATCH):
        batch = segs[i:i + TRANSLATE_BATCH]
        items = [{"id": k, "seconds": round(b["end"] - b["start"], 1), "text": b["text"]} for k, b in enumerate(batch)]
        out = ctx.eng.translate(items, s["source_lang"], s["target_lang"], ctx.glossary(), tail[-4:])
        texts += out
        tail = (tail + out)[-6:]
    st["tail"] = tail
    tts_cfg = ctx.tgt_cfg["tts"]
    counted = tts_cfg.get("engine", "google") == "google"
    clips = []
    for seg, text in zip(segs, texts):
        if not text.strip():
            continue
        if counted and ctx.usage.would_exceed(len(text)):
            raise Pause("monthly voice-character limit reached; run again next month or switch voice engine", False)
        clips.append({"start": seg["start"], "audio": ctx.eng.tts(text, tts_cfg)})
        if counted:
            ctx.usage.add(len(text))
    audio, stats = media.assemble(clips, plen, MAX_SPEEDUP)
    flac = ctx.tmp / f"part{p['i']}.flac"
    media.write_flac(flac, audio)
    ctx.storage.put_file(f"{ctx.base}/parts/{p['i']}.flac", flac)
    log(f"part {p['i'] + 1}: {stats['clips']} lines, {stats['sped_up']} sped up, {stats['trimmed']} trimmed")
    os.remove(chunk)
    os.remove(flac)


def stage_finalize(ctx):
    st, s = ctx.state, ctx.settings
    if ctx.budget.left() < FINALIZE_RESERVE:
        raise Pause("not enough time left to finish, continuing in a new run", True)
    final = ctx.tmp / "final.mp4"
    if st["final"].get("stored"):
        log("Using the already finished video from storage")
        ctx.storage.get_file(f"{ctx.base}/final.mp4", final)
    else:
        log("Joining the voice parts")
        arrays = []
        for p in st["parts"]:
            f = ctx.tmp / f"p{p['i']}.flac"
            if not ctx.storage.get_file(f"{ctx.base}/parts/{p['i']}.flac", f):
                raise RuntimeError("a finished part is missing from storage")
            arrays.append(media.read_flac(f))
            os.remove(f)
        dub = ctx.tmp / "dub.wav"
        media.write_wav(dub, np.concatenate(arrays))
        music = s.get("music")
        if music:
            mixed = ctx.tmp / "dub_music.wav"
            media.mix_music(dub, ctx.cfg["root"] / "assets" / "music" / music, mixed)
            dub = mixed
        log("Getting the picture")
        vid = ctx.eng.download_video(st["url"], str(ctx.tmp))
        remove = ctx.src_cfg.get("watermark_remove") if s.get("source_watermark", True) else None
        add = None
        if s.get("target_watermark", True) and ctx.tgt_cfg.get("watermark_add"):
            add = dict(ctx.tgt_cfg["watermark_add"])
            add["file"] = str(ctx.cfg["root"] / add["file"])
        log("Encoding" + (" (picture changed)" if remove or add else " (picture copied untouched)"))
        video.encode(vid, dub, final, remove, add, s.get("limit_seconds"))
        os.remove(vid)

    if not s.get("upload", True):
        ctx.storage.put_file(f"outputs/{st['job']}.mp4", final)
        log("Finished video saved to private storage (not uploaded)")
    else:
        out_meta = ctx.eng.make_metadata(st["meta"], s["target_lang"], ctx.glossary())
        thumb = make_thumbnail(ctx, final, out_meta["title"])
        try:
            st["final"]["video_id"] = ctx.eng.upload(str(final), out_meta, dict(ctx.tgt_cfg, lang=s["target_lang"]),
                                                     str(thumb) if thumb else None)
        except UploadBlocked as e:
            ctx.storage.put_file(f"{ctx.base}/final.mp4", final)
            st["final"]["stored"] = True
            raise Pause(f"YouTube blocked the upload for now ({e}); the finished video is saved, run again later", False)
        log("Uploaded (private unless the channel setting says otherwise)")

    for path in [f"{ctx.base}/source.mp3", f"{ctx.base}/thumb.jpg", f"{ctx.base}/final.mp4"] + \
                [f"{ctx.base}/parts/{p['i']}.flac" for p in st["parts"]]:
        ctx.storage.delete(path)
    st["stage"] = "done"
    st["final"]["stored"] = False
    ctx.save()
    log("Done. Temporary files removed.")


def make_thumbnail(ctx, final, title):
    mode = ctx.tgt_cfg.get("thumbnail", {}).get("mode", "original")
    out = ctx.tmp / "thumb_out.jpg"
    if mode == "frame_text":
        return frame_with_text(final, out, title, at=min(30.0, ctx.state["duration"] * 0.2))
    if mode == "original" and ctx.storage.get_file(f"{ctx.base}/thumb.jpg", out):
        return out
    return None
