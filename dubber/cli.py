import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

from .config import load_config
from .safe_log import add_secret, describe, log
from .state import Budget, Usage, job_id_for, load_state, new_state, save_state
from .pipeline import Ctx, run_job

MAX_RUNS = int(os.getenv("MAX_RUNS", "12"))


def _out(**kv):
    path = os.getenv("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            for k, v in kv.items():
                f.write(f"{k}={v}\n")


def _engines():
    if os.getenv("DUB_FAKE") == "1":
        from .engines_fake import Fake
        return Fake()
    from .engines_real import Real
    return Real()


def _yes(v):
    return str(v).lower() in ("1", "true", "yes", "y")


def validate(cfg, settings, root):
    """Fail early, before any download or paid call, when the setup is incomplete."""
    ch = cfg["channels"]
    for key in ("source_channel", "target_channel"):
        if settings[key] not in ch:
            raise SystemExit(f"Channel '{settings[key]}' is not in config/channels.yaml")
    tgt = ch[settings["target_channel"]]
    if "tts" not in tgt:
        raise SystemExit("Target channel needs a 'tts' block in config/channels.yaml")
    if settings["upload"] and not os.getenv(tgt.get("token_env", "")):
        raise SystemExit("Upload is on but the channel's login token secret is missing or empty")
    wm = tgt.get("watermark_add")
    if settings["target_watermark"] and wm and not (Path(root) / wm["file"]).exists():
        raise SystemExit("Watermark picture is missing: put the PNG in assets/watermarks/ or remove watermark_add")


def cmd_run(a):
    from .storage import get_storage
    cfg = load_config(a.root)
    storage = get_storage()
    url = a.url or os.getenv("JOB_SOURCE_URL", "")
    if url:
        add_secret(url)
    job = a.job or (job_id_for(url) if url else "")
    if not job:
        log("No job: give a link (input or NEXT_JOB_URL secret) or a job id to resume.")
        return 2
    st = load_state(storage, job)
    if st is None:
        if not url:
            log("Unknown job id and no link given.")
            return 2
        settings = {
            "source_channel": a.source_channel, "target_channel": a.target_channel,
            "source_lang": cfg["channels"][a.source_channel]["lang"],
            "target_lang": cfg["channels"][a.target_channel]["lang"],
            "source_watermark": _yes(a.source_watermark), "target_watermark": _yes(a.target_watermark),
            "limit_seconds": a.limit_seconds or None, "upload": not a.no_upload, "music": a.music or None,
        }
        validate(cfg, settings, a.root)
        st = new_state(job, url, settings)
    elif st["stage"] == "done" and not a.force:
        log("This video is already finished. Use force to run it again.")
        _out(**{"continue": "false", "job_id": job})
        return 0
    elif st["stage"] == "done":
        st = new_state(job, st["url"], st["settings"])
    st["runs"] += 1
    if st["runs"] > MAX_RUNS:
        log(f"Stopped: more than {MAX_RUNS} runs for one job (safety limit).")
        _out(**{"continue": "false", "job_id": job})
        return 1
    save_state(storage, st)
    usage = Usage(storage, int(os.getenv("TTS_MONTHLY_CHAR_CAP") or "900000"))
    tmp = Path(tempfile.mkdtemp(prefix="dub-"))
    ctx = Ctx(storage, _engines(), cfg, st, Budget(a.budget_minutes), usage, tmp)
    try:
        result = run_job(ctx)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(f"Run result: {result} (run {st['runs']})")
    _out(**{"continue": "true" if result == "resume" else "false", "job_id": job})
    return 0


def cmd_preview(a):
    """Save two pictures to private storage so you can tune the watermark box."""
    from . import video
    from .storage import get_storage
    cfg = load_config(a.root)
    storage, eng = get_storage(), _engines()
    url = a.url or os.getenv("JOB_SOURCE_URL", "")
    add_secret(url)
    tmp = Path(tempfile.mkdtemp(prefix="dubprev-"))
    try:
        vid = eng.download_video(url, str(tmp), seconds=int(a.at) + 5)
        src, tgt = cfg["channels"][a.source_channel], cfg["channels"][a.target_channel]
        add = None
        if tgt.get("watermark_add"):
            add = dict(tgt["watermark_add"])
            add["file"] = str(Path(a.root) / add["file"])
        before, after = tmp / "before.jpg", tmp / "after.jpg"
        video.preview_frame(vid, before, a.at)
        video.preview_frame(vid, after, a.at, src.get("watermark_remove"), add)
        storage.put_file("previews/before.jpg", before)
        storage.put_file("previews/after.jpg", after)
        log("Saved previews/before.jpg and previews/after.jpg in your private storage folder.")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="dubber")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "preview"):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        p.add_argument("--url", default="")
        p.add_argument("--source-channel", default="hindi")
        p.add_argument("--target-channel", default="english")
        if name == "run":
            p.add_argument("--job", default="")
            p.add_argument("--source-watermark", default="yes")
            p.add_argument("--target-watermark", default="yes")
            p.add_argument("--limit-seconds", type=int, default=0)
            p.add_argument("--no-upload", action="store_true")
            p.add_argument("--music", default="")
            p.add_argument("--budget-minutes", type=float, default=300)
            p.add_argument("--force", action="store_true")
        else:
            p.add_argument("--at", type=float, default=20)
    a = ap.parse_args(argv)
    try:
        return cmd_run(a) if a.cmd == "run" else cmd_preview(a)
    except Exception as e:  # never print a traceback: it could contain private details
        log(f"FAILED: {describe(e)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
