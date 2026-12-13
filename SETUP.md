# Setup (about 45 minutes, once)

## 1. Put the files on GitHub (no PC needed)
Open **Google Cloud Shell** (the terminal icon in Google Cloud Console), then:
```bash
# upload auto-dub.zip with the Cloud Shell "Upload" menu first, then:
unzip auto-dub.zip && cd auto-dub
git init -b main && git add . && git commit -m "first version"
# create an EMPTY public repo on github.com first (no README), then:
git remote add origin https://github.com/YOUR_NAME/YOUR_REPO.git
git push -u origin main      # use a GitHub token as password when asked
```
(Or on a computer: create the repo and use "Add file > Upload files".)
Check that the repo is **Public** (Settings > General > bottom).

## 2. Google Cloud project (a NEW one for this tool)
1. Create a project, e.g. `auto-dub`.
2. APIs & Services > Library: enable **YouTube Data API v3**, **Google Drive API**, **Cloud Text-to-Speech API**.
3. OAuth consent screen: type External, add yourself as a test user, then press **Publish app** so the
   status is *In production* (otherwise login tokens expire after 7 days). The "unverified app"
   warning on your own login is normal for personal use.
4. Credentials > Create OAuth client ID > type **Desktop app**. Keep the client id and secret.
5. Credentials > Create **API key**. Restrict it to *Cloud Text-to-Speech API* only.
6. Billing: Google requires billing to be on for Text-to-Speech, even though the first part each
   month is free (check the current numbers on Google's pricing page). Create a **budget alert**
   (Billing > Budgets) for a tiny amount. The program also stops at a character cap (see below).
   If you do not want billing at all, use `engine: edge` in `config/channels.yaml` (free, unofficial,
   less reliable, unclear for commercial use).

## 3. Login tokens (one per YouTube channel you upload to)
In Cloud Shell: `pip install requests && python tools/make_token.py`
- Sign in and **choose the correct channel** on the consent screen. The script prints a refresh token.
- Channel 1 token is also used for Drive (`DRIVE_REFRESH_TOKEN` = same value).
- Repeat for each channel (2, 3, ...) and save as `YT_REFRESH_2`, `YT_REFRESH_3`...

## 4. GitHub secrets
Repo > Settings > Secrets and variables > Actions > **Secrets**:

| Secret | What |
|---|---|
| `GROQ_API_KEY` | speech-to-text (and backup text model) |
| `GEMINI_API_KEY` | translation, titles, descriptions |
| `GOOGLE_TTS_API_KEY` | the restricted API key from step 2.5 |
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET` | OAuth client from step 2.4 |
| `DRIVE_REFRESH_TOKEN` | token from step 3 (channel 1) |
| `YT_REFRESH_1` ... `YT_REFRESH_5` | one token per upload channel, same order as `token_env` in config |
| `YT_COOKIES` | cookies.txt of your spare Google account (for downloads) |
| `NEXT_JOB_URL` | (optional) link of the next video, for unlisted/private videos |

Optional **Variables** (same page, Variables tab): `GEMINI_MODEL`, `GEMINI_MODEL_2`, `GROQ_STT_MODEL`,
`GROQ_LLM_MODEL` (copy the names that work in your old project), `TTS_MONTHLY_CHAR_CAP`
(default 900000), `YTDLP_EXTRA_ARGS` (copy any extra yt-dlp options your old project needs),
`BUDGET_MINUTES` (default 300).

## 5. Edit the config
- `config/channels.yaml`: channel keys, languages, voices, watermark boxes, upload privacy.
- `assets/watermarks/english.png`: replace the sample with your own transparent PNG.
- `config/glossary.yaml`: add character names.
Commit and push the changes.

## 6. Tune the watermark
Actions > **Preview watermark box** > Run. Open Drive > `auto-dub/previews/` and look at
`before.jpg` and `after.jpg`. Adjust `watermark_remove` (x, y, w, h in pixels of the video) and
`watermark_add` (position, scale, opacity) until it looks right. Repeat.

## 7. First tests
1. Actions > **Dub video** > Run with `test_seconds` = 180. It dubs 3 minutes and does NOT upload;
   the result lands in Drive > `auto-dub/outputs/`. Check the voice, timing and watermark.
2. Run a 20-minute video with upload on (private) to test the upload and the pause/resume.
3. Then your full-length videos.

## Everyday use
Run **Dub video** with the link and the two channel keys. It continues by itself until finished.
If it stops with "wait", read the last log line (category only), fix the cause, run again with the
same `job_id` (shown in the log) and it continues from where it stopped.

## Troubleshooting (log categories)
| Log says | Meaning / fix |
|---|---|
| `bot-check` | YouTube blocked the download: refresh the cookies secret, update `YTDLP_EXTRA_ARGS` |
| `channel-upload-limit` | channel hit its daily upload limit; finished video is saved, run again later |
| `quota` | API quota used; wait a day |
| `auth` | a token was revoked or expired; make a new one with `tools/make_token.py` |
| `monthly voice-character limit` | free voice amount used up; wait or switch engine/voice |
