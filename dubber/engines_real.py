"""Real services: yt-dlp, Groq Whisper, Gemini/Groq text models, voice, YouTube.

Rules for this file: never print raw tool output, links, titles or tokens.
Keys are sent in headers (not in the address), so they can never appear in an error message.
"""
import asyncio
import atexit
import base64
import glob
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time

import requests
import soundfile as sf

from .media import SR, decode_to_array
from .safe_log import add_secret, error_hint, log
from .text import (clean_description, clean_tags, clean_title, metadata_prompt, parse_items,
                   translate_prompt)


class UploadBlocked(Exception):
    """YouTube refused the upload for now (channel upload limit or API quota)."""


_cookie_path = None


def _cookie_args():
    global _cookie_path
    raw = os.getenv("YT_COOKIES", "")
    if not raw.strip():
        return []
    if _cookie_path is None:
        folder = os.getenv("RUNNER_TEMP") or tempfile.gettempdir()
        _cookie_path = os.path.join(folder, "cookies.txt")
        fd = os.open(_cookie_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(raw if raw.endswith("\n") else raw + "\n")
        atexit.register(remove_cookies)
    return ["--cookies", _cookie_path]


def remove_cookies():
    global _cookie_path
    if _cookie_path and os.path.exists(_cookie_path):
        os.remove(_cookie_path)
    _cookie_path = None


def _ytdlp(args, what):
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "--no-warnings", *_cookie_args(),
           *shlex.split(os.getenv("YTDLP_EXTRA_ARGS", "")), *args]
    hint = "unknown"
    for attempt in range(3):
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode == 0:
            return p.stdout
        hint = error_hint(p.stderr)
        if hint in ("private-or-unavailable",):
            break
        time.sleep(20 * (attempt + 1))
    raise RuntimeError(f"{what} failed ({hint})")


def _first(pattern):
    files = [f for f in glob.glob(pattern) if not f.endswith(".part")]
    if not files:
        raise RuntimeError("download produced no file")
    return files[0]


def _post(url, what, retries=4, **kw):
    """POST with retry on rate limits / temporary errors. Error text never includes the address."""
    for attempt in range(retries):
        try:
            r = requests.post(url, timeout=kw.pop("timeout", 600), **kw)
        except requests.RequestException:
            time.sleep(10 * (attempt + 1))
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            wait = float(r.headers.get("retry-after", 15 * (attempt + 1)))
            time.sleep(min(wait, 120))
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"{what} failed (http {r.status_code}, {error_hint(r.text[:300])})")
        return r
    raise RuntimeError(f"{what} failed (retries used up)")


class Real:
    name = "real"

    # ---- download ----
    def meta(self, url):
        info = json.loads(_ytdlp(["-J", "--skip-download", url], "video info"))
        return {"title": info.get("title", ""), "description": info.get("description", ""),
                "tags": info.get("tags") or [], "duration": info.get("duration")}

    def download_audio(self, url, folder):
        _ytdlp(["-f", "bestaudio/best", "-o", f"{folder}/audio.%(ext)s", url], "audio download")
        return _first(f"{folder}/audio.*")

    def download_video(self, url, folder, seconds=None):
        args = ["-f", "bv*[ext=mp4]/bv*", "-o", f"{folder}/video.%(ext)s"]
        if seconds:
            args += ["--download-sections", f"*0-{int(seconds)}"]
        _ytdlp(args + [url], "video download")
        return _first(f"{folder}/video.*")

    def download_thumb(self, url, folder):
        _ytdlp(["--skip-download", "--write-thumbnail", "--convert-thumbnails", "jpg",
                "-o", f"{folder}/thumb", url], "thumbnail download")
        return _first(f"{folder}/thumb*.jpg")

    # ---- speech to text ----
    def transcribe(self, path, lang):
        key = os.environ["GROQ_API_KEY"]
        model = os.getenv("GROQ_STT_MODEL") or "whisper-large-v3"
        with open(path, "rb") as f:
            r = _post("https://api.groq.com/openai/v1/audio/transcriptions", "transcription",
                      headers={"Authorization": f"Bearer {key}"},
                      files={"file": ("part.mp3", f, "audio/mpeg")},
                      data={"model": model, "response_format": "verbose_json", "language": lang,
                            "temperature": "0"})
        return [{"start": s["start"], "end": s["end"], "text": s["text"]} for s in r.json().get("segments", [])]

    # ---- text models ----
    def _llm(self, prompt):
        gem_key = os.getenv("GEMINI_API_KEY")
        models = [os.getenv("GEMINI_MODEL") or "gemini-flash-latest",
                  os.getenv("GEMINI_MODEL_2") or "gemini-flash-lite-latest"]
        if gem_key:
            for model in models:
                try:
                    r = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                              "text model", retries=3, timeout=180,
                              headers={"x-goog-api-key": gem_key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}})
                    return r.json()["candidates"][0]["content"]["parts"][0]["text"]
                except Exception as e:  # try the next model
                    log(f"text model unavailable ({type(e).__name__}), trying backup")
        groq = os.getenv("GROQ_API_KEY")
        if groq:
            r = _post("https://api.groq.com/openai/v1/chat/completions", "backup text model", timeout=180,
                      headers={"Authorization": f"Bearer {groq}"},
                      json={"model": os.getenv("GROQ_LLM_MODEL") or "llama-3.3-70b-versatile",
                            "messages": [{"role": "user", "content": prompt}], "temperature": 0.2,
                            "response_format": {"type": "json_object"}})
            return r.json()["choices"][0]["message"]["content"]
        raise RuntimeError("no text model available")

    def translate(self, items, src, tgt, glossary, context):
        for attempt in range(3):
            try:
                out = parse_items(self._llm(translate_prompt(items, src, tgt, glossary, context)))
                by_id = {int(o["id"]): str(o["text"]).strip() for o in out}
                if len(by_id) == len(items):
                    return [by_id[i["id"]] for i in items]
            except (ValueError, KeyError, TypeError):
                pass
        if len(items) > 1:  # split and retry smaller
            mid = len(items) // 2
            a = [dict(i, id=n) for n, i in enumerate(items[:mid])]
            b = [dict(i, id=n) for n, i in enumerate(items[mid:])]
            return (self.translate(a, src, tgt, glossary, context)
                    + self.translate(b, src, tgt, glossary, context))
        raise RuntimeError("translation failed")

    def make_metadata(self, meta, tgt, glossary):
        out = parse_items(self._llm(metadata_prompt(meta, tgt, glossary)))
        return {"title": clean_title(out.get("title", meta.get("title", ""))),
                "description": clean_description(out.get("description", "")),
                "tags": clean_tags(out.get("tags", []))}

    # ---- voice ----
    def tts(self, text, cfg):
        engine = cfg.get("engine", "google")
        if engine == "edge":
            return self._tts_edge(text, cfg)
        voice = cfg["voice"]
        lang_code = "-".join(voice.split("-")[:2])
        r = _post("https://texttospeech.googleapis.com/v1/text:synthesize", "voice generation", timeout=60,
                  headers={"X-Goog-Api-Key": os.environ["GOOGLE_TTS_API_KEY"]},
                  json={"input": {"text": text[:4500]}, "voice": {"languageCode": lang_code, "name": voice},
                        "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR}})
        data = base64.b64decode(r.json()["audioContent"])
        arr, sr = sf.read(io.BytesIO(data), dtype="float32", always_2d=True)
        return arr.mean(axis=1)

    def _tts_edge(self, text, cfg):
        import edge_tts  # optional, unofficial free service

        async def go(path):
            await edge_tts.Communicate(text, cfg["voice"]).save(path)

        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.mp3")
            asyncio.run(go(p))
            with open(p, "rb") as f:
                return decode_to_array(f.read(), ".mp3")

    # ---- YouTube ----
    def upload(self, path, meta, cfg, thumb=None):
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload

        token = os.environ[cfg["token_env"]]
        creds = Credentials(None, refresh_token=token, token_uri="https://oauth2.googleapis.com/token",
                            client_id=os.environ["YT_CLIENT_ID"], client_secret=os.environ["YT_CLIENT_SECRET"])
        yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
        up = cfg.get("upload", {})
        body = {
            "snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                        "categoryId": str(up.get("category_id", "24")),
                        "defaultLanguage": cfg["lang"], "defaultAudioLanguage": cfg["lang"]},
            "status": {"privacyStatus": up.get("privacy", "private"), "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": bool(up.get("synthetic_media", True))},
        }
        media = MediaFileUpload(str(path), mimetype="video/mp4", resumable=True, chunksize=64 * 1024 * 1024)
        req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
        resp, last = None, -1
        try:
            while resp is None:
                status, resp = req.next_chunk(num_retries=5)
                if status and int(status.progress() * 10) != last:
                    last = int(status.progress() * 10)
                    log(f"upload {last * 10}%")
        except HttpError as e:
            text = str(e.content).lower() if getattr(e, "content", None) else ""
            if "uploadlimitexceeded" in text or "quotaexceeded" in text:
                raise UploadBlocked(error_hint(text))
            raise RuntimeError(f"upload failed (http {e.resp.status}, {error_hint(text)})")
        vid = resp["id"]
        if thumb:
            try:
                yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
            except Exception:
                log("thumbnail not set (channel may need phone verification)")
        add_secret(vid)
        return vid
