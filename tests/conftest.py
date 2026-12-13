import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def test_video(tmp_path_factory):
    d = tmp_path_factory.mktemp("media")
    out = d / "src.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=15:duration=95",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=95", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(out)], check=True)
    return out
