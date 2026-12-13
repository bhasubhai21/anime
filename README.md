# auto-dub

Dub your own videos into another language, hands-free, on GitHub's free servers, and upload the
result (title, description, thumbnail, your watermark) to the right YouTube channel.

```
your video ──► get audio ──► split in parts ──► for each part: speech-to-text ► translate ► voice
                                                      │ (progress saved after every part)
finish ◄── upload private ◄── new audio on the ORIGINAL picture (old watermark removed, new one added)
```

## What it does
- Works in **parts** and saves progress, so a 1h45 video is done over several runs. A run stops
  itself before GitHub's 6-hour limit and starts the next run automatically (safety limit: 12 runs).
- The picture is never re-drawn unless you need a watermark change; otherwise the video is copied
  untouched (fast, no quality loss).
- **Watermarks:** remove the old one (a box you set per channel), add the new channel's logo/name,
  or neither. Set per video with two yes/no switches.
- Uploads as **private** first so you can check it before publishing.
- Everything private (progress, audio parts, your link) lives in a private Google Drive folder,
  never in this public repo. Logs are written so they never contain keys, links or titles.

## Files
| Path | Purpose |
|---|---|
| `dubber/` | the program (small modules, each with one job) |
| `config/channels.yaml` | your channels, voices, watermark settings |
| `config/glossary.yaml` | character/place names that must always translate the same way |
| `assets/watermarks/` | your watermark PNGs (transparent background) |
| `.github/workflows/dub.yml` | the dubbing workflow (manual start, self-continues) |
| `.github/workflows/preview-watermark.yml` | shows before/after pictures to tune the watermark box |
| `tools/make_token.py` | one-time helper to create the login tokens |
| `tests/` | offline tests (run with `pytest`; no keys needed) |

Start with **SETUP.md**, then read **SECURITY.md**.

## Honest limits
- Only the parts that need no internet were tested here (planning, resume, timing, watermarks,
  privacy of logs). The calls to YouTube, Drive, Groq, Gemini and Google voice could not be tested
  from the build environment, so expect to fix small things on the first real run. Use test mode first.
- GitHub servers have no GPU. The heavy AI work is done by web services (free tiers), so speed
  depends on their limits.
- Downloading from YouTube on GitHub servers can be blocked; it needs your cookies secret and a
  current yt-dlp. If it breaks, the job pauses and tells you the category of error.
- Google's voice API needs billing switched on even for the free monthly amount. The program counts
  characters and stops at a cap (default 900,000/month) so you are not charged by accident.
- Only dub videos you own or have permission to dub.
