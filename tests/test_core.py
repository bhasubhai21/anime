import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from dubber import media, safe_log, video
from dubber.cli import main
from dubber.text import merge_segments

ROOT = Path(__file__).resolve().parents[1]


def test_redaction_hides_secrets_and_links(monkeypatch):
    monkeypatch.setenv("YT_REFRESH_1", "super-secret-token-value")
    monkeypatch.setenv("YT_COOKIES", "line-one-cookie-aaaa\nline-two-cookie-bbbb")
    s = safe_log.redact("x super-secret-token-value y https://youtube.com/watch?v=abc line-two-cookie-bbbb")
    assert "super-secret" not in s and "youtube.com" not in s and "cookie-bbbb" not in s
    assert safe_log.error_hint("Sign in to confirm you're not a bot") == "bot-check"
    assert "***" in safe_log.redact("Authorization: Bearer abcdefghijklmnop1234")


def test_merge_segments_makes_sentences():
    segs = [{"start": 0, "end": 1, "text": "hello"}, {"start": 1.2, "end": 3, "text": "world."},
            {"start": 5, "end": 7, "text": "next one."}]
    out = merge_segments(segs)
    assert len(out) == 2 and out[0]["text"] == "hello world." and out[0]["end"] == 3


def test_plan_parts_cuts_in_silence_and_covers_everything():
    parts = media.plan_parts(1930, [598, 1205, 1795], target=600)
    assert parts[0]["start"] == 0 and parts[-1]["end"] == 1930
    assert [p["end"] for p in parts][:2] == [598, 1205]
    assert all(a["end"] == b["start"] for a, b in zip(parts, parts[1:]))


def test_assemble_places_speeds_up_and_trims():
    sr = media.SR
    one = np.full(int(2.0 * sr), 0.1, dtype=np.float32)          # 2 s
    clips = [{"start": 1.0, "audio": one}, {"start": 2.0, "audio": one}]   # first needs speedup
    buf, stats = media.assemble(clips, 10.0, 1.3)
    assert len(buf) == 10 * sr and stats["sped_up"] >= 1 and stats["trimmed"] >= 1
    assert buf[: int(0.9 * sr)].max() == 0       # silence before first clip
    assert buf[int(2.2 * sr)] != 0


def test_watermark_remove_add_and_copy(test_video, tmp_path):
    wm = tmp_path / "wm.png"
    Image.new("RGBA", (200, 60), (255, 255, 255, 255)).save(wm)
    audio = tmp_path / "a.wav"
    media.write_wav(audio, np.zeros(media.SR * 5, dtype=np.float32))
    plain = video.encode(test_video, audio, tmp_path / "copy.mp4", limit=5)
    both = video.encode(test_video, audio, tmp_path / "both.mp4",
                        remove={"x": 10, "y": 10, "w": 100, "h": 40},
                        add={"file": str(wm), "position": "top_right", "scale": 0.2}, limit=5)
    only_remove = video.encode(test_video, audio, tmp_path / "rm.mp4", remove={"x": 0, "y": 0, "w": 9999, "h": 9999}, limit=5)
    for f in (plain, both, only_remove):
        assert 4 < media.duration(f) < 6
    assert "-c:v copy" in " ".join(video.build_cmd(test_video, audio, "o.mp4"))
    assert "delogo" in " ".join(video.build_cmd(test_video, audio, "o.mp4", remove={"x": 1, "y": 1, "w": 5, "h": 5}))


@pytest.fixture
def fake_env(tmp_path, monkeypatch, test_video):
    monkeypatch.setenv("DUB_FAKE", "1")
    monkeypatch.setenv("DUB_FAKE_VIDEO", str(test_video))
    monkeypatch.setenv("DUB_STORAGE", f"local:{tmp_path / 'store'}")
    monkeypatch.setenv("PART_SECONDS", "40")
    monkeypatch.setenv("FINALIZE_RESERVE_MIN", "1")
    monkeypatch.setenv("JOB_SOURCE_URL", "https://example.com/secret-unlisted-link")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out.txt"))
    import dubber.pipeline as pl
    monkeypatch.setattr(pl, "PART_SECONDS", 40)
    monkeypatch.setattr(pl, "FINALIZE_RESERVE", 60)
    return tmp_path


def _out(tmp):
    return dict(l.split("=", 1) for l in (tmp / "out.txt").read_text().split())


def test_full_run_pause_resume_and_privacy(fake_env, capsys, monkeypatch):
    import dubber.pipeline as pl
    monkeypatch.setattr(pl, "process_part", _slow(pl.process_part))
    # run 1: tiny budget -> does some parts then pauses
    monkeypatch.setenv("YT_REFRESH_1", "unused-token-for-fake-run")
    rc = main(["run", "--root", str(ROOT), "--budget-minutes", "10.5", "--no-upload"])
    assert rc == 0
    o = _out(fake_env)
    assert o["continue"] == "true"
    job = o["job_id"]
    state = json.loads((fake_env / "store" / "jobs" / job / "state.json").read_text())
    done = sum(p["status"] == "done" for p in state["parts"])
    assert 0 < done < len(state["parts"]) and state["stage"] == "parts"
    # run 2: resumes (no link needed) and finishes, no upload
    rc = main(["run", "--root", str(ROOT), "--job", job, "--budget-minutes", "300"])
    assert rc == 0
    (fake_env / "out.txt").write_text("")
    state = json.loads((fake_env / "store" / "jobs" / job / "state.json").read_text())
    assert state["stage"] == "done" and state["runs"] == 2
    final = fake_env / "store" / "outputs" / f"{job}.mp4"
    assert final.exists() and abs(media.duration(final) - 95) < 2
    # heavy temporary files were deleted
    left = [p.name for p in (fake_env / "store" / "jobs" / job).rglob("*") if p.is_file()]
    assert left == ["state.json"]
    # nothing private was printed
    printed = capsys.readouterr().out
    assert "secret-unlisted-link" not in printed and "example.com" not in printed


def _slow(orig):
    """Pretend each part costs 5 minutes of the budget."""

    def wrapped(ctx, p):
        orig(ctx, p)
        ctx.budget.end -= 5 * 60
    return wrapped


def test_unknown_job_and_already_done(fake_env, monkeypatch):
    monkeypatch.delenv("JOB_SOURCE_URL")
    assert main(["run", "--root", str(ROOT), "--job", "nope"]) == 2


def test_upload_and_blocked_upload_then_retry(fake_env, monkeypatch):
    import dubber.cli as cli
    from dubber.engines_fake import Fake, UploadBlocked
    monkeypatch.setenv("YT_REFRESH_1", "unused-token-for-fake-run")
    fake = Fake()
    monkeypatch.setattr(cli, "_engines", lambda: fake)
    calls = {"n": 0}
    real_upload = fake.upload

    def flaky(path, meta, cfg, thumb=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise UploadBlocked("channel-upload-limit")
        return real_upload(path, meta, cfg, thumb)

    fake.upload = flaky
    assert main(["run", "--root", str(ROOT)]) == 0
    o = _out(fake_env)
    job = o["job_id"]
    assert o["continue"] == "false"                       # blocked: needs you, no auto-loop
    store = fake_env / "store" / "jobs" / job
    assert (store / "final.mp4").exists()                 # finished video kept for the retry
    (fake_env / "out.txt").write_text("")
    downloads = {"n": 0}
    orig = fake.download_video
    fake.download_video = lambda *a, **k: (downloads.__setitem__("n", downloads["n"] + 1), orig(*a, **k))[1]
    assert main(["run", "--root", str(ROOT), "--job", job]) == 0
    state = json.loads((store / "state.json").read_text())
    assert state["stage"] == "done" and state["final"]["video_id"] == "fake-id"
    assert downloads["n"] == 0                            # did not download or re-encode again
    assert not (store / "final.mp4").exists()
    assert len(fake.uploaded) == 1
