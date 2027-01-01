"""Offline smoke test. Uses only temporary synthetic images and silence."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestShort(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "testsrc2=s=180x320:r=24:d=1", "-f", "lavfi", "-i",
                            "anullsrc=r=48000:cl=mono:d=1", "-map", "0:v", "-threads",
                            "1", "%04d.png", "-map", "1:a", "mix.wav"], cwd=folder, check=True)
            cmd = [sys.executable, str(Path(__file__).with_name("finish.py").resolve()),
                   ".", "mix.wav", "sample.mp4"]

            def run(*extra):
                return subprocess.run(cmd + list(extra), cwd=folder,
                                      text=True, capture_output=True)

            self.assertIn("Refusing to cut speech", run("--count", "23").stderr)
            frame = folder / "0012.png"
            frame.rename(folder / "hold")
            self.assertIn("[12]", run("--check").stderr)
            (folder / "hold").rename(frame)
            self.assertEqual(run("--check").returncode, 0)
            self.assertFalse((folder / "sample.mp4").exists())
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Verified", result.stdout)
            self.assertIn("new .mp4", run().stderr)


if __name__ == "__main__":
    unittest.main()
